"""Motion worker resource ownership and preflight, without torch or CUDA."""
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import engine
import ruyi_compute as compute


class MotionGPU(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.cuda = Mock()
        self.cuda.is_available.return_value = True
        self.cuda.mem_get_info.return_value = 12000 << 20, 16000 << 20
        for item in (patch.dict(os.environ, RUYI_COMPUTE_HOME=area.name, RUYI_GPU_RESERVE_MIB="512",
                                RUYI_MOTION_ESTIMATE_MIB="2048", TEXT_ENCODER_DEVICE="cuda"),
                     patch.dict(sys.modules, torch=Mock(cuda=self.cuda))):
            item.start()
            self.addCleanup(item.stop)

    def test_auto_falls_back_to_cpu_encoder(self):
        result = engine.run_model({}, print, lambda device: {"active": compute.snapshot()["owner"]})
        self.assertEqual(result["active"], "motion")
        self.assertEqual(result["compute"]["encoderFallback"], "cpu")
        self.assertEqual(result["compute"]["device"], "cuda")
        self.assertTrue(result["compute"]["fits"])
        self.cuda.empty_cache.assert_called_once()
        self.assertEqual(compute.snapshot()["state"], "idle")

    def test_vram_limit_fails_before_load(self):
        self.cuda.mem_get_info.return_value = 1600 << 20, 16000 << 20
        with self.assertRaisesRegex(RuntimeError, "GPU preflight"):
            engine.run_model({}, print, lambda device: self.fail())
        self.assertEqual(compute.snapshot()["state"], "idle")

    def test_cpu_bypasses_queue_even_when_gpu_busy(self):
        ticket = compute.Lease("asr").acquire(1)
        self.addCleanup(ticket.release)
        result = engine.run_model({"device": "cpu"}, print, lambda device: {})
        self.assertEqual(result["compute"]["device"], "cpu")
        self.assertEqual(result["compute"]["encoder"], "cpu")
        self.cuda.mem_get_info.assert_not_called()
        self.assertEqual(compute.snapshot()["owner"], "asr")

    def test_cancel_before_load(self):
        ticket = compute.Lease("asr").acquire(1)
        self.addCleanup(ticket.release)
        with self.assertRaises(InterruptedError):
            engine.run_model({}, Mock(side_effect=InterruptedError), lambda device: self.fail())
        self.assertEqual(compute.snapshot()["waiting"], 0)
        self.assertEqual(compute.snapshot()["owner"], "asr")


if __name__ == "__main__":
    unittest.main()
