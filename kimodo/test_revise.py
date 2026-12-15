"""Policy, numerical integrity and local replay regression tests."""
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from motion_revise import QualityRejected, frame_count, measure, patch, search, window


def clip(n=60, joints=77):
    return {"local_rot_mats": np.tile(np.eye(3, dtype=np.float32), (n, joints, 1, 1)),
            "root_positions": np.zeros((n, 3), dtype=np.float32)}


class TestRevision(unittest.TestCase):
    def test_quality_rerolls_only_failures(self):
        seen = []
        def render(seed):
            seen.append(seed)
            data = clip()
            data["root_positions"][2, 0] = 2 if len(seen) == 1 else .01
            return [data]
        _, seed, report = search(render, dict(attempts=4, maxRootStepMetres=.05), 2**32-1)
        self.assertEqual((seen, seed), ([2**32-1, 0], 0))
        self.assertEqual([x["passed"] for x in report["attempts"]], [False, True])
        with self.assertRaises(QualityRejected) as c:
            search(render, dict(attempts=2, maxContactStepMetres=.1), 0)
        self.assertEqual(len(c.exception.report["attempts"]), 2)
        with self.assertRaises(ValueError):
            search(render, {"attempts": 2}, 0)

    def test_reject_invalid_channels(self):
        data = clip()
        data["local_rot_mats"][:] = 100
        with self.assertRaises(ValueError):
            measure(data)
        with self.assertRaises(ValueError):
            measure(dict(clip(), foot_contacts=np.full((60, 6), np.nan)))
        with self.assertRaises(ValueError):
            search(lambda _: [], dict(maxRootStepMetres=.1), 1)

    def test_rounding_and_short_window(self):
        self.assertEqual(frame_count(4.1, 30), 123)
        self.assertEqual(frame_count(8.2, 30), 246)
        for start, end in ((0, 4), (7, 26), (23, 60), (30, 60)):
            old = clip()
            spec = dict(startFrame=start, endFrame=end, blendFrames=2)
            fresh = clip(max(30, end-start))
            fresh["root_positions"][1::2, 1] = .1
            changed = patch(old, fresh, spec)
            for key, value in old.items():
                self.assertEqual(value[:start].tobytes(), changed[key][:start].tobytes())
                self.assertEqual(value[end:].tobytes(), changed[key][end:].tobytes())
        with self.assertRaises(ValueError):
            window(dict(startFrame=15, endFrame=46), 60, 30)

    def test_rotation_crosses_pi_without_branch_flip(self):
        old, fresh = clip(), clip(30)
        fresh["local_rot_mats"][:,0] = Rotation.from_euler(
            "y",179.375+np.arange(30)[:,None]*.25,degrees=True).as_matrix()
        result = patch(old, fresh, dict(startFrame=15, endFrame=45, blendFrames=6))
        self.assertLess(measure(result)["peakRotationDegrees"], 65)

    def test_incompatible_skeleton(self):
        with self.assertRaises(ValueError):
            patch(clip(),clip(30,22),dict(startFrame=15,endFrame=45))


if __name__ == "__main__":
    unittest.main()
