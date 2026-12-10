"""Collect arm-blind public Roadview references; local screenshots only, no automated site approval."""
import argparse
import csv
import math
import re
from pathlib import Path
from urllib.parse import urlencode, parse_qsl, urlsplit

from playwright.sync_api import sync_playwright
from pyproj import Transformer


def collect(blind,out):
    with (blind/"sites.csv").open() as f:
        sites=list(csv.DictReader(f))
    out.mkdir(parents=True,exist_ok=False)
    project=Transformer.from_crs(4326,5181,always_xy=True)
    with sync_playwright() as api, (out/"references.csv").open("x",newline="") as f:
        b=api.chromium.launch()
        page=b.new_page(viewport={"width":1250,"height":800},locale="ko-KR")
        w=csv.DictWriter(f,fieldnames=("facility_id","date_label","pano_distance_m","url","error"))
        w.writeheader()
        for site in sites:
            lon,lat=map(float,(site["lon"],site["lat"]))
            row={"facility_id":site["facility_id"]}
            try:
                page.goto(f"https://map.kakao.com/link/roadview/{lat},{lon}",wait_until="domcontentloaded",timeout=30000)
                page.wait_for_url(re.compile(r".*panoid=\d+.*"),timeout=10000)
                params=dict(parse_qsl(urlsplit(page.url).query))
                x,y=project.transform(lon,lat)
                dx,dy=x-float(params["urlX"])/2.5,y-float(params["urlY"])/2.5
                params.update(pan=f"{math.degrees(math.atan2(dx,dy))%360:.1f}",tilt="7",zoom="0")
                url="https://map.kakao.com/?"+urlencode(params)
                page.goto(url,wait_until="domcontentloaded",timeout=30000)
                ready=r"/선택내용\s*:\s*(\d{4}년\s*\d{1,2}월)/.test(document.body.innerText)"
                page.wait_for_function(ready,timeout=12000)
                page.wait_for_timeout(1250)
                month=re.search(r"선택내용\s*:\s*(\d{4}년\s*\d{1,2}월)",page.locator("body").inner_text())[1]
                row.update(date_label=month,pano_distance_m=round(math.hypot(dx,dy),1),url=url)
                page.screenshot(path=out/(site["facility_id"]+".png"))
            except Exception as exc:
                row["error"]=str(exc)[:250]
            w.writerow(row);f.flush()
        b.close()


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("blind",type=Path);ap.add_argument("out",type=Path)
    a=ap.parse_args();collect(a.blind,a.out)
