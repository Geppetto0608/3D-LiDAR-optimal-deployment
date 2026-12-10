# 2B 동결 기록과 후속 제안

2026-12-03 KST. **1번만 승인·수행. 2번(사다리)과 3번(백업)은 승인 대기.** v0.1과 그 안의 백만 후보 시험 2A는 변경하지 않았다. 이번 작업에서 운영 중인 실험의 job 결과·coverage·trace·성능 로그를 열지 않았으며 raycast·solver·테스트를 실행하지 않았다.

## 1. 승인된 분석안 v1.0

| 기록 대상 | SHA-256 |
|---|---|
| [확정 문서: TRC_FACTORIAL_ANALYSIS_FREEZE_v1.0.md](TRC_FACTORIAL_ANALYSIS_FREEZE_v1.0.md) | `616b276a8406d742c7e3ef96a691c6830237b3a636cdd9809ab4c112ba9ef682` |
| 운영 root의 `spec.json` | `1134105daae175b3885cc410a1af46943f73c1152e4e0b918829dfe76446a9cf` |
| 운영 root의 `source/trc_comparison.py` | `dae2ed38ea21b3e7b9d00b7ebe53306641d24f2f7afedb5f82cd0c14d37baa2f` |

**직접 확인:** 사용자 승인 확인 시각은 **2026-12-03 17:56:21 KST**. 운영 root는 `/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1/`. 읽기 전용으로 계산한 spec/worker 해시는 각각 현 worktree의 `configs/trc_factorial_development_20261202.json`, `trc_comparison.py`와 일치했다. 문서는 자기 자신의 digest를 포함하지 않으며, 위 값은 파일 전체 바이트의 SHA-256이다.

공동 주 비교는 60초의 동일 greedy_repair_swap에서 **full − library**(후보 축소 손실)와 **library − random Q=256**(동일 예산에서 후보 생성의 이득)이다. full 대비 상대 손실은 같은 쌍에서 100×(full−library)/full로 먼저 계산한다. full=0이면 비율만 NA, 별도 임계값 없음. 승인본은 기존 2B의 feasibility/seed/cohort/가중/미도달 규칙을 유지한다. 중간 결과 일부가 알려진 뒤의 분석안이지 사전등록이 아니다. 세 종료 조건 충족 전에는 분석하지 않으며, 이후 변경은 날짜·이유를 명시해 탐색 분석으로 별도 기록한다.

## 2. 개발 지도 후보 밀도 사다리 (제안, 실험 미실행)

**질문:** 같은 도로·가림·비용·센서와 선택기에서 설치 위치만 늘리면, 전체 후보 대비 library의 시간 절감이 커지면서 제약 만족과 배치 품질이 유지되는가? random은 같은 수의 임의 후보, geometry_union은 같은 수의 비가림 기하 후보라는 별도 대조다. 이 두 개발 지도에서 다음 규모 시험이 가치 있는지를 판단할 뿐, 미사용 지도 성능이나 현장 속도비를 추정하지 않는다.

### 2.1 설정만으로 되는 부분과 안 되는 부분

**코드 확인:** [형상·제약 필터·투영](../../src/roadside/rsu_stress.py), [설치 가능 위치](../../src/environment.py), [허브·비용 및 plan](../../library_budget_study.py), [제안/worker](../../trc_comparison.py), [제약 GREEDY](../../src/methods/rsu_coverage_greedy.py).

