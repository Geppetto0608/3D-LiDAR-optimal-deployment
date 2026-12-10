"""Fetch only OSM geometry for the fixed pair-role test windows."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

WINDOWS = {
    "nonhyeon":"126.7190,37.3920,126.7335,37.4046",
    "gajeong":"126.6670,37.5115,126.6815,37.5241",
    "unseo":"126.4830,37.4870,126.4975,37.4996",
    "mansu":"126.7315,37.4470,126.7460,37.4596",
}


def acquire(out):
    out.mkdir(parents=True,exist_ok=False)
    records={}
    for name,box in WINDOWS.items():
        url="https://api.openstreetmap.org/api/0.6/map?bbox="+box
        with urlopen(Request(url,headers={"User-Agent":"RSU-placement-research/1.0"}),timeout=90) as f:
            raw=f.read()
        bounds=ET.fromstring(raw).find("bounds").attrib
        if tuple(float(bounds[k]) for k in ("minlon","minlat","maxlon","maxlat"))!=tuple(map(float,box.split(","))):
            raise ValueError("Unexpected bounds: "+name)
        data=gzip.compress(raw,mtime=0)
        (out/(name+".osm.gz")).write_bytes(data)
        records[name]=dict(bbox=box,url=url,sha256=hashlib.sha256(data).hexdigest())
    (out/"sources.json").write_text(json.dumps(records,indent=2)+"\n")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    acquire(ap.parse_args().out)
