"""Read completed paired-district outputs; optionally replay field-of-view and conditional civil work."""
import argparse
import hashlib
import json
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
import trc_district_study as study


def read(p):
    return json.loads(p.read_bytes())


def replay(g,domain,rows):
    g.targets=np.asarray(domain['targets'])
    scene=study.net.independent(g)
    masks={}
    for p in {i for r in rows for i in r['chosen'] or []}:
        masks[p]=scene.mask(np.asarray(domain['poses'][str(p)]))
    for r in rows:
        ids=r['chosen']
        if ids is None:
            assert r['metrics'] is None
            continue
        m=r['metrics']; sites=[i//20 for i in ids]
        unique=[domain['sites'][str(i)] for i in sorted(set(sites))]
        hs=Counter(s['hub'] for s in unique)
        edges={(a,b):d for s in unique for a,b,d in s['edges']}
        charge=sum(10 if s['kind']=='가로등' else 12 for s in unique)
        cost=charge+6*len(hs)+.02*sum(s['connection_m'] for s in unique)+.1*sum(edges.values())
        assert np.isclose(cost,m['cost']) and np.isclose(sum(edges.values()),m['shared_works_m'])
        assert len(hs)==m['hubs'] and len(ids)==m['sensors']
        ok=len(sites)==len(unique) and max(hs.values(),default=0)<=4
        ok &= all(np.linalg.norm(np.subtract(s['xy'],t['xy']))>=4-1e-8 for s,t in combinations(unique,2))
        covered=np.any([masks[i] for i in ids],axis=0) if ids else np.zeros(len(g.targets),bool)
        for j,(tag,group,step) in enumerate(zip(domain['labels'],domain['groups'],domain['step_m'])):
            seen=covered[group]
            need=int(np.ceil(len(group)*(.6 if tag[1]=='crosswalk' else r['ratio'])-1e-9))
            stored=m['service'][j]
            assert stored['seen']==int(seen.sum()) and stored['group']==tag and stored['required']==need
            if tag[1]=='arm':
                hits=np.where(np.r_[True,seen,True])[0]
                assert np.isclose((np.diff(hits).max()-1)*step,stored['blind_m'])
            ok &= int(seen.sum())>=need
        assert bool(ok)==m['feasible']
        if r['method']!='independent_union':
            assert set(ids)<=set(domain['pools'][r['method']])
            assert r['bound'] is None or r['bound']<=cost+1e-5
            if r['status']=='optimal':
                assert np.isclose(r['bound'],cost)
    return len(masks)


def report(root,external):
    state=read(root/'manifest.json')
    if state['status']!='complete':
        raise ValueError('Incomplete study; no interim analysis')
    for path,value in state['artifacts'].items():
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=value:
            raise ValueError('Input changed: '+path)
    for region in ('yeongjong','cheongna'):
        path=root/region; domain=read(path/'pair_domain.json')
        mech=read(path/'mechanism.json'); df=pd.DataFrame(mech['rows'])
        cost=read(path/'cost.json'); rows=cost['rows']
        print(region,state['districts'][region],domain['pair'],round(domain['length_m'],1),
              'local sites',len(domain['sites']),'mask checks',mech['verified_masks'],cost['verified_pose_masks'])
        lib=df[df.method.eq('library')].set_index(['k','critical_ratio'])
        for arm in ('library','source_null','same_sites','random','geometry','full'):
            g=df[df.method.str.fullmatch(arm+'(_[012])?')]
            assert len(g)==(12 if arm in ('source_null','same_sites','random') else 4)
            shared=[]
            for k,part in g.groupby(['k','critical_ratio']):
                if part.feasible.all() and lib.at[k,'feasible']:
                    shared.append(lib.at[k,'road_pct']-part.road_pct.mean())
            print(arm,'feasible',int(g.feasible.sum()),'/',len(g),'paired cells',len(shared),
                  'gain pp',round(float(np.mean(shared)),3) if shared else None,
                  'sites',sorted(set(g.queried_sites)))
        for r in rows:
            m=r['metrics']
            print(r['ratio'],r['method'],r['status'], 'bound',None if r.get('bound') is None else round(r['bound'],2),
                  (m['feasible'],round(m['cost'],2),m['sensors'],m['hubs'],round(m['shared_works_m'],1),
                   round(max(s['blind_m'] for s in m['service'] if s['blind_m'] is not None),1)) if m else '-')
        if external:
            g=study.net.geometry() if region=='yeongjong' else study.net.geometry(external,study.EXT_SHA)
            print('Saved civil/service replay:',replay(g,domain,rows),'distinct selected poses')


def draw(root,external,path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D
    if path.exists():
        raise FileExistsError(path)
    fig,axes=plt.subplots(2,2,figsize=(10,7.8),layout='constrained')
    for axs,reg in zip(axes,('yeongjong','cheongna')):
        g=study.net.geometry() if reg=='yeongjong' else study.net.geometry(external,study.EXT_SHA)
        domain=read(root/reg/'pair_domain.json'); plans=read(root/reg/'cost.json')['rows']
        t=np.array(domain['targets']); g.targets=t
        scene=study.net.independent(g)
        lo=t[:,:2].min(axis=0)-22; hi=t[:,:2].max(axis=0)+22
        local_edges=[[g.road_nodes[i],g.road_nodes[j]] for i,adj in g.road_adj.items() for j in adj if i<j and
                     np.all(np.maximum(g.road_nodes[i],g.road_nodes[j])>=lo) and
                     np.all(np.minimum(g.road_nodes[i],g.road_nodes[j])<=hi)]
        for ax,r in zip(axs,[v for v in plans if v['method']=='library']):
            ax.add_collection(LineCollection(local_edges,colors='#bcc4c7',linewidths=1.2,zorder=0))
            xy=np.array([np.array(domain['poses'][str(i)]) for i in r['chosen']])
            seen=np.any([scene.mask(p) for p in xy],axis=0)
            for group,tag in zip(domain['groups'],domain['labels']):
                ix=np.asarray(group)
                for observed,color in [(True,'#00796b'),(False,'#be501e')]:
                    v=t[ix[seen[ix]==observed]]
                    ax.scatter(v[:,0],v[:,1],s=26 if tag[1]=='crosswalk' else 9,
                               marker='s' if tag[1]=='crosswalk' else 'o',color=color)
            ax.scatter(xy[:,0],xy[:,1],s=80,marker='^',color='#332764',edgecolor='white',linewidth=.6)
            ax.set(xlim=(lo[0],hi[0]),ylim=(lo[1],hi[1]),aspect='equal',xlabel='Local easting (m)',
                   ylabel='Local northing (m)',title=f"{reg.title()} | arm floor {r['ratio']:.0%} | {len(xy)} sensors")
    handles=[Line2D([],[],ls='',marker=m,color=c,label=l) for m,c,l in
             [('o','#00796b','Observed'),('o','#be501e','Unobserved'),('s','#777777','Crosswalk POI'),
              ('^','#332764','Proposed LiDAR')]]
    fig.legend(handles=handles,loc='outside lower center',ncols=4)
    fig.suptitle('Conditional plans on mapped roads | OSM contributors, Incheon Metropolitan City')
    fig.savefig(path,dpi=170);plt.close(fig)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('root',type=Path)
    ap.add_argument('--replay-external-map',type=Path)
    ap.add_argument('--figure',type=Path)
    a=ap.parse_args()
    if a.figure and not a.replay_external_map:
        ap.error('--figure requires --replay-external-map')
    report(a.root,a.replay_external_map)
    if a.figure:
        draw(a.root,a.replay_external_map,a.figure)
