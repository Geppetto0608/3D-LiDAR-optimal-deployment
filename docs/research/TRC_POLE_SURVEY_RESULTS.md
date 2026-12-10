# 같은 지주 조사 예산으로 무엇이 바뀌었나? (2026-12-06)

**영종하늘도시 약 150m 떨어진 두 교차로에서, 지주 조사 우선순위는 크게 달라졌으나 라이브러리가 더 좋은 설치 결정을 냈다는 증거는 없었다.** 이 사례에서 지주를 더 조사하는 것만으로는 최대 2대 설치라는 한계를 해결할 수 없다. [과거부터의 이력 대조](TRC_POLE_SURVEY_HISTORY.md) · [점수 확인 전 비교 규칙](TRC_POLE_SURVEY_PROTOCOL.md) · [추천 목록](pole_survey_20261206/arm_key.json) · [분기별 결과](pole_survey_20261206/result.json).

## 조사 결정과 설치 결정

같은 후보 지주 47곳에서 ① 기존 12개 합성 source의 배치 전이 순서에서 처음 등장한 지주 8곳(보충 0), ② 횡단보도와 모든 접근로를 균형 있게 가까이 두는 비라이브러리 규칙으로 8곳을 **가시성 평가 전** 고정했다. 목록 중 2곳만 겹쳤다. 이후 어느 방법이든 지주당 높이·yaw·pitch 20자세 전체를 쓸 수 있게 해 자세 추천의 이점을 제거했다. 비용은 조건부 모형의 동률 처리에만 사용했다. 8곳은 조사 시나리오의 예산이지 실제 기관의 방문 한도나 8회 방문 기록이 아니다. 기존에 결과를 본 두 교차로를 재사용한 개발 검증이다.

| 지도 기반 결과 (목록별 11,361가지 전수 대조) | 라이브러리 | 횡단보도·접근로 우선 |
|---|---:|---:|
| 관측한 횡단보도 대표점 | 5/7 | 5/7 |
| 횡단보도 60% 기준 충족 교차로 | 1/2 | 1/2 |
| 접근로별 60% 기준 충족 | 4/7 | 4/7 |
| 관측한 접근로 표본 | 88/140 | 95/140 |
| 접근로 최장 연속 사각 | 32 m | 28 m |
| 선택 지주 | F0045436, F0045448 | F0045436, F01238568 |
| 서비스 기준 전부 충족 | 아니오 | 아니오 |

두 방법 모두 첫 교차로는 4개 횡단보도 중 2개(요구 3개), 둘째는 3개 중 3개(요구 2개)였다. 조사 목록뿐 아니라 최종 두 곳 중 한 곳도 바뀌었다. 비라이브러리 목록에는 라이브러리가 최종 선택한 두 지주도 있었다. 이 결과는 전체 서비스가 미달한 배치 간 비교이므로 낮은 비용을 설치비 절감으로 취급하지 않는다.

**원인 분리(사후 진단):** 목록을 바꾸거나 승자를 고르지 않고, 같은 구역에서 조사 제한만 없앴을 때 2대로 서비스가 가능한지를 확인했다. [전체 열거](pole_survey_20261206/k2_domain.json): 0대 1가지, 1대 940가지, 지주당 한 대·최소 간격 4m를 지킨 2대 428,800가지. 전부 미충족. 940자세 각각의 target mask도 독립 Open3D와 대조했다. 앞선 [영종 비용 실험](TRC_THREE_STAGE_RESULTS_20261205.md)의 같은 하한·4대 충족 배치(poses 421, 7261, 7463, 13283)도 원본 서비스 벡터와 일치함을 다시 검사했다. 따라서 **이 이산 도메인의 최소 필요 대수는 3~4대**다. 3대가 충분하다거나 실도로에 4대가 필요하다는 증명은 아니다.

## 현장 근거와 다음 결정

