# 검토자의 가정과 실제가 다른 점

2026-12-03 KST | **현황 검토 및 승인 대기안 v0.1** | 기준: 로컬 worktree `/home/robotserver/hj_ws_main`, HEAD `8b156d5`. 아래에서 **확인**은 파일·코드·프로세스·dry-run에서 직접 읽은 것, **추정**은 외삽, **미확인**은 이 작업으로 검증할 수 없는 것, **제안**은 아직 실행하거나 확정하지 않은 것이다.

| 검토 의견 | 확인 결과 | 연구상 의미 |
|---|---|---|
| 11월 지도당 전체 후보가 1,480~4,460개다 | **확인.** 같은 개발 지도 8개의 종료된 11월 archive 헤더에서 이 범위를 확인했다. 0.5m는 A의 물리 지도 격자이지, 12월 설치 후보 간격이 아니다. | 후보를 적게 조회하는 이점과 전처리·선택을 포함한 시간 이점은 별개의 가설이다. |
| 따라서 전체를 처음부터 풀어도 몇 초이고 절감할 비용이 없다 | **일반화 불가.** 종료된 11월 27일 개발 실험에서 dense·cost_critical60·K=3 전체 MILP의 *solver만* A T120은 87.4초, B160은 71.1초였다. B160/K=4는 520.9초였다. 이는 현재 실험의 GREEDY 시간이나 동일 시간 속도비가 아니다. | 빠른 전체 GREEDY와 강한 전체 MILP를 구분한다. 빠른 휴리스틱이 충분한 조건이라면 library가 시간을 못 아끼는 것도 유효한 결과다. |
| 10월 약 100만 후보에서 지도당 약 20분 | **대략 맞지만 단위가 다르다.** 18.2~24.0분은 지도 하나의 전처리와 **두 K** 각각의 GREEDY·교환·300초 MILP·검산·저장을 합친 worker 시간이다. mask 작성만 5.8~10.0분. | 그 20분을 단일 K의 전체 GREEDY 시간으로 쓰거나 256개 후보 시간으로 나눌 수 없다. |
| README와 원고에 실도로 자료·대응이 없다 | **현재 파일과 다르다.** README 앞부분, Markdown 초안 §5.4, LaTeX의 Yeongjong 방법·결과 절에 4개소 공개지도 파일럿이 있다. 합성 Track A에서 실제 도로 접근로와 가로등 후보로 대응하는 코드도 있다. | 없는 것은 **현장 승인·실측 및 임의 도로망 범용 전이 검증**이다. 일반 입력기와 이 사례 전용 구현을 혼동하면 안 된다. |
| random 대조를 새로 추가해야 하거나 10월 코드를 그대로 확대하면 된다 | **둘 다 아님.** 현재 정식 비교에는 동일 선택기의 random Q=256이 있다. 반대로 10월 packed 경로에는 현재의 설치 제약과 B/가림이 없다. | 새 실험의 차별점은 random 도입이 아니라 **현재 물리·제약을 유지한 고밀도 cold-map 비교**다. |

**판단:** 소규모 시험 가치는 있다. 확인할 것은 “백만 후보에서 이기나” 하나가 아니라, “모든 전처리를 청구해도, 같은 제약을 만족하는 배치를 얼마나 빨리 얻으며, 무엇을 놓치는가”다. 아래 A/B는 별도 승인 전에는 실행하지 않는다.

## 1. 현재 환경 및 구현

### 1.1 실행 상태와 자원

**확인 시각: 12월 3일 17:42:53 KST.** manifest에서 status·완료 수·계획 수·오류·active job만 추출하고 OS PID와 대조했다. active job의 결과·coverage·trace·성능 로그는 읽거나 집계하지 않았다.

| 결과 root (/mnt/hdd/hj_ws_results/ 아래) | 상태 | 완료/전체 | 오류 및 worker |
|---|---|---:|---|
| trc_factorial_development_20261202 | failed | 27/7,360 | job_00027의 하위 프로세스 exit 1. [재시작 기록](TRC_RESTART_20261202.md): 비용 합산 순서에 따른 부동소수점 재검산 불일치. 원 실행은 재사용하지 않음. |
| trc_factorial_development_20261202_r1 | running | 4,999/7,360 (67.9%) | manifest error 없음. slot 0: job_05000 PID 1252822, slot 1: job_04997 PID 1252180. 두 PID 모두 OS에서 해당 worker, 상태 R. |

