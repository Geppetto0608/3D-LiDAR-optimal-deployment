# 영종하늘도시 교차로 공개자료 (2026-12-02 확보)

목적: 기존 시설물의 종류와 위치 확인 및 아래 공개지도 배치 파일럿의 입력. 승인된 LiDAR 설치 후보나 실측 센서 배치가 아니다.

| 원본 | 자료 기준 | 공식 출처 |
|---|---|---|
| `incheon_smart_crosswalks_20260910.csv` | 인천광역시 스마트 횡단보도 위치정보, 2026-09-10, CP949, 642행 | [설명](https://www.data.go.kr/data/15089392/fileData.do) / [원본 다운로드](https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000007693262&fileDetailSn=1) |
| `incheon_road_poi_20221031.zip` | 인천광역시 도로시설물 3차원 POI, 2022-10-31 판, SHP, EPSG:32652, 269,227점 | [설명](https://www.data.go.kr/data/15111545/fileData.do) / [원본 다운로드](https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000002676151&fileDetailSn=1) |

두 공공데이터포털 페이지에는 이용허락범위 제한 없음으로 표시되어 있다. 출처는 인천광역시이며, 기존 연구자 생성 시나리오와는 출처와 시점이 다르다.

저장소에는 파일럿 재실행에 필요한 작은 입력과 파생 표만 담는다. 시 전체 시설물 원본 ZIP은 제외했다.
추출 자체를 검증하려면 위 공식 다운로드의 파일을 이 디렉터리에 `incheon_road_poi_20221031.zip`으로 둔다
(SHA-256: `8aec9adb45189505ff46c66f48a2ab78f642decfd2462e0e8dfb1bd1784b25eb`).
파일럿에는 기본 의존성 외에 `pyproj`, `shapely`가 필요하고, 원본 SHP 재추출에는 `pyogrio`, `geopandas`도 필요하다.
OSM 지도와 그 파생 지리정보에는 아래의 ODbL·출처 조건이 적용되며 저장소 코드 이용 조건으로 대체되지 않는다.

## 파생 파일

- `yeongjong_crosswalk_records.csv`: 군_구명이 영종구(경제청)인 19행, 교차로번호 10개. 지구 경계 폴리곤으로 자른 결과가 아니며, 하나의 교차로에 여러 서비스와 연도가 있다.
- `four_sites_100m_counts.csv`: 위 자료에서 운영기관 인천경제자유구역청, 설치년도 2022, 분류 바닥형 보행신호등인 4행. [2022년 사업 계획](https://www.incheon.go.kr/IC010205/view?repSeq=DOM_0000000005018453)과 [설치 완료 발표](https://www.ifez.go.kr/main/pst/view.do?pst_id=noti03&pst_sn=271821)의 지역·설비·개소수와 부합한다. 완료 발표는 지점별 교차로번호를 명시하지 않으므로 준공대장과 직접 대조한 것은 아니다.
- `four_sites_100m_poi.csv`: 위 네 교차로의 대표 위경도를 WGS84로 해석하여 SHP 평면좌표계로 변환한 후, 수평 거리 100m 이내인 가로등·도로신호등·보행자신호등·횡단보도·방범CCTV 5종만 추출한 172행. 좌표계 변환, 자료 기준일, 필터 반경은 측정 오차나 센서 감지거리를 뜻하지 않는다. POI는 점이며 횡단보도 면적·지주 수·센서 검출범위와 다르다.
- `derive.py`: 원본 해시 확인 및 추출 코드. 저장소 루트에서 `.venv/bin/python data/public/yeongjong_20261202/derive.py`로 파생 CSV 세 개만 재생성한다. 실험을 실행하지 않는다.

## 사용 한계

2022년 시설물 지도는 현재 시설물의 존치 또는 실시간 운영을 보증하지 않는다. SHP의 Z좌표를 노면 기준 장착 높이로 해석하지 않는다. 동일한 지주에 여러 시설이 있을 수 있으며 하중·전력·통신 인입·소유자 승인 정보가 없다. 100m 내 POI가 없다는 결과는 현실에 해당 시설이 없다는 뜻이 아니다.

이 원본들은 영종 네 교차로의 고정형 LiDAR나 차량 통신용 RSU 대장이 아니다. 인천에서 RSU를 명시한 별도 [인천테크노파크 실증자원 자료, 12쪽](https://www.itp.or.kr/common/COM_FILEDOWN.ASP?a=bbs&b=2403121422010151572823.pdf#page=12)은 송도 국제대로·센트럴로 일대의 통신 노변기지국을 열거한다. 송도 자료로 영종의 설치 상태를 채우지 않는다.

## 공개지도 배치 파일럿

- 도로와 건물: © OpenStreetMap contributors, [ODbL 및 출처](https://www.openstreetmap.org/copyright).
  2026-12-02 확보한 [API 영역](https://api.openstreetmap.org/api/0.6/map?bbox=126.5535,37.4875,126.5680,37.5001)의 응답을
  재다운로드 없이 재사용하는 파일이 `map.osm.gz`다. 시설물 자료와 제작 시점이 다르며, 건물 높이나 미등재 장애물을 조사하지 않았다.
- `source_k2.json`은 100m T자/십자, 폭 8/12/16m의 합성 source 6개에서 union 목적의 K=2 배치 및 대체배치가 사용한
  개별 자세만 추출한 자료다. 원본별 SHA-256을 포함하며 영종 결과, 목적값 또는 target mask로 선별하지 않았다.
- 교차로별 접근로 3~4개의 첫 50m를 1m 간격으로 평가한다. 횡단보도는 반경 35m의 POI 표본이지 보행 궤적이 아니다.
  반경 60m의 가로등 후보와, 같은 도로·가지·측면의 가로등 사이에 만든 가상 신규 후보를 비교한다.
  2대 동일, 최소 간격 4m, 높이 4m, pitch -10도, yaw 8개, 거리 30m, 횡단보도 대표점 60% 이상.
  설치 하중·인허가·가로수·주정차·시공비·검출률은 모델에 없다.
- 같은 제약에서 24개 기존 자세(+신규 허용 시 8개)의 기하 후보와 라이브러리 후보를 비교하고, 양쪽 모두 가능한 두 센서 조합을
  전수 비교했다. 전체 후보 greedy+교환, 전체 후보 전수 비교도 별도 저장했다. 별도 Open3D 벽면 raycast와 전체 후보
  480개 mask가 일치했다. 가용 건물 외곽이 실제 관측 판정을 바꾼 건수는 0이어서 가림에 대한 우위 검증은 아니다.
- [decisions.csv](decision_pilot_v1/decisions.csv): 32행. queries는 중복 없는 **자세 수**다. 시간은 mask 계산과 선택만 포함하며
  전처리·전이·파일 출력은 제외한다. selected 원소 j의 위치는 [domains.json](decision_pilot_v1/domains.json)의 poles[j//8],
  yaw는 headings[j%8]이다. 좌표는 origin_utm(EPSG:32652)에 더하는 m 단위다.
- 교차로별 정확한 전수해는 해당 후보 집합과 우선순위에 국한된다. 실제 도로 전체의 연속 최적해, 최소 센서 수, 설치 권고가 아니다.

저장소 루트에서 아래 명령으로 재현한다. 출력 경로는 새 디렉터리여야 한다. 고정 source가 포함되어 원본 대형 실험은 다시 돌릴 필요가 없다.

~~~bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MPLBACKEND=Agg .venv/bin/python trc_yeongjong_case.py --output /tmp/yeongjong_pilot_repeat
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python tests/test_trc_yeongjong_case.py
~~~
