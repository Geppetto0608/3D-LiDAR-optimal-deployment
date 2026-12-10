"""Rebuild the Korean PPTX using only the published CSVs and CARLA stills."""
import csv
import io
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
P = Presentation()
P.slide_width, P.slide_height = Inches(13.333), Inches(7.5)
P.core_properties.title = "노변 LiDAR 배치: 기존 도로의 해를 새 교차로에 재사용할 수 있는가?"
P.core_properties.author = "3D LiDAR Optimal Deployment"
ink, teal, grey, dark, pale = "153335","006E70","49615F","103435","E6F1EE"
font = "Noto Sans CJK KR"


def color(c):
    return RGBColor.from_string(c)


def box(s,x,y,w,h,c):
    v=s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    v.fill.solid(); v.fill.fore_color.rgb=color(c); v.line.fill.background()
    return v


def text(s,x,y,w,h,msg,size=19,c=ink,bold=False):
    shape=s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf=shape.text_frame
    tf.word_wrap=True
    tf.margin_left=tf.margin_right=Inches(.04)
    for n,line in enumerate(msg.split("\n")):
        p=tf.paragraphs[0] if n==0 else tf.add_paragraph()
        p.text=line; p.font.name=font; p.font.size=Pt(size); p.font.bold=bold; p.font.color.rgb=color(c)
    return shape


def page(section,title,source,note):
    s=P.slides.add_slide(P.slide_layouts[6])
    text(s,.56,.24,12,.38,section,14,teal,True)
    text(s,.55,.75,12.35,1.08,title,31,ink,True)
    box(s,.58,6.92,12.15,.018,"B9CDCA")
    text(s,.58,7,11.6,.37,source,10,grey)
    text(s,12.15,6.98,.63,.38,f"{len(P.slides):02d}",12,teal,True)
    s.notes_slide.notes_text_frame.text=note+"\n출처: "+source
    return s


def lines(s,items,start=2.0,step=1.30):
    for i,(label,msg) in enumerate(items):
        y=start+i*step
        text(s,.65,y,2.35,.75,label,19,teal,True)
        text(s,3.0,y,9.58,step-.06,msg,18)


def table(s,headers,rows,widths,y=1.95,height=3.8,sz=16):
    tb=s.shapes.add_table(len(rows)+1,len(headers), Inches(.64), Inches(y),
                          Inches(sum(widths)), Inches(height)).table
    for col,w in zip(tb.columns,widths):
        col.width=Inches(w)
    for i,row in enumerate([headers,*rows]):
        for j,v in enumerate(row):
            cell=tb.cell(i,j); cell.text=str(v)
            cell.fill.solid(); cell.fill.fore_color.rgb=color(teal if i==0 else ("F1F6F4" if i%2==1 else "FFFFFF"))
            cell.margin_left=Inches(.10);cell.margin_top=Inches(.04)
            p=cell.text_frame.paragraphs[0];p.font.name=font;p.font.size=Pt(sz);p.font.bold=i==0
            p.font.color.rgb=color("FFFFFF" if not i else ink)


def takeaway(s,msg):
    text(s,.68,6.15,12.0,.70,msg,17,teal,True)


def chart(s,labels,series,ymin,ymax):
    d=CategoryChartData();d.categories=labels
    for name,vals in series: d.add_series(name,vals)
    ch=s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(.65), Inches(1.93),
                          Inches(12.02), Inches(3.96), d).chart
    ch.font.name=font;ch.font.size=Pt(13)
    ch.value_axis.minimum_scale=ymin;ch.value_axis.maximum_scale=ymax
    ch.has_legend=True;ch.legend.position=XL_LEGEND_POSITION.BOTTOM;ch.legend.include_in_layout=False
    for ser,c in zip(ch.series,["7EA9AC","007672"]):
        ser.format.fill.solid();ser.format.fill.fore_color.rgb=color(c)


