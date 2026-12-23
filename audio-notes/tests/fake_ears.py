"""冒充语音模型：一段纯音就是一句话，文字由音高决定，时间由响度决定。同样的声音总是得到同样的结果，好核对断电重做。"""
import os
import time

import numpy as np

W, QUIET = 512, 14


class Ears:
    def __init__(self, language="auto"):
        self.language, self.rest, self.at = language, np.zeros(0, np.float32), 0
        self.speech, self.start, self.silent = [], None, 0
        self.quiet_until = 0
        time.sleep(float(os.environ.get("FAKE_LOAD_SEC") or 0))

    def feed(self, block):
        self.rest = np.concatenate([self.rest, np.asarray(block, np.float32)])
        while len(self.rest) >= W:
            window, self.rest = self.rest[:W], self.rest[W:]
            loud = np.abs(window).max() > 500
            if loud and self.start is None:
                self.start, self.speech = self.at, []
            self.at += W
            if self.start is not None:
                self.speech.append(window)
                self.silent = 0 if loud else self.silent + 1
                if self.silent >= QUIET:
                    yield [self._say()]
            else:
                self.quiet_until = self.at

    def close(self):
        if self.start is not None:
            yield [self._say()]
        self.quiet_until = self.at + len(self.rest)

    def _say(self):
        if mode := os.environ.get("FAKE_STUCK"):   # 算一句很久。PyDLL 不放开 GIL，连盯着「停止」的线程也动不了
            import ctypes
            (ctypes.PyDLL("kernel32").Sleep(60000) if os.name == "nt" and mode == "hard" else time.sleep(60))
        time.sleep(float(os.environ.get("FAKE_SAY_SEC") or 0))
        a = np.concatenate(self.speech)[:-self.silent * W or None]
        loud = np.flatnonzero(np.abs(a) > 500)
        b = a[loud[0]:loud[-1] + 1]
        tone = int(round(np.count_nonzero(np.diff(np.signbit(b))) * 16000 / 2 / len(b) / 20)) * 20
        start, end = self.start, self.start + len(a)
        self.start, self.silent, self.quiet_until = None, 0, self.at
        return start, end, "音高%d。" % tone, "zh"


class Tired(Ears):
    """每说三句就倒下，但说过的都算数。"""
    said = 0

    def feed(self, block):
        for group in super().feed(block):
            if Tired.said == 3:
                os._exit(3)
            Tired.said += 1
            yield group


class Crash(Ears):
    """像原生库崩溃那样，进程说没就没。"""

    def __init__(self, language="auto"):
        os._exit(3)
