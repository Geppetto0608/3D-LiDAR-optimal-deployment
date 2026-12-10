# TR-C 개발 지도: 최종 비교 결과 (2026-12-04)

**결론:** 개발 지도 8개에서 같은 256개 조회를 허용할 때 library 기반 후보는 무작위 후보보다 지도 균등 평균 **1.74%p** 더 넓게 관측했다. 전체 후보와 같은 GREEDY+보정·교환을 썼을 때 평균 품질은 비슷했고 library의 반환 시간은 짧았다. 그러나 **같은 품질에 먼저 도달하거나 library 구축비를 회수한다는 결론은 나오지 않았다.** 이 결과는 source를 재사용한 후보 생성 방법 전체에 대한 것이며 실제 센서 검출 또는 전역 최적성에 대한 결과가 아니다.

## 범위와 검산

- 단독 입력: `/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1`. 2026-12-04 **05:26:42 KST** 완료. manifest/report 모두 complete, validation passed 확인 뒤 결과를 열었다. 184조건, online 7,176건, long reference 184건, 총 **7,360/7,360**. 원 실패 root의 27건은 포함하지 않았다.
- [동결본 v1.0](TRC_FACTORIAL_ANALYSIS_FREEZE_v1.0.md)의 문서·spec·worker 핀, 동결 source 및 소비된 입력 hash, 7,360개 result JSON의 validation hash, factorial ID·seed·role, 동일 조건 도메인 및 선택기 간 proposal hash를 확인했다. raw trace로 재계산한 online 7,176개의 60초 coverage/미관측 여부가 원래 quality_time.csv와 일치했다. **새 solve·raycast가 아니다.** 원 실행의 검산도 공통 optics를 쓰며 MILP callback pose는 기록되지 않아 수치·시각만 확인 가능하다.
- 전체 job 최종 상태: feasible 7,239, 시간/휴리스틱 내 미발견 88, solver 불가능 인증 32, 선택 전 예산 소진 1. validation의 missing_results=121은 **job 파일 121개 유실이 아니라 최종 feasible 배치가 없는 121건**이다. 서로 다른 candidate pool에서 반복된 infeasible 인증 건수를 독립적으로 불가능한 지도 수로 해석하지 않는다.
- 대상: 합성 교차로 4개(A), 연결형 도로 4개(B), mixed/dense 가림, 4개 제약 profile, 지도별 K. Q=256은 pose 수다. 전체 후보 1,480~4,460개의 5.7~17.3%. 실험 전체는 순차 257, 전환 1, 두 worker 7,102건. 주 비교는 **두 worker cohort에서 지도·가림·profile·K·repeat·선택기가 같은 쌍**만 사용했다. 주 선택기: `greedy_repair_swap`. 전처리를 포함한 60초까지 실제 관측된 최고 feasible coverage를 사용한다. 일부 중간 결과 이후 고정한 분석이며 사전등록은 아니다.

## 우선: 제약 만족

| 60초, library 대 X | 비교 계획 | 두 worker 매칭 | library만 만족 | X만 만족 | 둘 다 만족 | 둘 다 미관측 |
|---|---:|---:|---:|---:|---:|---:|
| full | 552 | 509 | 1 | 0 | 502 | 6 |
| random (seed별 원시 쌍) | 1,656 | 1,544 | 0 | 0 | 1,526 | 18 |
| geometry_union | 552 | 517 | 0 | 0 | 511 | 6 |

full 비교는 cohort 불일치 43쌍. random은 불일치 110쌍과 순차끼리의 2쌍, geometry는 불일치 34쌍과 순차끼리 1쌍을 주 결과에서 제외했다. random 3개에 각각 1/3 가중을 주면 두 worker에서 둘 다 만족 508⅔, 둘 다 미관측 6, 총 514⅔ 대응쌍 상당이다. seed를 독립 지도로 취급하지 않는다. [feasibility.csv](../../results/trc_factorial_analysis_20261204_v1/feasibility.csv)는 네 행 각각에 같은 시점의 full 상태(매칭 불가 포함)와 long full 인증 상태를 조인한 표다.

두 방법 모두 미관측인 full 비교 6쌍은 B320, K=3, critical 80%, mixed/dense 두 조건의 반복이다. long full MILP는 **두 조건에서 실제 이산 후보 문제의 불가능을 인증**했다. 반대로 library만 만족한 한 쌍(A 십자 180m, dense, base, K=2, repeat=1)은 full도 최종적으로 feasible로 반환했지만 online 반환은 86.19초였고 **60초 안에 feasible 기록은 없었다.** 두 종류의 실패는 다르다.

## 두 주 결과

