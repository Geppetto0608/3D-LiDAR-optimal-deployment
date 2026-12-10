"""Exact local (at most two sensors) service-and-cost decision on queried masks."""

from collections import defaultdict
from itertools import combinations

import numpy as np


def bits(values):
    values = np.asarray(values, dtype=bool)
    return int.from_bytes(np.packbits(values, bitorder="little").tobytes(), "little")


def opportunity(xy, sites, targets, priority):
    """Planar range proxy for proposals; angular admissibility depends on poles, not pose."""
    vectors = {s:xy[s] - targets[:, :2] for s in sites}
    radial = {s:bits((v*v).sum(axis=1) <= 30.**2) for s,v in vectors.items()}
    angles = {}
    for i,j in combinations(sorted(sites),2):
        a,b = vectors[i][priority],vectors[j][priority]
        norm = np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1)
        allowed = np.zeros(len(targets),dtype=bool)
        allowed[priority] = (norm>1e-10) & ((a*b).sum(axis=1) <= .5*norm+1e-10)
        angles[i,j] = bits(allowed)
    return radial, angles


def permitted(xy, cost, i, j):
    return i != j and cost[i]+cost[j] <= 2.7+1e-9 and np.linalg.norm(xy[i]-xy[j]) >= 4.-1e-8


def solve(ids, masks, costs, xy, grid_size, priority, angles, n, double):
    """Exact within this pool. Costs are compared at 9 decimal places for ties."""
    road_min = (n+4)//5
    service_min = (priority.bit_count()+1)//2
    if not road_min or not service_min or len(set(ids)) != len(ids):
        raise ValueError("Invalid decision inputs")
    best = rank = None
    checked = feasible = max_service = 0

    def visit(plan, cost, union, service):
        nonlocal best, rank, checked, feasible, max_service
        checked += 1
        road, critical = union.bit_count(), service.bit_count()
        if road < road_min:
            return
        max_service = max(max_service,critical)
        if critical < service_min:
            return
        feasible += 1
        key = (round(float(cost),9),-road,-critical,len(plan),plan)
        if rank is None or key<rank:
            rank, best = key, dict(ids=list(plan),cost=float(cost),road_seen=road,priority_seen=critical)

    visit((),0.,0,0)
    groups=defaultdict(list)
    for p in sorted(ids):
        s=p//grid_size
        if costs[s]<=2.7+1e-9:
            groups[s].append(p)
            visit((p,), costs[s], masks[p], 0 if double else masks[p]&priority)
    for i,j in combinations(sorted(groups),2):
        if not permitted(xy,costs,i,j):
            continue
        cost = costs[i]+costs[j]
        ang = angles[i,j]
        for a in groups[i]:
            va = masks[a]
            for b in groups[j]:
                vb = masks[b]
                union = va|vb
                service = (va&vb&ang&priority) if double else (union&priority)
                visit((a,b),cost,union,service)
    return dict(plan=best,road_required=road_min,priority_required=service_min,
                physical_plans=checked,feasible_plans=feasible,
                max_priority_with_road_floor=max_service)