- 설정으로 installation_step_m, target 두 개, K·profile·scene·Q·seed·반복을 지정할 수 있다. **하지만 요청한 실험 전체는 설정만 바꿔서는 안 된다.** Track A는 XY bin별 첫 legal cell, Track B는 현재 `arange(step/2,length,step)`이다. B에서 4→2m로만 바꾸면 2,6,10,… 대신 1,3,5,…를 골라 기존 station이 전부 빠진다. A의 비정수 bin 폭도 상위 단계 포함을 보장하지 않는다.
- **비용 혼입:** 현재 `installation_costs()`는 고정 기준점에 *현재 후보 중* 가장 가까운 XY를 서비스 허브로 잡는다. 후보가 늘면 같은 위치의 비용도 바뀔 수 있다. [종료된 11월 개발 실험]의 동일 지도 `cost_model.json`에서 읽은 L0 허브(m)는 A=(16.25,73.25), (100.25,73.25); B=(2,−7.5), (153.67241639567848,27.46805243360656)다. **제안:** 결과를 보지 않고 4m 형상 규칙에서 이 허브를 재생성하고, 세 단계에 고정한다. 같은 pose의 비용은 원래 6자리 반올림 규칙으로 일치해야 한다. 이외의 비용식·예산은 그대로다.
- 정식 `jobs()`는 해당 proposal에 MILP 및 별도 full reference까지 자동 배정한다. `budget.plan()`도 target sampling으로 source 도메인을 다시 열거한다. **제안:** 별도 opt-in 사다리 실행기에서 **target만** 단계화하고 고정 source 표본/해시는 그대로 검증한다. 현행 propose/query/select/assess를 재사용하고, `greedy_repair_swap`만 배정한다. 단계별 중첩 도메인, 고정 허브, projection 계수, 고유 XYZ, 출력 분리·검증만 추가한다. 정식 설정·frozen worker·구 2A 변경, 신규 solver 또는 packed 선택기 구현은 필요하지 않다.

### 2.2 세 단계의 실제 형상 계수

**직접 확인(가벼운 사전 계수만):** .venv, Python -B, 단일 스레드·낮은 우선순위에서 법적으로 허용된다는 의미가 아닌 **모델상 설치 가능 XY**만 셌다. A는 설치 가능 cell을 기존 순서로 순회해 bin의 첫 cell을 고른 뒤 branch/side/u 금지구간과 기존 0.25m footprint 여유를 적용했다. B는 station·side의 실제 world XY에 기존 금지구간·동일 footprint를 적용했다. target은 원래 target 생성과 footprint 제외 후의 개수다. scene/BVH/LOS/mask, library 조회·투영이나 선택기는 호출하지 않았다. 두 짧은 계수 프로세스 각각 약 1초 이내. 아래 수는 시간 외삽이 아니다.

| 단계 | A T120: XY 규칙 | XY / pose | M×N (N=19,206) | B160: station 간격 | XY / pose | M×N (N=4,458) |
|---|---|---:|---:|---|---:|---:|
| L0 | 기존 4m bin | 84 / 1,680 | 32,266,080 | 4m | 74 / 1,480 | 6,597,840 |
| L1 | 기존 2m bin, L0 포함 | 166 / 3,320 | 63,763,920 | 2m, 위상 고정 | 146 / 2,920 | 13,017,360 |
| L2 | 0.9m bin 대표와 **L1의 합집합** | 550 / 11,000 | 211,266,000 | 0.5m, 위상 고정 | 593 / 11,860 | 52,871,880 |

- 두 트랙 모두 **XY당 20 pose**: 높이 3/5m × 도로 normal 기준 상대 yaw −45/−22.5/0/22.5/45° × pitch −20/−10°. 단계별로 변하지 않는다. 수평 360°라도 기울어진 수직 FOV에는 yaw가 작용하므로 같은 mask라고 전제하지도, yaw를 추가해 계산량을 부풀리지도 않는다. 우연히 같은 mask인 서로 다른 지주를 제거하지 않는다.
- A의 0.9m는 **현장 간격 기준이 아닌 대표를 고르는 bin 폭**이다. 단독 479 XY에 L1에서 빠진 71 XY를 복원해 550이다. 1m는 6,640 pose, 0.5m는 21,680 pose로 각각 상한에서 멀거나 초과한다. L2 폭은 **기하·guard만 보고** 선택했다. B는 모든 단계에 `s=2+n·h, n∈Z, 0<s<160`과 양쪽 설치선을 사용한다. coarse와 dense의 끝점을 임의로 추가하지 않는다. B의 1m는 5,900 pose다. 단계 비교는 h 자체보다 실제 M와 조회율 256/M로 제시한다.
- L0→L1→L2 상위 위치 누락 **각 0개**(A: XY, B: station/side). 같은 위치의 높이·방위·pitch 규칙이 같아서 pose도 보존된다. 정식 구현 뒤에는 canonical key와 world pose 양쪽으로 포함률 100%, target/critical/mesh hash 불변, 공통 pose 비용 동일을 재검한다. 정렬과 동률 처리에 library·기존 성능 정보를 쓰지 않는다.
- 세 단계 모두 M≤12,000, N≤200,000, M×N≤15억. 단, 이는 **실행 성공 인증이 아니다.** 현재 선택기는 압축 뒤 8천만 sparse edge 제한도 확인한다. 이 수는 물리 mask에 의존해 지금 검사하지 않았다. guard 또는 메모리 한도에 걸리면 별도 실패로 기록하고 임의 축소·재실행하지 않는다.

