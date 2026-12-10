"""Approved sidewalk-width development ladder. Default is a read-only plan."""
import argparse
from collections import Counter
from importlib import metadata
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np
import psutil

import library_rsu_stress as core
import library_budget_study as budget
import library_mechanism_study as mechanism
from src.methods.rsu_coverage_greedy import select
from src.methods.rsu_coverage_milp import assess
from src.roadside.sidewalk_ladder import MAPS, domain, projection, propose, stress
from trc_comparison import worker_environment


BASE = Path(__file__).resolve().parent
PARENT = Path('/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1')
DEFAULT = PARENT.with_name('trc_sidewalk_width_ladder_dev_v1')
PLAN = 'docs/research/TRC_SIDEWALK_WIDTH_LADDER_PLAN_20261204.md'
PLAN_HASH = '322c89d8e131538fec3f1e1f5fded649fb5afa8178ef89889eb06cb4c2de1544'
PARENT_SPEC = '1134105daae175b3885cc410a1af46943f73c1152e4e0b918829dfe76446a9cf'
OVERLAYS = ['trc_sidewalk_ladder.py','src/roadside/sidewalk_ladder.py','trc_ladder_report.py']
CHECKPOINTS = (1,5,10,30,60,120,300)


def read(p):
    return json.loads(p.read_bytes())


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def jobs(spec):
    rows = []
    for d in spec['targets']:
        if d['name'] not in MAPS:
            continue
        adverse = d['name'].endswith('l180')
        for level in (['dense'] if adverse else ['mixed','dense']):
            for tier in range(3):
                for rep in range(2):
                    for method,q in [('library',256),('geometry_union',256),('random',256),('random',512),('full',None)]:
                        for seed in (range(3) if method=='random' else [None]):
                            rows.append(dict(descriptor=d,level=level,tier=tier,repeat=rep,method=method,q=q,seed=seed,
                                k=2 if adverse else 3,profile='cost' if adverse else 'cost_critical60',adverse=adverse))
    np.random.default_rng(912).shuffle(rows)
    check(len(rows)==270,'Expected 270 jobs')
    return [dict(j,id=f'job_{i:03d}') for i,j in enumerate(rows)]


def checked_copy(src,dst,expected):
    check(core.digest(src)==expected,f'Input changed: {src}')
    dst.parent.mkdir(exist_ok=True,parents=True)
    shutil.copy2(src,dst)
    check(core.digest(dst)==expected,f'Copy mismatch: {dst}')
    return expected


def resources(root):
    check(shutil.disk_usage(root).free>=10*2**30 and core.available_ram()>=24,
          'Insufficient disk (<10 GiB) or available RAM (<24 GiB)')


def prepare(root):
    resources(root.parent)
    parent = read(PARENT/'manifest.json')
    check([parent['status'],read(PARENT/'report.json')['status'],read(PARENT/'validation.json')['status']]
          ==['complete','complete','passed'],'Parent campaign not validated')
    check(core.digest(BASE/PLAN)==PLAN_HASH and core.digest(PARENT/'spec.json')==PARENT_SPEC,'Unapproved plan or spec')
    root.mkdir(exist_ok=False)
    pins = {}
    def copy(src,relative,expected):
        pins[relative] = checked_copy(src,root/relative,expected)
    copy(BASE/PLAN,'approved_plan.md',PLAN_HASH)
    for name,sha in parent['source_hashes'].items():
        copy(PARENT/'source'/name,'source/'+name,sha)
    for name in OVERLAYS:
        check('source/'+name not in pins,'Refusing to overwrite parent frozen code')
        copy(BASE/name,'source/'+name,core.digest(BASE/name))
    for name in ['spec.json','library_spec.json']:
        copy(PARENT/name,name,parent['input_hashes'][name])
    for name,h in parent['library_hashes'].items():
        if Path(name).name in ('layouts.json','result.json'):
            copy(PARENT/name,name,h)
    core.save(root/'jobs.json',jobs(read(root/'spec.json')))
    pins['jobs.json'] = core.digest(root/'jobs.json')
    cpu = min(os.sched_getaffinity(0))
    core.save(root/'freeze.json',dict(pins=pins,parent=str(PARENT),approval='시작하자',
        approval_observed_at='2026-12-04T21:14:14+09:00',frozen_at=core.now(),cpu=cpu,hardware=core.hardware(root),
        packages={k:metadata.version(k) for k in ['numpy','scipy','open3d','psutil']},python=sys.version,
        selector='greedy_repair_swap',starts=8,deadline_sec=300,repeat=2,shuffle_seed=912))
    core.save(root/'manifest.json',dict(status='prepared',total=270,completed=0,validated=0,
        freeze_sha256=core.digest(root/'freeze.json')))


