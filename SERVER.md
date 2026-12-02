# 연구실 서버에서 돌리기 (Pre-Determined Rehandle)

crane-bench(`Web_crane_scheduling`)를 올렸던 것과 같은 방식입니다.
같은 서버 **10.92.62.51** (가온관 619호, 내부망), 같은 계정 · 같은 conda 환경(`opt_env`) · 같은 Gurobi 라이선스를 씁니다.
둘이 같이 돌 수 있도록 이 프로젝트는 **포트 8766 · tmux 세션 `rehandle`** 을 씁니다 (crane-bench 는 8765 · `cranebench`).

```
 Mac (~/workspace/2026/Pre-Determined_Rehandle)
   │  ① Mac: bash deploy/push.sh "메시지"  →  GitHub (private: hyexnjunee/pre-determined-rehandle)
   │  ② 서버: bash deploy/update.sh (git pull + 웹 재시작)
   ▼
 서버 ~/Pre-Determined_Rehandle
   ├─ web/      웹 (bash deploy/start.sh → http://10.92.62.51:8766)
   │   └─ experiments/out/   실험 결과 (bash deploy/run_experiment.sh …)
   ├─ model/    노트북 (협업 · 비교군 MIP 원본)
   └─ deploy/   서버용 스크립트
```

올라가는 것: `web/`(코드 · 테스트 · 실험 스크립트 · 5시간 실험 세트), `model/`, `docs/`, `deploy/`, `analysis/instance_candidates/`.
**올라가지 않는 것**: 동원 원본 CSV(`data/`), 분석 산출물(`analysis/` 나머지), 웹 실행 결과 · 캐시(`web/data/runs`, `realcache`), PDF.
롤링 실험은 원본 데이터 없이 돌아갑니다 (인스턴스는 생성기 · 실험 세트).

---

## 1. GitHub 연결 (최초 1회) — 이후 코드 업데이트는 전부 git 으로

crane-bench 와 같은 계정(`hyexnjunee`) · 같은 Personal Access Token 을 씁니다.
crane-bench 때 Mac 은 키체인, 서버는 `credential.helper store` 로 토큰을 저장해 두었으니 다시 입력할 일은 거의 없습니다
(토큰이 classic 이고 `repo` 권한이면 새 저장소에도 그대로 됩니다. fine-grained 토큰이면 새 저장소를 권한에 추가 — GIT_GUIDE.md).

**① GitHub** — https://github.com/new → 이름 `pre-determined-rehandle` · **Private** · README 등 아무것도 체크하지 않고 생성

**② Mac**

```bash
cd ~/workspace/2026/Pre-Determined_Rehandle
git init -b main
git add .
git status            # 약 100개 파일. data/ · analysis 큰 CSV · pdf · web/data/runs 결과가 없어야 정상 (.gitignore)
git commit -m "Pre-determined rehandle: 협업 모델 · 롤링 호라이즌 · 5시간 실험 세트 · 서버 배포"
git remote add origin https://github.com/hyexnjunee/pre-determined-rehandle.git
git push -u origin main
```

**③ 서버** — 이미 rsync 로 올린 폴더를 그대로 git 저장소로 바꿉니다 (서버에서 돌린 결과 · 토큰은 그대로 남음)

```bash
cd ~/Pre-Determined_Rehandle
git init -b main
git remote add origin https://github.com/hyexnjunee/pre-determined-rehandle.git
git fetch origin
git reset origin/main                       # 이력 연결 (서버에서 돌린 결과 · 토큰은 git 이 안 건드림)
git checkout -- .                           # 코드 파일을 GitHub 판으로 맞춤 (rsync 때 빠진 .gitignore · push.sh · update.sh 도 생김)
git branch --set-upstream-to=origin/main main
git status                                  # "nothing to commit, working tree clean" 이면 끝
```

> 처음부터 새로 받는 경우는 `git clone https://github.com/hyexnjunee/pre-determined-rehandle.git ~/Pre-Determined_Rehandle`.

