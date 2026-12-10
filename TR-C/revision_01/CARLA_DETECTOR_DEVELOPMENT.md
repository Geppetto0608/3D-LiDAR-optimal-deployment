# Town10HD 검출기 개발 실행 | 2026-12-07

범위: 새 Town10HD 점군으로 **실제 OpenPCDet PointPillars를 학습**하기 위한 개발 실행이다.
[정식 검출 명세](CARLA_DETECTION_PROTOCOL.md)의 G1 비용 판정, G2의 무작위 30배치 AP,
G3의 라이브러리 대조, 현장 검증과는 다르다. 평가 Town의 점군은 수집하지 않았다.

## G0 대조

[이전 G0 보고서](CARLA_G0_RESULTS.md)의 원자료 폴더에서 확인했다. 60대, 보관된 원 주행 대비 최선
offset 0/최대 XY 차이 0 m, 843/855 차량-프레임에 점, 중앙값 614점이다. 지도별 기하 후보는
24+18+18+16=76곳이며 40 m 접근로·회전교차로 제외를 적용하기 전이다. 대당 26.344 ms는
**32대 동시 기록 조건**의 값이다. 600프레임에서 1,080자세와 32자세는 각각 4.742시간,
8.430분으로 환산되지만 end-to-end 실측도, G1 통과도 아니다.

저장 G0 JSON에는 5 cm 복셀별 대조가 없다. 같은 녹화와 첫 G0 지주·자세 한 개로,
새 전용 서버에서 20프레임 두 번을 독립 점검했다. 센서 로컬 XYZ를
`floor(xyz/0.05)`로 양자화하고 고유 셀 집합을 비교했다. 첫 실행에서 19/20개가
완전히 같았다. 두 번째 진단에서는 18/20개가 같았고, 최대 대칭차는 6셀이다.
더 중요한 점은 두 번째 진단의 재생 차량이 **첫 패스 60대, 둘째 패스 59대**였다는
것이다. 20프레임 모두 대수가 달라 그 패스끼리 차량 위치 오차를 0 m라고 계산할 수
없다. 원래 G0 기록을 부정하거나 수정하지 않되, 연속 재생의 결정성이 보장된다고
보지도 않는다. 이 자료로 G1/G2·배치 우열 판정은 하지 않는다.

**서버 상태 분리 진단:** 같은 녹화·같은 자세·같은 20프레임을, 서버를 두 번 별도로
기동해 각각의 **첫 패스**끼리 대조했다. 두 번 모두 60대, 20/20프레임에서 정렬한
차량 상태 튜플과 5 cm 복셀 집합 해시가 같고, 원시 점군은 10/20프레임만 일치했다.
이 진단은 서버 시작 상태의 영향을 시사할 뿐, 누락 차량의 원인 규명이나 일반적인 해결
인증은 아니다. 다음 단계는 모든 패스에서 차량 수·상태 시계열을 검사해 불일치 시
즉시 중단하는 것, 동일 주행의 복수 자세·다중 센서·전체 길이에서 확인하는 것,
재시작 비용까지 G1에 포함하는 것이다. 실행별 기록은 데이터 폴더의
`g0_repeat*.json`, `g0_fresh_a.json`, `g0_fresh_b.json`에 보존했다.

## 점군과 라벨

| | 학습 | 개발 검증 |
|---|---:|---:|
| Town10HD 교차로 ID | 23, 468, 719 | 895 |
| 독립 Traffic Manager 주행 | 12 | 2 |
| 동기화된 융합 프레임 | 576 | 96 |
| K=1 / 2 / 3 프레임 수 | 204 / 192 / 180 | 36 / 24 / 36 |
| 차량 3D 라벨 수 (프레임별) | 7,986 | 1,298 |
| 저장 XYZI 점 수 | 56,596,787 | 11,132,074 |

개발 수집은 한 주행·한 tick의 모든 센서와 actor를 **동시에** 읽는다. 서로 다른
재생에서 점군을 합치지 않으므로 위 재생 불일치가 이 라벨을 만들지는 않았다.
훈련과 검증은 주행 seed와 교차로 ID 모두 분리했지만 같은 Town이며, 별개 도시 검증은 아니다.
교차로 반경 55 m 내 지주에서 서로 다른 1~3개를 4 m 간격 제약하에 추출한다. 높이
3/5 m, 가장 가까운 주행차로를 향한 방위 기준 상대 yaw 5개, pitch -20/-10도다.
센서 속성은 G0와 같은 100 m 개발 설정이다. 약 60대의 교통을 생성했으며 실제
차종은 manifest의 blueprint 목록을 따른다. 특정 버스 배치나 실차 센서 보정은 입증하지 않는다.

점군을 월드로 변환하고 교차로 원점과 지면 높이를 빼고 Y축을 반전한다. 정답은
actor 변환 × 로컬 bounding-box 변환을 합성한 중심·실제 치수·반전된 전방축 yaw다.
경사를 별도 학습하지 않는 upright box이다. 훈련 ROI는 중심 ±48 m, Z [-4,8) m의
정사각형이다. ROI 내 생성 차량은 점이 없더라도 보존한다. 672개 파일 해시와 자료
범위·치수를 검사했고, 각 배치의 첫 프레임에서 oriented box 내부(0.1 m 여유)에
점이 있던 것은 훈련 495/659, 검증 94/115건이다. 이것은 검출률이 아니다.
정식 평가의 접근로 40 m polygon, 주행 분리, 범위 민감도는 별도로 구현·동결해야 한다.

