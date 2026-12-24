"""冒充识别模型：白纸上的每条黑杠是一行字，内容由杠的宽度决定。只看图像，同样的一页总是得到同样的结果，好核对断电重做。

宽 13 格的读成一个没有人这样写的数字；高过 26 像素的读得没有把握。"""
import os
import time

import numpy as np

from ruyi_scan_text.see import blobs, red, stamps, tinted


class Eyes:
    def __init__(self):
        time.sleep(float(os.environ.get("FAKE_LOAD_SEC") or 0))

    def page(self, image):
        if mode := os.environ.get("FAKE_STUCK"):   # 读一页很久。PyDLL 不放开 GIL，连盯着「停止」的线程也动不了
            import ctypes
            (ctypes.PyDLL("kernel32").Sleep(60000) if os.name == "nt" and mode == "hard" else time.sleep(60))
        time.sleep(float(os.environ.get("FAKE_PAGE_SEC") or 0))
        lines = []
        marks = red(tinted(image.convert("RGB")))
        for runs in blobs((np.asarray(image.convert("L")) < 128) & ~marks):
            x0, x1 = int(runs[:, 1].min()), int(runs[:, 2].max())
            y0, y1 = int(runs[:, 0].min()), int(runs[:, 0].max()) + 1
            units = round((x1 - x0) / 20)
            text = list("3.134.58" if units == 13 else "第%d条" % units)
            quad = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)
            lines.append({"text": text, "at": [(i + .5) / len(text) for i in range(len(text))], "score": .5 if y1 - y0 > 26 else .99, "level": quad, "quad": quad})
        return {"turned": 0, "tilt": 0.0, "size": image.size, "level": image.size, "stamps": len(stamps(marks)), "colour": bool(marks.any()), "lines": lines}


class Tired(Eyes):
    """每读三页就倒下，但读过的都算数。"""
    seen = 0

    def page(self, image):
        if Tired.seen == 3:
            os._exit(3)
        Tired.seen += 1
        return super().page(image)


class Crash(Eyes):
    """像原生库崩溃那样，进程说没就没。"""

    def __init__(self):
        os._exit(3)


class Trap(Eyes):
    """只有读到某一样东西才倒下，每次都倒：一份坏文件，别的都好。"""

    def page(self, image):
        found = super().page(image)
        if any("".join(line["text"]) == "第17条" for line in found["lines"]):
            os._exit(3)
        return found
