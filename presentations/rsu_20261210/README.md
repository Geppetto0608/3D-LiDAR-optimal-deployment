# 새 교차로에서 어디부터 평가할 것인가?

**[발표 PPTX (18장, 한국어, 발표자 노트)](RSU_LiDAR.pptx)** · [열람용 PDF](RSU_LiDAR.pdf) · [실험 전체 이력](../../README.md) · [12월 6일 기준 논문 작업본](../../TR-C/revision_01/pdf/TRC_manuscript.pdf). 논문 작업본에는 12월 8~10일의 CARLA 결과가 들어 있지 않다.

![동일 주행을 재생한 CARLA 교차로 상공 RGB 사진](scene/junction.png)

**질문.** 이미 계산한 도로 배치를 재사용하면, 처음 보는 도로에서 제한된 자세 평가 기회로 좋은 설치안을 먼저 제안할 수 있는가? 합성 지도에서는 같은 256자세의 무작위 후보보다 유리했다. 실제 도로 형상에서 비용·서비스 우위는 일관되지 않았다. CARLA에서 전체 검출 평가는 비쌌고 라이브러리 배치는 실제로 차량을 검출했지만, 같은 예산의 비라이브러리 대비 검출 우위는 아직 시험하지 않았다.

## 실험 순서와 근거

| 발표 | 어떻게 했나 / 무엇을 비교했나 | 읽을 자료 |
|---|---|---|
| 1~5. 연구 개요·기본 모형 | 지주 위치·높이·방향을 결합한 후보에서 최대 K개 선택. 정적 LOS·FOV와 조건별 비용·중복·중요구역 하한. A는 교차로 유형별 전이, B는 구간 조합. 초기 GREEDY/MILP와 전체도로 MAPPO v2/v3는 후속 국소 MAPPO와 다름 | [물리·학습·과거 세미나 명세](../../README.md), [A/B 저장·인증 규칙](../../LIBRARY_STORAGE_PROTOCOL.md), [11월까지의 수식과 통합 현황](../../RESEARCH_STATUS_20261127.md) |
| 6. 10월 전이와 보정 | 같은 초기값에 LS / fresh MAPPO. 4개 개발 도로에서 K=3,4 전체 격자 기준선과 같은 target density로 대조 | [초기값별 18행](tables/prototype_full_grid_comparison.csv), [전체 격자 기준선 8행](tables/prototype_full_grid_summary.csv) |
| 7. 같은 Q·선택기 | 신규 형상 보류 실험, 개발 지도 8개 정식 비교, 기하 보충 고정 대조를 구분. 실패·시간 내 미발견은 0% coverage로 처리하지 않음 | [보류 지도 검수](../../docs/research/RESERVED_AUDIT_20261202.md), [분석 동결](../../docs/research/TRC_FACTORIAL_ANALYSIS_FREEZE_v1.0.md), [정식 결과](../../docs/research/TRC_FACTORIAL_FINAL_ANALYSIS_20261204.md), [선택기별 효과](tables/trc_factorial_analysis_effects.csv), [보충 고정 결과](../../TR-C/revision_01/fill_evidence/summary.json) |
| 8. 설치 밀도 | 중심선·평행 설치선을 늘리고 target과 선택기를 유지. Q=256/512 및 전체 후보에서 첫 목표 도달시각과 최종 반환을 분리 | [270개 평가 결과와 재현 명령](../../docs/research/TRC_SIDEWALK_WIDTH_LADDER_RESULTS_20261204.md) |
| 9. 인천 도로와 설치 결정 | 공개지도·지주 자료로 영종/청라 및 추가 구역 평가. 도로 표본과 횡단보도 요구, 비용지수, 서비스 하한. 자세 예산과 조사 지주 예산을 구분 | [빈 캐시 전이](../../docs/research/TRC_COLD_TRANSFER_RESULTS.md), [터널·교량 제외 청라 재최적화](../../docs/research/TRC_CHEONGNA_REOPT_RESULTS.md), [4개 구역](../../docs/research/TRC_SPATIAL_TRANSFER_RESULTS.md), [조사 8곳 사례](../../docs/research/TRC_POLE_SURVEY_RESULTS.md) |
| 10. 적응·학습 비교 | 설치선 폐쇄, 이중 관측각, 후보 순차 질의, source 쌍별 역할 및 학습 여부의 추가 효과를 독립 비교 | [조건 전이](../../TR-C/revision_01/CONDITION_TRANSFER_RESULTS.md), [적응 질의](../../TR-C/revision_01/ADAPTIVE_RESULTS.md), [쌍별 역할](../../TR-C/revision_01/PAIR_ROLE_RESULTS.md), [학습 규칙](../../TR-C/revision_01/TRUST_GATE_RESULTS.md) |
| 11~13. CARLA 관측·비용 | 재생 차량 및 기준 LiDAR 일치 점검 → PointPillars 개발 학습 → 1,080자세 × 3주행 수집 → 전체 GREEDY 선택. 목표는 비용 측정, 전역 최적해 인증이 아님 | [재생·검출기 점검](../../TR-C/revision_01/CARLA_FOLLOWUP_QUEUE.md), [G1 명세·실행 명령](../../TR-C/revision_01/CARLA_G1_COST.md), [단계별 시간](tables/g1_time.csv), [GREEDY 2단계](tables/greedy.csv) |
| 14~18. CARLA 배치와 연속성 | 기존 source에서 대수별 하나씩 제안. 주행 0·1에서 상한별 선택을 동결한 뒤 같은 교차로 주행 2로 확인. 별도 학습 선택기 실험은 K=2쌍 12개 | [K≤10 명세](../../TR-C/revision_01/CARLA_LIBRARY_K10.md), [대수별 성능·시간·실제 선택](tables/library_k.csv), [선택기 비교](tables/handoff.csv), [실제 배치 좌표](tables/junction_189_poses.csv) |

