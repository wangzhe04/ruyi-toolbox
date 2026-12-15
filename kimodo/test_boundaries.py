"""Fast checks against the bundled runtime. Run from the build directory."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import engine
import plugin


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "studio"
        for name in ("inbox", "jobs", "motions"):
            (self.root / name).mkdir(parents=True)
        for module in (engine, plugin):
            changed = patch.object(module, "HOME", self.root)
            changed.start()
            self.addCleanup(changed.stop)

    def test_paths(self):
        outside = self.root.parent / "secret.npz"
        outside.write_bytes(b"secret")
        for path in (str(outside), "../secret.npz", "jobs/../../secret.npz", "//server/a", "jobs/a:b"):
            with self.assertRaises(ValueError):
                plugin.source(path, {".npz"})

    def test_no_pickle(self):
        file = self.root / "inbox/a.npz"
        np.savez(file, trans=np.array([{"unsafe": 1}], dtype=object))
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            engine.arrays(file)

    def test_invalid_guidance(self):
        with patch.object(plugin, "ready_models", return_value=[plugin.DEFAULT]):
            with self.assertRaisesRegex(ValueError, "two"):
                plugin.call("kimodo_generate", dict(segments=[dict(text="Walk", seconds=2)],
                                                   guidance="separated", weights=[2]))

    def test_cancel_queued(self):
        job = self.root / "jobs" / ("a" * 32)
        job.mkdir()
        plugin.save(job / "status.json", {"id": job.name, "state": "running"})
        plugin.call("kimodo_cancel", {"id": job.name})
        engine.work(job)
        self.assertEqual(plugin.call("kimodo_status", {"id": job.name})["state"], "cancelled")

    def test_schedules(self):
        track = dict(type="root2d", frame_indices=[0, 29], smooth_root_2d=[[0, 0], [1, 0]])
        self.assertEqual(engine.constraints({"constraints": [track]}, 30)[0]["smooth_root_2d"][1][0], 1)
        with self.assertRaises(ValueError):
            engine.constraints({"constraints": [track]}, 29)


if __name__ == "__main__":
    unittest.main()
