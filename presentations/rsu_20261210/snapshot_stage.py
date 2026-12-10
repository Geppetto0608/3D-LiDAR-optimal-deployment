"""Read manifests only. Capture completed-drive counts, not inferred ETA or live AP."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo


def snapshot(archive):
    root = archive/"trc_carla_detector_k10_20261210"
    old = archive/"trc_carla_pointpillars_20261207_r1"
    old_train = json.loads((old/"manifest.json").read_bytes())
    old_config = json.loads((old/"model_config.json").read_bytes())
    shards = {}
    for shard, ids, per_junction in (("train_a",[664,841],14),("train_b",[532,23],14),
                                     ("train_c",[134,468],14),("val",[719,895],5)):
        data = (root/shard/"manifest.json").read_bytes()
        m = json.loads(data)
        assert m["junctions"] == ids and m["ks"] == list(range(1,11))
        counts = [sum(len(layout["samples"]) for layout in drive["layouts"]) for drive in m["drives"]]
        assert all(n == 80 for n in counts)
        shards[shard]=dict(state=m["status"], junctions=ids, drives=len(counts), planned_drives=len(ids)*per_junction,
                           frames=sum(counts),planned_frames=80*len(ids)*per_junction,
                           manifest_sha256=hashlib.sha256(data).hexdigest())
    new_manifest = archive/"trc_carla_pointpillars_k10_20261210"/"manifest.json"
    return dict(as_of=datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),shards=shards,
                new_training_state=json.loads(new_manifest.read_bytes()).get("status") if new_manifest.exists() else "no_training_manifest",
                chain_failed=(root/"chain_failed").exists(),chain_finished=(root/"chain_finished").exists(),
                previous_detector={k:old_train[k] for k in ("train_frames","val_frames","steps","seed","history",
                                      "dev_vehicle_ap50_allpoints","dev_gt","final_checkpoint_sha256","status")},
                training_recipe={k:old_config[k] for k in ("optimizer","lr","weight_decay","batch_size","epochs","augmentation")})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    a.out.write_text(json.dumps(snapshot(a.archive),indent=2)+"\n")
