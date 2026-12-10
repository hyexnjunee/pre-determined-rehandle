# ver2 를 연구실 서버에서 돌리기

ver1 과 같은 방식이다 (`ver1/SERVER.md`). 같은 서버 10.92.62.51 · 같은 conda 환경 `opt_env` 를 쓰고,
ver1 과 같이 돌 수 있게 **포트 8767 · tmux 세션 `rehandle2` · 실험 세션 `exp2-이름`** 을 쓴다 (ver1 은 8766 · `rehandle` · `exp-이름`).
서버 폴더는 `~/Pre-Determined_Rehandle_v2` (새로 clone 한 것), 명령은 모두 그 안의 `ver2/` 에서 실행한다.

## 처음 한 번 (서버)

```
git clone https://github.com/hyexnjunee/pre-determined-rehandle.git ~/Pre-Determined_Rehandle_v2
cd ~/Pre-Determined_Rehandle_v2/ver2
conda activate opt_env
python tests/test_mip_v2.py          # "모두 통과"
```

## 웹을 계속 켜 두기

| 하려는 것 | 명령 (`ver2/` 안에서) |
|---|---|
| 켜기 (SSH 를 끊어도 계속) | `bash deploy/start.sh` |
| 주소 · 상태 · 돌고 있는 실험 보기 | `bash deploy/status.sh` |
| 끄기 | `bash deploy/stop.sh` |
| 서버 재부팅 뒤 자동으로 켜기 | `bash deploy/install_autostart.sh` (해제 `--remove`) |
| 콘솔 보기 | `tmux attach -t rehandle2` (나올 때 Ctrl-b d) |

접속: `http://10.92.62.51:8767/?token=…` (주소는 `status.sh` 가 보여 준다). 나만 쓰려면 `SHARE=0 bash deploy/start.sh`.

## 실험 돌리기 (백그라운드)

```
bash deploy/run_experiment.sh syn1h_main --set data/syn1h --workers 4 --threads 4
bash deploy/run_experiment.sh syn1h_m    --set data/syn1h --rules type --m 1,2,3 --H 1200 --workers 4 --threads 4
tail -f results/syn1h_main.log
```

결과는 `results/이름.csv` 에 한 줄씩 저장된다. 끊기면 같은 명령을 다시 실행한다 (끝난 설정은 건너뜀).

## 코드를 고쳤을 때

```
# Mac
bash ver2/deploy/push.sh "무엇을 바꿨는지"
# 서버
cd ~/Pre-Determined_Rehandle_v2/ver2 && bash deploy/update.sh     # git pull + 웹이 켜져 있으면 다시 띄움
```

돌고 있는 실험은 시작할 때의 코드로 끝까지 간다.

## 결과 가져오기 (Mac 에서)

`results/` 는 GitHub 에 올리지 않는다.

```
rsync -av hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle_v2/ver2/results/ ~/workspace/2026/Pre-Determined_Rehandle/ver2/results/
```