### 2.3 비교와 측정

**제안:** `target_a_t_junction_l120`과 `target_b_l160`, K=3(at-most), `cost_critical60`(비용≤3.75, 중요구역 단일 관측≥60%, pole당 1대, 간격≥4m), mixed/dense. 현재 target·센서·금지구간·장애물 seed, source 3개/대안 최대 12개, 제약·선택기 계산식을 고정한다. source는 기존 frozen library의 **동일 바이트**만 사용하고 재학습/재최적화하지 않는다.

| 방법 | 같은 선택기 직전의 실제 조회 |
|---|---|
| library-hybrid | source 투영, 부족 시 기존 geometry fill, 넘치면 기존 diverse ranking. 최종 고유 Q=256 |
| random | 전 단계 동일 seed 0/1/2, 각 단계의 전체 후보에서 seed별 비복원 Q=256. 우연히 고른 256개가 단계 사이에 중첩될 필요는 없고, source를 쓰지 않는다. |
| geometry_union | 가림을 무시한 optical ranking으로 Q=256. **전체 M의 optical 계산도 제안 시간에 포함** |
| full | Q제한의 예외인 전체 M. 새 visibility 생성부터 계산, warm start 없음 |

모두 현행 `greedy_repair_swap`, starts=8, 동일 선택 규칙. **3단계 × 2지도 × 2scene × 6 arm(library/geometry/full + random 3개) × 2 timing repeats = 144 workers**. repeat는 새 random seed가 아니다. 순서는 job 명세를 만든 뒤 seed=912로 한 번 섞어 고정한다. 새 프로세스·고정 소켓·단일 worker·CPU 1스레드, 알고리즘 cache는 job 간 공유하지 않고 OS cache는 비우지 않는다. cold 비용에 input/형상/후보/비용/mesh부터 배치 반환까지를 청구한다.

**예산 제안(이 사다리만):** online 300초 soft(준비 포함) 및 60초 checkpoint. 이유는 full이 60초를 채우는 경우 deadline 비율을 실제 완료시간 비율로 착각하지 않기 위해서다. `search_finished`, `soft_deadline`, 선택 전 소진, 시스템 오류를 구분한다. 60초와 300초의 도달/미도달을 따로 표시하고 soft cap 이후 해를 그 이전 성능으로 돌려 쓰지 않는다. 절대 시간 및 phase 합은 개별 job에서 보관한다.

- 단계별 `preparation_sec`(형상·후보·허브/비용·mesh), `planning_sec`(source 읽기·투영·fill/optical/저장), `visibility_sec`, `selection_sec`, online 실측, 미분류 overhead, 독립 검산 및 process wall을 기록한다. full mask를 이미 만들어 놓고 시간을 재지 않는다. 검산 rays는 조회 rays와 분리하고, 조회 ID로 **distinct XY, distinct XYZ, 실제 rays_submitted**를 함께 남긴다.
- library는 (i) 각 단계 도메인의 coarse 포함률, (ii) **source 고유 pose에서 시도한 투영 중 legal target pose를 찾은 비율**을 분리한다. A는 source pose별, B는 source pose×대상 모듈별로 분모를 잡고, 빈 대응 그룹도 실패로 포함한다. distinct source 기회가 같은 target ID로 합쳐진 수(성공 매핑 수−distinct target ID 수), layout 내부 충돌 및 source 간 중복, fill 전후 source/geometry 수, 재투영 변위를 보고한다. 같은 source ID가 여러 layout에 반복된 것을 다른 source pose로 세지 않는다. 원래 source world XY가 새 도로에 문자 그대로 존재하는지를 “전이 성공”으로 정의하지 않는다.
- 같은 지도/scene/단계/repeat의 full과 짝지어 feasible 비율, union/critical coverage, 비용·간격·실제 K, full 대비 %p 손실을 보고한다. overlap은 보조. 미충족은 0점 처리하지 않는다. library−random은 seed별 및 같은 repeat 내 평균, library−geometry는 별도. 최대 품질의 seed를 골라 쓰지 않는다. full 휴리스틱의 실패는 불가능 인증이 아니다.

