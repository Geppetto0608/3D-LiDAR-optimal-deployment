# TR-C 개발 실험 최종 분석 동결본 v1.0

**중간 결과 일부가 알려진 뒤 작성한 분석안이며 사전등록이 아니다.** 독립 확증 시험으로 해석하지 않는다.

**상태: 승인·동결, 분석 미실행.** 사용자 메시지로 2B와 두 추가사항 승인. 승인 확인 시각 **2026-12-03 17:56:21 KST**(승인을 접수하고 로컬 시계를 확인한 시각이며 메시지 발송 초 단위를 추정하지 않음). 대상은 `/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1/` 하나다. 실패한 이전 root의 27건, smoke, 영종 파일럿, reserved 평가는 섞지 않는다.

| 승인 대상 입력 | SHA-256 (저장된 파일 바이트) |
|---|---|
| _r1/spec.json | `1134105daae175b3885cc410a1af46943f73c1152e4e0b918829dfe76446a9cf` |
| _r1/source/trc_comparison.py (실제 job worker 진입점) | `dae2ed38ea21b3e7b9d00b7ebe53306641d24f2f7afedb5f82cd0c14d37baa2f` |
| [기초 승인 대기안 v0.1, 2B절](TRC_DENSE_REVIEW_PROPOSAL_20261203.md) | `d66bc09b4f109d1fe103d7b4d0dffff14c384b1e962987da94bbbe5b39fb3f63` |

이 문서의 전체 바이트 해시는 [별도 동결 기록](TRC_FREEZE_RECEIPT_AND_LADDER_PLAN_20261203.md)에 둔다. worker 해시는 의존성 전체의 해시가 아니다. 종료 뒤 원래 실험의 frozen input/source 검증 기록과 함께 확인한다.

## 1. 분석 개시 조건

동일 _r1 root에서 **manifest.json status=complete AND report.json status=complete AND validation.json status=passed**를 모두 확인한 뒤에만 성능 자료를 연다. 하나라도 누락·실패하면 중단한다. 완료 뒤에도 184조건·7,360 job ID와 role(online 7,176, 별도 long reference 184), domain/proposal hash, 3 timing repeats, random seeds 0/1/2, 제약 재검산 및 cohort를 확인한다. 불일치는 분석에 앞서 기록한다. 결측·실행 오류는 알고리즘 실패와 분리하고 coverage 0을 대입하지 않는다.

## 2. 나란히 보고할 두 주 결과

60초는 전처리를 포함한 online 경과시간이다. C_X(t)는 t까지 기록된 **feasible** incumbent 중 최고 union coverage(%)다. feasible이 없으면 미관측이지 0이 아니다. 지도·scene·profile·K·repeat·실행 cohort가 같은 쌍에서 **greedy_repair_swap**을 고정한다. 두 주 비교의 분모는 각각 공개하고 공통 분모인 것처럼 쓰지 않는다.

| 주 비교 | 답하는 질문 | 60초 지표와 부호 |
|---|---|---|
| Library Q=256 대 full | 후보를 줄이면 전체 후보 휴리스틱 대비 얼마나 잃는가? | 둘 다 feasible일 때 절대 손실 d = C_full − C_library (%p). 음수는 library 우세. 같은 행에 상대 손실 d_rel = 100 × (C_full − C_library) / C_full (%)를 표시한다. |
| Library Q=256 대 random Q=256 | 같은 수를 무작위로 고르는 것보다 library 기반 **후보 생성 전체(geometry fill 포함)**가 무엇을 더하는가? | seed별 두 방법이 모두 feasible일 때 g_s = C_library − C_random,s (%p). 양수는 library 우세. 조건별 seed·반복·지도 가중은 §4대로 적용한다. 순수 source-only 효과라고 해석하지 않는다. |

절대 손실 허용 d≤1.0%p, 큰 손실 d>3.0%p. 1은 허용, 3은 큰 손실 아님. 이는 현장 기준이 아닌 기술 통계 기준이며 1%p는 이전 논의에 등장했다. |d|≤1과 혼동하지 않는다. 보조 임계는 0.5/2/5%p. 상대 손실은 **같은 쌍에서 비율을 먼저 계산**하고 같은 표에 P50/P75/P90/P95/최대(선형 보간)를 제시한다. C_full=0이면 d_rel만 NA로 남기고 그 수와 유효 분모를 표시한다. d는 유지한다. 상대 손실과 random 이득에는 새 합격/열세 임계값을 만들지 않는다.

## 3. 성능보다 먼저 보고할 feasibility

X=full, random, geometry_union 각각에 대해 동일 시각·선택기에서 **library만 만족 / X만 만족 / 둘 다 만족 / 둘 다 미달** 네 행으로 전수 집계한다. 열은 (1) 쌍 수/분모, (2) 동일 cohort/repeat full online 만족·미관측·매칭 불가, (3) 동일 조건의 별도 long full MILP feasible·전체 불가능 인증·미해결이다. (2), (3)은 각각 행 합계와 일치해야 한다. full online은 동일 선택기를 사용한다. X=full이면 행과 full online 열은 연동된다. long reference가 조인되어 반복돼도 독립 증거 수는 늘지 않는다.