worker 두 개가 각각 단일 스레드 CPU 작업을 푼다. 이는 MAPPO 학습이나 한 MILP의 2스레드 실행이 아니다. 257개 순차 실행 후 전환 작업 하나, 이후 2-worker 조건이다. 완료 판정은 **이름이 아니라** 재실행 root의 manifest와 report 양쪽 complete 및 validation passed다. 진행량을 더하거나 27개를 새 결과에 붙이지 않는다. 살아 있다는 관찰은 최종 검산 통과를 뜻하지 않는다.

| 항목 | 직접 확인한 환경 |
|---|---|
| OS / CPU | Ubuntu 24.04.4 LTS, Linux 7.0.0-38-generic x86_64. Xeon Gold 6128 ×2, 소켓당 6 물리 코어, 총 24 논리 CPU, 2 NUMA nodes. 17:42 load(1/5/15분) 10.93/8.62/7.08; 17:43 짧은 시스템 표본 CPU idle 64.1%. 실험에 독점 할당된 비율은 아님. |
| RAM / 디스크 | RAM 124.52 GiB, 17:42 MemAvailable 102.80 GiB, MemFree 10.19 GiB. SSD / (NVMe ext4) 492 GiB 중 가용 106 GiB, /mnt/hdd (sdb2, ntfs3) 11 TiB 중 가용 9.9 TiB. OS page cache와 HDD I/O가 공유되므로 공간/idle이 있어도 병행 실행하지 않는다. |
| GPU | RTX 3090 Ti ×2(0,3), RTX 3090 ×2(1,2), 개당 약 24 GiB, driver 580.178.04. 정식 worker 환경은 CUDA 비활성. |
| 기존 .venv | Python 3.12.3; NumPy 2.4.3, SciPy 1.17.1, Open3D 0.19.0, Torch 2.10.0, gurobipy 13.0.1, PuLP 3.3.0, pandas 3.0.1, Shapely 2.1.2, pyproj 3.7.2, PyYAML 6.0.3, matplotlib 3.10.8. |
| Gurobi | 로컬 라이선스의 비밀이 아닌 필드: ACADEMIC, v13, 만료 2027-05-12. **미확인:** 신규 프로세스의 실제 라이선스 checkout/동시 실행 가능 수. 이를 확인하려고 Env·모델·solver를 열지 않았다. |

### 1.2 Git과 문서 범위

**확인:** 전달된 cwd인 `/home/robotserver/hj_ws`는 없고 실제 파일과 .venv는 `/home/robotserver/hj_ws_main`에 있다. 12월 2일 이후 로컬 main의 커밋은 **12월 3일 11:29 KST, 8b156d5 한 개**(이전 3da69ee 대비 46파일). 정식 비교 명세·runner·병렬 supervisor·검산·영종 입력/결과·테스트/문서가 포함된다. main과 *로컬에 기록된* origin/main은 일치. 원격 fetch는 하지 않아 원격 서버의 최신 상태는 미확인이다.

- 이 보고서를 쓰기 전 tracked 변경은 README.md 하나: 게시 당시 11:25의 3,881건에서 14:14의 4,329건으로 바뀐 상태 스냅샷이다. 실시간 현황이 아니다.
- untracked 14개: `paper/TRC_DRAFT.md`; `paper/latex/` 아래 `.gitignore`, `Highlights.txt`, `README.md`, `TRC_manuscript.tex`, `authors.tex`, `build.py`, `check_submission.py`, `cover_letter.tex`, `references.bib`, `reserved_geometry_effects.pdf`, `test_package.py`, `verify_reserved.py`, `yeongjong_school.pdf`. 로컬에 원고가 있다는 것과 clone에 원고가 포함된다는 것은 다르다.
- root README에 **파일명이 그대로 안 나오는** 신규/변경 코드: `trc_yeongjong_case.py`, `trc_validation.py`, 영종 `derive.py`, `placement_decisions.py`, `rsu_coverage_greedy.py`, 위 원고용 Python 4개 및 관련 테스트. 기능 자체는 하위 문서나 root README에 설명된 경우가 있다.
- `results/`와 HDD 결과 root의 **직계 항목**을 대조했다. root README에 이름이 없는 12월 점검 폴더 예: `audit-tests-20261202-J01t5o`, `trc_factorial_smoke_20261202`, `trc_factorial_smoke_final_20261202`, `trc_failure_fixed_20261202`, `trc_failure_fixed_final_20261202`, `trc_failure_replay_20261202`. smoke·실패 재현이지 추가 독립 성능 실험으로 세지 않는다. CARLA·paper_tools·pycache도 결과가 아니다. ignored 경로 전체의 파일별 변경 이력은 git으로 증명할 수 없다.

### 1.3 영종 파일럿은 무엇인가