def rows(name):
    with (HERE/"tables"/name).open() as f: return list(csv.DictReader(f))


k=rows("library_k.csv")
s=P.slides.add_slide(P.slide_layouts[6])
s.shapes.add_picture(str(HERE/"scene/junction.png"),0,0,width=P.slide_width,height=P.slide_height)
box(s,0,4.25,13.333,3.25,dark)
text(s,.65,4.49,12,.44,"연구 진행 보고   /   2026.12.10",15,"A5D5CF",True)
text(s,.64,5.02,12.15,1.52,"노변 LiDAR 배치\n새 교차로에서 어디부터 평가할 것인가?",32,"FFFFFF",True)
text(s,.67,6.83,11.8,.37,"합성 도로 → 인천 공개지도 → CARLA 차량 검출   |   사진: Town10HD_Opt, 교차로 189",13,"C4DBD7")
s.notes_slide.notes_text_frame.text="발표용 CARLA RGB 재생 촬영이다. 현장 사진이나 성능 평가의 단일 증거가 아니다."

s=page("01   연구 질문","제한된 평가 기회를 어느 지주와 자세에 쓸 것인가?","연구 개요: 저장소 README · LIBRARY_STORAGE_PROTOCOL.md","P는 설치 배치, D는 물리적으로 가능한 모든 자세, Q는 센서 수가 아니라 새 지도에서 성능을 직접 평가할 자세 수다.")
lines(s,[("입력","새 도로의 형상·설치 가능 지주와 센서 예산 K. 한 자세는 (x, y, z, yaw, pitch)."),
         ("비교 질문","동일한 수 Q의 자세를 평가한다면 과거 배치에서 전이한 후보가 무작위·도로 기하 후보보다 좋은가?"),
         ("평가 단위","합성 지도는 정적 coverage, 공개지도는 서비스·비용 제약, CARLA는 차량 검출 AP와 차량별 공백을 본다.")])
takeaway(s,"자세 평가 한도 Q, 설치 대수 K, 조사할 지주 수는 서로 다른 예산이다.")

s=page("02   배치 방법","기존 해를 절대좌표가 아닌 도로 기준으로 저장한다","구현: prototype_segments.py · LIBRARY_STORAGE_PROTOCOL.md · RESEARCH_STATUS_20261127.md","오프라인 해는 해당 공간의 feasible 해다. bound/gap을 함께 보존하며 전역 최적이라 부르지 않는다.")
lines(s,[("① 저장","지도 유형·폭·가지, K별 복수 feasible 배치, 자세별 관측 mask와 목적값·bound·gap을 기록한다."),
         ("② 전이·조합","A: 같은 유형 교차로의 가지·측면·상대 위치·자세를 투영한다. B: 연결 도로의 구성 구간 후보를 조합한다."),
         ("③ 선택·검산","설치 가능한 후보만 남기고 필요한 경우 기하 후보로 보충한다. 새 지도에서 직접 평가한 후 같은 선택기로 조합한다.")])
takeaway(s,"u = (s − s_min)/(s_max − s_min)   →   s′ = s′_min + u(s′_max − s′_min)")

s=page("03   목적과 제약","같은 물리·제약에서 후보 생성과 최종 선택을 분리한다","목적함수·프로필: 저장소 README · docs/research/TRC_COMPARISON_PROTOCOL.md","실험별로 활성화한 제약만 비교한다. Q는 후보 예산, 비용은 단가를 가정한 지수이며 실제 설치 견적이 아니다.")
lines(s,[("관측률","표적 j의 관측 횟수 dⱼ = Σᵢ vᵢⱼ. 한 번 이상 관측한 표적의 비율이 coverage, 두 번 이상은 중복 관측이다."),
         ("설치 조건","대수 ≤ K, 지주당 1대, 최소 간격, 설치비 상한. 일부 실험은 중요구역 하한·중복 요구·정적 가림을 추가했다."),
         ("선택기","GREEDY는 남은 표적을 가장 많이 추가하는 후보부터 고른다. 보정·교환 또는 MILP를 적용해도 후보군 비교 때는 선택기를 맞춘다.")])
