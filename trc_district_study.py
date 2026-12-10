"""Frozen-source proposal controls and service-constrained shared works on two mapped districts."""
import argparse
import json
import platform
import shutil
from collections import defaultdict
from importlib.metadata import version
from itertools import zip_longest
from pathlib import Path
from types import SimpleNamespace

import networkx as nx
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree

import trc_yeongjong_network as net


PROTOCOL = net.BASE/'docs/research/TRC_THREE_STAGE_PROTOCOL_20261205.md'
EXT_SHA = '3b343be96b72942474cf95b0093549f767537f6269cee408b7a1270fda6af337'
GRID = len(net.GRID)
SEEDS = range(3)


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+'\n')


def site_conditioned(ids, seed):
    rng = np.random.default_rng(seed)
    sites, counts = np.unique(np.asarray(ids)//GRID, return_counts=True)
    return sorted(int(s*GRID+j) for s, n in zip(sites, counts)
                  for j in rng.choice(GRID, n, replace=False))


def source_null(seed, pins):
    rng = np.random.default_rng(seed)
    top = defaultdict(list)
    for name, digest in sorted(pins.items()):
        path = net.R1/name
        net.check(net.old.digest(path)==digest, 'Source digest')
        data = net.read(path)
        rows = data['canonical']
        ids = list(dict.fromkeys(i for entry in data['profiles']['union']['frontier']
                                 for alt in [entry, *entry['alternatives']] for i in alt['selected_ids'] or []))
        strata = defaultdict(list)
        for i,c in enumerate(rows):
            strata[c['branch_id'],c['installation_line_id']].append(i)
        for group in strata.values():
            rng.shuffle(group)
        replaced = [rows[strata[rows[i]['branch_id'],rows[i]['installation_line_id']].pop()] for i in ids]
        top[data['descriptor']['topology']].append(replaced)
    return {t:[c for row in zip_longest(*groups) for c in row if c is not None] for t,groups in top.items()}


def pool(order, q):
    return sorted(map(int,list(dict.fromkeys(order))[:q]))


def proposals(g, sites, library, nulls=None, costs=None):
    ids = (sites[:,None]*GRID+np.arange(GRID)).ravel()
    spread = net.spread(sites)
    src = net.transfer(g, sites, library)
    lib = pool([*src,*spread], 256)
    arms = {'library':lib, 'geometry':pool(spread,256), 'full':list(map(int,ids))}
    for seed in SEEDS:
        arms[f'random_{seed}'] = pool(np.random.default_rng(seed).permutation(ids),256)
        if nulls is not None:
            ns = net.transfer(g,sites,nulls[seed])
            arms[f'source_null_{seed}'] = pool([*ns,*spread],256)
            arms[f'same_sites_{seed}'] = site_conditioned(lib,seed)
    if costs is not None:
        ordered = sorted(sites,key=lambda s:(costs[s],s))
        # Same orientation order as the site-spread control; prioritize cheap sites within each pass.
        by_site = defaultdict(list)
        for i in spread:
            by_site[i//GRID].append(i)
        arms['cost_first'] = pool([by_site[s][j] for j in range(GRID) for s in ordered],256)
    domain = set(ids)
    for name,arm in arms.items():
        net.check(len(arm)==len(set(arm))==(len(ids) if name=='full' else min(256,len(ids)))
                  and set(arm)<=domain,'Invalid pool '+name)
    return arms,min(len(src),len(lib))


def verify_masks(g, matrix, ids, selected):
    scene = net.independent(g)
    loc = {p:i for i,p in enumerate(ids)}
    for p in selected:
        np.testing.assert_array_equal(matrix.getrow(loc[p]).indices,np.flatnonzero(scene.mask(g.poses[p])))


def mechanism(g, library, nulls, root):
    sites = np.arange(len(g.xy))
    arms,transferred = proposals(g,sites,library,nulls)
    save(root/'network_pools.json',dict(pools=arms,transferred=transferred))
    rows,selected = [],set()
    # Common mask archive is an audit convenience, not an online timing benchmark.
    full = arms['full']
    matrix,work = net.visibility(g,full)
    for name,ids in arms.items():
        mat = matrix[ids]
        for k in (16,32):
            for floor in (.30,.60):
                chosen,metrics = net.select(g,ids,mat,k,True,floor)
                density = np.asarray(matrix[chosen].sum(axis=0)).ravel()
                net.check(net.evaluate(g,chosen,density,k,1.35*k,int(np.ceil(floor*g.nc-1e-9)))==metrics,
                          'Selection replay mismatch')
                selected.update(chosen)
                rows.append(dict(method=name,k=k,critical_ratio=floor,q=len(ids),
                                 queried_sites=len(set(i//GRID for i in ids)),chosen=chosen,**metrics))
    verify_masks(g,matrix,full,selected)
    save(root/'mechanism.json',dict(rows=rows,verified_masks=len(selected),work=work))
    return rows


def pair_domain(g):
    graph = nx.Graph()
    inside = {i for i,p in g.road_nodes.items() if i in g.road_adj and
              g.window.covers(net.sh.Point(p+g.origin))}
    for i in sorted(inside):
        for j in sorted(g.road_adj[i]&inside):
            if i<j:
                d = float(np.linalg.norm(g.road_nodes[i]-g.road_nodes[j]))
                if d>0:
                    graph.add_edge(i,j,weight=d)
    frames = dict(zip(g.junction_ids,g.junctions))
    crit = g.targets[g.nr:,:2]
    eligible = {i for i,(p,arms) in frames.items() if i in graph and
                min(a.length for a in arms)>=12 and np.any(np.linalg.norm(crit-p,axis=1)<=35)}
    pairs = []
    for i in sorted(eligible):
        for j in sorted(graph[i]):
            prev,node,length,used = i,j,graph[i][j]['weight'],{i}
            while node not in used and len(g.road_adj[node])==2 and length<=280:
                used.add(node)
                nxt = set(graph[node])-{prev}
                if not nxt:
                    break
                prev,node = node, next(iter(nxt))
                length += graph[prev][node]['weight']
            if node>i and node in eligible and 60<=length<=280:
                mid = (frames[i][0]+frames[node][0])/2
                pairs.append((float(np.linalg.norm(mid)),i,node,length))
    net.check(bool(pairs),'No eligible pair; do not switch region')
    _,a,b,length = min(pairs)
    labels,groups,xy,steps = [],[],[],[]
    for i in (a,b):
        center,arms = frames[i]
        for j,line in enumerate(arms):
            reach = min(40.,line.length)
            n = int(np.ceil(reach/2))
            labels.append((i,'arm',j)); steps.append(reach/n)
            groups.append(list(range(len(xy),len(xy)+n)))
            xy.extend(line.interpolate((k+.5)*reach/n).coords[0] for k in range(n))
        points = crit[np.linalg.norm(crit-center,axis=1)<=35]
        labels.append((i,'crosswalk',0)); steps.append(0.)
        groups.append(list(range(len(xy),len(xy)+len(points)))); xy.extend(points)
    local = SimpleNamespace(**vars(g))
    local.targets = np.c_[xy,np.full(len(xy),1.5)]
    local.near = cKDTree(local.targets[:,:2])
    local.junctions = [frames[a],frames[b]]
    keys = sorted(graph); tree = cKDTree([g.road_nodes[i] for i in keys])
    routes = {}
    center_dist = np.minimum(*(np.linalg.norm(g.xy-frames[i][0],axis=1) for i in (a,b)))
    hub_paths = []
    for h,pt in enumerate(g.controllers):
        dh,k = tree.query(pt)
        distances,paths = nx.single_source_dijkstra(graph,keys[k],cutoff=220.,weight='weight')
        hub_paths.append((h,float(dh),distances,paths))
    for s in np.flatnonzero(center_dist<=75):
        ds,idx = tree.query(g.xy[s]); node = keys[idx]
        opts = [(ds+dh+d[node],h,paths[node]) for h,dh,d,paths in hub_paths if node in d and ds+dh+d[node]<=220]
        if opts:
            total,h,path = min(opts)
            edges = {tuple(sorted((i,j))):graph[i][j]['weight'] for i,j in zip(path,path[1:])}
            routes[int(s)] = (h,float(total),edges)
    return local, (a,b),length,labels,groups,steps,routes


def expense(g, selected, routes):
    sites = {i//GRID for i in selected}
    hs = defaultdict(int); edge = {}; mount=0.; cable=0.
    for s in sorted(sites):
        h,d,edges = routes[s]; hs[h]+=1; edge.update(edges)
        cable+=d
        mount += 10 if g.mounts[s][1]=='가로등' else 12
    dig = sum(edge.values())
    return dict(cost=mount+6*len(hs)+.02*cable+.1*dig,sensors=len(selected),hubs=len(hs),
                shared_works_m=dig,connection_m=cable,max_hub_load=max(hs.values(),default=0))


def evaluate(g,density,selected,routes,groups,labels,steps,ratio):
    met = expense(g,selected,routes)
    sites = [p//GRID for p in selected]; unique=set(sites)
    gap_ok = all(np.linalg.norm(g.xy[i]-g.xy[j])>=4-1e-8 for i in unique for j in unique if i<j)
    service = []
    for members,tag,step in zip(groups,labels,steps):
        r = .60 if tag[1]=='crosswalk' else ratio
        seen = density[members]>0
        longest=streak=0
        for value in seen:
            streak=0 if value else streak+1
            longest=max(streak,longest)
        service.append(dict(group=list(tag),required=int(np.ceil(len(seen)*r-1e-9)),
                            seen=int(seen.sum()),n=len(seen),blind_m=longest*step if step else None))
    return dict(**met,feasible=gap_ok and len(unique)==len(sites) and met['max_hub_load']<=4 and
                all(j['seen']>=j['required'] for j in service),service=service)


def solve(g,ids,rows,lookup,routes,groups,labels,steps,ratio,scope=None):
    """Exact binary model on a declared pool; a time limit may leave a non-optimal incumbent."""
    group_ids = [j for j,t in enumerate(labels) if scope is None or t[0]==scope]
    members = set(t for j in group_ids for t in groups[j])
    patterns = defaultdict(dict)
    for p in ids:
        visible = frozenset(members.intersection(rows.indices[rows.indptr[lookup[p]]:rows.indptr[lookup[p]+1]]))
        if visible:
            patterns[p//GRID].setdefault(visible,p)
    poses=[]; masks=[]; site_x=defaultdict(list)
    # Identical-cost orientations at the same site with subset visibility cannot improve this objective.
    for s,variants in patterns.items():
        kept=[]
        for mask,p in sorted(variants.items(),key=lambda item:(-len(item[0]),item[1])):
            if any(mask<=sup for sup in kept):
                continue
            kept.append(mask); site_x[s].append(len(poses)); poses.append(p); masks.append(mask)
    cost=[]; low=[]; high=[]; rr=[];cc=[];vv=[]
    def var(c):
        cost.append(c);return len(cost)-1
    def constraint(coefs,l=-np.inf,h=np.inf):
        idx=len(low);low.append(l);high.append(h)
        for col,v in coefs:
            rr.append(idx);cc.append(col);vv.append(v)
    for p in poses:
        s=p//GRID
        var((10 if g.mounts[s][1]=='가로등' else 12)+.02*routes[s][1])
    hubvar={}; hubcols=defaultdict(list); edgevar={}
    for s,xx in site_x.items():
        h,_,edges=routes[s]
        if h not in hubvar:
            hubvar[h]=var(6)
        hubcols[h].extend(xx)
        constraint([(x,1) for x in xx],h=1)
        for e,d in edges.items():
            if e not in edgevar:
                edgevar[e]=var(.1*d)
            constraint([(x,1) for x in xx]+[(edgevar[e],-1)],h=0)
    for h,cols in hubcols.items():
        constraint([(x,1) for x in cols]+[(hubvar[h],-4)],h=0)
    for s in site_x:
        for u in site_x:
            if u<s and np.linalg.norm(g.xy[u]-g.xy[s])<4-1e-8:
                constraint([(x,1) for x in site_x[s]+site_x[u]],h=1)
    cols=defaultdict(list)
    for x,m in enumerate(masks):
        for t in m:
            cols[t].append(x)
    ys={}
    for t in sorted(members):
        ys[t]=var(0)
        constraint([(ys[t],1)]+[(x,-1) for x in cols[t]],h=0)
    for j in group_ids:
        r=.60 if labels[j][1]=='crosswalk' else ratio
        constraint([(ys[t],1) for t in groups[j]],l=np.ceil(r*len(groups[j])-1e-9))
    a=coo_matrix((vv,(rr,cc)),shape=(len(low),len(cost))).tocsc()
    result=milp(cost,integrality=np.ones(len(cost)),bounds=Bounds(0,1),
                constraints=LinearConstraint(a,low,high),options={'time_limit':12.,'mip_rel_gap':0.})
    outcome={0:'optimal',1:'limit',2:'infeasible'}.get(result.status)
    net.check(outcome is not None,'Solver error: '+result.message)
    dual=getattr(result,'mip_dual_bound',None)
    record=dict(status=outcome,bound=float(dual) if dual is not None and np.isfinite(dual) else None,
                chosen=None,metrics=None,eligible_poses=len(ids),retained_poses=len(poses))
    if result.x is not None:
        chosen=sorted(poses[i] for i in np.flatnonzero(result.x[:len(poses)]>.5))
        density=np.asarray(rows[[lookup[p] for p in chosen]].sum(axis=0)).ravel()
        m=evaluate(g,density,chosen,routes,*([v[i] for i in group_ids] for v in (groups,labels,steps)),ratio)
        net.check(m['feasible'] and abs(m['cost']-result.fun)<1e-5,'Returned plan/cost mismatch')
        record.update(chosen=chosen,metrics=m)
    else:
        net.check(result.status!=0,'Missing optimal plan')
    return record


def cost_study(g,library,root):
    sub,pair,length,labels,groups,steps,routes=pair_domain(g)
    net.check(bool(routes),'No connected mounts in fixed pair')
    sites=np.array(sorted(routes))
    costs={s:expense(g,[s*GRID],routes)['cost'] for s in sites}
    arms,transferred=proposals(sub,sites,library,costs=costs)
    ids=arms['full']; matrix,_=net.visibility(sub,ids); lookup={p:i for i,p in enumerate(ids)}
    verify_masks(sub,matrix,ids,ids)
    save(root/'pair_domain.json',dict(pair=list(pair),length_m=length,labels=labels,groups=groups,
         targets=sub.targets.tolist(),step_m=steps,origin=g.origin.tolist(),
         sites={s:dict(facility=g.mounts[s][0],kind=g.mounts[s][1],xy=g.xy[s].tolist(),
                       hub=h,connection_m=d,edges=[[a,b,v] for (a,b),v in edges.items()])
                for s,(h,d,edges) in routes.items()},poses={p:g.poses[p].tolist() for p in ids},
         transferred=transferred,pools=arms))
    result=[]
    for ratio in (.4,.6):
        for method,arm in arms.items():
            result.append(dict(method=method,ratio=ratio,**solve(sub,arm,matrix,lookup,routes,groups,labels,steps,ratio)))
        parts=[solve(sub,ids,matrix,lookup,routes,groups,labels,steps,ratio,i) for i in pair]
        chosen=None; metrics=None
        if all(p['chosen'] is not None for p in parts):
            chosen=sorted(set(p for part in parts for p in part['chosen']))
            density=np.asarray(matrix[[lookup[p] for p in chosen]].sum(axis=0)).ravel()
            metrics=evaluate(sub,density,chosen,routes,groups,labels,steps,ratio)
        result.append(dict(method='independent_union',ratio=ratio,parts=parts,chosen=chosen,metrics=metrics,
                           status='not_evaluated' if metrics is None else 'feasible' if metrics['feasible'] else 'conflict'))
    for ratio in (.4,.6):
        full=next(r for r in result if r['method']=='full' and r['ratio']==ratio)
        for r in result:
            if r['ratio']==ratio and r.get('metrics') and r['metrics']['feasible']:
                net.check(full['status']!='infeasible' and
                          (full['bound'] is None or full['bound']<=r['metrics']['cost']+1e-5),'Full lower bound contradicted')
    save(root/'cost.json',dict(rows=result,verified_pose_masks=len(ids),groups=len(labels)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--external-map',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    out=args.out;out.mkdir(parents=True,exist_ok=False)
    code=[Path(__file__),PROTOCOL,Path(net.__file__),Path(net.old.__file__),
          net.BASE/'src/core/visibility.py',net.BASE/'src/environment.py']
    snap=out/'source';snap.mkdir()
    for p in code:
        shutil.copyfile(p,snap/p.name)
    state=dict(status='running',started=net.now(),protocol=net.old.digest(PROTOCOL),
               code={p.name:net.old.digest(p) for p in code},packages={p:version(p) for p in
                ('numpy','scipy','networkx','shapely','open3d','pyogrio')},python=platform.python_version(),districts={})
    save(out/'manifest.json',state)
    try:
        library,pins=net.sources()
        nulls={s:source_null(s,pins) for s in SEEDS}
        d=net.geometry(); e=net.geometry(args.external_map,EXT_SHA)
        dist=d.window.distance(e.window)
        net.check(dist>60 and not ({r[0] for r in d.mounts}&{r[0] for r in e.mounts}),'Spatial holdout failed')
        state.update(distance_m=dist,sources=pins)
        for name,g in [('yeongjong',d),('cheongna',e)]:
            dest=out/name;dest.mkdir()
            state['districts'][name]=dict(inputs=g.hashes,sites=len(g.xy),critical=g.nc,road=g.nr,
                                          area_km2=g.area/1e6,status='started')
            save(out/'manifest.json',state)
            mechanism(g,library,nulls,dest)
            cost_study(g,library,dest)
            state['districts'][name]['status']='complete'
        state['status']='complete'
        state['artifacts']={str(p.relative_to(out)):net.old.digest(p) for p in sorted(out.glob('*/*.json'))}
    except Exception as error:
        state.update(status='failed',error=str(error))
        raise
    finally:
        state['finished']=net.now();save(out/'manifest.json',state)


if __name__=='__main__':
    main()
