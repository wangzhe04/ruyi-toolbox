"""听写和动作同时用显卡：放得下就不卸载，放不下就马上说。显卡是编出来的，队伍文件是真的。"""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

from ruyi_asr_shim import qwen_backend, ruyi_compute as compute
from ruyi_asr_shim.audio import AudioBuffer
from ruyi_asr_shim.engine import EngineManager

from .invented_card import Card, fake_torch, fake_transformers, motion_job, speech_backend


def sound(seconds=.5):
    return AudioBuffer(samples=np.zeros(int(16000 * seconds), dtype=np.float32), sample_rate=16000)


class Beside(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)
        env = patch.dict(os.environ, RUYI_COMPUTE_HOME=str(self.area / "queue"), RUYI_GPU_RESERVE_MIB="512")
        env.start()
        self.addCleanup(env.stop)

    def speech(self, total=16303, others=1700, **options):
        self.card = Card(self.area / "card", total, others)
        fakes = patch.dict(sys.modules, torch=fake_torch(self.card, "speech"), transformers=fake_transformers(self.card, "speech"))
        fakes.start()
        self.addCleanup(fakes.stop)
        manager = EngineManager(lambda: speech_backend(qwen_backend, self.card, **options), idle_unload_sec=0)
        self.addCleanup(manager.shutdown)
        return manager

    def test_a_motion_job_does_not_cost_the_loaded_model_when_there_is_room(self):
        m = self.speech()
        m.transcribe(sound())
        self.assertGreater(self.card.free(), 12000)
        jobs = []
        for n in range(20):
            jobs.append(motion_job(compute, self.card, .05))
            if n % 4 == 0:
                m.transcribe(sound())
            time.sleep(.6 if n % 5 == 0 else 0)
        self.assertEqual([fits for _wait, fits in jobs], [True] * 20)
        self.assertEqual(m.load_count, 1, "the model was unloaded for a job that had room beside it")


if __name__ == "__main__":
    unittest.main()
