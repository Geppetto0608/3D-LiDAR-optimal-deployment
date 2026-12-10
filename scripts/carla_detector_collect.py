"""Town10-only PointPillars development data; no placement-arm comparisons."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import queue
import sys

import numpy as np

TRAIN = (23, 468, 719)
VALID = (895,)
LIMIT = 48.
G0_VEHICLES = set("""vehicle.ambulance.ford vehicle.dodgecop.charger vehicle.firetruck.actors
vehicle.fuso.mitsubishi vehicle.kia.niro vehicle.lincoln.mkz vehicle.mini.cooper
vehicle.nissan.patrol vehicle.sprinter.mercedes vehicle.taxi.ford vehicle.tesla.model3
vehicle.ue4.audi.tt vehicle.ue4.chevrolet.impala vehicle.ue4.ford.crown
vehicle.ue4.ford.mustang vehicle.ue4.mercedes.ccc""".split())
SCRIPTS = Path(__file__).resolve().parent


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False)+"\n")
    tmp.replace(path)


def cloud_local(raw, matrix, origin):
    xyz = raw[:,:3] @ matrix[:3,:3].T + (matrix[:3,3]-origin)
    xyz[:,1] *= -1  # UE +Y right to detector +Y left
    keep = (np.abs(xyz[:,:2]) < LIMIT).all(1) & (xyz[:,2]>=-4) & (xyz[:,2]<8)
    return np.column_stack((xyz[keep],raw[keep,3])).astype(np.float32)


def box_local(matrix, extent, origin):
    x,y,z = matrix[:3,3]-origin
    return [x,-y,z,2*extent.x,2*extent.y,2*extent.z,math.atan2(-matrix[1,0],matrix[0,0])]


def split_plan():
    return [(split,j,base+j*10+d) for split,group,base,drives in
            (("train",TRAIN,10000,4),("val",VALID,40000,2))
            for j in group for d in range(drives)]


def collect(out,port,tmport):
    import carla
    sys.path.insert(0,str(SCRIPTS))
    import carla_g0_probe as g0
    from contextlib import ExitStack

    out.mkdir(parents=True,exist_ok=False)
    (out/"samples").mkdir()
    state=dict(status="collecting",town="Town10HD_Opt",splits=split_plan(),drives=[],
               collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               g0_code_sha256=hashlib.sha256(Path(g0.__file__).read_bytes()).hexdigest(),
               roi=[-48,-48,-4,48,48,8],lidar=g0.LIDAR)
    write_json(out/"manifest.json",state)
    try:
        client=carla.Client("127.0.0.1",port)
        client.set_timeout(30.)
        world=client.get_world()
        cmap=world.get_map()
        if cmap.name.split("/")[-1]!=state["town"] or client.get_server_version()!=client.get_client_version():
            raise ValueError("Wrong map/build: never load evaluation towns here")
        if world.get_settings().synchronous_mode or world.get_actors().filter("vehicle.*"):
            raise ValueError("Need a fresh, dedicated server")
        tm=client.get_trafficmanager(tmport)
        original=world.get_settings()
        rows={r["id"]:r for r in g0.junctions(cmap)}
        poles=g0.sites(world)
        bps=sorted([b for b in world.get_blueprint_library().filter("vehicle.*") if b.id in G0_VEHICLES or
                    (b.has_attribute("base_type") and b.get_attribute("base_type").as_str() in ("car","bus","truck"))],
                   key=lambda b:b.id)
        if not bps:
            raise ValueError("Vehicle class filter matched no blueprints")
        state.update(opendrive_sha256=hashlib.sha256(cmap.to_opendrive().encode()).hexdigest(),
                     vehicle_blueprints=[b.id for b in bps],version=client.get_server_version())
        def road(x,y):
            return cmap.get_waypoint(carla.Location(x=x,y=y),lane_type=carla.LaneType.Driving)
        with ExitStack() as cleanup:
            cleanup.callback(world.apply_settings,original)
            cleanup.callback(tm.set_synchronous_mode,False)
            g0.sync(world,tm,True)
            for split,jid,seed in split_plan():
                rec=rows[jid]
                x,y=rec["x"],rec["y"]
                origin=np.array([x,y,road(x,y).transform.location.z])
                sites=sorted((s for s in poles if math.hypot(s["x"]-x,s["y"]-y)<=55),key=lambda s:(s["x"],s["y"]))
                rng=np.random.default_rng(seed)
                tm.set_random_device_seed(seed)
                spawns=sorted(cmap.get_spawn_points(),key=lambda t:math.hypot(t.location.x-x,t.location.y-y))[:80]
                batch=[carla.command.SpawnActor(bps[int(rng.integers(len(bps)))],spawns[i]).then(
                    carla.command.SetAutopilot(carla.command.FutureActor,True,tmport))
                    for i in rng.permutation(len(spawns))[:60]]
                ids=[r.actor_id for r in client.apply_batch_sync(batch,True) if not r.error]
                if not ids:
                    raise ValueError("No traffic spawned")
                drive=dict(split=split,junction=jid,seed=seed,origin=origin.tolist(),traffic=len(ids),layouts=[])
                try:
                    for _ in range(55):
                        world.tick(20.)
                    actors=list(world.get_actors(ids))
                    for chunk in range(4):
                        k=1+(chunk+seed)%3
                        # Uniform draws of sites/poses conditioned on distinct sites and 4m spacing.
                        for _ in range(200):
                            picks=[sites[i] for i in rng.choice(len(sites),k,replace=False)]
                            if all(math.hypot(a["x"]-b["x"],a["y"]-b["y"])>=4
                                   for i,a in enumerate(picks) for b in picks[i+1:]):
                                break
                        else:
                            raise ValueError("No separated training layout")
                        poses=[]
                        for p in picks:
                            wp=road(p["x"],p["y"]).transform.location
                            yaw=math.degrees(math.atan2(wp.y-p["y"],wp.x-p["x"]))
                            poses.append((p["x"],p["y"],wp.z+int(rng.choice([3,5])),
                                          yaw+float(rng.choice([-45,-22.5,0,22.5,45])),int(rng.choice([-20,-10]))))
                        lidars=g0.spawn_lidars(world,poses)
                        entry=dict(k=k,poses=poses,samples=[])
                        try:
                            for tick in range(25):
                                frame=world.tick(30.)
                                clouds=[]
                                for _,q in lidars:
                                    f,points,t=q.get(timeout=30)
                                    while f<frame:
                                        f,points,t=q.get(timeout=30)
                                    if f!=frame:
                                        raise ValueError("Cross-frame sensor fusion")
                                    if tick%2:
                                        clouds.append(cloud_local(points,np.asarray(t.get_matrix()),origin))
                                if not tick%2:
                                    continue
                                if world.get_snapshot().frame!=frame:
                                    raise ValueError("Ground truth frame mismatch")
                                boxes=[]
                                for a in actors:
                                    bb=a.bounding_box
                                    m=np.asarray(a.get_transform().get_matrix())@np.asarray(
                                        carla.Transform(bb.location,bb.rotation).get_matrix())
                                    b=box_local(m,bb.extent,origin)
                                    if max(abs(b[0]),abs(b[1]))<LIMIT and -4<=b[2]<8:
                                        boxes.append(b)
                                points=np.concatenate(clouds)
                                boxes=np.asarray(boxes,dtype=np.float32).reshape(-1,7)
                                if not np.isfinite(points).all() or not np.isfinite(boxes).all() or not len(points):
                                    raise ValueError("Invalid frame")
                                key=f"{split}-{jid}-{seed}-{chunk}-{tick}"
                                path=out/"samples"/(key+".npz")
                                np.savez(path,points=points,boxes=boxes)
                                entry["samples"].append(dict(id=key,frame=frame,points=len(points),boxes=len(boxes),
                                    sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                        finally:
                            for a,_ in lidars:
                                a.stop()
                                a.destroy()
                        drive["layouts"].append(entry)
                finally:
                    client.apply_batch_sync([carla.command.DestroyActor(i) for i in ids],True)
                state["drives"].append(drive)
                write_json(out/"manifest.json",state)
        state["status"]="complete"
    except BaseException as exc:
        state.update(status="failed",error=repr(exc))
        raise
    finally:
        write_json(out/"manifest.json",state)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--port",type=int,default=2620)
    p.add_argument("--tm-port",type=int,default=8620)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    if a.execute:
        collect(a.output,a.port,a.tm_port)
    else:
        print("Town10HD only: 12 train drives / 2 validation drives, 48 fused frames per drive; no RPC.")
