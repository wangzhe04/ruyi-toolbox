"""HTTP compatibility and actual decoder-window math, without loading model weights."""

import hashlib
import unittest

from ruyi_asr_shim.qwen_backend import Qwen3AsrBackend
from ruyi_asr_shim.audio import decode_to_mono16k
from ruyi_asr_shim.hyperlink import receipt

from .helpers import make_wav
from .test_server import ServerFixture


class FixtureQwen(Qwen3AsrBackend):
    def __init__(self):
        super().__init__("Qwen/Qwen3-ASR-0.6B-hf")
        self.responses = iter(["  hello", "", "today", "下午🌞"])

    def load(self):
        self._model = self._processor = True
        self._window_sec = 7  # 5 seconds after margin

    def _transcribe_one(self, samples, language, prompt):
        return next(self.responses), "Chinese"

    def unload(self):
        pass


class TestHyperLink(unittest.TestCase):
    def test_bad_windows_do_not_split_unicode_or_discard_the_transcript(self):
        audio = make_wav(1)
        pcm = decode_to_mono16k(audio)
        for windows in ([(8000, 0, 1), (8000, 1, 3)], [None], [(16000, 0, 3, 44)],
                        [[16000.0, 0.0, 3]], {}, None, [(16001, 0, 3)]):
            with self.subTest(windows=windows):
                result = {"text": "中", "windows": windows}
                meta = receipt(audio, pcm, result)
                self.assertEqual(meta["timeline"]["precision"], "unavailable")
                self.assertEqual(meta["checks"][0]["status"], "not_checked")
                self.assertEqual(result["text"], "中")

    def test_explicit_header_required_and_legacy_shape_unchanged(self):
        with ServerFixture() as server:
            for headers in ({}, {"X-Ruyi-HyperLink": "2"}, {"X-Ruyi-HyperLink": "1, 1"}):
                status, _, body = server.transcribe(headers=headers)
                self.assertEqual(status, 200)
                self.assertEqual(body, {"text": "你好世界", "language": "Chinese"})
            status, _, body = server.transcribe(headers={"X-Ruyi-HyperLink": "1"})
            self.assertEqual(status, 200)
            self.assertEqual(body["rlink"]["timeline"], {
                "unit": "ms", "precision": "unavailable", "durationMs": 300, "segments": [],
            })

    def test_real_decoder_boundaries_include_empty_windows_and_utf8_ranges(self):
        audio = make_wav(15.243)
        with ServerFixture(factory=FixtureQwen) as server:
            status, _, body = server.transcribe(
                headers={"X-Ruyi-HyperLink": "1"}, audio=audio, fields={"response_format": "verbose_json"})
        self.assertEqual(status, 200)
        self.assertEqual(body["text"], "hello today下午🌞")
        self.assertEqual(body["segments"], [])  # no word aligner
        text = body["text"].encode("utf-8")
        receipt = body["rlink"]
        self.assertEqual(receipt["schema"], "ruyi.hyperlink.v1")
        self.assertEqual(receipt["profile"], "asr")
        self.assertEqual(receipt["resolvedModel"], "qwen3-asr-0.6b")
        self.assertEqual(receipt["sources"][0]["sha256"], hashlib.sha256(audio).hexdigest())
        self.assertEqual(receipt["artifacts"][0]["sha256"], hashlib.sha256(text).hexdigest())
        self.assertEqual(receipt["artifacts"][0]["bytes"], len(text))
        timeline = receipt["timeline"]
        self.assertEqual(timeline["precision"], "chunk")
        self.assertEqual(timeline["durationMs"], 15243)
        marks = [(s["startMs"], s["endMs"]) for s in timeline["segments"]]
        self.assertEqual([marks[0][0], marks[-1][1]], [0, 15243])
        self.assertEqual([end for _start, end in marks[:-1]], [start for start, _end in marks[1:]])
        self.assertTrue(all(0 < end - start <= 5000 for start, end in marks), marks)
        self.assertEqual([text[s["startByte"]:s["endByte"]].decode() for s in timeline["segments"]],
                         ["hello", "", "today", "下午🌞"])

    def test_rounded_sub_millisecond_tail_is_not_fabricated(self):
        audio = make_wav(5.00025)
        pcm = decode_to_mono16k(audio)
        timeline = receipt(audio, pcm, {"text": "", "windows": [(80000, 0, 0), (len(pcm.samples) - 80000, 0, 0)]})["timeline"]
        self.assertEqual((timeline["precision"], timeline["segments"]), ("unavailable", []))

    def test_a_recording_just_over_the_window_has_no_tiny_tail(self):
        with ServerFixture(factory=FixtureQwen) as server:
            _status, _, body = server.transcribe(headers={"X-Ruyi-HyperLink": "1"}, audio=make_wav(5.00025))
        self.assertEqual(body["rlink"]["timeline"]["precision"], "chunk")
        self.assertEqual(len(body["rlink"]["timeline"]["segments"]), 2)
