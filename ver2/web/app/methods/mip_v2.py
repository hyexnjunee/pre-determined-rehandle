"""
ver2 MIP 어댑터 — model/mip_v2.py 를 웹에서 실행
================================================
ver1 은 노트북을 읽어 실행했지만 ver2 는 파이썬 모듈 `model/mip_v2.py` 를 바로 부른다.
모델 6개 = 협업 (없음 / 있음) × 순서 규칙 (고정 / 이웃 1칸 / 유형 기준).
key 'baseline' (협업 없음 · 순서 고정) 이 화면의 비교 기준이다.
"""
from __future__ import annotations

import io, os, sys, tempfile, time, traceback
from typing import Any

from .. import limits, livelog
from ..schema import Instance
from .base import Method, MethodResult, ScheduleEntry

H_MIN = 20          # 적하 리핸들 사전 정보 H 기본값 (분). 합성 1시간 세트 기준
M_DEFAULT = 2       # 추월 상한 기본값

RULE_TEXT = {"fixed": "순서 고정", "adjacent": "이웃 1칸 조정 (유형 무관)", "type": "유형 기준 조정 (적하 ↔ 양하, 반입 ↔ 반출)"}

COMMON = {
    "ld_lookahead_min": {"type": "number", "default": H_MIN,
                         "label": "사전 정보 H (분, 적하 리핸들을 AGV 도착 몇 분 전부터 할 수 있나) — 반출 리핸들은 외부트럭 도착 뒤"},
    "time_limit": {"type": "number", "default": 300, "label": "시간 제한 (초, makespan 을 푸는 1단계)"},
    "lex_time_limit": {"type": "number", "default": 60,
                       "label": "2단계 시간 제한 (초, makespan 을 지키면서 바꾼 쌍 · 지원 수를 줄이는 단계)"},
    "threads": {"type": "number", "default": limits.DEFAULT_THREADS, "label": "스레드 수"},
    "home_rh_fixed": {"type": "checkbox", "default": True,
                      "label": "담당 크레인의 리핸들은 그 본 작업 바로 앞에만 (실제 순서에서 앞선 본 작업들 뒤)"},
    "lex": {"type": "checkbox", "default": True,
            "label": "종료 시각이 줄어들 때만 순서를 바꾸고 지원 (2단계)"},
}
ORDER = {
    "overtake_max": {"type": "number", "default": M_DEFAULT,
                     "label": "추월 상한 m (회, 한 작업이 추월당하는 횟수의 상한) — 0 이면 상한 없음. 실제 기록의 98 % 가 2 이하"},
}


def _load_model():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.normpath(os.path.join(here, "..", "..", ".."))        # ver2/
    if root not in sys.path:
        sys.path.insert(0, root)
    from model import mip_v2
    return mip_v2


