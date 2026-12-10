"""Build the short Korean talk with native tables, diagrams and an embedded MP4."""
import argparse
import csv
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--poster-only",action="store_true",help="Use the MP4 poster and link instead of media for PDF conversion")
parser.add_argument("--output",type=Path)
args=parser.parse_args()
if args.poster_only and (not args.output or args.output.resolve()==HERE/"RSU_LiDAR.pptx"):
    parser.error("Use a separate --output for the PDF intermediate")
poster_only=args.poster_only
output=args.output or HERE/"RSU_LiDAR.pptx"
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


def figure(section,title,name,source,note,caption):
    slide=page(section,title,source,note)
    slide.shapes.add_picture(str(HERE/"figures"/(name+".png")), Inches(.66), Inches(1.62), width=Inches(12))
    takeaway(slide,caption)


def rows(name):
    with (HERE/"tables"/name).open() as f: return list(csv.DictReader(f))


def flow(s, stages, y=2.38):
    # Editable native PowerPoint shapes, with a dedicated connector between steps.
    for i,(label,title,detail) in enumerate(stages):
        x=.65+3.12*i
        box(s,x,y,2.73,.075,teal if i<3 else "BD653A")
        text(s,x,y+.17,2.76,.42,label,13,grey,True)
        text(s,x,y+.74,2.75,.68,title,22,ink,True)
        text(s,x,y+1.43,2.75,.9,detail,16,grey)
        if i<3:
            a=s.shapes.add_shape(MSO_SHAPE.CHEVRON,Inches(x+2.78),Inches(y+.88), Inches(.25), Inches(.34))
            a.fill.solid();a.fill.fore_color.rgb=color("93ABA6");a.line.fill.background()


k=rows("library_k.csv")
status=json.loads((HERE/"tables/stage_snapshot.json").read_text())
media=HERE/"video"
movie_url="https://github.com/Geppetto0608/3D-LiDAR-optimal-deployment/raw/refs/heads/main/presentations/rsu_20261210/video/drive2_k7.mp4"

s=P.slides.add_slide(P.slide_layouts[6])
s.shapes.add_picture(str(HERE/"scene/junction.png"),0,0,width=P.slide_width,height=P.slide_height)
box(s,0,4.65,13.333,2.85,dark)
text(s,.7,4.88,12,.48,"RSU 배치 연구   /   2026.12.10",17,"A5D5CF",True)
text(s,.68,5.56,12,1.1,"새 교차로에서 어디부터 평가할 것인가?",35,"FFFFFF",True)
text(s,.7,6.74,12,.45,"도로 배치 라이브러리   →   설치 후보   →   차량 검출",18,"D6E6E3")
s.notes_slide.notes_text_frame.text="합성·인천은 정적 기하 관측, CARLA는 실제 차량 검출이다. 동일 성능 지표로 합산하지 않는다. 사진은 Town10HD 교차로 189 주행 2의 별도 기록 재생이다."

s=page("01   배치 파이프라인","과거 도로의 해에서 새 설치 후보를 만든다","LIBRARY_STORAGE_PROTOCOL.md · prototype_segments.py · CARLA_LIBRARY_K10.md","A는 같은 유형의 교차로 간 전이, B는 연결 구간의 부분 후보 조합이다. 가지·측면·상대 자세를 보존하고 허용 지주로 투영한다. 일부 정적 시험만 기하 후보로 보충한다. CARLA에서는 대수별로 하나의 라이브러리 배치를 직접 제안했다.")
flow(s,[("01  오프라인","배치 저장","도로 형상 · K별 배치"),("02  대응","도로 매칭","가지 · 설치 측면"),("03  전이","자세 투영","상대 위치 · 높이 · 방향"),("04  새 지도","선택·검산","제약 충족 · 관측 평가")])
takeaway(s,"K = 설치할 센서 수     /     Q = 직접 평가할 자세 수")

