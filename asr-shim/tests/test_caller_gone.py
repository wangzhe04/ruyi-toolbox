"""长录音算到一半，问的人已经不等了：停下来，别让后面的一句话陪着等。"""

import http.client
import threading
import time
import unittest

from ruyi_asr_shim.audio import decode_to_mono16k
from ruyi_asr_shim.engine import CallerGone, EngineError, EngineManager
from ruyi_asr_shim.qwen_backend import Qwen3AsrBackend, _split

from .helpers import build_multipart, make_wav
from .test_server import ServerFixture


class Windows(Qwen3AsrBackend):
    """真后端的切段和循环，假的模型：一段算 seconds 秒。"""
    seconds, done, loads = 0.0, 0, 0
    on_window = None

    def __init__(self):
        super().__init__("Qwen/Qwen3-ASR-0.6B-hf")

    def load(self):
        type(self).loads += 1
        self._model = self._processor = True
        self._window_sec = 7   # 去掉余量是 5 秒

    def _transcribe_one(self, samples, language, prompt):
        time.sleep(self.seconds)
        type(self).done += 1
        if self.on_window:
            type(self).on_window(type(self).done)
        return "段", "Chinese"

    def unload(self):
        pass


def whole(audio):
    """这段录音整段转完是多少个「段」。"""
    return "段" * len(_split(audio.samples, 5 * audio.sample_rate))


def fresh(**more):
    return type("Fresh", (Windows,), {"done": 0, "loads": 0, **more})


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.pcm = decode_to_mono16k(make_wav(50))   # 十来段
        self.text = whole(self.pcm)
        self.assertGreaterEqual(len(self.text), 10)

    def test_it_stops_between_two_windows_and_works_on(self):
        kind = fresh()
        manager = EngineManager(kind, idle_unload_sec=0)
        with self.assertRaises(CallerGone):
            manager.transcribe(self.pcm, gone=lambda: kind.done >= 3)
        self.assertEqual(kind.done, 3)
        self.assertEqual(manager.transcribe(self.pcm, gone=lambda: False)["text"], self.text)
        self.assertEqual((kind.done, kind.loads), (3 + len(self.text), 1), "the model stays loaded")
        self.assertEqual(manager.transcribe(self.pcm)["text"], self.text)   # 没有人问的老用法照旧

    def test_nobody_loads_a_model_for_a_caller_who_left_while_waiting(self):
        kind = fresh()
        with self.assertRaises(CallerGone):
            EngineManager(kind, idle_unload_sec=0).transcribe(self.pcm, gone=lambda: True)
        self.assertEqual((kind.loads, kind.done), (0, 0))

    def test_closing_stops_it_but_a_wish_to_unload_does_not(self):
        manager = None
        kind = fresh(on_window=staticmethod(lambda n: n == 2 and threading.Thread(target=manager.request_unload).start()))
        manager = EngineManager(kind, idle_unload_sec=0)
        self.assertEqual(manager.transcribe(self.pcm)["text"], self.text, "somebody still waits for this text")
        kind = fresh(seconds=0.05, on_window=staticmethod(lambda n: n == 2 and threading.Thread(target=other.shutdown).start()))
        other = EngineManager(kind, idle_unload_sec=0)
        with self.assertRaises(EngineError):
            other.transcribe(self.pcm)
        self.assertLess(kind.done, len(self.text))


class TestServer(unittest.TestCase):
    def test_the_next_sentence_does_not_wait_for_a_recording_nobody_wants(self):
        kind = fresh(seconds=0.3)
        ctype, body = build_multipart({"model": "m"}, [("file", "a.wav", "audio/wav", make_wav(300))])   # 六十段，要算 18 秒
        with ServerFixture(factory=kind) as server:
            first = http.client.HTTPConnection("127.0.0.1", server.port, timeout=15)
            first.request("POST", "/v1/audio/transcriptions", body=body, headers={"Content-Type": ctype})
            end = time.monotonic() + 10
            while kind.done < 2 and time.monotonic() < end:
                time.sleep(.02)
            first.close()
            began = time.monotonic()
            status, _headers, answer = server.transcribe(audio=make_wav(1))
            self.assertEqual((status, answer["text"]), (200, "段"))
            self.assertLess(time.monotonic() - began, 6)
            self.assertLess(kind.done, 20)

    def test_a_caller_who_waits_gets_the_whole_text(self):
        kind = fresh(seconds=0.02)
        with ServerFixture(factory=kind) as server:
            self.assertEqual(server.transcribe(audio=make_wav(60))[2]["text"], whole(decode_to_mono16k(make_wav(60))))


if __name__ == "__main__":
    unittest.main()
