"""Freeze selected/control facilities and blind-spot endpoints, without consulting field evidence."""
import argparse
import csv
import hashlib
import json
import sys
from itertools import groupby
from pathlib import Path

import numpy as np
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import trc_district_study as study

RULES = ROOT/'docs/research/TRC_FIELD_CHECK_PROTOCOL.md'
WGS = Transformer.from_crs(32652, 4326, always_xy=True)


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def position(xy, origin):
    x, y = np.asarray(xy)[:2] + origin
    lon, lat = WGS.transform(x, y)
    return dict(lon=round(lon, 7), lat=round(lat, 7))


def longest(flags):
    runs = [list(g) for missing,g in groupby(range(len(flags)),key=lambda i:not flags[i]) if missing]
    return max(runs,key=len,default=[])


def build(root, external, out):
    state = json.loads((root/'manifest.json').read_bytes())
    assert state['status']=='complete'
    sites, views, keys, mounts, pins = [], [], [], [], {}
    for district in ('yeongjong','cheongna'):
        inputs = []
        for name in ('pair_domain.json','cost.json'):
            path = root/district/name
            pins[f'{district}/{name}'] = sha(path)
            assert sha(path)==state['artifacts'][f'{district}/{name}']
            inputs.append(json.loads(path.read_bytes()))
        dom,cost = inputs
        plans = [r for r in cost['rows'] if r['method']=='library']
        assert sorted(r['ratio'] for r in plans)==[.4,.6] and all(r['status']=='optimal' for r in plans)
        used = {i//20 for r in cost['rows'] for i in r['chosen'] or []}
        s = {int(i):p for i,p in dom['sites'].items()}
        selected = {i//20 for r in plans for i in r['chosen']}
        available = set(s)-used
        origin = np.array(dom['origin'])
        for i in sorted(selected,key=lambda j:s[j]['facility']):
            choices = [j for j in available if s[j]['kind']==s[i]['kind']]
            match = min(choices,key=lambda j:(np.linalg.norm(np.subtract(s[i]['xy'],s[j]['xy'])),s[j]['facility'])) if choices else None
            for j,role in ((i,'selected'),(match,'control')):
                if j is None:
                    continue
                sites.append(dict(district=district,id=s[j]['facility'],kind=s[j]['kind'],**position(s[j]['xy'],origin)))
                keys.append(dict(district=district,id=s[j]['facility'],role=role,pair=s[i]['facility']))
            available.discard(match)
        g = study.net.geometry() if district=='yeongjong' else study.net.geometry(external,study.EXT_SHA)
        g.targets = np.array(dom['targets'])
        scene = study.net.independent(g)
        for plan in plans:
            tag=f"{district}-{int(100*plan['ratio'])}"
            masks=[]
            for i in plan['chosen']:
                pose=np.array(dom['poses'][str(i)])
                masks.append(scene.mask(pose))
                mounts.append(dict(plan=tag,facility=s[i//20]['facility'],**position(pose,origin),
                                   z_m=pose[2],yaw_deg=pose[3],pitch_deg=pose[4]))
            seen=np.any(masks,axis=0)
            j=max((j for j,t in enumerate(dom['labels']) if t[1]=='arm'),
                  key=lambda j:len(longest(seen[dom['groups'][j]]))*dom['step_m'][j])
            members=dom['groups'][j]; run=longest(seen[members]); a=members[run[(len(run)-1)//2]]
            assert abs(len(run)*dom['step_m'][j]-plan['metrics']['service'][j]['blind_m'])<1e-7
            b=min((i for i in members if seen[i]),key=lambda i:np.linalg.norm(g.targets[a]-g.targets[i]))
            for i in (a,b):
                key=f'{tag}-{i}'
                views.append(dict(plan=tag,id=key,**position(g.targets[i],origin),target_z_m=g.targets[i,2]))
                keys.append(dict(district=district,id=key,role='observed' if seen[i] else 'unobserved',pair=tag))
    out.mkdir(parents=True,exist_ok=False)
    for name,rows in [('sites',sites),('views',views),('observer_poses',mounts),('model_key',keys)]:
        with (out/f'{name}.csv').open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
            writer.writeheader();writer.writerows(sorted(rows,key=lambda r:str(r.get('id',r.get('facility')))+str(r.get('plan',''))))
    manifest=dict(inputs=pins,rules_sha256=sha(RULES),generator_sha256=sha(Path(__file__)),
                  artifacts={p.name:sha(p) for p in sorted(out.glob('*.csv'))})
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('sites',len(sites),'plan endpoints',len(views),'observer poses',len(mounts),'manifest',sha(out/'manifest.json'))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('root','external','out'):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    build(a.root,a.external,a.out)
