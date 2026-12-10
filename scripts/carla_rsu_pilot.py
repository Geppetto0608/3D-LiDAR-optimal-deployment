"""Offline readiness or explicitly authorized inventory/smoke on a dedicated CARLA server."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import shutil
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
INSTALL = Path("/mnt/hdd/hj_ws_results/carla_1_0")
LIBRARY = Path("/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1")
REV = ROOT / "TR-C/revision_01"
SENSOR = "sensor.lidar.ray_cast"
DELTA = 0.05
ATTRS = dict(channels="64", range="30", upper_fov="13.45", lower_fov="-13.45",
             horizontal_fov="360", rotation_frequency="20", points_per_second="640000",
             sensor_tick="0.0", noise_stddev="0", dropoff_general_rate="0",
             dropoff_zero_intensity="0")


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+"\n")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def preflight(root, library):
    package = root/"package/Carla-1.0-Linux-Shipping"
    python = root/"venv/bin/python3"
    for path in (package/"CarlaUnreal.sh", package/"CarlaUnreal/Binaries/Linux/CarlaUnreal-Linux-Shipping", python):
        require(path.is_file() and os.access(path, os.X_OK), f"Missing executable: {path}")
    require((package/"BaseRelease").read_text().strip()=="carla-1.0-Linux", "Unexpected server package")
    check = subprocess.run([str(python), "-I", "-B", "-c",
        "import carla,sys,json; from importlib.metadata import version; "
        "assert hasattr(carla.World,'cast_ray') and hasattr(carla.Map,'to_opendrive'); "
        "print(json.dumps([version('carla'),sys.version.split()[0],carla.__file__]))"],
        capture_output=True, text=True, check=True, timeout=15)
    version,py,extension = json.loads(check.stdout)
    require(version=="1.0" and Path(extension).resolve().is_relative_to((root/"venv").resolve()),
            "Unexpected CARLA distribution or client environment")
    manifest = read(REV/"transfer_gate_evidence/manifest.json")
    require(manifest["status"]=="complete","Incomplete previous run")
    pins = {}
    for path, key in ((REV/"transfer_gate_evidence/model.json","model_hash"),
                      (REV/"pair_role_evidence/source_pair_roles.json.gz","book_hash")):
        pins[key]=sha(path.read_bytes())
        require(pins[key]==manifest[key],f"Changed library input: {path}")
    layouts=manifest["layout_pins"]
    require(len(layouts)==12,"Unexpected source library size")
    for name,digest in layouts.items():
        require(sha((library/name).read_bytes())==digest,f"Source layout mismatch: {name}")
    return dict(status="offline_checks_passed",rpc_attempted=False,simulation_validated=False,
                release=version, python=py, extension=extension, transfer_inputs=pins,verified_layout_files=len(layouts),
                package_revision=(package/"VERSION").read_text().splitlines(),
                storage_free_gib=round(shutil.disk_usage(root).free/2**30,1))


def describe(client):
    client_version,server_version=client.get_client_version(),client.get_server_version()
    require(client_version==server_version,"Server and Python client build versions differ")
    world=client.get_world()
    town=world.get_map()
    xodr=town.to_opendrive().encode()
    require(b"<OpenDRIVE" in xodr,"Current map has no OpenDRIVE")
    bp=world.get_blueprint_library().find(SENSOR)
    for k,v in ATTRS.items():
        require(bp.has_attribute(k), f"Unsupported LiDAR attribute: {k}")
        bp.set_attribute(k,v)
    return world,town,bp,xodr,dict(map=town.name,opendrive_sha256=sha(xodr),
        available_maps=sorted(client.get_available_maps()),client_version=client_version,
        server_version=server_version, blueprint=SENSOR,lidar_attributes=ATTRS)


def measure(raw):
    require(len(raw)>0 and len(raw)%16==0,"Empty or malformed float32 XYZI frame")
    lo,hi=math.inf,0.
    for x,y,z,intensity in struct.iter_unpack("<ffff",raw):
        require(all(map(math.isfinite,(x,y,z,intensity))),"Nonfinite LiDAR sample")
        r=math.sqrt(x*x+y*y+z*z)
        lo,hi=min(lo,r),max(hi,r)
    require(0 < hi <= float(ATTRS["range"])+.05,"LiDAR frame outside configured range")
    return dict(points=len(raw)//16,min_range_m=lo,max_range_m=hi,sha256=sha(raw))


def same_frame(stream, frame, timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        data=stream.get(timeout=max(.001,end-time.monotonic()))
        if data.frame>=frame:
            require(data.frame==frame,"Sensor skipped the requested world frame")
            return data
    raise TimeoutError("No matching LiDAR frame")


def smoke(carla,world,town,bp,out):
    original=world.get_settings()
    require(not original.synchronous_mode,"Refusing to take over another synchronous session")
    require(not any(a.type_id.startswith(("vehicle.","walker.","sensor.")) for a in world.get_actors()),
            "Dedicated empty server required")
    points=town.get_spawn_points()
    require(points,"No map spawn point for plumbing check")
    p=min(points,key=lambda t:(t.location.x,t.location.y,t.location.z,t.rotation.yaw))
    origin=carla.Location(x=p.location.x,y=p.location.y,z=p.location.z+5.)
    mount=carla.Transform(origin,carla.Rotation(yaw=p.rotation.yaw,pitch=-10.))
    settings=world.get_settings()
    settings.synchronous_mode=True
    settings.fixed_delta_seconds=DELTA
    actor=None
    frames=[]
    try:
        world.apply_settings(settings)
        active=world.get_settings()
        require(active.synchronous_mode and math.isclose(active.fixed_delta_seconds,DELTA,abs_tol=1e-7),
                "Server did not apply fixed-step settings")
        actor=world.spawn_actor(bp,mount)
        stream=queue.Queue()
        actor.listen(stream.put)
        for _ in range(3):
            fid=world.tick(10.)
            packet=same_frame(stream,fid)
            info=measure(packet.raw_data)
            require(not frames or fid==frames[-1]["frame"]+1,"Non-consecutive frames")
            require(not frames or math.isclose(packet.timestamp-frames[-1]["sim_time_s"],DELTA,abs_tol=1e-5),
                    "Unexpected simulation time increment")
            name=f"frame_{fid}.xyzi"
            (out/name).write_bytes(packet.raw_data)
            frames.append(dict(frame=fid,sim_time_s=packet.timestamp,file=name,
                               sensor_to_world=packet.transform.get_matrix(),**info))
    finally:
        try:
            if actor is not None:
                try:
                    actor.stop()
                finally:
                    require(actor.destroy(),"Failed to remove smoke sensor")
        finally:
            world.apply_settings(original)
    return dict(frames=frames,fixed_delta_s=DELTA,fixture_transform=mount.get_matrix(),
                scope="sensor plumbing only; spawn point is not an installation site")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("preflight","inventory","smoke"),nargs="?",default="preflight")
    ap.add_argument("--install-root",type=Path,default=INSTALL)
    ap.add_argument("--library-root",type=Path,default=LIBRARY)
    ap.add_argument("--execute",action="store_true")
    ap.add_argument("--output",type=Path)
    ap.add_argument("--inventory",type=Path,help="Completed inventory directory for the same dedicated server")
    ap.add_argument("--port",type=int,default=2600)
    args=ap.parse_args()
    if args.mode=="preflight":
        if args.execute or args.output or args.inventory:
            ap.error("preflight is read-only")
        print(json.dumps(preflight(args.install_root,args.library_root),indent=2))
        return
    if not args.execute:
        print(f"Dry run: {args.mode}. No server contact, ticking, actor creation or output.")
        return
    if not args.output or not (1<=args.port<=65534) or (args.mode=="smoke")!=bool(args.inventory):
        ap.error("Require --output, valid port and (smoke only) --inventory")
    require(Path(sys.prefix).resolve()==(args.install_root/"venv").resolve() and sys.flags.isolated,
            "Run live commands with the isolated CARLA venv interpreter and -I")
    ready=preflight(args.install_root,args.library_root)
    baseline=None
    if args.inventory:
        baseline=read(args.inventory/"receipt.json")
        require(baseline["status"]=="complete" and baseline["mode"]=="inventory" and
                baseline["opendrive_sha256"]==sha((args.inventory/"map.xodr").read_bytes()),"Invalid inventory")
    args.output.mkdir(parents=True,exist_ok=False)
    receipt=dict(mode=args.mode,status="started",port=args.port,preflight=ready,
                 runner_sha256=sha(Path(__file__).read_bytes()))
    try:
        import carla
        client=carla.Client("127.0.0.1",args.port)
        client.set_timeout(10.)
        world,town,bp,xodr,meta=describe(client)
        receipt.update(meta)
        if args.mode=="inventory":
            (args.output/"map.xodr").write_bytes(xodr)
        else:
            require(all(baseline[k]==receipt[k] for k in ("port","map","opendrive_sha256","server_version",
                    "lidar_attributes","runner_sha256")),"Inventory no longer matches")
            receipt.update(smoke(carla,world,town,bp,args.output))
        receipt["status"]="complete"
    except BaseException as exc:
        receipt.update(status="failed",error=repr(exc))
        raise
    finally:
        save(args.output/"receipt.json",receipt)


if __name__=="__main__":
    main()