더 오래된 실험은 [실행 디렉터리 목록](../../TR-C/evidence/run_roots.csv), [집계 파일 목록](../../TR-C/evidence/aggregate_tables.csv), [12월 6일까지의 경량 집계 262개 ZIP](../../TR-C/evidence/aggregate_tables.zip)에 있다. 원래 파일명의 날짜와 실험 범위를 유지했다. 여러 판본을 한 모집단처럼 합산하지 않는다.

## 사진이 보여 주는 것

[교차로 상공 PNG](scene/junction.png) · [지주 높이 PNG](scene/pole.png) · [카메라 좌표·프레임·녹화 SHA-256](scene/capture.json).
CARLA 1.0에서 **Town10HD_Opt, 교차로 189의 G1 주행 2 녹화**를 별도 GPU 렌더링 서버로 재생했다. 프레임 52558에서 30 m 안 차량은 9대였다. 7대안 자세 665의 위치 부근에서 RGB 카메라를 수평에 더 가깝게 두었다. LiDAR 광선이나 검출 상자를 덧그리지 않았다. 사진은 성능 측정 후 별도 촬영한 시뮬레이션 장면이지 인천 현장 사진이 아니다. 시뮬레이터·지도 자산: CARLA 프로젝트.

## 시간과 성능을 인용할 때

- G1의 52,171.50초는 **점군 수집 포함**. [선택 시간](tables/greedy.csv)은 후보별 계측 합이므로 초기화 등까지 포함한 선택 단계 전체 시간과 약간 다르다.
- K별 CSV의 `*_artifact_interval_s`는 같은 단계 안에서 **원 실행의 파일 저장 시각 차이**로 복원한 근사치다. 최초는 차량 목록 저장부터, 다음은 직전 K 결과 저장부터다. 순차 처리 중 단독 검출을 캐시했다. 배치 생성·점군 수집·검출기 학습 시간을 포함하지 않는다. Git clone 시각으로 다시 계산하면 안 된다.
- AP@0.5는 검출 지표(점), coverage는 도로 표적 비율(%), 두 coverage 차이는 %p다. ‘위험지수’는 방문 중 3프레임 이상 연속 미검출 비율과 경계 11프레임 중 단절된 사건 비율의 평균이다. 사고 확률이나 tracker의 ID 유지율이 아니다.
- 7대는 확인 주행을 열기 전 선택한 안, 9대는 확인 결과를 본 뒤의 최고안. G1의 K=2 AP는 3개 **선택** 주행 합산이다. K≤10의 **확인** AP처럼 인용하지 않는다. 기하 GREEDY·무작위 K≤10 목록은 고정됐지만 검출 성능은 미측정이다.
- 12월 10일 별도 K≤10 융합 검출기용 데이터 수집이 진행 중임을 확인했다. 위 표는 기존 K=1~3 학습 검출기 결과로, 신규 검출기 성능 예측이나 완료 보고가 아니다.

## 열기와 재현

발표만 보거나 편집하려면 PPTX/PDF 외에 필요한 파일이 없다. 저장소 루트에서 PPT를 다시 생성할 때는 Python의 `python-pptx`, `matplotlib`, 한글 글꼴 Noto Sans CJK KR이 필요하다. PDF 변환은 LibreOffice를 사용한다. **슬라이드 빌드는 CARLA·CUDA·검출기 없이 동작한다.**

```bash
python presentations/rsu_20261210/build_slides.py
libreoffice --headless --convert-to pdf --outdir presentations/rsu_20261210 presentations/rsu_20261210/RSU_LiDAR.pptx
```

대형 원본을 보유한 서버에서만 아래 두 작업을 실행할 수 있다. 표 추출은 원본을 읽고, 촬영은 별도 루프백 포트로 자체 서버만 시작·종료한다. 모두 새 출력 위치를 사용한다.

```bash
ARCHIVE=/mnt/hdd/hj_ws_results
python presentations/rsu_20261210/export_evidence.py "$ARCHIVE" results /tmp/rsu-tables-repeat
C="$ARCHIVE/carla_1_0"
VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json DISPLAY=:1 \
"$C/venv/bin/python3" -I -B presentations/rsu_20261210/capture_scene.py \
  "$ARCHIVE/trc_carla_g1_20261208_r1" /tmp/rsu-scene-repeat \
  --server "$C/package/Carla-1.0-Linux-Shipping/CarlaUnreal/Binaries/Linux/CarlaUnreal-Linux-Shipping" \
  --loopback-shim "$HOME/.local/share/trc-pcdet-20261207/loopback.so" --gpu 2
```

[입력 hash 목록](tables/source_sha256.json)은 표 재추출용이다. 원시 점군, 전체 visibility 캐시, 녹화 원본, 가중치, 라이선스 파일, 제3자 거리영상은 GitHub 배포 대상에서 제외했다. 이 자료만으로 원시 검출기 추론까지 독립 재실행할 수 있다는 뜻은 아니다.
