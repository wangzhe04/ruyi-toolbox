"""听出哪里有人说话，再把每一段变成文字。两件事都用 sherpa-onnx，在 CPU 上做。

    ears = Ears(语言)
    for 这一段的句子 in ears.feed(块): ...              # [(从, 到, 文字, 语言), …]，单位是采样点，从这次开始听的地方算
    for ... in ears.close(): ...
    ears.quiet_until                                   # 到这里为止都处理完了，断电可以从这里接着听
"""
from __future__ import annotations

from collections import deque
import os
from pathlib import Path

from .sound import RATE, SoundError

STEP = 512               # 每 32 毫秒判断一次有没有人在说话
PAD = RATE // 5          # 每段两头各多听 0.2 秒，免得吃掉第一个字和最后一个字
LONGEST = 25 * RATE      # 一直说个不停时，到这么长就切一刀。模型一次最多听 30 秒
EARLIEST = 10 * RATE     # 那一刀切在 10 到 25 秒之间声音最小的地方
CUE = 12.0               # 一句话超过这么多秒，就在逗号处再分开，字幕才看得过来
ENDS, COMMAS = "。！？!?", "，、；：,;:"
MODEL_ENV, VAD_NAME = "RUYI_AUDIO_NOTES_MODEL_DIR", "silero_vad.onnx"
LANGUAGES = ("auto", "zh", "en", "ja", "ko", "yue")


def threads() -> int:
    """最多四个线程，也给电脑留一半。"""
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def model_files() -> dict:
    folder = Path(os.environ.get(MODEL_ENV) or "")
    vad = Path(os.environ.get("RUYI_AUDIO_NOTES_VAD") or Path(__file__).with_name(VAD_NAME))
    files = {"model": folder / "model.int8.onnx", "tokens": folder / "tokens.txt", "vad": vad}
    gone = [p.name for p in files.values() if not p.is_file() or not p.stat().st_size]
    if gone:
        raise SoundError("model", "缺少模型文件：%s。请用组件管理器重新安装这个组件。" % "、".join(gone))
    return {k: str(v) for k, v in files.items()}


class Cutter:
    """把连续的声音切成一段一段的话。talking(576 个采样点) 说这一刻有没有人在说话。

    每一段回 (要听的声音, 它从哪里开始, 说话从哪里开始, 到哪里结束)。声音一直留到它所在的那一段切好为止，所以不会丢。"""

    def __init__(self, talking, window: int, lead: int, tail: int):
        import numpy
        self.np, self.talking, self.window = numpy, talking, window
        self.lead, self.tail = lead, tail   # 说了 lead 这么久才认得出来；停了 tail 这么久才算停
        self.rest = numpy.zeros(0, numpy.float32)
        self.before = numpy.zeros(window - STEP, numpy.float32)   # 判断时要带上前面一小截
        self.steps, self.first = deque(), 0   # 留着的声音，和它从哪里开始
        self.heard = self.last_end = self.quiet_until = 0
        self.start = None

    def feed(self, block):
        np = self.np
        self.rest = np.concatenate([self.rest, np.asarray(block, np.float32) / 32768])
        whole = len(self.rest) // STEP * STEP
        ready, self.rest = self.rest[:whole], self.rest[whole:]
        for i in range(0, whole, STEP):
            yield from self._step(ready[i:i + STEP])

    def _step(self, step):
        view = self.np.concatenate([self.before, step])
        self.before = view[STEP:]
        self.steps.append(step)
        self.heard += STEP
        if self.talking(view):
            if self.start is None:
                self.start = max(self.last_end, self.heard - self.lead)
            if self.heard - self.start >= LONGEST:
                cut = self._quietest(self.start + EARLIEST, self.heard)
                yield self._piece(cut, 0)
                self.start = cut
        elif self.start is not None:
            yield self._piece(max(self.start, self.heard - self.tail), PAD)
            self.start = None
        if self.start is None:   # 正在开口的那一瞬间还没被认出来，所以退两秒再说「到这里都处理完了」
            self.quiet_until = max(self.quiet_until, self.last_end, self.heard - 2 * RATE)
        keep = (self.heard - self.lead if self.start is None else self.start) - PAD - STEP
        while self.first + STEP <= keep:
            self.steps.popleft()
            self.first += STEP

    def close(self):
        if len(self.rest):
            self.steps.append(self.rest)
            self.heard += len(self.rest)
        if self.start is not None:
            yield self._piece(self.heard, 0)
            self.start = None
        self.quiet_until = self.heard

    def _piece(self, end: int, after: int):
        a, b = max(self.last_end, self.start - PAD, self.first), min(self.heard, end + after)
        sound = self.np.concatenate(list(self.steps))[a - self.first:b - self.first]
        self.last_end = self.quiet_until = end
        return sound, a, self.start, end

    def _quietest(self, low: int, high: int) -> int:
        """最安静的 0.2 秒的正中间。"""
        np = self.np
        x = np.concatenate(list(self.steps))[low - self.first:high - self.first]
        hop = RATE // 100
        power = np.add.reduceat(x * x, np.arange(0, len(x) - hop + 1, hop))
        power = np.convolve(power, np.ones(20), "valid")
        return low + (int(np.argmin(power)) + 10) * hop


