#!/usr/bin/env bash
# ============================================================
# [서버 · ver2] GitHub 의 최신 코드를 받고, ver2 웹이 켜져 있으면 다시 띄운다
#   bash deploy/update.sh
# 돌고 있는 실험(tmux exp2-*)은 건드리지 않는다 (시작할 때의 코드로 끝까지 감)
# ============================================================
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SESSION="${SESSION:-rehandle2}"
cd "$(git -C "${ROOT}" rev-parse --show-toplevel)"      # 저장소 맨 위 (ver1 · ver2 의 위)
before="$(git rev-parse --short HEAD)"
if ! git pull --ff-only -q 2>/dev/null; then
  # push_results.sh 가 만든 결과 커밋이 서버에만 남은 경우 (push 실패 등)
  echo "[i] 서버에만 있는 커밋이 있어 rebase 로 받습니다"; git pull --rebase --autostash -q
fi
after="$(git rev-parse --short HEAD)"
if [ "${before}" = "${after}" ]; then
  echo "[=] 이미 최신입니다 (${after})."
else
  echo "[+] ${before} → ${after}"; git log --oneline "${before}..${after}" | head -n 20
fi
running=0
{ command -v tmux >/dev/null 2>&1 && tmux has-session -t "${SESSION}" 2>/dev/null; } && running=1
{ [ -f "${ROOT}/web/data/server.pid" ] && kill -0 "$(cat "${ROOT}/web/data/server.pid")" 2>/dev/null; } && running=1
if [ "${running}" = "1" ] && [ "${before}" != "${after}" ]; then
  echo "[+] 웹 다시 띄우기"; bash "${ROOT}/deploy/stop.sh"; bash "${ROOT}/deploy/start.sh" | tail -n 6
fi
exps="$(tmux ls 2>/dev/null | grep '^exp2-' | cut -d: -f1 || true)"
[ -n "${exps}" ] && echo "[=] 돌고 있는 실험은 그대로 둡니다: ${exps}"
exit 0
