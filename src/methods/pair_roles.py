"""Directional co-visibility descriptors from precomputed source-only masks."""
from itertools import combinations

import numpy as np

AXES = {"east": (1,0), "west": (-1,0), "south": (0,-1), "north": (0,1)}
FIELDS = ("a_only","b_only","both","directional")


def station_bin(s):
    s=np.asarray(s)
    return np.where((s>=5)&(s<=30),np.minimum(4,np.floor((s-5)/5).astype(int)),-1)


def source_cells(targets, center, cross):
    branches=list(AXES)[:4 if cross else 3]
    axes=np.array([AXES[b] for b in branches])
    delta=targets[:,:2]-center
    along=np.maximum(0.,delta@axes.T)
    dist=np.linalg.norm(delta[:,None,:]-along[:,:,None]*axes,axis=2)
    arm=np.argmin(dist,axis=1)
    ii=np.arange(len(arm))
    bins=station_bin(along[ii,arm])
    valid=(np.abs(targets[:,2]-1.5)<1e-6)&(dist[ii,arm]<=5)&(bins>=0)
    return np.where(valid,5*arm+bins,-1),branches


def descriptor(poses,targets,cells,ncells,a,b,ma,mb):
    def count(flag):
        valid=flag & (cells>=0)
        return np.bincount(cells[valid],minlength=ncells).tolist()
    overlap=ma&mb
    u,v=(poses[i,:2]-targets[:,:2] for i in (a,b))
    norm=np.linalg.norm(u,axis=1)*np.linalg.norm(v,axis=1)
    dot=(u*v).sum(axis=1)
    directed=overlap&(norm>1e-10)&(dot<=.5*norm+1e-10)
    delta=np.abs(np.degrees(np.arctan2(u[:,0]*v[:,1]-u[:,1]*v[:,0],dot)))
    reference=overlap&(norm>1e-10)&(delta>=60.-1e-9)
    if not np.array_equal(directed[cells>=0],reference[cells>=0]):
        raise ValueError("Directional angle cross-check failed")
    return dict(zip(FIELDS,[count(ma&~mb),count(mb&~ma),count(overlap),count(directed)]))


def extract(archive, desc, layouts):
    with np.load(archive,allow_pickle=False) as src:
        poses=src["poses"]; targets=src["targets"].astype(float); critical=src["critical"]
        ids=sorted({i for row in layouts for i in row["ids"]})
        masks=np.unpackbits(src["packed_masks"][ids],axis=1,count=len(targets)).astype(bool)
    lookup=dict(zip(ids,masks))
    for l in layouts:
        density=sum(lookup[i].astype(int) for i in l["ids"])
        if (abs(100*(density>0).mean()-l["coverage"])>1e-7 or
                abs(100*(density[critical]>=2).mean()-l["overlap"])>1e-7):
            raise ValueError("Source visibility disagrees with frozen layout metrics")
    center=np.asarray(desc["center_fraction"])*desc["size_m"]
    cells,branches=source_cells(targets,center,desc["topology"]=="CROSS")
    n=5*len(branches)
    pairs=sorted({tuple(sorted(p)) for row in layouts for p in combinations(row["ids"],2)})
    return dict(branches=branches,denominator=np.bincount(cells[cells>=0],minlength=n).tolist(),
                layouts=[dict(profile=l["profile"],ids=l["ids"]) for l in layouts],
                pairs={f"{a}:{b}":descriptor(poses,targets,cells,n,a,b,lookup[a],lookup[b])
                       for a,b in pairs})


def estimate(book,source_ids,branch,counts):
    a,b=sorted(source_ids)
    key=f"{a}:{b}"
    k=5*book["branches"].index(branch)
    totals=book["denominator"][k:k+5]
    hits=book["pairs"][key]["directional"][k:k+5]
    value=sum(c*h/n if n else c for c,h,n in zip(counts,hits,totals,strict=True))
    return value,dict(source_pair=[a,b],branch=branch,target_counts=counts,source_hits=hits,
                      source_denominator=totals,empty_bin_fallback=[i for i,n in enumerate(totals) if not n])
