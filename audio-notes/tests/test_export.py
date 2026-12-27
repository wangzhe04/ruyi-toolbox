import json
import random
import unittest

from .helpers import HERE  # noqa: F401 - 让 ruyi_audio_notes 可以导入
from ruyi_audio_notes.export import PART_MAX, PART_MIN, SPANS, clock, documents, spans, split, srt, vtt, wrap


def talk(minutes, seed=1, gap=(300, 2500), say=(800, 15000)):
    dice, rows, at = random.Random(seed), [], 0
    while at < minutes * 60000:
        end = at + dice.randint(*say)
        rows.append({"startMs": at, "endMs": end, "text": "第%d句。" % len(rows), "language": "zh"})
        at = end + dice.randint(*gap)
    return rows, rows[-1]["endMs"]


class Parts(unittest.TestCase):
    def test_every_sentence_lands_in_exactly_one_part_of_15_to_20_minutes(self):
        for minutes in (1, 14, 19.9, 20.1, 31, 47, 61, 119):
            for seed in range(5):
                rows, length = talk(minutes, seed)
                parts = split(rows, length)
                self.assertEqual([r for _a, _b, mine in parts for r in mine], rows)
                self.assertEqual((parts[0][0], parts[-1][1]), (0, length))
                self.assertTrue(all(a[1] == b[0] for a, b in zip(parts, parts[1:])))
                self.assertTrue(all(PART_MIN <= b - a <= PART_MAX for a, b, _ in parts[:-1]))
                self.assertLessEqual(parts[-1][1] - parts[-1][0], PART_MAX)
                for a, b, mine in parts:
                    self.assertTrue(all(a <= r["startMs"] and r["endMs"] <= b for r in mine), "a cut goes through a sentence")

    def test_silence_before_first_remaining_sentence(self):
        for rows in ([{"startMs": 1198000, "endMs": 1203000}],
                     [{"startMs": 100, "endMs": 900000}, {"startMs": 2098000, "endMs": 2103000}]):
            parts = split(rows, rows[-1]["endMs"] + 57000)
            self.assertEqual([row for _, _, mine in parts for row in mine], rows)
            self.assertTrue(all(a <= row["startMs"] < row["endMs"] <= b for a, b, mine in parts for row in mine))

    def test_long_last_sentence_does_not_create_an_empty_tail(self):
        rows = [{"startMs": 1, "endMs": PART_MAX + 1000}]
        self.assertEqual(split(rows, PART_MAX + 1000), [(0, PART_MAX + 1000, rows)])

    def test_the_longest_pause_is_chosen(self):
        rows = [{"startMs": m * 60000, "endMs": m * 60000 + 50000, "text": "x"} for m in range(40) if m != 17]
        self.assertEqual(split(rows, 40 * 60000)[0][1], (16 * 60000 + 50000 + 18 * 60000) // 2)

    def test_talk_without_a_pause_and_silence_without_talk(self):
        rows = [{"startMs": i * 20000, "endMs": i * 20000 + 20000, "text": "x"} for i in range(180)]
        parts = split(rows, 3600000)
        self.assertEqual(sum(len(p[2]) for p in parts), 180)
        self.assertTrue(all(b % 20000 == 0 for _a, b, _ in parts))
        self.assertEqual(sum(b - a for a, b, _ in split([], 3600000)), 3600000)

    def test_timeline_limit(self):
        rows, _ = talk(120, gap=(300, 900), say=(300, 3000))
        out = spans(rows)
        self.assertGreater(len(rows), SPANS)
        self.assertEqual((len(out), out[0]["startMs"], out[-1]["endMs"]), (SPANS, 0, rows[-1]["endMs"]))
        self.assertTrue(all(a["endMs"] <= b["startMs"] for a, b in zip(out, out[1:])))


class Texts(unittest.TestCase):
    rows = [{"startMs": 0, "endMs": 1500, "text": "你好，<b>世界</b> & 大家。", "language": "zh"}, {"startMs": 3723004, "endMs": 3725000, "text": "OK", "language": "en"}]

    def test_subtitles(self):
        self.assertEqual(clock(3723004, ","), "01:02:03,004")
        self.assertIn("2\n01:02:03,004 --> 01:02:05,000\nOK\n", srt(self.rows))
        text = vtt(self.rows)
        self.assertTrue(text.startswith("WEBVTT\n\n00:00:00.000 --> 00:00:01.500\n"))
        self.assertIn("&lt;b&gt;世界&lt;/b&gt; &amp;", text)

    def test_wrapping_keeps_words_and_loses_nothing(self):
        for text in ("今天我们讨论的是下一个季度的安排，请大家先看一下桌上的材料，然后逐条提出意见。", "Please remind me to review the pull request before the meeting at three o'clock.", "我们用 Kubernetes 部署 pull request 之后再开会讨论一下具体的上线时间和回滚办法"):
            lines = wrap(text).split("\n")
            self.assertGreater(len(lines), 1)
            self.assertEqual("".join(lines).replace(" ", ""), text.replace(" ", ""))
            self.assertTrue(all(sum(1 if c.isascii() else 2 for c in x) <= 50 for x in lines), lines)
            self.assertFalse(any(x[0] in "，。" for x in lines))
            for word in ("Kubernetes", "o'clock."):
                self.assertEqual(word in text, any(word in x for x in lines))

    def test_files_and_what_they_promise(self):
        docs = documents(self.rows, 3725000, {"model": "m"})
        names = [d["file"] for d in docs]
        self.assertEqual(names[:4], ["transcript.txt", "transcript.json", "transcript.srt", "transcript.vtt"])
        self.assertEqual([d["role"] for d in docs].count("master"), 1)
        self.assertLessEqual(len(documents(*talk(125), {})), 128)
        value = json.loads(docs[1]["data"])
        self.assertEqual((value["timing"], len(value["notes"])), ("segment", 3))
        self.assertEqual(documents(self.rows, 3725000, {"model": "m"}), docs, "the same bytes every time")
        empty = documents([], 5000, {})
        self.assertEqual([d["file"] for d in empty], ["transcript.txt", "transcript.json", "transcript.vtt"], "no empty files")
        self.assertIn("没有听到人声", empty[0]["data"].decode())


if __name__ == "__main__":
    unittest.main()
