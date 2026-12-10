"""Joint siting over the archived Yeongjong OSM extent. Development data only."""
from argparse import ArgumentParser
from collections import Counter
from itertools import chain, product, zip_longest
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
import gzip
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import pyogrio
from pyproj import Transformer
import shapely as sh
from shapely.affinity import translate
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

import trc_yeongjong_case as old
from library_rsu_stress import save, write_csv, now
from src.core.visibility import MeshVisibility
from src.environment import compute_view_angles_numpy, angular_visibility_mask

BASE = Path(__file__).resolve().parent
R1 = Path('/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1')
DOC = BASE/'docs/research/YJ_NETWORK_CONSTRAINT_PILOT_20261205.md'
GRID = list(product((3.,5.),(-45.,-22.5,0.,22.5,45.),(-20.,-10.)))
QSET = (256,1024,2048)
PROFILES = [('base',False,0.),('cost',True,0.),('cost_c30',True,.30),('cost_c60',True,.60)]


def read(p):
    return json.loads(p.read_bytes())


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def geometry(map_path=None, expected_map_sha=None):
    path = old.DATA/'map.osm.gz' if map_path is None else Path(map_path)
    poi = old.DATA/'incheon_road_poi_20221031.zip'
    hashes = {p.name:old.digest(p) for p in (path,poi)}
    expected = read(old.DATA/'decision_pilot_v1/manifest.json')['source_sha256']['map.osm.gz'] if map_path is None else expected_map_sha
    check(hashes[path.name]==expected
          and hashes[poi.name]=='8aec9adb45189505ff46c66f48a2ab78f642decfd2462e0e8dfb1bd1784b25eb','Changed map input')
    with gzip.open(path) as stream:
        b = ET.parse(stream).getroot().find('bounds').attrib
    ll = [float(b[k]) for k in ('minlon','minlat','maxlon','maxlat')]
    proj = Transformer.from_crs(4326,32652,always_xy=True)
    window = sh.Polygon([proj.transform(x,y) for x,y in [(ll[0],ll[1]),(ll[2],ll[1]),(ll[2],ll[3]),(ll[0],ll[3])]])
    origin = np.array(window.centroid.coords[0])
    poi_rows = pyogrio.read_dataframe(poi,bbox=window.bounds)
    check(poi_rows.crs.to_epsg()==32652,'Unexpected POI CRS')
    poi_rows = poi_rows.loc[poi_rows.geometry.covered_by(window)].sort_values('시설물ID')
    nodes,adj,buildings = old.road_graph(path)
    nodes = {i:v-origin for i,v in nodes.items()}
    blocks = [translate(poly,-origin[0],-origin[1]) for poly in buildings if window.intersects(poly)]
    local = translate(window,-origin[0],-origin[1])
    lines,road,weights = [],[],[]
    for i in sorted(adj):
        for j in sorted(adj[i]):
            if i>=j:
                continue
            line = local.intersection(sh.LineString([nodes[i],nodes[j]]))
            if not isinstance(line,sh.LineString) or line.length<1e-6:
                continue
            a,b = np.array(line.coords)[[0,-1]]
            n = int(np.ceil(line.length/2))
            road.extend(a+((np.arange(n)+.5)/n)[:,None]*(b-a))
            weights.extend([line.length/n]*n)
            lines.append(line)
    street,building = sh.STRtree(lines), sh.STRtree(blocks)
    centers,critical,mounts,seen = [],[],[],set()
    for row in poi_rows.to_dict('records'):
        kind = row['시설물명칭']
        xy = np.array(row['geometry'].coords[0][:2])-origin
        pt = sh.Point(xy)
        if kind=='교통신호제어기':
            centers.append(xy)
        if kind=='횡단보도':
            critical.append(xy)
        if kind not in ('가로등','도로신호등') or tuple(xy) in seen or len(building.query(pt,predicate='intersects')):
            continue
        line = lines[street.nearest(pt)]
        closest = np.array(line.interpolate(line.project(pt)).coords[0])
        diff = closest-xy
        if 1<=np.linalg.norm(diff)<=25:
            mounts.append((str(row['시설물ID']),kind,xy,float(np.degrees(np.arctan2(diff[1],diff[0])))))
            seen.add(tuple(xy))
    check(len(centers)>0 and len(critical)>0 and len(road)>0,'Empty service data')
    xy = np.array([s[2] for s in mounts])
    cost = np.array([1. if s[1]=='가로등' else 1.5 for s in mounts])+np.minimum(cKDTree(centers).query(xy)[0],150)*.005
    poses = np.array([[*s[2],h,(s[3]+yaw)%360,pitch] for s in mounts for h,yaw,pitch in GRID])
    targets = np.c_[np.vstack([road,critical]),np.full(len(road)+len(critical),1.5)]
    # Geometry-only junction frames. Stop each arm at the next decision point.
    junctions, junction_ids = [],[]
    for i in sorted(adj):
        if len(adj[i]) not in (3,4) or not local.covers(sh.Point(nodes[i])):
            continue
        arms = []
        for first in sorted(adj[i]):
            seq = [i,first]
            length = np.linalg.norm(nodes[first]-nodes[i])
            while length<50 and len(adj[seq[-1]])==2:
                nxt = list(adj[seq[-1]]-set(seq))
                if len(nxt)!=1:
                    break
                length += np.linalg.norm(nodes[nxt[0]]-nodes[seq[-1]])
                seq.append(nxt[0])
            if length<1e-5:
                break
            line = sh.LineString([nodes[j] for j in seq])
            from shapely.ops import substring
            arms.append(substring(line,0,min(50,line.length)))
        if len(arms)==len(adj[i]):
            junctions.append((nodes[i],arms))
            junction_ids.append(i)
    return SimpleNamespace(mounts=mounts,xy=xy,poses=poses,cost=cost,targets=targets,weights=np.array(weights),
        nr=len(road),nc=len(critical),near=cKDTree(targets[:,:2]),buildings=blocks,tree=building,
        junctions=junctions,hashes=hashes,origin=origin,area=window.area,
        junction_ids=junction_ids,road_nodes=nodes,road_adj=adj,controllers=np.array(centers),window=window)


