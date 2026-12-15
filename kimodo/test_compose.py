"""Run with the bundled Python. Synthetic clips only, no model downloads."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

import compose
import install
import plugin
import unreal_import as ue


def idle(count, n=77):
    return np.tile(np.eye(3), (count, n, 1, 1)), np.tile([0., 1., 0.], (count, 1))


class MotionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "inbox").mkdir()
        home = patch.object(plugin, "HOME", self.root)
        home.start()
        self.addCleanup(home.stop)

    def clip(self, n, frames=12):
        r, p = idle(frames, n)
        path = self.root / "inbox" / f"{n}.npz"
        np.savez(path, local_rot_mats=r, root_positions=p)
        return dict(source="inbox/" + path.name)

    def run_job(self, clips, **options):
        return compose.compose(self.root, dict(clips=clips, blender=False, **options), lambda msg: None)

    def test_short_clips(self):
        clip = self.clip(77, 4)
        for count in (3, 4):
            self.assertEqual(self.run_job([dict(clip, endFrame=count)])["frames"], count)
            with np.load(self.root / "motion.npz") as data:
                self.assertTrue(all(len(data[k]) == count for k in data.files))
        self.assertEqual(self.run_job([clip, clip])["frames"], 5)
        with self.assertRaises(ValueError):
            self.run_job([clip, clip, clip])
        with self.assertRaises(ValueError):
            self.run_job([dict(clip, startFrame=3, endFrame=1)])

    def test_joint_continuity(self):
        for size, overlap, slope, start, limit in [(16, 12, 1, 174, 26), (100, 90, 4, 176, 10)]:
            r, p = idle(size)
            v = r.copy()
            v[:, 12] = Rotation.from_euler("x", start+slope*np.arange(size)[:, None], degrees=True).as_matrix()
            (mixed, root), _ = compose.stitch((r, p), (v, p), overlap, stabilize=False)
            angle = Rotation.from_matrix(mixed[1:, 12] @ mixed[:-1, 12].transpose(0, 2, 1)).magnitude()
            self.assertLess(float(np.degrees(angle.max())), limit)
            np.testing.assert_allclose(mixed[-1], v[-1], atol=1e-6)
            np.testing.assert_allclose(root, idle(2*size-overlap)[1], atol=1e-6)

    def test_turn_and_finger(self):
        a, pa = idle(32)
        b, pb = idle(32)
        pa[:, 2] = np.arange(32)*.05
        pb[:, 0] = 100 + np.arange(32)*.05
        b[:, 0] = Rotation.from_euler("y", 90, degrees=True).as_matrix()
        b[:, 16] = Rotation.from_euler("x", 12, degrees=True).as_matrix()
        (r, p), _ = compose.stitch((a, pa), (b, pb), 10)
        np.testing.assert_allclose(p[:, 2], np.arange(len(p))*.05, atol=1e-5)
        np.testing.assert_allclose(p[:, 0], 0, atol=1e-5)
        np.testing.assert_allclose(r[-1, 16], b[-1, 16])
        np.testing.assert_allclose(np.linalg.det(r), 1, atol=1e-6)

    def test_mixed_and_resampled(self):
        a, b = self.clip(22), self.clip(77)
        result = self.run_job([dict(a, sourceFps=60), b], blendFrames=3)
        self.assertEqual((result["frames"], result["joints"]), (15, 77))
        packet = json.loads((self.root / "motion.ue.json").read_text())
        self.assertEqual(np.array(packet["rotations"]).shape, (15, 77, 4))
        with self.assertRaisesRegex(ValueError, "G1"):
            self.run_job([b, self.clip(34)])
        with self.assertRaisesRegex(ValueError, "UE humanoid"):
            self.run_job([self.clip(34)], unreal=True)
        self.assertFalse(self.run_job([self.clip(34)])["unreal"])

    def test_invalid_input(self):
        spec = self.clip(22)
        r, p = idle(12, 22)
        for value in (float("nan"), -1.0, 0.):
            r[1, 2, 0, 0] = value
            np.savez(self.root / spec["source"], local_rot_mats=r, root_positions=p)
            with self.assertRaises(ValueError):
                self.run_job([spec])
        with self.assertRaises(ValueError):
            plugin.call("motion_compose", dict(clips=[dict(source="../unsafe.npz")]))

    def test_rotation_unwrap(self):
        q = np.radians(178)
        for degrees in range(179, 539):
            q = ue.unwrapped(np.radians(degrees % 360), q)
            self.assertAlmostEqual(np.degrees(q), degrees)

    def test_preflight_bad_registration(self):
        (self.root / "motion-reference.json").write_text("invalid")
        with patch.object(install, "REGISTRY", self.root), patch.object(install, "selfcheck"):
            with self.assertRaisesRegex(ValueError, "motion-reference"):
                install.register()
        self.assertFalse((self.root / "kimodo.json").exists())


if __name__ == "__main__":
    unittest.main()
