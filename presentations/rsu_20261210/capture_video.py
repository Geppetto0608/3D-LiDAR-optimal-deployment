"""Collect RGB for exactly the 200 scored sweeps; reject any traffic mismatch."""
import json
from pathlib import Path
from queue import Empty, Queue
import sys

import carla
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
import carla_replay_gate as gate


def capture_drive(client, g1, out):
    record=g1/"jobs/record2"
    receipt=gate.read(record/"receipt.json")
    log=(record/"drive.log").resolve()
    assert gate.digest(log.read_bytes())==receipt["log_sha256"]
    world=client.get_world()
    assert world.get_map().name==gate.TOWN and not world.get_actors().filter("vehicle.*")
    settings=world.get_settings()
    settings.synchronous_mode=True
    settings.fixed_delta_seconds=.1
    settings.no_rendering_mode=False
    world.apply_settings(settings)
    x,y,z,yaw,_=gate.read(g1/"domain.json")["poses"][665]["pose"]
    bp=world.get_blueprint_library().find("sensor.camera.rgb")
    for key,val in {"image_size_x":"960","image_size_y":"540","fov":"88"}.items():
        bp.set_attribute(key,val)
    sensor=world.spawn_actor(bp,carla.Transform(carla.Location(x=x,y=y,z=z+.15),carla.Rotation(yaw=yaw,pitch=-3)))
    q=Queue()
    out.mkdir(parents=True,exist_ok=False)
    lookup, saved={},set()
    def store(im):
        if im.frame in lookup:
            tick=lookup[im.frame]
            assert tick not in saved
            im.save_to_disk(str(out/f"{tick:03d}.png"))
            saved.add(tick)
    try:
        sensor.listen(q.put)
        for _ in range(12): world.tick(30.)
        client.replay_file(str(log),0.,0.,0)
        try:
            for i in range(gate.PAD+gate.FRAMES+4):
                frame=world.tick(30.)
                tick=i-gate.PAD
                if 0<=tick<gate.FRAMES:
                    if gate.truth_sha(gate.truth(world))!=receipt["truth"][tick]:
                        raise ValueError(f"Replay traffic differs at tick {tick}")
                    lookup[frame]=tick
                while True:
                    try: store(q.get_nowait())
                    except Empty: break
            while len(saved)<gate.FRAMES: store(q.get(timeout=10))
        finally:
            client.stop_replayer(False)
    finally:
        sensor.stop()
        sensor.destroy()
    ordered=sorted(lookup)
    assert [lookup[f] for f in ordered]==list(range(200)) and ordered[-1]-ordered[0]==199
    meta=dict(town=gate.TOWN,junction=189,drive=2,traffic_verified_frames=len(saved),
              first_rgb_frame=ordered[0],last_rgb_frame=ordered[-1],record_sha256=receipt["log_sha256"],
              camera_pose=[x,y,z+.15,yaw,-3],hz=10,source="fresh offscreen CARLA RGB; traffic truth hash checked each tick")
    (out/"replay.json").write_text(json.dumps(meta,indent=2)+"\n")
