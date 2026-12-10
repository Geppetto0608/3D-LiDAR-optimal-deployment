"""Single fresh Town10HD server, controlled by the G1 cost runner."""
from contextlib import ExitStack
import hashlib
import itertools
import math
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import carla_g0_probe as g0
import carla_replay_gate as gate
from carla_detector_collect import cloud_local, box_local, G0_VEHICLES


def xy(p, origin):
    return [p.x-origin[0], origin[1]-p.y]


def lane_edge(wp, origin):
    p, r = wp.transform.location, wp.transform.get_right_vector()
    x, y = xy(p, origin)
    w = wp.lane_width / 2
    return [[x-r.x*w, y+r.y*w], [x+r.x*w, y-r.y*w]]


def domain(carla, world):
    cmap = world.get_map()
    j = next(w.get_junction() for pair in cmap.get_topology() for w in pair
             if w.is_junction and w.get_junction().id == gate.JUNCTION)
    c, box = j.bounding_box.location, j.bounding_box
    def road(p):
        return cmap.get_waypoint(p, lane_type=carla.LaneType.Driving)
    origin = [c.x, c.y, road(c).transform.location.z]
    sites = sorted((s for s in g0.sites(world) if math.hypot(s["x"]-c.x,s["y"]-c.y)<=55),
                   key=lambda s:(s["x"],s["y"],s["kind"]))
    poses = []
    for site,s in enumerate(sites):
        x,y = s["x"],s["y"]
        loc = road(carla.Location(x=x,y=y)).transform.location
        yaw = math.degrees(math.atan2(loc.y-y,loc.x-x))
        for h,a,p in itertools.product([3,5],[-45,-22.5,0,22.5,45],[-20,-10]):
            poses.append(dict(site=site, pose=[x,y,loc.z+h,yaw+a,p]))
    # Junction bounding rectangle + outside driving-lane strips in detector XY.
    ang = math.radians(box.rotation.yaw)
    polygons = [[[u*math.cos(ang)-v*math.sin(ang), -u*math.sin(ang)-v*math.cos(ang)]
                 for u,v in [(-box.extent.x,-box.extent.y),(box.extent.x,-box.extent.y),
                             (box.extent.x,box.extent.y),(-box.extent.x,box.extent.y)]]]
    seen = set()
    for pair in j.get_waypoints(carla.LaneType.Driving):
        for wp, backward in zip(pair,(True,False)):
            key = (wp.id,backward)
            if key in seen:
                continue
            seen.add(key)
            frontier = [wp]
            for _ in range(20):
                nxt = {}
                for w in frontier:
                    left,right = lane_edge(w,origin)
                    for v in (w.previous(2.) if backward else w.next(2.)):
                        vl,vr = lane_edge(v,origin)
                        polygons.append([left,right,vr,vl])
                        nxt[v.id] = v
                frontier = list(nxt.values())
    return dict(town=gate.TOWN,junction=j.id,origin=origin,sites=sites,poses=poses,
                polygons=polygons,opendrive_sha256=gate.digest(cmap.to_opendrive().encode()))


def record(carla, client, world, tm, job, folder):
    geo = domain(carla,world) if job["drive"]==0 else gate.read(folder.parent.parent/"domain.json")
    if job["drive"]==0:
        gate.save(folder.parent.parent/"domain.json",geo)
    rng=np.random.default_rng(job["seed"])
    tm.set_random_device_seed(job["seed"])
    origin=np.array(geo["origin"])
    bps=sorted([b for b in world.get_blueprint_library().filter("vehicle.*") if b.id in G0_VEHICLES or
                (b.has_attribute("base_type") and b.get_attribute("base_type").as_str() in ("car","truck","bus"))],
               key=lambda b:b.id)
    near=sorted(world.get_map().get_spawn_points(),key=lambda t:math.hypot(t.location.x-origin[0],t.location.y-origin[1]))[:80]
    cmds=[carla.command.SpawnActor(bps[int(rng.integers(len(bps)))],near[i]).then(
        carla.command.SetAutopilot(carla.command.FutureActor,True,8620))
        for i in rng.permutation(len(near))[:job["vehicles"]]]
    results=client.apply_batch_sync(cmds,True)
    if len(results)!=job["vehicles"] or any(r.error for r in results):
        raise ValueError("Selection drive did not spawn its specified fleet")
    actors=list(world.get_actors([r.actor_id for r in results]))
    for _ in range(100):
        world.tick(30.)
    log=folder/"drive.log"
    client.start_recorder(str(log), False)
    truth,boxes=[],[]
    try:
        for tick in range(gate.PAD+gate.FRAMES+gate.PAD):
            world.tick(30.)
            if not gate.PAD<=tick<gate.PAD+gate.FRAMES:
                continue
            rows=gate.truth(world)
            if len(rows)!=len(actors):
                raise ValueError("Original fleet changed")
            truth.append(gate.truth_sha(rows))
            frame=[]
            for actor in actors:
                bb=actor.bounding_box
                m=np.array(actor.get_transform().get_matrix())@np.array(carla.Transform(bb.location,bb.rotation).get_matrix())
                frame.append(box_local(m,bb.extent,origin))
            boxes.append(frame)
    finally:
        client.stop_recorder()
    gate.save(folder/"labels.json",boxes)
    return dict(truth=truth,log_sha256=gate.digest(log.read_bytes()),labels_sha256=gate.digest((folder/"labels.json").read_bytes()),
                seed=job["seed"], vehicles=len(actors),domain_size=len(geo["poses"]))


