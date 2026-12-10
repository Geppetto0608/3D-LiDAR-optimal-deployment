# 지주 조사 실험 직전의 연구 이력 대조 (2026-12-06)

범위: [문서·절·해시 목록](pole_survey_history_20261206/documents.csv)은 프로젝트 루트 및 docs/research, paper, data/public의 연구 Markdown과 LaTeX 본문을 대상으로 했다. [결과 저장소 목록](pole_survey_history_20261206/result_roots.csv)은 workspace results 및 HDD의 직속 디렉터리, 별칭과 루트 manifest 상태를 함께 기록한다. 문서 57개·디렉터리 항목 121개. 행 수는 독립 실험 수가 아니다. 개별 학습 체크포인트·모든 raw mask의 새 검산이나 과거에 삭제된 자료의 복구를 뜻하지 않는다. 구형 문서의 “진행 중”은 후속 완료 기록으로 대조했다.

| 연구 흐름 | 이번 결정에 가져온 것과 가져오지 않은 것 |
|---|---|
| 공통 엔진·가중 GREEDY/MILP·Workbench, 9월 v2와 v3 | 동일 광학·선택 기준 유지. UI 가중치나 과거 정책 성능은 현장 근거가 아님. |
| 직선·T·십자 폭 전이, 비대칭 배치, 대응·보간 및 LS/MAPPO | 도로 상대 자세는 재사용. branch/side 불일치 22/24, 동일 초기값 18개 모두 LS가 MAPPO 평균보다 높았기에 새 RL/보간을 추가하지 않음. |
| 10월 incidence/대표 격자/cut-MILP/전체 packed 격자와 독립 검산 | 후보 공간과 시간 제한 상한을 분리. 이번 소규모 두 센서 조합은 전수 열거 가능하나 현장의 전역 최적은 아님. |
| 제약 보정, 연결부·곡률·계층·source response/prior·feedback·동일 조회 기하 대조 | 구성요소를 결합할 때 실제 연결부 서비스는 다시 평가. response, feedback, source 검색의 일관된 독자 우위는 없었음. |
| A 전체 topology/B 구성요소 library 저장과 K별 대안, 확장·가림·중복·저센서·비용 | 24-source 확장 이전 축소 후보에서는 portfolio가 library보다 낮은 손실. 데이터·도메인이 함께 바뀐 이력을 분리. 이번에는 기존 A union source 12개만 사용. |
| 메커니즘·미사용 geometry·reserved 검수, 정식 7,360건 재시작 및 동결 분석 | 같은 Q에서의 이득(개발 random 대비 +1.74%p), 품질 도달시간·구축비 회수 우위 부재. 원 실패와 재시작 결과를 합치지 않음. |
| 인도 폭 사다리, 영종 공개지도 네 교차로·도로망, 청라 연결쌍 비용·층위 수정 | 밀도 증가만으로 시간 이득 없음. 단순 비용우선과 전체·library의 쌍별 최소 모형비 동률. 지하차도 분모 변경이 순위를 뒤집을 수 있음. |
| 독립 영상·함체 자료·현장 패킷 | 종전 16개 중 6개 외관 일치, 장착·전원·통신 16개 및 가시선 8개 모두 미확인. 비확률 표본이므로 새 합집합에 ID가 겹칠 때만 제한적으로 재사용. |
| 영종 동쪽 빈 캐시, 인천 4개 비중첩 구역 | 256자세에서 library−geometry +2.79%p, 같은 지주 무작위 자세 대비 +1.33%p. 점진 전체 탐색이 최초 충족안을 4/4 먼저 냄. **256자세는 고유 지주 256개가 아님.** |
| 실도로 입력 규약·인프라 문헌·T-ITS/TR-C 계획·원고와 CARLA 환경 | 검출/현장 승인·공사비는 여전히 별개. CARLA 설치 기록을 검증 결과로 세지 않음. |

[역사별 상세 README](../../README.md) · [11월 상태·부정 결과](../../RESEARCH_STATUS_20261127.md) · [정식 동결 분석](TRC_FACTORIAL_FINAL_ANALYSIS_20261204.md) · [독립 현장자료 범위](TRC_FIELD_EVIDENCE_20261205.md) · [4구역 결과](TRC_SPATIAL_TRANSFER_RESULTS.md) · [새 예산·판정 규칙](TRC_POLE_SURVEY_PROTOCOL.md).
