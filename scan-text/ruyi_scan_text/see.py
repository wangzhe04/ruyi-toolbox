"""一页图像 → 一行一行的文字，带位置和把握。

两个模型（PP-OCRv6 small，Apache-2.0）只用处理器跑：一个找出文字在哪，一个把裁下来的一行认成字。
前后的计算都在这里，只用 numpy 和 Pillow。办法照 DB（Liao 等，2020）和 CTC 的论文，参数照 PaddlePaddle 随模型给出的设置。
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import statistics
import sys

import numpy as np
from PIL import Image

DETECT, READ = "RUYI_SCAN_TEXT_DETECT", "RUYI_SCAN_TEXT_READ"   # 两个模型各自的文件夹
MODEL, LETTERS = "inference.onnx", Path(__file__).with_name("characters.txt")
SIDE = 1280                    # 找文字时，长边缩到这么多像素。在 40 页已知的页面上选的
INK, SURE, GROW = 0.3, 0.5, 1.5   # 哪些像素算文字；一整块要有多大把握；找到的只是字的中间一条，要往外放
DOUBT = .85                    # 整页平均把握低于这个，就看看是不是倒过来了
HIGH, WIDEST, TOGETHER = 48, 3200, 6400   # 认字的模型要的行高；一行最宽；一批加起来最宽
MEAN, SPREAD = np.array([.485, .456, .406], np.float32), np.array([.229, .224, .225], np.float32)


class ModelError(Exception):
    pass


# ── 摆正 ─────────────────────────────────────────────────────────────────

def tilt(image) -> float:
    """这一页歪了几度。把它转回来的角度，精确到 0.1 度，最多 20 度。"""
    grey = image.convert("L")
    grey.thumbnail((900, 2000))
    page = np.asarray(grey, np.float32)
    apart = np.abs(page - np.median(page))   # 和纸差多少：淡的字、深底浅字也算得出来
    ys, xs = np.nonzero(apart > max(25, .5 * float(np.percentile(apart, 99.8))))
    if len(ys) > 120_000:
        some = np.random.default_rng(0).choice(len(ys), 120_000, replace=False)   # 每次都挑同样的，结果才一样
        ys, xs = ys[some], xs[some]

    def sharpness(angle):   # 转过这个角度以后每一行有多少墨。摆正的时候，字和行间的空白分得最开
        a = math.radians(angle)
        at = ys * math.cos(a) - xs * math.sin(a)
        rows = np.bincount((at - at.min()).astype(np.int64)) if len(at) else np.zeros(2)
        return float(np.square(np.diff(rows.astype(np.float64))).sum())
    near = max(sorted((a / 2 for a in range(-40, 41)), key=abs), key=sharpness)   # 看不出来就不转
    return round(max(sorted((near + a / 10 for a in range(-5, 6)), key=lambda a: abs(a - near)), key=sharpness), 1)


# ── 找文字 ───────────────────────────────────────────────────────────────

def blobs(mask) -> list[np.ndarray]:
    """连在一起的像素（斜着碰到也算）。每一块是若干横条：[[行, 从, 到), …]。"""
    edges = np.diff(np.pad(mask.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    ys, starts = np.nonzero(edges == 1)
    ends = np.nonzero(edges == -1)[1]
    first = np.searchsorted(ys, np.arange(mask.shape[0] + 1)).tolist()   # 每一行的横条从第几条开始
    parent, a, b = list(range(len(ys))), starts.tolist(), ends.tolist()

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for y in range(1, mask.shape[0]):
        i, j, end_i, end_j = first[y - 1], first[y], first[y], first[y + 1]
        while i < end_i and j < end_j:
            if a[i] <= b[j] and a[j] <= b[i]:
                parent[root(j)] = root(i)
            if b[i] < b[j]:
                i += 1
            else:
                j += 1
    groups: dict[int, list[int]] = {}
    for i in range(len(ys)):
        groups.setdefault(root(i), []).append(i)
    runs = np.stack([ys, starts, ends], axis=1) if len(ys) else np.zeros((0, 3), int)
    return [runs[rows] for rows in groups.values()]


def frame(runs, chance):
    """一块像素 → 包住它的长方形 (中心, 宽, 高, 倾角)。不像文字就回 None。"""
    y, a, b = runs[:, 0].astype(float), runs[:, 1].astype(float), runs[:, 2].astype(float)
    n = b - a
    total = n.sum()
    cx, cy = (n * (a + b) / 2).sum() / total, (n * (y + .5)).sum() / total
    xx = (n * (((a + b) / 2 - cx) ** 2 + n * n / 12)).sum()
    yy, xy = (n * ((y + .5 - cy) ** 2 + 1 / 12)).sum(), (n * ((a + b) / 2 - cx) * (y + .5 - cy)).sum()
    angle = 0.0
    if max(xx, yy) > 9 * min(xx, yy):   # 三倍长以上才看得出方向；短的当它是正的，页面已经摆正过了
        angle = .5 * math.atan2(2 * xy, xx - yy)
        if yy > xx:
            angle -= math.copysign(math.pi / 2, angle)   # 竖着的一条：量的是它离竖直差多少
    c, s = math.cos(angle), math.sin(angle)
    xs, ys = np.concatenate([a, b, a, b]) - cx, np.concatenate([y, y, y + 1, y + 1]) - cy
    u, v = xs * c + ys * s, ys * c - xs * s
    u0, u1, v0, v1 = u.min(), u.max(), v.min(), v.max()
    w, h = u1 - u0, v1 - v0
    if min(w, h) < 3:
        return None
    # 框里平均有多大把握
    top, left = int(y.min()), int(a.min())
    part = chance[top:int(y.max()) + 1, left:int(b.max())]
    gy, gx = np.mgrid[:part.shape[0], :part.shape[1]]
    gx, gy = gx + left + .5 - cx, gy + top + .5 - cy
    inside = (np.abs(gx * c + gy * s - (u0 + u1) / 2) <= w / 2) & (np.abs(gy * c - gx * s - (v0 + v1) / 2) <= h / 2)
    if not inside.any() or part[inside].mean() < SURE:
        return None
    grow = w * h * GROW / (2 * (w + h))
    mu, mv = (u0 + u1) / 2, (v0 + v1) / 2
    return cx + mu * c - mv * s, cy + mu * s + mv * c, w + 2 * grow, h + 2 * grow, angle


def corners(cx, cy, w, h, angle) -> np.ndarray:
    """左上、右上、右下、左下。"""
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[cx + x * c - y * s, cy + x * s + y * c] for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))])


def cut(image, quad):
    """把一行裁下来放平，高 48 像素。竖着的一条先转成横的。"""
    w, h = (max(2, round(float(np.linalg.norm(quad[a] - quad[b])))) for a, b in ((1, 0), (3, 0)))
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = quad.tolist()
    strip = image.transform((w, h), Image.QUAD, (ax, ay, dx, dy, cx, cy, bx, by), Image.BICUBIC)
    if h >= 1.5 * w:
        strip = strip.transpose(Image.ROTATE_90)
        w, h = h, w
    return strip.resize((min(WIDEST, max(16, math.ceil(HIGH * w / h))), HIGH), Image.BICUBIC)


def slope(quads) -> float:
    """找到的长行还斜着几度。看不出来就是 0。"""
    long = [q for q in quads if np.linalg.norm(q[1] - q[0]) > 3 * np.linalg.norm(q[3] - q[0])]
    return statistics.median(math.degrees(math.atan2(*(q[1] - q[0])[::-1])) for q in long) if len(long) >= 3 else 0.0


# ── 印章 ─────────────────────────────────────────────────────────────────

def tinted(image) -> np.ndarray:
    """每个像素的颜色，按纸的颜色折算：黄纸、粉纸也当成白的。颜色很浓的底是桌面、幻灯片的底色，不是纸。"""
    pixels = np.asarray(image, np.float32)
    paper = np.median(pixels[::4, ::4].reshape(-1, 3), axis=0)
    if paper.min() < max(100, .65 * paper.max()):
        return pixels.astype(np.int16)
    return np.minimum(255, pixels * (255 / paper)).astype(np.int16)


def coloured(pixels) -> np.ndarray:
    """有颜色的地方：红章、蓝章、彩笔。"""
    r, g, b = pixels[:, :, 0], pixels[:, :, 1], pixels[:, :, 2]   # 一层一层比，比沿着最后一维取最大最小快好几倍
    return np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) > 60


def red(pixels) -> np.ndarray:
    """印章的红，橙红也算。发票上印的格子和字是褐色的（绿比蓝多出一截，而且暗），不算，不然它们会和章连成一片，自己也会被当成章。"""
    r, g, b = pixels[:, :, 0], pixels[:, :, 1], pixels[:, :, 2]
    return (r - np.maximum(g, b) > 50) & (g - b < np.where(r < 190, .22, .3) * (r - b))


def straight(mask, least: int) -> np.ndarray:
    """横着或竖着连成一条、至少这么长的格子。"""
    out = np.zeros_like(mask)
    for grid, found in ((mask, out), (mask.T, out.T)):
        edges = np.diff(np.pad(grid.astype(np.int8), ((0, 0), (1, 1))), axis=1)
        for (y, start), (_y, end) in zip(np.argwhere(edges == 1), np.argwhere(edges == -1)):
            if end - start >= least:
                found[y, start:end] = True
    return out


def stamps(marks) -> list[tuple]:
    """红章在哪：[(左, 上, 右, 下)]。一块红的，有几厘米大小，不太扁。整张表的红线太大，红字太小，都不算。

    有的表格线也是红的，章盖在上面就和整张表连成一片。所以去掉长线再找一遍。这一遍里大半是直线的是小格子，
    不到两厘米的多半是红的表头，都不算。"""
    height, width = marks.shape
    step = max(1, width // 200)
    small = marks[:height // step * step, :width // step * step].reshape(height // step, step, -1, step).any(axis=(1, 3))
    out = []
    for part, again in ((small, False), (small & ~straight(small, int(.4 * small.shape[1])), True)):
        wide = part.copy()   # 章里的字和圈有缝，先连起来
        for shift in (1, 2):
            wide[shift:] |= part[:-shift]
            wide[:, shift:] |= part[:, :-shift]
        for runs in blobs(wide):
            top, low, left, right = runs[:, 0].min(), runs[:, 0].max() + 1, runs[:, 1].min(), runs[:, 2].max()
            w, h = (right - left) / wide.shape[1], (low - top) / wide.shape[1]
            box, inside = tuple(int(v) * step for v in (left, top, right, low)), part[top:low, left:right]
            if .05 < w < .4 and .05 < h < .4 and max(w, h) > (.08 if again else .05) and .3 < w / h < 3.5 and box not in out and not (
                    again and straight(inside, int(.6 * min(inside.shape))).sum() > .5 * inside.sum()):
                out.append(box)
    return [a for a in out if not any(a != b and b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3] for b in out)]   # 章中间的五角星不是另一个章


def ground(part) -> np.ndarray:
    """这一小块的底是什么颜色：亮的那一半的中间值。字和章的笔画占不到一半。"""
    pixels = part.reshape(-1, 3).astype(np.float32)
    light = pixels.mean(axis=1)
    return np.median(pixels[light >= np.median(light)], axis=0)


def crossed(pixels, quad) -> bool:
    """这一行黑字上有没有彩色的压着：同一竖列里既有黑的，又有彩色的笔画。颜色按这一行自己的底折算：
    黄纸上的、涂了荧光笔的、照片里桌子上那张纸上的，都一样看。

    彩色的字（网址、标红的金额）自己那几列里没有黑的；只有几个字涂了荧光笔的，那几列都涂满；只在边上碰到彩色的线。这些都不算。"""
    xs, ys = quad[:, 0], quad[:, 1]
    top, low = ys.min() + .2 * np.ptp(ys), ys.max() - .2 * np.ptp(ys)
    part = pixels[max(0, int(top)):int(low) + 1, max(0, int(xs.min())):int(xs.max()) + 1]
    if part.size == 0 or (paper := ground(part)).max() < 100:   # 深色的底上彩色的字很平常，不看
        return False
    part = np.minimum(255, part * (255 / np.maximum(1, paper)))
    over = coloured(part)
    if not over.any():
        return False
    black = (part.max(axis=2) < 120) & (part.max(axis=2) - part.min(axis=2) < 35)   # 蓝笔写的字自己就是彩色的，不算黑字
    share, tall = over.mean(axis=0), np.ptp(ys)
    free = ((part.max(axis=2) >= 200) | over).sum(axis=0)   # 这一列里没被黑字占住的地方：涂没涂满只看这里
    full = (free < 3) | (over.sum(axis=0) > .6 * free)
    painted = np.zeros(len(share), bool)   # 一大片都涂满的是底色；章上竖着的一笔也占满整列，但是窄
    edges = np.flatnonzero(np.diff(np.concatenate(([0], full.astype(np.int8), [0]))))
    for start, end in zip(edges[::2], edges[1::2]):
        painted[start:end] = end - start > .6 * tall
    return int((black.any(axis=0) & (share > .05) & ~painted).sum()) >= .15 * tall


def at_the_edge(pixels, quad) -> bool:
    """字写到了图像的左边或右边：后面可能还有，没扫进来。要用摆正以前的图：摆正的时候边上补了白，也切掉了一点。

    这一行的头或尾离边不到一个字高，顺着它到边上，最外面两列有墨。从上到下都有墨的是扫描仪的黑边或者表格的竖线，不是字。"""
    width, tall = pixels.shape[1], float(np.linalg.norm(quad[3] - quad[0]))
    head, tail = (quad[0] + quad[3]) / 2, (quad[1] + quad[2]) / 2
    slant = (tail[1] - head[1]) / (tail[0] - head[0]) if tail[0] - head[0] > tall else 0
    for (x, y), rim in ((head, 0), (tail, width - 1)):
        if abs(x - rim) > tall:
            continue
        middle = y + slant * (rim - x)
        rows = pixels[max(0, int(middle - tall / 2)):max(0, int(middle + tall / 2) + 1)]
        near = rows[:, :int(2 * tall)] if rim == 0 else rows[:, -int(2 * tall):]
        if near.size == 0:
            continue
        paper = float(ground(near).mean())
        last = (near[:, :2] if rim == 0 else near[:, -2:]).astype(np.float32).mean(axis=2)
        ink = (last > paper + 80 if paper < 100 else last < .7 * paper).any(axis=1)
        if ink.sum() >= 2 and ink.mean() < .95:
            return True
    return False


# ── 认字 ─────────────────────────────────────────────────────────────────

def spell(best, chance, letters, share):
    """每一小格最像哪个字 → (文字, 每个字在这一行的哪里, 把握)。重复的和空的去掉。share 是这一行占了整个输入的多少。"""
    keep = best != 0
    keep[1:] &= best[1:] != best[:-1]
    at = np.flatnonzero(keep)
    text = [letters[i] for i in best[at]]
    places = np.minimum(1, (at + .5) / len(best) / share)
    return text, places.tolist(), float(chance[at].mean()) if len(at) else 0.0


class Eyes:
    def __init__(self, detect, read, threads: int = 4):
        from .runtime import Runtime, RuntimeProblem, Session
        models = [Path(detect) / MODEL, Path(read) / MODEL]
        for path, what in zip(models, ("找文字", "认字")):
            if not path.is_file():
                raise ModelError("缺少%s的模型。请在组件管理器里重新安装这个组件。" % what)
        try:
            runtime = Runtime()
            self.detect, self.read = (Session(runtime, path.read_bytes(), threads) for path in models)
        except RuntimeProblem as exc:
            print(exc, file=sys.stderr)
            raise ModelError("模型载入失败。请在组件管理器里做一次体检，不行就重新安装这个组件。") from None
        self.letters = ["", *LETTERS.read_text("utf-8").split("\n")]
        while self.letters[-1] == "" and len(self.letters) > 1:
            self.letters.pop()
        self.letters.append(" ")

    def _run(self, session, value):
        from .runtime import RuntimeProblem
        try:
            return session.run(value)
        except RuntimeProblem as exc:
            if "alloc" in str(exc).lower() or "memory" in str(exc).lower():
                raise MemoryError from None
            raise

    def find(self, image) -> list[np.ndarray]:
        """文字在哪：每一行的四个角。很长的页面（长截图）分成几段找，不然缩小以后字就没了。切在空白的地方。"""
        width, height = image.size
        if height <= 2.2 * width or width < 32:
            return self._find(image)
        rows = np.asarray(image.convert("L"), np.float32).std(axis=1)
        out, top = [], 0
        while top < height:
            low = height
            if height - top > 2.2 * width:
                first, last = top + int(1.3 * width), top + int(1.7 * width)
                here = rows[first:last]
                edges = np.flatnonzero(np.diff(np.concatenate(([0], here <= here.min() + .1 * np.ptp(here), [0]))))
                start, end = max(zip(edges[::2], edges[1::2]), key=lambda gap: gap[1] - gap[0])   # 最宽的空白，正中间
                low = first + int(start + end) // 2
            out += [q + [0, top] for q in self._find(image.crop((0, top, width, low)))]
            top = low
        return out

    def _find(self, image) -> list[np.ndarray]:
        width, height = image.size
        shrink = min(1.0, SIDE / max(width, height))
        w, h = (max(32, round(n * shrink / 32) * 32) for n in (width, height))
        pixels = np.asarray(image.resize((w, h), Image.BILINEAR), np.float32)[:, :, ::-1] / 255   # 模型是用蓝绿红的次序练的
        chance = self._run(self.detect, ((pixels - MEAN) / SPREAD).transpose(2, 0, 1)[None])[0, 0]
        out = []
        for runs in blobs(chance > INK):
            if box := frame(runs, chance):
                quad = corners(*box) * [width / w, height / h]
                out.append(np.clip(quad, 0, [width - 1, height - 1]))
        return out

    def spell_all(self, strips) -> list[tuple]:
        """一批一批地认。宽度相近的放在一起，省得补一大片空白。"""
        out: list = [None] * len(strips)
        waiting = sorted(range(len(strips)), key=lambda i: strips[i].width)
        while waiting:
            count = 1
            while count < len(waiting) and count < 8 and (count + 1) * max(320, strips[waiting[count]].width) <= TOGETHER:
                count += 1
            batch, waiting = waiting[:count], waiting[count:]
            wide = max(320, strips[batch[-1]].width)
            value = np.zeros((count, 3, HIGH, wide), np.float32)
            for row, i in enumerate(batch):
                value[row, :, :, :strips[i].width] = (np.asarray(strips[i], np.float32)[:, :, ::-1] / 127.5 - 1).transpose(2, 0, 1)
            found = self._run(self.read, value)
            if found.shape[2] != len(self.letters):
                raise ModelError("字表和模型对不上。请在组件管理器里重新安装这个组件。")
            best = found.argmax(axis=2)
            chance = np.take_along_axis(found, best[:, :, None], axis=2)[:, :, 0]
            for row, i in enumerate(batch):
                out[i] = spell(best[row], chance[row], self.letters, strips[i].width / wide)
        return out

    def way_up(self, strips, sideways) -> int:
        """这一页要再转多少度才是正的。拿几行倒过来再认一遍，看哪一边更有把握。竖着的一条，cut 已经逆时针转过 90 度。"""
        probe = sorted((s for s in strips if s.width > 2 * s.height), key=lambda s: abs(s.width - 480))[:5]
        if not probe:
            return 0
        found = self.spell_all(probe + [s.transpose(Image.ROTATE_180) for s in probe])
        one, other = (statistics.mean(f[2] for f in part) for part in (found[:len(probe)], found[len(probe):]))
        if max(one, other) < .6:   # 哪边都不认得：多半是竖排的字或者图画，不去动它
            return 0
        turned = other > one + .1
        return (270 if turned else 90) if sideways else (180 if turned else 0)

    def page(self, image) -> dict:
        """{"turned": 转了几度才正, "lines": [{"text", "quad", "score", "at"}]}。位置都是原图上的。"""
        original = image = image.convert("RGB")
        angle, level, quads, strips = self._level(image)
        sides = [(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[3] - q[0])) for q in quads]
        sideways = sum(h > 2 * w for w, h in sides) > sum(w > 2 * h for w, h in sides)   # 短的数字和单个的字看不出方向，不算
        read = [] if sideways else self.spell_all(strips)
        # 倒着的字也认得出一些，但都没有把握。正着的页面不用多花时间
        unsure = bool(read) and statistics.mean(r[2] for r in read) < DOUBT
        turn = self.way_up(strips, sideways) if sideways or unsure else 0
        if turn:
            image = image.rotate(turn, expand=True)
            angle, level, quads, strips = self._level(image)
        if turn or sideways:
            read = self.spell_all(strips)
        lines = [{"text": text, "at": places, "score": score, "level": quad, "quad": back(quad, angle, turn, image.size, original.size)}
                 for quad, (text, places, score) in zip(quads, read) if "".join(text).strip()]
        pixels = tinted(level)
        colour, reds = bool(coloured(pixels).any()), red(pixels)
        found = stamps(reds) if reds.any() else []
        before, straightened = np.asarray(image), np.asarray(level)
        for line in lines:   # 章没有找出来的时候也可能压着字，所以每一行都看
            if colour and crossed(straightened, line["level"]):
                line["stamp"] = True
            if at_the_edge(before, back(line["level"], angle, 0, image.size, image.size)):
                line["edge"] = True
        return {"turned": turn, "tilt": angle, "size": original.size, "level": level.size, "stamps": len(found) or int(any("stamp" in line for line in lines)), "colour": colour, "lines": lines}

    def _level(self, image):
        angle = tilt(image)
        for last in (False, False, True):
            level = image.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255)) if abs(angle) >= .1 else image
            quads = self.find(level)
            rest = slope(quads)
            if last or abs(rest) < .7 or abs(angle + rest) > 40:   # 弯的页面各行斜得不一样，差一点就算了
                break
            angle += rest
        return angle, level, quads, [cut(level, q) for q in quads]


def back(quad, angle, turn, size, original) -> np.ndarray:
    """摆正以后的位置 → 原图上的位置。"""
    points = np.asarray(quad, float)
    if abs(angle) >= .1:
        a, centre = math.radians(angle), np.array(size, float) / 2
        d = points - centre
        points = centre + np.stack([d[:, 0] * math.cos(a) - d[:, 1] * math.sin(a), d[:, 0] * math.sin(a) + d[:, 1] * math.cos(a)], axis=1)
    w, h = original
    x, y = points[:, 0], points[:, 1]
    if turn == 90:       # 逆时针转过 90 度：新图的 x 是原图的 y，新图的 y 是 原宽 - x
        points = np.stack([w - y, x], axis=1)
    elif turn == 180:
        points = np.stack([w - x, h - y], axis=1)
    elif turn == 270:
        points = np.stack([y, h - x], axis=1)
    return points


def threads() -> int:
    """最多四个，也给电脑留一半。"""
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def make():
    """测试可以换成假的：RUYI_SCAN_TEXT_EYES=模块:类。"""
    if spec := os.environ.get("RUYI_SCAN_TEXT_EYES"):
        import importlib
        module, _, name = spec.partition(":")
        return getattr(importlib.import_module(module), name)()
    folders = [os.environ.get(n) or "" for n in (DETECT, READ)]
    if not all(map(os.path.isabs, folders)):
        raise ModelError("没有写明模型在哪个文件夹。请用组件管理器安装。")
    return Eyes(*folders, threads())
