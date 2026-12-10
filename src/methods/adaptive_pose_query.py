"""Limited-query proposals using pole geometry and already observed demand."""

import numpy as np
from scipy.spatial import cKDTree


def pose_priority(grid):
    # Prefer road-facing yaw; diversify heights/tilts before repeating.
    return sorted(range(len(grid)), key=lambda j: (abs(grid[j][1]), grid[j][0],
                                                   abs(grid[j][2]), grid[j][1]))


def geometry_seed(xy, grid, limit):
    """Farthest-first in XY, deterministic ties; works with fewer than limit poles."""
    xy = np.asarray(xy)
    n = len(xy)
    if not n or not 0 < limit <= n * len(grid):
        raise ValueError("Invalid initial budget")
    d2 = np.sum((xy - xy.mean(axis=0))**2, axis=1)
    i = int(np.argmin(d2))
    near = np.full(n, np.inf)
    poles = []
    for _ in range(min(n, limit)):
        poles.append(i)
        near = np.minimum(near, np.sum((xy - xy[i])**2, axis=1))
        near[i] = -1
        i = int(np.argmax(near))
    priority = pose_priority(grid)
    return [p * len(grid) + priority[(rank + sweep) % len(grid)]
            for sweep in range((limit + len(poles) - 1) // len(poles))
            for rank, p in enumerate(poles)][:limit]


def initial_prefix(transferred, fallback, size):
    seeds = list(dict.fromkeys(transferred))[:size]
    ids = list(dict.fromkeys([*seeds, *fallback]))[:size]
    if len(ids) != size:
        raise ValueError("Insufficient seed candidates")
    return ids, len(seeds)


def feedback_batch(xy, costs, grid, targets, nr, seen, queried, floor, size):
    """No visibility API, unqueried masks, source layout or arm identifier as input."""
    m, n = len(grid), len(xy)
    used = np.zeros((n, m), dtype=bool)
    q = np.asarray(queried, dtype=int)
    used[q // m, q % m] = True
    if size > used.size - used.sum() or (costs <= 0).any():
        raise ValueError("Invalid query budget or cost")
    def potential(points):
        if len(points) == 0:
            return np.zeros(n)
        return cKDTree(points[:, :2]).query_ball_point(xy, 30., return_length=True)
    score = potential(targets[:nr][~seen[:nr]]) / nr
    if np.count_nonzero(seen[nr:]) < floor:
        score += potential(targets[nr:][~seen[nr:]]) / (len(targets) - nr)
    priority = pose_priority(grid)
    batch = []
    while len(batch) < size:
        counts = used.sum(axis=1)
        eligible = np.flatnonzero(counts < m)
        order = np.lexsort((eligible, counts[eligible],
                            -(score / (costs * (1 + counts)))[eligible]))
        for p in eligible[order[:size - len(batch)]]:
            orient = next(j for j in priority if not used[p, j])
            used[p, orient] = True
            batch.append(int(p*m + orient))
    return batch
