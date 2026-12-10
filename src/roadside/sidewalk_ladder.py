"""Development-only nested mounting domains; no target visibility in projection."""
from itertools import product
import hashlib
import json

import numpy as np

import library_budget_study as budget
import library_mechanism_study as mechanism
import library_rsu_stress as core
from prototype_offline import branch_frame
from prototype_segments import segment_coordinates, segment_to_target
from src.environment import allowed_mount_yaws_deg, installation_base_positions
from src.roadside import rsu_stress as stress


# Geometry counts and target+critical digests measured before approval.
MAPS = {
    'target_a_t_junction_l120': ((1680, 4940, 11300), '56f08dbe9e1c0de5027ebf23321504ac068ce1697faf83027e15abb6f4a140ad'),
    'target_b_l160': ((1480, 4440, 10280), 'addc310b9a90a7888b7afb3687616ef42db034604eeaa5889a69e8d4941d000e'),
    'target_a_t_junction_l180': ((2300, 6800, 11260), '3433f9c33504068e017733be4cefb3f39d5d687e24bbf451d0077f93efa0eb90'),
}


def stripe(base, sampling, offset, step, cache):
    g, d = base['geometry'], base['descriptor']
    s = dict(sampling, installation_step_m=step)
    if d['track'] == 'A':
        cfg = stress.config(s)
        if step not in cache:
            sites = installation_base_positions(g, cfg)
            centers = np.array([[x,y,z,yaw,pitch] for x,y,z in sites
                for yaw in allowed_mount_yaws_deg(x,y,g,cfg.yaw_step_deg,cfg.yaw_axis_min_deg,cfg.yaw_axis_max_deg)
                for pitch in s['pitches_deg']])
            cache[step] = centers, segment_coordinates(centers, g, base['segments'])
        centers, coords = cache[step]
        poses = centers.copy()
        valid, shifted = [], []
        for i, c in enumerate(coords):
            side = np.sign(c['d_m'])
            angle = np.deg2rad(c['heading_deg'])
            poses[i,:2] += side * offset * np.round([-np.sin(angle), np.cos(angle)])
            x, y = poses[i,:2]
            lat = c['d_m'] + side * offset
            valid.append(0 <= x < g.map_len and 0 <= y < g.map_width
                and g.half_road < abs(lat) < 2*g.sidewalk_center_offset-g.half_road
                and g.is_installable(x,y,tolerance_m=abs(offset)+.25)
                and branch_frame(x,y,g)[0] == c['branch_id']
                and not (c['branch_id']=='east' and .32 <= c['u'] <= .43)
                and not (c['branch_id']=='west' and c['installation_line_id']=='left' and .70 <= c['u'] <= .80))
            shifted.append(dict(c, d_m=lat, line_offset_m=c['line_offset_m']+offset))
        keep = np.asarray(valid) & stress.outside_footprints(poses, base['boxes'], margin=.25)
        return poses[keep], [c for c, ok in zip(shifted,keep) if ok]
    lat = g.mounting_offset_m + offset
    if not g.road_width_m/2 < lat < g.road_width_m/2+g.sidewalk_width_m:
        raise ValueError('Stripe outside corridor sidewalk')
    coords = np.array(list(product(np.arange(2.,g.length_m,step), [-lat,lat],
        s['heights_m'],s['relative_yaws_deg'],s['pitches_deg'])))
    # Same normal/yaw at a station on all its parallel mounting lines.
    center = coords.copy()
    center[:,1] = np.sign(center[:,1]) * g.mounting_offset_m
    poses = g.poses(center)
    poses[:,:3] = g.points(coords[:,:3])
    u = coords[:,0]/g.length_m
    keep = ~(((u>=.18)&(u<=.23)) | ((u>=.66)&(u<=.70)&(coords[:,1]>0)))
    keep &= stress.outside_footprints(poses,base['boxes'],margin=.25)
    return poses[keep],coords[keep]


def domain(descriptor, sampling, tier, model):
    if tier not in (0,1,2):
        raise ValueError('Invalid tier')
    base = stress.domain(descriptor,sampling)
    counts, target_hash = MAPS[descriptor['name']]
    if hashlib.sha256(base['targets'].tobytes()+base['critical'].tobytes()).hexdigest()!=target_hash:
        raise ValueError('Frozen target support mismatch')
    original, anchors = budget.installation_costs(base,model)
    pieces = {0: (base['poses'],base['canonical'])}
    cache = {}
    for offset in ((-1,1) if tier==1 else (-1,1,-2,2) if tier==2 else ()):
        pieces[offset] = stripe(base,sampling,offset,4,cache)
    if tier==2 and sum(len(p) for p,c in pieces.values()) < 10200:
        for offset in (-1,1):
            pieces[offset] = stripe(base,sampling,offset,2,cache)
    poses = np.concatenate([p for p,c in pieces.values()])
    offsets = np.concatenate([np.full(len(p),o,dtype=int) for o,(p,c) in pieces.items()])
    canon = [c for _,cs in pieces.values() for c in cs]
    if descriptor['track']=='B':
        canon = np.asarray(canon)
    m,n = len(poses), len(base['targets'])
    if m!=counts[tier] or m>12000 or n>200000 or m*n>1_500_000_000 or len(np.unique(poses,axis=0))!=m:
        raise ValueError(f'Unexpected domain: {descriptor["name"]} L{tier}, {m} poses, {n} targets')
    hubs = np.asarray(anchors['hubs_xy'])
    dist = np.linalg.norm(poses[:,None,:2]-hubs[None,:,:],axis=2).min(axis=1)
    costs = np.round(model['base']+model['per_height_m']*np.maximum(0.,poses[:,2]-model['reference_height_m'])
                     +model['per_service_distance_m']*dist,6)
    if not np.array_equal(costs[:len(original)],original):
        raise ValueError('L0 installation costs changed')
    return dict(base,poses=poses,canonical=canon,offsets=offsets,costs=costs,anchors=anchors)