takeaway(s,"‘시간 안에 feasible 해 미발견’과 ‘해가 없음을 solver가 인증’한 경우는 분리한다.")

s=page("연구 출발점   /   9월","전이 실험 전에는 지도마다 처음부터 배치했다","자료: README ‘기존 전체 도로용 MAPPO v3 결과’ · 9월 v2 세미나와 구분","100 m × 100 m, 0.5 m 격자에서 mesh LOS와 FOV를 함께 평가한다. 이 실험의 MAPPO는 후속 국소 보정 정책과 다르다.")
lines(s,[("공통 환경","직선·T자·십자, 도로 셀별 1·1.5·2 m 표적. 기본 R30 모델은 거리 30 m, 수평 360°, 수직 26.9°."),
         ("3가지 방법","GREEDY: 추가 표적 최대. MILP: 후보를 조합해 at-most-K 최적화. MAPPO: 위치·높이·yaw·pitch를 포함한 11개 이산 행동."),
         ("v3 결과","6개 시나리오 × K=1~6 × 5 trials = 180회. 36조건 대표 배치 평균 86.836%, 최선 결정적 정책 평가 평균 83.109%.")])
takeaway(s,"대표 배치에는 학습 중 최선안과 yaw 보정이 포함된다. 이 수치를 10월 전이 성능과 직접 비교하지 않는다.")

s=page("04   합성 도로 / 10월","전이한 배치는 개선됐다. MAPPO의 추가 이점은 없었다.","자료: tables/prototype_full_grid_comparison.csv · tables/prototype_full_grid_summary.csv","T자·십자 4개 target, K=3,4. 동일 초기값 18개에서 LS 18회, fresh MAPPO 54회. 초기값마다 MAPPO 세 seed를 평균한 뒤 동일 가중.")
table(s,["동일 초기값 18개","평균 coverage","기록된 평균 온라인 시간"],
      [["전이·보간 초기 배치","95.661%","별도 집계"],["국소 탐색(LS)","97.642%","3.91초"],["국소 MAPPO (3 seed)","97.087%","61.18초"]],[4.4,3.0,4.5],height=3.1)
text(s,.7,5.26,11.9,.65,"0.5 m 전체 후보 격자에서 72개 배치 모두 포함·관측 밀도 일치. 기준선 8개는 모두 시간 제한 해.",17)
takeaway(s,"독립 source 간 보간은 24건 중 2건만 가능했다. 가지·측면 배분이 다르면 좌표 평균을 강제하지 않았다.")

s=page("05   동결 비교 / 11~12월","같은 256자세라면 라이브러리가 무작위보다 나았다","자료: TRC_FACTORIAL_FINAL_ANALYSIS_20261204.md · RESERVED_AUDIT_20261202.md · fill_evidence/summary.json","개발 지도 8개, A/B·mixed/dense·비용/중요구역·K를 교차. 7,360개 완료 작업은 독립 지도 7,360개가 아니다. 60초 내 두 방법 모두 feasible인 대응쌍을 지도 균등 집계.")
table(s,["시험","대조군","라이브러리 − 대조군"],[
    ["개발 지도 8개 / 같은 선택기","무작위 256자세","+1.739%p"],
    ["개발 지도 8개 / 같은 선택기","전체 후보 GREEDY+보정·교환","+0.024%p"],
    ["보류 지도 8개 / 공동 충족 177조건","무작위 256자세","+1.82%p"],
    ["개발 A / 기하 보충 후보 고정","전이 슬롯만 무작위 교체","+2.28%p"]],[4.6,4.4,3.0],height=3.38)
takeaway(s,"전체 후보에 대해 우월하거나 동일 품질에 더 빨리 도달한다는 증거는 없었다.")