def sources(profile="union"):
    manifest=read(R1/'manifest.json')
    libs,hashes=[],{}
    for name,sha in sorted(manifest['library_hashes'].items()):
        if not name.startswith('library/a_') or not name.endswith('layouts.json'):
            continue
        path=R1/name
        check(old.digest(path)==sha,'Library changed: '+name)
        data=read(path)
        ids=list(dict.fromkeys(i for entry in data['profiles'][profile]['frontier']
            for row in [entry,*entry['alternatives']] for i in row['selected_ids'] or []))
        libs.append((data['descriptor']['topology'],[data['canonical'][i] for i in ids]))
        hashes[name]=sha
    check(len(libs)==12,'Missing Track A source library')
    return {t:[c for group in zip_longest(*(rows for name,rows in libs if name==t)) for c in group if c is not None]
            for t in ('T_JUNCTION','CROSS')},hashes


def spread(sites):
    rng=np.random.default_rng(731)
    # A spatially balanced control: one distinct pose per site before a second visit.
    order=rng.permutation(sites)
    orientations=np.array([rng.permutation(len(GRID)) for _ in order])
    return (order[:,None]*len(GRID)+orientations).T.ravel().tolist()


def transfer(g,sites,lib):
    grid=len(GRID)
    point_tree=cKDTree(g.xy[sites])
    by_junction=[]
    for center,arms in g.junctions:
        angles=[]
        for line in arms:
            vector = np.array(line.interpolate(min(12,line.length)).coords[0])-center
            angles.append(float(np.degrees(np.arctan2(vector[1],vector[0]))%360))
        mapping=old.branch_map(angles)
        groups={}
        for idx in sorted(point_tree.query_ball_point(center,60)):
            site=sites[idx]
            pt=sh.Point(g.xy[site])
            a=min(range(len(arms)),key=lambda a:arms[a].distance(pt))
            arm=arms[a]
            if arm.distance(pt)>25:
                continue
            s=arm.project(pt)
            v=np.array(arm.interpolate(min(arm.length,s+.5)).coords[0])-arm.interpolate(max(0,s-.5)).coords[0]
            off=g.xy[site]-arm.interpolate(s).coords[0]
            side='left' if v[0]*off[1]-v[1]*off[0]>=0 else 'right'
            groups.setdefault((a,side),[]).append((s/arm.length,int(site)))
        chosen=[]
        for c in lib['CROSS' if len(arms)==4 else 'T_JUNCTION']:
            a=mapping[c['branch_id']]
            seats=groups.get((a,c['installation_line_id']))
            if not seats:
                continue
            _,site=min(seats,key=lambda pair:(abs(pair[0]-c['u']),pair[1]))
            ii=np.arange(site*grid,(site+1)*grid)
            pp=g.poses[ii]
            anglesq=((pp[:,3]-angles[a]-c['relative_yaw_deg']+180)%360-180)**2
            same=np.flatnonzero((pp[:,2]==c['z_m']) & (pp[:,4]==c['pitch_deg']))
            if len(same):
                chosen.append(int(ii[same[np.argmin(anglesq[same])]]))
        by_junction.append(list(dict.fromkeys(chosen)))
    return list(dict.fromkeys(i for group in zip_longest(*by_junction) for i in group if i is not None))


