"""Window-balanced supervised routing of a fixed number of target queries."""
from collections import Counter

import numpy as np

FEATURES = ("station_error", "source_frequency", "source_opportunity", "local_opportunity",
            "source_probe_exposure", "local_probe_exposure", "source_probed_fraction",
            "local_probed_fraction", "absolute_source_probe_difference")


def fit(samples):
    if len({s["window"] for s in samples}) < 2:
        raise ValueError("Need labels from at least two training windows")
    counts = Counter(s["window"] for s in samples)
    w = np.array([1 / (len(counts) * counts[s["window"]]) for s in samples])
    x = np.asarray([s["features"] for s in samples], dtype=float)
    y = np.asarray([s["label"] for s in samples], dtype=float)
    if x.shape != (len(y), len(FEATURES)) or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Invalid training matrix")
    mean = w @ x
    intercept = float(w @ y)
    xc = x - mean
    coef = np.linalg.solve(xc.T @ (w[:, None] * xc) + .1 * np.eye(x.shape[1]),
                           xc.T @ (w * (y - intercept)))
    return dict(features=list(FEATURES), center=mean.tolist(), intercept=intercept,
                coefficients=coef.tolist(), window_counts=dict(sorted(counts.items())), penalty=.1)


def predict(model, x):
    return float(model["intercept"] + (np.asarray(x) - model["center"]) @ model["coefficients"])


def shortlist(bins, probes, fill, model, arm, budget):
    order = dict.fromkeys(probes)
    if len(order) != len(probes) or len(order) > budget:
        raise ValueError("Invalid probe budget")
    positions = Counter()
    history = []
    sweep = 0
    while len(order) < budget:
        before = len(order)
        for k, b in enumerate(bins):
            x = b["features"]
            if x is None:
                first = "source" if b["source"] else "local"
            elif arm == "learned":
                first = "source" if predict(model, x) > 0 else "local"
            elif arm == "rule":
                first = "source" if x[0] <= .2 and x[-1] <= .25 else "local"
            elif arm == "alternating":
                first = ("source", "local")[(k+sweep) % 2]
            elif arm in ("source", "local"):
                first = arm
            else:
                raise ValueError(arm)
            for route in (first, "source" if first == "local" else "local"):
                offers = b[route]
                while positions[k,route] < len(offers):
                    ids = offers[positions[k,route]]["ids"]
                    positions[k,route] += 1
                    added = [p for p in ids if p not in order][:budget-len(order)]
                    if added:
                        order.update(dict.fromkeys(added))
                        history.append(dict(bin=k, preferred=first, route=route, added=added))
                        break
                else:
                    continue
                break
            if len(order) == budget:
                break
        if len(order) == before:
            break
        sweep += 1
    for p in fill:
        if len(order) >= budget:
            break
        if p not in order:
            order[p] = None
            history.append(dict(route="fill", added=[p]))
    if len(order) != budget:
        raise ValueError("Insufficient legal domain")
    return list(order), history