[블라인드 조사 목록](pole_survey_20261206/blind/sites.csv), [2025년 7~8월 촬영 파노라마 14건의 날짜·링크](pole_survey_20261206/references.csv), [14건 판독 사유](pole_survey_20261206/imagery_review.csv). **방법명을 표시하지 않은 합집합 14곳 전체**에 같은 지도 위치 조회와 방향 기준을 적용했다. 촬영 당시 위치·유형과 일치한 가로등은 F01238327, F01238568, F01262699 세 곳이다. 다른 11곳은 신호등 머리나 교차로가 보여도 해당 좌표의 실제 기둥을 특정할 수 없었다. 11곳이 없다는 의미가 아니며, 같은 날짜 영상의 재판독은 독립 표본으로 중복 계수하지 않았다. 예: [F01238568의 가로등과 그늘막](https://map.kakao.com/?panoid=1199135906&pan=51.5&zoom=0&map_type=TYPE_MAP&map_attribute=ROADVIEW&urlX=402943.0&urlY=1109136.0&tilt=7). 원본 이미지는 재배포하지 않는다. 최초 수집은 숨겨진 날짜 UI 때문에 중단했고, 보이는 촬영일을 읽어 같은 14곳 전부 재수집했다. 제안 목록·예산 변경 없음.

**실제 설치·가림 반영 승패: 판정 불가.** 거리영상은 촬영 당시의 외관 자료이고, 3/5m 설계 높이의 target별 가시선 측량은 아니다. 14곳의 하중·승인, 상시전원·백홀, 실제 설계 자세별 장애물 자료는 없었다. [인천시 가로등 시설현황](https://www.data.go.kr/data/15103933/fileData.do)은 통계이며 개별 지주 승인 자료가 아니다. [영종 시설관리 안내](https://www.insiseol.or.kr/life/urban/facility/yeongjong.jsp)는 자료 협조 경로이지 그 기관이 각 지주에 설치를 승인했다는 뜻이 아니다. 이번에는 관리자에게 연락하거나 현장을 방문하지 않았다.

**다음 실무 입력:** 두 방법을 알 수 없는 조사자에게 [blind 폴더](pole_survey_20261206/blind/)만 제공한다. 먼저 지주별 실재·장착 가능·전원/통신을 각각 yes/no/unknown, 날짜와 근거로 확인한다. 가능한 지주에는 승인된 자세 ID 및 [대상 좌표](pole_survey_20261206/blind/targets.csv)의 현장 가림 판정(독립 측량/스캔/직접 관찰)을 연결한다. [입력 양식](pole_survey_20261206/blind/intake.json)을 별도 복사본으로 작성하고 두 방법에 똑같이 적용한다. 각 확인은 `status,date,ref`, 허용 자세는 `allowed_poses`; `mask_evidence`에는 `basis,date,ref,all_targets_assessed`, `observed`에는 허용 pose별 관측한 target ID 목록을 기록한다. 빈 관측 목록은 전 대상 확인 후 실제 관측점이 0개일 때만 쓴다. 증거가 부족하면 `unknown/null`이다. 원본 입력이나 동결본을 덮어쓰지 않는다. 현장 정보가 없는 동안 논문 기여는 **계산 예산당 자세 후보의 품질**로 제한한다.

## 재현

동결 해시 `34f10a71c7a521d0259cf8ec91ac13ab5b4e55635e5ea964f67f87ba21c524be`. [코드·입력·목록 hash](pole_survey_20261206/lock.json). 공식 시설 ZIP과 기존 source archive가 필요하다. 원본 실행과 로컬 거리영상은 `/mnt/hdd/hj_ws_results/trc_pole_survey_20261206_v1/`. 확인 자료와 결과 요약만 저장소용으로 추렸다. 같은 모형에 대한 구현 검산은 현장 검증으로 세지 않는다.

```bash
R=/mnt/hdd/hj_ws_results/trc_pole_survey_repeat
.venv/bin/python -B trc_pole_survey.py freeze "$R"
.venv/bin/python -B scripts/inspect_pole_survey_views.py "$R/blind" "$R/imagery"
.venv/bin/python -B trc_pole_survey.py score "$R" "$R/assessment"
.venv/bin/python -B scripts/diagnose_pole_budget.py "$R" "$R/posthoc"
.venv/bin/python -B tests/test_pole_survey.py
# 실제 독립 자료 확보 후에만; assessment와 분리된 새 output.
.venv/bin/python -B trc_pole_survey.py score "$R" "$R/field_round1" --evidence completed_intake.json
```