s=page("06   밀도 민감도","설치 영역을 넓히면 어떤 후보를 놓치는가?","자료: docs/research/TRC_SIDEWALK_WIDTH_LADDER_RESULTS_20261204.md","주 조건 4개 셀, 두 번 순차 계측. 270/270 검산. 표는 가장 높은 밀도에서 주 지도·장면 균등 평균이다.")
table(s,["최고 밀도 / 같은 선택기","300초 coverage","최종 반환 시간"],[
    ["전체 후보","91.192%","39.61초"],["라이브러리 256","89.898%","18.40초"],
    ["무작위 256 / 512","86.459% / 89.360%","3.91초 / 5.19초"],["기하 256","76.052%","20.74초"]],[5.0,3.4,3.6],height=3.4)
takeaway(s,"목표 70%에 먼저 도달했는지는 별개다. 고밀도 주 조건에서 library의 중앙 시간 이점은 −1.283초였다.")

s=page("07   인천 공개지도","조사 목록은 바뀌었지만 설치 서비스가 개선되지는 않았다","자료: TRC_POLE_SURVEY_RESULTS.md · TRC_SPATIAL_TRANSFER_RESULTS.md · TRC_CHEONGNA_REOPT_RESULTS.md","영종 두 연결 교차로. 가로등 좌표와 공개지도 기반 정적 모델이다. 실제 승인·실측 설계 높이의 검출 성능은 없다.")
table(s,["영종 / 후보 47곳 → 조사 8곳 → 설치 ≤2대","라이브러리","횡단보도·접근로 우선"],[
    ["관측 횡단보도 대표점","5/7","5/7"],["접근로별 60% 충족","4/7","4/7"],
    ["관측한 접근로 표본","88/140","95/140"],["최장 연속 사각","32 m","28 m"]],[6.1,2.65,3.25],height=3.27)
text(s,.69,5.38,12,.7,"별도 인천 4개 구역, Q=256: 라이브러리가 무작위 대비 +2.70%p, 전체 후보 대비 −0.87%p.",17)
takeaway(s,"두 조사 목록은 2곳만 겹쳤다. 이 이산 도메인의 47곳 전체로도 2대로는 모든 서비스 하한을 못 맞췄다.")

s=page("08   조건 변화와 학습","어떤 조건에서 과거 지식이 도움이 되지 않았나?","자료: revision_01/{ADAPTIVE,CONDITION_TRANSFER,PAIR_ROLE,TRUST_GATE}_RESULTS.md","조건 변화, 쌍 역할, 학습 게이트는 별도 시험이다. 같은 지도를 중복 독립 표본으로 간주하지 않는다.")
lines(s,[("적응 질의","인천 3개 구역 모두 첫 제약 충족에 32질의씩 절약. 더 엄격한 주 목표는 연수만 양쪽 달성, 기하 128회·라이브러리 160회."),
         ("센서 쌍","source의 512쌍에 접근로별 관측 역할을 저장. 별도 8개 교차로에서 Q=32 후보·서비스 결과는 기존 조건맞춤형과 같았다."),
         ("학습 선택","새 교차로 8곳 중 가능한 5곳에서는 공통 탐색 8자세만으로 전수 최소 비용지수에 도달. 학습 규칙의 추가 이득 없음.")])
takeaway(s,"질의 절약, 계산시간 단축, 실제 설치비 절감은 따로 검증해야 한다.")

