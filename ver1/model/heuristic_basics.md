# 휴리스틱 알고리즘 기본기: 우리 문제로 배우기 (2026-11-10)

그림 정리: `docs/heuristic_basics.html`. 우리 휴리스틱: `model/heuristic_design.md`, 코드 `web/app/methods/rule_ls.py`.

**한 줄 요약**: 좋은 휴리스틱 = 좋은 표현 + 빠른 평가 + 문제 구조를 쓴 이웃 + 갇히지 않는 장치 + 정직한 실험.
메타휴리스틱 이름(GA, SA …)을 고르는 것은 마지막 단계.

## 0. 층으로 보기
| 층 | 하는 일 | 대표 | 우리 코드 |
|---|---|---|---|
| 메타휴리스틱 | 지역 최적에서 빠져나오기 | ILS · LNS · SA · Tabu | ILS 30번 (`ils_rounds`) |
| 개선형 (지역탐색) | 이웃 · 델타 평가 · 후보 줄이기 | swap · insert · 임계 경로 | 넘기기 · 되돌리기 · 블록 이동, 지연 전파 점수 |
| 구성형 | 처음 해 | 디스패칭 · 탐욕 · 삽입 | 무지원(현장 순서) · v2 |
| 표현 · 디코더 | 해를 어떻게 적고 시각으로 바꾸나 | 간접 표현 · semi-active · SGS | 크레인별 목록 → `window_rule.decode` |

## 1. 왜 휴리스틱인가
- 크레인 하나만 봐도 $1|r_j|\sum C_j$ 는 강 NP-hard. 우리는 크레인 두 대 + 간섭 + rehandle 배정
- MIP 는 정답 기준이지만 느림. 롤링은 몇 초 안에 다시 정해야 함
- 잃는 것 = 최적 보장 → 항상 **품질(MIP 최적 · 하한 대비 gap)** 과 **시간** 두 축으로 평가
- 용어: 정확해법(MIP) · 휴리스틱(v1/v2, LonRem/RemReq) · 메타휴리스틱(ILS) · 매스휴리스틱(롤링 협업 MIP) · gap/RPD

## 2. 표현과 디코더 (가장 먼저 정할 것)
- 직접 표현(시각) vs **간접 표현(순서) + 디코더** — 스케줄링의 기본
- **semi-active** = 순서를 안 바꾸고는 앞당길 수 없는 스케줄 (= 가장 이른 시작). 목적이 시각에 대해 줄지 않으면 이 중에 최적이 있음
- **active · non-delay**: non-delay (할 수 있으면 놀리지 않음) 만 보면 "일부러 기다리는" 최적해를 놓칠 수 있음
  (예: 긴 A 를 바로 시작하면 곧 온 짧은 B 가 기다림 — B 를 기다렸다 먼저 하면 합 13 → 10)
- **schedule generation scheme**: serial / parallel (Kolisch & Hartmann). 우리 디코더는 parallel 에 가깝고 간섭 때 rollout
- **완전성**: 목록만으로는 간섭 순서 $z$ 를 다 못 담음 → MIP 해 목록을 디코더에 넣어도 0~17 % 나쁨
- 연습 2: `decode` 를 `rollout=False/True` 로 비교

## 3. 구성형 (처음 해)
- 디스패칭 규칙 FCFS · SPT · EDD · ATC / 탐욕 / 삽입(cheapest insertion, regret) / 분해(롤링 = 시간 분해)
- 우리: 현장 = predetermined 순서, LonRem · RemReq (Carlo & Martínez-Acevedo 2015), v1/v2 = 탐욕, "넘기기"의 자리 고르기 = 삽입
- 구성형은 확정을 되돌리지 못함 (v2 가 seed 3 에서 무지원보다 나빴던 이유) → 구성형 → 개선형
- 연습 3: 크레인 하나 10작업, FCFS · SPT · "도착한 것 중 SPT" 비교

## 4. 지역탐색 (해 고치기)
| 설계 요소 | 선택지 | 우리 |
|---|---|---|
| 이동 | swap, insert, 2-opt, block move | 넘기기 · 되돌리기 (insert), 블록 1~K칸 |
| 이웃 크기 | 크면 좋은 해 많지만 느림 | 점수로 좁혀 상위 M=10 |
| 고르는 법 | first / best improvement | 상위 M 안에서 best |
| 평가 | 전체 vs 델타 평가 | 지연 전파 O(n) 어림 + 디코더 확정 + 캐시 |
| 후보 줄이기 | candidate list, 임계 경로 이웃 | R1 (대기열 없는 작업 제외) |
- 지역 최적 · 탐색 지형. 흔들기 없이 교환판 gap 11.6 % → 30번 흔들면 1.5 %
- 연습 4: `candidates` (M) 1 · 5 · 10 · 30 × `ils_rounds` 0 · 10 · 30 → gap · 시간 표

