"""听写和动作同时用显卡：放得下就不卸载，放不下就马上说。显卡是编出来的，队伍文件是真的。"""
import concurrent.futures
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from ruyi_asr_shim import card, qwen_backend, ruyi_compute as compute
from ruyi_asr_shim.audio import AudioBuffer
from ruyi_asr_shim.engine import EngineManager, NoRoom

from .invented_card import CONTEXT, PEAK, Card, fake_torch, fake_transformers, motion_job, speech_backend
from .test_server import ServerFixture

HERE = Path(__file__).resolve().parent
# 已经发布的动作引擎（2.1.1、2.2.0、2.3.x）和组件管理器 0.1.1 到 0.1.3 里的听写，带的都是这一份队伍文件。
PUBLISHED_QUEUE = "c04c26b0bf73bcaba18c22d33d3fa7edc9d6034fee3b0eb38fe18fd690303a96"
PUBLISHED_SPEECH = {"0.2.1": "component-manager-v0.1.1", "0.2.3": "component-manager-v0.1.2", "0.2.4": "component-manager-v0.1.3"}


def sound(seconds=.5):
    return AudioBuffer(samples=np.zeros(int(16000 * seconds), dtype=np.float32), sample_rate=16000)


class Rules(unittest.TestCase):
    """只有加减法，不碰显卡。"""

    def setUp(self):
        env = patch.dict(os.environ, RUYI_GPU_RESERVE_MIB="512")
        env.start()
        self.addCleanup(env.stop)
        for name in ("RUYI_MOTION_ESTIMATE_MIB", "RUYI_ASR_GPU_SHARE"):
            os.environ.pop(name, None)

    def test_who_may_stay_and_who_fits_beside(self):
        held = CONTEXT + PEAK
        for total, used, stay, beside in (
                (4096, 1000, False, False), (6144, 1000, False, False), (8188, 1700, True, True), (8188, 3500, False, False),
                (12282, 1700, True, True), (16303, 1700, True, True), (16303, 11500, False, False), (16303, 13000, False, False),
                (24564, 1500, True, True), (32607, 6000, True, True)):
            with self.subTest(total=total, used=used):
                free = total - used
                self.assertEqual(card.may_stay(free - held, held, 300), stay)
                self.assertEqual(card.left_beside(free) >= 2200, beside)

    def test_the_other_ones_check_passes_whenever_the_model_stays_or_joins(self):
        for reserve in (0, 512, 1024):
            with patch.dict(os.environ, RUYI_GPU_RESERVE_MIB=str(reserve)):
                for free in range(0, 40000, 97):
                    for held in (1700, 2400, 5300):
                        for need in (2048, 2048 + 16384):
                            alone = free + held >= need + reserve
                            if alone and card.may_stay(free, held, 0):
                                self.assertGreaterEqual(free, need + reserve)
                    if card.left_beside(free) >= 2200:
                        for need in (2048, 2048 + 16384):
                            if free >= need + reserve:
                                self.assertGreaterEqual(free - 2200, need + reserve)

    def test_without_a_single_nvidia_card_there_is_no_answer(self):
        with patch.object(card, "nvidia_free", return_value=12000):
            self.assertEqual(card.free(), 12000)
            for value in ("0", "00"):
                with patch.dict(os.environ, RUYI_ASR_GPU_SHARE=value):
                    self.assertIsNone(card.free())
            with tempfile.TemporaryDirectory() as area:
                invented = Card(area, 16303, 9000)
                self.assertIsNone(card.free(fake_torch(invented, "speech", hip="7.2")), "AMD reports too much")
                self.assertEqual(card.free(fake_torch(invented, "speech"), resident=True), 7303, "the smaller of both")
        with patch.object(card, "nvidia_free", return_value=None):
            self.assertIsNone(card.free())

    def test_the_queue_file_is_the_published_one(self):
        self.assertEqual(hashlib.sha256(Path(compute.__file__).read_bytes()).hexdigest(), PUBLISHED_QUEUE)