### 이후 코드 업데이트 (매번)

```bash
# Mac
cd ~/workspace/2026/Pre-Determined_Rehandle && bash deploy/push.sh "무엇을 바꿨는지"
# 서버
cd ~/Pre-Determined_Rehandle && bash deploy/update.sh      # git pull + 웹이 켜져 있으면 다시 띄움
```

`update.sh` 는 돌고 있는 실험(tmux `exp-*`)은 건드리지 않습니다 (실험은 시작할 때의 코드로 끝까지 감).
서버에서는 코드를 직접 고치지 마세요 — 고칠 일은 Mac 에서 고쳐 push 하면 충돌이 생기지 않습니다.

### (참고) git 없이 rsync 로 올리기 — 처음 올릴 때 쓴 방법

```bash
cd ~/workspace/2026/Pre-Determined_Rehandle
rsync -avR --delete --exclude '__pycache__' --exclude '.DS_Store' --exclude '.ipynb_checkpoints' \
  --exclude 'web/data/runs/' --exclude 'web/data/realcache/' --exclude 'web/data/instances/' \
  --exclude 'web/data/.access_token' --exclude 'web/data/server.*' --exclude 'web/experiments/out/' \
  --exclude 'analysis/instance_candidates/out/' --exclude '*.pdf' \
  web model docs deploy SERVER.md README.md analysis/instance_candidates \
  hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/
```

git 으로 바꾼 뒤에는 쓰지 마세요 (서버의 `.git` 과 어긋날 수 있음).

---

## 2. 서버 환경 (crane-bench 를 이미 세팅했다면 거의 할 일 없음)

```bash
ssh hyeonjun@10.92.62.51            # 또는 ssh lab
cd ~/Pre-Determined_Rehandle
bash deploy/setup_env.sh            # opt_env 재사용 + matplotlib · gurobipy 확인 → 자동으로 진단
```

진단(`python deploy/check_env.py`)이 확인하는 것:
1. 파이썬 · 코어 수  2. matplotlib  3. **Gurobi 크기 제한 없는 라이선스인지** (6000 변수 모델을 실제로 풀어 봄)
4. 노트북 · 방법 7개 · 5시간 실험 세트 43개 · 롤링 한 번 실행

> 5시간 인스턴스(작업 52~109개, rehandle ~90개)의 협업 MIP 는 **크기 제한 라이선스로는 안 풀립니다.**
> crane-bench 때 받은 `~/gurobi.lic` 가 같은 계정에 있으면 그대로 쓰입니다. 라이선스 종류는 crane-bench `SERVER.md` 3절.

---

## 3. 웹 띄우기

```bash
bash deploy/start.sh                 # 내부망 공개 + 토큰, tmux 세션 'rehandle' (SSH 끊어도 유지)
bash deploy/status.sh                # 실행 여부 · 접속 주소 · 돌고 있는 실험
bash deploy/stop.sh                  # 종료
SHARE=0 bash deploy/start.sh         # 나만 (VS Code PORTS 탭으로 열기)
bash deploy/install_autostart.sh     # 재부팅 후 자동 시작 (해제: --remove)
```

접속: `http://10.92.62.51:8766/?token=…` (주소는 `status.sh` 가 보여줌). 학교 밖에서는 VPN 필요.
웹의 MIP 자원 상한은 환경 변수로 (기본 16 스레드):

```bash
CRANEBENCH_DEFAULT_THREADS=16 CRANEBENCH_MAX_THREADS=32 CRANEBENCH_MAX_TIME_LIMIT=7200 bash deploy/start.sh
```

---

## 4. 실험 돌리기 (백그라운드, SSH 끊어도 계속)

```bash
bash deploy/run_experiment.sh 이름 [run_rolling.py 옵션…]
tail -f web/experiments/out/이름.log          # 진행
tmux kill-session -t exp-이름                  # 멈춤 (끝난 인스턴스까지는 results_partial.csv 에 남음)
```