### 2.4 백만 후보 시험으로 넘어가는 기준

**승인 전 제안:** 요청한 **3배 / 밀도에 따른 비율 증가 / 중앙 손실 ≤1%p**를 유지하고, subset 실패나 시간제한 때문에 생긴 가짜 속도 이득을 배제한다. 기준을 못 정하거나 결과가 불분명하면 자동으로 2A를 시작하지 않는다.

1. 지도×scene×repeat에서 `r=T_full_online/T_library_online`를 짝으로 계산한다. 두 방법 모두 `search_finished`이고 같은 예산 안에 검산된 feasible 해가 있을 때만 완료시간 비율이다. 단계마다 4개 지도×scene 셀에서 두 repeat의 r 중앙값, 다시 **네 셀 균등 중앙값**을 R0,R1,R2로 한다. 같은 방식으로 최종 손실 D2(단위 %p, full−library)를 집계한다. 모든 원시 시간·손실·분모도 보고한다.
2. **GO 추천:** 세 단계 비교의 공통 4개 셀·각 2회가 유효하고, **R2≥3, R0<R1<R2, D2≤1**. R·D는 반올림 전 숫자로 판단한다. L2에서 full만 feasible인 쌍은 반드시 별도 표시하며, 그 쌍을 빼고 GO라고 하지 않는다. 지도별 R·D와 큰 손실(>3%p) 건수도 병기해 한 지도에 국한된 이득을 드러낸다.
3. 전 조건이 관측됐는데 수치 기준을 충족하지 못하면 **이 사다리를 근거로 2A 확대를 추천하지 않음**. timeout·공통 feasible 부족·guard/검산 실패·반복 누락이면 **판정 보류**(0점이나 유리한 비율로 대체하지 않음). 왜 비율이 바뀌었는지는 준비·제안·visibility·선택시간 및 geometry/random 대조로 설명한다. GO도 2개 개발 지도의 투자 판단일 뿐 near-optimality 증명이나 정식 결과 튜닝 근거가 아니며, 2A에는 다시 승인이 필요하다.

### 2.5 자원 예상과 시작 게이트

**직접 계산:** A L2 full working bool mask 한 벌은 211,266,000 bytes(201.5 MiB), B는 52,871,880 bytes(50.4 MiB). 이는 디스크 요구량이나 프로세스 peak RSS가 아니다. solver를 쓰지 않아도 optical ranking, sparse 압축·전치, LOS cache의 메모리는 별도다. 현재 worker는 최종 pose·target/density·JSON을 남기며 full working mask를 영속 저장하지 않는다. 11월 동일 개발 library의 layouts/result JSON 합은 약 13.6 MiB다.

**계획 추정(벤치마크 아님):** 120개 shortlist job당 10~60초, full 24개당 30~200초, import/검산 등 job당 5~15초라는 가정이면 **순차 약 0.75~4시간**. 높은 밀도에서 optical ranking 및 swap이 지배하면 더 길다. 전부 300초를 쓰면 online 명목 합만 **12시간**이고 soft overrun/검산이 더해진다. mask를 RAM에만 두면 결과·source·로그에 **0.2~2 GiB** 계획치, HDD 여유 **최소 5 GiB**와 RAM 여유 **최소 12 GiB**, 단일 worker의 RSS 별도 감시를 제안한다. 선택적으로 full packed mask까지 모든 반복에 저장할 때 이 여섯 M,N 조합의 추가 순수 배열 크기는 약 181 MiB(두 scene×두 반복 포함)지만 **기본은 저장하지 않는다**. 시간·공간 모두 현재 _r1 성능에서 추정하지 않았다.