s=page("CARLA   /   평가 범위","보는 곳은 교차로와 접근로다. 도시 전체가 아니다.","G1 spec.geometry · scripts/carla_g1_capture.py · scripts/carla_g1_select.py · docs/research/TRC_SPATIAL_TRANSFER_RESULTS.md","평가용 도로 다각형은 교차로 경계 사각형과 각 주행 차로를 경계 밖으로 약 40 m 연장한 띠의 합집합이다. 교차로 중심 반경 40 m 원이 아니다. GT나 예측 상자의 중심이 영역 안인지 판정한다.")
table(s,["무엇의 경계인가?","이번 실험에서의 의미"],[
    ["배치 후보","Town10HD 교차로 189의 중심 반경 55 m에서 지주 54곳, 총 1,080자세"],
    ["검출기 입력","교차로 중심 기준 X·Y 각각 ±48 m, Z는 −4~8 m. 전 지도 점군이 아니다."],
    ["차량 검출 평가","교차로 내부 + 각 진입·진출 주행차로 약 40 m. 도로 밖은 제외하되 도로 안의 미검출 차량은 유지."],
    ["인천 공개지도와의 차이","앞선 인천 연구는 여러 구역의 정적 도로·횡단보도 관측률. 인천 전체 차량의 검출 성능이 아니다."]],
      [3.14,8.88],height=3.76,sz=16)
takeaway(s,"설치 지주 반경, 검출기가 읽는 정사각형, 점수를 매기는 도로 영역은 서로 다르다.")

s=page("09   CARLA / 촬영","차량이 있는 같은 교차로를 두 시점에서 본다","CARLA 1.0 · Town10HD_Opt / 189 · record2 재생 · scene/capture.json","왼쪽은 상공, 오른쪽은 7대 제안 중 pose 665 지주 부근 발표용 RGB 카메라다. 같은 시뮬레이터 프레임이며 LiDAR 영상이나 검출 정답 오버레이가 아니다.")
for i,(im,caption) in enumerate([("junction","상공에서 본 교차로와 진입로"),("pole","7대안의 자세 665: 지주 부근에서 본 시야")]):
    s.shapes.add_picture(str(HERE/"scene"/(im+".png")), Inches(.62+i*6.15), Inches(2.12),width=Inches(6.03),height=Inches(3.392))
    text(s,.63+i*6.15,5.59,6,.5,caption,17,ink,True)
takeaway(s,"두 사진은 성능표를 만든 뒤 동일 주행 기록으로 별도 촬영한 실제 시뮬레이터 RGB 프레임이다.")

s=page("10   CARLA / 검출 실험","같은 차량을 다시 달리게 하고 자세별 점군을 비교한다","실행 명세: CARLA_G0_RESULTS.md · CARLA_FOLLOWUP_QUEUE.md · CARLA_G1_COST.md · CARLA_LIBRARY_K10.md","별도 서버 첫 재생 비교: 200프레임 기준 센서 5cm 복셀 일치, XYZI 바이트 39/200. 새 Town 일반화나 원시점군 비트 결정성 보장이 아니다.")
lines(s,[("입력","Town10HD 교차로 189, 지주 54곳 × 20자세. 차량 40·50·60대의 서로 다른 주행을 각 20초, 10 Hz로 기록했다."),
         ("검출","선택한 K개 점군을 융합해 고정 PointPillars로 재검출한다. 기준 검출기는 K=1~3 입력으로 학습하여 4~10대는 학습 범위 밖이다."),
         ("차량 ID","녹화 식별자+차량 슬롯으로 동일 GT 차량의 방문을 연결한다. 0.3초 이상 공백과 경계 ±5프레임 연속 검출을 분리한다.")])
takeaway(s,"차량별 검출 연속성이지 실제 추적기의 ID 유지율이나 충돌 위험 예측이 아니다.")