**확인:** [입력 출처와 재현 설명](../../data/public/yeongjong_20261202/README.md), [실제 도메인](../../data/public/yeongjong_20261202/decision_pilot_v1/domains.json), [생성 코드](../../trc_yeongjong_case.py), [32행 결정표](../../data/public/yeongjong_20261202/decision_pilot_v1/decisions.csv)를 대조했다. 지도 형상은 12월 2일 확보한 OSM 도로 중심선 및 닫힌 building way의 외곽이다. WGS84 → EPSG:32652, 평지, 불투명 건물 **일괄 9m 가정**이다. 실측 높이나 OSM 높이 속성 적용이 아니다. 시설물 위치는 **인천광역시 도로시설물 3차원 POI 2022-10-31**, 대상지 선별은 **인천 스마트 횡단보도 위치정보 2026-09-10**. 서로 다른 시점의 지도·POI다. `derive.py`는 POI 추출, `trc_yeongjong_case.py`는 교차로 구성·전이·평가를 담당한다.

| 교차로 | 접근로 target + 횡단보도 대표점 | 건물 외곽 수 | 기존 가로등 pose + 가상 신규 pose |
|---|---:|---:|---:|
| 11305 | 150 + 3 | 3 | 80 + 16 |
| 11313 | 200 + 5 | 0 | 96 + 8 |
| 11319 | 200 + 5 | 2 | 96 + 16 |
| 11343 | 200 + 4 | 6 | 128 + 40 |

접근로별 첫 50m를 1m 간격, 높이 1.5m로 표본화했다. 기존 후보는 60m 내 가로등, 신규는 같은 도로·가지·측면에서 조건에 맞는 가로등 사이 가상 중점이다. 지주당 높이 4m·pitch −10°·yaw 8개로 전체 **480 pose**다. 목표는 검출이 아니라 두 대로 횡단보도 대표점 60% 충족을 우선하고 접근로 관측을 늘리는 것이다.

**대응 구현 있음:** 합성 T/십자 100m·폭 8/12/16m의 K=2 source 6개 → 접근로 방위 순열 대응 → 같은 측면의 station 비율·상대 yaw로 실제 후보에 투영. `proposals()`는 이전 후보를 **최대 Q/2**까지 쓰고 나머지는 기하 순서로 채운다. 기존 자세 Q=24, 신규 허용 시 추가 8. 4개소 × 2 설치 조건 × 4 방법. 파일럿의 기하 순서는 위치·방위 다양화로, 아래 합성 비교의 geometry_union과 다른 방법이다. 기록된 시간에는 전이·전처리 전체가 들어가지 않는다. 저장된 검증 기록상 건물 유무로 mask가 바뀐 수는 0; 이 검토에서 raycast를 반복하지 않았다.

**미확인/미구현:** 실제 지주의 현존·장착 승인·하중·전력·통신·실제 건물 높이·현장 가림·센서 측정 성능. 일반 `trc_realroad.py`의 제공 mesh/후보 평가에는 이 영종 전이기가 자동 연결되지 않는다. 공개지도에서 제한적으로 대응했다는 증거이지 일반 현장 설치 검증은 아니다.

### 1.4 12월 비교군과 시간 정의

**확인:** [정식 설정](../../configs/trc_factorial_development_20261202.json), [jobs/propose/worker/report](../../trc_comparison.py), [shortlist/query](../../library_rsu_stress.py), [source 선택과 투영 pool](../../library_mechanism_study.py)을 읽었다. 발표된 재시작 기록을 사용했고 운영 중인 job의 출력값은 읽지 않았다.

| proposal | 실제 물리 mask를 조회하기 전 하는 일 | 같은 최종 선택기 |
|---|---|---|
| library | 같은 계열 nearest source 3개, 각 source의 저장 profile/K마다 incumbent 포함 최대 12개 **서로 다른 feasible 대안**에서 pose ID를 모아 투영. 정답 top-12가 아니다. 넘치면 pool 안에서 비가림 단일/이중 관측의 혼합 gain으로 256개, 부족하면 전체 기하 순서로 보충 | GREEDY+repair+swap / 제한시간 MILP |
| geometry_union | **library 없음.** 전체 후보에 실제 target 좌표·센서 range/FOV로 장애물을 무시한 optical mask를 계산한다. 이미 덮은 영역 밖의 gain이 최대인 후보를 반복 선택하고 포화되면 기존 선택과 XY 거리가 먼 후보로 채운다. 설치 좌표만 균등하게 뽑는 방식이 아니다. | 동일 2개 |
| random | **library 없음.** seed 0,1,2 각각 비복원 순열의 처음 256 pose. ID를 정렬해 동일 seed이면 두 선택기에 같은 후보를 준다. 반복마다 새 독립 seed를 추가하지 않는다. | 동일 2개 |
| full | **library 없음.** 전체 물리 도메인 | 동일 2개 + plain GREEDY. 별도 전체 MILP reference 1회/조건 |