**시작 조건:** _r1 manifest/report complete, validation passed 및 worker 종료 + 사용자의 **사다리 별도 승인** 이후에만 새 runner 구현·작은 일치 검증·실행. 이번에는 계수에 필요한 형상만 보았고 새 runner·spec·job·output을 만들지 않았다. 기존 2A의 방향 격자 설계는 이번 제안으로 승인하거나 수정하지 않는다.

## 3. 원고 백업 (제안만)

**직접 확인:** git 기준 untracked는 Markdown 1개와 LaTeX 폴더 13개로 **합계 14개**다. `paper/latex/.gitignore`는 현재 `build/`와 `__pycache__/`만 제외한다. PDF 확장자라고 해서 모두 빌드 찌꺼기는 아니다.

| 분류 | 대상 및 판단 |
|---|---|
| 신원·비공개 선언: 일반 커밋에서 제외 권고 | `authors.tex`는 현재 이름·소속·연락처가 TBD인 템플릿이지만 향후 실정보가 들어갈 자리다. `cover_letter.tex`도 교신저자 주소·서명·저자 승인 선언을 위한 문서다. 실정보가 채워진 두 파일과 제출 전 선언·서신은 별도 비공개 보관. 자동 공개 커밋 대상이 아니다. |
| 재생성 가능: 커밋 제외 | `paper/latex/build/` 아래 최종 원고/커버레터 PDF, ZIP, 로그, aux 등 및 `__pycache__/`. 특히 투고 ZIP은 authors.tex를 포함할 수 있다. 재생성하려고 이번에 빌드하지 않았다. |
| 비공개 여부 검토 후 로컬 버전 관리 후보 | `paper/TRC_DRAFT.md`, `TRC_manuscript.tex`, `references.bib`, `Highlights.txt`, LaTeX의 `README.md`, `.gitignore`, `build.py`, `check_submission.py`, `test_package.py`, `verify_reserved.py`. 본문·주석·절대경로·데이터 공개권한도 점검 대상. |
| 본문 입력 그림: 보존해야 함 | `reserved_geometry_effects.pdf`, `yeongjong_school.pdf` 모두 includegraphics 입력. 본문 그림과 최종 build PDF를 구별한다. 영종 그림은 이미 추적되는 data 경로 PDF와 SHA-256 동일. 향후 중복 제거 시 원고와 flat ZIP 빌드 경로를 함께 확인한다. PDF 메타데이터·출처·지도 표시 조건 확인 전 원격 공개하지 않는다. |

**첫 선택(제안):** 원고를 잃지 않는 것이 목적이면 먼저 사용자가 통제하는 git 밖 **별도 저장장치의 접근 제한/암호화된 로컬 복사본**에 위 14개 원본의 상대경로·내용을 보존한다. 권한을 제한하고 파일별 SHA-256 manifest로 복원본을 대조한다. 같은 디스크의 다른 폴더는 실수 방지 사본이지 장애 대비 백업은 아니다.

**대안(이후 별도 승인):** 비공개 로컬 브랜치에서 명시적 허용 목록만 stage하여 로컬 커밋한다. `git add .`, `git add -f`는 쓰지 않는다. main TeX는 `input{authors.tex}`, 빌드 도구는 커버레터를 사용하므로 두 파일을 빼기만 하면 완전 복원이 안 된다. 배포용에는 비식별 예제/템플릿을 따로 두고 개인본은 위 비공개 백업에서 복원하는 방식을 검토한다. 미공개 원고의 *본문 자체*도 보호 대상이므로 원격 공개 범위·공저자 동의 확인 전에는 push하지 않는다. **현재 복사·압축·stage·commit·push한 원고 파일은 없다.**