`--workers N` 이면 인스턴스 N 개를 동시에, MIP 는 각각 `--threads T` 스레드 → **총 코어 ≈ N × T**.
서버는 128코어 · 256스레드지만 랩실 공용이니 평소 **64 안팎**으로 쓰세요 (`htop` 으로 다른 사람 사용량 확인).

추천 실험 (5시간 세트 43개):

```bash
# ① 휴리스틱: AGV 정보 시간 H × 작업 투입 방식 — 빠름 (수십 분)
bash deploy/run_experiment.sh set5h_heur --set rolling5h --agv-info 0,15,30,60,120 --replan event,15,30,60 \
     --workers 32 --threads 1

# ② MIP 상한 · 롤링 협업 MIP — 오래 걸림 (정적 MIP 인스턴스당 최대 30분)
bash deploy/run_experiment.sh set5h_mip --set rolling5h --mip --agv-info 60 --replan event,30 \
     --workers 8 --threads 8 --mip-time 1800 --replan-time 60

# ③ 극단 세트만 먼저 빠르게 확인
bash deploy/run_experiment.sh ext_mip --set rolling5h --set-group 극단 --mip --agv-info 60 --replan 30 \
     --workers 8 --threads 8 --mip-time 600 --replan-time 30
```

결과 폴더 `web/experiments/out/이름/`: `report.md`(표) · `summary.csv`(조건별 평균) · `results.csv`(인스턴스 × 방법) · `config.json` · `instances/`.

---

## 5. 결과 가져오기 (Mac 에서)

### GitHub 로 (2026-11-03~)

```bash
# 서버 — 끝난 결과를 results/ 로 모아 GitHub 에 올림 (이름으로 고르려면 "새 정보마다" 처럼 글자 하나)
cd ~/Pre-Determined_Rehandle && bash deploy/push_results.sh
# Mac — 받기
cd ~/workspace/2026/Pre-Determined_Rehandle && bash deploy/pull.sh
```

- 올라가는 것: 웹 결과 보관함의 `run.json`(끝난 실행만, 그림 · 로그 뺌) → `results/runs/`, 실험 폴더의 `report.md · summary.csv · results.csv · config.json` → `results/experiments/`, 목록 `results/INDEX.md`
- 실데이터 실행(동원 원본에서 만든 인스턴스)은 기본으로 뺌. 외부 반출이 허용된 것을 확인했으면 `WITH_REAL=1 bash deploy/push_results.sh`
- 서버가 GitHub 에 커밋을 올리므로 Mac 의 `push.sh` 는 push 전에 `git pull --rebase` 를 함 (results/ 만 바뀌니 충돌 없음)
- push 가 403 으로 막히면 서버 토큰에 쓰기 권한이 없는 것 → 아래 rsync 를 쓰거나 토큰에 Contents: Read and write 추가

### rsync 로 (GitHub 를 거치지 않음)

```bash
cd ~/workspace/2026/Pre-Determined_Rehandle/web/experiments/out
rsync -av hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/experiments/out/ ./
# 웹에서 돌린 실행(결과 보관함)도 가져오려면
rsync -av hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/runs/ ../../data/runs/
```

---

## 6. (선택) 실데이터 가져오기 기능까지 서버에서 쓰려면

웹의 "실데이터 가져오기" 는 동원 원본 CSV(`data/`, 약 300 MB)가 필요합니다. **외부 반출이 허용된 범위인지 먼저 확인**한 뒤:

```bash
rsync -av ~/workspace/2026/Pre-Determined_Rehandle/data/ hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/data/
```

`deploy/start.sh` 는 `~/Pre-Determined_Rehandle/data` 가 있으면 자동으로 씁니다. 롤링 실험에는 필요 없습니다.

---

## 7. 코드를 고쳤을 때

