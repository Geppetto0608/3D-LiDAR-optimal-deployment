import json
from pathlib import Path
import tempfile
import unittest

from scripts import carla_replay_gate as gate


class ReplayGateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        common = dict(status="complete", town=gate.TOWN, server="fixture",
                      log_sha256=gate.digest(b"log"), sensor={"noise_seed": 7})
        (self.root/"drive.log").write_bytes(b"log")
        live = [[["car", i]] for i in range(gate.FRAMES+2*gate.PAD)]
        gate.save(self.root/"live_truth.json", live)
        poses = [[i*5,0,5,0,-10] for i in range(4)]
        gate.save(self.root/"record.json", dict(**common, poses=poses, vehicle_count=1,
                  live_sha256=gate.digest((self.root/"live_truth.json").read_bytes())))
        frames = [dict(tick=i, vehicles=1, truth=gate.truth_sha(live[i]), anchor_matrix=[1],
                       anchor_voxel="voxel", anchor_raw="anchor") for i in range(gate.PAD,gate.PAD+gate.FRAMES)]
        gate.save(self.root/"single.json", dict(**common, poses=poses[:1], frames=frames))
        self.batch = dict(**common, poses=poses, frames=frames)

    def check(self):
        (self.root/"batch.json").write_text(json.dumps(self.batch))
        return gate.compare(self.root)

    def test_only_raw_differs(self):
        self.batch["frames"][0]["anchor_raw"] = "different"
        r = self.check()
        self.assertEqual(r["status"], "passed")
        self.assertEqual(r["equal_frames"]["raw"], gate.FRAMES-1)

    def test_lost_vehicle_or_changed_voxel_blocks(self):
        for field, value in (("vehicles",0), ("truth","other"), ("anchor_voxel","other")):
            with self.subTest(field=field):
                f = self.batch["frames"][-1]
                old, f[field] = f[field], value
                self.assertEqual(self.check()["next_gate"], "blocked")
                f[field] = old

    def test_missing_tick_is_not_a_partial_pass(self):
        self.batch["frames"].pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.check()

    def test_different_recording_is_rejected(self):
        self.batch["log_sha256"] = "unpaired"
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.check()
