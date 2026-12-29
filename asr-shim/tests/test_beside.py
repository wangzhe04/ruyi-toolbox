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
from unittest.mock import Mock, patch

import numpy as np

from ruyi_asr_shim import card, engine, qwen_backend, ruyi_compute as compute
from ruyi_asr_shim.audio import AudioBuffer
from ruyi_asr_shim.engine import EngineManager, NoRoom

from .invented_card import CONTEXT, PEAK, WEIGHTS, Card, fake_torch, fake_transformers, motion_job, speech_backend
from .test_server import ServerFixture

HERE = Path(__file__).resolve().parent
# 已经发布的动作引擎（2.1.1、2.2.0、2.3.x）和组件管理器 0.1.0 到 0.1.4 里的听写，带的都是这一份队伍文件。
PUBLISHED_QUEUE = "c04c26b0bf73bcaba18c22d33d3fa7edc9d6034fee3b0eb38fe18fd690303a96"
# 现在这一份：预检也读驱动的空闲显存。排队的规矩和票没有变。改它时动作引擎里的那一份一起改，再把这里换掉。
QUEUE = "679bb361a40715cea45882162b6b346e3654f16def5aec17c2c97a3440b8e742"
PUBLISHED_SPEECH = {"0.2.%d" % (n + 1): "component-manager-v0.1.%d" % n for n in range(5)}


def sound(seconds=.5):
    return AudioBuffer(samples=np.zeros(int(16000 * seconds), dtype=np.float32), sample_rate=16000)