1절 "이후 코드 업데이트": Mac `bash deploy/push.sh "메시지"` → 서버 `bash deploy/update.sh`.

---

## 8. 실험 세트 — 지금 실험 exp2026 (2026-11-26) · 참고 real2026 (2026-11-06)

### 8.1 지금 실험: exp2026 — 작업 레코드 · 바쁜 달 2026-07 ~ 09 + 한가한 달 대조 · BK 포함 / 본 작업만 나란히

63구간 × 3시간 · 5시간 = 126개씩 (L1 9 · L2 10 · L3 10 · L4 10 · R 12 바쁜 달, Q 12 한가한 달). 작업마다 q · a · r · a_known 포함.
**데이터는 한 벌** (2026-11-26 합침): 본 작업 + **크레인을 쓸 수 없는 시간 BK** — 그 크레인이 구간 안에서 한 모형 밖 이동
(본 작업에 안 붙은 AH · RH, BTB MO · MI) 을 실제 기록대로. 정해진 순서의 실제 자리 · 실제 시작 이후 · 실제 처리시간 · 트럭 대기 없음 · 간섭 계산 안 함.
크레인 시간의 약 29 % (3h) · 30 ~ 33 % (5h) 가 BK.
**'본 작업만' 시뮬레이션은 따로 만들지 않고 실행할 때 BK 를 뺀다** — 웹 실행 옵션 `BK 포함 / 본 작업만 / 둘 다` (기본 둘 다 → 같은 표 · Gantt 에 나란히),
실험 스크립트 `--bk both` (기본, 행에 `bk` 열 · report.md 에 'BK 포함 vs 본 작업만' 표), 노트북 `USE_BK = False`.
본 작업 집기 · 놓기는 **구간마다 · 크레인마다** 그 구간 기록에서 역산한 값 (2026-12-01, `params.pick_sc` · `drop_sc` · `pick_lc` · `drop_lc`, 인스턴스 메모에 값이 적혀 있음).
규칙 LS 점검 (롤링, BK 포함): 협업 없음의 실제 기록 대비 3h −2.3 % · 5h +1.6 % (구간별 오차 크기 평균 14 · 16 %p), 협업 효과 7.3 · 9.8 %.
고른 기준과 첫 확인: `analysis/exp_sets_2026/README.md` (Mac). 동원 파생물이라 **GitHub 에 없다** → Mac 에서 만들어 rsync.

```bash
# Mac — 세트 만들기 (analysis/job_records 필요, 약 1분) → 서버로 (--delete: 서버의 옛 파일 정리)
cd ~/workspace/2026/Pre-Determined_Rehandle && python3 web/experiments/make_record_sets.py all
rsync -av --delete web/data/instance_sets/exp2026_3h web/data/instance_sets/exp2026_5h \
      hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/
# 서버 — 예전 두 판 중 BK 판 폴더는 이제 안 씀
rm -rf ~/Pre-Determined_Rehandle/web/data/instance_sets/exp2026u_3h ~/Pre-Determined_Rehandle/web/data/instance_sets/exp2026u_5h
```

구간별 집기 · 놓기 값만 다시 뽑을 때 (`analysis/time_params/moves.parquet` 가 있어야 함): `python3 analysis/time_params/s4_window_params.py` → `python3 web/experiments/make_record_sets.py build`.
공통 값으로 만들려면 `build --common-time`.

**세트를 다시 보낸 뒤에는 인스턴스 목록의 옛 사본을 지운다.** 웹에서 세트를 "목록에 저장" 했거나 세트 인스턴스로 실행한 적이 있으면 `web/data/instances/exp2026_*.json` 에 그때의 사본이 남아 있고,
rsync 는 이 사본을 바꾸지 않는다 (2026-11-30 에 옛 사본으로 실행된 적이 있음). 지난 실행 기록은 각자 인스턴스를 품고 있어 그대로 열린다.