status=json.loads((HERE/"tables/stage_snapshot.json").read_text())
old=status["previous_detector"]
s=page("CARLA   /   학습 방법","학습한 것은 배치 정책이 아니라 차량 검출기다","CARLA_DETECTOR_DEVELOPMENT.md · scripts/carla_pointpillars_train.py · tables/stage_snapshot.json","OpenPCDet PointPillars를 처음부터 지도학습했다. 전이·GREEDY가 지주/자세를 고르고, 고정된 검출기가 배치를 채점한다. 학습 loss는 epoch 평균 2.575에서 1.382까지 감소했지만 이 사실만으로 배치 일반화를 주장하지 않는다.")
table(s,["단계","방법과 실제 사용한 자료"],[
    ["① 데이터·정답","1~3대의 동기화된 XYZI 점군을 융합. CARLA 차량의 중심·크기·방향으로 3D 정답 상자를 구성."],
    ["② 지도학습","기둥(0.375 m)별 특징 → 위에서 본 2D 특징 지도 → 차량 상자·점수·방향 예측. 분류·위치·방향 오차로 학습."],
    ["③ 분리와 설정","학습: 교차로 23·468·719, 12주행 576프레임. 검증: 895, 2주행 96프레임. AdamW, 학습률 0.001, batch 4, 90° 단위 회전 증강."],
    ["④ 고정 후 평가",f'6 epochs / {old["steps"]} updates. 개발 검증 AP@0.5 = {old["dev_vehicle_ap50_allpoints"]:.2f}. 이후 다른 교차로 189 배치를 같은 가중치로 평가.']],
      [2.62,9.4],height=3.8,sz=16)
takeaway(s,"검증 AP 35.10은 검출기 학습 검증값이다. 배치 실험의 AP와 평가 도로·교통·영역이 다르다.")

frame=json.loads((HERE/"detection/frame.json").read_text())
s=page("CARLA   /   실제 검출","7대가 본 점군과 PointPillars의 차량 검출","detection/frame.json · 확인 주행 2 / tick 100 · 점수 ≥0.30, 3D IoU ≥0.50","좌측은 지면 기준 높이로 명암을 준 융합 점군, 우측은 같은 점군 위의 예측·GT 상자다. 3D에서 판정하고 평면에 투영했다. 점선 사각형은 검출기 입력 범위다. 녹색은 맞힌 예측, 하늘색은 대응 GT, 주황색은 미검출 GT, 분홍색은 오검출이다. RGB 재생 사진과 동일 프레임이라고 가정하지 않는다.")
s.shapes.add_picture(str(HERE/"detection/pointpillars.png"), Inches(1.25), Inches(1.52),width=Inches(10.82),height=Inches(4.33))
takeaway(s,f'{frame["points"]:,}점 · 차량 {frame["gt"]}대 중 {frame["tp"]}대 검출 · 오검출 {frame["fp"]} · 미검출 {frame["fn"]}대 중 {frame["missed_gt_outside_input_xy"]}대는 중심이 입력 범위 밖. 단일 예시이지 평균 AP가 아니다.')

s=page("11   CARLA / 비용","전체 후보로 LiDAR 2대를 고르는 데 14시간 29분","자료: tables/g1_time.csv · tables/greedy.csv · CARLA_G1_COST.md","1,080개 단독 평가, 첫 센서 고정 후 호환되는 1,060쌍 평가. 비용이 비싼 평가 환경이 존재한다는 결과이지, 라이브러리의 동일품질 가속 배율이 아니다.")
table(s,["단계","평가 범위","실측 시간"],[
    ["주행 녹화 및 도메인 준비","3개 주행","1분 37초"],
    ["점군 수집","1,080자세 × 3주행","7시간 44분 58초"],
    ["GREEDY 선택","단독 1,080개 + 추가 1,060개","6시간 42분 56초"],
    ["전체","선택 주행 합산 AP@0.5 = 66.24","14시간 29분 32초"]],[3.95,4.7,3.35],height=3.4)
takeaway(s,"기존 점군을 재사용한 라이브러리 1~10대 평가 구간은 약 7분 23초. 두 시간의 비율은 속도 향상이 아니다.")

