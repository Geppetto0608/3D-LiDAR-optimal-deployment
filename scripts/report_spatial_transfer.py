"""Read only a completed, validated spatial run; report fixed contrasts, including misses."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean, median


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(path, rows):
    with path.open("x", newline="") as f:
        out=csv.DictWriter(f,fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)


GROUPS={"geometry":["geometry"], "random":[f"random_{s}" for s in range(3)],
        "same_pole":[f"same_pole_{s}" for s in range(3)], "full_batch":["full_batch"]}


def plot(out, rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    windows=list(dict.fromkeys(r["window"] for r in rows))
    families=[("lib_union","Transfer","#087e73"),("geometry","Geometry","#5273ad"),
              ("random","Random","#777777"),("same_pole","Same poles","#ba682e"),
              ("full_batch","Full","#202a33")]
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),sharey=True,layout="constrained")
    for ax,(stage,title) in zip(axes,(("cold","New map: 30% crossing floor"),("warm","Revised service: 60% floor"))):
        for j,w in enumerate(windows):
            for i,(group,_,color) in enumerate(families):
                members=[r for r in rows if r["window"]==w and (r["arm"]==group or r["arm"].startswith(group+"_"))]
                for s,r in enumerate(members):
                    xx=j+(i-2)*.145+(s-(len(members)-1)/2)*.033
                    value=r["road_pct" if stage=="cold" else "warm_road_pct"]
                    ax.scatter(xx,value,marker="o" if r[stage+"_ok"] else "x",color=color,s=24,zorder=3)
        ax.set_title(title)
        ax.set_xticks(range(len(windows)),[w.replace("_"," ").title() for w in windows],rotation=18)
        ax.set_xlim(-.52,len(windows)-.48)
        ax.grid(axis="y",alpha=.25)
    axes[0].set_ylabel("Road samples observed (%)")
    handles=[Line2D([],[],ls="none",marker="o",color=c,label=label) for _,label,c in families]
    handles.append(Line2D([],[],ls="none",marker="x",color="black",label="Missed floor"))
    fig.legend(handles=handles,loc="outside lower center",ncol=6,frameon=False)
    fig.savefig(out/"spatial_outcomes.png",dpi=160)
    plt.close(fig)


def paired(lib, controls):
    if not lib["feasible"] or not all(x["feasible"] for x in controls):
        return None
    return lib["road_pct"]-mean(x["road_pct"] for x in controls)


def first_quality(row, reference):
    if not reference["feasible"]:
        return None
    return next((t["sec"] for t in row["trace"] if t["plan"]["metrics"]["feasible"] and
                 100*t["plan"]["metrics"]["road_seen"] >= 95*reference["road_seen"]), None)


def evidence_table(out, st, arms, pairs):
    index={(r["window"],r["arm"]):r for r in arms}
    contrast={(r["window"],r["stage"],r["control"]):r["library_minus_control_pp"] for r in pairs}
    def fmt(x, digits=2):
        return "NA" if x is None else f"{x:.{digits}f}"
    text=["# Spatial replication: per-window evidence", "",
          "At most 32 sensors, cost index at most 43.2, one sensor per pole and 4 m spacing. "
          "Cold and revised service require 30% and 60% of crossing points respectively. "
          "Coverage denotes the percentage of road samples observed, not detection.", "",
          "| Window | Poses | Road / crossings | Transferred / 256 | Library cold feasible | "
          "Library road % | vs geometry (pp) | vs random (pp) | vs same poles (pp) | vs full batch (pp) |",
          "|---|---:|---:|---:|---|---:|---:|---:|---:|---:|"]
    windows=list(dict.fromkeys(r["window"] for r in arms))
    for w in windows:
        r=index[w,"lib_union"]
        diffs=" | ".join(fmt(contrast[w,"cold",g]) for g in GROUPS)
        text.append(f"| {w} | {r['eligible_poses']} | {r['road_samples']} / {r['crossings']} | "
                    f"{r['source_or_matched_q']} | {r['cold_ok']} | {fmt(r['road_pct'])} | {diffs} |")
    text+=["","Differences require jointly feasible returns from the library and all control seeds. "
           "Control seeds are averaged, not selected. NA is not a zero gain.","",
           "| Window | Library/full LOS segments | Return seconds: library / batch full | "
           "First feasible: library / progressive full | First 95%-of-full: library / progressive full |",
           "|---|---:|---:|---:|---:|"]
    for w in windows:
        l,b,p=[index[w,s] for s in ("lib_union","full_batch","full_progressive")]
        text.append(f"| {w} | {l['segments']} / {b['segments']} | {fmt(l['cold_return_s'])} / "
                    f"{fmt(b['cold_return_s'])} | {fmt(l['first_feasible_s'])} / {fmt(p['first_feasible_s'])} | "
                    f"{fmt(l['first_95full_s'])} / {fmt(p['first_95full_s'])} |")
    text+=["","Times are within-window medians of two serial repetitions. NA: not attained, or no "
           "feasible batched-full reference. Full is a heuristic, not an optimality certificate.","",
           "| Window | Crossings required (60%) | Original library plan already sufficient? | "
           "Revised crossings: library / full | Feasible random seeds / 3 | Feasible same-pole seeds / 3 |",
           "|---|---:|---|---:|---:|---:|"]
    for w in windows:
        l,b=[index[w,s] for s in ("lib_union","full_batch")]
        success=[sum(index[w,n]["warm_ok"] for n in GROUPS[g]) for g in ("random","same_pole")]
        text.append(f"| {w} | {(60*l['crossings']+99)//100} | {l['old_met_revision']} | "
                    f"{l['warm_crossings']} / {b['warm_crossings']} | {success[0]} | {success[1]} |")
    missing=[w for w,r in st["maps"].items() if r["status"]=="unsupported"]
    text+=["","Missing windows (no replacement): "+(", ".join(missing) or "none")+". "
           "Service revision changes only the crossing floor; no new visibility is needed by any arm. "
           "The site inventory and projected extruded buildings are proxies, not field verification."]
    (out/"tables.md").write_text("\n".join(text)+"\n")


def summarize(root,out):
    st = read(root/"manifest.json")
    if st["status"]!="complete":
        raise ValueError("Spatial study not complete")
    arms, pairs, contrasts=[],[],[]
    for name,info in st["maps"].items():
        if info["status"]=="unsupported":
            continue
        if info["status"]!="validated":
            raise ValueError("Unvalidated window "+name)
        fold=root/name
        for p,h in info["artifacts"].items():
            if digest(fold/p)!=h:
                raise ValueError("Changed artifact: "+p)
        lookup={}
        jobs=[(a,r) for n,a,r in st["jobs"] if n==name]
        for arm in sorted({a for a,_ in jobs}):
            rr=[read(fold/f"{arm}-{r}.json") for r in (0,1)]
            if any(rr[0][k]!=rr[1][k] for k in ("cold","warm","order")):
                raise ValueError("Unstable repeats")
            r=rr[0]
            ref=read(fold/"full_batch-0.json")["cold"]["metrics"]
            ts=[first_quality(row,ref) for row in rr]
            def mt(key):
                vv=[row[key] for row in rr]
                return None if None in vv else median(vv)
            row=dict(window=name,arm=arm,road_samples=info["road"],crossings=info["crossings"],
                eligible_poses=info["poses"],q=r["q"],queried_poles=r["facilities_queried"],
                source_or_matched_q=r["transferred"],xyz=r["xyz"],segments=r["segments"],
                cold_ok=r["cold"]["metrics"]["feasible"],road_pct=r["cold"]["metrics"]["road_pct"],
                cold_crossings=r["cold"]["metrics"]["critical_seen"],sensors=r["cold"]["metrics"]["sensors"],
                cost=r["cold"]["metrics"]["relative_cost"],double_pct=r["cold"]["metrics"]["road_double_pct"],
                prep_s=mt("preparation_sec"),proposal_s=mt("proposal_sec"),visibility_s=mt("query_sec"),
                select_s=mt("select_sec"),cold_return_s=mt("cold_sec"),first_feasible_s=mt("first_feasible_sec"),
                first_95full_s=None if None in ts else median(ts),warm_ok=r["warm"]["metrics"]["feasible"],
                warm_road_pct=r["warm"]["metrics"]["road_pct"],warm_crossings=r["warm"]["metrics"]["critical_seen"],
                old_met_revision=r["old_plan_met_new_floor"],same_ids=r["cold"]["ids"]==r["warm"]["ids"],
                warm_return_s=mt("warm_sec"),warm_extra_segments=r["warm_extra_segments"])
            arms.append(row)
            lookup[arm]=r
        for stage in ("cold","warm"):
            lib=lookup["lib_union"][stage]["metrics"]
            for group,names in GROUPS.items():
                controls=[lookup[s][stage]["metrics"] for s in names]
                pairs.append(dict(window=name,stage=stage,control=group,lib_ok=lib["feasible"],
                    control_ok=sum(m["feasible"] for m in controls),n_seeds=len(names),
                    library_minus_control_pp=paired(lib,controls)))
    for stage in ("cold","warm"):
        for group in GROUPS:
            d=[r["library_minus_control_pp"] for r in pairs if r["stage"]==stage and r["control"]==group]
            eligible=[v for v in d if v is not None]
            contrasts.append(dict(stage=stage,control=group,n_maps=len(d),joint_maps=len(eligible),
                positive=sum(x>0 for x in eligible),negative=sum(x<0 for x in eligible),
                tied=sum(x==0 for x in eligible),mean_library_minus_control_pp=mean(eligible) if eligible else None))
    out.mkdir(parents=True,exist_ok=False)
    for file,rows in (("arms",arms),("pairs",pairs),("contrasts",contrasts)):
        write(out/(file+".csv"),rows)
    evidence_table(out,st,arms,pairs)
    plot(out,arms)
    (out/"provenance.json").write_text(json.dumps(dict(run_manifest_sha256=digest(root/"manifest.json"),
        script_sha256=digest(Path(__file__)),tables={p.name:digest(p) for p in sorted(out.glob("*.csv"))}),
        indent=2)+"\n")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path); ap.add_argument("out",type=Path)
    a=ap.parse_args()
    summarize(a.root,a.out)