class MipV2(Method):
    solver = "Gurobi · model/mip_v2.py"
    paper = "Predetermined sequence + cooperative rehandling + type-based resequencing (ver2)"

    def __init__(self, key: str, assist: bool, rule: str, role: str = ""):
        self.key, self.assist, self.rule, self.role = key, assist, rule, role
        a = "협업" if assist else "협업 없음"
        self.label = f"{a} · {RULE_TEXT[rule].split(' (')[0]}"
        self.short = {"fixed": a, "adjacent": a + "+이웃", "type": a + "+유형"}[rule]
        self.description = (("리핸들을 어느 크레인이든 할 수 있다. " if assist else "모든 리핸들을 담당 크레인이 한다. ")
                            + {"fixed": "두 크레인의 본 작업 순서는 주어진 그대로.",
                               "adjacent": "원래 순서로 이웃한 두 본 작업은 유형과 관계없이 바꿀 수 있다 (같은 유형끼리도).",
                               "type": "유형이 다른 본 작업끼리만 순서를 바꿀 수 있다. 같은 유형끼리는 주어진 순서 고정."}[rule])
        self.options = {**COMMON, **({} if rule == "fixed" else ORDER)}

    def available(self) -> tuple[bool, str]:
        try:
            import gurobipy  # noqa: F401
            _load_model()
            return True, ""
        except Exception as e:
            return False, f"gurobipy 또는 model/mip_v2.py 를 불러올 수 없음: {e}"

    def solve(self, inst: Instance, options: dict[str, Any], context: dict[str, Any] | None = None) -> MethodResult:
        res = self._new_result(); t0 = time.time()
        ok, reason = self.available()
        if not ok:
            res.status, res.error = "SKIPPED", reason
            return res
        mip = _load_model()
        obj = str(options.get("objective") or "makespan")
        if obj not in ("makespan", "truck_wait"):
            obj = "makespan"; res.notes.append("ver2 MIP 는 makespan · 모든 트럭 대기 합만 지원합니다. makespan 으로 풀었습니다.")
        m = options.get("overtake_max", M_DEFAULT)
        m = None if (self.rule == "fixed" or m in (None, "") or int(float(m)) <= 0) else int(float(m))
        H = max(0.0, float(options.get("ld_lookahead_min", H_MIN) or 0) * 60.0)
        o = dict(allow_assist=self.assist, order_rule=self.rule, window=1, overtake_max=m, ld_lookahead=H, obj=obj,
                 home_rh_fixed=bool(options.get("home_rh_fixed", True)), lex=bool(options.get("lex", True)),
                 time_limit=min(float(options.get("time_limit", 300) or 300), limits.MAX_TIME_LIMIT),
                 lex_time_limit=float(options.get("lex_time_limit", 60) or 60),
                 threads=min(int(float(options.get("threads", limits.DEFAULT_THREADS) or limits.DEFAULT_THREADS)), limits.MAX_THREADS),
                 use_bk=True, output=1)
        data = inst.to_dict()
        print(f"[ver2] {self.label} | 목적 {obj} | H {H / 60:.0f}분 | 추월 상한 {m if m is not None else '없음'}")
        try:
            out = mip.solve(data, **o)
        except Exception:
            res.status, res.error = "ERROR", traceback.format_exc()
            res.wall_time = time.time() - t0
            return res
        res.status = out.get("status", "UNKNOWN")
        res.num_vars, res.num_constraints = out.get("n_vars"), out.get("n_cons")
        res.objective_name = obj
        res.solve_time = (out.get("time_main") or 0) + (out.get("time_lex") or 0)
        if "schedule" not in out:
            res.notes.append("실행 가능한 해를 찾지 못했습니다.")
            res.wall_time = time.time() - t0
            return res
        res.feasible = True
        res.objective, res.best_bound, res.mip_gap = out["obj"], out.get("bound"), out.get("gap")
        res.makespan = out["makespan"]
        D = mip.prepare(data, **o)
        for e in out["schedule"]:
            i = e["task"]; kind = "RH" if i in D["parent"] else ("BK" if e["type"] == "BK" else "main")
            res.schedule.append(ScheduleEntry(
                task=i, crane=e["crane"], o=int(e["o"]), d=int(e["d"]), start=round(e["start"], 4), end=round(e["end"], 4),
                kind=kind, job_type=e["type"], parent=D["parent"].get(i, ""), home=e["home"], assisted=(e["crane"] != e["home"]),
                ready=float(e["a"]),
                truck_out=(round(e["start"] + D["PICK"][e["home"]], 4) if e["type"] in ("DS", "GI") else round(e["end"], 4))))
        err = mip.verify(data, out, **o)
        res.metrics.update(
            n_rehandles=out["n_rh"], allow_assist=self.assist, home_rh_fixed=o["home_rh_fixed"], ld_lookahead=H,
            order_rule=self.rule, overtake_max=m, n_swaps=out["n_swaps"], swaps_by_type=out["swaps_by_type"],
            max_overtaken=out["max_overtaken"], swap_pairs=out["swap_pairs"], empty_travel=round(out["empty_travel"], 3),
            makespan_sc=round(out["makespan_sc"], 3), makespan_lc=round(out["makespan_lc"], 3),
            lex_status=out.get("lex_status", ""), verify="ok" if not err else err[:5], n_bin=out.get("n_bin"))
        res.notes.append(f"{RULE_TEXT[self.rule]}. 리핸들: 적하는 AGV 도착 {H / 60:.0f}분 전부터, 반출은 외부트럭 도착 뒤.")
        if self.rule != "fixed":
            by = ", ".join(f"{k} {v}" for k, v in sorted(out["swaps_by_type"].items()))
            res.notes.append(f"순서를 바꾼 쌍 {out['n_swaps']}개 / 바꿀 수 있는 쌍 {out['swap_pairs']}개"
                             + (f" ({by})" if by else "") + f", 가장 많이 추월당한 작업 {out['max_overtaken']}번"
                             + (f" (상한 {m})." if m is not None else " (상한 없음)."))
        res.notes.append(f"크레인별 종료: 해측 {out['makespan_sc']:.0f}s · 육측 {out['makespan_lc']:.0f}s, 빈 주행 합 {out['empty_travel']:.0f}s.")
        if o["lex"]:
            res.notes.append("2단계: makespan 을 지키면서 바꾼 쌍 · 지원 수를 줄였습니다"
                             + ("." if out.get("lex_status") == "OPTIMAL" else " (2단계는 시간 제한까지의 해)."))
        if err:
            res.notes.append("⚠ 독립 검사에서 문제 발견: " + " / ".join(err[:3]))
        res.log = (f"status {out['status']} · makespan {out['makespan']:.2f} · bound {out.get('bound')} · gap {out.get('gap')}\n"
                   f"변수 {out.get('n_vars')} (이진 {out.get('n_bin')}) · 제약 {out.get('n_cons')} · 1단계 {out.get('time_main')}s · 2단계 {out.get('time_lex', 0)}s")
        res.wall_time = time.time() - t0
        return res.finalize(t_hat=float(inst.params.t_hat))


def v2_methods() -> list[Method]:
    return [
        MipV2("baseline", False, "fixed", role="baseline"),
        MipV2("order_adj", False, "adjacent"),
        MipV2("order_type", False, "type"),
        MipV2("coop", True, "fixed"),
        MipV2("coop_adj", True, "adjacent"),
        MipV2("coop_type", True, "type", role="proposed"),
    ]
