#!/usr/bin/env bash
# ============================================================
# [Mac · ver2] 고친 코드를 GitHub 로 올린다 (저장소 전체: ver1 + ver2)
#   bash ver2/deploy/push.sh "무엇을 바꿨는지"
# 서버에서는 그다음 bash deploy/update.sh   (~/Pre-Determined_Rehandle_v2/ver2 안에서)
# ============================================================
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$(git -C "${ROOT}" rev-parse --show-toplevel)"
MSG="${1:-update $(date '+%Y-%m-%d %H:%M')}"
git add -A
if git diff --cached --quiet; then
  echo "[=] 바뀐 파일이 없습니다."; exit 0
fi
echo "바뀐 파일:"; git diff --cached --stat | tail -n 30
git commit -q -m "${MSG}"
git pull --rebase -q || { echo "[!] GitHub 최신판과 합치다 충돌 — git status 확인"; exit 1; }
git push -q
echo "[+] GitHub 에 올렸습니다: $(git log -1 --format='%h %s')"
echo "    서버에서: cd ~/Pre-Determined_Rehandle_v2/ver2 && bash deploy/update.sh"