```bash
# 서버 — 지금 세트와 내용이 다른 exp2026 사본만 삭제
cd ~/Pre-Determined_Rehandle && python3 deploy/clean_set_copies.py
```

**MIP 계산 시간 세트 scale2026 (2026-12-01)** — 본 작업 수 N = 10 ~ 100 으로 자른 46개 (`exp2026_5h` 의 구간 6개에서, web/README.md). 이것도 동원 파생물이라 rsync 로 보낸다.

```bash
# Mac — exp2026_5h 에서 잘라 만들기 (몇 초) → 서버로
cd ~/workspace/2026/Pre-Determined_Rehandle && python3 web/experiments/make_scale_sets.py
rsync -av --delete web/data/instance_sets/scale2026 hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/
# 서버 — 모델 A0 · A · B · C · D 를 인스턴스마다 시간 제한까지 (행마다 본 작업 수 · 변수 수 · 계산 시간 · gap)
cd ~/Pre-Determined_Rehandle && python3 web/experiments/bench_mip.py time --sets scale2026 --k all --models A0,A,B,C,D \
    --time-limit 900 --threads 16 --out web/experiments/out/mip_time_scale.csv
# 보고서 (돌리는 중에도 가능, 그때까지 끝난 것만): 모델별로 최적해를 구한 본 작업 수 · N 별 계산 시간 그림 · 구간 × N 표 · 목적함수 값
#   → mip_time_scale_report.html + mip_time_scale_summary.csv (화면에도 요약). Gurobi 없는 Mac 에서는 mip_time_report.py <CSV>
python3 web/experiments/bench_mip.py report --out web/experiments/out/mip_time_scale.csv
```

결과는 `--out` 의 CSV 한 개 (인스턴스 하나가 끝날 때마다 다시 씀), 웹 결과 보관함에는 들어가지 않는다. 한 번에 하나씩 순서대로 풀고 기본은 BK 포함 · 본 작업만 둘 다라
46 × 2 × 모델 5개 = 460번이다. 큰 인스턴스는 시간 제한까지 가므로 `tmux` 안에서 돌리고, 먼저 `--bk bk --time-limit 300` 으로 한 번 훑어보는 편이 낫다.
ssh 가 끊기면 실행도 같이 죽는다 (2026-12-02 에 89 / 460 에서 멈춤). 결과는 모델 하나가 끝날 때마다 저장되므로 같은 명령에 `--resume` 을 붙이면 끝난 것은 건너뛰고 이어서 푼다.
`--resume` 없이 같은 `--out` 으로 다시 돌리면 예전 파일은 `<이름>_prev_<시각>.csv` 로 옮겨지고 처음부터 시작한다.

```bash
# 서버 — tmux 안에서 이어 돌리기 (나올 때 Ctrl-b d, 다시 볼 때 tmux attach -t mip)
tmux new -s mip
cd ~/Pre-Determined_Rehandle && python3 web/experiments/bench_mip.py time --sets scale2026 --k all --models A0,A,B,C,D \
    --time-limit 900 --threads 16 --out web/experiments/out/mip_time_scale.csv --resume
```

Mac 으로 가져오기: `rsync -av hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/experiments/out/mip_time_scale*.csv .`

**리핸들 수 기준 세트 scale2026r (2026-12-02)** — scale2026 결과에서 최적 여부는 본 작업 수보다 리핸들 수가 갈랐다 (web/README.md).
리핸들 수를 목표 R = 4 ~ 32 로 맞춰 구간 10개에서 뽑은 76개. 서버에 tmux 가 없으므로 `nohup` 으로 띄운다 (ssh 가 끊겨도 계속 돈다).