def optical(p,targets):
    az,el,_,d=compute_view_angles_numpy(*(targets-p[:3]).T,p[3],p[4])
    return angular_visibility_mask(az,el,d,np.pi,np.deg2rad(26.9)/2,30.)


class VisibilitySession:
    """One scene's XYZ cache; orientation masks are computed only for requested rows."""

    def __init__(self, g):
        self.g = g
        self.los = {}

    def query(self, ids):
        return _visibility(self.g, ids, self.los)


def visibility(g,ids):
    return VisibilitySession(g).query(ids)


def _visibility(g,ids,los):
    cols,indptr=[],[0]
    previous=len(los)
    rays=blocked=0
    for i in ids:
        p=g.poses[i]
        key=(i//len(GRID),p[2])
        if key not in los:
            near=np.array(sorted(g.near.query_ball_point(p[:2],30)),dtype=int)
            near=near[np.linalg.norm(g.targets[near]-p[:3],axis=1)<=30]
            rays+=len(near)
            if len(near):
                start=np.broadcast_to(p[:2],(len(near),2))
                segments=sh.linestrings(np.stack((start,g.targets[near,:2]),axis=1))
                hit=np.unique(g.tree.query(segments,predicate='intersects')[0])
                blocked+=len(hit)
                near=np.delete(near,hit)
            los[key]=near
        near=los[key]
        cols.extend(near[optical(p,g.targets[near])])
        indptr.append(len(cols))
    return csr_matrix((np.ones(len(cols),dtype=np.int32),cols,indptr),shape=(len(ids),len(g.targets))),dict(
        xyz=len(los)-previous,segments_checked=rays,blocked_segments=blocked)


def evaluate(g,selected,density,k,cap,floor):
    sites=[i//len(GRID) for i in selected]
    xy=g.xy[sites]
    sep=min((np.linalg.norm(a-b) for n,a in enumerate(xy) for b in xy[n+1:]),default=None)
    spent=float(g.cost[sites].sum())
    valid_sites=len(set(sites))==len(sites) and (sep is None or sep>=4-1e-8)
    check(valid_sites and len(sites)<=k and (cap is None or spent<=cap+1e-8),'Invalid physical or budget constraint')
    c=int(np.count_nonzero(density[g.nr:]))
    return dict(sensors=len(sites),relative_cost=spent,min_gap_m=None if sep is None else float(sep),
        critical_seen=c,critical_required=floor,feasible=c>=floor,
        road_seen=int(np.count_nonzero(density[:g.nr])),road_pct=100*float((density[:g.nr]>0).mean()),
        road_length_pct=100*float(g.weights@(density[:g.nr]>0)/g.weights.sum()),
        road_double_pct=100*float((density[:g.nr]>=2).mean()),crosswalk_pct=100*c/g.nc)


def select(g,ids,matrix,k,budget,ratio):
    q=np.asarray(ids); sites=q//len(GRID); costs=g.cost[sites]
    cap=1.35*k if budget else None
    floor=int(np.ceil(ratio*g.nc-1e-9))
    near=[np.flatnonzero(np.linalg.norm(g.xy-xy,axis=1)<4-1e-8) for xy in g.xy]
    density=np.zeros(matrix.shape[1],dtype=np.int32)
    selected=[]
    def indices(i):
        return matrix.indices[matrix.indptr[i]:matrix.indptr[i+1]]
    def add_candidate(kept):
        blocked=np.zeros(len(g.xy),bool)
        for i in kept:
            blocked[near[sites[i]]]=True
        eligible=~blocked[sites]
        if cap is not None:
            eligible &= costs+costs[kept].sum()<=cap+1e-8
        cand=np.flatnonzero(eligible)
        if not len(cand):
            return None
        demand=max(0,floor-np.count_nonzero(density[g.nr:]))
        flags=(density==0).astype(np.int32)
        flags[g.nr:]=0
        gain=(matrix@flags)[cand]
        region=np.zeros_like(gain)
        if demand:
            flags[:g.nr]=0
            flags[g.nr:]=(density[g.nr:]==0)
            region=np.minimum(demand,(matrix@flags)[cand])
        best=np.lexsort((q[cand],costs[cand],-gain,-region))[0]
        return int(cand[best]) if gain[best] or region[best] else None
    def score(ii):
        return (min(floor,np.count_nonzero(density[g.nr:])),np.count_nonzero(density[:g.nr]),
                -round(float(costs[ii].sum()),9),-len(ii))
    for _ in range(k):
        j=add_candidate(selected)
        if j is None:
            break
        selected.append(j); density[indices(j)]+=1
    for i in selected.copy():
        before=score(selected)
        selected.remove(i); density[indices(i)]-=1
        j=add_candidate(selected)
        if j is not None:
            selected.append(j); density[indices(j)]+=1
        if score(selected)<=before:
            if j is not None:
                selected.remove(j); density[indices(j)]-=1
            selected.append(i); density[indices(i)]+=1
    chosen=sorted(int(q[i]) for i in selected)
    return chosen,evaluate(g,chosen,density,k,cap,floor)


def independent(g):
    import open3d as o3d
    verts,faces=[],[]
    for b in g.buildings:
        for ring in [b.exterior,*b.interiors]:
            edge=list(ring.coords)
            for a,c in zip(edge,edge[1:]):
                n=len(verts)
                verts.extend([[*a,0],[*c,0],[*c,9],[*a,9]])
                faces.extend([[n,n+1,n+2],[n,n+2,n+3]])
    check(bool(faces),'Missing building geometry')
    mesh=o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(verts),o3d.utility.Vector3iVector(faces))
    return MeshVisibility(mesh,g.targets,SimpleNamespace(max_range_m=30,h_fov_deg=360,v_fov_deg=26.9))


def execute(out,g,lib,pins,prepare_sec,summary):
    out.mkdir(parents=True,exist_ok=False)
    state=dict(status='running',started=now(),completed_pools=0,expected_pools=32,
        shared_prepare_sec=prepare_sec,domain=summary,pins=pins,affinity=sorted(os.sched_getaffinity(0)))
    save(out/'manifest.json',state)
    try:
        for p in (Path(__file__),DOC):
            shutil.copy2(p,out/p.name)
        np.savez_compressed(out/'domain.npz',poses=g.poses,targets=g.targets,road_weights=g.weights,
            mount_ids=np.array([s[0] for s in g.mounts]),mount_types=np.array([s[1] for s in g.mounts]),cost=g.cost,
            origin_utm=g.origin)
        rows=[]; replay={}
        for regime in ('lamp','lamp_signal'):
            sites=np.array([i for i,s in enumerate(g.mounts) if regime=='lamp_signal' or s[1]=='가로등'])
            ids=(sites[:,None]*len(GRID)+np.arange(len(GRID))).ravel().tolist()
            check(len(ids)>=max(QSET),'Insufficient real installable domain')
            for name,seed in [('full',None),('geometry',None),('library',None),('random',0),('random',1),('random',2)]:
                t=perf_counter()
                src=[]
                if name=='library':
                    src=transfer(g,sites,lib)
                    order=list(dict.fromkeys(chain(src,spread(sites))))
                elif name=='geometry':
                    order=spread(sites)
                elif name=='random':
                    order=np.random.default_rng(seed).permutation(ids).tolist()
                else:
                    order=ids
                prop_sec=perf_counter()-t
                check(set(order)==set(ids) and len(order)==len(ids),'Invalid proposal domain')
                for q in ([len(ids)] if name=='full' else QSET):
                    pool=sorted(order[:q])
                    tag=f'{regime}_{name}_{seed}_{q}'
                    t=perf_counter(); mat,stats=visibility(g,pool); vis_sec=perf_counter()-t
                    save(out/(tag+'_pool.json'),dict(ids=pool,source_count=min(len(src),q),**stats))
                    for k in (16,32):
                        for profile,budget,ratio in PROFILES:
                            t=perf_counter(); chosen,metrics=select(g,pool,mat,k,budget,ratio); sec=perf_counter()-t
                            for cid in chosen:
                                j=int(np.searchsorted(pool,cid))
                                mask=mat.indices[mat.indptr[j]:mat.indptr[j+1]]
                                if cid in replay:
                                    check(np.array_equal(replay[cid],mask),'Query inconsistent across methods')
                                replay[cid]=mask.copy()
                            rows.append(dict(regime=regime,method=name,seed=seed,q=q,K=k,profile=profile,
                                status='feasible' if metrics['feasible'] else 'no_feasible_found',
                                selected=json.dumps(chosen),**metrics,proposal_sec=prop_sec,visibility_sec=vis_sec,
                                selection_sec=sec,stage_sum_sec=prepare_sec+prop_sec+vis_sec+sec,**stats))
                    state['completed_pools']+=1
                    save(out/'manifest.json',state)
                    print(now(),state['completed_pools'],'/',state['expected_pools'],flush=True)
        check(len(rows)==256 and state['completed_pools']==32,'Incomplete comparison')
        state.update(status='validating')
        save(out/'manifest.json',state)
        scene=independent(g)
        for cid,indices in replay.items():
            check(np.array_equal(np.flatnonzero(scene.mask(g.poses[cid])),indices),f'Direct mask mismatch: {cid}')
        for row in rows:
            chosen=json.loads(row['selected'])
            density=np.zeros(len(g.targets),dtype=int)
            for i in chosen:
                density[replay[i]]+=1
            b,r=next((b,r) for n,b,r in PROFILES if n==row['profile'])
            metrics=evaluate(g,chosen,density,row['K'],1.35*row['K'] if b else None,int(np.ceil(r*g.nc-1e-9)))
            check(all(row[k]==v for k,v in metrics.items()),'Saved metrics mismatch')
        write_csv(out/'trials.csv',rows)
        save(out/'validation.json',dict(status='passed',unique_masks=len(replay),rows=len(rows)))
        state.update(status='complete',finished=now())
    except BaseException as exc:
        state.update(status='failed',error=str(exc))
        raise
    finally:
        save(out/'manifest.json',state)


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path)
    ap.add_argument('--execute',action='store_true')
    a=ap.parse_args()
    if a.execute:
        check(a.output is not None and not a.output.exists(),'Fresh output required')
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
    t=perf_counter()
    g=geometry()
    lib,hashes=sources()
    prep=perf_counter()-t
    summary=dict(area_km2=g.area/1e6,road_km=g.weights.sum()/1000,road_samples=g.nr,crosswalks=g.nc,
        buildings=len(g.buildings),junction_frames=len(g.junctions),sites=dict(Counter(s[1] for s in g.mounts)),
        all_poses=len(g.poses),source_maps=len(hashes))
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    if a.execute:
        scripts=[Path(__file__),DOC,Path(old.__file__),BASE/'src/core/visibility.py',BASE/'src/environment.py']
        pins=dict(data=g.hashes,sources=hashes,code={p.name:old.digest(p) for p in scripts})
        execute(a.output,g,lib,pins,prep,summary)


if __name__=='__main__':
    main()