정식은 **Q=256 하나**(full은 Q 실험점이 아니라 전 후보). smoke Q=32, 11월 과거 stress에는 요청 Q=128/256 및 pool 부족 시 실제 Q 감소가 있었다. 예전 **geometry_portfolio**는 제약을 넣은 비가림 surrogate 선택을 활용하는 별도 대조군으로 현 정식 factorial에는 없다. Q는 pose 수이지 설치 지점 수·ray 수·시간이 아니다. 8개 개발 지도, 지도/K 23조합 × 2 scene × 4 profile = **184조건**. 각 조건 online 13방법·seed 조합 × 3 timing repeats + long reference 1 = 40건. online 7,176 + reference 184 = 7,360.

**시간 필드:** job JSON의 `preparation_sec` = 도메인(형상·target·전체 후보·canonical 포함)+비용+scene/mesh, **이 내부는 분리되지 않음**. `planning_sec` = 후보 제안(조건별 source 읽기/검사·투영 또는 optical ranking 등) 및 proposal 저장. `visibility_sec` = query 내부 scene provider·XYZ LOS 재사용·pose별 FOV/mask. `selection_sec` = selector 구간, `online_sec = preselection_sec + selection_sec`. `preselection_sec`에는 query 호출 바깥의 작은 차이도 포함된다. `validation_sec`는 이후 독립 재검산/일부 저장, import/마지막 JSON 기록은 online 밖. `work`는 query의 ray 등으로 최종 검산 ray와 구별한다. root comparison.csv에는 세부 단계가 전부 없으므로 종료 후 **job JSON으로** 보완할 수 있다. geometry만·후보 열거만 걸린 시간으로 소급 분리할 수는 없다. online 60초는 준비 포함 soft 예산, reference 1,800초는 solver 예산 + 별도 준비시간이다.

### 1.5 촘촘한 경로와 제약

**직접 실행한 무기록 dry-run:** single-thread, CUDA 비활성, nice 19, Python -B. [runner](../../prototype_full_grid.py)의 일반/worker 분기 모두 계획 출력 후, 디렉터리 생성·visibility·solve 전에 return하는 것을 먼저 확인했다.

```text
prototype_full_grid.py --output /mnt/hdd/hj_ws_results/__NO_WRITE_dense_review_20261203 --k-values 3 4
prototype_full_grid.py --worker results/prototype_full_grid_20261012/inputs/s420001.json --output /mnt/hdd/hj_ws_results/__NO_WRITE_dense_review_20261203
```

양쪽 exit 0, 지정 출력 경로 없음 확인. 첫 dry-run은 4 maps/8 **계획**, 둘째는 420001 worker로 packed builder와 cut-MILP **모듈 import**도 통과했다. 두 모듈은 독립 dry-run CLI가 아니다. **미확인:** 현재 설치에서 실제 대형 mask 생성·solver 실행 성공 여부. 이번에 기능 시험을 한 것이 아니다.

| 단위 | 가능한 것 | 현재 A/B constrained 실험에 빠진 것 |
|---|---|---|
| [10월 packed builder](../../src/roadside/packed_candidates.py) | 기존 MapGeometry, 모든 설치 가능 0.5m cell, 높이·자세, LOS cache, pruning 없이 pose별 packed memmap | explicit_junction 입력 경로는 parent T/십자, 100m 기본 형상. 120/180m A의 정의·금지구간·target 제외, B 곡선/모듈/인터페이스, 동일 mixed/dense mesh를 그대로 받지 않음 |
| [기존 cut/packed GREEDY](../../src/methods/coverage_cut_milp.py) | 무가중 binary union + at-most-K, 1개 교환, lazy cut와 제한시간 상한 | 비용 상한, critical 최소율, XY pole당 1대, 최소 간격을 강제하지 않음. 과거 해/인증을 현재 제약의 feasible 해/제약 최적값으로 옮길 수 없음 |
| [현재 A/B 도메인](../../src/roadside/rsu_stress.py) 및 [제약 선택](../../src/methods/rsu_coverage_greedy.py) | A=격자 T/십자, B=station 기반 굽은 corridor. 고정 footprint 제외, 금지구간, mixed=고정 상자의 앞 절반/dense=전체, 동일 target support. at-most-K, 같은 XY 배타, 간격 4m, 선택적 비용 1.25K·critical 60/80%. 이 정식 실험의 전체/critical 중복률 하한은 **0** | domain이 pose>12,000, target>200,000, 또는 곱>15억이면 거부. query는 dense bool, 선택기는 압축 sparse incidence/메모리 guard 사용. 100만 pose에 기존 guard만 올리는 것은 구현 대안이 아님 |

