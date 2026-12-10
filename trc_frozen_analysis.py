"""Read-only analysis of the completed TR-C r1 run under the approved v1.0 plan."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import numpy as np
import pandas as pd


BASE = Path(__file__).resolve().parent
FREEZE = BASE / 'docs/research/TRC_FACTORIAL_ANALYSIS_FREEZE_v1.0.md'
ROOT = Path('/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1')
PINS = {
    'freeze': '616b276a8406d742c7e3ef96a691c6830237b3a636cdd9809ab4c112ba9ef682',
    'spec.json': '1134105daae175b3885cc410a1af46943f73c1152e4e0b918829dfe76446a9cf',
    'source/trc_comparison.py': 'dae2ed38ea21b3e7b9d00b7ebe53306641d24f2f7afedb5f82cd0c14d37baa2f',
}
C = ['geometry', 'scene', 'profile', 'k']
REP = C + ['repeat']
GR = 'greedy_repair_swap'
DUAL = 'two_worker_protocol'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def load(root):
    m, report, val = [read(root / (name + '.json')) for name in ('manifest', 'report', 'validation')]
    check((m['status'], report['status'], val['status']) == ('complete', 'complete', 'passed'), 'closure gate')
    for name, h in PINS.items():
        check(digest(FREEZE if name == 'freeze' else root / name) == h, name)
    for folder, key in [('', 'input_hashes'), ('source', 'source_hashes'), ('', 'library_hashes')]:
        for name, h in m[key].items():
            if key == 'library_hashes' and Path(name).name == 'candidates.npz':
                continue  # Source-only archive, intentionally not copied or consumed by the online worker.
            check(digest(root / folder / name) == h, name)
    spec = read(root / 'spec.json')
    jobs = read(root / 'jobs.json')
    completed = {r['job_id']: r for r in m['completed']}
    cohort = pd.read_csv(root / 'execution_cohorts.csv').set_index('job_id', verify_integrity=True)
    ids = {j['job_id'] for j in jobs}
    check(len(jobs) == len(ids) == len(m['completed']) == 7360 and
          set(completed) == set(cohort.index) == ids, 'job IDs')
    rows = []
    for j in jobs:
        key = j['job_id']
        name = f'jobs/{key}/result.json'
        raw = (root / name).read_bytes()
        check(sha256(raw).hexdigest() == val['artifact_hashes'][name], name)
        r = json.loads(raw)
        check(j == r['job'] and r['status'] == 'complete', key)
        s = r['selection']
        metrics = s['metrics']
        check(metrics is None or (r['validated_direct'] and metrics['feasible']), key)
        n = r['target_count']
        trace = [(p['elapsed_sec'], p['lower']) for p in r['trace'] if p.get('lower') is not None]
        check(all(0 <= count <= n and t >= 0 for t, count in trace), key)
        row = {k: j[k] for k in ('repeat', 'role', 'proposal', 'selector', 'k', 'profile')}
        row.update(geometry=j['descriptor']['name'], scene=j['level'], seed=-1 if j['seed'] is None else j['seed'],
            job_id=key, cohort=cohort.at[key, 'execution_cohort'], status=s['status'],
            upper=s.get('upper_bound_count'), solver_status=s.get('solver_status'),
            bound_source=s.get('bound_source') or (s.get('quality_time_trace') or [{}])[-1].get('bound_source'),
            solver_bound=s.get('solver_best_bound'), gap=s.get('certified_gap'), exact=s.get('discrete_optimal'),
            near=s.get('near_optimal_certified'), process_wall=completed[key]['process_wall_sec'],
            n=n, domain=r['domain_sha256'], query_hash=r['query_ids_sha256'], candidates=r['candidate_count'],
            rays=r['work'].get('rays_submitted', 0), **r['proposal'])
        for f in ('query_count', 'preparation_sec', 'planning_sec', 'visibility_sec', 'selection_sec',
                  'online_sec', 'validation_sec', 'soft_limit_overrun_sec'):
            row[f] = r[f]
        row['other_sec'] = r['preselection_sec'] - sum(r[f] for f in ('preparation_sec','planning_sec','visibility_sec'))
        row['final_pct'] = metrics['coverage_pct'] if metrics else np.nan
        for t in (1, 5, 10, 30, 60):
            row[f'c{t}'] = 100 * max((v for sec,v in trace if sec <= t), default=np.nan) / n
        for q in (50, 70, 90):
            row[f't{q}'] = min((sec for sec,v in trace if sec <= 60 and 100*v/n >= q), default=np.nan)
        rows.append(row)
    df = pd.DataFrame(rows)
    expected = set()
    for d in spec['targets']:
        g = d['name']
        for level, prof, k in product(spec['scene_levels'], spec['profiles'], spec['target_k'][g]):
            cond = (g, level, prof, k)
            expected.add((*cond, 0, 'reference', 'full', 'milp', -1))
            for rep, p in product(range(3), spec['comparison']['proposals']):
                for sel, seed in product([GR, 'milp'] + (['greedy'] if p == 'full' else []),
                                         spec['random_seeds'] if p == 'random' else [-1]):
                    expected.add((*cond, rep, 'online', p, sel, seed))
    check(set(df[REP+['role','proposal','selector','seed']].itertuples(index=False,name=None)) == expected
          and len(expected) == len(df), 'factorial design')
    check(df.groupby(C).domain.nunique().eq(1).all() and df.groupby(
        REP+['proposal','seed','role']).query_hash.nunique().eq(1).all(), 'domain/proposal mismatch')
    check(df.query("proposal != 'full'").query_count.eq(256).all() and
          (df.query("proposal == 'full'").eval('query_count == candidates')).all(), 'query counts')
    refs = df[df.role.eq('reference')].copy()
    online = df[df.role.eq('online')].copy()
    check(len(refs) == 184 and len(online) == 7176, 'role counts')
    original = pd.read_csv(root/'quality_time.csv')
    chk = original[original.checkpoint_sec.eq(60)].set_index('job_id')['coverage_at_checkpoint_pct']
    check(np.allclose(chk.loc[online.job_id], online.c60, equal_nan=True), '60s replay')
    return df, online, refs


def make_pairs(online, refs):
    rcols = ['status','final_pct','upper','n']
    ref = refs[C+rcols].rename(columns={c:'ref_'+c for c in rcols})
    rows = []
    fields = ['cohort','c60','online_sec','job_id','status','rays','t50','t70','t90']
    for libsel in (GR,'milp'):
        left = online.query("proposal == 'library' and selector == @libsel")[REP+fields]
        full = online.query("proposal == 'full' and selector == @libsel")[REP+['cohort','c60']].rename(
            columns={'cohort':'full_cohort','c60':'full_c60'})
        for p,sel in [('full',s) for s in (GR,'milp','greedy')] + [('random',libsel),('geometry_union',libsel)]:
            right = online.query('proposal == @p and selector == @sel')[REP+fields+['seed']]
            x = left.merge(right,on=REP,suffixes=('_lib','_x'),validate='one_to_many')
            x = x.merge(full,on=REP,validate='many_to_one').merge(ref,on=C,validate='many_to_one')
            x['libsel'], x['xproposal'], x['xsel'] = libsel,p,sel
            x['pair_cohort'] = np.where(x.cohort_lib.eq(x.cohort_x),x.cohort_lib,'mismatch')
            lf, xf = x.c60_lib.notna(), x.c60_x.notna()
            x['feas'] = np.select([lf&xf,lf,xf],['both','library_only','x_only'],default='neither')
            x['full60'] = np.where(x.full_cohort.ne(x.cohort_lib),'unmatched',
                                   np.where(x.full_c60.notna(),'observed','not_observed'))
            x['gain'] = x.c60_lib-x.c60_x
            x['loss'] = -x.gain
            x['rel_loss'] = 100*x.loss/x.c60_x.where(x.c60_x.ne(0))
            x['time_saved'] = x.online_sec_x-x.online_sec_lib
            x['ref_loss_upper'] = 100*x.ref_upper/x.ref_n-x.c60_lib
            x['ref_incumbent_minus_library'] = x.ref_final_pct-x.c60_lib
            check(not ((x.ref_status.eq('infeasible') & (lf|xf)) |
                  x.ref_loss_upper.lt(-1e-7) | (100*x.ref_upper/x.ref_n-x.c60_x).lt(-1e-7)).any(), 'reference contradiction')
            rows.append(x)
    return pd.concat(rows,ignore_index=True)


def stats(series):
    s=series.dropna()
    return dict(n=len(s),mean=s.mean(),p50=s.median(),p75=s.quantile(.75),
                p90=s.quantile(.9),p95=s.quantile(.95),max=s.max(),min=s.min())


def analyze(out, df, online, refs, pairs, offline):
    def save(name, data):
        data.to_csv(out/(name+'.csv'), index=False)
    save('jobs', df)
    save('pairs', pairs)
    save('references',refs)
    keys=['libsel','xproposal','xsel','pair_cohort']
    save('pair_cohorts',pairs.groupby(keys).size().reset_index(name='pairs'))
    matched=pairs[pairs.pair_cohort.isin([DUAL,'serial'])].copy()
    feas=[]; summaries=[]; maps=[]; reps=[]; conds=[]; strata=[]; impact=[]
    for labels,g in matched.groupby(keys):
        tags=dict(zip(keys,labels))
        for seed,h in [('all',g)]+([(str(s),a) for s,a in g.groupby('seed')] if tags['xproposal']=='random' else []):
            w=1/3 if tags['xproposal']=='random' and seed=='all' else 1
            for kind in ['both','library_only','x_only','neither']:
                sub=h[h.feas.eq(kind)]
                row=dict(**tags,seed=seed,kind=kind,raw=len(sub),raw_den=len(h),weighted=len(sub)*w,weighted_den=len(h)*w)
                row.update({'full_'+v:sum(sub.full60.eq(v))*w for v in ('observed','not_observed','unmatched')})
                row.update({'long_'+v:sum(sub.ref_status.eq(v))*w for v in ('feasible','infeasible')})
                row['long_unresolved']=len(sub)*w-row['long_feasible']-row['long_infeasible']
                feas.append(row)
        metrics=['gain','loss','rel_loss','time_saved','ref_loss_upper','ref_incumbent_minus_library']
        rep=g.groupby(REP)[metrics].mean()
        rep['matched_seeds']=g.groupby(REP).size()
        rep['both_feasible']=g.groupby(REP).gain.count()
        rep['x_feasible']=g.groupby(REP).c60_x.count()
        reps.append(rep.reset_index().assign(**tags))
        condition=rep.groupby(C)[metrics].mean()
        condition['usable_repeats']=rep.groupby(C).gain.count()
        conds.append(condition.reset_index().assign(**tags))
        m=condition.groupby('geometry')[metrics].mean()
        m['usable_conditions']=condition.groupby('geometry').gain.count()
        maps.append(m.reset_index().assign(**tags))
        for metric in metrics:
            ms=m[metric].dropna(); loo=[ms.drop(i).mean() for i in ms.index] if len(ms)>1 else []
            summaries.append(dict(**tags,metric=metric,matched=len(g),**stats(g[metric]),
                macro=ms.mean(),maps=len(ms),min_map=ms.min(),max_map=ms.max(),
                loo_min=min(loo,default=np.nan),loo_max=max(loo,default=np.nan)))
        v=g.loss.dropna()
        impact.append(dict(**tags,n=len(v),within1=sum(v<=1),gt3=sum(v>3),gt05=sum(v>.5),
            gt2=sum(v>2),gt5=sum(v>5),zero_x_feasible=sum(g.c60_x.eq(0)&g.c60_lib.notna())))
        c=condition.reset_index()
        c['track']=c.geometry.str.extract('target_([ab])_')[0]
        for axis in ['track','scene','profile','k']:
            for value, a in c.groupby(axis):
                vmap=a.groupby('geometry').gain.mean().dropna()
                strata.append(dict(**tags,axis=axis,value=value,maps=len(vmap),conditions=a.gain.count(),macro_gain=vmap.mean()))
        if tags['xproposal']=='random':
            rr=rep[rep.both_feasible.eq(3)].groupby(C).gain.mean().groupby('geometry').mean().dropna()
            summaries.append(dict(**tags, metric='gain_all_3_seeds',matched=len(rep),n=sum(rep.both_feasible.eq(3)),
                                  maps=len(rr),macro=rr.mean()))
    for name,rows in [('feasibility',feas),('effects',summaries),('loss_thresholds',impact),('subgroups',strata)]:
        save(name,pd.DataFrame(rows))
    for name,rows in [('maps',maps),('conditions',conds),('repeats',reps)]: save(name,pd.concat(rows,ignore_index=True))
    phase=['preparation_sec','planning_sec','visibility_sec','selection_sec','other_sec','online_sec','validation_sec',
           'process_wall','rays','query_count','library_count','geometry_fill_count','soft_limit_overrun_sec']
    group=['cohort','proposal','selector']
    save('phase_means',online.groupby(group)[phase].mean().join(online.groupby(group).size().rename('jobs')).reset_index())
    save('phase_medians',online.groupby(group)[phase].median().reset_index())
    save('termination',df.groupby(['role','cohort','proposal','selector','status']).size().reset_index(name='jobs'))
    events=[]
    for labels,g in online.groupby(group):
        tags=dict(zip(group,labels))
        for t in [1,5,10,30,60]:
            col=g[f'c{t}']
            events.append(dict(**tags,kind='feasible_by_sec',level=t,total=len(col),observed=col.count(),
                               not_observed=col.isna().sum(),mean_if_observed=col.mean(),median_if_observed=col.median()))
        for q in [50,70,90]:
            col=g[f't{q}']
            events.append(dict(**tags,kind='target_by_60',level=q,total=len(col),observed=col.count(),
                               not_observed=col.isna().sum(),mean_if_observed=col.mean(),median_if_observed=col.median()))
    save('events',pd.DataFrame(events))
    am=[]
    for labels,g in matched[matched.xproposal.eq('full')].groupby(keys):
        for q in [50,70,90]:
            t,u=g[f't{q}_lib'],g[f't{q}_x']
            delta=u-t; pos=delta.gt(0)
            table=g[REP+['job_id_lib','job_id_x']].assign(**dict(zip(keys,labels)),quality=q,t_lib=t,t_full=u,
                reason=np.select([delta.isna(),pos],['not_both_reached','positive_saving'],default='no_saving'),
                break_even=np.ceil(offline/delta.where(pos)))
            for n in [1,10,100,1000]:
                table[f'library_total_{n}']=(offline+n*t).where(delta.notna())
                table[f'full_total_{n}']=(n*u).where(delta.notna())
            am.append(table)
    save('amortization_matched',pd.concat(am,ignore_index=True))
    # Same repeat, cohort and all four feasible: selector-by-proposal interaction.
    different=[]
    for (p,co),g in matched[matched.xsel.eq(matched.libsel)].groupby(['xproposal','pair_cohort']):
        wide=g.pivot(index=REP+['seed'],columns='libsel',values=['gain','c60_lib','c60_x']).dropna()
        sub=wide.index.to_frame(index=False).assign(xproposal=p,cohort=co)
        for key,col in [('lib_selector_effect','c60_lib'),('x_selector_effect','c60_x'),('interaction','gain')]:
            sub[key]=(wide[col]['milp']-wide[col][GR]).to_numpy()
        different.append(sub)
    save('interaction',pd.concat(different,ignore_index=True))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    check(a.out.resolve()!=a.root.resolve() and not a.out.resolve().is_relative_to(a.root.resolve()),'no writes inside run')
    check(not a.out.exists(),'new output directory required')
    df,on,ref=load(a.root)
    pairs=make_pairs(on,ref)
    a.out.mkdir(parents=True,exist_ok=False)
    analyze(a.out,df,on,ref,pairs,read(a.root/'offline_cost.json')['recorded_source_worker_sum_sec'])
    metadata=dict(pins=PINS, analysis_sha256=digest(Path(__file__)), root=str(a.root.resolve()),
        jobs=len(df), online=len(on), reference=len(ref), cohorts=dict(Counter(df.cohort)),
        metadata_sha256={name:digest(a.root/name) for name in ('manifest.json','validation.json','report.json',
            'execution_cohorts.csv','quality_time.csv','jobs.json','offline_cost.json')})
    (a.out/'analysis.json').write_text(json.dumps(metadata,indent=2)+'\n')


if __name__=='__main__':
    main()