s=page("12   CARLA / 배치 전이","최대 10대를 허용했을 때 사전 규칙은 7대를 골랐다","자료: tables/library_k.csv · CARLA_LIBRARY_K10.md · AP@0.5 (점)", "K별로 1개 배치를 검출 점수를 보지 않고 고정. 주행 0·1 AP 최고에서 1점 이내인 안 중 위험 최소, 동률이면 작은 K. 주행 2는 선택 후에만 읽었다.")
chart(s,[str(x["k"])+"대" for x in k],[(label,[float(x[field]) for x in k]) for label,field in
      [("선택 주행 0·1","selection_ap50"),("확인 주행 2","check_ap50")]],0,80)
takeaway(s,"확인 AP: 사전 선택 7대 62.75, 사후 최고 9대 64.67, 10대 61.76. 9대가 필요·최적이라는 뜻은 아니다.")

s=page("CARLA   /   실제 배치도","사전 선택한 7대안과 확인 주행에서 가장 좋았던 9대안","자료: tables/junction_189_poses.csv · tables/junction_polygons.json · CARLA_LIBRARY_K10.md","하나의 점은 지주, 화살표는 선택된 pose의 yaw다. 색을 칠한 지역은 후보 도메인의 교차로 polygon이며 LiDAR coverage가 아니다. 지도 상하는 CARLA의 Y축으로, 지리적 북쪽이라는 뜻이 아니다.")
poses=rows("junction_189_poses.csv")
sites={p["site"]:p for p in poses}
import math
fig,axes=plt.subplots(1,2,figsize=(9,3.3),layout="constrained",sharex=True,sharey=True)
for ax,flag in zip(axes,["k7","k9"]):
    for poly in json.loads((HERE/"tables/junction_polygons.json").read_text()):
        ax.add_patch(Polygon(poly,facecolor="#E5EEEE",edgecolor="#A4BABA",lw=.6))
    ax.scatter([float(p["dx"]) for p in sites.values()],[float(p["dy"]) for p in sites.values()],s=9,c="#91A4A2")
    for p in poses:
        if p[flag]=="1":
            x,y=float(p["dx"]),float(p["dy"]); a=math.radians(float(p["yaw"]))
            ax.scatter(x,y,s=34,color="#007672")
            ax.arrow(x,y,7*math.cos(a),7*math.sin(a),width=.48,head_width=2.5,color="#007672")
    ax.set(xlim=(-57,57),ylim=(-57,57),aspect="equal",title=flag.upper(),xlabel="CARLA X (m)")
axes[0].set_ylabel("CARLA Y (m)")
buf=io.BytesIO(); fig.savefig(buf,format="png",dpi=190);plt.close(fig);buf.seek(0)
s.shapes.add_picture(buf, Inches(1.03), Inches(1.79),width=Inches(11.27),height=Inches(4.13))
takeaway(s,"회색 점: 후보 지주 54곳   /   녹색: 선택 위치·yaw   /   9대안은 7대안에 두 대를 더한 배치가 아니다.")

s=page("13   CARLA / 차량 ID","경계 통과가 이어져도 도로 전체의 사각은 남는다","자료: tables/library_k.csv · tables/handoff.csv  |  동일 확인 주행, 방문 27건·유효 경계 12건","위험지수는 0.3초 이상 미검출 방문 비율과 경계에서 한 프레임 이상 끊긴 비율의 평균이다. 적은 사건 수의 개발 결과다.")
table(s,["라이브러리","AP@0.5","공백 방문 ↓","경계 무중단 ↑","내내 미검출 ↓"],
      [[r["k"]+"대",f'{float(r["check_ap50"]):.2f}',r["long_gap"]+"/27",r["unbroken"]+"/12",r["never_seen"]+"/27"] for r in k if int(r["k"]) in (2,6,7,9,10)],
      [2.4,2.0,2.55,2.63,2.42],height=3.40)
takeaway(s,"별도 2대 실험: 학습 선택기의 위험 0.963, 도로 범위·경계 중첩 규칙은 둘 다 0.903 (낮을수록 좋음).")