| 60초에 양쪽 feasible인 비교 | library coverage | 비교군 coverage | library − 비교군 (지도 균등 평균) | 유효 원시 쌍 |
|---|---:|---:|---:|---:|
| **full, 같은 선택기** | 77.346% | 77.322% | **+0.024%p** | 502 |
| **random 256, 같은 선택기** | 77.346% | 75.608% | **+1.739%p** | 1,526 seed 쌍 |
| geometry_union 256, 같은 선택기 (보조) | 77.346% | 73.296% | +4.050%p | 511 |

각 행은 자체 대응쌍에서 계산했다. random은 repeat 안에서 feasible seed를 먼저 평균하고 repeat → 지도 내 조건 → 지도 8개 순서로 균등 가중했다. 세 seed가 모두 매칭·feasible인 475개 repeat/조건 단위만 남겨도 +1.751%p였다. 임의 한 지도를 제외한 macro 이득 범위는 random 대비 **+1.540~+1.921%p**, full 대비 **−0.145~+0.157%p**. 전자는 한 지도가 만든 효과가 아니며, 후자는 평균 부호를 근거로 우위를 주장할 수준이 아니다. raw seed 비교에서는 library 1,249승·12동률·265패: 지도 평균이 좋아도 개별 배치는 항상 좋지 않다.

| full 기준 손실 (full − library), 원시 paired feasible 502쌍 | 평균 | P50 | P75 | P90 | P95 | 최대 |
|---|---:|---:|---:|---:|---:|---:|
| 절대 손실 (%p) | −0.041 | 0.052 | 0.369 | 0.858 | 1.695 | 4.011 |
| 상대 손실 (%) | −0.098 | 0.052 | 0.524 | 1.027 | 1.901 | 7.391 |

상대 손실은 쌍별로 full coverage를 분모로 사용했다(분모 0인 쌍 없음). **동결한 한쪽 기준** d≤1%p는 461/502(**91.8%**). 문자 그대로 절대 차이 |d|≤1%p는 429/502(**85.5%**)다. 두 비율은 다른 주장이다. d>0.5/2/3/5%p는 각각 110/19/8/0쌍이다.

- **가장 큰 손실:** 3%p 초과 8쌍이 모두 A T자 180m·dense·K=2에서 발생했다. cost, critical60, critical80 세 profile과 그 반복이다. 대표 비교: library **50.260%**, full **54.271%**. 제한된 두 센서와 비용·가림이 겹친 이 조건에서는 전체 후보를 검색할 가치가 있었다. 어떤 지주가 빠져 차이가 났는지는 이번 비교가 증명하지 않는다.
- **반대 사례:** B160·mixed·critical60·K=3에서는 library 82.952%, full 70.682%로 +12.270%p였다. 후보를 줄여도 휴리스틱의 선택 경로가 달라져 더 좋은 배치가 나올 수 있다. 전체 후보의 최적값을 이겼다는 뜻은 아니다.

| 지도 | library − full (%p) | library − random (%p) | library − geometry_union (%p) |
|---|---:|---:|---:|
| A T120 | −0.179 | +1.802 | +3.050 |
| A T180 | −0.907 | +1.845 | +4.466 |
| A 십자120 | −0.124 | +3.133 | +5.394 |
| A 십자180 | 0.000 | +1.845 | −0.292 |
| B160 | +1.207 | +0.463 | +10.487 |
| B240 | +0.176 | +1.108 | +3.656 |
| B320 | +0.067 | +2.214 | +3.815 |
| B480 | −0.046 | +1.500 | +1.823 |

A는 256개 중 94~117개를 기하 후보로 보충했고, B는 보충 0개였다. 따라서 A의 효과는 **source 전이와 기하 보충을 합친 방법**의 효과다. 동일 MILP 선택기를 고정한 보조 비교에서도 library는 random 대비 +2.004%p, geometry_union 대비 +4.572%p, full online MILP 대비 +3.509%p였다. 이는 준비를 포함한 60초 성능이지 long MILP와의 비교가 아니다. full plain GREEDY와 library+보정의 차이(+4.180%p, 양쪽 feasible 468쌍)는 **후보와 선택기 모두**가 바뀌므로 library 단독 기여로 쓰지 않는다. 양 선택기·두 proposal이 모두 feasible이고 cohort가 같은 공통 집합에서 MILP 전환에 따른 library 이득 변화(교호 차이)는 full 대비 +3.485%p, random 대비 +0.271%p, geometry 대비 +0.520%p였다.

## 시간과 구축비

| 두 worker, 주 선택기, 각 방법 전체 job의 중앙값 | 준비 | 후보 제안 | visibility | 선택 | online | 물리 조회 ray 수 |
|---|---:|---:|---:|---:|---:|---:|
| library | 2.33초 | 4.74초 | 0.37초 | 0.60초 | 7.81초 | 655,495 |
| full | 2.32초 | 0.00초 | 1.88초 | 8.45초 | 12.99초 | 1,073,736 |
| geometry_union | 2.34초 | 5.73초 | 0.36초 | 0.50초 | 9.61초 | 568,436 |
| random | 2.34초 | 0.00초 | 0.38초 | 0.67초 | 3.62초 | 856,407 |

