"""Acquire the four protocol windows without requesting facility or coverage data."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

WINDOWS = {
    "cheongna_east": "126.6565,37.5280,126.6710,37.5406",
    "songdo": "126.6320,37.3850,126.6465,37.3976",
    "bupyeong": "126.7170,37.4850,126.7315,37.4976",
    "gyesan": "126.7200,37.5360,126.7345,37.5486",
}
BOUNDS_KEYS = ("minlon","minlat","maxlon","maxlat")


def acquire(out):
    out.mkdir(parents=True, exist_ok=False)
    records = {}
    for name, box in WINDOWS.items():
        url = "https://api.openstreetmap.org/api/0.6/map?bbox=" + box
        with urlopen(Request(url, headers={"User-Agent":"RSU-coverage-research/1.0"}), timeout=90) as f:
            data = f.read()
        b = ET.fromstring(data).find("bounds").attrib
        if tuple(map(float, box.split(","))) != tuple(float(b[k]) for k in BOUNDS_KEYS):
            raise ValueError("Unexpected bounds " + name)
        p = out / (name + ".osm.gz")
        p.write_bytes(gzip.compress(data, mtime=0))
        records[name] = {"bbox":box, "url":url, "sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
    (out/"sources.json").write_text(json.dumps(records, indent=2)+"\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    acquire(ap.parse_args().out)
