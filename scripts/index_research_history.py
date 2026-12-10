"""Inventory pre-survey records, not a revalidation of all historical raw arrays."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parents[1]


def write(p, fields, rows):
    with p.open("x",newline="") as f:
        w=csv.writer(f); w.writerow(fields); w.writerows(rows)


def run(dest):
    docs=set(BASE.glob("*.md"))
    for folder in ["docs/research","paper","data/public"]:
        docs.update((BASE/folder).rglob("*.md"))
    docs.add(BASE/"paper/latex/TRC_manuscript.tex")
    records=[]
    for p in sorted(docs):
        if "pole_survey" in str(p).lower() or "build" in p.parts:
            continue
        data=p.read_bytes()
        heading=[l.strip() for l in data.decode().splitlines() if re.match(r"^(#{1,3} |\\(?:sub)*section\{)",l)]
        records.append((p.relative_to(BASE),len(data),hashlib.sha256(data).hexdigest()," | ".join(heading)))
    dest.mkdir(parents=True,exist_ok=False)
    write(dest/"documents.csv",["document","bytes","sha256","headings_in_order"],records)
    rows=[]
    for prefix,directory in [("workspace",BASE/"results"),("hdd",Path("/mnt/hdd/hj_ws_results"))]:
        for root in sorted(directory.iterdir()):
            if not root.is_dir() or "pole_survey" in root.name:
                continue
            m=root/"manifest.json"
            status="no root manifest"; sha=""
            if m.is_file():
                data=m.read_bytes(); sha=hashlib.sha256(data).hexdigest()
                obj=json.loads(data); status=obj.get("status","no status field") if isinstance(obj,dict) else "not an object"
            rows.append((prefix,root.name,root.is_symlink(),status,sha))
    write(dest/"result_roots.csv",["storage","entry","symlink","root_manifest_status","manifest_sha256"],rows)
    print(f"{len(records)} documents; {len(rows)} directory entries (including aliases, inputs and tools)")


if __name__=="__main__":
    run(Path(sys.argv[1]))
