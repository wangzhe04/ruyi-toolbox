"""热词切词口径：modeling_unit / bpe_vocab 的探测、英文转大写、词内空格保留、真后端把参数交给 sherpa。

修前（如意 voice-lexicon 那一波查出来的）：SherpaBackend 不传 modeling_unit，sherpa 缺省 cjkchar，
中英双语模型的英文热词整词查不到 token、被静默丢掉；_clean_hotwords 还把「PULL REQUEST」删成「PULLREQUEST」。
真模型不进测试：sherpa_onnx 用一个假模块顶上，只看构造参数与 create_stream 收到的字符串。
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import types
import unittest

from ruyi_asr_stream.engine import SessionManager, SherpaBackend, _clean_hotwords, detect_modeling_unit, hotwords_for_model


def _model_dir(tokens: list[str], *, vocab: bool, bom: bool = False) -> str:
    d = tempfile.mkdtemp(prefix="ruyi-asr-stream-hot-")
    with open(os.path.join(d, "tokens.txt"), "w", encoding="utf-8-sig" if bom else "utf-8") as fh:
        for i, sym in enumerate(tokens):
            fh.write("%s %d\n" % (sym, i))
    for name in ("encoder-epoch-99-avg-1.int8.onnx", "decoder-epoch-99-avg-1.onnx", "joiner-epoch-99-avg-1.int8.onnx"):
        open(os.path.join(d, name), "wb").close()
    if vocab:
        with open(os.path.join(d, "bpe.vocab"), "w", encoding="utf-8") as fh:
            fh.write("▁DE\t-1.0\nBUG\t-2.0\n")
    return d


BILINGUAL = ["<blk>", "<sos/eos>", "<unk>", "如", "意", "▁DE", "BUG", "▁PULL", "▁RE", "QUEST"]


class _FakeRecognizer:
    def __init__(self, kwargs):
        self.kwargs = kwargs
        self.streams: list = []

    def create_stream(self, hotwords=None):
        self.streams.append(hotwords)
        return object()


def _fake_sherpa(reject_unit: bool = False):
    calls: list[dict] = []

    class OnlineRecognizer:
        @staticmethod
        def from_transducer(**kwargs):
            if reject_unit and "modeling_unit" in kwargs:
                raise TypeError("unexpected keyword argument 'modeling_unit'")
            calls.append(kwargs)
            return _FakeRecognizer(kwargs)

    return types.SimpleNamespace(OnlineRecognizer=OnlineRecognizer), calls


class DetectTest(unittest.TestCase):
    def test_bilingual_with_vocab(self):
        d = _model_dir(BILINGUAL, vocab=True)
        unit, vocab, upper = detect_modeling_unit(d, os.path.join(d, "tokens.txt"))
        self.assertEqual(unit, "cjkchar+bpe")
        self.assertEqual(vocab, os.path.join(d, "bpe.vocab"))
        self.assertTrue(upper)

    def test_bilingual_without_vocab_falls_back_to_cjkchar(self):
        d = _model_dir(BILINGUAL, vocab=False)
        self.assertEqual(detect_modeling_unit(d, os.path.join(d, "tokens.txt")), ("cjkchar", "", True))

    def test_pure_chinese(self):
        d = _model_dir(["<blk>", "如", "意", "工"], vocab=False)
        self.assertEqual(detect_modeling_unit(d, os.path.join(d, "tokens.txt")), ("cjkchar", "", False))

    def test_lowercase_english_bpe(self):
        d = _model_dir(["<blk>", "▁he", "llo"], vocab=True)
        unit, _, upper = detect_modeling_unit(d, os.path.join(d, "tokens.txt"))
        self.assertEqual((unit, upper), ("bpe", False))

    def test_tokens_with_bom(self):
        """修前：tokens.txt 带 BOM 时首行「\ufeff<blk>」不被认成特殊符号，blk 的小写字母让全大写词表判成了有小写。"""
        d = _model_dir(BILINGUAL, vocab=True, bom=True)
        self.assertEqual(detect_modeling_unit(d, os.path.join(d, "tokens.txt")), ("cjkchar+bpe", os.path.join(d, "bpe.vocab"), True))

    def test_missing_tokens_file_is_cjkchar(self):
        self.assertEqual(detect_modeling_unit("", "/nonexistent/tokens.txt"), ("cjkchar", "", False))


class ShapeTest(unittest.TestCase):
    def test_upper_only_ascii_letters(self):
        self.assertEqual(hotwords_for_model("debug\nRedis 集群\npull request", True), "DEBUG\nREDIS 集群\nPULL REQUEST")
        self.assertEqual(hotwords_for_model("debug", False), "debug")

    def test_clean_keeps_single_inner_space(self):
        self.assertEqual(_clean_hotwords(["pull   request", "\tgit  ", "如 意", "a\u0000b"]), ["pull request", "git", "如 意", "ab"])


    def test_clean_drops_empty_segments(self):
        """修前：单独成段的零宽字符被删光后留下空段，join 出双空格 —— 切出来的 token 对不上。"""
        self.assertEqual(_clean_hotwords(["PULL \u200b REQUEST", "\u200b 如意"]), ["PULL REQUEST", "如意"])

    def test_clean_filters_before_truncating(self):
        """修前：先截前 200 项再过滤，前面的空串／空白把后面的有效词挤掉了。"""
        self.assertEqual(_clean_hotwords([""] * 150 + ["  "] * 100 + ["如意"]), ["如意"])
        many = ["词%d" % i for i in range(300)]
        self.assertEqual(_clean_hotwords([""] * 10 + many), many[:200], "上限仍是 200 条有效词")

    def test_clean_dedups_after_fold(self):
        self.assertEqual(_clean_hotwords(["Bug", "BUG", "bug", "如意"], fold=str.upper), ["BUG", "如意"])
        self.assertEqual(_clean_hotwords(["Bug", "BUG", "bug"]), ["Bug", "BUG", "bug"], "不折叠的模型大小写是不同的词")


class SherpaBackendTest(unittest.TestCase):
    def setUp(self):
        self._saved = sys.modules.get("sherpa_onnx")

    def tearDown(self):
        if self._saved is None:
            sys.modules.pop("sherpa_onnx", None)
        else:
            sys.modules["sherpa_onnx"] = self._saved

    def test_beam_search_passes_unit_and_vocab_and_uppercases(self):
        fake, calls = _fake_sherpa()
        sys.modules["sherpa_onnx"] = fake
        d = _model_dir(BILINGUAL, vocab=True)
        b = SherpaBackend(d)
        self.assertEqual(calls[-1]["decoding_method"], "modified_beam_search")
        self.assertEqual(calls[-1]["modeling_unit"], "cjkchar+bpe")
        self.assertEqual(calls[-1]["bpe_vocab"], os.path.join(d, "bpe.vocab"))
        b.create_stream("如意\npull request\ndebug")
        self.assertEqual(b.recognizer.streams[-1], "如意\nPULL REQUEST\nDEBUG")
        b.create_stream("")
        self.assertIsNone(b.recognizer.streams[-1])   # 没热词 = 不带参数的 create_stream

    def test_vocab_in_a_folder_with_chinese_characters(self):
        """修前：账户名是中文时 sherpa 打不开 bpe.vocab，进程直接退出，组件装不上。"""
        seen = []

        class OnlineRecognizer:
            @staticmethod
            def from_transducer(**kwargs):
                seen.append((os.getcwd(), kwargs))
                if len(seen) == 2:
                    raise RuntimeError("broken model")
                return _FakeRecognizer(kwargs)

        sys.modules["sherpa_onnx"] = types.SimpleNamespace(OnlineRecognizer=OnlineRecognizer)
        plain = _model_dir(BILINGUAL, vocab=True)
        folder = os.path.join(plain, "张 三")
        os.mkdir(folder)
        for name in os.listdir(plain):
            if os.path.isfile(os.path.join(plain, name)):
                shutil.copyfile(os.path.join(plain, name), os.path.join(folder, name))
        before = os.getcwd()
        SherpaBackend(folder)
        where, kwargs = seen[0]
        self.assertEqual(kwargs["bpe_vocab"], "bpe.vocab")
        self.assertTrue(os.path.samefile(where, folder))
        self.assertTrue(all(os.path.isabs(kwargs[k]) for k in ("tokens", "encoder", "decoder", "joiner")))
        self.assertEqual(os.getcwd(), before)
        with self.assertRaises(RuntimeError):
            SherpaBackend(folder)
        self.assertEqual(os.getcwd(), before)   # 加载失败也要换回来
        SherpaBackend(plain)
        self.assertEqual((seen[2][0], seen[2][1]["bpe_vocab"]), (before, os.path.join(plain, "bpe.vocab")))

    def test_session_hotwords_deduped_after_uppercasing(self):
        """修前：去重在大小写折叠之前，全大写词表下 Bug/BUG/bug 变成三行 BUG。"""
        fake, _calls = _fake_sherpa()
        sys.modules["sherpa_onnx"] = fake
        b = SherpaBackend(_model_dir(BILINGUAL, vocab=True))
        SessionManager(b).open(["Bug", "BUG", "bug", "如意"])
        self.assertEqual(b.recognizer.streams[-1], "BUG\n如意")

    def test_words_the_model_cannot_encode_never_reach_sherpa(self):
        """修前：「#1」让开会话直接失败；其余编不出来的词被 sherpa 原文写进 stderr。"""
        fake, _calls = _fake_sherpa()
        sys.modules["sherpa_onnx"] = fake
        b = SherpaBackend(_model_dir(BILINGUAL + list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ["#1", "2"], vocab=True))
        with self.assertLogs("ruyi_asr_stream.engine", "INFO") as logs:
            SessionManager(b).open(["#1", "@tag", "debug :2.0", "GPT-5.2", "C++", "1234", "½", "😀", "龘", "如意", "bug/如", "A2", "如A", "如意2"])
        self.assertEqual(b.recognizer.streams[-1], "如意\nBUG/如\n如A\n如意2")
        self.assertIn("hotwords=4 skipped=10", logs.output[-1])
        self.assertNotIn("GPT", "".join(logs.output))
        SessionManager(b).open(["#1"])
        self.assertIsNone(b.recognizer.streams[-1])

    def test_without_bpe_an_english_word_must_be_in_the_table(self):
        fake, _calls = _fake_sherpa()
        sys.modules["sherpa_onnx"] = fake
        b = SherpaBackend(_model_dir(["如", "意", "OK"], vocab=False))
        self.assertEqual([w for w in ("如意", "OK", "如OK意", "NO", "如 意") if b.usable_hotword(w)], ["如意", "OK", "如OK意", "如 意"])

    def test_a_refusal_by_sherpa_still_opens_the_session(self):
        fake, _calls = _fake_sherpa()
        sys.modules["sherpa_onnx"] = fake
        b = SherpaBackend(_model_dir(BILINGUAL, vocab=True))
        real = b.recognizer.create_stream

        def picky(hotwords=None):
            if hotwords:
                raise ValueError("invalid stof argument " + hotwords)
            return real(hotwords)
        b.recognizer.create_stream = picky
        with self.assertLogs("ruyi_asr_stream.engine", "WARNING") as logs:
            SessionManager(b).open(["如意"])
        self.assertNotIn("如意", "".join(logs.output))

    def test_greedy_does_not_pass_unit_and_ignores_hotwords(self):
        fake, calls = _fake_sherpa()
        sys.modules["sherpa_onnx"] = fake
        b = SherpaBackend(_model_dir(BILINGUAL, vocab=True), decoding="greedy_search")
        self.assertNotIn("modeling_unit", calls[-1])
        b.create_stream("debug")
        self.assertIsNone(b.recognizer.streams[-1])

    def test_old_sherpa_without_unit_kwargs_still_starts(self):
        fake, calls = _fake_sherpa(reject_unit=True)
        sys.modules["sherpa_onnx"] = fake
        b = SherpaBackend(_model_dir(BILINGUAL, vocab=True))
        self.assertNotIn("modeling_unit", calls[-1])
        self.assertNotIn("bpe_vocab", calls[-1])
        self.assertEqual((b.modeling_unit, b.bpe_vocab), ("cjkchar", ""))


if __name__ == "__main__":
    unittest.main()