figure("01   /   배치 라이브러리","두 십자 교차로에 저장한 4대 배치를 새 폭에 맞춘다",
       "library_transfer","10월 8일 형상 확장 · 원본 410003·410004 → 대상 420004 / K=4",
       "100 m 정방형 합성지도. 지도마다 저장된 pose의 XY와 실제 yaw를 그렸다. 교차점은 (40,60)에서 (38,62)로 이동한다. "
       "같은 가지와 측면 안에서 대응시킨 후 폭 계수 5/7로 보간했다. 화살표는 보는 방향이지 수평 시야 경계가 아니다.",
       "새 도로 관측률 99.76%. 이 보간은 24개 조건 중 가지·측면 대응이 맞은 2개에서만 가능했다.")

s=page("02   실험 설계","세 실험은 서로 다른 질문에 답한다","RESEARCH_STATUS_20261127.md · TRC_FACTORIAL_FINAL_ANALYSIS · TRC_SPATIAL_TRANSFER_RESULTS · CARLA_G1_COST","합성 개발 지도 8개, 보류 지도 8개는 서로 다른 실험이다. 인천은 여러 구역의 정적 서비스 결정이며 시 전체를 센서로 계측한 것이 아니다. CARLA의 배치·연속성 평가는 Town10HD 한 교차로에서 이루어졌다.")
table(s,["실험","공간","고정 조건","평가 지표"],[
    ["합성 도로","유형 A / 연결형 B","Q=256 · 같은 선택기","도로 coverage"],
    ["인천 공개지도","지구·연결 교차로","조사 지주 또는 자세 예산","횡단보도 · 접근로"],
    ["CARLA","교차로 189 + 접근로","같은 주행 · 고정 검출기","3D AP · 검출 공백"]],[2.15,3.0,4.22,2.65],height=3.37,sz=18)
takeaway(s,"정적 coverage와 차량 검출 AP는 다른 지표다.")

figure("02   /   영종하늘도시 공개지도","영종에서는 기존 가로등 중 어디에 설치할지 비교했다",
       "yeongjong_osm","지도 © OpenStreetMap contributors (ODbL) · 인천광역시 도로시설물 POI · 2026-12-02 파일럿",
       "4개 교차로의 좌표는 실험에서 대응시킨 OSM 교차점이다. 확대도는 11313 (영종하늘 YH097). "
       "신규 지주를 허용하지 않은 조건: 기존 가로등 12곳, 각 8개 yaw, 라이브러리 자세 질의 24개, 두 대 선택. "
       "2일 파일럿이며 6일의 영종 연결교차로 조사 8곳 비교와 다른 연구다. 현장 설치·인허가는 확인하지 않았다.",
       "YH097 모의 배치: 가로등 후보 12곳 중 2곳 선택. 접근로 표본 80%, 횡단보도 표본 5/5 관측.")

s=page("03   정적 관측 결과","같은 256자세에서 무작위보다 좋은 후보를 얻었다","TRC_FACTORIAL_FINAL_ANALYSIS_20261204.md · RESERVED_AUDIT_20261202.md · TRC_POLE_SURVEY_RESULTS.md","개발 지도는 60초 내 공동 feasible 쌍의 지도 균등 평균. 보류 지도는 공동 충족 177조건. 영종은 47곳에서 방법별 8개 지주 조사, 최대 2대 설치. 양쪽 다 횡단보도 5/7을 관측했다. 비율 차이와 표본 수를 혼용하지 않는다.")
table(s,["대상","비교","라이브러리 결과"],[
    ["합성 개발 8개","무작위 256 대비","+1.74%p"],
    ["합성 보류 8개","무작위 256 대비","+1.82%p"],
    ["합성 개발 8개","전체 후보 + 같은 선택기 대비","+0.02%p"],
    ["영종 지주 조사","접근로 관측 / 140점","88점  vs  단순 규칙 95점"]],[3.3,4.35,4.37],height=3.7,sz=18)
takeaway(s,"후보 품질 이득은 관측됐다. 전수 계산보다 빠르거나 설치비가 줄었다는 뜻은 아니다.")

