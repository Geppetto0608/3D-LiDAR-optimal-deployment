"""Deterministic constrained greedy baselines; no solver or library access.

The repair method minimizes uncovered requirement counts lexicographically
before maximizing union coverage. Failure to find a feasible set is NOT an
infeasibility certificate. All starts and exchanges share one soft deadline.
"""
import math
import time

import numpy as np

from src.methods.rsu_coverage_milp import assess, compress


def _ranked_seeds(singleton, critical_gain, starts):
    ids = np.arange(len(singleton))
    union_order = np.lexsort((ids, -singleton))
    critical_order = np.lexsort((ids, -critical_gain))
    interleaved = np.column_stack((union_order, critical_order)).ravel().tolist()
    return list(dict.fromkeys(interleaved))[:starts]


def select(poses, masks, critical, k, requirements, *, costs, cost_budget=None,
           critical_ratio=0., method='greedy_repair_swap', seconds=60., starts=8):
    begin = time.perf_counter()
    poses, masks, critical, costs = map(np.asarray, (poses, masks, critical, costs))
    if (poses.ndim != 2 or poses.shape[1] != 5 or not len(poses)
            or not np.isfinite(poses).all() or len(np.unique(poses, axis=0)) != len(poses)
            or masks.dtype != bool or masks.ndim != 2 or masks.shape[0] != len(poses)
            or not masks.shape[1] or critical.dtype != bool or critical.shape != (masks.shape[1],)
            or costs.shape != (len(poses),) or not np.isfinite(costs).all() or np.any(costs < 0)
            or type(k) is not int or k < 1 or type(starts) is not int or starts < 1
            or method not in ('greedy', 'greedy_repair_swap')
            or not np.isfinite(seconds) or seconds <= 0
            or not np.isfinite(critical_ratio) or not 0 <= critical_ratio <= 1
            or (critical_ratio and not critical.any())
            or (cost_budget is not None and (not np.isfinite(cost_budget) or cost_budget < 0))
            or set(requirements) != {'min_separation_m', 'overlap_ratio', 'critical_overlap_ratio'}
            or not np.isfinite(list(requirements.values())).all()
            or requirements['min_separation_m'] < 0
            or not 0 <= requirements['overlap_ratio'] <= 1
            or not 0 <= requirements['critical_overlap_ratio'] <= 1
            or (requirements['critical_overlap_ratio'] and not critical.any())):
        raise ValueError('Invalid greedy coverage problem')
    if masks.size > 1_500_000_000:
        raise ValueError('Dense working-mask safety limit exceeded')
    matrix, weights, region = compress(masks, critical)
    if matrix.nnz > 80_000_000:
        raise ValueError('Sparse incidence safety limit exceeded')
    transpose = matrix.T.tocsr()
    regional = weights * region
    floors = np.array([math.ceil(critical_ratio * critical.sum() - 1e-9),
                       math.ceil(requirements['overlap_ratio'] * masks.shape[1] - 1e-9),
                       math.ceil(requirements['critical_overlap_ratio'] * critical.sum() - 1e-9)])
    trace, best, best_attempt, evaluations = [], None, None, 0

    def expired():
        return time.perf_counter() - begin >= seconds

    def totals(density):
        return np.array([regional @ (density > 0), weights @ (density >= 2),
                         regional @ (density >= 2)])

    def key(ids, density):
        return (-int(np.maximum(floors - totals(density), 0).sum()),
                int(weights @ (density > 0)), -float(costs[sorted(ids)].sum()), -len(ids))

    def record(ids, phase):
        nonlocal best, best_attempt, evaluations
        evaluations += 1
        # Match the saved ID order so floating-point cost sums replay exactly.
        ids = sorted(ids)
        value = assess(poses, masks, ids, critical, requirements, k,
                       candidate_costs=costs, cost_budget=cost_budget,
                       critical_coverage_ratio=critical_ratio)
        density = np.asarray(matrix[:, ids].sum(axis=1)).ravel()
        score = key(ids, density)
        if best_attempt is None or score > best_attempt['score']:
            best_attempt = dict(selected_ids=list(ids), metrics=value, score=score)
        if value['feasible'] and (best is None or score > best['score']):
            best = dict(selected_ids=list(ids), metrics=value, score=score)
            trace.append(dict(elapsed_sec=time.perf_counter()-begin,
                lower=value['covered_count'], coverage_pct=value['coverage_pct'],
                selected_ids=list(ids), phase=phase))
        return score

    def available(ids):
        allowed = np.ones(len(poses), dtype=bool)
        for cid in ids:
            distance = np.linalg.norm(poses[:, :2] - poses[cid, :2], axis=1)
            allowed &= (distance > 1e-8) & (distance >= requirements['min_separation_m'] - 1e-7)
        if cost_budget is not None:
            allowed &= costs + costs[sorted(ids)].sum() <= cost_budget + 1e-7
        return allowed

    def best_add(ids, density, repair):
        nonlocal evaluations
        allowed = available(ids)
        candidates = np.flatnonzero(allowed)
        if len(ids) >= k or not len(candidates):
            return None
        gain = np.asarray(transpose @ (weights * (density == 0))).ravel()
        if repair:
            gains = np.vstack([transpose @ (regional * (density == 0)),
                               transpose @ (weights * (density == 1)),
                               transpose @ (regional * (density == 1))])
            deficit = np.maximum(floors[:, None] - totals(density)[:, None] - gains, 0).sum(axis=0)
        else:
            deficit = np.zeros(len(poses))
        order = np.lexsort((candidates, costs[candidates], -gain[candidates], deficit[candidates]))
        evaluations += len(candidates)
        cid = int(candidates[order[0]])
        return cid

    # The first trajectory is plain marginal-union greedy in every method.
    singleton = np.asarray(transpose @ weights).ravel()
    critical_gain = np.asarray(transpose @ regional).ravel()
    ranked = _ranked_seeds(singleton, critical_gain, starts)
    seeds = [(None, False)]
    if method != 'greedy':
        seeds += [(None, True)] + [(i, True) for i in ranked[:starts]]
    starts_done = 0
    record([], 'empty')
    for seed, repair in seeds:
        if expired():
            break
        ids, density = [], np.zeros(len(weights))
        if seed is not None and available([])[seed]:
            ids = [seed]
            density = matrix[:, seed].toarray().ravel()
            record(ids, 'seed')
        while len(ids) < k and not expired():
            cid = best_add(ids, density, repair)
            if cid is None:
                break
            updated = density + matrix[:, cid].toarray().ravel()
            if not repair and weights @ (updated > 0) <= weights @ (density > 0):
                break
            ids.append(cid)
            density = updated
            record(ids, 'repair_construct' if repair else 'greedy')
        starts_done += 1
        if method == 'greedy':
            break
        # Best-improvement add/delete/one-exchange. Never relax packing/cost.
        while not expired():
            current = key(ids, density)
            chosen, chosen_density, chosen_score = None, None, current
            for removed in [None] + list(ids):
                if expired():
                    break
                base = list(ids) if removed is None else [i for i in ids if i != removed]
                bd = density if removed is None else density - matrix[:, removed].toarray().ravel()
                score = key(base, bd)
                if score > chosen_score:
                    chosen, chosen_density, chosen_score = base, bd, score
                cid = best_add(base, bd, True)
                if cid is not None:
                    nd = bd + matrix[:, cid].toarray().ravel()
                    proposed = sorted(base + [cid])
                    score = key(proposed, nd)
                    if score > chosen_score:
                        chosen, chosen_density, chosen_score = proposed, nd, score
            if chosen is None:
                break
            ids, density = chosen, chosen_density
            record(ids, 'exchange')
    return dict(schema='rsu_greedy_v1', method=method,
        status='feasible' if best is not None else 'no_feasible_found',
        selected_ids=best['selected_ids'] if best is not None else None,
        metrics=best['metrics'] if best is not None else None,
        best_attempt={key: value for key, value in best_attempt.items() if key != 'score'},
        quality_time_trace=trace, wall_sec=time.perf_counter()-begin,
        starts_completed=starts_done, scored_candidates=evaluations,
        termination_reason='soft_deadline' if expired() else 'search_finished',
        upper_bound_count=int(masks.any(axis=0).sum()), bound_source='target_union_only',
        certified_infeasible=False)