## 모델과 재현

- 프로젝트와 CARLA venv를 수정하지 않고 별도 venv에 PyTorch 2.5.1+cu124,
  torchvision 0.20.1, spconv-cu124 2.3.8, NumPy 1.26.4를 사용한다.
  [공식 CUDA 재배포본](https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.4.1.json)
  중 nvcc·cudart·CCCL만 해시 확인 후 개인 디렉터리에 푼다. 시스템 드라이버는 바꾸지 않는다.
- [OpenPCDet 정본](https://github.com/open-mmlab/OpenPCDet/tree/233f849829b6ac19afb8af8837a0246890908755)의
  KITTI PointPillar 구조·손실·CUDA 연산을 사용한다. 가중치는 처음부터 학습한다.
  단일 Vehicle anchor 크기 4.2×1.9×1.65 m, voxel 0.375×0.375×12 m, 최대 24점/기둥,
  24,000기둥, 4방향 회전 증강, AdamW 0.001, batch 4, 고정 6 epoch/864 step.
  현재 평가기는 전체 검증 프레임의 예측을 점수순으로 합친 3D AP@0.5
  (1:1 매칭·all-points 보간)이다. 평가 동안 어떤 GT도 포인트 유무로 제외하지 않는다.
  단일 검증 교차로의 정사각형 ROI 결과는 프로토콜의 G2 AP가 아니다.
- 데이터와 가중치는 ignored 외부 경로에만 둔다. 수집 실패 원본
  `/mnt/hdd/hj_ws_results/trc_carla_detector_train_20261207`은 보존했다.
  첫 일반 wheel은 모델 registry가 참조하는 namespace 폴더를 누락했다.
  순수 PyTorch 대체 모델로 바꾸지 않고 같은 커밋을 editable 소스로 설치한다.

**실행 확인:** 최종 전용 환경에서 `pip check` 통과, OpenPCDet CUDA의 동일 box
3D IoU는 1.0이었다. 불필요한 Argo2 등록 경로의 TorchScript 호환 문제는
Kornia 0.6.8로 해결했다. GPU 3(RTX 3090 Ti)에서 576개 훈련 프레임으로
첫 optimizer step의 가중치 변화를 확인했다(첫 배치 loss 3.373915).
1 epoch(144 step) 체크포인트를 CPU에서 다시 읽어 model state 127개 텐서가 모두
유한함을 확인했다. 이는 학습이 시작됐다는 증거이며 AP나 G1/G2 결과가 아니다. 현재 상태와 이후의
검증 AP는 실행 폴더의 manifest를 기준으로 한다. 완료 전에 수치를 채우지 않는다.

```bash
R=/mnt/hdd/hj_ws_results/trc_carla_pointpillars_20261207_r1
tail -f "$R.log"                      # 첫 업데이트, epoch별 loss, 최종 상태
cat "$R/manifest.json"                # steps, history, verified_gpu_update, 완료 시 개발 AP
ls -lh "$R/latest.pt"                 # 첫 epoch 종료 후부터 생성
```

현재 머신에서 자료 재검산 및 **새 출력에만** 재학습하는 명령:

```bash
E=$HOME/.local/share/trc-pcdet-20261207
D=/mnt/hdd/hj_ws_results/trc_carla_detector_train_20261207_r1
.venv/bin/python -B scripts/audit_carla_detector_data.py "$D" /tmp/carla_detector_new_audit.json
CUDA_VISIBLE_DEVICES=3 bash scripts/build_carla_openpcdet.sh
CUDA_VISIBLE_DEVICES=3 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  "$E/venv/bin/python" -I -B -u scripts/carla_pointpillars_train.py \
  "$D" /mnt/hdd/hj_ws_results/trc_carla_pointpillars_repeat --upstream "$E/OpenPCDet" --execute
```

새 데이터 생성: `gcc -O2 -shared -fPIC scripts/carla_detector_loopback.c -ldl -o "$E/loopback.so"` 후
`bash scripts/carla_detector_session.sh NEW_DATA_DIRECTORY`. 루프백 전용 서버를 시작·종료하며
공유 서버에 연결하지 않는다. 학습 전에 감사 스크립트로 새 자료의 `audit.json`을 생성한다.
새 컴파일러 설치: `python3 scripts/carla_detector_toolkit.py NEW_CUDA_PREFIX`.
별도 새 환경용 설치 절차는 `CUDA_VISIBLE_DEVICES=3 bash scripts/install_carla_detector.sh /absolute/new/prefix`이다.
실제 설치 패키지 목록은 학습 출력의 `packages.txt`, 장비·구성 및 모델 설정은
`manifest.json`, `model_config.json`이다. 최종 선택은 가장 높은 검증 AP가 아니라 마지막 epoch이다.
