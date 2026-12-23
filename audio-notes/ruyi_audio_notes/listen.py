"""听出哪里有人说话，再把每一段变成文字。两件事都用 sherpa-onnx，在 CPU 上做。

    ears = Ears(语言)
    for 从, 到, 文字, 语言 in ears.feed(块): ...      # 单位是采样点，从这次开始听的地方算
    for ... in ears.close(): ...
    ears.quiet_until                                   # 到这里为止都处理完了，断电可以从这里接着听
"""
from __future__ import annotations

import os
from pathlib import Path

from .sound import RATE

WINDOW = 512
PAD = RATE // 5          # 每段两头各多听 0.2 秒，免得吃掉第一个字和最后一个字
LONGEST = 20             # 一直说个不停时，到这么多秒就在最近的小停顿处切开
KEEP = 60 * RATE
MODEL_ENV, VAD_NAME = "RUYI_AUDIO_NOTES_MODEL_DIR", "silero_vad.onnx"
LANGUAGES = ("auto", "zh", "en", "ja", "ko", "yue")


def threads() -> int:
    """最多四个线程，也给电脑留一半。"""
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def model_files() -> dict:
    folder = Path(os.environ.get(MODEL_ENV) or "")
    vad = Path(os.environ.get("RUYI_AUDIO_NOTES_VAD") or Path(__file__).with_name(VAD_NAME))
    files = {"model": folder / "model.int8.onnx", "tokens": folder / "tokens.txt", "vad": vad}
    gone = [str(p) for p in files.values() if not p.is_file() or not p.stat().st_size]
    if not str(folder) or gone:
        raise RuntimeError("缺少模型文件：%s。请用组件管理器重新安装这个组件。" % "、".join(gone))
    return {k: str(v) for k, v in files.items()}


class Ears:
    def __init__(self, language: str = "auto"):
        import numpy
        import sherpa_onnx
        self.np = np = numpy
        files = model_files()
        self.recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(model=files["model"], tokens=files["tokens"], num_threads=threads(), use_itn=True,
                                                                         language="" if language == "auto" else language)
        config = sherpa_onnx.VadModelConfig()
        config.sample_rate = RATE
        config.silero_vad.model = files["vad"]
        config.silero_vad.threshold = .3   # 缺省的 .5 会漏掉小声说的短句（实测 1000 段里漏一两段）；.3 一段没漏，噪声、嗡嗡声、敲键声和音乐也没有被当成说话
        config.silero_vad.min_silence_duration = .45
        config.silero_vad.min_speech_duration = .2
        config.silero_vad.max_speech_duration = LONGEST
        self.vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=KEEP // RATE)
        self.kept = np.zeros(0, np.float32)   # 最近的原声，补两头用
        self.kept_from = self.heard = self.last_end = self.quiet_until = 0
        self.rest = np.zeros(0, np.float32)

    def feed(self, block):
        np = self.np
        self.rest = np.concatenate([self.rest, np.asarray(block, np.float32) / 32768])
        whole = len(self.rest) // WINDOW * WINDOW
        for i in range(0, whole, WINDOW):
            window = self.rest[i:i + WINDOW]
            self.kept = np.concatenate([self.kept, window]) if len(self.kept) < KEEP else np.concatenate([self.kept[len(self.kept) - KEEP // 2:], window])
            self.heard += WINDOW
            self.kept_from = self.heard - len(self.kept)
            self.vad.accept_waveform(window)
            yield from self._ready()
            if not self.vad.is_speech_detected() and self.vad.empty():
                # 正在开口的那一瞬间还没被认出来，所以退两秒再说「到这里都处理完了」
                self.quiet_until = max(self.quiet_until, self.last_end, self.heard - 2 * RATE)
        self.rest = self.rest[whole:]

    def close(self):
        self.vad.flush()
        yield from self._ready()
        self.quiet_until = self.heard + len(self.rest)

    def _ready(self):
        while not self.vad.empty():
            front = self.vad.front
            start, end = front.start, front.start + len(front.samples)
            self.vad.pop()
            a, b = max(self.last_end, start - PAD, self.kept_from), min(self.heard, end + PAD)
            self.last_end = end
            stream = self.recognizer.create_stream()
            stream.accept_waveform(RATE, self.kept[a - self.kept_from:b - self.kept_from])
            self.recognizer.decode_stream(stream)
            text = str(stream.result.text or "").strip()
            self.quiet_until = end
            if any(ch.isalnum() for ch in text):   # 只剩标点，说明没有听到话
                yield start, end, text, str(getattr(stream.result, "lang", "") or "").strip("<|>")


def make(language: str):
    """测试可以换成假的：RUYI_AUDIO_NOTES_EARS=模块:类。"""
    if spec := os.environ.get("RUYI_AUDIO_NOTES_EARS"):
        import importlib
        module, _, name = spec.partition(":")
        return getattr(importlib.import_module(module), name)(language)
    return Ears(language)