s=page("14   결론","입증한 것은 제한된 질의에서의 후보 품질이다","종합: 합성 고정 Q · 인천 공개지도 · CARLA 개발 교차로 1곳 / 2026-12-10 기준","현재 CARLA geometry와 random은 목록만 고정. 재학습용 K≤10 데이터 수집은 별도이며 아직 이 발표의 검출 결과가 아니다.")
lines(s,[("확인","합성·공개지도에서는 같은 Q의 무작위보다 좋은 후보를 얻었다. CARLA에서는 타깃 검출 없이 실제 배치를 제안했다."),
         ("미확인","실제 설치비 절감, 모든 가림에서의 안정성, 새 도시의 무중단 검출, 동일 품질의 시간 우위는 아직 보이지 않았다."),
         ("다음 비교","미사용 교차로·주행에서 같은 K·같은 배치 제안 횟수의 library / geometry / random을 평가한다. AP와 방문 전체 미검출을 함께 보고한다.")])
takeaway(s,"12월 10일 별도 진행: K≤10 융합 입력용 데이터 수집. 기존 1~3대 학습 검출기의 결과와 섞지 않는다.")

shards=status["shards"]
stamp=status["as_of"][:16].replace("T"," ")+" KST"
s=page("진행 현황   /   시각 고정","지금은 1~10대 입력으로 새 검출기를 준비하는 단계다",
       stamp+" · tables/stage_snapshot.json · 완료 주행 manifest 기준",
       "이 표는 시각을 고정한 스냅샷이다. 각 주행당 10개 대수 × 2개 배치 × 4개 tick = 80 융합 프레임. 진행 중인 주행은 세지 않는다. 서로 다른 녹화가 80배 생긴 것이 아니다.")
table(s,["구분","대상과 상태","완료 / 계획"],
      [["완료: 기존 개발 검증","G1 전체 후보, 2대 연속성 비교, K≤10 라이브러리 배치","모두 완료"],
       ["신규: 훈련 자료","Town10HD 6개 교차로 / 3개 수집 작업",
        f'{sum(shards[n]["drives"] for n in ("train_a","train_b","train_c"))}/84 주행 · {sum(shards[n]["frames"] for n in ("train_a","train_b","train_c")):,}/6,720 프레임'],
       ["신규: 검증 자료","별도 2개 교차로 (719, 895)",f'{shards["val"]["drives"]}/10 주행 · {shards["val"]["frames"]}/800 프레임'],
       ["대기: 새 모델 평가","자료 검수 → 새 검출기 학습 → 같은 검증셋에서 기존 모델과 비교","신규 성능 미확정"]],[3.1,5.16,3.76],height=3.60,sz=16)
takeaway(s,"Town10HD 내 데이터 확장이다. 미사용 Town에서 같은 예산의 배치 방법을 비교하는 정식 실험은 별도다.")

s=page("부록   /   CARLA 전체표","확인 주행의 대수별 결과와 평가시간","자료: tables/library_k.csv  |  시간은 순차 저장 간격 근사. 수집·제안 제외, 단독 추론 캐시 재사용.","K≤8은 서로 다른 source 해라서 반드시 포함 관계가 아니다. 9·10대는 K=8 배치에 다른 source 자세를 추가했고, 새 K=9·10 최적해를 푼 것이 아니다.")
table(s,["K","선택 AP","확인 AP","공백/방문","무중단/경계","선택 평가(초)","확인 평가(초)"],
      [[r["k"],f'{float(r["selection_ap50"]):.2f}',f'{float(r["check_ap50"]):.2f}',r["long_gap"]+"/27",r["unbroken"]+"/12",
        f'{float(r["selection_artifact_interval_s"]):.1f}',f'{float(r["check_artifact_interval_s"]):.1f}'] for r in k],
      [1,1.55,1.55,1.9,1.9,2.05,2.05],y=1.73,height=4.90,sz=14)

P.save(HERE/"RSU_LiDAR.pptx")