**10월 종료 자료**(각 지도 manifest의 candidate_stats, root manifest의 worker_wall_sec; K=3,4 전처리 공유):

| 지도 | pose / target | LOS / 자세 mask 작성(초) | mask GiB | 두 K 포함 worker(초) |
|---|---:|---:|---:|---:|
| 420001 | 973,728 / 14,748 | 9.4 / 349.6 | 1.67 | 1,090.3 |
| 420002 | 927,360 / 19,548 | 10.9 / 425.3 | 2.11 | 1,196.2 |
| 420003 | 1,192,320 / 18,444 | 12.0 / 479.0 | 2.56 | 1,273.7 |
| 420004 | 1,152,576 / 24,960 | 15.2 / 599.1 | 3.35 | 1,439.4 |

8개 모두 time limit이며 당시 문제의 상대 gap은 약 0.061~6.064%. 물리적으로 더 조밀한 후보를 써도 시간 내 incumbent가 반드시 좋아지지는 않는다. 참고자료: `results/prototype_full_grid_20261012/{manifest.json,summary.csv,s*/manifest.json}`. 11월 대조 근거는 종료된 `/mnt/hdd/hj_ws_results/library_mechanism_development_20261127/cases/*_dense/candidates.npz`의 NPY shape 헤더 및 해당 reference frontier JSON이다. 거대 mask를 펼치지 않았다.

### 1.6 라이브러리 전이와 10월 LS

**확인:** source의 실제 선택은 **이산 후보 ID**다. `candidates.npz`에는 float world pose, `layouts.json`에는 canonical과 profile별 선택/대안 ID가 있다. A의 u, offset, 상대 yaw나 B의 굽은 도로 world XY가 실수인 것은 연속 최적화를 했다는 뜻이 아니다. 실제 저장된 A source canonical도 확인했다.