def sentences(tokens: list, times: list, length: float) -> list[tuple[float, float, str]]:
    """把一段话按标点分成句子，回 [(从第几秒, 到第几秒, 文字)]。times 是模型给每个字的大致时间。"""
    whole = "".join(tokens).strip()
    if len(tokens) != len(times) or not tokens:
        return [(0.0, length, whole)] if whole else []
    groups, start = [], 0
    for i, token in enumerate(tokens):
        after = tokens[i + 1] if i + 1 < len(tokens) else " "
        if token.strip()[-1:] and (token.strip()[-1] in ENDS or token.strip()[-1] == "." and after[:1] == " "):
            groups.append((start, i + 1))
            start = i + 1
    groups.append((start, len(tokens)))
    queue, rows = [g for g in groups if g[0] < g[1]], []
    while queue:
        a, b = queue.pop(0)
        until = times[b] if b < len(tokens) else length
        stops = [i + 1 for i in range(a, b - 1) if tokens[i].strip() in COMMAS and tokens[i].strip()] if until - times[a] > CUE else []
        if stops:   # 太长：在最靠近正中的逗号处分开，两半再各看一遍
            middle = min(stops, key=lambda i: abs(times[i] - (times[a] + until) / 2))
            queue[:0] = [(a, middle), (middle, b)]
            continue
        text = "".join(tokens[a:b]).strip()
        if any(ch.isalnum() for ch in text):
            rows.append([times[a], min(until, times[b - 1] + .3), text])
        elif rows:   # 单独的标点归前一句
            rows[-1][2] += text
    out, last = [], 0.0
    for i, (a, b, text) in enumerate(rows):
        a = max(last, a - .15) if i else 0.0
        last = length if i == len(rows) - 1 else min(length, max(a, b))
        out.append((min(a, last), last, text))
    return out


class Ears:
    def __init__(self, language: str = "auto"):
        import sherpa_onnx
        files = model_files()
        self.recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(model=files["model"], tokens=files["tokens"], num_threads=threads(), use_itn=True,
                                                                         language="" if language == "auto" else language)
        config = sherpa_onnx.VadModelConfig()
        config.sample_rate = RATE
        config.silero_vad.model = files["vad"]
        config.silero_vad.threshold = .3   # 缺省的 .5 会漏掉小声说的短句（实测 967 段里漏了 2 段）；.3 时噪声、嗡嗡声、敲键声和音乐也没有被当成说话
        config.silero_vad.min_silence_duration = .45
        config.silero_vad.min_speech_duration = .2
        self.vad = sherpa_onnx.VadModel.create(config)
        window = self.vad.window_size()
        self.cutter = Cutter(self.vad.is_speech, window, 2 * window + self.vad.min_speech_duration_samples(), self.vad.min_silence_duration_samples())

    quiet_until = property(lambda self: self.cutter.quiet_until)

    def feed(self, block):
        yield from self._write(self.cutter.feed(block))

    def close(self):
        yield from self._write(self.cutter.close())

    def _write(self, pieces):
        for sound, at, start, end in pieces:
            stream = self.recognizer.create_stream()
            stream.accept_waveform(RATE, sound)
            self.recognizer.decode_stream(stream)
            result = stream.result
            language = str(getattr(result, "lang", "") or "").strip("<|>")
            rows = []
            for a, b, text in sentences(list(result.tokens), list(result.timestamps), len(sound) / RATE):   # 两头多听的那一点不算进时间里
                a = min(end, max(start, at + int(a * RATE)))
                rows.append((a, max(a, min(end, at + int(b * RATE))), text, language))
            if rows:
                rows[0] = (start, *rows[0][1:])
                yield rows


def make(language: str):
    """测试可以换成假的：RUYI_AUDIO_NOTES_EARS=模块:类。"""
    if spec := os.environ.get("RUYI_AUDIO_NOTES_EARS"):
        import importlib
        module, _, name = spec.partition(":")
        return getattr(importlib.import_module(module), name)(language)
    return Ears(language)
