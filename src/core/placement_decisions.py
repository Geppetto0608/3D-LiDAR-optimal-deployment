"""Decision summaries without treating failed heuristics as impossibility proofs."""
import math

import numpy as np


def amortization(offline_sec, reuse_online_sec, baseline_online_sec, reuse_counts):
    values = [offline_sec, reuse_online_sec, baseline_online_sec]
    if not np.isfinite(values).all() or min(values) < 0 or any(type(n) is not int or n < 1 for n in reuse_counts):
        raise ValueError('Invalid timing/amortization inputs')
    saving = baseline_online_sec - reuse_online_sec
    return dict(break_even_reuses=math.ceil(offline_sec / saving) if saving > 0 else None,
        scope='Accounting scenario only; requires matched quality/feasibility and timing boundaries',
        scenarios=[dict(reuses=n, reuse_total_sec=offline_sec+n*reuse_online_sec,
                        baseline_total_sec=n*baseline_online_sec,
                        amortized_reuse_sec=offline_sec/n+reuse_online_sec) for n in reuse_counts])


def regional_coverage(density, region_ids):
    density, regions = np.asarray(density), np.asarray(region_ids)
    if density.ndim != 1 or regions.shape != density.shape or not len(density) or np.any(density < 0):
        raise ValueError('Invalid density/region arrays')
    return [dict(region_id=int(r), targets=int((regions == r).sum()),
                 covered=int(np.count_nonzero(density[regions == r])),
                 coverage_pct=100*float(np.count_nonzero(density[regions == r]))/int((regions == r).sum()),
                 double_pct=100*float(np.count_nonzero(density[regions == r] >= 2))/int((regions == r).sum()))
            for r in np.unique(regions)]


def sensor_bracket(rows, target_count, required_ratio):
    """At-most-K nested domains, fixed constraints/budget except K are REQUIRED."""
    if type(target_count) is not int or target_count < 1 or not 0 <= required_ratio <= 1:
        raise ValueError('Invalid target requirement')
    target = math.ceil(target_count * required_ratio - 1e-9)
    if len({r['k'] for r in rows}) != len(rows):
        raise ValueError('Duplicate K rows')
    lower, achieved = 0, []
    for row in rows:
        k = row['k']
        if type(k) is not int or k < 0:
            raise ValueError('Invalid K')
        feasible = row.get('feasible_count')
        upper = row.get('certified_upper_count')
        if upper is not None and (not np.isfinite(upper) or upper < 0):
            raise ValueError('Invalid certificate')
        if feasible is not None:
            if not np.isfinite(feasible) or not 0 <= feasible <= target_count:
                raise ValueError('Invalid feasible objective')
            if upper is not None and upper + 1e-5 < feasible:
                raise ValueError('Upper bound contradicts feasible objective')
            if feasible >= target:
                achieved.append(k)
        if row.get('certified_infeasible', False) or (upper is not None and upper < target - 1e-5):
            lower = max(lower, k+1)
    high = min(achieved) if achieved else None
    if high is not None and lower > high:
        raise ValueError('Contradictory nested-domain certificates')
    return dict(required_count=target, lower_k=lower, upper_k=high,
                exact=high is not None and lower == high,
                scope='Only supplied finite candidate domain and fixed nested constraints')