- A: 동일 branch/side/**높이** 그룹에서 target 설치 구간의 u를 복원한 뒤 가까운 XY, 원형 yaw/pitch 순으로 맞춘다. B: source station 비율을 target 각 모듈로 옮기고 같은 side·z·상대 yaw·pitch 후보 중 station이 가까운 것을 고른다. 중복된 ID는 합쳐진다. source의 해 품질은 그 **source 도메인**에만 해당한다.
- **추론:** 새 격자가 기존 z/yaw/pitch와 legal mount를 포함하고 branch/side/module 대응이 유지되면 투영 원리를 재사용할 수 있다. **미확인:** 신규 dense A/B에서 실제 포함률·충돌률·실행시간. A의 빈 그룹, B의 일치 후보 없는 경우, yaw 기준축(도로 normal과 branch heading), 금지 위치와 station 격자의 원점 이동을 명시적으로 검사해야 한다.
- [10월 LS](../../src/methods/local_search.py)는 구형 MapGeometry·11-action 중 1-agent 이동·초기 반경 10m·union 향상에 의존한다. pose 전체 중복 방지와 **같은 XY pole 배타**는 다르다. B의 곡선, 현재 비용/critical/거리 제약, 고정 가림 scene을 이 함수로 그대로 시험할 수 없다. 아래 시험의 보정은 10월 LS나 MAPPO가 아니라 **동일 constrained GREEDY+repair+add/delete/one-exchange**다.

## 2A. 고밀도 cold-map 시험안 (미실행)

**가설과 반증 조건.** 같은 센서와 도로에서 library-hybrid Q=256이 random Q=256보다 feasible 해를 더 자주 또는 더 높은 품질로 내고, 전체 격자와 비교하면 적은 물리 질의로 목표 품질에 더 빨리 도달할 수 있는지 본다. 전체 기하 ranking 비용, feasibility 실패, full 대비 큰 손실까지 포함한다. 둘 다 목표를 달성하지 못하거나 library가 느리면 속도 이득을 주장하지 않는다.

1. **인스턴스 고정.** 기존 개발 지도 중 각 트랙의 짧은 대표 `target_a_t_junction_l120`과 `target_b_l160`. A는 교차로 critical, B는 두 모듈 연결부 critical이므로 선택하며 성능으로 고르지 않는다. 둘 다 K=3, cost_critical60, mixed/dense 각각. 예전 후보/target은 A=1,680/19,206, B=1,480/4,458. 기존 seed/장면/footprint/target 순서·높이·비용식·R30 유지. **두 지도 파일럿이지 일반화 시험이 아니다.** 추가 지도는 이번 판단에 포함하지 않는다.
2. **격자만 변경.** A는 같은 설치선을 구성하는 legal 0.5m cell 전부, B는 기존 station=2+4n이 포함되도록 같은 설치선에서 0.5m 간격으로 세분. B에서 step/2를 기계적으로 바꾸면 원래 station이 빠진다. 높이 3~5m/0.5m, 도로 normal 기준 상대 yaw −45~45°/2.5°, pitch −20~−10°/1.25°(XY당 5×37×9=1,665). 이는 기존 방향/높이 범위 **안에서의** 고밀도 민감도 시험이지 실제 설치 공차나 위치 정확도 주장이 아니다. coarse pose 포함을 원형 yaw 허용오차로 전수 대조; 목표 수를 맞추려고 후보를 임의 삭감하지 않는다.
3. **세 비교군, 같은 선택기.** 기존 frozen source 3개/최대 대안 12개의 library-hybrid Q=256, 비복원 random Q=256(seed 0/1/2), full cold 시작. 실제 조회는 모두 동일 mesh/범위/FOV. source pose나 full 해를 다른 방법의 warm start로 주지 않는다. 순수 library 수/보충 수, 투영 실패/충돌, XYZ 수를 기록한다. 부족할 때 전체 optical mask를 보는 기존 fill은 **물리 raycast는 아니어도 무료가 아니다**. 전부 계측한다. 단순 random만 이겼다고 기하 후보보다 낫다고 하지 않는다. 그 주장을 원하면 **실행 전** 동일한 geometry_union/Q=256 제4군을 승인해 추가한다.
4. **필요한 구현(별도 opt-in, 기존 기본값 보존).** (i) A/B 형상·target·금지영역과 후보 iterator를 분리하고 XY/XYZ 기준 인덱스+암시적 orientation ID를 둔다. 모든 pose마다 canonical dict 생성 금지. (ii) 같은 scene의 LOS를 XYZ별 한 번 평가하고 orientation mask를 chunk 단위 packbits/memmap에 쓴다. shortlisted worker는 선택한 pose의 물리 mask만 계산한다. library의 optical fill도 동률 규칙을 보존하는 block 연산으로 구현하고 실제 처리량·I/O를 청구한다. (iii) 같은 packed 선택기로 세 군 모두 deficit → union → 비용 등 기존 seed/repair/tie-break, occupancy·비용·간격·critical ceil을 보존한다. full도 후보 전체를 검토; 예산 만료로 한 sweep도 못 끝냈으면 그대로 기록. guard 무력화, 전체 conflict 행렬, 거대한 dense incidence 및 10월 cut-MILP의 무제약 해 사용 금지.
5. **검증·계측 설계.** 승인 후 작은 고정 fixture에서 기존/packed mask·제약/후보순서·동률·교환 및 작은 전수해 대조, coarse domain/target·mesh fingerprint 일치, 저장 배치 독립 direct raycast 확인 후 큰 실행으로 넘어간다. 각 worker는 단일 K·단일 소켓/스레드·새 process·빈 알고리즘 cache. 방법 간 물리 mask나 준비시간 공유 금지(OS cache 상태는 기재). 4 인스턴스 × 5 arms(랜덤 3개 포함) × 2 timing repeats = **40 workers**, 정해진 seed로 순서 섞기, 동시 1개. 형상/targets, 후보 enumerator/인덱스, source I/O·투영·optical ranking, scene/BVH, LOS, FOV/packing/쓰기, 선택/교환, 검산/저장, 전체 process wall을 구분. 주 online은 입력 읽기부터 배치 반환까지(mask 작성 포함); 독립 검산·프로세스 시작까지 포함한 end-to-end도 별도. 실제 rays/호출·unique XYZ·pose 평가·미완료 sweep·RSS·디스크도 기록한다.
6. **평가.** union%, critical%, overlap%, 설치 수·비용·제약 만족 및 실패 종류, 시간별 첫 feasible·coverage·목표까지 시간을 보고한다. 제안 예산: online 최대 3,600초 soft(전처리 포함), 그 안에서 동일 선택기 최대 600초; 1/5/10/30/60/300/900/1,800/3,600초와 종료 시점 구분. 60초 내 full mask조차 완성되지 않았으면 “그 시각 feasible 미관측”이지 coverage 0이 아니다. 종료값 비교와 같은 시각 비교를 나눈다. full 휴리스틱은 이산 최적 인증이 아니다. verified full bound가 없으면 전역 regret이나 최소 대수를 쓰지 않는다. offline 구축비 포함 상각은 같은 품질·제약에 도달한 쌍에서만 계산한다.

**예상 자원(계획 추정치, 측정 아님).** M=pose 수, N=target 수. mask 하나의 bytes는 M×ceil(N/8), float32 pose 배열을 저장하면 추가 20M bytes. ray는 대략 조회한 고유 XYZ×N(실제 제출 수를 별도 계측). FOV/packing은 대체로 M×N, 교환/optical ranking은 여러 번 스캔한다. 작은 Q가 모든 계산을 M/256만큼 줄이지 않는다.

| 지도 | dense pose 계획 추정 | 물리 packed mask/scene 1회 | mask 작성만의 1차 외삽 |
|---|---:|---:|---:|
| A T120 | coarse 84 XY × 약 8~24(측면 cell·bin 경계에 민감) × 1,665 ≈ 112만~336만 | 약 2.5~7.5 GiB | 약 7~26분 |
| B160 | coarse 74 XY × 약 8 × 1,665 ≈ 99만 | 약 0.51 GiB | 약 1.5~2분 |

외삽 근거는 10월 기록의 mask당 target 연산 약 2.1~2.4×10⁻⁸초/pose/target이다. **다른 구현·HDD·BVH의 속도 보증이 아니다.** 전체 40 workers는 full 8회·기타 32회. 계획상 full당 10~60분, 나머지당 1~30분을 잡으면 순차 약 **2~24시간**(반올림); 전체 optical fill이 오래 걸리면 더 걸린다. 40×3,600초=40시간은 **명목 온라인 예산 합**일 뿐 hard wall 상한이 아니다. full 물리 archive를 네 번씩 보존하면 약 12~32 GiB, 임시 optical/인덱스/검산·여유 포함 HDD **100 GiB 이상 가용**, 시작 시 RAM 64 GiB 이상·worker RSS 32 GiB 중단 가드를 제안한다. 승인 뒤 첫 단계는 *새 도메인의 geometry-only count*와 바이트 상한 산출이다. 예상 공간/guard를 넘으면 중단·재승인하며 지도/후보 수를 결과에 맞춰 바꾸지 않는다.

**시작 게이트:** 현 `_r1`의 manifest/report complete + validation passed 및 worker 종료 → 분석안 승인·버전 고정 → 구현·작은 검증 → 자원 preflight → 별도 새 root. 현 실행이 실패하면 자동으로 시작하지 않는다.

## 2B. 정식 실행 최종 분석 동결안 (2026-12-03 KST, 승인 전)

**성격:** 이미 일부 중간 결과가 대화에서 알려진 개발 실험이다. 아래는 **나머지 결과를 열기 전 작성한 분석 제안**이지 실험 시작 전 사전등록이나 독립 확증 시험이 아니다. 승인 시각·버전·이 문서 hash·정식 spec/worker hash를 남기고 이후 변경은 날짜/이유와 탐색 분석 표시. 현재 승인·등록·분석 실행은 하지 않았다.

1. **분모와 잠금.** 종료 게이트 통과 후 `_r1` 단독으로 기대 184조건·7,360 ID/role, 누락/중복, 3 repeats, random 3 seeds, domain/proposal hash, 제약·검산, 실행 cohort를 확인한다. 실패 root의 27건, smoke, 영종, 미사용 지도 결과를 섞지 않는다. 결측/실행 오류는 별도 표기하고 0 대입 금지. 주요 시점은 준비 포함 **60초**. 최종 반환과 60초 이후 soft overrun은 별도다.
2. **주 비교.** 같은 지도·scene·profile·K·repeat·실행 cohort에서 같은 `greedy_repair_swap`로 library와 full 비교. 둘 다 60초 안에 feasible일 때 **손실 d = C_full(60) − C_library(60)**, 단위 %p; 음수는 library 우세. **허용 d≤1.0%p, 큰 손실 d>3.0%p**를 연구상 기술 기준으로 제안한다(현장 요구치 아님; 1%p는 기존 논의에 등장했음). 정확히 1은 허용, 3은 큰 손실 아님. one-sided 허용률과 절대차 ≤1인 비율을 혼동하지 않는다. 임계 0.5/2/5%p는 보조 민감도. paired feasible 수/전체 수와 feasibility 차이를 항상 함께 보고한다. 보조로 MILP 고정 동일 비교, full plain GREEDY, geometry_union 및 양 선택기 간 proposal×selector 교호 차이를 **공통 조건 집합**에서 보고한다.
3. **feasibility 표를 먼저 제시.** 아래 표를 comparator별로 반복: X=geometry_union, random 또는 full. 같은 선택기/시각에서 네 행은 중복 없이 전수 집계한다. random은 library의 같은 관측을 세 번 독립 표본처럼 세지 않고 seed별 표와 1/3 가중 표를 병기한다. 열의 full online은 동일 선택기/동일 cohort·repeat. long full-domain MILP는 동일 조건의 *별도* 1회다. X=full이면 online 열과 행 분류가 당연히 연동된다.

   | library vs 비library X, t=60초 | 쌍 수 / 분모 | full online 만족 | full online 미관측 | long full feasible | long full 불가능 인증 | long full 미해결 |
   |---|---:|---:|---:|---:|---:|---:|
   | library만 만족 | TBD | | | | | |
   | X만 만족 | TBD | | | | | |
   | 둘 다 만족 | TBD | | | | | |
   | 둘 다 미달 | TBD | | | | | |

   두 블록(online 두 열, long 세 열)은 **각각** 쌍 수에 합산된다. 같은 cohort의 full online 매칭이 없으면 그 블록에 N/A 열과 수를 추가한다. 실행 오류/결측은 네 행 바깥. “미달”은 그때까지 feasible 해를 **관측 못함**이다. preselection 예산 소진, heuristic 실패, MILP 시간 내 미발견, pool에서 불가능 인증, **전체 후보**에서 불가능 인증을 각각 구분한다. subset 불가능은 도로 전체 불가능이 아니다. full 인증과 모순되는 feasible 해가 있으면 해당 결과 해석을 중단한다.

4. **분포와 집계.** 원시 paired d의 평균·P50/P75/P90/P95·최대·임계 초과 수/분모 및 최악 조건을 보고한다(선형 보간 분위수). 지도별로 먼저 같은 조건에서 반복 평균, random은 같은 repeat에서 seed 평균 및 feasible seed 수/3; 서로 다른 seed 수로 조건 가중치가 바뀌지 않게 한다. 양자가 feasible인 seed의 품질과 전체 seed의 성공 확률을 분리하고, 세 seed 전부 feasible인 조건의 민감도도 낸다. 각 지도 내 scene/profile/K 조건을 균등 가중하고 최종 macro는 **8개 지도 균등 가중**. raw 분위수와 지도 평균의 범위를 따로 표시한다. 지도 하나씩 제외한 macro 범위, track·가림·profile·K별 표를 보조로 낸다. 반복과 seed를 독립 지도처럼 세지 않고, 8개 개발 지도로 모집단 비열등성을 선언하지 않는다.
5. **random 및 reference.** 같은 선택기 library−random, library−geometry_union 차이를 %p로 별도 제시(부호 명시); best-of-3 random, 사후 best selector 금지. 검증된 long full incumbent와의 차이는 feasible 해 간 비교다. 유효한 full-domain 상한 U가 있으면 target 개수 L(t), N으로 **100(U−L(t))/N %p**를 별도 표시하고 bound 출처·gap·status를 함께 낸다. 상한 없음은 NA. 정체, 작은 incumbent 차이 또는 제한시간 종료만으로 near-optimal 인증 금지.
6. **시간 분해와 censoring.** job JSON에서 preparation/planning/visibility/selection 및 미분류 overhead, online, validation, 가능하면 worker wall, ray·Q·library/fill 수를 별도 집계한다. `online`에 이미 포함된 시계를 더하지 않는다. 1/5/10/30/60초까지 **실제로 기록된** 최선 feasible coverage/도달률, 50/70/90% 최초 관측시각을 보고한다. 미도달은 60초 우측 검열, 도달자 시간만으로 전 방법 평균을 만들지 않는다. MILP warm start 시간 누락 때문에 최초 관측은 보수적이며 반환 해를 이전 시각으로 소급하지 않는다. 2-worker 내 매칭을 주 시간 분석, 순차 257건은 매칭 가능한 쌍만 별도, 전환 1건은 시간 비교 제외; 제외 수 공개. 1,800초 reference를 같은 시간 경쟁자로 놓지 않는다.
7. **판정과 상각.** feasible 두 해의 평균 손실만으로 이득을 선언하지 않는다. feasible 가능성, paired 허용률·큰 손실 꼬리, 같은 품질 도달시간을 함께 보고, subset 때문에 실패한 조건을 지도별로 남긴다. 양쪽 같은 품질 도달 및 같은 timing cohort에서만 break-even = ceil(기록된 source 구축초 / (full초 − library초)); 분모≤0이면 손익분기 없음, 한쪽 미도달이면 비교불가. 1/10/100/1,000회 재사용 비용을 별도 표시한다. source worker 시간 합은 현장 견적이 아닌 과거 비용 proxy다. 결과가 엇갈리면 무조건적 속도·품질 우위를 쓰지 않는다.

**미실행 확인:** 이 검토의 계산 경로 실행은 10월 runner의 계획 전용 dry-run 2회뿐이다. 기존 파일·프로세스를 수정하지 않았고 raycast, solver, 테스트, 현 실행의 성능 분석, 새 실험 예약/실행을 하지 않았다. 다음 결정은 **B의 지표·임계값과 A의 규모·비교군을 승인할지**이다.