s=page("04   CARLA 실험 조건","교차로 내부와 각 진입·진출로 약 40 m를 평가한다","G1 spec.json · roi.json · tables/junction_189_poses.csv · scene/capture.json","도로 ROI는 교차로 경계 사각형과 각 차로의 40m 띠 합집합이다. 단순 반경 40 m 원이 아니다. 검출기 입력 경계 밖이라도 도로 ROI 안에 중심이 있는 GT는 분모에 남긴다.")
s.shapes.add_picture(str(HERE/"scene/junction.png"), Inches(.64), Inches(2.01),width=Inches(5.93),height=Inches(3.34))
for i,(a,b) in enumerate([("지도","Town10HD · 교차로 189"),("후보","반경 55 m · 지주 54곳 · 1,080자세"),("입력","교차로 중심 X·Y 각각 ±48 m"),("주행","40 / 50 / 60대 · 각 20초 · 10 Hz")]):
    y=2.02+i*.85
    text(s,6.88,y,1.05,.55,a,17,teal,True)
    text(s,7.98,y,4.66,.72,b,17)
takeaway(s,"설치 가능한 범위, 점군 입력 범위, 차량을 채점하는 도로 영역은 서로 다르다.")

figure("04   /   CARLA 설치 위치","같은 교차로라도 7대안과 9대안의 설치 위치는 다르다",
       "carla_placement","Town10HD · 교차로 189 · 54개 지주 / 1,080자세 · 주행 0의 LiDAR 점군",
       "주행 0의 다섯 프레임(0,50,100,150,199) 중 세 프레임 이상 점이 들어온 1 m 도로 셀을 센서별로 세었다. "
       "입력 사각형 내 3,285개 도로 셀이다. 주황은 원래 선택한 센서의 위치와 yaw이며, 9대안은 7대안에 2대를 단순 추가한 안이 아니다. "
       "사전 선택은 주행 0·1 기반. 사후 비교는 확인 주행 2의 AP가 가장 높은 대수이다. 셀 지도는 검출기 예측이 아니다.",
       "진한 청록은 여러 센서가 같은 도로 셀을 관측한 곳이다. 차량 검출과 단절 여부는 별도로 측정했다.")

s=page("05   검출 파이프라인","LiDAR 점군을 차량의 3D 상자로 바꾼다","CARLA_DETECTOR_DEVELOPMENT.md · model_config.json · tables/stage_snapshot.json","OpenPCDet PointPillars: 센서별 XYZI를 공통 좌표에 융합한다. 0.375 m 기둥별 특징을 BEV 격자에 놓고 2D backbone과 anchor head를 사용한다. CARLA 생성 차량의 3D 정답 상자로 분류·위치·방향을 지도학습한다. 위치를 고르는 MAPPO가 아니다.")
flow(s,[("01  입력","점군 융합","동기화된 XYZI"),("02  표현","기둥 특징","0.375 m 격자"),("03  검출","PointPillars","상자 · 점수 · 방향"),("04  평가","차량 ID 대조","3D IoU ≥ 0.50")],y=1.82)
table(s,["학습 / 검증","입력 센서","최적화","개발 검증 AP"],[["576 / 96프레임","1~3대 융합","AdamW · 6 epochs","35.10"]],[3.1,2.5,3.45,2.97],y=4.66,height=1.12,sz=16)
takeaway(s,"학습한 것은 검출기다. 배치 점수 계산 시 가중치는 고정한다.")

s=page("06   검출 영상","같은 시각의 도로 영상과 LiDAR 검출","video/drive2_k7.mp4 · 20초 / 200프레임 / 주행 2 / 사전 선택한 7대","왼쪽은 같은 recorder 파일을 별도 서버에서 재생한 지주 부근 카메라, 오른쪽은 저장된 7대의 점군과 고정 검출기의 실제 예측이다. 차량 종류·위치·자세 해시와 검출된 GT 차량 슬롯이 매 tick 검증됐다. 초록은 정검출, 주황은 미검출, 분홍은 오검출. score ≥0.30, 3D IoU ≥0.50. ID는 GT 슬롯이며 추적기가 추정한 ID가 아니다.")
# Use a large, uncropped picture on PDF; pptx embeds the same MP4 bytes in the package.
x,y,w,h=.70,1.50,9.60,5.40
if not poster_only:
    s.shapes.add_movie(str(media/"drive2_k7.mp4"), Inches(x), Inches(y), Inches(w), Inches(h),
                       poster_frame_image=str(media/"poster.jpg"),mime_type="video/mp4")
