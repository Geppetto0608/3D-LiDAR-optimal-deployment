# 새 교차로에서 어디부터 평가할 것인가?

**[발표 PPTX: 본편 13장 + 부록 4장](RSU_LiDAR.pptx)** · [열람용 PDF](RSU_LiDAR.pdf) · [20초 검출 영상 (MP4)](video/drive2_k7.mp4) · [이전 상세판 22장](https://github.com/Geppetto0608/3D-LiDAR-optimal-deployment/blob/a77f218/presentations/rsu_20261210/RSU_LiDAR.pdf) · [실험 전체 이력](../../README.md).

[![같은 시점의 CARLA 주행과 7대 융합 점군·차량 검출: 영상을 보려면 클릭](video/poster.jpg)](video/drive2_k7.mp4)

PowerPoint는 슬라이드 쇼 **10장**에서 영상을 클릭하면 오프라인으로 재생된다. PDF는 같은 장의 링크로 MP4를 연다. 왼쪽은 CARLA 교차로 189에서 재생한 주행 장면, 오른쪽은 같은 차량 배치를 본 7대 LiDAR의 실제 점군과 PointPillars 예측이다. 확인 주행 2 전체 200프레임(10 Hz)을 사용했다. 녹색은 정검출, 주황은 미검출, 분홍은 오검출이다. ID는 시뮬레이터 정답 차량을 대조하는 용도이며 추적기 출력이 아니다. [프레임별 정답·정검출·미검출·오검출 수와 검산 정보](video/video.json).

| 본편 | 내용 |
|---|---|
| 2~6장 | 배치 전이, 십자 교차로 라이브러리, 실험 조건, 영종 OSM·지주, 정적 결과 |
| 7~10장 | CARLA 도로 범위, 7·9대 설치 지도, 검출기 학습 흐름, 실제 영상 |
| 11~13장 | 대수별 성능, 계산시간, 완료한 일과 다음 비교 |
| 부록 14~17장 | 연결도로 라이브러리, 영종 조사 목록 비교, 선행 실험, 1~10대 전체 결과 |

**질문.** 이미 계산한 도로 배치를 재사용하면, 처음 보는 도로에서 제한된 자세 평가 기회로 좋은 설치안을 먼저 제안할 수 있는가? 합성 지도에서는 같은 256자세의 무작위 후보보다 유리했다. 실제 도로 형상에서 비용·서비스 우위는 일관되지 않았다. CARLA에서 전체 검출 평가는 비쌌고 라이브러리 배치는 실제로 차량을 검출했지만, 같은 예산의 비라이브러리 대비 검출 우위는 아직 시험하지 않았다.

## 배치 그림

| 장 | 그림 (PNG / 별도 PDF) | 데이터가 보여 주는 것 |
|---|---|---|
| 3 | [합성 교차로 배치 전이](figures/library_transfer.png) · [PDF](figures/library_transfer.pdf) | 폭 7·14 m 원본의 저장 자세 4개와 12 m 도로에 보간한 설치 위치·yaw. 10월 8일의 대응 가능 사례이며 모든 도로에서 보간된 것은 아니다. |
| 5 | [영종하늘도시 OSM과 지주](figures/yeongjong_osm.png) · [PDF](figures/yeongjong_osm.pdf) | 네 교차로의 위치와 YH097 확대. 기존 가로등 12개에서 선택된 두 시설물 ID와 yaw. 실제 공사나 설치 승인을 뜻하지 않는다. [공개지도·시설물 출처](../../data/public/yeongjong_20261202/README.md), 지도 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. |
| 8 | [CARLA 배치·중첩 지도](figures/carla_placement.png) · [PDF](figures/carla_placement.pdf) | 교차로 189의 후보 54곳과 라이브러리 7·9대안. 색은 주행 0의 점군 기준 셀별 센서 수(0, 1, 2 이상)이고, 영상은 별도 확인 주행 2의 차량 검출이다. 두 지도는 같은 좌표·축척이다. |
| 14 | [연결 구간 라이브러리](figures/corridor_library.png) · [PDF](figures/corridor_library.pdf) | 길이 80 m, 폭 12 m인 직선·45° 회랑의 저장 후보와 K=3 union 해. 두 source를 독립적으로 계산했으며, 한 도로에서 다른 도로로 전이한 결과가 아니다. |
| 15 | [영종 지주 조사 목록과 배치](figures/survey_shortlists.png) · [PDF](figures/survey_shortlists.pdf) | 12월 6일 연결 교차로 사례: 같은 지도 위에서 각 방법의 조사 목록 8곳과 최종 모의 배치 2곳을 구분한다. 합집합 14곳만 표시한다. [실험 결과](../../docs/research/TRC_POLE_SURVEY_RESULTS.md), 지도 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. |

저장된 [그림용 좌표·입력 해시](figures/placement_evidence.json), 공개지도, 발표 CSV로 재생성한다. 새 다운로드·최적화·검출 추론은 필요 없다.

```bash
python presentations/rsu_20261210/placement_figures.py
```

원본 서버에서만 좌표·셀 관측 수를 다시 추출하려면 같은 명령에 `--extract /mnt/hdd/hj_ws_results`를 붙인다. 영종은 [선택 결과](../../data/public/yeongjong_20261202/decision_pilot_v1/decisions.csv)와 [후보 좌표](../../data/public/yeongjong_20261202/decision_pilot_v1/domains.json)를 직접 읽는다.

## 실험 순서와 근거

아래 번호는 [이전 상세판](https://github.com/Geppetto0608/3D-LiDAR-optimal-deployment/blob/a77f218/presentations/rsu_20261210/RSU_LiDAR.pdf)의 장 번호다. [12월 6일 논문 작업본](../../TR-C/revision_01/pdf/TRC_manuscript.pdf)에는 CARLA 결과가 들어 있지 않다.

| 상세판 장 번호 | 어떻게 했나 / 무엇을 비교했나 | 읽을 자료 |
|---|---|---|
| 1~5. 연구 개요·기본 모형 | 지주 위치·높이·방향을 결합한 후보에서 최대 K개 선택. 정적 LOS·FOV와 조건별 비용·중복·중요구역 하한. A는 교차로 유형별 전이, B는 구간 조합. 초기 GREEDY/MILP와 전체도로 MAPPO v2/v3는 후속 국소 MAPPO와 다름 | [물리·학습·과거 세미나 명세](../../README.md), [A/B 저장·인증 규칙](../../LIBRARY_STORAGE_PROTOCOL.md), [11월까지의 수식과 통합 현황](../../RESEARCH_STATUS_20261127.md) |
| 6. 10월 전이와 보정 | 같은 초기값에 LS / fresh MAPPO. 4개 개발 도로에서 K=3,4 전체 격자 기준선과 같은 target density로 대조 | [초기값별 18행](tables/prototype_full_grid_comparison.csv), [전체 격자 기준선 8행](tables/prototype_full_grid_summary.csv) |
| 7. 같은 Q·선택기 | 신규 형상 보류 실험, 개발 지도 8개 정식 비교, 기하 보충 고정 대조를 구분. 실패·시간 내 미발견은 0% coverage로 처리하지 않음 | [보류 지도 검수](../../docs/research/RESERVED_AUDIT_20261202.md), [분석 동결](../../docs/research/TRC_FACTORIAL_ANALYSIS_FREEZE_v1.0.md), [정식 결과](../../docs/research/TRC_FACTORIAL_FINAL_ANALYSIS_20261204.md), [선택기별 효과](tables/trc_factorial_analysis_effects.csv), [보충 고정 결과](../../TR-C/revision_01/fill_evidence/summary.json) |
| 8. 설치 밀도 | 중심선·평행 설치선을 늘리고 target과 선택기를 유지. Q=256/512 및 전체 후보에서 첫 목표 도달시각과 최종 반환을 분리 | [270개 평가 결과와 재현 명령](../../docs/research/TRC_SIDEWALK_WIDTH_LADDER_RESULTS_20261204.md) |
| 9. 인천 도로와 설치 결정 | 공개지도·지주 자료로 영종/청라 및 추가 구역 평가. 도로 표본과 횡단보도 요구, 비용지수, 서비스 하한. 자세 예산과 조사 지주 예산을 구분 | [빈 캐시 전이](../../docs/research/TRC_COLD_TRANSFER_RESULTS.md), [터널·교량 제외 청라 재최적화](../../docs/research/TRC_CHEONGNA_REOPT_RESULTS.md), [4개 구역](../../docs/research/TRC_SPATIAL_TRANSFER_RESULTS.md), [조사 8곳 사례](../../docs/research/TRC_POLE_SURVEY_RESULTS.md) |
| 10. 적응·학습 비교 | 설치선 폐쇄, 이중 관측각, 후보 순차 질의, source 쌍별 역할 및 학습 여부의 추가 효과를 독립 비교 | [조건 전이](../../TR-C/revision_01/CONDITION_TRANSFER_RESULTS.md), [적응 질의](../../TR-C/revision_01/ADAPTIVE_RESULTS.md), [쌍별 역할](../../TR-C/revision_01/PAIR_ROLE_RESULTS.md), [학습 규칙](../../TR-C/revision_01/TRUST_GATE_RESULTS.md) |
| 11~16. CARLA 범위·학습·검출·비용 | 도로 평가 경계, 재생 점검, 지도학습한 PointPillars → 융합 점군과 실제 예측 상자 → 전체 GREEDY 비용 | [검출기 학습·분리](../../TR-C/revision_01/CARLA_DETECTOR_DEVELOPMENT.md), [점군·검출 그림](detection/pointpillars.png), [프레임 검산](detection/frame.json), [G1 명세·실행 명령](../../TR-C/revision_01/CARLA_G1_COST.md), [단계별 시간](tables/g1_time.csv), [GREEDY 2단계](tables/greedy.csv) |
| 17~22. 배치·연속성·진행 현황 | 대수별 1개 제안. 주행 0·1로 상한별 선택 후 주행 2로 확인. K=2의 12쌍 선택기 실험 및 신규 K≤10 검출기 수집은 별도 | [K≤10 명세](../../TR-C/revision_01/CARLA_LIBRARY_K10.md), [대수별 성능·시간](tables/library_k.csv), [선택기 비교](tables/handoff.csv), [배치 좌표](tables/junction_189_poses.csv), [시각 고정 진행 현황](tables/stage_snapshot.json) |

더 오래된 실험은 [실행 디렉터리 목록](../../TR-C/evidence/run_roots.csv), [집계 파일 목록](../../TR-C/evidence/aggregate_tables.csv), [12월 6일까지의 경량 집계 262개 ZIP](../../TR-C/evidence/aggregate_tables.zip)에 있다. 원래 파일명의 날짜와 실험 범위를 유지했다. 여러 판본을 한 모집단처럼 합산하지 않는다.

## 사진이 보여 주는 것

[교차로 상공 PNG](scene/junction.png) · [지주 높이 PNG](scene/pole.png) · [카메라 좌표·프레임·녹화 SHA-256](scene/capture.json).
CARLA 1.0에서 **Town10HD_Opt, 교차로 189의 G1 주행 2 녹화**를 별도 GPU 렌더링 서버로 재생했다. 프레임 52558에서 30 m 안 차량은 9대였다. 7대안 자세 665의 위치 부근에서 RGB 카메라를 수평에 더 가깝게 두었다. LiDAR 광선이나 검출 상자를 덧그리지 않았다. 사진은 성능 측정 후 별도 촬영한 시뮬레이션 장면이지 인천 현장 사진이 아니다. 시뮬레이터·지도 자산: CARLA 프로젝트.

## 어느 범위에서 무엇을 검출했나?

인천 연구는 여러 **구역**의 지주·도로·횡단보도를 사용한 정적 관측 분석이다. CARLA 배치 결과는 **Town10HD 교차로 189 한 곳**에서 나왔다. 중심 반경 55 m 이내의 지주를 후보로 삼고, 검출기는 중심 기준 X·Y ±48 m 점군을 읽는다. 평가는 교차로 경계 사각형과 **경계에서 바깥으로 약 40 m 뻗은 각 진입·진출 주행 차로**의 합집합 안에 중심이 있는 차량을 대상으로 했다. 따라서 도시 전체도, 중심 반경 40 m 원도 아니다.

![확인 주행의 실제 융합 LiDAR 점군과 차량 예측·정답](detection/pointpillars.png)

사전에 선택한 7대 배치, 확인 주행 2의 중간 tick 100(0부터 시작)을 지정해 기존 가중치로 재추론했다. **416,625점, 평가 대상 차량 23대 중 정검출 13·미검출 10·오검출 0**이었다. 주황 점선은 정답이 있지만 놓친 차량, 녹색 실선은 맞은 예측이다. 보라색 사각형은 검출기 입력 경계이며 미검출 10대 중 5대는 정답 중심이 이 경계 밖이다. 모든 미검출을 지주 배치나 가림 탓으로 돌릴 수 없다. 3D IoU ≥0.5, 검출 점수 ≥0.30으로 대응시킨 차량 슬롯 13개가 기존 프레임 기록과 일치했다. [예측 좌표·점수·GT와 체크포인트 hash](detection/frame.json). 사진과 동일 프레임이 아니며, 한 프레임의 검출 대수는 주행 전체 AP가 아니다.

**어떤 학습인가?** 배치 규칙을 강화학습한 것이 아니라, CARLA 차량의 3D 정답 상자로 **OpenPCDet PointPillars 검출기**를 처음부터 지도학습했다. 1~3대 융합 XYZI → 기둥별 특징 → 평면 특징 지도 → 차량 존재 점수·3D 상자·방향을 출력한다. Town10HD 학습 교차로 3곳(12주행 576프레임), 검증 교차로 1곳(2주행 96프레임)을 분리했다. AdamW, 학습률 0.001, batch 4, 90° 단위 회전 증강, 6 epochs·864 updates. 개발 검증 AP@0.5는 35.10이다. 평가할 지주·자세를 고르는 라이브러리 전이 및 GREEDY와 역할이 다르다.

**진행 스냅샷 (12월 10일 18:08 KST).** 기존 검출기와 교차로 189의 배치 평가는 완료됐다. 새 1~10대 검출기용 자료는 훈련 **84/84주행(6,720프레임)**, 검증 **10/10주행(800프레임)** 수집 완료이며 새 모델은 학습 중이었다. 영상과 발표의 배치별 AP는 기존 검출기 결과다.

## 시간과 성능을 인용할 때

- G1의 52,171.50초는 **점군 수집 포함**. [선택 시간](tables/greedy.csv)은 후보별 계측 합이므로 초기화 등까지 포함한 선택 단계 전체 시간과 약간 다르다.
- K별 CSV의 `*_artifact_interval_s`는 같은 단계 안에서 **원 실행의 파일 저장 시각 차이**로 복원한 근사치다. 최초는 차량 목록 저장부터, 다음은 직전 K 결과 저장부터다. 순차 처리 중 단독 검출을 캐시했다. 배치 생성·점군 수집·검출기 학습 시간을 포함하지 않는다. Git clone 시각으로 다시 계산하면 안 된다.
- AP@0.5는 검출 지표(점), coverage는 도로 표적 비율(%), 두 coverage 차이는 %p다. ‘위험지수’는 방문 중 3프레임 이상 연속 미검출 비율과 경계 11프레임 중 단절된 사건 비율의 평균이다. 사고 확률이나 tracker의 ID 유지율이 아니다.
- 7대는 확인 주행을 열기 전 선택한 안, 9대는 확인 결과를 본 뒤의 최고안. G1의 K=2 AP는 3개 **선택** 주행 합산이다. K≤10의 **확인** AP처럼 인용하지 않는다. 기하 GREEDY·무작위 K≤10 목록은 고정됐지만 검출 성능은 미측정이다.
- 별도 K≤10 융합 데이터와 신규 학습의 시점별 상태는 위 스냅샷을 따른다. 위 표는 기존 K=1~3 학습 검출기 결과로, 신규 검출기 성능 예측이나 완료 보고가 아니다.

## 열기와 재현

발표만 보거나 편집하려면 PPTX/PDF 외에 필요한 파일이 없다. 저장소 루트에서 PPT를 다시 생성할 때는 Python의 `python-pptx`, `matplotlib`, 한글 글꼴 Noto Sans CJK KR이 필요하다. PDF 변환은 LibreOffice를 사용한다. **슬라이드 빌드는 CARLA·CUDA·검출기 없이 동작한다.**

```bash
python presentations/rsu_20261210/build_slides.py
PDF_TMP=$(mktemp -d)
python presentations/rsu_20261210/build_slides.py --poster-only --output "$PDF_TMP/RSU_LiDAR.pptx"
libreoffice --headless --convert-to pdf --outdir presentations/rsu_20261210 "$PDF_TMP/RSU_LiDAR.pptx"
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

기존 G1 원본과 OpenPCDet 전용 GPU 환경이 있는 서버에서 프레임 그림만 재생성하는 명령(모델 학습이나 서버 기동 없음):

```bash
CUDA_VISIBLE_DEVICES=2 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  "$HOME/.local/share/trc-pcdet-20261207/venv/bin/python" -I -B \
  presentations/rsu_20261210/render_detection.py "$ARCHIVE/trc_carla_g1_20261208_r1" \
  "$ARCHIVE/trc_carla_library_k10_20261208_r1" /tmp/rsu-frame-repeat
```

전체 확인 주행 영상의 재현 명령이다. 위와 같은 CARLA/검출기 환경, H.264 인코딩이 가능한 FFmpeg가 필요하다. 별도 카메라 재생의 200프레임마다 원 주행 차량 위치가 일치해야 하며, 저장된 정답·검출 슬롯과 재추론 결과가 맞아야 영상을 저장한다.

```bash
VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json DISPLAY=:1 \
"$C/venv/bin/python3" -I -B presentations/rsu_20261210/capture_scene.py \
  "$ARCHIVE/trc_carla_g1_20261208_r1" /tmp/rsu-rgb-repeat --drive-video \
  --server "$C/package/Carla-1.0-Linux-Shipping/CarlaUnreal/Binaries/Linux/CarlaUnreal-Linux-Shipping" \
  --loopback-shim "$HOME/.local/share/trc-pcdet-20261207/loopback.so" --gpu 2
CUDA_VISIBLE_DEVICES=3 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  "$HOME/.local/share/trc-pcdet-20261207/venv/bin/python" -I -B \
  presentations/rsu_20261210/render_video.py "$ARCHIVE/trc_carla_g1_20261208_r1" \
  "$ARCHIVE/trc_carla_library_k10_20261208_r1" /tmp/rsu-rgb-repeat /tmp/rsu-video-repeat \
  --ffmpeg ffmpeg
```
