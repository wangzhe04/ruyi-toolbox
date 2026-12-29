"""GPU lifecycle regression tests use no accelerator, network or weights."""
import concurrent.futures
import contextlib
import ctypes
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

from ruyi_asr_shim import ruyi_compute as compute
from ruyi_asr_shim.engine import EngineError, EngineManager
from ruyi_asr_shim.qwen_backend import Qwen3AsrBackend

from .helpers import FakeBackend, Recorder


@contextlib.contextmanager
def compute_lease(role):
    lease = compute.Lease(role).acquire(1)
    try:
        yield
    finally:
        lease.release()


class SharedQueue(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        env = patch.dict(os.environ, RUYI_COMPUTE_HOME=area.name, RUYI_GPU_RESERVE_MIB="512", RUYI_ASR_GPU_SHARE="0")   # the rules without a look at the memory; test_beside.py has the others
        env.start()
        self.addCleanup(env.stop)

    @unittest.skipUnless(os.getenv("RUYI_MOTION_SOURCE"), "Set RUYI_MOTION_SOURCE to the Motion Engine source folder")
    def test_isolated_distribution_uses_identical_queue(self):
        other = Path(os.environ["RUYI_MOTION_SOURCE"]) / "ruyi_compute.py"
        self.assertEqual(other.read_text("utf8"), Path(compute.__file__).read_text("utf8"))

    def test_fifo_cancel_and_crash(self):
        child = subprocess.Popen([sys.executable, "-B", "-c",
            "from ruyi_asr_shim.ruyi_compute import Lease;import os,sys;"
            "held=Lease('motion').acquire(1);print('ready',flush=True);sys.stdin.readline();os._exit(7)"],
            cwd=Path(__file__).resolve().parents[1], stdout=subprocess.PIPE, stdin=subprocess.PIPE)
        with child:
            try:
                self.assertEqual(child.stdout.readline().strip(), b"ready")
                self.assertEqual(compute.snapshot()["owner"], "motion")
                with self.assertRaises(TimeoutError):
                    compute.Lease("asr").acquire(0)
                def stop(stage):
                    self.assertIn("queued", stage)
                    raise InterruptedError()
                with self.assertRaises(InterruptedError):
                    compute.Lease("asr").acquire(30, stop)
                self.assertEqual(compute.snapshot()["waiting"], 0)
                first, second = threading.Event(), threading.Event()
                with concurrent.futures.ThreadPoolExecutor(2) as pool:
                    a = pool.submit(compute.Lease("editor").acquire, 5, lambda s: first.set())
                    self.assertTrue(first.wait(2))
                    b = pool.submit(compute.Lease("asr").acquire, 5, lambda s: second.set())
                    self.assertTrue(second.wait(2))
                    self.assertEqual(compute.snapshot()["waitingByRole"], {"editor": 1, "asr": 1})
                    child.stdin.write(b"exit\n")
                    child.stdin.flush()
                    self.assertEqual(child.wait(timeout=3), 7)
                    owner = a.result(timeout=3)
                    self.assertTrue(owner.contended())
                    self.assertFalse(b.done())
                    owner.release()
                    b.result(timeout=3).release()
                    self.assertEqual(compute.snapshot()["state"], "idle")
            finally:
                if child.poll() is None:
                    child.kill()

    def test_a_busy_registry_delays_a_ticket_but_never_fails_it(self):
        area = Path(os.environ["RUYI_COMPUTE_HOME"])
        first = compute.Lease("motion").acquire(1)
        self.addCleanup(first.release)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            second = pool.submit(lambda: compute.Lease("asr").acquire(30))
            while compute.snapshot().get("waiting") != 1 and not second.done():
                time.sleep(.02)
            with compute._gate(area, timeout=10):
                time.sleep(1.6)
            first.release()
            second.result(20).release()
        # The caller's own limit still ends the wait.
        with compute._gate(area, timeout=10), self.assertRaises(TimeoutError):
            compute.Lease("asr").acquire(.1)
        self.assertEqual(compute.snapshot()["state"], "idle")

    def test_never_unload_an_in_flight_model_then_yield(self):
        rec = Recorder()
        processing, finish = threading.Event(), threading.Event()
        class Resident(FakeBackend):
            gpu_resident = True
            def load(self):
                self.ticket = compute.Lease("asr").acquire(3)
                super().load()
            def contended(self):
                return self.ticket.contended()
            def unload(self):
                self.ticket.release()
                super().unload()
            def transcribe(self, *args):
                processing.set()
                finish.wait(3)
                return super().transcribe(*args)
        m = EngineManager(lambda: Resident(rec), idle_unload_sec=0)
        self.addCleanup(m.shutdown)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            current = pool.submit(m.transcribe, None)
            self.assertTrue(processing.wait(2))
            upcoming = pool.submit(compute.Lease("motion").acquire, 4)
            time.sleep(.65)
            self.assertTrue(m.loaded)
            self.assertFalse(upcoming.done())
            finish.set()
            self.assertTrue(current.result(timeout=2)["text"])
            upcoming.result(timeout=2).release()
            self.assertFalse(m.loaded)
            self.assertEqual(m.status()["handoffCount"], 1)
            m.transcribe(None)
            self.assertEqual(m.load_count, 2)
            # The idle reaper also hands over when idle_unload_sec=0.
            compute.Lease("motion").acquire(2).release()
            self.assertEqual(m.status()["handoffCount"], 2)

    def test_a_model_that_fell_back_to_the_cpu_returns_when_the_gpu_is_free(self):
        rec, busy = Recorder(), compute.Lease("motion").acquire(1)
        self.addCleanup(busy.release)
        class Shared(FakeBackend, Qwen3AsrBackend):
            def __init__(self, rec):
                Qwen3AsrBackend.__init__(self, "test")
                FakeBackend.__init__(self, rec)
            def load(self):
                self.compute_report = {"waitedMs": 0}
                try:
                    self._ticket = compute.Lease("asr").acquire(0)
                except TimeoutError:
                    self.compute_report["fallback"] = "gpu_queue_timeout"
                super().load()
            def unload(self):
                self._release()
                super().unload()
        with patch("ruyi_asr_shim.qwen_backend.GPU_FREE_SEC", .6):
            # idle_unload_sec=0 keeps the model for good, so only the queue can send it back.
            m = EngineManager(lambda: Shared(rec), idle_unload_sec=0)
            self.addCleanup(m.shutdown)
            m.transcribe(None)
            self.assertEqual(m.status()["computeReport"]["fallback"], "gpu_queue_timeout")
            time.sleep(1.4)
            self.assertTrue(m.loaded, "the GPU is still taken")
            busy.release()
            deadline = time.monotonic()+6
            while m.loaded and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertFalse(m.loaded)
            m.transcribe(None)
            self.assertNotIn("fallback", m.status()["computeReport"])
            self.assertEqual(compute.snapshot()["owner"], "asr")
            time.sleep(1.4)
            self.assertTrue(m.loaded, "on the GPU it stays")
            self.assertEqual((rec.loads, m.status()["handoffCount"]), (2, 0))

    def test_a_short_gap_between_two_jobs_does_not_call_the_model_back(self):
        backend = Qwen3AsrBackend("test")
        self.assertFalse(backend.gpu_free_again(0.))
        backend.compute_report = {"fallback": "memory_preflight"}
        self.assertFalse(backend.gpu_free_again(0.) or backend.gpu_free_again(99.))
        backend.compute_report = {"fallback": "gpu_queue_unavailable"}
        self.assertFalse(any(backend.gpu_free_again(float(t)) for t in range(20)), "a queue that does not work")
        backend.compute_report = {"fallback": "gpu_queue_timeout"}
        self.assertFalse(any(backend.gpu_free_again(float(t)) for t in range(5)))
        with compute_lease("motion"):
            self.assertFalse(backend.gpu_free_again(5.5))
        self.assertFalse(any(backend.gpu_free_again(float(t)) for t in range(6, 11)))
        self.assertTrue(backend.gpu_free_again(11.1))
        # A registry that cannot be read for a moment says nothing: no change, and the count goes on.
        with patch.object(compute, "snapshot", return_value=dict(state="unavailable")):
            self.assertFalse(backend.gpu_free_again(12.))
        self.assertTrue(backend.gpu_free_again(12.5))
        # Nobody looked for a while, for example during a long transcription: start again.
        self.assertFalse(backend.gpu_free_again(30.))
        self.assertTrue(backend.gpu_free_again(31.9) or any(backend.gpu_free_again(31.9+t) for t in (1., 2., 3., 4.)))

    def _queued_request(self, m):
        """Start one transcription and wait until its load stands in the GPU queue."""
        pool = concurrent.futures.ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        job = pool.submit(m.transcribe, None)
        deadline = time.monotonic() + 5
        while compute.snapshot().get("waitingByRole") != {"asr": 1} and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual(compute.snapshot()["waitingByRole"], {"asr": 1})
        self.assertTrue(m.status()["loading"])
        return job

    def _queueing_manager(self, rec):
        class Queueing(FakeBackend):
            cancel_wait = None
            ticket = None
            def load(self):
                def progress(stage):
                    if self.cancel_wait.is_set():
                        raise InterruptedError("ASR GPU wait cancelled")
                self.ticket = compute.Lease("asr").acquire(30, progress)
                super().load()
            def unload(self):
                if self.ticket is not None:
                    self.ticket.release()
                super().unload()
        return EngineManager(lambda: Queueing(rec), idle_unload_sec=0)

    def test_unload_answers_at_once_and_leaves_the_gpu_queue(self):
        rec, busy = Recorder(), compute.Lease("motion").acquire(1)
        self.addCleanup(busy.release)
        m = self._queueing_manager(rec)
        self.addCleanup(m.shutdown)
        job = self._queued_request(m)
        start = time.monotonic()
        self.assertEqual(m.request_unload(), "loading")
        self.assertLess(time.monotonic() - start, 1)
        with self.assertRaises(EngineError):
            job.result(timeout=3)
        self.assertEqual(compute.snapshot()["waiting"], 0)
        self.assertEqual((rec.loads, m.loaded, m.status()["loading"]), (0, False, False))
        # The cancelled wait belongs to that load only: the next request queues and runs as usual.
        busy.release()
        self.assertTrue(m.transcribe(None)["text"])
        self.assertTrue(m.loaded, "the old unload request must not hit the new model")
        self.assertEqual(m.status()["handoffCount"], 0)

    def test_shutdown_does_not_wait_in_the_gpu_queue(self):
        rec, busy = Recorder(), compute.Lease("motion").acquire(1)
        self.addCleanup(busy.release)
        m = self._queueing_manager(rec)
        job = self._queued_request(m)
        start = time.monotonic()
        m.shutdown()
        self.assertLess(time.monotonic() - start, 1)
        with self.assertRaises(EngineError):
            job.result(timeout=3)
        self.assertEqual((compute.snapshot()["waiting"], rec.loads, m.loaded), (0, 0, False))

    def test_unload_during_a_load_is_not_counted_as_a_handoff(self):
        rec, loading, go = Recorder(), threading.Event(), threading.Event()
        class Contended(FakeBackend):
            gpu_resident = True
            def load(self):
                loading.set()
                go.wait(5)
                super().load()
            def contended(self):
                return True
        m = EngineManager(lambda: Contended(rec), idle_unload_sec=0)
        self.addCleanup(m.shutdown)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            job = pool.submit(m.transcribe, None)
            self.assertTrue(loading.wait(3))
            self.assertEqual(m.request_unload(), "loading")
            go.set()
            self.assertTrue(job.result(timeout=3)["text"])
        self.assertEqual((rec.unloads, m.unload_count, m.status()["handoffCount"]), (1, 1, 0))

    def test_an_unload_request_only_cancels_a_load_that_really_queues(self):
        """Real order of events: the request arrives while torch is still being imported."""
        class Reached(Exception):
            pass
        def load():
            backend = Qwen3AsrBackend("test")
            backend.cancel_wait = threading.Event()
            def available():
                backend.cancel_wait.set()
                return True
            torch = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=available))
            with patch.dict(sys.modules, torch=torch), patch("ruyi_asr_shim.qwen_backend.build_probes", side_effect=Reached):
                backend.load()
        with self.assertRaises(Reached):
            load()   # nobody holds the card: go on, the engine unloads after this transcription
        with compute_lease("motion"), self.assertRaises(InterruptedError):
            load()
        self.assertEqual(compute.snapshot()["state"], "idle")

    def test_failed_load_releases_ticket(self):
        backend = Qwen3AsrBackend("test")
        def broken():
            backend._ticket = compute.Lease("asr").acquire(1)
            raise RuntimeError("model unavailable")
        with patch.object(backend, "_load", broken), self.assertRaises(RuntimeError):
            backend.load()
        self.assertEqual(compute.snapshot()["state"], "idle")

    def test_preflight_takes_the_smaller_reading_on_a_single_nvidia_card(self):
        """torch does not see what other programs hold on Windows; the driver's library does. Measured: 15019 against 10969 MiB."""
        class Library:
            def __init__(self, count=1, free=10969, failing=""):
                self.count, self.free, self.failing = count, free, failing

            def __getattr__(self, name):
                def call(*args):
                    if name == self.failing:
                        return 1
                    if name == "nvmlDeviceGetCount_v2":
                        args[0]._obj.value = self.count
                    if name == "nvmlDeviceGetMemoryInfo":
                        args[1]._obj.free, args[1]._obj.total = self.free << 20, 16303 << 20
                    return 0
                return call

        def torch(cuda="12.8", hip=None, probe=lambda: (15019 << 20, 16303 << 20)):
            return types.SimpleNamespace(cuda=types.SimpleNamespace(mem_get_info=probe), version=types.SimpleNamespace(cuda=cuda, hip=hip))

        loader = "WinDLL" if os.name == "nt" else "CDLL"

        def checked(library=None, made=None, release="10.0", opened=None):
            with patch.object(compute, "_card", None, create=True), patch.object(ctypes, loader, opened or (lambda path: library)), \
                    patch.object(platform, "release", lambda: release):
                return compute.preflight(made or torch(), 12000)

        seen = checked(Library())
        self.assertEqual((seen["freeMiB"], seen["totalMiB"], seen["fits"]), (10969, 16303, False))
        self.assertEqual(checked(Library(free=16000))["freeMiB"], 15019, "the smaller of both")
        for name, today in dict(two=Library(count=2), none=Library(count=0), init=Library(failing="nvmlInit_v2"),
                                read=Library(failing="nvmlDeviceGetMemoryInfo")).items():
            with self.subTest(name):
                self.assertEqual(checked(today)["freeMiB"], 15019)
        self.assertEqual(checked(opened=Mock(side_effect=OSError))["freeMiB"], 15019, "no library")
        for broken_driver in (OSError("access violation"), ctypes.ArgumentError("wrong type"), ValueError("anything")):   # it raises instead of returning a number
            library = Library()
            library.nvmlDeviceGetMemoryInfo = Mock(side_effect=broken_driver)
            seen = checked(library)
            self.assertEqual((seen["freeMiB"], seen["fits"]), (15019, True), "the reading of torch is not lost with that of the driver")
        self.assertEqual(checked(Library(), torch(cuda=None, hip="7.2"))["freeMiB"], 15019, "AMD")
        with patch.object(os, "name", "posix"), patch.object(ctypes, "CDLL", lambda path: Library(), create=True):
            with patch.object(compute, "_card", None), patch.object(platform, "release", lambda: "5.15.0-microsoft-standard-WSL2"):
                self.assertEqual(compute.preflight(torch(), 12000)["freeMiB"], 15019, "WSL")
            with patch.object(compute, "_card", None), patch.object(platform, "release", lambda: "6.8.0-generic"):
                self.assertEqual(compute.preflight(torch(), 12000)["freeMiB"], 10969, "Linux with the library")

        def broken():
            raise RuntimeError("no card")
        unknown = checked(Library(), torch(probe=broken))
        self.assertEqual((unknown["freeMiB"], unknown["fits"]), (None, None), "an unknown value is never reported as checked")

    def test_preflight_invalid_or_missing_capacity_is_not_success(self):
        class Fake:
            cuda = type("FakeCUDA", (), {"mem_get_info": lambda: (2500 << 20, 8000 << 20)})
        self.assertTrue(compute.preflight(Fake, 1900)["fits"])
        self.assertFalse(compute.preflight(Fake, 2100)["fits"])
        self.assertIsNone(compute.preflight(None, 1)["fits"])
        Fake.cuda.mem_get_info = lambda: (2, 1)
        self.assertIsNone(compute.preflight(Fake, 1)["fits"])


if __name__ == "__main__":
    unittest.main()
