# CARLA 후속 작업 대기표 | 2026-12-07

1~4번 정식 단계는 자동으로 다음 단계에 진입하지 않는다. 아래 별도 개발 작업만
G1 완료를 기다리는 독립 대기 프로세스로 등록했다. 이 파일을 열어도 실행되지 않는다.
정식 기준은 [검출 프로토콜](CARLA_DETECTION_PROTOCOL.md), 짧은 재생에서 발견한 차이는
[Town10HD 개발 기록](CARLA_DETECTOR_DEVELOPMENT.md)에 있다.

| 순서 | 상태 | 다음 작업 | 진행 조건 |
|---|---|---|---|
| 0 | 완료 | Town10HD PointPillars 개발 학습 및 체크포인트 확인 | 6 epoch, 864 step. CPU 재로드 결과 모델 텐서 127개 모두 유한. |
| 1 | 완료: 재생 차량·기준 센서 복셀 일치 | Town10HD에서 동일한 20초 주행을 별도 서버의 첫 재생으로 반복하고 LiDAR 1대와 4대를 대조 | 200/200프레임에서 차량 수와 자세, 기준 센서 5 cm 복셀이 일치했다. 원시 점군 바이트는 39/200 일치했다. |
| 2 | 2026-12-08 실행 시작, 최종 상태는 manifest 참조 | [G1 전체 후보 기록·융합 검출·GREEDY 실측](CARLA_G1_COST.md) | 서버 재시작 비용 포함. 전체 기록과 선택이 30분 미만이면 예산 가설 H1/H2는 진행하지 않고 H3만 검토한다. |
| 3 | G1 판정 후 | G2: 개발 교차로에서 무작위 유효 K=2 배치 30개의 차량 3D AP@0.5와 기준선 대비 개선 여지 검증 | AP 중앙값 ≥40, IQR ≥3점, 전체 후보 검출 greedy가 가장 강한 저비용 기준선보다 ≥1점 높아야 방법 비교로 넘어간다. 실패한 기준을 결과에 맞춰 낮추지 않는다. |
| 4 | 잠금 | G3: 교차로 목록, 가중치, 설정, 후보 생성 규칙을 해시로 동결한 뒤 허용된 평가만 실시 | 평가 Town의 LiDAR는 동결 전 기록하지 않는다. |

별도 개발 작업: [센서 간 중첩과 검출 연속성](CARLA_HANDOFF_DEVELOPMENT.md).
G1이 비용 조건을 충족해 정상 완료된 후에만 별도 output에서 진행하는 1회 대기 작업이다.
G2/G3를 자동 실행하거나 기존 AP 실험의 판정을 바꾸지 않는다.

그 다음 단독 개발 점검은 [차량 ID별 라이브러리 배치, K≤10](CARLA_LIBRARY_K10.md)이다.
기존 handoff 정상 종료 후 별도 대기 프로세스가 실행한다. 두 개발 작업 모두 원래 G1 시간에서 제외한다.

**재개 지점:** 2번(G1) 기존 실행의 manifest를 먼저 확인한다. 1번은 같은 장면을 보았는지에 대한 점검으로,
원래 G0의 원시 점군 비트 일치 조건이나 검출기 출력 일치를 입증하지 않는다. 후속 검출 비교에서는
같은 자세의 반복 입력에 대한 검출 출력 차이도 확인해야 한다.

**1번 근거:** `/mnt/hdd/hj_ws_results/trc_carla_replay_gate_20261207_r1/result.json`.
Town10HD_Opt 교차로 189, 차량 60대, seed 11로 새 주행을 녹화했다. 별도 서버 첫 재생에서
공통 기준 센서(noise seed 7)를 둔 1대/4대 배치를 대조했다. 10 Hz, 앞 5틱 제외, 이후
200틱을 고정해 비교했다. 매 프레임 차종·XYZ·pitch/yaw/roll의 정렬된 목록이
원 주행과 양쪽 재생에서 모두 같았다(사후 시간 오프셋 조정 없음). 비교 대상은 시뮬레이터
actor ID가 아니다. 기준 센서의 설치 변환과 5 cm 점유 복셀은 200/200 일치, 원시 XYZI 바이트는
39/200 일치. 이 결과는 이 한 주행·센서·배치 조합에 한정된다. 다른 세 센서의 점군을 기준
센서 점군과 비교한 것은 아니다. 총 141.2초는 녹화·서버 세 번 기동/종료·검사를 포함한
재생 점검 시간이며 G1 전체 후보 처리 시간이 아니다. G1/G2 및 평가 Town 기록은 실행하지 않았다.

재현(기존 출력은 덮어쓰지 않음):

```bash
python3 -B -m unittest discover -s tests -p test_carla_replay_gate.py
python3 -B scripts/carla_replay_gate.py /mnt/hdd/hj_ws_results/trc_carla_replay_gate_repeat
# 실제 서버를 띄워 확인하려면 위 명령에 --execute 추가
```

**0번 원자료:** `/mnt/hdd/hj_ws_results/trc_carla_pointpillars_20261207_r1/manifest.json`.
마지막 epoch의 개발 검증 AP@0.5는 35.10(96프레임, 차량 상자 1,298개)이다.
단일 교차로의 정사각형 ROI에서 얻은 값으로 G2의 배치별 AP 중앙값과 다르다.
최종 `latest.pt` SHA-256: `6ea82cd6176cc8fa42f80379daa9e8c9de516cecd67b73f5745e3d8d12ab59bb`.

학습을 반복하지 않고 완료 기록과 가중치를 확인하는 명령:

```bash
R=/mnt/hdd/hj_ws_results/trc_carla_pointpillars_20261207_r1
cat "$R/manifest.json"
sha256sum "$R/latest.pt" "$R/model_config.json"
```
