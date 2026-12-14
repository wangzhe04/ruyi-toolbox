"""Real CPU Blender and MediaPipe round trip with an original synthetic 22-joint clip."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from ruyi_motion_reference.reference import load_kimodo, stabilize_video


def wave():
    a = np.zeros((30,22,3))
    for i,p in enumerate(a):
        theta = i/30*math.pi*2
        p[0]=[0,1,0]
        p[9]=[0,1.55,0]
        p[15]=[0,1.78,0]
        for s in range(2):
            sign=1-s*2
            p[1+s]=[sign*.105,.99,0]
            p[4+s]=[sign*.13,.5,.05]
            p[7+s]=[sign*.16,.06,0]
            p[16+s]=[sign*.19,1.55,0]
            ang=.23 if s else 1.25+.92*math.cos(theta)
            p[18+s]=p[16+s]+np.array([sign*.31*math.sin(ang),-.31*math.cos(ang),.02])
            ang += .08 if s else .7+.58*math.sin(theta*2)
            p[20+s]=p[18+s]+np.array([sign*.28*math.sin(ang),-.28*math.cos(ang),.03])
    return a


def run_worker(root, **options):
    params = dict(source='input.npz', fps=24, seconds=1, start=0, rig='reference', sourceFps=30,
                  step=6, passes=2, description='Wave', focusSeconds=.5)
    params.update(options)
    (root / 'request.json').write_text(json.dumps(params))
    result = subprocess.run([sys.executable, '-I', '-m', 'ruyi_motion_reference', 'run'],
                            input=json.dumps(dict(directory=str(root))).encode(), capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError(result.stdout, result.stderr)
    return json.loads((root / 'report.json').read_text(encoding='utf-8'))['summary']


class WorkerTests(unittest.TestCase):
    def test_skeleton_formats(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'input.npz'
            for n in (77, 30, 22, 34):
                a = np.zeros((2, n, 3))
                a[0, 0] = [1, 2, 3]
                np.savez_compressed(path, posed_joints=a)
                xyz = load_kimodo(path)
                self.assertEqual(xyz.shape, (2, 15, 3))
                self.assertEqual(xyz[0, 0].tolist(), [1, -3, 2])
            for a in (np.zeros((2, 3, 3)), np.empty((2, 22, 3), dtype=object)):
                np.savez(path, posed_joints=a)
                with self.assertRaisesRegex(ValueError, 'npz_skeleton'):
                    load_kimodo(path)

    def test_side_flip(self):
        poses = np.arange(45.).reshape(1, 15, 3).repeat(3, axis=0)
        poses[1] = poses[1, [0, 1, 2, 6, 7, 8, 3, 4, 5, 12, 13, 14, 9, 10, 11]]
        self.assertEqual(stabilize_video(poses, np.ones((3, 15))), 1)
        np.testing.assert_equal(poses[1], poses[0])

    def test_round_trip(self):
        import imageio_ffmpeg
        with tempfile.TemporaryDirectory(prefix='ruyi-motion-') as d:
            root = Path(d)
            np.savez(root / 'input.npz', posed_joints=wave())
            first = run_worker(root)
            self.assertEqual(first['frameCount'], 24)
            self.assertLess(first['afterPx'], first['beforePx'])
            self.assertEqual(first['focusFrame'], 13)
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-loglevel', 'error', '-f', 'lavfi', '-i',
                            'color=c=0xb1c2ce:s=384x384:r=24:d=1', '-framerate', '24', '-i', 'render-%d.png',
                            '-filter_complex', '[0:v][1:v]overlay=shortest=1', '-pix_fmt', 'yuv420p', 'input.mp4'],
                           cwd=root, check=True, timeout=30)
            second = run_worker(root, source='input.mp4')
            self.assertEqual(second['silhouetteTarget'], 'segmentation')
            self.assertGreater(second['silhouetteIoU'], .3)
            self.assertLessEqual(second['afterPx'], second['beforePx'])
            (root / 'motion.json').rename(root / 'input.json')
            third = run_worker(root, source='input.json', rig='compact', fps=30, passes=0)
            self.assertEqual(third['rig'], 'compact')
            self.assertEqual(third['frameCount'], 30)
            self.assertEqual(third['finalKeys'], third['initialKeys'])
            script = Path(__file__).with_name('verify_blend.py')
            subprocess.run([sys.executable, '-I', str(script)], cwd=root, check=True, timeout=60)


if __name__ == '__main__':
    unittest.main()