else:
    poster=s.shapes.add_picture(str(media/"poster.jpg"),Inches(x), Inches(y), Inches(w), Inches(h))
    poster.click_action.hyperlink.address=movie_url
text(s,10.68,2.52,2.03,.54,"확인 주행 2",20,ink,True)
text(s,10.68,3.13,2.03,.52,"7대 융합 · 20초",15,grey)
link=text(s,10.68,4.34,2.1,.62,"MP4 열기",20,teal,True)
for para in link.text_frame.paragraphs:
    for run in para.runs: run.hyperlink.address=movie_url

s=page("07   CARLA 결과","사전에 고른 7대와 확인 후 가장 좋았던 9대","tables/library_k.csv · 동일 확인 주행 2 · 방문 27건 / 유효 경계 통과 12건","선택 주행 0·1에서 최고 AP의 1점 이내 후보 중 연속성 위험 최소를 정했다. 확인 주행 2를 보고 9대를 고른 것은 아니다. 9·10대는 K=8의 중첩 확장이고 K≤8은 서로 다른 source 해다. 4대 이상은 기존 검출기의 학습 범위 밖이다.")
table(s,["설치","확인 AP ↑","경계 무중단 ↑","0.3초 이상 공백 ↓"],[
    [r["k"]+("대 · 사전 선택" if r["k"]=="7" else "대 · 사후 최고" if r["k"]=="9" else "대"),
     f'{float(r["check_ap50"]):.2f}',r["unbroken"]+" / 12",r["long_gap"]+" / 27"]
    for r in k if r["k"] in ("3","7","9","10")],[3.3,2.38,2.85,3.49],height=3.75,sz=19)
takeaway(s,"9대는 12번 중 9번 경계에서 끊기지 않았지만, 27회 방문 중 20회에는 공백이 있었다.")

s=page("08   계산 비용","전체 후보에서 LiDAR 2대를 고르는 데 14시간 29분","tables/g1_time.csv · tables/greedy.csv · tables/library_k.csv","합계는 주행 녹화, 준비, 점군 수집, 후보별 추론·선택을 포함한다. G1은 모든 후보 1,080개를 수집한 뒤 GREEDY로 첫 자세 1,080개, 둘째 1,060개를 평가했다. 라이브러리 개발 점검은 이미 저장된 점군을 재사용했다. 그 7분 23초와 G1을 나누어 speedup을 제시하지 않는다.")
table(s,["단계","작업량","시간"],[["준비·녹화","3개 주행","1분 37초"],["점군 수집","1,080자세 × 3주행","7시간 45분"],["GREEDY 선택","1,080개 + 1,060개 평가","6시간 43분"]],[3.52,4.64,3.86],height=3.30,sz=19)
takeaway(s,"라이브러리 K=1~10은 저장 점군 평가 약 7분 23초. 같은 출발점의 시간 비교는 아니다.")

s=page("09   진행 현황","기존 배치 평가와 신규 검출기 학습을 구분한다",
       status["as_of"][:16].replace("T"," ")+" KST · tables/stage_snapshot.json","신규 학습 컬렉션은 Town10HD 6개 훈련 교차로와 2개 검증 교차로로 나뉜다. 진행 중인 주행은 합산하지 않는다. 모델 성능 및 다른 Town의 방법 우위는 미확정이다.")
tr=sum(status["shards"][n]["drives"] for n in ("train_a","train_b","train_c"))
val=status["shards"]["val"]["drives"]
table(s,["단계","대상","상태"],[["배치·연속성","교차로 189 / K≤10","완료"],
    ["신규 검출기 자료","1~10대 융합 / 훈련 6곳 / 검증 2곳",f"훈련 {tr}/84 · 검증 {val}/10 주행"],
    ["신규 검출기 학습","PointPillars / 기존 영상과 별도",{"training":"학습 중","complete":"학습 완료"}.get(status["new_training_state"],status["new_training_state"])],
    ["다음 정식 비교","미사용 교차로 · 같은 평가 예산","라이브러리 vs 기하 vs 무작위"]],[3.13,4.90,3.99],height=3.25,sz=17)
