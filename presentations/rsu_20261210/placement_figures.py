"""Render the talk's measured placement maps; --extract only reads archived results."""
import argparse
import csv
import gzip
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Polygon, Rectangle
import numpy as np
from pyproj import Transformer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIG = HERE / "figures"
OSM = ROOT / "data/public/yeongjong_20261202"
INPUT = FIG / "placement_evidence.json"
TEAL, INK, COPPER, SLATE = "#007477", "#163b40", "#ad4721", "#65777c"
ROAD, WALK, LAND = "#cfdddf", "#edf1ef", "#fafbf9"
plt.rcParams.update({"font.family": "Noto Sans CJK JP", "font.size": 12, "pdf.fonttype": 42,
                     "axes.titleweight": "bold", "text.color": INK, "axes.titlecolor": INK})


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def extract(archive):
    sys.path.insert(0, str(ROOT))
    from src.environment import ConnectedCorridorGeometry

    hashes = {}
    def pin(path):
        key = str(path.relative_to(archive) if path.is_relative_to(archive) else path.relative_to(ROOT))
        hashes[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        return path

    lib = ROOT / "results/prototype_library_shapes_20261008"
    family = next(f for f in read(pin(lib / "suite.json"))["families"] if f["sources"][0]["id"] == 410003)
    target = lib / "transfers/s420004/k4"
    report = read(pin(target / "report.json"))
    match = report["matching"]
    a = []
    for i, scenario in enumerate([*family["sources"], report["scenario"]]):
        if i < 2:
            d = lib / f"library/s{scenario['id']}/k4"
            p = np.load(pin(d / "poses.npy"))
            if i == 1:
                p = p[match["correspondence"]["high_indices"]]
            metric = read(pin(d / "result.json"))
        else:
            metric = report["placements"]["interpolation"]
            p = np.load(pin(target / metric["positions_npy"]))
        assert p.shape == (4, 5)
        a.append(dict(id=scenario["id"], width=scenario["road_width"], center=scenario["geometry"],
                      poses=p.tolist(), coverage=metric["coverage_pct"]))

    b = []
    for deg in (0, 45):
        base = archive / f"trc_factorial_development_20261202_r1/library/b_l80_w12_t{deg}"
        j = read(pin(base / "layouts.json"))
        entry = next(x for x in j["profiles"]["union"]["frontier"] if x["budget_k"] == 3)
        desc = j["descriptor"]
        geo = ConnectedCorridorGeometry(length_m=desc["length_m"], road_width_m=desc["width_m"],
                                       turn_deg=desc["turn_deg"], bend_length_m=48., mesh_step_m=1.)
        p = geo.poses(np.asarray(j["canonical"]))
        s = np.linspace(0., geo.length_m, 161)
        def edge(offset):
            return geo.points(np.c_[s, np.full_like(s, offset), np.zeros_like(s)])[:, :2].round(4).tolist()
        b.append(dict(name=desc["name"], turn=deg, selected=p[entry["selected_ids"]].round(4).tolist(),
                      mounts=np.unique(p[:, :2].round(4), axis=0).tolist(), left=edge(6.), right=edge(-6.),
                      coverage=entry["metrics"]["coverage_pct"]))

    cpath = archive / "trc_carla_coverage_k10_20261210"
    definitions = read(pin(cpath / "layouts.json"))
    assert definitions["frames"] == [0, 50, 100, 150, 199] and definitions["majority"] == 3
    table = rows(pin(HERE / "tables/junction_189_poses.csv"))
    car = {}
    with np.load(pin(cpath / "coverage.npz")) as m:
        xy, hits = m["xy"], m["hits"]
        assert hits.shape == (len(table), len(xy)) == (1080, 3285)
        for k in (7, 9):
            sel = [int(r["pose"]) for r in table if int(r[f"k{k}"])]
            assert len(sel) == k
            count = (hits[sel] >= 3).sum(axis=0)
            car[k] = dict(ids=sel, counts=count.tolist())
    sdir=archive / "trc_pole_survey_20261206_v1"
    lock=read(pin(sdir/"arm_key.json"))
    result=read(pin(sdir/"assessment/result.json"))
    survey=dict(lists=lock["lists"], sites={r["facility_id"]:[float(r["lon"]),float(r["lat"])]
               for r in rows(pin(sdir/"blind/sites.csv"))}, pair=lock["pair"], arms={})
    assert set(survey["sites"])==set().union(*map(set,lock["lists"].values())) and len(survey["sites"])==14
    for name,ids in lock["lists"].items():
        arm=result["modeled"][name]
        assert len(ids)==8 and len(arm["facility_ids"])==2 and set(arm["facility_ids"])<=set(ids)
        survey["arms"][name]={k:arm[k] for k in ("facility_ids","crossings_seen","approach_samples_seen","feasible")}
    INPUT.write_text(json.dumps(dict(cross=a, corridor=b, cells=xy.tolist(), deployments=car, survey=survey,
                                     sha256=hashes), separators=(",", ":")) + "\n")


def canvas(n, widths=None):
    f, axes = plt.subplots(1, n, figsize=(12, 4.28), gridspec_kw={"width_ratios": widths or [1]*n})
    f.subplots_adjust(.02, .15, .98, .88, wspace=.10)
    for ax in axes:
        ax.set_aspect("equal")
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_facecolor(LAND)
        for sp in ax.spines.values():
            sp.set_color("#c9d6d5")
    return f, axes


def key(text, marker, color, hollow=False):
    return Line2D([], [], ls="", marker=marker, mec=color, mfc="none" if hollow else color, ms=8, label=text)


def finish(f, name, handles):
    osm=name in ("yeongjong_osm","survey_shortlists")
    f.legend(handles=handles, loc="lower center", ncol=len(handles), frameon=False, fontsize=11,
             handletextpad=.45, columnspacing=1.5, bbox_to_anchor=(.5,.033 if osm else 0))
    if osm:
        f.text(.5,.007,"© OpenStreetMap contributors · openstreetmap.org/copyright  |  시설물: 인천광역시 도로시설물 3차원 POI (2022)",
               ha="center", fontsize=8, color=SLATE)
    f.savefig(FIG / (name+".png"), dpi=180, facecolor="white")
    f.savefig(FIG / (name+".pdf"), facecolor="white", metadata={"CreationDate": None})
    plt.close(f)


def arrows(ax, poses, col, length, flip=1):
    p = np.asarray(poses); theta = np.deg2rad(p[:, 3])
    ax.quiver(p[:, 0], flip*p[:, 1], length*np.cos(theta), flip*length*np.sin(theta),
              angles="xy", scale_units="xy", scale=1, color=col, width=.008, zorder=6)
    ax.scatter(p[:, 0], flip*p[:, 1], s=54, c=col, ec="white", lw=1.1, zorder=7)


def bar(ax, length):
    x0,x1=ax.get_xlim(); y0,y1=ax.get_ylim()
    x,y=x0+.05*(x1-x0),y0+.07*(y1-y0)
    ax.plot([x,x+length],[y,y], color=INK, lw=2.2, zorder=8)
    ax.annotate(f"{length} m",(x+length/2,y),xytext=(0,3),textcoords="offset points",
                ha="center",size=9,backgroundcolor="white",zorder=9)


def cross(j):
    f, axes = canvas(3)
    for idx,(ax,v) in enumerate(zip(axes,j["cross"])):
        x,y = v["center"]["junction_x_m"], v["center"]["junction_y_m"]
        for pad,color in ((5, WALK),(0,ROAD)):
            r=v["width"]/2+pad
            ax.add_patch(Rectangle((0,y-r),100,2*r,color=color))
            ax.add_patch(Rectangle((x-r,0),2*r,100,color=color))
        ax.axhline(y, color="white",ls="--",lw=1);ax.axvline(x,color="white",ls="--",lw=1)
        p = np.asarray(v["poses"])
        arrows(ax,p,COPPER if idx==2 else TEAL,7)
        ax.set(xlim=(0,100),ylim=(0,100))
        ax.set_title(f"{['좁은 원본','넓은 원본','새 도로 · 보간'][idx]}   /   폭 {v['width']:g} m",fontsize=13,pad=6)
        bar(ax,20)
    finish(f,"library_transfer",[key("라이브러리 저장 자세","o",TEAL),key("전이·투영한 자세","o",COPPER),
                                 Line2D([],[],color=INK,marker=">",label="화살표: yaw 방향")])


def corridor(j):
    f,axes=canvas(2)
    for ax,v in zip(axes,j["corridor"]):
        left,right = np.array(v["left"]),np.array(v["right"])
        ax.add_patch(Polygon(np.vstack((left,right[::-1])),facecolor=ROAD,ec="none"))
        ax.plot(*((left+right)/2).T,"--",color="white")
        mid=len(left)//2
        ax.plot(*np.array([left[mid],right[mid]]).T,ls=":",lw=2.5,color=SLATE)
        ax.scatter(*np.array(v["mounts"]).T,s=15,ec=SLATE,fc="white",zorder=3)
        arrows(ax,v["selected"],TEAL,6)
        ax.set(xlim=(-6,86),ylim=(-15,39))
        ax.set_title(f"연결각 {v['turn']}°   /   길이 80 m · 폭 12 m",fontsize=13)
        bar(ax,10)
    finish(f,"corridor_library",[key("가능한 설치 위치","o",SLATE,True),key("저장한 3대 배치","o",TEAL),
                                 Line2D([],[],color=SLATE,ls=":",label="두 구간의 경계")])


def osm_shapes():
    with gzip.open(OSM/"map.osm.gz") as stream:
        osm=ET.parse(stream).getroot()
    proj=Transformer.from_crs(4326,32652,always_xy=True)
    nodes={e.get("id"):proj.transform(float(e.get("lon")),float(e.get("lat"))) for e in osm.findall("node")}
    streets, buildings=[],[]
    for w in osm.findall("way"):
        tags={t.get("k"):t.get("v") for t in w.findall("tag")}
        if not ("highway" in tags or "building" in tags): continue
        pts=[nodes.get(n.get("ref")) for n in w.findall("nd")]
        if len(pts)<2 or any(pt is None for pt in pts):continue
        if "building" in tags and len(pts)>3 and pts[0]==pts[-1]:buildings.append(pts)
        if tags.get("highway") not in (None,"steps","footway","path","cycleway","pedestrian"):streets.append(pts)
    return proj, nodes, streets, buildings


def basemap(axes,streets,buildings,origin):
    for ax in axes:
        ax.add_collection(PolyCollection([np.array(w)-origin for w in buildings],facecolors="#dfe3da",edgecolors="none"))
        ax.add_collection(LineCollection([np.array(w)-origin for w in streets],colors="#98abad",linewidths=1.1))


def yeongjong():
    d=OSM/"decision_pilot_v1"
    dom=read(d/"domains.json"); site="11313"; v=dom[site]
    _,_,streets,buildings=osm_shapes()
    f,axes=canvas(2)
    origin=np.array(v["origin_utm"]); centers=np.array([e["origin_utm"] for e in dom.values()])-origin
    basemap(axes,streets,buildings,origin)
    ax,az=axes
    ax.set_title("영종하늘도시   /   평가 교차로 4곳",fontsize=13)
    ax.scatter(*centers.T,s=60,color=TEAL,ec="white",zorder=4)
    for sid,xy in zip(dom,centers):
        ax.annotate(sid,xy,xytext=(6,4),textcoords="offset points",fontsize=10,zorder=6)
    lo,hi=centers.min(0)-170,centers.max(0)+170
    ax.set(xlim=(lo[0],hi[0]),ylim=(lo[1],hi[1]))
    ax.add_patch(Rectangle((-68,-68),136,136,fill=False,ec=COPPER,lw=2))
    bar(ax,100)
    az.set_title("11313 확대   /   기존 가로등 중 2곳 선택",fontsize=13)
    ts=np.array(v["targets_local"]); n=v["nroad"]
    for arm in v["arms_local"]:
        az.plot(*np.array(arm).T,color=TEAL,lw=3,alpha=.75)
    az.scatter(*ts[n:,:2].T,c="#c29104",s=48,marker="s",ec="white",zorder=5)
    poles=np.array([a["xy"] for a in v["poles"][:v["existing_poses"]//8]])
    az.scatter(*poles.T,facecolors="white",edgecolors=SLATE,lw=1.4,s=38,zorder=5)
    r,=[r for r in rows(d/"decisions.csv") if r["site"]==site and r["new_limit"]=="0" and r["method"]=="library"]
    sel=json.loads(r["selected"]);assert r["feasible"]=="True" and len(sel)==2 and max(sel)<v["existing_poses"]
    poses=[[ *poles[i//8],4.,v["headings"][i%8],-10.] for i in sel]
    arrows(az,poses,COPPER,11)
    for i in sel:
        pt=poles[i//8]
        az.annotate(v["poles"][i//8]["id"],pt,xytext=(5,7 if pt[1]>0 else -12),
                    textcoords="offset points",size=9,color=COPPER,weight="bold",zorder=8)
    az.set(xlim=(-68,68),ylim=(-68,68));bar(az,20)
    finish(f,"yeongjong_osm",[Line2D([],[],color=TEAL,lw=3,label="평가 접근로"), key("횡단보도 표본","s","#c29104"),
                              key("가로등 후보","o",SLATE,True),key("선택 위치 (모의)","o",COPPER)])


def survey(j):
    data=j["survey"]
    proj,nodes,streets,buildings=osm_shapes()
    centers=np.array([nodes[s] for s in data["pair"]])
    origin=centers.mean(0);centers-=origin
    sites={s:np.array(proj.transform(*lonlat))-origin for s,lonlat in data["sites"].items()}
    all_sites=np.array(list(sites.values()))
    lo,hi=all_sites.min(0)-17,all_sites.max(0)+17
    f,axes=canvas(2)
    basemap(axes,streets,buildings,origin)
    for ax,name,title in zip(axes,("library","service_priority"),("라이브러리 목록","횡단보도·접근로 우선 목록")):
        ids=data["lists"][name];arm=data["arms"][name]
        ax.scatter(*centers.T,marker="x",c=INK,s=55,zorder=5)
        ax.scatter(*all_sites.T,s=34,edgecolors=SLATE,facecolors="white",zorder=4)
        ax.scatter(*np.array([sites[i] for i in ids]).T,s=46,color=TEAL,ec="white",lw=.7,zorder=6)
        ax.scatter(*np.array([sites[i] for i in arm["facility_ids"]]).T,s=88,marker="D",
                   color=COPPER,ec="white",lw=1.2,zorder=7)
        ax.set(xlim=(lo[0],hi[0]),ylim=(lo[1],hi[1]))
        ax.set_title(f"{title}   /   접근로 {arm['approach_samples_seen']}/140점",fontsize=13)
        bar(ax,20)
    finish(f,"survey_shortlists",[key("두 목록의 합집합 (14곳)","o",SLATE,True),key("조사 목록 (8곳)","o",TEAL),
                                  key("모의 배치 (2곳)","D",COPPER),key("평가 교차점","x",INK)])


def carla(j):
    f,axes=canvas(2)
    table=rows(HERE/"tables/junction_189_poses.csv")
    poles={int(r["site"]):(float(r["dx"]),-float(r["dy"])) for r in table}
    assert len(poles)==54
    xy=np.array(j["cells"])
    inks=["#c4cbcd","#97cbbf","#167e7b"]
    for ax,k in zip(axes,(7,9)):
        cfg=j["deployments"][str(k)]
        count=np.array(cfg["counts"]); assert len(count)==len(xy) and count.max()<=k
        grid=np.full((96,96),np.nan)
        ix,iy=(xy+48).astype(int).T
        assert np.allclose(xy, np.stack((ix,iy),axis=1)-47.5)
        grid[iy,ix]=np.minimum(count,2)
        ax.imshow(grid,extent=(-48,48,-48,48),origin="lower",cmap=ListedColormap(inks),
                  vmin=0,vmax=2,interpolation="nearest")
        ax.scatter(*np.array(list(poles.values())).T,s=16,facecolors="white",edgecolors=SLATE,lw=.8)
        chosen=[[float(table[i][key]) for key in ("dx","dy","z","yaw","pitch")] for i in cfg["ids"]]
        arrows(ax,chosen,COPPER,8,flip=-1)
        assert len(set(int(table[i]["site"]) for i in cfg["ids"]))==k
        ax.set(xlim=(-60,60),ylim=(-60,60))
        ax.set_title(f"{k}대 · {'사전 선택' if k==7 else '사후 비교'}   /   중첩 셀 {100*np.mean(count>=2):.1f}%",fontsize=13)
        bar(ax,20)
    finish(f,"carla_placement",[Patch(color=c,label=t) for c,t in zip(inks,("미관측 셀","1대 관측","2대 이상 관측"))]+
           [key("후보 지주","o",SLATE,True), key("선택 위치","o",COPPER)])


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract",type=Path,metavar="ARCHIVE")
    a=parser.parse_args();FIG.mkdir(exist_ok=True)
    if a.extract:extract(a.extract.resolve())
    data=read(INPUT)
    cross(data);corridor(data);yeongjong();survey(data);carla(data)