## 5. 메타휴리스틱
| 방법 | 핵심 | 우리 문제에 |
|---|---|---|
| ILS | 지역 최적에서 흔들기 → 다시 지역탐색 | 지금 씀 |
| LNS / ALNS | 크게 지우고 다시 짓기, 잘 되는 연산자를 더 자주 | 매우 잘 맞음: 시간창 지원 지우고 다시 넣기, repair 를 작은 MIP 로 하면 매스휴리스틱 |
| SA | 나쁜 이동도 확률 $e^{-\Delta/T}$ | 평가가 비싸면 느림 |
| Tabu | 최근 이동 금지, 임계 경로 이웃과 강함 (Nowicki & Smutnicki 1996) | 간섭 순서 이웃 넣을 때 |
| VNS | 작은 이웃 → 큰 이웃 | 우리 2단계(R6) 가 작은 VNS |
| GA | 집단 · 교차 · 변이 | 교차 설계가 까다로움, 비교용 |
- 고르는 기준: 평가 비용, 구조를 이웃에 넣을 수 있나, 파라미터 수 → 우리는 **ILS → LNS**
- 연습 5: $[t, t+30분]$ 지원을 지우고 점수 순으로 다시 넣는 LNS

## 6. 문제 구조 쓰기 (휴리스틱이 "수학적" 이 되는 곳)
- 교환 논법 (SPT 증명) → P7 / 지배 규칙 → P3 · P5 / 하한 → 완벽 지원 하한 · 잠재력 / 민감도 → P2 지연 전파 / 그래프 → P1 (Briskorn & Angeloudis 2016 도 최단 경로 표현)
- 연습 6: $1|r_j|\sum C_j$ 에서 이웃 두 작업을 바꿔 합이 줄어드는 조건 유도 → `_swap_score` 와 비교

## 7. 롤링 · 온라인
- 정적(상한) vs 롤링(공개된 것만, 일부 확정) / 근시안 (동점 해) / 정보 비대칭 (AGV 60분 전 · 외부트럭 도착 때 → 적하 과지원)
- 대응: 확정 범위 줄이기, 도착률로 미래 비용, 강건 목적, 시나리오 / 평가: 정적 대비 정보 손실 %

## 8. 실험 설계
| 항목 | 지켜야 할 것 | 우리 상태 |
|---|---|---|
| 인스턴스 | 작은 것(최적 비교) + 현실 크기 + 어려운 경우 | 몰림 8 · rolling5h/10h · real2026 104 |
| 기준 | MIP 최적 · 하한, 기존 휴리스틱, 현재 운영 | 협업 MIP · v2 · 무지원 · 실제 기록 |
| 무작위성 | 시드 5~10개 | **아직 1개** |
| 통계 | Wilcoxon signed-rank, 성능 프로파일 | 아직 |
| 파라미터 | 조정 세트 ≠ 평가 세트 (irace) | 분리 필요 |
| 구성요소 분석 | 하나씩 끄기 (ablation) | v2 시작점 · R1 · 2단계 · ILS |

## 9. 공부 순서 (3주 예)
1. Pinedo (단일 기계, 디스패칭, 교환 논법) · Talbi 1장 → 연습 3 · 6 · 2
2. Hoos & Stützle / Talbi 지역탐색 · Handbook ILS 장 · Kolisch & Hartmann → 연습 4, `rule_ls.py` 따라 읽기
3. Handbook LNS 장 · Ropke & Pisinger (ALNS) · Nowicki & Smutnicki · 크레인 문헌 → 연습 5, 시드 5개 · Wilcoxon

## 10. 읽을거리
기본기
- M. L. Pinedo, *Scheduling: Theory, Algorithms, and Systems*, Springer
- E.-G. Talbi, *Metaheuristics: From Design to Implementation*, Wiley (2009)
- H. H. Hoos, T. Stützle, *Stochastic Local Search: Foundations and Applications*, Morgan Kaufmann (2004)
- M. Gendreau, J.-Y. Potvin (eds.), *Handbook of Metaheuristics*, Springer — "Iterated Local Search" (Lourenço, Martin, Stützle), "Large Neighborhood Search" (Pisinger, Ropke)
- R. Kolisch, S. Hartmann (1999), Heuristic algorithms for the resource-constrained project scheduling problem: classification and computational analysis
- E. Nowicki, C. Smutnicki (1996), A fast taboo search algorithm for the job shop problem, *Management Science*
- S. Ropke, D. Pisinger (2006), An adaptive large neighborhood search heuristic for the pickup and delivery problem with time windows, *Transportation Science*

크레인 · 우리 문제
- D. Briskorn, P. Angeloudis (2016), Scheduling co-operating stacking cranes with predetermined container sequences, *Discrete Applied Mathematics* (doi 10.1016/j.dam.2015.07.042) — **가장 가까움, 먼저 읽기**
- H. J. Carlo, F. L. Martínez-Acevedo (2015), Priority rules for twin automated stacking cranes that collaborate, *Computers & Industrial Engineering* — LonRem · RemReq 출처
- I. F. A. Vis, H. J. Carlo (2010), Sequencing two cooperating automated stacking cranes in a container terminal, *Transportation Science* 44(2), 169–182
- T. Park 외 (2010), Real-time scheduling for twin RMGs in an automated container yard, *OR Spectrum* — 적하 AGV 정보 가정
- N. Boysen, D. Briskorn, F. Meisel (2017), A generalized classification scheme for crane scheduling with interference, *EJOR* 258(1), 343–357
- H. J. Carlo, I. F. A. Vis, K. J. Roodbergen (2014), Storage yard operations in container terminals: literature overview, trends, and research directions, *EJOR*
