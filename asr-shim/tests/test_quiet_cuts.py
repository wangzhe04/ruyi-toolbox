"""长录音切在安静的地方：切在句子中间，模型会多加一个句号，有时丢字。"""

import unittest

import numpy as np

from ruyi_asr_shim.audio import TARGET_SR as SR, AudioBuffer
from ruyi_asr_shim.hyperlink import MAX_WINDOWS, _timeline
from ruyi_asr_shim.qwen_backend import Qwen3AsrBackend, _split

LONGEST = 28 * SR


def talk(seconds, quiet=0.0):
    """有人说话：大小一直在变的声音。quiet 是停顿时底噪有多大。"""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    return ((0.12 + 0.08 * np.sin(2 * np.pi * 3 * t)) * np.sin(2 * np.pi * 440 * t)).astype(np.float32) + quiet * np.random.default_rng(1).standard_normal(n).astype(np.float32)


def record(*parts, noise=0.0, seed=2):
    """正数是说话，负数是停顿，单位是秒。回 (声音, 每个停顿从哪里到哪里)。"""
    out, pauses, at = [], [], 0
    for i, seconds in enumerate(parts):
        n = int(abs(seconds) * SR)
        out.append(talk(abs(seconds))[:n] if seconds > 0 else np.zeros(n, np.float32))
        if seconds < 0:
            pauses.append((at, at + n))
        at += n
    x = np.concatenate(out)
    return x + noise * np.random.default_rng(seed).standard_normal(len(x)).astype(np.float32), pauses


def cuts(pieces):
    return np.cumsum([len(p) for p in pieces])[:-1]


