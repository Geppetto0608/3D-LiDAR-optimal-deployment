"""Read a completed campaign only. Print matched effects, never best-of-seeds."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def report(root):
    manifest=json.loads((root/'manifest.json').read_text())
    if manifest['status']!='complete':
        raise ValueError('Campaign incomplete; no interim analysis')
    verified=json.loads((root/'validation.json').read_text())
    if verified['status']!='passed' or verified['rows']!=256:
        raise ValueError('Independent validation incomplete')
    rows=pd.read_csv(root/'trials.csv')
    key=['regime','K','profile']
    ids=key+['method','seed','q']
    if len(rows)!=256 or rows.duplicated(ids).any():
        raise ValueError('Missing or duplicate trial rows')
    full=rows.query("method=='full'").set_index(key)
    out=[]
    for vals,group in rows.query("method!='full'").groupby(key+['q']):
        base=full.loc[vals[:3]]
        lib,=group.query("method=='library'").itertuples()
        geo,=group.query("method=='geometry'").itertuples()
        rand=group.query("method=='random'").sort_values('seed')
        if rand.seed.tolist()!=[0,1,2] or len(group)!=5:
            raise ValueError('Incomplete comparison arms')
        out.append(dict(zip(key+['q'],vals),library_feasible=int(lib.feasible),geometry_feasible=int(geo.feasible),
            full_feasible=int(base.feasible),random_feasible=int(rand.feasible.sum()),
            library_pct=lib.road_pct if lib.feasible else np.nan,
            full_pct=base.road_pct if base.feasible else np.nan,
            library_minus_geometry=lib.road_pct-geo.road_pct if lib.feasible and geo.feasible else np.nan,
            library_minus_full=lib.road_pct-base.road_pct if lib.feasible and base.feasible else np.nan,
            library_minus_random=lib.road_pct-rand.road_pct.mean() if lib.feasible and rand.feasible.all() else np.nan))
    df=pd.DataFrame(out)
    if len(df)!=48 or len(full)!=16:
        raise ValueError('Unbalanced design')
    print('Full reference feasible:',int(full.feasible.sum()),'/ 16 conditions')
    print('By Q; feasibility denominators 16/16/48; only jointly feasible quality contrasts:')
    for q,grp in df.groupby('q'):
        print(q,grp[['library_feasible','geometry_feasible','random_feasible']].sum().to_dict())
        print(grp[['library_minus_geometry','library_minus_random','library_minus_full']].agg(['count','mean']).round(3))
    print('Largest shortlist by mounting regime/profile: paired coverage only (NA = no common feasible comparison)')
    print(df[df.q==df.q.max()].round(3).to_string(index=False))
    print('Full-domain finite-pool service decisions (heuristic; no infeasibility certificates)')
    print(full[['q','feasible','critical_seen','critical_required','road_pct','relative_cost','sensors']].round(2))
    return df


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    report(p.parse_args().root)
