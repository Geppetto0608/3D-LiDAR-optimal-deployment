import contextlib
import io
from pathlib import Path
import queue
import struct
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from scripts import carla_rsu_pilot as pilot


class PilotChecks(unittest.TestCase):
    def test_dry_run_never_connects_or_writes(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules, {"carla":None}):
            out=Path(root)/"absent"
            for mode in ("inventory","smoke"):
                with patch.object(sys,"argv",["pilot",mode,"--output",str(out)]), contextlib.redirect_stdout(io.StringIO()):
                    pilot.main()
                self.assertFalse(out.exists())

    def test_packet_format_and_frame_matching(self):
        def packet(x):
            return struct.pack("<ffff",x,4.,0.,.7)
        self.assertEqual(pilot.measure(packet(3.))["max_range_m"],5.)
        for raw in (b"",b"abc",packet(float("nan")),packet(31.)):
            with self.assertRaises(ValueError):
                pilot.measure(raw)
        stream=queue.Queue()
        for i in (3,4,6):
            stream.put(NS(frame=i))
        self.assertEqual(pilot.same_frame(stream,4).frame,4)
        with self.assertRaises(ValueError):
            pilot.same_frame(stream,5)

    def test_bad_packet_removes_only_sensor_and_restores_settings(self):
        world,carla,town,actor=Mock(),Mock(),Mock(),Mock()
        original=NS(synchronous_mode=False,fixed_delta_seconds=None)
        world.get_settings.side_effect=[original,NS(),NS(synchronous_mode=True,fixed_delta_seconds=.05)]
        world.get_actors.return_value=[]
        town.get_spawn_points.return_value=[NS(location=NS(x=1,y=2,z=0),rotation=NS(yaw=0))]
        world.spawn_actor.return_value=actor
        actor.listen.side_effect=lambda callback:callback(NS(frame=9,raw_data=b""))
        world.tick.return_value=9
        with self.assertRaisesRegex(ValueError,"malformed"):
            pilot.smoke(carla,world,town,Mock(),None)
        actor.stop.assert_called_once()
        actor.destroy.assert_called_once()
        self.assertIs(world.apply_settings.call_args.args[0],original)

    def test_shared_world_rejected_before_changes(self):
        world=Mock()
        world.get_settings.return_value=NS(synchronous_mode=False)
        world.get_actors.return_value=[NS(type_id="vehicle.test")]
        with self.assertRaisesRegex(ValueError,"empty server"):
            pilot.smoke(Mock(),world,Mock(),Mock(),None)
        world.apply_settings.assert_not_called()
        world.spawn_actor.assert_not_called()