random은 seed별 표 및 seed당 1/3 가중 표를 함께 낸다. 동일 library를 세 독립 표본으로 세지 않는다. 실행 오류·파일 결측 및 비교쌍 cohort 불일치는 네 행 밖에 분모와 이유를 기록한다. “미달”은 해당 시각까지 feasible 해 미관측이다. preselection에서 예산 소진, 휴리스틱 미발견, MILP 시간 내 미발견, subset 불가능 인증, full-domain 불가능 인증을 별도로 제시한다. subset 불가능은 전체 불가능이 아니다. full 불가능 인증/상한과 검증된 feasible 해가 모순되면 해당 해석을 중단한다.

## 4. 분포와 가중

- 원시 paired d의 평균, P50/P75/P90/P95/최대, 임계 초과 건수/분모, 최악 조건을 공개한다. d_rel의 분포는 §2대로 같은 표에 제시한다. raw 쌍 분포와 지도 평균의 범위를 구분한다.
- random은 같은 repeat에서 매칭된 각 seed와 비교해 g_s를 구한다. 품질은 양쪽 feasible인 seed에 대한 평균, 실행한 세 seed 전체의 feasible 확률은 별도다. 매칭 및 feasible seed 수/3을 표시한다. 관측 가능한 g_s가 하나도 없으면 그 조건의 품질은 NA. cohort 매칭 누락을 제약 미충족으로 세지 않는다. 세 seed가 모두 매칭되고 모두 feasible인 조건의 민감도도 낸다. **best-of-3 금지.**
- seed를 repeat 안에서 요약 → 동일 조건의 timing repeats 평균 → 지도 내 scene/profile/K 조건 균등 가중 → 8개 지도 균등 가중 macro. 조건별 유효 쌍/전체와 제외 사유를 제시한다. feasible seed가 많은 조건에 더 큰 지도 가중치를 주지 않는다. 지도 전체의 유효 쌍이 없으면 8개 지도 macro처럼 표시하지 않는다. 지도 하나씩 제외한 macro 범위, track/가림/profile/K별 표를 보조로 낸다. 반복·seed는 독립 지도가 아니다.

## 5. 보조 비교와 인증

동일 선택기 library−geometry_union, MILP를 고정한 후보 간 비교, full plain GREEDY, 고정 proposal 간 선택기 차이 및 proposal×selector 교호 차이를 **공통 조건 집합**에서 보고한다. 사후 best selector는 쓰지 않는다. Long full MILP의 검증된 incumbent와의 차이는 feasible 해끼리의 차이다. 유효한 전체 상한 U와 시각별 관측 target 수 L(t), 전체 target 수 N이 있으면 100(U−L(t))/N **%p**를 손실 상한으로 별도 표시하고 출처·gap·status를 밝힌다. 상한 없으면 NA. 이는 §2의 d_rel이나 solver 상대 gap과 다르다. 제한시간·정체·작은 incumbent 차이만으로 최적성 인증을 주장하지 않는다.

## 6. 시간과 미도달

job 자료의 preparation / planning / visibility / selection, 미분류 overhead, online, validation, 가능한 worker wall, rays·Q·library/fill 수를 구분한다. online에 포함된 시간을 중복 합산하지 않는다. 1/5/10/30/60초까지 기록된 최선 feasible coverage와 도달률, 50/70/90% 최초 관측시각을 보고한다. 미도달은 60초 우측 검열, soft overrun 및 최종 반환은 별도. 반환 해를 이전 시각으로 돌려 쓰지 않는다. MILP warm start의 최초 가용 시각은 별도 기록되지 않아 최초 관측시각은 보수적이다. 도달한 작업만의 시간 평균을 전체 평균처럼 쓰지 않는다. 시간 및 시간제한 비교는 2-worker cohort의 매칭 쌍이 주 분석, 순차 257개 중 매칭 가능한 쌍은 별도, 전환 작업 1개는 시간 비교 제외. 제외 수를 공개한다. 1,800초 reference는 60초의 동일 시간 경쟁자가 아니다.

## 7. 결론 및 변경 관리

feasible 가능성, paired 손실의 허용률과 꼬리, 같은 품질 도달시간을 함께 제시한다. 같은 품질·제약에 양쪽 모두 도달한 동일 timing cohort에서만 break-even = ceil(기록된 source 구축초 / (full초 − library초)). 차이가 양수가 아니면 손익분기 없음, 한쪽 미도달이면 비교불가. 1/10/100/1,000회 재사용 비용을 별도 보고한다. source worker 시간의 합은 과거 비용 proxy이며 현장 견적이 아니다.

승인 이력: 2026-12-03, v0.1의 2B에 **library 대 random의 공동 주 비교 승격**, **full 대비 상대 손실 분포 추가**를 반영해 v1.0 확정. 이후 이 파일을 덮어쓰지 않는다. 추가·변경은 별도 기록에 **날짜·이유·무엇을 바꿨는지·결과 열람 여부**를 남기고 **탐색 분석**으로 표시한다. 사다리 시험이나 그 결과는 이 동결안 또는 운영 중 실험의 설정을 변경하지 않는다.
