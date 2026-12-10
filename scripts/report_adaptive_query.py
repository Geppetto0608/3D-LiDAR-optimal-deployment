"""Export small verified tables and a figure from a completed adaptive comparison."""
import argparse
import json
from pathlib import Path
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def report(root, out):
    meta = json.loads((root/"manifest.json").read_text())
    if meta["status"] != "complete" or meta["validation"]["status"] != "passed":
        raise ValueError("Incomplete or unvalidated run")
    out.mkdir(parents=True, exist_ok=False)
    pairs = pd.read_csv(root/"pairs.csv")
    curves = pd.read_csv(root/"curves.csv")
    display = [32,64,128,256,512]
    curves = curves[curves.q.isin(display)]
    grouped = curves.groupby(["role","window","crossing_floor","arm","q"], as_index=False)
    summary = grouped.agg(feasible=("feasible","first"),road_pct=("road_pct","first"),
                          crossings=("critical_seen","first"),required=("critical_required","first"),
                          cost=("relative_cost","first"),sensors=("sensors","first"),
                          median_online_sec=("online_sec","median"),rays=("segments","first"))
    summary.to_csv(out/"checkpoints.csv",index=False,float_format="%.6f")
    pairs.to_csv(out/"pairs.csv",index=False,na_rep="")
    shutil.copyfile(root/"first_hits.csv",out/"first_hits.csv")
    sources = {k:meta[k] for k in ("started","finished","inputs","layouts","code","maps","validation")}
    (out/"provenance.json").write_text(json.dumps(sources,indent=2)+"\n")
    plt.rcParams["pdf.fonttype"]=42
    fig, axes = plt.subplots(2,2,figsize=(8.2,5.7),sharex=True,layout="constrained")
    population = []
    for col, floor in enumerate((30,60)):
        sub = summary[(summary.role=="evaluation") & (summary.crossing_floor==floor)]
        paired = sub.pivot(index=["window","q"],columns="arm",values="feasible").all(axis=1)
        joint = sub.merge(paired.rename("joint").reset_index())
        for arm,color in (("library","#007965"),("geometry","#9d4520")):
            block = joint[joint.arm==arm]
            cnt = block.groupby("q").feasible.sum().reindex(display)
            val = block[block.joint].groupby("q").road_pct.mean().reindex(display)
            for q in display:
                row=block[block.q==q]
                population.append(dict(crossing_floor=floor,q=q,arm=arm,windows=len(row),
                                       feasible=int(cnt[q]),jointly_feasible=int(row.joint.sum()),
                                       joint_mean_road_pct=val[q],
                                       median_window_online_sec=row.median_online_sec.median()))
            for ax,series in ((axes[0,col],cnt),(axes[1,col],val)):
                ax.plot(range(len(display)),series,marker="o",color=color,label=arm.capitalize())
                ax.grid(axis="y",alpha=.22)
        axes[0,col].set_title(f"Crossing floor: {floor}%")
        axes[0,col].set_yticks(range(sub.window.nunique()+1))
        axes[1,col].set_xlabel("Distinct pose queries")
        axes[1,col].set_xticks(range(len(display)),display)
    axes[0,0].set_ylabel("Feasible windows (count)")
    axes[1,0].set_ylabel("Road coverage (%)\nJointly feasible windows only")
    axes[0,0].legend()
    fig.savefig(out/"quality_queries.pdf")
    plt.close(fig)
    pd.DataFrame(population).to_csv(out/"curve_summary.csv",index=False,float_format="%.6f")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("out",type=Path,help="new directory")
    args = parser.parse_args()
    report(args.root,args.out)
