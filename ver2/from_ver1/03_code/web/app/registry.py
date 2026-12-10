"""
방법론 레지스트리
=================

새 모델 노트북을 추가하려면 app/methods/ 에 NotebookModel 을 상속한 어댑터를 만들고
아래 목록에 한 줄 추가한다. 홈 카드·비교표·Gantt·논문 표가 자동으로 붙는다.

순서가 중요하다: 비교군을 먼저 두어야 개선율이 비교군 기준으로 계산된다.

2026-11-26 정리 (11개): Window–Slack 규칙(v1 · v2 · 롤링 v2) 삭제.
  정적 5  비교군 MIP (A0) · 협업 MIP (B, 지원 끄면 A) · 협업 MIP + 교환 (D, 지원 끄면 C) · 규칙 LS · 규칙 LS + 교환
  롤링 6  비교군 MIP · 고정 순서 · 협업 없음 (기준) · 협업 MIP · 협업 MIP + 교환 · 규칙 LS · 규칙 LS + 교환
"""

from __future__ import annotations

import os

from .methods.base import Method
from .methods.baseline import BaselineRehandle
from .methods.coop import CoopRehandle
from .methods.coop_swap import CoopSwap
from .methods.rule_ls import RuleLocalSearch, RuleLocalSearchSwap
from .methods.rolling import rolling_methods


def build_registry(notebook_dir: str) -> dict[str, Method]:
    methods: list[Method] = [
        BaselineRehandle(notebook_dir),
        CoopRehandle(notebook_dir),
        CoopSwap(notebook_dir),
        RuleLocalSearch(),
        RuleLocalSearchSwap(),
    ]
    methods += rolling_methods(methods)
    return {m.key: m for m in methods}


def default_notebook_dir(base_dir: str) -> str:
    """web/ 옆의 model/ 폴더 (Pre-Determined_Rehandle/model)."""
    return os.path.normpath(os.path.join(base_dir, "..", "model"))
