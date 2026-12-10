"""Post-validation reporting for the approved development ladder (no solve)."""
from collections import Counter
import json
from statistics import median

import library_rsu_stress as core


def best(trace,t):
    available = [e for e in trace if e['t']<=t and e['metrics']['feasible']]
    return max((e['metrics']['coverage_pct'] for e in available),default=None)


def group(rows,key):
    groups = {}
    for r in rows:
        groups.setdefault(key(r),[]).append(r)
    return groups


def decision(pairs):
    primary = [r for r in pairs if not r['adverse'] and r['method']=='library']
    stages = []
    for tier in range(3):
        cells = group([r for r in primary if r['tier']==tier],lambda r:(r['map'],r['scene']))
        if len(cells)!=4 or any(len(v)!=2 or {r['repeat'] for r in v}!={0,1} for v in cells.values()):
            raise ValueError('Incomplete primary pairs')
        cell_times = [median(r['delta70'] for r in v) for v in cells.values()]
        all_rows = [r for v in cells.values() for r in v]
        has_quality = all(r['loss_pp'] is not None for r in all_rows)
        stages.append(dict(tier=tier,G=median(cell_times),D=median(median(r['loss_pp'] for r in v)
            for v in cells.values()) if has_quality else None,pair_wins=sum(r['delta70']>1 for r in all_rows),
            cell_wins=sum(t>1 for t in cell_times),informative_cells=sum(all(r['event70']!='neither' for r in v)
            for v in cells.values()),events=dict(Counter(r['event70'] for r in all_rows)),
            over_one=sum(r['loss_pp'] is not None and r['loss_pp']>1 for r in all_rows),
            over_three=sum(r['loss_pp'] is not None and r['loss_pp']>3 for r in all_rows)))
    gs = [s['G'] for s in stages]
    ds = [s['D'] for s in stages]
    end = stages[-1]
    label = 'inconclusive'
    if min(s['informative_cells'] for s in stages)>=3:
        if (end['pair_wins']>=5 and end['cell_wins']>=3 and gs[0]<gs[1]<gs[2] and gs[2]-gs[0]>1
                and ds[2] is not None and ds[2]<=1):
            label = 'promising'
        elif (gs[2]<=1 and gs[2]-gs[0]<=1) or (None not in ds and ds[0]<ds[1]<ds[2] and ds[2]>2):
            label = 'unfavorable'
    return label,stages


def report(root):
    from trc_sidewalk_ladder import CHECKPOINTS, read
    trials,pairs,matched = [],[],[]
    work = read(root/'jobs.json')
    if len(work)!=270 or len({j['id'] for j in work})!=270:
        raise ValueError('Incomplete or duplicate schedule')
    traces={}
    for j in work:
        folder = root/'jobs'/j['id']
        validation = read(folder/'validation.json')
        if validation['status']!='passed' or core.digest(folder/'result.json')!=validation['result_sha256']:
            raise ValueError('Unverified input: '+j['id'])
        r = read(folder/'result.json')
        if r['job']!=j:
            raise ValueError('Saved result/schedule mismatch')
        trace = [e for e in r['trace'] if e['metrics']['feasible'] and e['t']<=300]
        traces[j['id']]=trace
        row = dict(id=j['id'],map=j['descriptor']['name'],scene=j['level'],profile=j['profile'],k=j['k'],
            tier=j['tier'],repeat=j['repeat'],method=j['method'],q=j['q'],seed=j['seed'],adverse=j['adverse'],
            **r['times'],pose_count=r['domain']['poses'],queried=r['proposal']['poses'],xyz=r['proposal']['xyz'],
            first_feasible=min((e['t'] for e in trace),default=None),
            first_nonempty=min((e['t'] for e in trace if e['ids']),default=None),
            first50=min((e['t'] for e in trace if e['metrics']['coverage_pct']>=50),default=None),
            first70=min((e['t'] for e in trace if e['metrics']['coverage_pct']>=70),default=None),
            critical_return=(r['metrics'] or {}).get('critical_coverage_pct'),
            overlap_return=(r['metrics'] or {}).get('overlap_pct'),work=json.dumps(r['work']),
            validated=True,validation_sec=validation['wall_sec'],return_status=r['status'])
        for t in CHECKPOINTS:
            row[f'coverage_{t}s']=best(trace,t)
        trials.append(row)
    for cell in group(trials,lambda r:(r['map'],r['scene'],r['tier'],r['repeat'])).values():
        full, = [r for r in cell if r['method']=='full']
        lib, = [r for r in cell if r['method']=='library']
        for r in cell:
            if r is full:
                continue
            a,b = r['first70'],full['first70']
            cf,cm = full['coverage_300s'],r['coverage_300s']
            d = cf-cm if cf is not None and cm is not None else None
            pairs.append(dict(**r,full_id=full['id'],full_coverage=cf,full_first70=b,loss_pp=d,
                loss_relative_pct=100*d/cf if cf and d is not None else None,
                event70=('both' if b is not None else 'method_only') if a is not None
                        else ('full_only' if b is not None else 'neither'),
                delta70=(300 if b is None else b)-(300 if a is None else a)))
            if r['method']=='random':
                # Both arms get the same wall time; no best-of-seeds or conditioning on speed.
                for t in (*CHECKPOINTS,min(300,lib['online'])):
                    x,y=best(traces[lib['id']],t),best(traces[r['id']],t)
                    matched.append(dict(library_id=lib['id'],random_id=r['id'],seed=r['seed'],q=r['q'],t=t,
                        library=x,random=y,difference_pp=x-y if x is not None and y is not None else None))
    label,stages=decision(pairs)
    core.write_csv(root/'trials.csv',trials)
    core.write_csv(root/'pairs.csv',pairs)
    core.write_csv(root/'matched_time_random.csv',matched)
    core.save(root/'report.json',dict(status='complete',validated=len(trials),grade=label,stages=stages,
        scope='Development only. Adverse cell excluded from grade; no optimality or field-safety claim.'))
