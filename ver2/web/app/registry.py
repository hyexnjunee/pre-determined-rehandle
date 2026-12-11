"""
방법론 레지스트리 (ver2)
========================
ver2 는 model/mip_v2.py 하나로 일곱 모델을 만든다: 비교군 2 (사전 정보 없음 / 사용) + 순서 조정만 2 + 협업 3.
순서가 중요하다: 비교 기준(baseline = 협업 없음 · 순서 고정 · 사전 정보 없음)을 먼저 둔다.
ver1 의 노트북 모델 · 규칙 휴리스틱 · 롤링은 ver2 웹에 넣지 않았다 (ver1/web 에 그대로 있다).
"""
from __future__ import annotations

import os

from .methods.base import Method
from .methods.mip_v2 import v2_methods


def build_registry(notebook_dir: str) -> dict[str, Method]:
    return {m.key: m for m in v2_methods()}


def default_notebook_dir(base_dir: str) -> str:
    """web/ 옆의 model/ 폴더 (ver2/model)."""
    return os.path.normpath(os.path.join(base_dir, "..", "model"))
