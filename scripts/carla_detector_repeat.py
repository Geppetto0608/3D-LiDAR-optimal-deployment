"""Separate G0 receipt for 20 matched Town10 LiDAR sweeps; no detector or training."""
import hashlib
import json
import math
from pathlib import Path
import sys

import carla
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
import carla_g0_probe as g0


def repeat(out, fresh=False):
    original=Path("/mnt/hdd/hj_ws_results/trc_carla_g0_20261207")
    log=original/"g0_town10.log"
    record=json.loads((original/"g0_town10.json").read_bytes())
    client=carla.Client("127.0.0.1",2620)
    client.set_timeout(45.)
    world=client.get_world()
    if world.get_map().name!=record["map"] or world.get_actors().filter("vehicle.*"):
        raise ValueError("Need a dedicated empty G0 town")
    centre=record["junction"]
    key=lambda s:math.hypot(s["x"]-centre["x"],s["y"]-centre["y"])
    site=min(g0.sites(world),key=key)
    pose=(site["x"],site["y"],5.,math.degrees(math.atan2(centre["y"]-site["y"],centre["x"]-site["x"])),-10.)
    tm=client.get_trafficmanager(8620)
    settings=world.get_settings()
    result=dict(status="executing",map=record["map"],pos=pose,voxel_m=.05,frame_count=20,
                log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(),comparisons=[])
    def replay():
        (sensor,q),=g0.spawn_lidars(world,[pose])
        try:
            world.tick()
            q.get(timeout=20)
            client.replay_file(str(log),0.,0.,0)
            captures=[]
            for _ in range(20):
                frame=world.tick(30.)
                f,cloud,_=q.get(timeout=30)
                while f<frame:
                    f,cloud,_=q.get(timeout=30)
                if f!=frame:
                    raise ValueError("Wrong sweep")
                vox=np.unique(np.floor(cloud[:,:3].astype(float)/.05).astype(np.int32),axis=0)
                captures.append((hashlib.sha256(cloud.tobytes()).hexdigest(),vox,g0.vehicle_rows(world)))
            return captures
        finally:
            client.stop_replayer(False)
            sensor.stop()
            sensor.destroy()
            world.tick()
    try:
        g0.sync(world,tm,True)
        a=replay()
        if fresh:
            result.update(status="complete",mode="first_replay_only",frames=[
                dict(relative_frame=i,cloud_sha256=h,occupied_voxels=len(v),
                     voxel_sha256=hashlib.sha256(v.tobytes()).hexdigest(),vehicles=len(t),
                     sorted_truth_sha256=hashlib.sha256(json.dumps(t,separators=(",",":")).encode()).hexdigest())
                for i,(h,v,t) in enumerate(a)])
            return
        b=replay()
        for i,((ha,va,ta),(hb,vb,tb)) in enumerate(zip(a,b,strict=True)):
            comparable=bool(ta and len(ta)==len(tb) and all(p[0]==q[0] for p,q in zip(ta,tb)))
            union_count=len(np.unique(np.concatenate((va,vb)),axis=0))
            result["comparisons"].append(dict(relative_frame=i,cloud_identical=ha==hb,truth_identical=ta==tb,
                vehicle_counts=[len(ta),len(tb)],sorted_vehicle_types_aligned=comparable,
                max_sorted_xy_error_m=max(math.hypot(p[1]-q[1],p[2]-q[2]) for p,q in zip(ta,tb)) if comparable else None,
                count_a=len(va),count_b=len(vb),symmetric_difference=2*union_count-len(va)-len(vb),
                voxel_identical=bool(np.array_equal(va,vb))))
        result["status"]="complete"
    finally:
        tm.set_synchronous_mode(False)
        world.apply_settings(settings)
        with out.open("x") as f:
            json.dump(result,f,indent=2)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--fresh-capture",action="store_true")
    args=p.parse_args()
    repeat(args.out,args.fresh_capture)
