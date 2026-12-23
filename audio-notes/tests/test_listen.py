"""切段和分句，不用真的模型。声音是带编号的：每个采样点的值说明它是第几个，丢没丢一看就知道。"""
import random
import unittest

import numpy as np

from .helpers import HERE  # noqa: F401 - 让 ruyi_audio_notes 可以导入
from ruyi_audio_notes.listen import CUE, LONGEST, PAD, STEP, Cutter, sentences
from ruyi_audio_notes.sound import RATE

LEAD, TAIL = 2 * 576 + 3200, 7200


class Talk:
    """和真的 VAD 一样迟钝：说了 0.2 秒才说「在说」，停了 0.45 秒才说「停了」。"""

    def __init__(self):
        self.on, self.count = False, 0

    def __call__(self, view):
        assert len(view) == 576
        loud = np.abs(view[-STEP:]).max() > .1
        self.count = self.count + 1 if loud != self.on else 0
        if self.count * STEP >= (TAIL if self.on else 3200):
            self.on, self.count = not self.on, 0
        return self.on


def cut(data, block=7000):
    cutter, out = Cutter(Talk(), 576, LEAD, TAIL), []
    for i in range(0, len(data), block):
        for piece in cutter.feed(data[i:i + block]):
            out.append((*piece, cutter.quiet_until))
        kept = sum(map(len, cutter.steps))
        assert kept <= LONGEST + 2 * RATE, kept
    out += [(*piece, cutter.quiet_until) for piece in cutter.close()]
    assert cutter.quiet_until == len(data)
    return out


class Cutting(unittest.TestCase):
    def check(self, data, out):
        """每个响的采样点都在某一段里，段和段不重叠，每段不超过 30 秒，交出来的声音就是原来那里的声音。"""
        covered, last = np.zeros(len(data), bool), 0
        for sound, at, start, end, until in out:
            self.assertTrue(last <= start <= end <= len(data) and at <= start and end == until, (at, start, end, until))
            self.assertLessEqual(len(sound), 30 * RATE)
            np.testing.assert_array_equal(sound, data[at:at + len(sound)].astype(np.float32) / 32768)
            covered[at:at + len(sound)] = True
            last = end
        self.assertFalse(np.any(~covered & (np.abs(data) > 5000)), "something that was said is missing")

    def speech(self, seconds, dice):
        x = np.asarray(dice.integers(6000, 12000, int(seconds * RATE)), np.int16)
        x[::2] *= -1
        return x

    def test_talk_without_a_pause_loses_nothing(self):
        dice = np.random.default_rng(1)
        for seconds in (24, 31, 61, 95, 400):
            for block in (512, 7000, 48000):
                data = np.concatenate([np.zeros(8000, np.int16), self.speech(seconds, dice), np.zeros(8000 if seconds != 61 else 0, np.int16)])
                out = cut(data, block)
                self.check(data, out)
                self.assertGreaterEqual(len(out), seconds // 25)
                self.assertTrue(all(a[3] == b[2] for a, b in zip(out, out[1:])), "one goes on exactly where the other ends")

    def test_the_cut_is_made_where_it_is_quietest(self):
        data = self.speech(40, np.random.default_rng(2))
        data[17 * RATE:17 * RATE + 4000] = 0   # 停了四分之一秒，不够算停顿
        out = cut(data)
        self.assertLess(abs(out[0][3] - (17 * RATE + 2000)), 500)

    def test_any_mixture_of_talk_and_pauses(self):
        for seed in range(12):
            r, dice = random.Random(seed), np.random.default_rng(seed)
            parts = []
            for _ in range(14):
                parts += [self.speech(r.choice([.3, 1, 4, 15, 27, 45]), dice), np.zeros(int(RATE * r.choice([.1, .3, .6, 1, 4])), np.int16)]
            data = np.concatenate(parts)
            self.check(data, cut(data, r.choice([400, 5000, 16000])))

    def test_starting_again_anywhere_it_said_it_was_done(self):
        dice = np.random.default_rng(3)
        data = np.concatenate([p for s in (3, 30, 2, 60, 5) for p in (self.speech(s, dice), np.zeros(RATE, np.int16))])
        for until in [x[4] for x in cut(data)]:
            rest = data[until:]
            self.check(rest, cut(rest) if len(rest) else [])


class Sentences(unittest.TestCase):
    def test_every_sentence_gets_its_time(self):
        rows = sentences(list("你好。今天开会？好！"), [.5, .7, 1, 2, 2.2, 2.4, 2.6, 3, 5, 5.2], 6)
        self.assertEqual([r[2] for r in rows], ["你好。", "今天开会？", "好！"])
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b, _ in rows], [(0, 1.3), (1.85, 3.3), (4.85, 6)])

    def test_numbers_and_english(self):
        words = ["It", " costs", " 3", ".", "5", " dollars", ".", " OK", "?"]
        self.assertEqual([r[2] for r in sentences(words, [i * .3 for i in range(9)], 3)], ["It costs 3.5 dollars.", "OK?"])

    def test_long_ones_are_divided_at_commas(self):
        tokens = list("一二三四五六七八九，" * 5 + "十。")
        rows = sentences(tokens, [i * .5 for i in range(len(tokens))], len(tokens) * .5)
        self.assertEqual("".join(r[2] for r in rows), "".join(tokens))
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(b - a <= CUE for a, b, _ in rows), rows)

    def test_whatever_the_model_says(self):
        self.assertEqual(sentences([], [], 3), [])
        self.assertEqual(sentences(["。"], [1.0], 3), [])
        self.assertEqual(sentences(list("你好。"), [], 3), [(0.0, 3, "你好。")], "no times: one line for the whole piece")
        for seed in range(300):
            r = random.Random(seed)
            tokens = [r.choice(["好", " ok", "。", "，", "?", ".", " ", "7"]) for _ in range(r.randrange(1, 40))]
            times = sorted(r.uniform(0, 25) for _ in tokens)
            rows = sentences(tokens, times, 25.2)
            said = "".join(t.strip() for t in tokens)
            self.assertEqual("".join(ch for x in rows for ch in x[2] if ch.isalnum()), "".join(ch for ch in said if ch.isalnum()))
            self.assertTrue(all(0 <= a <= b <= 25.2 for a, b, _ in rows))
            self.assertTrue(all(x[1] <= y[0] for x, y in zip(rows, rows[1:])), rows)


class Lengths(unittest.TestCase):
    def test_padding_is_shorter_than_the_pause(self):
        self.assertLess(PAD, TAIL)


if __name__ == "__main__":
    unittest.main()