각 열의 중앙값은 더해서 online 중앙값이 되지 않는다. **동일한 full 비교 509쌍**으로 제한하면 online 중앙값은 library **7.86초**, full **13.03초**. 쌍별 full/library 반환시간 비율의 중앙값 **1.54배**, 쌍별 절약시간 중앙값 **2.81초**, library가 먼저 반환한 쌍 **421/509**. 그러나 full은 준비 후 즉시 GREEDY를 시작하는 반면 library는 후보 제안 비용을 먼저 지불한다. 같은 509쌍 중 5/10/30/60초까지 feasible 기록이 있는 수는 library **185/328/490/503**, full **225/410/499/502**였다. 1초에는 양쪽 모두 0이다. **빨리 반환한다는 것과 쓸 수 있는 배치를 먼저 얻는다는 것은 다르다.**

| 목표 coverage | 양쪽 60초 내 도달 / 509 | 그중 library 먼저 | 그중 절감 없음 | 적어도 한쪽 미도달 | 양쪽 도달쌍의 full−library 첫 도달시간 중앙값 |
|---|---:|---:|---:|---:|---:|
| 50% | 458 | 190 | 268 | 51 | −0.76초 |
| 70% | 352 | 146 | 206 | 157 | −0.73초 |
| 90% | 141 | 59 | 82 | 368 | −0.40초 |

미도달은 60초 우측 검열. 이 표는 도달한 쌍의 속도만으로 전체 우열을 정하지 않는다. historical source 구축비 proxy는 **68,382초(약 19.0 worker-hours)**다. 같은 품질에서 절감이 양수였던 쌍만 보아도 위 세 목표에서 가장 작은 손익분기는 각각 3,181/3,170/12,120회였다. 따라서 **이 주 선택기·full 대조와 이 비용 proxy에서 1/10/100/1,000회 재사용으로 상각된 쌍은 없었다.** 이미 구축된 library를 사용하는 개별 배치 판단과 처음부터 library를 구축하는 투자 판단을 구분해야 한다.

## 인증과 해석 한계

1,800초 full MILP reference 184개 중 **105개 이산 최적 인증**, 추가 34개 상대 gap≤1%, 43개 feasible이나 1% 인증 없음, 2개 이산 불가능 인증. 이는 **reference** 인증 수이지 library 인증 수가 아니다. full 주 비교에서 library가 feasible인 503쌍에 대해 long reference **incumbent** 대비 coverage 차이(reference−library)의 중앙값은 0.307%p. 유효한 전체 상한에서 계산한 library 손실 **상한**은 중앙값 0.707%p이나 P95 49.740%p로 일부 상한은 느슨했다. 503쌍 중 299쌍에만 이 계산으로 손실 ≤1%p를 보였다. 나머지를 실패나 근사최적 인증으로 바꾸지 않는다.

논문에 적합한 결과 표현: **“고정된 물리 조회 예산에서 도로 상대 library 후보 생성은 무작위·기하 후보 대비 배치 품질을 높였으며, 전체 후보 휴리스틱과의 품질 차이는 지도와 설치 조건에 따라 달랐다.”** 이 개발 실험만으로 일반적인 전역 근사최적성, 목표 품질 도달 가속, 구축비 회수, 실도로 검출 성능을 주장하지 않는다.

## 재현 자료

- [분석 코드](../../trc_frozen_analysis.py)와 [분석 입력·코드 해시](../../results/trc_factorial_analysis_20261204_v1/analysis.json). 입력 root는 읽기 전용, 새 output 필수. 예: `.venv/bin/python -B trc_frozen_analysis.py --out results/trc_factorial_analysis_repeat`. solver·학습·raycast를 호출하지 않는다.
- [짝별 원자료](../../results/trc_factorial_analysis_20261204_v1/pairs.csv), [분포·macro·지도 제외 민감도](../../results/trc_factorial_analysis_20261204_v1/effects.csv), [조건별 효과](../../results/trc_factorial_analysis_20261204_v1/conditions.csv), [track/scene/profile/K별](../../results/trc_factorial_analysis_20261204_v1/subgroups.csv), [선택기 교호 효과의 공통 표본](../../results/trc_factorial_analysis_20261204_v1/interaction.csv).
- [시점별 도달/검열](../../results/trc_factorial_analysis_20261204_v1/events.csv), [시간 분해](../../results/trc_factorial_analysis_20261204_v1/phase_medians.csv), [동일 품질 상각](../../results/trc_factorial_analysis_20261204_v1/amortization_matched.csv), [reference별 bound 출처·gap·상태](../../results/trc_factorial_analysis_20261204_v1/references.csv). 파생 CSV는 로컬 ignored 결과이며 clone에 자동 포함되지 않는다.
