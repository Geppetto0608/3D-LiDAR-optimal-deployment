"""Acquire fixed test OSM geometry; never replace an unsupported window."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

WINDOWS = {
    "dongchun": "126.6610,37.3970,126.6700,37.4070",
    "simgok": "126.6680,37.5415,126.6825,37.5541",
    "ganseok": "126.6930,37.4660,126.7075,37.4786",
    "samsan": "126.7350,37.4990,126.7495,37.5116",
}


def acquire(out):
    out.mkdir(parents=True, exist_ok=False)
    records = {}
    for name, box in WINDOWS.items():
        url = "https://api.openstreetmap.org/api/0.6/map?bbox=" + box
        with urlopen(Request(url, headers={"User-Agent": "RSU-placement-research/1.0"}), timeout=30) as stream:
            raw = stream.read()
        bounds = ET.fromstring(raw).find("bounds").attrib
        if tuple(float(bounds[k]) for k in ("minlon","minlat","maxlon","maxlat")) != tuple(map(float,box.split(","))):
            raise ValueError(f"Unexpected bounds: {name}")
        data = gzip.compress(raw, mtime=0)
        (out / (name + ".osm.gz")).write_bytes(data)
        records[name] = dict(url=url, bbox=box, sha256=hashlib.sha256(data).hexdigest())
    (out / "sources.json").write_text(json.dumps(records, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if args.execute:
        acquire(args.out)
    else:
        print(WINDOWS)