class TestQuietCuts(unittest.TestCase):
    def whole(self, x, pieces, longest=LONGEST):
        """首尾相接，一个采样点都不多不少；没有太长的，也没有太短的。"""
        self.assertTrue(np.array_equal(np.concatenate(pieces), x, equal_nan=True))
        self.assertLessEqual(max(map(len, pieces)), longest)
        if len(pieces) > 1:
            self.assertGreaterEqual(min(map(len, pieces[:-1])), longest * 5 // 14)
            self.assertGreaterEqual(len(pieces[-1]), longest * 5 // 28)

    def test_every_cut_lies_in_a_pause(self):
        for noise in (0.0, 0.01, 0.03, 0.08):   # 说话的声音平均约 0.09：最后一档的底噪和说话差不多响
            with self.subTest(noise=noise):
                x, pauses = record(*[6.3, -0.4, 4.1, -0.3, 8.7, -0.6] * 8, noise=noise)
                pieces = _split(x, LONGEST)
                self.whole(x, pieces)
                self.assertGreater(len(pieces), 5)
                for cut in cuts(pieces):
                    self.assertTrue(any(a + SR // 20 <= cut <= b - SR // 20 for a, b in pauses), cut / SR)

    def test_the_longest_pause_is_taken_and_the_last_of_several_long_ones(self):
        """长的停顿多半是一句话说完了，短的是逗号。都够长就取最后一处：段数少，模型每次听到的前后文也长。"""
        for parts, where in (((12, -0.25, 3, -0.6, 4, -0.25, 20), 15.55), ((12, -0.7, 6, -0.7, 5, -0.7, 20), 24.75), ((11, -1.5, 6, -0.7, 5, -0.3, 20), 18.85)):
            with self.subTest(parts=parts):
                x, _pauses = record(*parts)
                self.assertAlmostEqual(cuts(_split(x, LONGEST))[0] / SR, where, delta=0.06)
                for seed in range(6):   # 底噪有起伏，挑到哪一处长的都行，但不能是短的
                    x, pauses = record(*parts, noise=0.02, seed=seed)
                    cut = cuts(_split(x, LONGEST))[0]
                    self.assertTrue(any(a < cut < b for a, b in pauses if b - a > 0.5 * SR), cut / SR)

    def test_a_soft_recording_is_cut_like_a_loud_one(self):
        x, _pauses = record(*[6.3, -0.4, 4.1, -0.3, 8.7, -0.6] * 8)
        want = cuts(_split(x, LONGEST)).tolist()
        for scale in (0.1, 0.01, 0.001):
            self.assertEqual(cuts(_split(x * np.float32(scale), LONGEST)).tolist(), want, scale)
        soft = x * np.float32(0.01)
        soft[3 * SR::int(20.4 * SR)] = 1   # 说话中间不时「啪」的一声：不能让它决定什么算安静
        self.assertEqual(cuts(_split(soft, LONGEST)).tolist(), want)

    def test_somebody_far_away_is_not_a_pause(self):
        """第二个人离话筒远，只有十分之一响。"""
        for far in (0.1, 0.05):
            with self.subTest(far=far):
                x, pauses = record(*[9.0, -0.4, 7.0, -0.4] * 8)
                for (_a, start), (end, _b) in list(zip(pauses, pauses[1:]))[::2]:
                    x[start:end] *= far
                pieces = _split(x, LONGEST)
                self.whole(x, pieces)
                for cut in cuts(pieces):
                    self.assertTrue(any(a + SR // 20 <= cut <= b - SR // 20 for a, b in pauses), cut / SR)

    def test_noise_does_not_break_a_long_pause_into_short_ones(self):
        x, pauses = record(*[6.3, -0.4, 4.1, -0.3, 8.7, -0.6] * 8, noise=0.03)
        long = [p for p in pauses if p[1] - p[0] > 0.5 * SR]
        found = [any(a < cut < b for a, b in long) for cut in cuts(_split(x, LONGEST))]
        self.assertEqual(found, [True] * len(found))

    def test_a_long_silence_leaves_half_a_second_before_the_next_word(self):
        x, _pauses = record(14, -8, 20)
        self.assertAlmostEqual(cuts(_split(x, LONGEST))[0] / SR, 22 - 0.6, delta=0.05)

    def test_a_pause_that_is_really_quiet_wins_over_a_soft_word(self):
        x, _pauses = record(13, -0.4, 30)
        x[int(22 * SR):int(22.6 * SR)] *= 0.2
        self.assertAlmostEqual(cuts(_split(x, LONGEST))[0] / SR, 13.2, delta=0.05)

    def test_nothing_is_cut_that_fits(self):
        for seconds in (0, 0.3, 27.9, 28):
            x = talk(seconds)
            pieces = _split(x, LONGEST)
            self.assertEqual(len(pieces), 1)
            self.assertIs(pieces[0], x, "the sentence of the microphone goes to the model as it is")

    def test_sound_without_any_pause_and_broken_samples(self):
        for name, x in (("a word without end", talk(100)), ("the same loudness all the time", np.full(100 * SR, 0.1, np.float32)), ("silence", np.zeros(100 * SR, np.float32)),
                        ("not a number", np.where(np.arange(100 * SR) % 7, talk(100), np.nan).astype(np.float32)), ("without end", np.where(np.arange(100 * SR) % 1600, talk(100), np.inf).astype(np.float32)), ("far too loud", talk(100) * np.float32(1e20)), ("just too long", talk(28.001)), ("a bit more", talk(33.1))):
            with self.subTest(name):
                self.whole(x, _split(x, LONGEST))

    def test_a_very_long_recording_still_has_time_marks(self):
        """回执最多 128 段。这里一段最长 5 秒，十五分钟就有两百来段。"""
        class Backend(Qwen3AsrBackend):
            heard = 0

            def _transcribe_one(self, samples, language, prompt):
                Backend.heard += 1
                return ("word%d" % Backend.heard, "English")
        backend = Backend("Qwen/Qwen3-ASR-0.6B-hf")
        backend._model = backend._processor = True
        backend._window_sec = 7
        for minutes, joined in ((2, False), (15, True)):
            Backend.heard = 0
            x, _pauses = record(*[2.1, -0.3] * int(minutes * 60 / 2.4))
            result = backend.transcribe(AudioBuffer(x, SR), None, None)
            self.assertEqual(result["text"], " ".join("word%d" % (i + 1) for i in range(Backend.heard)))
            self.assertEqual(Backend.heard > MAX_WINDOWS, joined)
            self.assertEqual(len(result["windows"]) == Backend.heard, not joined)
            timeline = _timeline(AudioBuffer(x, SR), result["windows"], result["text"].encode())
            self.assertEqual(timeline["precision"], "chunk")
            self.assertLessEqual(len(timeline["segments"]), MAX_WINDOWS)
            self.assertEqual(timeline["segments"][-1]["endMs"], timeline["durationMs"])


if __name__ == "__main__":
    unittest.main()
