"""
ver2 MIP 어댑터 — model/mip_v2.py 를 웹에서 실행
================================================
ver1 은 노트북을 읽어 실행했지만 ver2 는 파이썬 모듈 `model/mip_v2.py` 를 바로 부른다.
모델 7개 = 비교군 2 (사전 정보 없음 / 사용) + 순서 조정만 2 + 협업 3.
비교군은 둘이다: 'baseline' (협업 없음 · 순서 고정 · 사전 정보 없음, 화면의 비교 기준) 과 'baseline_info' (같은 조건에 사전 정보 사용).
2026-12-11: 목적은 makespan 하나 (2단계 없음), 담당 크레인도 리핸들을 미리 할 수 있다.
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
    "time_limit": {"type": "number", "default": 300, "label": "시간 제한 (초)"},
    "threads": {"type": "number", "default": limits.DEFAULT_THREADS, "label": "스레드 수"},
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

    def __init__(self, key: str, assist: bool, rule: str, role: str = "", info: bool = True):
        self.key, self.assist, self.rule, self.role, self.use_info = key, assist, rule, role, info      # self.info 는 Method.info() 와 겹치므로 쓰지 않는다
        a = "협업" if assist else "협업 없음"
        if not assist and rule == "fixed":                      # 비교군 둘: 사전 정보를 쓰는가
            self.label = "비교군 · 사전 정보 " + ("사용" if info else "없음")
            self.short = "비교군+정보" if info else "비교군"
            self.description = ("협업 없이 주어진 순서대로. 모든 리핸들을 담당 크레인이 한다. "
                                + ("적하 리핸들을 AGV 도착 H 전부터 미리 할 수 있다."
                                   if info else "리핸들은 차량이 도착한 뒤, 그 작업 바로 앞에서 한다 (원래 일정 그대로, 정할 것은 두 크레인이 부딪힐 때의 양보뿐)."))
        else:
            self.label = f"{a} · {RULE_TEXT[rule].split(' (')[0]}"
            self.short = {"fixed": a, "adjacent": a + "+이웃", "type": a + "+유형"}[rule]
            self.description = (("리핸들을 어느 크레인이든 할 수 있다. " if assist else "모든 리핸들을 담당 크레인이 한다. ")
                                + {"fixed": "두 크레인의 본 작업 순서는 주어진 그대로.",
                                   "adjacent": "원래 순서로 이웃한 두 본 작업은 유형과 관계없이 바꿀 수 있다 (같은 유형끼리도).",
                                   "type": "유형이 다른 본 작업끼리만 순서를 바꿀 수 있다. 같은 유형끼리는 주어진 순서 고정."}[rule])
        opts = {**COMMON, **({} if rule == "fixed" else ORDER)}
        if not info: opts.pop("ld_lookahead_min")
        self.options = opts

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
        H = max(0.0, float(options.get("ld_lookahead_min", H_MIN) or 0) * 60.0) if self.use_info else 0.0
        o = dict(allow_assist=self.assist, order_rule=self.rule, window=1, overtake_max=m, ld_lookahead=H, obj=obj,
                 home_rh_fixed=(not self.use_info), lex=False,      # 비교군(사전 정보 없음) 만 리핸들을 그 작업 직전에
                 time_limit=min(float(options.get("time_limit", 300) or 300), limits.MAX_TIME_LIMIT),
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
        # 순서가 바뀐 본 작업 표시 (Gantt): 크레인별로 주어진 순서와 실제 시작 순서를 비교
        ent = {e.task: e for e in res.schedule}
        for v in D["V"]:
            given = [t for t in D["Sequence"][v] if t in ent]
            actual = sorted(given, key=lambda t: ent[t].start)
            for k, t in enumerate(given):
                ent[t].orig_seq = k + 1
                ent[t].shift = actual.index(t) - k
        err = mip.verify(data, out, **o)
        res.metrics.update(
            n_rehandles=out["n_rh"], allow_assist=self.assist, home_rh_fixed=o["home_rh_fixed"], ld_lookahead=H,
            order_rule=self.rule, overtake_max=m, n_swaps=out["n_swaps"], swaps_by_type=out["swaps_by_type"],
            max_overtaken=out["max_overtaken"], moved_jobs=sum(1 for e in res.schedule if e.shift), swap_pairs=out["swap_pairs"], empty_travel=round(out["empty_travel"], 3),
            makespan_sc=round(out["makespan_sc"], 3), makespan_lc=round(out["makespan_lc"], 3),
            lex_status=out.get("lex_status", ""), verify="ok" if not err else err[:5], n_bin=out.get("n_bin"))
        res.notes.append(f"{RULE_TEXT[self.rule]}. 리핸들: 적하는 " + (f"AGV 도착 {H / 60:.0f}분 전부터" if H > 0 else "AGV 도착 뒤")
                         + ", 반출은 외부트럭 도착 뒤. "
                         + ("리핸들은 그 작업 바로 앞에서만 한다 (원래 일정 그대로)." if not self.use_info else "담당 크레인도 앞선 본 작업보다 먼저 할 수 있다."))
        if self.rule != "fixed":
            by = ", ".join(f"{k} {v}" for k, v in sorted(out["swaps_by_type"].items()))
            res.notes.append(f"순서를 바꾼 쌍 {out['n_swaps']}개 / 바꿀 수 있는 쌍 {out['swap_pairs']}개"
                             + (f" ({by})" if by else "") + f", 가장 많이 추월당한 작업 {out['max_overtaken']}번"
                             + (f" (상한 {m})." if m is not None else " (상한 없음)."))
        res.notes.append(f"크레인별 종료: 해측 {out['makespan_sc']:.0f}s · 육측 {out['makespan_lc']:.0f}s, 빈 주행 합 {out['empty_travel']:.0f}s.")
        res.notes.append("목적은 makespan 하나입니다. 종료 시각이 같은 해가 여럿이면 그중 하나가 나오므로, 바꾼 쌍 · 지원 수 · 차량 대기는 참고값입니다.")
        if err:
            res.notes.append("⚠ 독립 검사에서 문제 발견: " + " / ".join(err[:3]))
        res.log = (f"status {out['status']} · makespan {out['makespan']:.2f} · bound {out.get('bound')} · gap {out.get('gap')}\n"
                   f"변수 {out.get('n_vars')} (이진 {out.get('n_bin')}) · 제약 {out.get('n_cons')} · 1단계 {out.get('time_main')}s · 2단계 {out.get('time_lex', 0)}s")
        res.wall_time = time.time() - t0
        return res.finalize(t_hat=float(inst.params.t_hat))


def v2_methods() -> list[Method]:
    return [
        MipV2("baseline", False, "fixed", role="baseline", info=False),
        MipV2("baseline_info", False, "fixed", info=True),
        MipV2("order_adj", False, "adjacent"),
        MipV2("order_type", False, "type"),
        MipV2("coop", True, "fixed"),
        MipV2("coop_adj", True, "adjacent"),
        MipV2("coop_type", True, "type", role="proposed"),
    ]
