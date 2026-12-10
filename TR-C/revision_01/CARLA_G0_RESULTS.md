# CARLA 검출 종점: 환경 점검(G0) 결과 | 2026-12-07

**G0 통과. 검출기·방법 비교는 아직 실행하지 않았다.** 이 문서는 시뮬레이터가 실험에 쓸 수 있는 상태인지 확인한 기록이며, library의 성능이나 검출 성능에 대한 결과가 아니다. [사전 규칙](CARLA_DETECTION_PROTOCOL.md)은 서버를 처음 실행하기 전에 작성했다.

## 확인한 것

CARLA 1.0 패키지를 GPU 없이(`-nullrhi`) 실행했다. 점검 지도는 Town10HD_Opt, 교차로는 지주가 가장 많은 4가지 교차로(ID 189)다. LiDAR는 64채널, 수직 시야 26.9°, 10 Hz, 사거리 100 m, 초당 130만 점이며 CARLA 기본 dropoff를 썼다. 이 사양은 점검용이고 동결값이 아니다.

| 항목 | 결과 |
|---|---|
| 서버·클라이언트 | 1.0 / 1.0, 약 21초에 RPC 응답 |
| 녹화 재생 충실도 | 차량 60대, 10초 녹화. 재생 위치가 원 주행과 프레임 단위로 일치(최대 XY 오차 0.0 m, 프레임 오프셋 0). 두 번 재생한 궤적 동일 |
| 재생 차량의 LiDAR 관측 | LiDAR 4대. 교차로 30 m 안 차량-프레임 855건 중 843건에서 정답 상자 안에 점이 있음(중앙값 614점) |
| 반복 결정성 | 점군은 비트 단위로 같지 않다. 5 cm 복셀 점유는 시험한 20프레임 모두 완전히 일치. 점 수 차이는 프레임당 최대 5개(약 66,650점 중) |
| 프레임당 시간 | LiDAR 1/4/8/16/32대에서 대당 49/32/30/27/26 ms. LiDAR 없는 틱은 16 ms. 대수에 거의 비례 |

## 설계와 달라진 점

- **지주 목록.** 가로등은 `Poles` 라벨에 없고 `Static`·`Other` 라벨에 이름으로만 있다. 지주는 이름 규칙(StreetLight, Lamppost, HighwayLight)과 `Poles` 라벨의 높은 신호등 기둥으로 만들고 1 m 격자로 중복을 제거했다. 지도마다 자산 이름이 달라 이 규칙의 포착률은 지도별로 다르다.
- **교차로 수.** 가지 수는 교차로 진입 차로의 방위를 35° 이내로 묶어 셌다. 눈으로 대조하지 않은 휴리스틱이다. 접근로 40 m 조건과 회전교차로 제외는 아직 적용하지 않았다.

| 지도 | 지주 | 교차로 | 3·4가지이고 55 m 안 지주 8곳 이상 |
|---|---:|---:|---:|
| Town10HD_Opt (개발) | 385 | 9 | 9 (3가지 8, 4가지 1) |
| Town03_Opt | 604 | 31 | 24 (18, 6) |
| Town04_Opt | 454 | 27 | 18 (9, 9) |
| Town05_Opt | 384 | 21 | 18 (5, 13) |
| Town07_Opt | 117 | 31 | 16 (14, 2) |
| Town02_Opt | 21 | 8 | 1 |
| Town06_Opt | 248 | 23 | 2 |
| Town01_Opt | 8 | 12 | 0 |

평가 후보는 Town03·04·05·07의 76곳이다. 16~32곳을 쓰려는 계획에는 충분하지만, 실질적으로 네 개 도시에 몰려 있다. 남은 조건을 적용하면 줄어든다.

## 비용 예비 계산 (G1의 일부)

교차로 189는 55 m 안 지주 54곳 × 20자세 = 1,080자세다. 선택용 주행 600프레임을 대당 26.3 ms로 기록하면 전체 후보는 약 **4.7시간**, Q=32는 약 **8.4분**이다. 원시 점군은 자세당 약 0.64 GB, 전체 후보는 약 691 GB다.

이 수치는 시뮬레이션 기록만의 계산이다. 검출기 추론 시간, 서버 여러 개의 병렬 실행, 관심 영역 잘라내기에 따른 저장량은 측정하지 않았다. 따라서 G1 판정은 아직 내리지 않는다. 다만 프로토콜의 30분 기준과 비교하면, 이 사양에서는 기록 비용만으로도 전체 후보 평가가 값싸지 않다.

## 범위와 한계

검출기를 실행하지 않았으므로 배치가 검출 성능에 영향을 주는지(G2)는 모른다. 재생 충실도는 한 지도·한 주행·90프레임에서 확인했다. 보행자와 고전 도시의 재생은 시험하지 않았다. CARLA 도시는 시뮬레이터 지도이며 현장 근거가 아니다. 실행 중 서버는 인증 없이 모든 인터페이스의 2000번 포트를 열므로 점검 뒤 종료했다.

## 재현

결과 원본은 `/mnt/hdd/hj_ws_results/trc_carla_g0_20261207/`의 `g0_town10.json`, `g0_town10.log`, `census.json`이다. 지도 팩은 [공식 배포](https://downloads.carlasim.com/Linux/AdditionalMaps_1.0.tar.gz)에서 받았고 SHA-256은 `5ecf56da4652c664aa9fc2a0bdd21ee0bcb931a84d4f7175559af36234ae55a4`다. `g0_town10.json`은 지도 수 세기 기능을 추가하기 전의 [점검 스크립트](../../scripts/carla_g0_probe.py)로 만들었고, 점검 경로의 코드는 그 뒤 바뀌지 않았다. 출력 파일은 새 경로만 허용한다.

```bash
C=/mnt/hdd/hj_ws_results/carla_1_0
(cd $C/package/Carla-1.0-Linux-Shipping && python3 Tools/carla_pack.py install \
  $C/downloads/AdditionalMaps_1.0.tar.gz --server .)
(cd $C/package/Carla-1.0-Linux-Shipping && setsid nohup ./CarlaUnreal.sh -nullrhi \
  -carla-rpc-port=2000 -carla-streaming-port=2001 >/tmp/carla.log 2>&1 </dev/null &)
OPENBLAS_NUM_THREADS=1 $C/venv/bin/python3 -I scripts/carla_g0_probe.py NEW/g0.json
OPENBLAS_NUM_THREADS=1 $C/venv/bin/python3 -I scripts/carla_g0_probe.py NEW/census.json \
  --census Town10HD_Opt Town01_Opt Town02_Opt Town03_Opt Town04_Opt Town05_Opt Town06_Opt Town07_Opt
pkill -x CarlaUnreal-Lin   # 프로세스 이름은 15자로 잘린다
```