takeaway(s,"다음 질문: 같은 수의 첫 설치안을 검사하면, 과거 도로 경험이 검출 공백을 줄이는가?")

figure("부록 A   /   연결 구간 라이브러리","직선과 굽은 도로는 구간을 따라 설치 위치를 저장한다",
       "corridor_library","정식 비교의 B 라이브러리 · b_l80_w12_t0 / b_l80_w12_t45 · union · K=3",
       "두 패널은 각각 독립적으로 계산한 source 배치이며 왼쪽 해를 오른쪽에 전이한 결과가 아니다. "
       "점선은 길이 80 m의 두 구간이 만나는 station 40 m, 원은 설치선 위 후보, 화살표는 선택 자세의 yaw다.",
       "두 패널은 각각 저장한 원본이다. 지도 XY 대신 구간을 따른 거리, 설치 측면, 상대 자세를 보관한다.")

figure("부록 B   /   영종 지주 조사 비교","같은 8곳 조사 예산으로 고른 지주가 얼마나 겹쳤나?",
       "survey_shortlists","지도 © OpenStreetMap contributors · 인천광역시 도로시설물 POI · 영종 연결 교차로 / 12월 6일 조사 예산 실험",
       "후보 47곳 중 각 방법이 8곳씩 추천했다. 그림에는 두 목록의 합집합 14곳만 표시한다. 공통 지주는 2곳. "
       "두 방법 모두 2대 모의 배치에서는 횡단보도 5/7을 관측했고 전체 서비스 요구를 충족하지 못했다. 실제 현장 조사나 설치가 아니다.",
       "공통 추천은 2곳. 두 배치 모두 횡단보도 5/7을 봤지만, 접근로에서는 단순 규칙이 7점을 더 봤다.")

s=page("부록 C   /   연구 이력","전이·보정·고밀도 실험의 대표 결과","prototype_full_grid_comparison.csv · TRC_SIDEWALK_WIDTH_LADDER_RESULTS · PAIR_ROLE_RESULTS · TRUST_GATE_RESULTS","10월 초기값 18개·국소 MAPPO 54회: 18개 조건에서 모두 LS가 MAPPO 평균보다 높았다. 12월 사다리 시험은 270개 작업, 최고 밀도 4개 주 조건 집계다. 0.5 m 전체 격자 따로 계산한 제한시간 MILP 8개는 최적성 미인증이다.")
table(s,["비교","조건","결과"],[["전이 초기 / LS / MAPPO","동일 초기 배치 18개","95.66 / 97.64 / 97.09%"],
    ["전체 / library / random","고밀도 · Q=256 (full 제외)","91.19 / 89.90 / 86.46%"],
    ["지주 조사 8곳","영종 · 최대 2대","횡단보도 양쪽 5/7"],
    ["학습 규칙 추가","신규 인천 교차로 8곳","Q=32에서 비용 개선 없음"]],[3.85,3.79,4.38],height=3.8,sz=16)
takeaway(s,"대수 K, 자세 조회 Q, 조사할 지주 수를 같은 예산처럼 비교하지 않는다.")

s=page("부록 D   /   전체표","설치 대수별 검출 성능과 평가시간","tables/library_k.csv · 차량 방문 27건 / 경계 12건","시간은 완료된 원 실행의 파일 저장 간격으로 복원한 근사치다. 점군 수집과 후보 제안은 제외한다. 단독 센서 검출을 캐시하므로 K가 큰 행이 항상 오래 걸리지는 않는다.")
table(s,["K","선택 AP","확인 AP","공백/방문","무중단/경계","선택 평가(초)","확인 평가(초)"],
      [[r["k"],f'{float(r["selection_ap50"]):.2f}',f'{float(r["check_ap50"]):.2f}',r["long_gap"]+"/27",r["unbroken"]+"/12",
        f'{float(r["selection_artifact_interval_s"]):.1f}',f'{float(r["check_artifact_interval_s"]):.1f}'] for r in k],
      [1,1.55,1.55,1.9,1.9,2.05,2.05],y=1.72,height=4.93,sz=14)

P.save(output)