class Beside(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)
        self.env = dict(RUYI_COMPUTE_HOME=str(self.area / "queue"), RUYI_GPU_RESERVE_MIB="512", RUYI_INVENTED_CARD=str(self.area / "card"),
                        RUYI_ASR_GPU_SHARE="1")
        env = patch.dict(os.environ, self.env)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("RUYI_ASR_GPU_WAIT_SEC", None)

    def speech(self, total=16303, others=1700, hip=None, **options):
        self.card = Card(self.area / "card", total, others)
        for fakes in (patch.dict(sys.modules, torch=fake_torch(self.card, "speech", hip=hip), transformers=fake_transformers(self.card, "speech")),
                      patch.object(card, "nvidia_free", lambda: self.card.free())):
            fakes.start()
            self.addCleanup(fakes.stop)
        manager = EngineManager(lambda: speech_backend(qwen_backend, self.card, **options), idle_unload_sec=0)
        self.addCleanup(manager.shutdown)
        return manager

    def until(self, what, seconds=4):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            time.sleep(.02)
        self.assertTrue(what())

    def busy(self, role="motion", mib=2048):
        """有人正用着显卡，直到 release()。"""
        ticket = compute.Lease(role).acquire(3)
        self.card.take(role, mib)
        self.addCleanup(ticket.release)
        return ticket

    def report(self, m):
        return m.status()["computeReport"]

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
        self.assertEqual(m.status()["handoffCount"], 0)

    def test_it_speaks_beside_the_open_timeline_and_takes_its_ticket_back(self):
        m = self.speech()
        m.transcribe(sound())
        opened = compute.Lease("editor").acquire(3)
        self.assertEqual(compute.snapshot()["owner"], "editor")
        self.assertTrue(self.report(m)["beside"])
        start = time.monotonic()
        for _ in range(5):
            m.transcribe(sound())
        self.assertLess(time.monotonic() - start, 1)
        opened.release()
        self.until(lambda: compute.snapshot()["owner"] == "asr")
        self.assertFalse(self.report(m)["beside"])
        self.assertEqual((m.load_count, m.unload_count), (1, 0))

    def test_it_loads_beside_a_running_job(self):
        m = self.speech()
        job = self.busy()
        m.transcribe(sound(), refuse=True)
        report = self.report(m)
        self.assertTrue(report["beside"])
        self.assertLess(report["waitedMs"], 300)
        self.assertNotIn("fallback", report)
        self.assertIn("cuda", m.status()["device"])
        self.assertEqual((compute.snapshot()["owner"], compute.snapshot()["waiting"]), ("motion", 0))
        job.release()
        self.until(lambda: compute.snapshot()["owner"] == "asr")
        self.assertEqual(m.load_count, 1)

    def test_without_room_the_waiting_job_gets_the_card(self):
        m = self.speech(total=8188, others=3500)
        m.transcribe(sound())
        self.assertEqual(motion_job(compute, self.card, .05)[1], True)
        self.assertFalse(m.loaded)
        self.assertEqual(m.status()["handoffCount"], 1)

    def test_without_room_a_sentence_gets_its_answer_after_300_ms(self):
        m = self.speech(total=8188, others=3500)
        self.busy()
        start = time.monotonic()
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), refuse=True)
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertEqual((m.loaded, m.status()["loading"], compute.snapshot()["waiting"]), (False, False, 0))
        # Everybody else gets the text from the processor, as before, only sooner.
        self.assertEqual(m.transcribe(sound())["text"], "好")
        report = self.report(m)
        self.assertEqual(report["fallback"], "gpu_queue_timeout")
        self.assertTrue(250 <= report["waitedMs"] < 1500, report)
        self.assertIn("cpu", m.status()["device"])
        with self.assertRaises(NoRoom):   # the copy on the processor does not answer somebody who has something faster
            m.transcribe(sound(), refuse=True)

    def test_a_full_card_nobody_queues_for_is_no_room_either(self):
        m = self.speech(total=16303, others=15000)
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), refuse=True)
        self.assertEqual(compute.snapshot()["state"], "idle")
        self.assertEqual(m.transcribe(sound())["text"], "好")
        self.assertEqual(self.report(m)["fallback"], "memory_preflight")

    def test_long_recordings_and_unknown_memory_wait_as_before(self):
        m = self.speech(total=8188, others=3500)
        backend = speech_backend(qwen_backend, self.card)
        backend._torch = sys.modules["torch"]
        backend.spoken = True
        self.assertEqual(backend._patience(), .3)
        with patch.object(card, "nvidia_free", return_value=None):
            self.assertEqual(backend._patience(), 10)
        with patch.dict(os.environ, RUYI_ASR_GPU_SHARE="0"):
            self.assertEqual(backend._patience(), 10)
        with patch.dict(os.environ, RUYI_ASR_GPU_WAIT_SEC="4"):
            self.assertEqual(backend._patience(), 4)
        backend.spoken = False
        self.assertEqual(backend._patience(), 10)
        seen = []
        with patch.object(qwen_backend.Qwen3AsrBackend, "_patience", lambda self: seen.append(self.spoken) or .1):
            m.transcribe(sound(31))
            m.unload_now()
            m.transcribe(sound(29))
        self.assertEqual(seen, [False, True])

    def test_amd_and_the_switch_keep_the_old_rules(self):
        for options, switch in ((dict(hip="7.2"), "1"), ({}, "0")):
            with self.subTest(switch=switch), patch.dict(os.environ, RUYI_ASR_GPU_SHARE=switch):
                m = self.speech(**options)
                m.transcribe(sound())
                self.assertTrue(motion_job(compute, self.card, .02)[1])
                self.assertFalse(m.loaded)
                m.shutdown()

    def test_it_leaves_when_the_card_fills_up_beside_it(self):
        m = self.speech()
        m.transcribe(sound())
        job = compute.Lease("motion").acquire(3)
        self.addCleanup(job.release)
        self.card.take("motion", 2048)
        time.sleep(1.2)
        self.assertTrue(m.loaded)
        self.card.write("others", self.card.total - 2048 - CONTEXT - PEAK - 300)
        self.until(lambda: not m.loaded)
        self.assertEqual(m.status()["handoffCount"], 0)
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), refuse=True)

    def test_it_leaves_in_time_for_the_job_after_this_one(self):
        """后面还有一个在等：轮到他时他只看一眼显存，听写要在那之前走。"""
        m = self.speech()
        m.transcribe(sound())
        first = compute.Lease("motion").acquire(3)
        self.card.take("motion", 1300)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            second = pool.submit(motion_job, compute, self.card, .02, 2048, "next")
            self.until(lambda: compute.snapshot()["waiting"] == 1)
            self.card.write("others", self.card.total - 1300 - CONTEXT - PEAK - 1100)
            self.until(lambda: not m.loaded)
            self.card.take("motion", 0)
            first.release()
            self.assertTrue(second.result(5)[1])

    def test_a_running_sentence_is_never_cut_off(self):
        m = self.speech(total=8188, others=3500, sentence=1.2)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            talk = pool.submit(m.transcribe, sound())
            self.until(lambda: compute.snapshot()["owner"] == "asr" and m.loaded)
            job = pool.submit(motion_job, compute, self.card, .02)
            self.assertEqual(talk.result(5)["text"], "好")
            self.assertTrue(job.result(5)[1])
        self.assertEqual(m.load_count, 1)

    def test_a_copy_on_the_processor_goes_back_when_there_is_room_beside_the_job(self):
        with patch("ruyi_asr_shim.qwen_backend.GPU_FREE_SEC", .6):
            m = self.speech(total=16303, others=11500)
            self.busy()
            m.transcribe(sound())
            self.assertIn("cpu", m.status()["device"])
            time.sleep(1.2)
            self.assertTrue(m.loaded)
            self.card.write("others", 1700)
            self.until(lambda: not m.loaded)
            m.transcribe(sound())
            self.assertTrue(self.report(m)["beside"])

    def test_the_larger_model_only_where_it_fits_beside(self):
        folder = self.area / "models"
        for name in ("Qwen3-ASR-1.7B-hf", "Qwen3-ASR-0.6B-hf"):
            (folder / name).mkdir(parents=True)
            (folder / name / "config.json").write_text("{}")
            (folder / name / "model.safetensors").write_text("x")
        for others, name in ((1700, "qwen3-asr-1.7b"), (7000, "qwen3-asr-0.6b")):
            m = self.speech(others=others)
            backend = speech_backend(qwen_backend, self.card, models_root=str(folder), prefer="large")
            backend.model_dir = ""
            job = self.busy()
            backend.spoken = True
            backend.load()
            self.assertTrue(backend.gpu_resident)
            self.assertEqual(backend.resolved_model, name)
            backend.unload()
            self.assertFalse(backend.gpu_resident)
            job.release()
            m.shutdown()

    def test_over_http_only_those_who_ask_for_it_are_refused(self):
        self.speech(total=8188, others=3500)
        self.busy()
        with ServerFixture(factory=lambda: speech_backend(qwen_backend, self.card)) as s:
            status, _headers, body = s.transcribe(headers={"X-Ruyi-No-Room": "refuse"})
            self.assertEqual((status, body["error"]["type"]), (503, "no_room"))
            health = s.json_request("GET", "/health")[2]
            self.assertEqual((health["loaded"], health["compute"]["schema"], health["compute"]["owner"]), (False, "ruyi.compute.v1", "motion"))
            for headers in ({}, {"X-Ruyi-No-Room": "1"}):
                status, _headers, body = s.transcribe(headers=headers)
                self.assertEqual((status, body["text"]), (200, "好"))
            self.assertEqual(s.transcribe(headers={"X-Ruyi-No-Room": "refuse"})[0], 503)

    def test_a_cold_service_refuses_before_it_imports_torch(self):
        m = self.speech(total=8188, others=3500)
        self.busy()
        with patch.object(qwen_backend, "_built_for_nvidia", return_value=True), patch.dict(sys.modules, torch=None):
            start = time.monotonic()
            with self.assertRaises(NoRoom):
                m.transcribe(sound(), refuse=True)
            self.assertLess(time.monotonic() - start, 1.5)
        for pref in ("cpu", "xpu"):
            backend = speech_backend(qwen_backend, self.card, device=pref)
            with patch.object(qwen_backend, "_built_for_nvidia", return_value=True):
                self.assertFalse(backend._no_room_before_loading())

    def test_a_processor_that_was_chosen_is_not_a_missing_place(self):
        m = self.speech(total=8188, others=3500, device="cpu")
        self.busy()
        self.assertEqual(m.transcribe(sound(), refuse=True)["text"], "好")

    def test_unload_and_shutdown_end_the_place_beside(self):
        m = self.speech()
        m.transcribe(sound())
        self.busy("editor", 500)
        self.assertTrue(self.report(m)["beside"])
        self.assertTrue(m.unload_now())
        time.sleep(.7)
        self.assertEqual((compute.snapshot()["owner"], compute.snapshot()["waiting"]), ("editor", 0))

    # ── 新的和已经发布的混着用：真的几个进程，同一张编出来的卡 ──────────────────────────────

    def published(self, version):
        """从 git 的标签里取出发布过的那一版听写，不联网。"""
        root = HERE.parents[1]
        made = subprocess.run(["git", "-C", str(root), "archive", PUBLISHED_SPEECH[version], "asr-shim/ruyi_asr_shim"], capture_output=True)
        if made.returncode:
            self.skipTest("no tag " + PUBLISHED_SPEECH[version])
        folder = self.area / version
        with tarfile.open(fileobj=io.BytesIO(made.stdout)) as archive:
            archive.extractall(folder, filter="data")
        return folder / "asr-shim"

    def engine_source(self):
        """给了动作引擎的文件夹就用它自己的队伍文件，没给就用本仓这一份（摘要相同，见 Rules）。"""
        source = Path(os.environ.get("RUYI_MOTION_SOURCE") or Path(compute.__file__).parent)
        self.assertEqual(hashlib.sha256((source / "ruyi_compute.py").read_bytes()).hexdigest(), PUBLISHED_QUEUE)
        return source

    def start(self, *words):
        child = subprocess.Popen([sys.executable, "-B", str(HERE / "invented_card.py"), *map(str, words)], stdout=subprocess.PIPE,
                                 env={**os.environ, **self.env})
        self.addCleanup(lambda: child.poll() is None and child.kill())
        return child

    def answer(self, child, seconds=60):
        out = child.communicate(timeout=seconds)[0]
        self.assertEqual(child.returncode, 0)
        return json.loads(out)

    def test_two_published_engines_never_fail_their_check(self):
        for total, others in ((16303, 1700), (8188, 1700)):
            with self.subTest(total=total):
                m = self.speech(total=total, others=others)
                m.transcribe(sound())
                engines = [self.start("motion", self.engine_source(), 8, .1, gap) for gap in (.05, .3)]
                talks = 0
                while any(e.poll() is None for e in engines):
                    m.transcribe(sound())
                    talks += 1
                    time.sleep(.15)
                rows = [row for e in engines for row in self.answer(e)]
                self.assertEqual([fits for _wait, fits in rows], [True] * 16)
                self.assertEqual(m.load_count, 1)
                self.assertGreater(talks, 3)
                self.assertGreaterEqual(self.card.lowest(), 0)
                m.shutdown()

    def test_published_speech_beside_the_new_one_and_an_engine(self):
        for version in PUBLISHED_SPEECH:
            with self.subTest(version=version):
                m = self.speech()
                m.transcribe(sound())
                old = self.start("speech", self.published(version), 4, .3)
                engine = self.start("motion", self.engine_source(), 5, .1, .1)
                while old.poll() is None or engine.poll() is None:
                    self.assertEqual(m.transcribe(sound())["text"], "好")
                    time.sleep(.2)
                self.assertEqual([fits for _wait, fits in self.answer(engine)], [True] * 5)
                self.assertEqual(len(self.answer(old)["waits"]), 4)
                self.assertGreaterEqual(self.card.lowest(), 0)
                m.shutdown()

    def test_a_killed_engine_does_not_keep_the_ticket(self):
        m = self.speech()
        m.transcribe(sound())
        engine = self.start("motion", self.engine_source(), 1, 30, 0)
        self.until(lambda: compute.snapshot()["owner"] == "motion", 8)
        engine.kill()
        engine.wait(5)
        self.until(lambda: compute.snapshot()["owner"] == "asr")
        self.assertEqual(m.load_count, 1)

    def test_many_sentences_from_several_threads_while_jobs_come_and_go(self):
        m = self.speech()
        stop, failed = threading.Event(), []

        def talk():
            while not stop.is_set():
                try:
                    m.transcribe(sound(), refuse=True)
                except Exception as exc:  # noqa: BLE001
                    failed.append(repr(exc))
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            for _ in range(3):
                pool.submit(talk)
            try:
                rows = [motion_job(compute, self.card, .03) for _ in range(12)]
            finally:
                stop.set()
        self.assertEqual((failed, m.load_count, all(fits for _w, fits in rows)), ([], 1, True))


if __name__ == "__main__":
    unittest.main()