def projection(data, solutions, target):
    d, tc, pp = target['descriptor'],target['canonical'],target['poses']
    sc = data['canonical']
    used = sorted({i for row in solutions for i in row})
    mapped = {i:[] for i in used}
    events = []
    if d['track']=='A':
        groups = {}
        for j,c in enumerate(tc):
            groups.setdefault((c['branch_id'],c['installation_line_id'],c['z_m']),[]).append(j)
        raw = segment_to_target([sc[i] for i in used],target['geometry'],target['segments'])
        for i,p in zip(used,raw):
            c = sc[i]
            ids = np.asarray(groups.get((c['branch_id'],c['installation_line_id'],c['z_m']),[]),int)
            j, shift = None,None
            if len(ids):
                sq = ((pp[ids,:2]-p[:2])**2).sum(axis=1)
                near = ids[sq<=sq.min()+1e-8]
                dy = (pp[near,3]-p[3]+180)%360-180
                j = int(near[np.argmin(dy**2+(pp[near,4]-p[4])**2)])
                mapped[i].append(j)
                shift = float(np.linalg.norm(pp[j,:2]-p[:2]))
            events.append(dict(source_id=i,module=None,target_id=j,xy_shift_m=shift))
    else:
        length = d['length_m']
        source = data['descriptor']
        # Frozen B sources have two symmetric centerlines. Preserve their signed deviation.
        source_center = source['width_m']/2+target['geometry'].sidewalk_width_m/2
        for i in used:
            c = sc[i]
            offset = abs(c[1])-source_center
            for mod in range(d['modules']):
                lo,hi = mod*length/d['modules'],(mod+1)*length/d['modules']
                station = lo+c[0]/source['length_m']*(hi-lo)
                ids = np.flatnonzero((tc[:,0]>=lo)&(tc[:,0]<hi)&(np.sign(tc[:,1])==np.sign(c[1]))
                                     &np.isclose(tc[:,2:],c[2:]).all(axis=1))
                j,shift = None,None
                if len(ids):
                    order = np.lexsort((ids,tc[ids,1],tc[ids,0],abs(target['offsets'][ids]-offset),abs(tc[ids,0]-station)))
                    j = int(ids[order[0]])
                    mapped[i].append(j)
                    raw = target['geometry'].points([[station,np.sign(c[1])*(target['geometry'].mounting_offset_m+offset),c[2]]])
                    shift = float(np.linalg.norm(raw[0,:2]-pp[j,:2]))
                events.append(dict(source_id=i,module=mod,target_id=j,xy_shift_m=shift))
    layouts = [[j for i in row for j in mapped[i]] for row in solutions]
    return list(dict.fromkeys(j for row in layouts for j in row)), events, [len(r)-len(set(r)) for r in layouts]


def propose(root,spec,p,job):
    n,q = len(p['poses']),job['q']
    method = job['method']
    if method=='full':
        return list(range(n)),{}
    if method=='random':
        return sorted(np.random.default_rng(job['seed']).permutation(n)[:q].tolist()),{}
    def optical(ids,double=False):
        poses = p['poses'][ids]
        masks = core._optical_masks(poses.astype(np.float32),p['targets'].astype(np.float32),core._profile_values(p['profile']))
        return core.shortlist(masks,poses,q,double=double)
    if method=='geometry_union':
        return sorted(optical(slice(None))),{}
    if method!='library':
        raise ValueError(method)
    sources = json.loads((root/'library_spec.json').read_text())['sources']
    entries, orders = [],[]
    for d in mechanism.select_sources(sources,p['descriptor'],spec['source_count'],'nearest',None):
        folder = root/'library'/d['name']
        if core.digest(folder/'layouts.json')!=json.loads((folder/'result.json').read_text())['artifact_hashes']['layouts.json']:
            raise RuntimeError('Source layouts checksum mismatch')
        data = json.loads((folder/'layouts.json').read_text())
        order, events, collisions = projection(data,mechanism.source_solutions(data,spec['alternatives']),p)
        orders.append(order)
        entries.append(dict(source=d['name'],projection=events,layout_collisions=collisions))
    pool = list(dict.fromkeys(j for rank in range(max(map(len,orders))) for order in orders for j in order[rank:rank+1]))
    if len(pool)>q:
        chosen,fill = [pool[j] for j in optical(pool,True)],[]
    elif len(pool)==q:
        chosen,fill = pool,[]
    else:
        chosen,fill = mechanism.fill_shortlist(pool,optical(slice(None)),q,n)
    return sorted(chosen+fill),dict(sources=entries,pool=pool,library_ids=chosen,fill_ids=fill)