```bash
# Mac — 만들기 → 서버로
cd ~/workspace/2026/Pre-Determined_Rehandle && python3 web/experiments/make_scale_sets.py --by rehandles
rsync -av --delete web/data/instance_sets/scale2026r hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/
# 서버 — 협업 · 교환만 · 협업 + 교환, BK 포함만 (76 × 3 = 228번, 6 ~ 8시간)
cd ~/Pre-Determined_Rehandle
nohup python3 web/experiments/bench_mip.py time --sets scale2026r --k all --bk bk --models B,C,D \
    --time-limit 300 --threads 16 --out web/experiments/out/mip_time_scale_r.csv --resume \
    > web/experiments/out/mip_time_scale_r.log 2>&1 &
tail -f web/experiments/out/mip_time_scale_r.log        # 진행 보기 (Ctrl+C 로 나와도 실험은 계속)
# Mac 으로 가져오기
scp "hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/experiments/out/mip_time_scale_r*" ~/workspace/2026/Pre-Determined_Rehandle/web/experiments/out/
```

`exp2026_5h` 를 다시 만들면 `make_scale_sets.py` 도 (`--by rehandles` 까지) 다시 돌려 보낸다 (잘라 온 원본이 바뀌므로).

웹 실행 탭 "실험 세트" 의 "지금 실험" 줄에 exp2026 3시간 · 5시간이 보이고 3시간이 기본으로 열린다. 아래 명령은 모두 `--bk both` 가 기본이라
한 번에 두 시뮬레이션을 돌린다 (시간 두 배). 하나만이면 `--bk bk` 또는 `--bk main`. 실험 MIP 키 (docs/experiment_mip_spec.html 2.2):
A0 `full_base` · `roll_base`, A `full_coopoff` · `roll_coopoff`, B `full_coop` · `roll_coop`, C `full_swaponly` · `roll_swaponly`, D `full_swap` · `roll_swap`.

```bash
# 서버 — E1 정적 S0 (3시간, 적하 리핸들은 AGV 도착 30분 전부터)
bash deploy/run_experiment.sh exp3h_E1 --set exp2026_3h --methods full_base,full_coopoff,full_coop,full_swaponly,full_swap \
     --agv-info 30 --swap-window 2 --workers 8 --threads 8 --mip-time 600 --bk both
# E2 롤링 S1 (H30) — 3시간 · 5시간
bash deploy/run_experiment.sh exp3h_E2S1 --set exp2026_3h --methods roll_base,roll_coopoff,roll_coop,roll_swaponly,roll_swap \
     --agv-info 30 --swap-window 2 --replan event --workers 8 --threads 8 --replan-time 10 --bk both
bash deploy/run_experiment.sh exp5h_E2S1 --set exp2026_5h --methods roll_base,roll_coopoff,roll_coop,roll_swaponly,roll_swap \
     --agv-info 30 --swap-window 2 --replan event --workers 8 --threads 8 --replan-time 10 --bk both
# 휴리스틱 (solver 없음, 빠름) — 고정 순서 · 협업 없음 기준 + 규칙 LS
bash deploy/run_experiment.sh exp3h_rls --set exp2026_3h --methods roll_nohelp,roll_rls,roll_rlsswap,full_nohelp,full_rls,full_rlsswap,full_rlsswaponly \
     --agv-info 30 --swap-window 2 --workers 16 --threads 1 --rls-time 60 --bk both
# E3 크기별 측정 (--k = 본 작업 수, 사이의 BK 는 함께)
cd web && python experiments/bench_mip.py time --sets exp2026_3h --bk both --k 6,8,12 --windows 2 --models A0,A,B,C,D --time-limit 60 --threads 16 \
     --out experiments/out/exp3h_E3.csv
```

- 한 묶음만 먼저 (예산 확인): `--set-group L4` 또는 `R` · `Q`
- E2 S2 (데이터 기반 정보 공개)는 롤링 코드 ③ 을 고친 뒤 (`meta.timing` 의 r · a_known 을 씀)
- 시간 어림: E1 6 ~ 14시간, E2 S1 6 ~ 8시간 (docs/experiment_mip_spec.html 7절)

### 8.2 참고: real2026 (2025-02 ~ 2026-09, 보완 ver 비교 실험 2026-11-06)