def capture(client,world,job,folder):
    root=folder.parent.parent
    geo=gate.read(root/"domain.json")
    drive=root/"jobs"/f'record{job["drive"]}'
    rec=gate.read(drive/"receipt.json")
    log=drive/"drive.log"
    if rec["log_sha256"]!=gate.digest(log.read_bytes()) or rec["server"]!=client.get_server_version():
        raise ValueError("Drive changed")
    ids=job["ids"]
    poses=[geo["poses"][i]["pose"] for i in ids]
    origin=np.array(geo["origin"])
    counts={i:[] for i in ids}
    digests={i:hashlib.sha256() for i in ids}
    start=time.monotonic()
    with ExitStack() as stack:
        files={i:stack.enter_context((folder/f"p{i}.bin").open("xb")) for i in ids}
        sensors=g0.spawn_lidars(world,poses)
        for sensor,_ in sensors:
            stack.callback(sensor.destroy)
            stack.callback(sensor.stop)
        frame=world.tick(60.)
        for _,q in sensors:
            gate.sweep(q,frame)
        client.replay_file(str(log),0.,0.,0)
        stack.callback(client.stop_replayer,False)
        prev=None
        for tick in range(gate.PAD+gate.FRAMES):
            f=world.tick(60.)
            if prev is not None and f!=prev+1:
                raise ValueError("Skipped tick")
            prev=f
            samples=[gate.sweep(q,f) for _,q in sensors]
            if tick<gate.PAD:
                continue
            if gate.truth_sha(gate.truth(world))!=rec["truth"][tick-gate.PAD]:
                raise ValueError(f"Traffic mismatch at tick {tick}")
            for i,(points,t) in zip(ids,samples,strict=True):
                pts=cloud_local(points,np.array(t.get_matrix()),origin)
                if not len(points) or not np.isfinite(pts).all():
                    raise ValueError("Missing or nonfinite sweep")
                buf=pts.astype("<f4",copy=False).tobytes()
                counts[i].append(len(pts))
                digests[i].update(buf)
                files[i].write(buf)
    return dict(ids=ids,counts=counts,sha256={k:h.hexdigest() for k,h in digests.items()},
                verified_ticks=gate.FRAMES,log_sha256=rec["log_sha256"],capture_seconds=time.monotonic()-start)


if __name__=="__main__":
    import carla
    out=Path(sys.argv[1]).resolve()
    job=gate.read(out.parent/"job.json")
    client=carla.Client("127.0.0.1",2620)
    client.set_timeout(90.)
    world=client.get_world()
    if (world.get_map().name!=gate.TOWN or world.get_settings().synchronous_mode or world.get_actors().filter("vehicle.*")
            or client.get_server_version()!=client.get_client_version()):
        raise ValueError("Require isolated matching Town10HD build")
    tm=client.get_trafficmanager(8620)
    g0.sync(world,tm,True)
    result=(record(carla,client,world,tm,job,out.parent) if job["kind"]=="record"
            else capture(client,world,job,out.parent))
    gate.save(out,dict(status="complete",town=gate.TOWN,server=client.get_server_version(),**result))
