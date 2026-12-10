"""
협업 모델 어댑터 — model/Reha_Crane_predetermined.ipynb
=======================================================

Predetermined sequence 는 고정하고, LD·GO 에 딸린 rehandle 을 원래 크레인이 할지
반대편 크레인이 대신 할지(x_rv)를 결정한다.
"""

from __future__ import annotations

from typing import Any

from ..schema import Instance
from .base import MethodResult, ScheduleEntry
from .notebook_model import COMMON_OPTIONS, NotebookModel


LD_LOOKAHEAD_MIN = 60     # 기본: 적하 AGV 도착을 60분 전부터 안다 (현장 AGV 정보, 2026-11-06 기본값으로)
H_LABEL = "H: AGV 정보를 미리 아는 시간 (분) — 적하 rehandle 은 AGV 도착 H분 전부터 (0 = 도착 뒤). 반출 rehandle 은 외부트럭 도착(서비스 요청) 뒤 — 고정"

# rehandle 시작 가능 시각 (데이터 사용 규칙, 2026-11-26 고정 · 옵션 없음)
#   적하(LD): AGV 정보를 미리 알므로 AGV 도착 H 전부터  a_r = max(0, a_j − H)   (H 하나만 정보 시나리오로 둠)
#   반출(GO): 외부트럭이 도착(= 데이터의 서비스 요청 시각)해야  a_r = a_j


def ld_lookahead_seconds(options: dict[str, Any]) -> float:
    """웹 옵션 → LD_LOOKAHEAD = H (초). 예전 저장 옵션 ld_known=False 는 H = 0 (AGV 도착 뒤) 으로 읽는다."""
    if options.get("ld_known") is False:
        return 0.0
    v = options.get("ld_lookahead_min", LD_LOOKAHEAD_MIN)
    return max(0.0, float(LD_LOOKAHEAD_MIN if v is None or v == "" else v) * 60.0)


def ld_lookahead_code(options: dict[str, Any]) -> str:
    return repr(ld_lookahead_seconds(options))


class CoopRehandle(NotebookModel):
    key = "coop"
    label = "협업 모델 (Rehandle 할당)"
    short = "협업"
    role = "proposed"
    notebook = "Reha_Crane_predetermined.ipynb"
    paper = "Predetermined Sequence + Cooperative Rehandle Assignment"
    description = ("작업 순서·할당은 고정. rehandle 을 독립 작업으로 두고 원래 크레인 / "
                   "반대편 크레인 중 누가 할지(x_rv)와 삽입 위치(y), 크레인 간 간섭 순서(z)를 결정.")
    options = {
        **COMMON_OPTIONS,
        "allow_assist": {"type": "checkbox", "default": True,
                         "label": "반대편 크레인 지원 허용 (ALLOW_ASSIST)"},
        "home_rh_fixed": {"type": "checkbox", "default": True,
                          "label": "원래 크레인 rehandle 은 본 작업 직전에만 (HOME_RH_FIXED)"},
        "ld_lookahead_min": {"type": "number", "default": LD_LOOKAHEAD_MIN, "label": H_LABEL},
    }

    def switches(self, options: dict[str, Any]) -> dict[str, str]:
        return {
            "ALLOW_ASSIST": repr(bool(options.get("allow_assist", True))),
            "HOME_RH_FIXED": repr(bool(options.get("home_rh_fixed", True))),
            "LD_LOOKAHEAD": ld_lookahead_code(options),
        }

    def extract(self, res: MethodResult, ns: dict[str, Any], inst: Instance,
                options: dict[str, Any]) -> None:
        Tasks, s, duration = ns["Tasks"], ns["s"], ns["duration"]
        Set_M, Set_R = ns["Set_M"], ns["Set_R"]
        home, parent, cand, x = ns["home"], ns["parent"], ns["cand"], ns["x"]
        for i in Set_M + Set_R:
            if i in Set_R:
                crane = next((v for v in cand[i] if x[i, v].X > 0.5), home[i])
            else:
                crane = home[i]
            st = float(s[i].X)
            du = float(duration[i])
            res.schedule.append(ScheduleEntry(
                task=i, crane=crane, o=int(Tasks[i]["o"]), d=int(Tasks[i]["d"]),
                start=round(st, 4), end=round(st + du, 4), duration=round(du, 4),
                kind="RH" if i in Set_R else ("BK" if Tasks[i]["type"] == "BK" else "main"),
                job_type=Tasks[i]["type"], parent=parent.get(i, ""), home=home[i],
                assisted=(crane != home[i]), ready=float(ns["a"].get(i, Tasks[i].get("a", 0))),
                truck_out=(round(st + float(ns.get("PICK_V", {}).get(home[i], ns["pick"])), 4) if Tasks[i]["type"] in ("DS", "GI")
                           else round(st + du, 4)),
                
            ))
        res.metrics["n_rehandles"] = len(Set_R)
        res.metrics["allow_assist"] = bool(ns.get("ALLOW_ASSIST", True))
        res.metrics["home_rh_fixed"] = bool(ns.get("HOME_RH_FIXED", True))
        res.metrics["ld_lookahead"] = ns.get("LD_LOOKAHEAD")
        if not res.metrics["allow_assist"]:
            res.notes.append("ALLOW_ASSIST=False — 모든 rehandle 을 원래 크레인이 수행 "
                             "(H = 0 이면 비교군과 같은 값이 나와야 정상. H > 0 이면 적하 rehandle 을 AGV 도착 전에 "
                             "미리 할 수 있어 비교군보다 같거나 좋음).")
        res.notes.append("RH 막대 = 독립 rehandle 작업. 반대편 크레인 행에 있으면 지원받은 것.")
        H = float(res.metrics["ld_lookahead"] or 0)
        res.notes.append(f"rehandle 시작: 적하는 AGV 도착 {H / 60:.0f}분 전부터 (LD_LOOKAHEAD={H:.0f}s), "
                         "반출은 외부트럭 도착(서비스 요청) 뒤.")
