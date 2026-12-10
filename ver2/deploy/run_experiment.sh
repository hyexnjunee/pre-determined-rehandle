#!/usr/bin/env bash
# ============================================================
# [ver2] MIP 실험을 서버에서 백그라운드로 돌린다 (SSH 를 끊어도 계속)
#
#   bash deploy/run_experiment.sh 이름 [run_mip.py 옵션...]
#
# 예)
#   bash deploy/run_experiment.sh syn1h_main --set data/syn1h --workers 4 --threads 4
#   bash deploy/run_experiment.sh syn1h_m    --set data/syn1h --rules type --m 1,2,3 --H 1200 --workers 4 --threads 4
#
# 결과: results/이름.csv (한 줄씩 바로 저장)      로그: results/이름.log
# 진행: tail -f results/이름.log    멈춤: tmux kill-session -t exp2-이름
# 같은 이름으로 다시 실행하면 CSV 에 이미 있는 설정은 건너뛰고 이어서 돈다.
# ============================================================
set -euo pipefail
NAME="${1:?실험 이름을 주세요 (예: syn1h_main)}"; shift
ENV_NAME="${ENV_NAME:-opt_env}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${ROOT}/results/${NAME}.csv"
LOG="${ROOT}/results/${NAME}.log"
mkdir -p "${ROOT}/results"
if command -v tmux >/dev/null 2>&1 && tmux has-session -t "exp2-${NAME}" 2>/dev/null; then
  echo "[!] exp2-${NAME} 이 이미 돌고 있습니다. (보기: tmux attach -t exp2-${NAME})"; exit 1
fi
[ -e "${OUT}" ] && echo "[i] ${OUT} 이 이미 있습니다 → 끝난 설정은 건너뛰고 이어서 돕니다."

CONDA_BASE="${CONDA_BASE:-$(conda info --base 2>/dev/null || true)}"
for c in "${CONDA_BASE}" "$HOME/miniconda3" "$HOME/anaconda3" "$HOME/miniforge3"; do
  [ -n "$c" ] && [ -f "$c/etc/profile.d/conda.sh" ] && CONDA_BASE="$c" && break
done
ARGS="$(printf '%q ' "$@")"
CMD="source ${CONDA_BASE}/etc/profile.d/conda.sh && conda activate ${ENV_NAME} && cd ${ROOT} && \
     PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 python experiments/run_mip.py --out ${OUT} ${ARGS}"

if command -v tmux >/dev/null 2>&1; then
  tmux new-session -d -s "exp2-${NAME}" "${CMD} 2>&1 | tee -a ${LOG}"
  echo "[+] tmux 세션 exp2-${NAME} 에서 시작했습니다."
else
  nohup bash -c "${CMD}" >> "${LOG}" 2>&1 < /dev/null &
  echo "[+] nohup 으로 시작했습니다 (PID $!)."
fi
echo "    진행: tail -f ${LOG}"
echo "    결과: ${OUT}"
