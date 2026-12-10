"""Photograph the completed G1 scene on a dedicated offscreen CARLA server."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import queue
import socket
import subprocess
import sys
import os
import time

import carla
import numpy as np


def capture(client, g1, out):
    geo = json.loads((g1 / "domain.json").read_text())
    log = (g1 / "jobs/record2/drive.log").resolve()
    digest = hashlib.sha256(log.read_bytes()).hexdigest()
    receipt = json.loads((log.parent / "receipt.json").read_text())
    assert digest == receipt["log_sha256"]
    world = client.get_world()
    assert world.get_map().name.endswith("/Town10HD_Opt") and geo["junction"] == 189
    s = world.get_settings()
    s.synchronous_mode, s.fixed_delta_seconds, s.no_rendering_mode = True, 0.1, False
    world.apply_settings(s)
    x, y, z = geo["origin"]
    px, py, pz, yaw, _ = geo["poses"][665]["pose"]
    views = {"junction": [x-16, y, z+41, 0, -69], "pole": [px, py, pz+0.15, yaw, -3]}
    library = world.get_blueprint_library()
    camera = library.find("sensor.camera.rgb")
    for k, v in {"image_size_x": "1280", "image_size_y": "720", "fov": "88"}.items():
        camera.set_attribute(k, v)
    with ExitStack() as stack:
        feeds = {}
        for name, (a,b,c,ya,pi) in views.items():
            transform = carla.Transform(carla.Location(x=a,y=b,z=c), carla.Rotation(pitch=pi,yaw=ya))
            sensor = world.spawn_actor(camera, transform)
            stack.callback(sensor.destroy)
            q = queue.Queue()
            sensor.listen(q.put)
            stack.callback(sensor.stop)
            feeds[name] = q
        client.replay_file(str(log), 0., 0., 0)
        stack.callback(client.stop_replayer, False)
        frames = {name: {} for name in feeds}
        near = {}
        for tick in range(48):
            frame = world.tick(30.)
            fleet = world.get_actors().filter("vehicle.*")
            near[frame] = sum((v.get_location().x-x)**2+(v.get_location().y-y)**2 < 30**2 for v in fleet)
            for name, q in feeds.items():
                while True:
                    try:
                        im = q.get_nowait()
                    except queue.Empty:
                        break
                    if tick >= 24:
                        frames[name][im.frame] = im
        common = set(frames["junction"]) & set(frames["pole"]) & set(near)
        frame = max(common, key=lambda f: (near[f], f))
        assert near[frame] > 0
        out.mkdir(parents=True, exist_ok=False)
        for name, data in frames.items():
            im = data[frame]
            if np.frombuffer(im.raw_data, dtype=np.uint8).reshape(-1,4)[:,:3].std() < 8:
                raise ValueError("Blank RGB render")
            im.save_to_disk(str(out / (name+".png")))
        meta = dict(town=world.get_map().name, junction=189, source_drive=2,
                    recording_sha256=digest, render_frame=frame, vehicles_within_30m=near[frame],
                    server=client.get_server_version(), camera_xyz_yaw_pitch=views,
                    purpose="Presentation-only RGB replay; not a scored detection frame.", fov_deg=88)
        (out/"capture.json").write_text(json.dumps(meta, indent=2)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("g1", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--loopback-shim", type=Path, required=True)
    p.add_argument("--port", type=int, default=29630)
    p.add_argument("--gpu", type=int, default=2)
    p.add_argument("--drive-video", action="store_true", help="Save 200 traffic-verified RGB frames instead of stills")
    a = p.parse_args()
    if a.out.exists() or not a.loopback_shim.is_file():
        p.error("Use a fresh output and an installed loopback-only shim")
    for port in range(a.port, a.port+3):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    env = dict(os.environ, LD_PRELOAD=str(a.loopback_shim.resolve()))
    cmd = [str(a.server.resolve()), "CarlaUnreal", "-RenderOffScreen", "-nosound", "-unattended",
           "-quality-level=Low",
           f"-graphicsadapter={a.gpu}", f"-carla-rpc-port={a.port}",
           f"-carla-streaming-port={a.port+1}", f"-carla-secondary-port={a.port+2}"]
    proc = subprocess.Popen(cmd, env=env)
    try:
        for _ in range(300):
            if proc.poll() is not None:
                raise RuntimeError(f"CARLA exited: {proc.returncode}")
            try:
                with socket.create_connection(("127.0.0.1", a.port), timeout=1):
                    pass
                break
            except OSError:
                time.sleep(1)
        else:
            raise TimeoutError("CARLA did not become ready")
        client = carla.Client("127.0.0.1", a.port, 2)
        client.set_timeout(60.)
        if a.drive_video:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from capture_video import capture_drive
            capture_drive(client, a.g1, a.out)
        else:
            capture(client, a.g1, a.out)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
