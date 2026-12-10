# ver2 — 협업 리핸들링 논문 작업 폴더

2026-12-09 정리. `Cooperative_Rehandling/` 이 논문 본체이고, `from_ver1/` 은 논문 작업에 필요한 자료만 ver1 에서 **복사**해 온 것이다. ver1 원본은 그대로 있다.

## 폴더

| 폴더 | 내용 | ver1 에서의 위치 |
|---|---|---|
| `협업리핸들링_Makespan원고_읽기자료_20261209.html` | Makespan 원고 읽기 자료 (절별 요약 카드 + 직역 전문, 용어는 영어 단어) | 2026-12-09 새로 만듦 (사본: ver1 `docs/`) |
| `Cooperative_Rehandling/` | 논문 원고 (`main.tex`, `main_makespan.tex`), 실험 · 검산 스크립트, 검토 문서. 손대지 않음 | (원래 위치에서 옮겨져 있었음) |
| `from_ver1/01_inputs/instance_sets/exp2026_3h` | 3시간 운영 구간 63개. 논문의 "투영된 운영 구간" 입력 | `web/data/instance_sets/` |
| `from_ver1/01_inputs/instance_sets/exp2026_1h` | 위 구간의 첫 1시간 (2026-12-08 MIP 계산 시간 실험용) | `web/data/instance_sets/` |
| `from_ver1/01_inputs/notes/` | 실험 세트 · 작업 레코드 · 처리시간 추정의 설명과 요약 표 (원자료는 없음) | `analysis/exp_sets_2026`, `job_records`, `time_params` |
| `from_ver1/02_model/` | MIP 노트북과 수식 정리 (`model_formulation_swap.md`, `experiment_mip_spec.md` 등) | `model/` |
| `from_ver1/03_code/web/` | MIP · 휴리스틱 · 롤링 코드 (`app/methods/`), 실험 스크립트 (`experiments/`), 테스트 | `web/` (화면 파일 · 실행 결과 제외) |
| `from_ver1/04_results/mip_time/` | MIP 계산 시간 실험 결과 (1시간 세트, 리핸들 수별 세트) | `web/experiments/out/` |
| `from_ver1/04_results/exp3h_all/` | 3시간 63구간 전체 실험의 결과 표와 보고서 | `web/experiments/out/exp3h_all/` |
| `from_ver1/04_results/mip_complexity/` | 모형 크기 · 부분 문제 풀이 시간 측정 | `analysis/mip_complexity/` |
| `from_ver1/05_docs/` | 논문이 인용하는 세미나 자료, 최종 발표, 모형 · 협업 규칙 · 휴리스틱 설명 | `docs/`, ver1 맨 위 |

## ver2 새 작업 (2026-12-10 ~)

연구 가정: 목적은 makespan, 같은 유형끼리는 순서 고정, 유형이 다른 작업끼리만 순서 조정(추월 상한 m), 리핸들 협업. 자세한 내용은 `docs/model_v2.md`.

| 폴더 | 내용 |
|---|---|
| `model/mip_v2.py` | ver2 MIP (ver1 보완 ver 노트북을 함수로 옮기고 유형 기준 조정 · 추월 상한 · 2단계 목적 추가) |
| `experiments/make_data.py` | 합성 인스턴스 생성 (혼잡도 4 × 리핸들 2 × 시드 5) |
| `experiments/run_mip.py` | 실험 실행기 (협업 × 순서 규칙 × H, CSV 로 저장, 이어 돌리기) |
| `data/syn1h/` | 합성 1시간 인스턴스 40개 |
| `tests/test_mip_v2.py` | ver1 노트북과의 일치, 규칙 간 대소 관계, 독립 검증 |
| `analysis/dual_cycle/` | 실제 63구간에서 적하 · 양하를 섞을 기회와 혼잡도별 효과 (해측 크레인 단독 계산) |
| `web/` | ver1 양식의 웹, 모델은 ver2 MIP 6개. `python web/run_server.py` → http://127.0.0.1:8767 |
| `deploy/` + `SERVER.md` | 연구실 서버에서 웹을 계속 켜 두고 실험 돌리기 (ver1 과 같은 방식, 포트 8767) |
| `docs/model_v2.md` | 가정, 바뀐 식, 데이터, 실행 방법 |

## 논문 스크립트에 입력 넘기기

`Cooperative_Rehandling/연구검토와_재현방법.txt` 6절의 INPUT 은 이제 아래 경로다 (`Cooperative_Rehandling/` 안에서 실행할 때).

```
python -B audit/field_profile.py "../from_ver1/01_inputs/instance_sets/exp2026_3h"
python -B audit/projected_windows.py "../from_ver1/01_inputs/instance_sets/exp2026_3h" --limit 3
python -B audit/field_objectives.py "../from_ver1/01_inputs/instance_sets/exp2026_3h" --limit 30 --out audit/field_rerun_30s.json
```

## 가져오지 않은 것 (필요하면 ver1 에서)

- 원본 데이터 `data/` (333 MB), 분석 캐시와 작업 레코드 원자료 `analysis/` (833 MB): 실험 세트를 다시 만들 때만 필요
- 다른 실험 세트 (`exp2026_5h`, `real2026_*`, `rolling*`, `scale2026*`, `loading10h`): 논문은 3시간 세트만 쓴다
- 웹 화면 파일 (`web/app/static`), 웹 실행 기록 (`web/data/runs`, `realcache`), 서버 배포 (`deploy/`, `SERVER.md`), 서버 실행 기록 (`results/runs`)
- 예전 발표 자료와 중간 버전 문서 (`docs/` 의 나머지)

## 주의

- `from_ver1/03_code/web` 은 참고용 사본이다. 실험 세트 · 실행 결과 폴더가 빠져 있어 웹 서버는 이 사본으로 띄우지 말고 ver1 에서 띄운다.
- `from_ver1/` 의 파일을 고치면 ver1 과 달라진다. 코드를 고칠 때는 어느 쪽이 기준인지 먼저 정한다.