동원 2차 데이터(2025-02 ~ 2026-09)에서 뽑은 인스턴스 104개 (3시간 52 · 5시간 52, 만드는 법 `analysis/instance_sets_2026/README.md`).
동원 파생물이라 **GitHub 에 없다** (`.gitignore`) → Mac 에서 세트를 설치해 rsync 로 보낸다.

```bash
# Mac — 세트 설치 (analysis/instance_sets_2026/out → web/data/instance_sets/real2026_3h · real2026_5h)
#   (2026-11-06 (2) 실제 기록 항목을 늘려 다시 만듦 — 전에 보냈어도 아래 rsync 를 한 번 더)
cd ~/workspace/2026/Pre-Determined_Rehandle && python3 web/experiments/make_real_sets.py
# Mac → 서버 (학교 밖이면 VPN)
rsync -av web/data/instance_sets/real2026_3h web/data/instance_sets/real2026_5h \
      hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/
```

웹 실행 탭 "실험 세트" 에 두 세트가 보인다 (파일이 없으면 "인스턴스 파일이 없습니다" 안내만).

```bash
# 서버 — ① 3시간: MIP 네 가지 + 보완 ver 세 가지 (교환만 · 협업+교환 · 롤링 협업+교환)
#   기본: AGV 정보 60분 전 · 적하끼리도 교환 가능 (적하 고정과 비교하려면 같은 명령에 --swap-fixed-ld 를 붙여 이름만 바꿔 한 번 더)
bash deploy/run_experiment.sh real3h_mip --set real2026_3h --mip-only --swap --swap-window 2 \
     --replan event --workers 8 --threads 8 --mip-time 900 --replan-time 10
# ② 3시간 휴리스틱 · AGV 정보 시간 민감도 (빠름)
bash deploy/run_experiment.sh real3h_heur --set real2026_3h --agv-info 30,60,90 --workers 16 --threads 1
# ②′ 규칙 기반 지역탐색 (2026-11-09) — MIP 와 같은 세트에서 비교 (solver 없음, 코어 1개씩)
bash deploy/run_experiment.sh real3h_rls --set real2026_3h --rls --methods roll_nohelp,roll_rls,roll_rlsswap,full_nohelp,full_rls,full_rlsswap,full_rlsswaponly \
     --workers 16 --threads 1 --rls-time 60
# ③ 5시간 (오래 걸림)
bash deploy/run_experiment.sh real5h_mip --set real2026_5h --mip-only --swap --swap-window 2 \
     --replan event --workers 8 --threads 8 --mip-time 1800 --replan-time 10
```

- **실제 기록과 비교**: 결과 `report.md` 아래에 "실제 기록과 비교 (실데이터 인스턴스)" 표 — 방법마다 트럭 대기 합 · AGV · 외부트럭 · makespan 을
  같은 구간의 실제 값과 나란히 (실제 대비 % = (방법 − 실제) / 실제, 음수 = 실제보다 적음). 인스턴스별은 `results.csv` 의 `actual_*` · `vs_actual*` 열

- 한 묶음만 먼저: `--set-group L1` (L1 · L2 · L3 · L4 · R)
- 방법 키: `full_base`(비교군) · `full_coop`(협업) · `full_swaponly`(교환만) · `full_swap`(협업+교환) · `roll_base` · `roll_coop` · `roll_swap`
- 시간 어림 (최악, 제한을 다 쓸 때): ① 52개 × 정적 MIP 4개 × 900 s ÷ 8 ≈ 6.5시간 + 롤링. 보통은 훨씬 짧다 (3시간 구간 본 작업 30~70개)
- **결과는 GitHub 로 올라가지 않는다**: `push_results.sh` 는 실데이터 실험 폴더(`--set real…` · `--instance-files`)를 기본으로 뺀다.
  Mac 으로는 5절 rsync 로 가져온다 (`web/experiments/out/`)