class Rules(unittest.TestCase):
    """只有加减法，不碰显卡。"""

    def setUp(self):
        env = patch.dict(os.environ, RUYI_GPU_RESERVE_MIB="512")
        env.start()
        self.addCleanup(env.stop)
        for name in ("RUYI_MOTION_ESTIMATE_MIB", "RUYI_ASR_GPU_SHARE", "RUYI_KIMODO_ENCODER"):
            os.environ.pop(name, None)

    def test_who_may_stay_and_who_fits_beside(self):
        """used：别的程序，加上正在算的那一个已经占了的。"""
        held = CONTEXT + PEAK
        for total, used, stay, beside in (
                (4096, 1000, False, False), (6144, 1000, False, False), (8188, 1700, True, True), (8188, 3500, False, False),
                (12282, 1700, True, True), (16303, 1700, True, True), (16303, 11500, False, False), (16303, 13000, False, False),
                (24564, 1500, True, True), (24564, 3700, False, True), (24564, 6000, True, True), (32607, 6000, True, True)):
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

    def test_nobody_joins_a_job_that_may_still_want_more(self):
        """正在算的那一个装到一半：它还要多少看不出来，总按还没装算。"""
        for encoder, whole in (("", 2048), ("cpu", 2048), ("cuda", 2048 + 16384)):
            with patch.dict(os.environ, RUYI_KIMODO_ENCODER=encoder):
                for total in range(4000, 40000, 397):
                    for taken in range(0, whole + 1, 256):
                        free = total - taken
                        for need in (2200, 4800):
                            if free >= 0 and card.left_beside(free) >= need:
                                self.assertGreaterEqual(free - need, whole - taken + 1024, (encoder, total, taken))
        self.assertGreaterEqual(card.left_beside(24564 - 1500 - 2200), 4800, "a normal job on a large card leaves room")

    def test_when_to_leave_without_a_ticket(self):
        self.assertEqual([card.leave_below(r) for r in (["motion"], ["editor"], ["motion", "motion"], ["editor", "motion"])], [512, 512, 1536, 2560])

    def test_the_reading_through_the_driver(self):
        class Library:
            def __init__(self, count=1, failing="", free=9000, total=16303):
                self.count, self.failing, self.free, self.total = count, failing, free, total

            def __getattr__(self, name):
                def call(*args):
                    if name == self.failing:
                        return 1
                    if name == "nvmlDeviceGetCount_v2":
                        args[0]._obj.value = self.count
                    if name == "nvmlDeviceGetMemoryInfo":
                        args[1]._obj.free, args[1]._obj.total = self.free << 20, self.total << 20
                    return 0
                return call
        loader = "WinDLL" if os.name == "nt" else "CDLL"
        for library, expected in ((Library(), 9000), (Library(count=0), None), (Library(count=2), None), (Library(failing="nvmlInit_v2"), None),
                                  (Library(failing="nvmlDeviceGetHandleByIndex_v2"), None), (Library(failing="nvmlDeviceGetMemoryInfo"), None),
                                  (Library(total=0), None), (Library(free=20000), None)):
            with self.subTest(**vars(library)), patch.object(compute, "_card", None), patch.object(compute.ctypes, loader, lambda path: library):
                self.assertEqual(card.nvidia_free(), expected)
        with patch.object(compute, "_card", None), patch.object(compute.ctypes, loader, side_effect=OSError) as tried:
            self.assertEqual((card.nvidia_free(), card.nvidia_free()), (None, None))
            self.assertEqual(tried.call_count, 1, "a computer without the driver is asked once")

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

    def test_the_queue_file_is_the_one_of_the_engine(self):
        self.assertEqual(hashlib.sha256(Path(compute.__file__).read_bytes()).hexdigest(), QUEUE)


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
        for name in ("RUYI_ASR_GPU_WAIT_SEC", "RUYI_KIMODO_ENCODER", "RUYI_MOTION_ESTIMATE_MIB", "CUDA_VISIBLE_DEVICES"):
            os.environ.pop(name, None)

    def speech(self, total=16303, others=1700, hip=None, **options):
        self.card = Card(self.area / "card", total, others)
        for fakes in (patch.dict(sys.modules, torch=fake_torch(self.card, "speech", hip=hip), transformers=fake_transformers(self.card, "speech")),
                      patch.object(compute, "card_free_mib", lambda: self.card.free())):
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

    def left(self, m, handoffs=None):
        """模型走了，显存也真的还了。loaded 先变，显存和次数随后才变。"""
        self.until(lambda: not m.loaded and self.card.read("speech.held") <= CONTEXT)
        if handoffs is not None:
            self.until(lambda: m.status()["handoffCount"] == handoffs)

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
        self.assertEqual(compute.snapshot().get("owner"), "editor")
        self.assertTrue(self.report(m)["beside"])
        start = time.monotonic()
        for _ in range(5):
            m.transcribe(sound())
        self.assertLess(time.monotonic() - start, 1)
        opened.release()
        self.until(lambda: compute.snapshot().get("owner") == "asr")
        self.assertFalse(self.report(m)["beside"])
        self.assertEqual((m.load_count, m.unload_count), (1, 0))

    def test_it_loads_beside_a_running_job(self):
        m = self.speech()
        job = self.busy()
        m.transcribe(sound(), no_room="refuse")
        report = self.report(m)
        self.assertTrue(report["beside"])
        self.assertLess(report["waitedMs"], 300)
        self.assertNotIn("fallback", report)
        self.assertIn("cuda", m.status()["device"])
        self.assertEqual((compute.snapshot().get("owner"), compute.snapshot().get("waiting")), ("motion", 0))
        job.release()
        self.until(lambda: compute.snapshot().get("owner") == "asr")
        self.assertEqual(m.load_count, 1)

    def test_without_room_the_waiting_job_gets_the_card(self):
        m = self.speech(total=8188, others=3500)
        m.transcribe(sound())
        self.assertEqual(motion_job(compute, self.card, .05)[1], True)
        self.left(m, handoffs=1)

    def test_without_room_a_sentence_gets_its_answer_after_300_ms(self):
        m = self.speech(total=8188, others=3500)
        self.busy()
        start = time.monotonic()
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertEqual((m.loaded, m.status()["loading"], compute.snapshot().get("waiting")), (False, False, 0))
        # Or the text from the processor, just as soon.
        self.assertEqual(m.transcribe(sound(), no_room="processor")["text"], "好")
        report = self.report(m)
        self.assertEqual(report["fallback"], "gpu_queue_timeout")
        self.assertTrue(250 <= report["waitedMs"] < 1500, report)
        self.assertIn("cpu", m.status()["device"])
        with self.assertRaises(NoRoom):   # the copy on the processor does not answer somebody who has something faster
            m.transcribe(sound(), no_room="refuse")

    def test_a_full_card_nobody_queues_for_is_no_room_either(self):
        m = self.speech(total=16303, others=15000)
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.assertEqual(compute.snapshot()["state"], "idle")
        self.assertEqual(m.transcribe(sound())["text"], "好")
        self.assertEqual(self.report(m)["fallback"], "memory_preflight")

    def test_only_those_who_ask_for_it_get_the_short_wait(self):
        """已经发布的如意不带那个头：它等多久、等不到怎么办，都和以前一样。"""
        m = self.speech(total=8188, others=3500)
        backend = speech_backend(qwen_backend, self.card)
        self.assertEqual(backend._patience(), 10)
        backend.hurry = True
        self.assertEqual(backend._patience(), .3)
        with patch.dict(os.environ, RUYI_ASR_GPU_WAIT_SEC="0"):
            self.assertEqual(backend._patience(), 0)
        job, seen = self.busy(), []
        with patch.object(qwen_backend.Qwen3AsrBackend, "_patience", lambda self: seen.append((self.hurry, self.refuse)) or 3), \
                concurrent.futures.ThreadPoolExecutor(1) as pool:
            talk = pool.submit(m.transcribe, sound())
            self.until(lambda: compute.snapshot().get("waiting") == 1)
            self.card.take("motion", 0)
            job.release()
            self.assertEqual(talk.result(5)["text"], "好")
        self.assertEqual(seen, [(False, False)])
        self.assertIn("cuda", m.status()["device"])

    def test_a_refusal_ends_as_soon_as_there_is_room(self):
        """显卡满的时候，别人把一份装在了处理器上。显卡空了以后，要快的那一个不能一直听到「没有位置」。"""
        m = self.speech(total=16303, others=15000)
        m.transcribe(sound())
        self.assertEqual(self.report(m)["fallback"], "memory_preflight")
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.card.write("others", 1700)
        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
        self.assertIn("cuda", m.status()["device"])
        # Taken by a job, without room, then free again.
        m.unload_now()
        self.card.write("others", 11500)
        job = self.busy()
        m.transcribe(sound(), no_room="processor")
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.card.take("motion", 0)
        job.release()
        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
        self.assertIn("cuda", m.status()["device"])

    def later(self, m, seconds):
        """引擎的钟往前拨，不真的等。"""
        clock = m._clock
        m._clock = lambda: clock() + seconds

    def no_memory(self, m, no_room):
        """一句话，算到一半显存不够；让开以后再算的那一次是好的。"""
        make = m._factory

        def fails():
            m._factory = make
            backend = make()
            backend._transcribe_one = Mock(side_effect=RuntimeError("out of memory"))
            return backend
        m._factory = fails
        return m.transcribe(sound(), no_room=no_room)

    def test_a_job_that_was_too_large_does_not_keep_it_away_from_the_next_one(self):
        m = self.speech()
        job = self.busy()
        with self.assertRaises(NoRoom):
            self.no_memory(m, "refuse")
        job.release()
        self.busy("editor", 500)
        self.later(m, engine.SQUEEZED_SEC - 60)
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.later(m, 60)
        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
        self.assertTrue(self.report(m)["beside"])

    def test_a_copy_on_the_processor_is_not_kept_from_the_card_for_good_either(self):
        for how in ("a sentence ran out of memory", "it could not be loaded beside the job"):
            for ask in ("refuse", "nobody"):
                with self.subTest(how=how, ask=ask), patch.object(qwen_backend, "GPU_FREE_SEC", .1):
                    m, job = self.speech(), self.busy(mib=600)
                    try:
                        if how.startswith("a sentence"):
                            self.no_memory(m, "processor")
                        else:
                            with patch.object(sys.modules["torch"].cuda, "mem_get_info", lambda: (900 * card.MIB, 16303 * card.MIB)):
                                m.transcribe(sound(), no_room="processor")
                        self.assertIn("cpu", m.status()["device"])
                        self.later(m, engine.SQUEEZED_SEC - 60)
                        with self.assertRaises(NoRoom):
                            m.transcribe(sound(), no_room="refuse")
                        time.sleep(1.6)   # it looks every half second and moves after the second look
                        self.assertTrue(m.loaded, "it does not join the job during these ten minutes")
                        self.later(m, 60)
                        if ask == "nobody":   # it moves by itself, and the next sentence is computed on the card
                            self.until(lambda: not m.loaded)
                        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
                        self.assertTrue(self.report(m)["beside"])
                    finally:
                        m.shutdown()
                        job.release()

    def test_when_torch_sees_less_memory_than_the_driver(self):
        """装在旁边没有成：没说不要等的，接着照老规矩排队；说了的，马上处理。都不会反复去挤。"""
        for no_room in ("", "processor", "refuse"):
            with self.subTest(no_room=no_room):
                m = self.speech(total=8188, others=2000)
                cuda, job = sys.modules["torch"].cuda, self.busy(mib=600)
                cuda.mem_get_info = lambda: (max(0, self.card.free() - 1000) << 20, self.card.total << 20)
                with patch.dict(os.environ, RUYI_ASR_GPU_WAIT_SEC="1"), patch("ruyi_asr_shim.qwen_backend.GPU_FREE_SEC", .1):
                    start = time.monotonic()
                    if no_room == "refuse":
                        with self.assertRaises(NoRoom):
                            m.transcribe(sound(), no_room=no_room)
                    else:
                        m.transcribe(sound(), no_room=no_room)
                        self.assertEqual(self.report(m)["fallback"], "gpu_queue_timeout")
                        time.sleep(1.2)
                        self.assertEqual(m.load_count, 1)
                    waited = time.monotonic() - start
                self.assertGreater(waited, {"": 2.2, "processor": 1.2, "refuse": 0}[no_room])
                m.shutdown()
                job.release()

    def test_the_editor_leaves_earlier_when_somebody_waits_behind_it(self):
        m = self.speech()
        m.transcribe(sound())
        opened = compute.Lease("editor").acquire(3)
        self.card.take("editor", 800)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            job = pool.submit(motion_job, compute, self.card, .02)
            self.until(lambda: compute.snapshot().get("waiting") == 1)
            self.card.write("others", self.card.total - 800 - CONTEXT - PEAK - 2000)   # 2000 free: enough for nobody's check
            self.left(m)
            self.card.take("editor", 0)
            opened.release()
            self.assertTrue(job.result(5)[1])

    def test_a_card_that_cannot_be_read_costs_no_look_at_the_queue(self):
        self.speech(hip="7.2")
        backend = speech_backend(qwen_backend, self.card)
        backend._torch = sys.modules["torch"]
        with patch.object(card, "others", side_effect=AssertionError("the queue was read")):
            self.assertIsNone(backend._left_beside())

    def test_a_working_copy_is_kept_when_the_models_cannot_be_read(self):
        self.speech()
        backend = speech_backend(qwen_backend, self.card, models_root=str(self.area / "gone"))
        self.assertIsNone(backend.room_now())

    def test_a_copy_on_the_processor_answers_when_nobody_can_say_whether_there_is_room(self):
        m = self.speech(total=16303, others=15000)
        with patch.object(card, "nvidia_free", return_value=None):   # 例如有两张英伟达显卡
            m.transcribe(sound())
            self.assertEqual(self.report(m)["fallback"], "memory_preflight")
            self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")

    def test_another_speech_component_gets_the_card_as_before(self):
        m = self.speech()
        m.transcribe(sound())
        job = compute.Lease("motion").acquire(3)
        self.assertTrue(self.report(m)["beside"])
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            other = pool.submit(compute.Lease("asr").acquire, 5)
            self.left(m)
            job.release()
            other.result(5).release()
        self.left(m, handoffs=1)
        self.assertEqual(self.card.free(), 16303 - 1700 - CONTEXT)

    def test_a_card_that_runs_out_beside_a_job_costs_no_sentence(self):
        class OutOfMemoryError(RuntimeError):
            pass
        for where in ("transfer", "sentence"):
            for no_room in ("refuse", "processor"):
                with self.subTest(where=where, no_room=no_room):
                    m = self.speech()
                    job = self.busy()
                    take = self.card.take

                    def full(who, mib):
                        if who == "speech" and mib == CONTEXT + (PEAK if where == "sentence" else WEIGHTS):
                            raise OutOfMemoryError("CUDA out of memory.")
                        take(who, mib)
                    with patch.object(self.card, "take", full):
                        if no_room == "refuse":
                            with self.assertRaises(NoRoom):
                                m.transcribe(sound(), no_room=no_room)
                            self.assertFalse(m.loaded)
                        else:
                            self.assertEqual(m.transcribe(sound(), no_room=no_room)["text"], "好")
                            self.assertEqual((self.report(m)["fallback"], "cpu" in m.status()["device"]), ("gpu_queue_timeout", True))
                    self.assertEqual(compute.snapshot().get("waiting"), 0)
                    with patch("ruyi_asr_shim.qwen_backend.GPU_FREE_SEC", .1):   # it does not squeeze in beside this job again
                        time.sleep(.8)
                        self.assertEqual(m.loaded, no_room == "processor")
                    if no_room == "refuse":   # nor for the next sentence, although the memory is free again
                        with self.assertRaises(NoRoom):
                            m.transcribe(sound(), no_room="refuse")
                        self.card.take("motion", 0)
                        job.release()
                        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
                        job = self.busy("editor", 500)   # once it had a ticket, it may sit beside somebody again
                        self.until(lambda: self.report(m)["beside"])
                        m.unload_now()
                        m.transcribe(sound(), no_room="refuse")
                        self.assertTrue(self.report(m)["beside"])
                    m.shutdown()
                    job.release()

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
        self.left(m)
        self.assertEqual(m.status()["handoffCount"], 0)
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")

    def test_it_leaves_in_time_for_the_job_after_this_one(self):
        """后面还有一个在等：轮到他时他只看一眼显存，听写要在那之前走。"""
        m = self.speech()
        m.transcribe(sound())
        first = compute.Lease("motion").acquire(3)
        self.card.take("motion", 1300)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            second = pool.submit(motion_job, compute, self.card, .02, 2048, "next")
            self.until(lambda: compute.snapshot().get("waiting") == 1)
            self.card.write("others", self.card.total - 1300 - CONTEXT - PEAK - 1100)
            self.left(m)
            self.card.take("motion", 0)
            first.release()
            self.assertTrue(second.result(5)[1])

    def test_a_running_sentence_is_never_cut_off(self):
        m = self.speech(total=8188, others=3500, sentence=1.2)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            talk = pool.submit(m.transcribe, sound())
            self.until(lambda: compute.snapshot().get("owner") == "asr" and m.loaded)
            job = pool.submit(motion_job, compute, self.card, .02)
            self.assertEqual(talk.result(5)["text"], "好")
            self.assertTrue(job.result(5)[1])
        self.assertEqual(m.load_count, 1)

    def test_a_copy_on_the_processor_goes_back_when_there_is_room_beside_the_job(self):
        with patch("ruyi_asr_shim.qwen_backend.GPU_FREE_SEC", .6):
            m = self.speech(total=16303, others=11500)
            self.busy()
            m.transcribe(sound(), no_room="processor")
            self.assertIn("cpu", m.status()["device"])
            time.sleep(1.2)
            self.assertTrue(m.loaded)
            self.card.write("others", 1700)
            self.left(m)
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
            backend.load()
            self.assertTrue(backend.gpu_resident)
            self.assertEqual(backend.resolved_model, name)
            backend.unload()
            self.assertFalse(backend.gpu_resident)
            job.release()
            m.shutdown()

    def blind(self):
        """Windows 上 torch 的读数：看得见自己占的，看不见别的程序占的。"""
        sys.modules["torch"].cuda.mem_get_info = lambda: ((self.card.total - 1236 - self.card.read("speech.held")) * card.MIB, self.card.total * card.MIB)

    def test_the_larger_model_only_where_the_whole_card_has_room(self):
        """别的程序占了 12 GB，torch 看不见。挑 1.7B 再被核对挡下来，就白白退到了处理器上：0.6B 装得下。"""
        folder = self.area / "models"
        for name in ("Qwen3-ASR-1.7B-hf", "Qwen3-ASR-0.6B-hf"):
            (folder / name).mkdir(parents=True)
            (folder / name / "config.json").write_text("{}")
            (folder / name / "model.safetensors").write_text("x")
        for no_room in ("", "refuse"):
            with self.subTest(no_room=no_room):
                m = self.speech(others=12000, model_repo="", models_root=str(folder), model_dir="", prefer="large")
                self.blind()
                for _ in range(3):
                    self.assertEqual(m.transcribe(sound(), no_room=no_room)["text"], "好")
                self.assertEqual((m._backend.resolved_model, "cuda" in m.status()["device"], m.load_count), ("qwen3-asr-0.6b", True, 1))
                m.shutdown()

    def test_the_running_job_loads_its_model_between_the_two_readings(self):
        """看的时候动作还没装，核对的时候已经装了一部分。留给它的那一份不能算两次。"""
        for total, taken in ((8188, 1300), (8188, 1800), (8188, 2048), (16303, 2048)):
            with self.subTest(total=total, taken=taken), patch.dict(os.environ, RUYI_ASR_GPU_WAIT_SEC="1"):
                m, select = self.speech(total=total), qwen_backend.select_device
                self.blind()
                job = compute.Lease("motion").acquire(3)

                def late(*args):
                    self.card.take("motion", taken)
                    return select(*args)
                try:
                    with patch.object(qwen_backend, "select_device", late):
                        m.transcribe(sound())
                    self.assertEqual((self.report(m).get("fallback"), self.report(m)["beside"]), (None, True))
                    self.assertLess(self.report(m)["waitedMs"], 300)
                    self.assertGreaterEqual(self.card.free(), 2048 - taken, "the job still gets the rest that it needs")
                finally:
                    m.shutdown()
                    self.card.take("motion", 0)
                    job.release()

    def test_another_program_fills_the_card_between_the_two_readings(self):
        """这时少掉的不是动作要的：剩下的装不下听写，就不装。"""
        with patch.dict(os.environ, RUYI_ASR_GPU_WAIT_SEC="1"):
            m, select = self.speech(total=8188), qwen_backend.select_device
            self.blind()
            self.busy(mib=600)

            def late(*args):
                self.card.write("others", 5300)
                return select(*args)
            with patch.object(qwen_backend, "select_device", late):
                m.transcribe(sound())
            self.assertIn("cpu", m.status()["device"])

    def test_over_http_only_those_who_ask_for_it_are_refused(self):
        self.speech(total=8188, others=3500)
        self.busy()
        with ServerFixture(factory=lambda: speech_backend(qwen_backend, self.card)) as s:
            status, _headers, body = s.transcribe(headers={"X-Ruyi-No-Room": "refuse"})
            self.assertEqual((status, body["error"]["type"]), (503, "no_room"))
            health = s.json_request("GET", "/health")[2]
            self.assertEqual((health["loaded"], health["compute"]["schema"], health["compute"]["owner"]), (False, "ruyi.compute.v1", "motion"))
            status, _headers, body = s.transcribe(headers={"X-Ruyi-No-Room": "processor"})
            self.assertEqual((status, body["text"]), (200, "好"))
            with patch.object(s.manager, "transcribe", return_value={"text": ""}) as asked:
                for headers in ({}, {"X-Ruyi-No-Room": "1"}):
                    self.assertEqual(s.transcribe(headers=headers)[0], 200)
            self.assertEqual([call.kwargs["no_room"] for call in asked.call_args_list], ["", ""])
            self.assertEqual(s.transcribe(headers={"X-Ruyi-No-Room": "refuse"})[0], 503)

    def test_a_cold_service_refuses_before_it_imports_torch(self):
        m = self.speech(total=8188, others=3500)
        self.busy()
        with patch.object(qwen_backend, "_built_for_nvidia", return_value=True), patch.dict(sys.modules, torch=None):
            start = time.monotonic()
            with self.assertRaises(NoRoom):
                m.transcribe(sound(), no_room="refuse")
            self.assertLess(time.monotonic() - start, 1.5)
        with patch.object(qwen_backend, "_built_for_nvidia", return_value=True):
            backend = speech_backend(qwen_backend, self.card)
            backend.hurry = True
            self.assertTrue(backend._no_room_before_loading())
            with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="-1"):
                self.assertFalse(backend._no_room_before_loading(), "the card may be hidden")
            for options in (dict(device="cpu"), dict(device="xpu"), dict(models_root=str(self.area / "no models"))):
                self.assertFalse(speech_backend(qwen_backend, self.card, **options)._no_room_before_loading())
            backend.model_dir = str(self.area / "gone")
            self.assertFalse(backend._no_room_before_loading(), "a missing model is a message of its own")

    def test_a_refusal_does_not_stand_in_line_behind_those_who_are_off_the_card(self):
        """前面那一个自己也在等显卡，或者正在处理器上算一段长录音：有更快办法的不陪着等。"""
        for front in ("waits for the card", "computes on the processor"):
            with self.subTest(front=front), concurrent.futures.ThreadPoolExecutor(1) as pool:
                m = self.speech(total=8188, others=3500, sentence=3)
                job = self.busy()
                if front.startswith("waits"):
                    first = pool.submit(m.transcribe, sound())
                    self.until(lambda: compute.snapshot().get("waiting") == 1)
                else:
                    first = pool.submit(m.transcribe, sound(), no_room="processor")
                    self.until(lambda: m.loaded)
                start = time.monotonic()
                with self.assertRaises(NoRoom):
                    m.transcribe(sound(), no_room="refuse")
                self.assertTrue(.2 < time.monotonic() - start < 1.5, time.monotonic() - start)
                self.assertFalse(first.done())
                self.card.take("motion", 0)
                job.release()
                self.assertEqual(first.result(15)["text"], "好", "the one in front is not disturbed")
                m.shutdown()

    def test_a_refusal_waits_for_a_sentence_that_is_on_the_card(self):
        """前面那一句正在显卡上算，几秒就完：等它，不算没有位置。"""
        m = self.speech(sentence=1)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            first = pool.submit(m.transcribe, sound())
            self.until(lambda: m.loaded)
            self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
            self.assertTrue(first.done())

    def test_nobody_is_overtaken_by_those_who_always_have_a_next_sentence(self):
        """先来先服务。别人一句接一句，也轮得到急着要答案的那一个。"""
        m, stop, longest = self.speech(sentence=.15), threading.Event(), {}

        def talks():
            while not stop.is_set():
                m.transcribe(sound())
        m.transcribe(sound())
        others = [threading.Thread(target=talks) for _ in range(3)]
        for thread in others:
            thread.start()
        try:
            for how in ("", "processor", "refuse"):
                longest[how] = 0
                for _ in range(4):
                    start = time.monotonic()
                    pool = concurrent.futures.ThreadPoolExecutor(1)
                    self.assertEqual(pool.submit(m.transcribe, sound(), no_room=how).result(8)["text"], "好")
                    longest[how] = max(longest[how], time.monotonic() - start)
                    pool.shutdown()
        finally:
            stop.set()
            for thread in others:
                thread.join(10)
        self.assertLess(max(longest.values()), 2, longest)

    def test_first_come_first_served(self):
        m, served = self.speech(sentence=.5), []
        m.transcribe(sound())
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            for n, how in enumerate(("", "refuse", "", "processor", "refuse")):
                pool.submit(lambda n=n, how=how: (m.transcribe(sound(), no_room=how), served.append(n)))
                time.sleep(.05)
        self.assertEqual(served, [0, 1, 2, 3, 4])

    def test_no_refusal_while_the_one_in_front_is_still_looking(self):
        """前面那一个只是在看放不放得下，还没有排队：这不算没有位置。"""
        m, look = self.speech(), qwen_backend.Qwen3AsrBackend._left_beside
        self.busy()

        def slowly(backend, mine=""):
            time.sleep(.7)
            return look(backend, mine)
        with patch.object(qwen_backend.Qwen3AsrBackend, "_left_beside", slowly), concurrent.futures.ThreadPoolExecutor(1) as pool:
            first = pool.submit(m.transcribe, sound())
            self.until(lambda: m.status()["loading"])
            self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
            self.assertEqual(first.result(5)["text"], "好")
        self.assertTrue(self.report(m)["beside"])

    def test_several_refusals_at_once_on_a_cold_service(self):
        m = self.speech(total=8188, others=3500)
        self.busy()

        def one(_n):
            start = time.monotonic()
            with self.assertRaises(NoRoom):
                m.transcribe(sound(), no_room="refuse")
            return time.monotonic() - start
        with patch.object(qwen_backend, "_built_for_nvidia", return_value=True), patch.dict(sys.modules, torch=None), \
                concurrent.futures.ThreadPoolExecutor(6) as pool:
            self.assertLess(max(pool.map(one, range(6))), 1.2, "they do not wait one after the other")

    def test_a_copy_for_amd_on_the_processor_does_not_answer_a_refusal(self):
        """显存满的时候装在处理器上的那一份，在 AMD 上一句话要好几分钟。再试一次显卡，不行就说没有位置。"""
        m = self.speech(others=15500, hip="7.2")
        m.transcribe(sound())
        self.assertIn("cpu", m.status()["device"])
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.card.write("others", 1700)
        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")
        self.assertIn("rocm", m.status()["device"])

    def test_memory_that_runs_out_with_the_ticket_in_hand(self):
        """票在手里，核对也过了，别的程序（例如游戏）这时把显存占满：也是没有位置，不是出错，也不改在处理器上算。"""
        class OutOfMemoryError(RuntimeError):
            pass
        for where in ("transfer", "sentence"):
            with self.subTest(where=where):
                m, take = self.speech(), self.card.take

                def full(who, mib):
                    if mib == CONTEXT + (PEAK if where == "sentence" else WEIGHTS):
                        raise OutOfMemoryError("CUDA out of memory.")
                    take(who, mib)
                with patch.object(self.card, "take", full):
                    for _ in range(2):
                        with self.assertRaises(NoRoom):
                            m.transcribe(sound(), no_room="refuse")
                    if where == "sentence":   # everybody else as before
                        with self.assertRaises(engine.EngineError) as told:
                            m.transcribe(sound())
                        self.assertNotIsInstance(told.exception, NoRoom)
                    else:
                        self.assertEqual(m.transcribe(sound())["text"], "好")
                        self.assertEqual((self.report(m)["fallback"], "cpu" in m.status()["device"]), ("model_transfer_failed", True))
                self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好", "the memory is free again")
                self.assertIn("cuda", m.status()["device"])
                m.shutdown()

    def test_the_build_for_amd_waits_rather_than_use_the_processor(self):
        """AMD 版的 torch 在处理器上一句话要好几分钟。显卡几秒后就空的话，等它才快。"""
        m = self.speech(hip="7.2")
        job = self.busy()
        start = time.monotonic()
        with self.assertRaises(NoRoom):
            m.transcribe(sound(), no_room="refuse")
        self.assertLess(time.monotonic() - start, 1.5)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            talk = pool.submit(m.transcribe, sound(), no_room="processor")
            time.sleep(1.2)
            self.assertFalse(talk.done())
            self.card.take("motion", 0)
            job.release()
            self.assertEqual(talk.result(5)["text"], "好")
        self.assertIn("rocm", m.status()["device"])

    def test_a_processor_that_was_chosen_is_not_a_missing_place(self):
        m = self.speech(total=8188, others=3500, device="cpu")
        self.busy()
        self.assertEqual(m.transcribe(sound(), no_room="refuse")["text"], "好")

    def test_unload_and_shutdown_end_the_place_beside(self):
        m = self.speech()
        m.transcribe(sound())
        self.busy("editor", 500)
        self.assertTrue(self.report(m)["beside"])
        self.assertTrue(m.unload_now())
        time.sleep(.7)
        self.assertEqual((compute.snapshot().get("owner"), compute.snapshot().get("waiting")), ("editor", 0))
        m.transcribe(sound())
        self.assertTrue(self.report(m)["beside"])
        m.shutdown()
        self.assertEqual((m.loaded, self.card.read("speech.held"), compute.snapshot().get("waiting")), (False, CONTEXT, 0))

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
        self.assertIn('"%s"' % version, (folder / "asr-shim/ruyi_asr_shim/__init__.py").read_text("utf-8"), "the tag holds another version")
        return folder / "asr-shim"

    def engine_source(self, age):
        """动作引擎带的队伍文件。old：已经发布的那一份，和已经发布的听写带的相同，从标签里取。
        new：给了动作引擎的文件夹就用它自己的，没给就用本仓这一份（摘要相同，见 Rules）。"""
        if age == "old":
            source = self.published("0.2.5") / "ruyi_asr_shim"
        else:
            source = Path(os.environ.get("RUYI_MOTION_SOURCE") or Path(compute.__file__).parent)
        self.assertEqual(hashlib.sha256((source / "ruyi_compute.py").read_bytes()).hexdigest(), PUBLISHED_QUEUE if age == "old" else QUEUE)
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

    def test_two_engines_old_and_new_never_fail_their_check(self):
        for total, others in ((16303, 1700), (8188, 1700)):
            with self.subTest(total=total):
                m = self.speech(total=total, others=others)
                m.transcribe(sound())
                engines = [self.start("motion", self.engine_source(age), 8, .1, gap) for age, gap in (("old", .05), ("new", .3))]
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
        for version, age in zip(PUBLISHED_SPEECH, ("old", "new", "old", "new", "new")):
            with self.subTest(version=version, engine=age):
                m = self.speech()
                m.transcribe(sound())
                old = self.start("speech", self.published(version), 4, .3)
                engine = self.start("motion", self.engine_source(age), 5, .1, .1)
                while old.poll() is None or engine.poll() is None:
                    self.assertEqual(m.transcribe(sound())["text"], "好")
                    time.sleep(.2)
                self.assertEqual([fits for _wait, fits in self.answer(engine)], [True] * 5)
                said = self.answer(old)
                self.assertEqual(len(said["waits"]), 4)
                self.assertIn(None, [fallback for _ms, fallback in said["waits"]], "the published one reached the card as well")
                self.assertGreaterEqual(self.card.lowest(), 0)
                m.shutdown()

    def test_a_killed_engine_does_not_keep_the_ticket(self):
        m = self.speech()
        m.transcribe(sound())
        for age in ("old", "new"):
            with self.subTest(engine=age):
                engine = self.start("motion", self.engine_source(age), 1, 30, 0)
                self.until(lambda: compute.snapshot().get("owner") == "motion", 8)
                engine.kill()
                engine.wait(5)
                self.until(lambda: compute.snapshot().get("owner") == "asr")
                self.assertEqual(m.load_count, 1)

    def test_many_sentences_from_several_threads_while_jobs_come_and_go(self):
        m = self.speech()
        stop, failed = threading.Event(), []

        def talk():
            while not stop.is_set():
                try:
                    m.transcribe(sound(), no_room="refuse")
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