def integrity(root):
    check(core.digest(root/'freeze.json')==read(root/'manifest.json')['freeze_sha256'],'Freeze changed')
    for rel,h in read(root/'freeze.json')['pins'].items():
        check(core.digest(root/rel)==h,'Frozen file mismatch: '+rel)


def lookup(p, job, spec):
    f = spec['profiles'][job['profile']]
    return dict(candidate_costs=p['costs'],cost_budget=f['cost_per_k']*job['k'],
                critical_coverage_ratio=f['critical_coverage_ratio'])


def digest_array(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def preflight(root):
    integrity(root)
    spec = read(root/'spec.json')
    sources = read(root/'library_spec.json')['sources']
    checks = []
    for d in spec['targets']:
        if d['name'] not in MAPS:
            continue
        old = stress.domain(d,spec['sampling'])
        previous = {}
        old_cost,old_hubs = budget.installation_costs(old,spec['cost_model'])
        for tier in range(3):
            p = domain(d,spec['sampling'],tier,spec['cost_model'])
            xy = {tuple(pose):float(cost) for pose,cost in zip(p['poses'],p['costs'])}
            check(previous.items()<=xy.items(),'Non-nested physical poses or costs')
            previous = xy
            check(p['anchors']==old_hubs,'Service hubs changed')
            if tier==0:
                check(np.array_equal(p['poses'],old['poses']) and np.array_equal(old_cost,p['costs']),'L0 changed')
            for level in ('mixed','dense'):
                mesh,baseline = stress.scene(p,level),stress.scene(old,level)
                check(all(np.array_equal(np.asarray(getattr(mesh,k)),np.asarray(getattr(baseline,k)))
                          for k in ['vertices','triangles']),'Scene changed')
            for seed in range(3):
                both = [propose(root,spec,p,dict(method='random',q=q,seed=seed))[0]
                        for q in (256,512)]
                check(len(set(both[0]))==256 and len(set(both[1]))==512 and set(both[0])<=set(both[1]),'Random prefix')
            for s in mechanism.select_sources(sources,d,3,'nearest',None):
                data = read(root/'library'/s['name']/'layouts.json')
                solutions = mechanism.source_solutions(data,spec['alternatives'])
                order,events,_ = projection(data,solutions,p)
                if tier==0:
                    check(order==stress.transfer_ids(data,solutions,old)[0],'L0 projection mismatch')
                if d['track']=='B':
                    # An exact station/centerline match always wins over a lateral shift.
                    for e in events:
                        j = e['target_id']
                        if j is not None and p['offsets'][j]!=0:
                            v = p['canonical'][j]
                            check(not np.any((p['offsets']==0)&np.all(p['canonical'][:,[0,2,3,4]]==v[[0,2,3,4]],axis=1)
                                &(np.sign(p['canonical'][:,1])==np.sign(v[1]))),'Unexpected lateral tie')
            check(np.all(stress.outside_footprints(p['poses'],p['boxes'],margin=.25)),'Occupied stripe')
            if tier==2:
                fixture = [int(np.flatnonzero(p['offsets']==v)[0]) for v in (0,-1,1,-2,2)]
                a,_,_ = core.query(mesh,p,fixture)
                b,_,_ = core.query(stress.scene(p,'dense'),p,fixture,direct=True)
                check(np.array_equal(a,b),'Stripe direct/cached mask mismatch')
                # Narrow physical fixture uses the genuine selector and cost/spacing rules.
                fcost = p['costs'][fixture]
                sol = select(p['poses'][fixture],a,p['critical'],3,spec['requirements'],costs=fcost,cost_budget=3.75)
                for item in sol['quality_time_trace']:
                    value = assess(p['poses'][fixture],b,item['selected_ids'],p['critical'],spec['requirements'],3,
                                   candidate_costs=fcost,cost_budget=3.75)
                    check(value['feasible'] and value['covered_count']==item['lower'] and item['elapsed_sec']>=0,'Fixture trace')
            checks.append(dict(name=d['name'],tier=tier,poses=len(xy),target_hash=MAPS[d['name']][1]))
    check(len(checks)==9,'Incomplete preflight')
    # Replay one cheap real worker, including the saved trace/density path,
    # outside the 270 timed jobs. Never expose this fixture to a main worker.
    fixture=root/'preflight_fixture'
    fixture.mkdir()
    shutil.copy2(root/'spec.json',fixture/'spec.json')
    j=dict(id='smoke',method='random',q=32,seed=0,repeat=0,tier=0,level='mixed',profile='cost',k=2,
           descriptor=next(d for d in spec['targets'] if d['name']=='target_b_l160'))
    worker(fixture,j,False)
    worker(fixture,j,True)
    check(read(fixture/'jobs/smoke/validation.json')['status']=='passed','Fixture worker validation failed')
    core.save(root/'preflight.json',dict(status='passed',domains=checks,physical_worker_fixture='passed',at=core.now()))


def stripe_counts(p,ids):
    return dict(sorted(Counter(str(p['offsets'][i]) for i in ids).items()))


def metrics(p,ids,mask,req,k,opts):
    return assess(p['poses'][ids],mask,list(range(len(ids))),p['critical'],req,k,
        **dict(opts,candidate_costs=p['costs'][ids]))


def worker(root,j,validation):
    directory = root/'jobs'/j['id']
    if not validation:
        directory.mkdir(parents=True,exist_ok=False)
    begin = time.perf_counter()
    spec = read(root/'spec.json')
    p = domain(j['descriptor'],spec['sampling'],j['tier'],spec['cost_model'])
    opts = lookup(p,j,spec)
    mesh = stress.scene(p,j['level'])
    if validation:
        result = read(directory/'result.json')
        check(result['job']==j and result['pose_hash']==digest_array(p['poses']),'Job/geometry replay mismatch')
        trace = result['trace']
        unique = sorted({i for e in trace for i in e['ids']} | set(result['selected'] or []))
        checked,_,work = core.query(mesh,p,unique,direct=True)
        index = {cid:i for i,cid in enumerate(unique)}
        with np.load(directory/'deployment.npz',allow_pickle=False) as saved:
            for e in trace + ([dict(ids=result['selected'],metrics=result['metrics'])] if result['selected'] is not None else []):
                ids = e['ids']
                sub = checked[[index[i] for i in ids]]
                value = metrics(p,ids,sub,spec['requirements'],j['k'],opts)
                check(value==e['metrics'] and value['feasible'],'Direct replay mismatch')
            ids = result['selected'] or []
            check(np.array_equal(saved['poses'],p['poses'][ids]) and np.array_equal(saved['density'],
                  checked[[index[i] for i in ids]].sum(axis=0,dtype=np.int32)),'Saved deployment mismatch')
        core.save(directory/'validation.json',dict(status='passed',work=work,trace_poses=len(unique),
            result_sha256=core.digest(directory/'result.json'),wall_sec=time.perf_counter()-begin))
        return
    prepared = time.perf_counter()
    ids,meta = propose(root,spec,p,j)
    check(len(ids)==len(set(ids))==(j['q'] or len(p['poses'])),'Proposal cardinality mismatch')
    proposed = time.perf_counter()
    masks,_,work = core.query(mesh,p,ids)
    ready = time.perf_counter()
    subset = p['poses'][ids]
    subset_cost = p['costs'][ids]
    selection_start = time.perf_counter()
    rem = 300-(selection_start-begin)
    sol = select(subset,masks,p['critical'],j['k'],spec['requirements'],costs=subset_cost,
        cost_budget=opts['cost_budget'],critical_ratio=opts['critical_coverage_ratio'],seconds=rem,starts=8
        ) if rem>0 else dict(selected_ids=None,metrics=None,quality_time_trace=[],status='budget_exhausted_before_selection')
    returned = time.perf_counter()
    trace = []
    for e in sol['quality_time_trace']:
        ii = [ids[i] for i in e['selected_ids']]
        value = metrics(p,ii,masks[e['selected_ids']],spec['requirements'],j['k'],opts)
        check(value['feasible'] and value['covered_count']==e['lower'],'Trace replay mismatch')
        trace.append(dict(t=selection_start-begin+e['elapsed_sec'],ids=ii,metrics=value,phase=e['phase']))
    selected = None if sol['selected_ids'] is None else [ids[i] for i in sol['selected_ids']]
    if selected is not None:
        trace.append(dict(t=returned-begin,ids=selected,metrics=sol['metrics'],phase='return'))
    def size(items):
        a = p['poses'][items]
        return dict(poses=len(a),xy=len(np.unique(a[:,:2],axis=0)),xyz=len(np.unique(a[:,:3],axis=0)))
    if meta:
        hit = [e['target_id'] for s in meta['sources'] for e in s['projection'] if e['target_id'] is not None]
        meta['projection_successes'] = len(hit)
        meta['projection_collisions'] = len(hit)-len(set(hit))
        for name,items in dict(projected=hit,pool=meta['pool'],proposed=ids,chosen=selected or []).items():
            meta[name+'_by_offset'] = stripe_counts(p,items)
        for name in ('library_ids','fill_ids'):
            meta[name+'_by_offset'] = stripe_counts(p,meta[name])
            meta[name+'_selected_by_offset'] = stripe_counts(p,sorted(set(meta[name])&set(selected or [])))
    core.save(directory/'proposal.json',dict(ids=ids,offsets=p['offsets'][ids].tolist(),**meta))
    np.savez_compressed(directory/'deployment.npz',poses=p['poses'][selected or []],
                        density=masks[sol['selected_ids'] or []].sum(axis=0,dtype=np.int32))
    core.save(directory/'result.json',dict(job=j,status=sol['status'],selected=selected,metrics=sol['metrics'],
        trace=trace,work=work,domain=size(list(range(len(p['poses'])))),proposal=size(ids),deployment=size(selected or []),
        target_count=len(p['targets']),critical_count=int(p['critical'].sum()),pose_hash=digest_array(p['poses']),
        times=dict(prepare=prepared-begin,proposal=proposed-prepared,visibility=ready-proposed,
                   selection=returned-ready,online=returned-begin),anchors=p['anchors']))


def sampler(pid,cpu):
    mem=psutil.virtual_memory()
    ps=psutil.Process(pid)
    with ps.oneshot():
        rss=ps.memory_info().rss
        ct=ps.cpu_times()
    # Raw cumulative counters permit interval CPU utilization and device I/O reconstruction.
    mount = next((m for m in psutil.disk_partitions(all=True) if m.mountpoint=='/mnt/hdd'),None)
    dev=Path(mount.device).name if mount else ''
    disk=psutil.disk_io_counters(perdisk=True).get(dev)
    psi={k:(Path('/proc/pressure')/k).read_text().strip() for k in ('cpu','io') if (Path('/proc/pressure')/k).exists()}
    return dict(at=core.now(),monotonic=time.monotonic(),load=os.getloadavg(),cpu=cpu,
        cpu_cumulative=psutil.cpu_times(percpu=True)[cpu]._asdict(),available=mem.available,swap=psutil.swap_memory().used,
        rss=rss,worker_cpu_sec=ct.user+ct.system,device=dev,device_io=disk._asdict() if disk else None,psi=psi)


def monitored(root,mode,index=None):
    state=read(root/'freeze.json')
    cpu=state['cpu']
    label=mode+(f'_{index:03d}' if index is not None else '')
    cmd=[sys.executable,'-B','-u',str(root/'source/trc_sidewalk_ladder.py'),mode,'--execute','--output',str(root)]
    if index is not None:
        cmd+=['--index',str(index)]
    start=time.perf_counter()
    with (root/'logs'/f'{label}.log').open('x') as log, (root/'load'/f'{label}.jsonl').open('x') as samples:
        proc=subprocess.Popen(cmd,cwd=root/'source',env=worker_environment(),stdout=log,stderr=subprocess.STDOUT,
            preexec_fn=lambda:os.sched_setaffinity(0,{cpu}))
        try:
            while True:
                try:
                    stats=sampler(proc.pid,cpu)
                    samples.write(json.dumps(dict(label=label,**stats))+'\n')
                    samples.flush()
                    check(stats['rss']<16*2**30,'16 GiB RSS guard exceeded')
                except (psutil.NoSuchProcess,ProcessLookupError):
                    pass
                try:
                    code=proc.wait(timeout=5.)
                    break
                except subprocess.TimeoutExpired:
                    continue
            samples.write(json.dumps(dict(label=label,at=core.now(),event='exit',returncode=code,
                worker_wall_sec=time.perf_counter()-start,load=os.getloadavg(),available=psutil.virtual_memory().available))+'\n')
            check(code==0,'Failed '+label+'; see logs/'+label+'.log')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def supervisor(root):
    from trc_ladder_report import report
    m=read(root/'manifest.json')
    check(m['status']=='passed_preflight','Preflight not passed')
    (root/'supervisor.lock').touch(exist_ok=False)
    try:
        integrity(root)
        for phase,field in [('worker','completed'),('validate','validated')]:
            for i,j in enumerate(read(root/'jobs.json')):
                resources(root)
                m.update(status=phase,current=j['id'],updated_at=core.now())
                core.save(root/'manifest.json',m)
                monitored(root,phase,i)
                m[field]=i+1
                print(core.now(),phase,i+1,'/ 270',flush=True)
        integrity(root)
        report(root)
        m.update(status='complete',current=None,finished_at=core.now())
    except BaseException as e:
        m.update(status='failed',error=str(e),updated_at=core.now())
        raise
    finally:
        core.save(root/'manifest.json',m)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=['plan','launch','preflight','supervise','worker','validate'],nargs='?',default='plan')
    ap.add_argument('--output',type=Path,default=DEFAULT)
    ap.add_argument('--index',type=int)
    ap.add_argument('--execute',action='store_true')
    a=ap.parse_args()
    root=a.output.resolve()
    if a.mode=='plan':
        print(json.dumps(dict(jobs=len(jobs(read(PARENT/'spec.json'))),map_counts={k:v[0] for k,v in MAPS.items()},
                              output=str(root),exists=root.exists(),plan_sha256=core.digest(BASE/PLAN))))
        return
    check(a.execute,'Use --execute for a write or computation')
    if a.mode=='launch':
        prepare(root)
        for n in ('logs','load','jobs'):
            (root/n).mkdir()
        m=read(root/'manifest.json')
        try:
            monitored(root,'preflight')
            check(read(root/'preflight.json')['status']=='passed','Missing preflight')
            m.update(status='passed_preflight')
            core.save(root/'manifest.json',m)
            cmd=[sys.executable,'-B','-u',str(root/'source/trc_sidewalk_ladder.py'),'supervise','--output',str(root),'--execute']
            with (root/'launcher.log').open('x') as log:
                proc=subprocess.Popen(cmd,cwd=root/'source',env=worker_environment(),start_new_session=True,
                    stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
            core.save(root/'launch.json',dict(pid=proc.pid,at=core.now(),command=cmd))
            print('Preflight passed. Detached supervisor PID:',proc.pid,flush=True)
        except Exception as e:
            core.save(root/'manifest.json',dict(m,status='failed',error=str(e)))
            raise
    else:
        check(BASE==root/'source','Workers must use the frozen source')
        if a.mode=='preflight':
            preflight(root)
        elif a.mode=='supervise':
            supervisor(root)
        else:
            work=read(root/'jobs.json')
            check(a.index is not None and 0<=a.index<len(work),'Missing or invalid index')
            worker(root,work[a.index],a.mode=='validate')
            core.save(root/'load'/f'{a.mode}_{a.index:03d}_end.json',
                sampler(os.getpid(),min(os.sched_getaffinity(0))))


if __name__=='__main__':
    main()
