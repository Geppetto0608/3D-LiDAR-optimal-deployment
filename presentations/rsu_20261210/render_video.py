"""Encode the full, traffic-aligned RGB / verified PointPillars sequence for the talk."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0,str(Path(__file__).resolve().parent))
from render_detection import predictions, sha

W,H=1280,720
BG=(18,34,38)
LIGHT=(230,243,240)
MUTED=(160,185,182)
TP=(90,236,168)
FN=(255,191,82)
FP=(255,107,152)


def image(rgb,cloud,r,rings,fonts):
    canvas=Image.new("RGB",(W,H),BG)
    draw=ImageDraw.Draw(canvas)
    def txt(x,y,s,size=21,col=LIGHT):
        draw.text((x,y),s,font=fonts[size],fill=col)
    def project(x,y):
        return 625+(x+64)*4.8,74+(64-y)*4.8
    txt(25,12,"차량 검출  /  CARLA × PointPillars",30)
    txt(785,21,"Town10HD  ·  교차로 189  ·  LiDAR 7대  ·  10 Hz",21,MUTED)
    with Image.open(rgb) as camera:
        canvas.paste(camera.convert("RGB").resize((576,324),Image.Resampling.LANCZOS),(25,91))
    txt(25,431,"도로 영상   /   같은 주행·같은 시각",21)
    txt(25,490,f"검출  {r['tp']:02d}",30,TP)
    txt(208,490,f"놓침  {r['fn']:02d}",30,FN)
    txt(386,490,f"오검출  {r['fp']:02d}",30,FP)
    txt(25,566,f"평가 차량 {r['gt']}대   ·   입력 {r['points']:,}점",21,MUTED)
    txt(25,614,"숫자 표식은 정답 차량 ID (추적기 ID 아님)",17,MUTED)
    # Rasterize all points to one pixel per cell; height controls intensity.
    xy=np.rint(np.stack(((cloud[:,0]+64)*4.8,(64-cloud[:,1])*4.8),axis=1)).astype(int)
    layer=np.zeros((615,615),dtype="uint8")
    valid=((xy>=0)&(xy<615)).all(axis=1)
    bright=np.clip(65+cloud[:,2]*35,33,240).astype("uint8")
    np.maximum.at(layer,(xy[valid,1],xy[valid,0]),bright[valid])
    bitmap=np.maximum(layer[:,:,None],np.array([13,27,31],dtype=np.uint8))
    canvas.paste(Image.fromarray(bitmap),(625,74))
    for exterior,holes in rings:
        for ring in [exterior,*holes]:
            points=[project(x,y) for x,y in ring.vertices]
            draw.line(points+points[:1],fill=(85,119,118),width=1)
    def outline(box,col,width=2):
        x,y,_,l,w,_,a=box
        pts=[project(x+.5*(u*math.cos(a)-v*math.sin(a)),y+.5*(u*math.sin(a)+v*math.cos(a)))
             for u,v in [(l,w),(-l,w),(-l,-w),(l,-w),(l,w)]]
        draw.line(pts,fill=col,width=width)
    for gt in r["truth"]:
        if not gt["matched"]: outline(gt["box"],FN)
    for pred in r["predicted"]:
        outline(pred["box"],TP if pred["matched_gt_slot"] is not None else FP,3)
    for gt in r["truth"]:
        x,y=project(*gt["box"][:2])
        draw.text((x+5,y-12),str(gt["gt_slot"]),font=fonts[13],fill=LIGHT,
                  stroke_width=1,stroke_fill=BG)
    t=r["tick"]
    txt(625,48,"융합 점군   /   위에서 본 차량 3D 상자",17,MUTED)
    txt(25,669,f"{t/10:04.1f} s   /   20.0 s",21)
    draw.rectangle((230,682,593,686),fill=(56,80,82))
    draw.rectangle((230,682,230+363*(t+1)/200,686),fill=TP)
    return canvas


def render(g1,lib,rgb,out,ffmpeg):
    replay=json.loads((rgb/"replay.json").read_text())
    if out.exists() or replay["traffic_verified_frames"]!=200:
        raise ValueError("Require a new destination and 200 verified RGB frames")
    fp="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    fonts={n:ImageFont.truetype(fp,n,index=1) for n in (13,17,21,30)}
    counts=[]
    with TemporaryDirectory(dir=out.parent) as temp:
        tmp=Path(temp)
        cmd=[ffmpeg,"-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","1280x720","-r","10",
             "-i","-","-an","-c:v","libx264","-threads","2","-preset","fast","-crf","18","-pix_fmt","yuv420p",
             "-movflags","+faststart",str(tmp/"drive2_k7.mp4")]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
            try:
                for r,cloud,rings in predictions(g1,lib,list(range(200))):
                    assert r["tick"]==len(counts) and r["record_sha256"]==replay["record_sha256"]
                    img=image(rgb/f"{r['tick']:03d}.png",cloud,r,rings,fonts)
                    proc.stdin.write(img.tobytes())
                    if r["tick"]==100:img.save(tmp/"poster.jpg",quality=91)
                    counts.append({k:r[k] for k in ("tick","gt","tp","fn","fp","points")})
            finally:
                proc.stdin.close()
            if proc.wait()!=0 or len(counts)!=200:
                raise RuntimeError("Incomplete video")
        key=("gt_vehicle_frames","fused_hits","false_positives")
        expected=json.loads((lib/"results/check/k7.json").read_text())["drives"]["2"]
        assert [sum(row[x] for row in counts) for x in ("gt","tp","fp")]==[expected[x] for x in key]
        (tmp/"video.json").write_text(json.dumps(dict(**replay,duration_s=20,frames=200,k=r["k"],poses=r["poses"],
            checkpoint_sha256=r["checkpoint_sha256"],archive_hits_sha256=r["saved_hits_sha256"],
            mp4_sha256=sha(tmp/"drive2_k7.mp4"),score_threshold=.30,iou_3d=.50,counts=counts),indent=2)+"\n")
        out.mkdir()
        for p in tmp.iterdir():p.rename(out/p.name)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("g1","library","rgb","out"):p.add_argument(arg,type=Path)
    p.add_argument("--ffmpeg",default="ffmpeg")
    a=p.parse_args()
    render(a.g1,a.library,a.rgb,a.out,a.ffmpeg)
