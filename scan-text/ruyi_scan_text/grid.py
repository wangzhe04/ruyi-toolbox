"""一页图像 → 画着线的表格：线在哪里，围成哪些格子。只看线，不用模型。

一张表四边都要有线，里面横着竖着都至少有一条线，才算数。看不准的整张不做，并说出原因（代号，给人看的话在 words.py）：
格子错了一格，后面的内容会整行挪开，那比没有表更糟。长度都按毫米算，页面先换成 200 dpi。
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math
import statistics

import numpy as np
from PIL import Image, ImageFilter

from .pages import LARGEST
from .see import coloured, tinted

DPI, LONG = 200, 297.0        # 每一页都换成 200 dpi：长边当作 A4 的长边……
PRINT, FAR = 5.8, 1.6         # ……除非按字的高矮算出来差这么多倍。一行字连同留边通常这么多毫米高
MM = DPI / 25.4
MEET = 1.2                    # 两条线离这么近（毫米）就算碰到了
NARROW = 2.5                  # 两条线这么近，中间放不下一行字
RIDGE = 16                    # 满分 255：一条线要比两边都深这么多，按 1.5 毫米平均
THERE, MISSING = .6, .3       # 一条边画出来了多少：够多就是有线，很少就是没有，夹在中间的整张不做
FULL = .85                    # 只有几格有的线，至少要画满这么多
TRACE = .1                    # 没有线，但还剩这么一点痕迹：可能是磨掉了
BENT = 6                      # 线弯了这么多像素，才把页面摊平

WINDOW, SIDE = 5.0, 1.0       # 找线：沿着这么长（毫米）平均以后，比这么远的两边都深
SHORTEST, GAP = 5.0, 1.5      # 更短的是笔画；断开这么一小段还算同一条
STRAIGHT = .8                 # 线的这么大一部分要真的有墨，而且两边是纸
FAINT = 24                    # 线至少比两边深多少
STEP = 45                     # 有底色的一块比纸深多少，它的边才算一条线
LIGHTER = .8                  # 底色里的线，最多有底色的这么深


# ── 小工具 ────────────────────────────────────────────────────────────────

def running_mean(a, n):
    """沿最后一维，每个点取附近 n 个的平均。"""
    n |= 1
    pad = np.pad(a, [(0, 0)] * (a.ndim - 1) + [(n // 2 + 1, n // 2)], mode="edge")
    total = np.cumsum(pad, axis=-1, dtype=np.float64)
    return ((total[..., n:] - total[..., :-n]) / n).astype(np.float32)


def runs(flags):
    """连着是真的一段段：[(从, 到)]。"""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def cluster(values, reach):
    """挨得很近的并成一个，取平均。"""
    out = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= reach:
            out[-1].append(v)
        else:
            out.append([v])
    return [statistics.mean(group) for group in out]


def covered(segments, start, end):
    """[start, end] 被这些线段盖住了多少。"""
    hit = np.zeros(max(1, int(round(end - start))), dtype=bool)
    for a, b in segments:
        hit[max(0, int(round(a - start))):max(0, int(round(b - start)))] = True
    return float(hit.mean())


# ── 墨 ───────────────────────────────────────────────────────────────────

def ink(grey):
    """每个像素比纸深多少，0 到 255。纸的深浅各处不同，先估出来。"""
    grey = np.asarray(grey, dtype=np.float32)
    paper = running_mean(running_mean(grey, int(12 * MM)).T, int(12 * MM)).T
    return np.clip(np.maximum(paper, float(np.percentile(grey, 70))) - grey, 0, 255)


def shades(image):
    """灰度图，再加上把红色去掉的两种。红章要去掉，但发票的格子自己就是红的，事先不知道哪种对，都试。"""
    out = [image.convert("L")]
    if image.mode == "L":
        return out
    pixels, grey = np.asarray(image.convert("RGB")).astype(np.int16), np.asarray(out[0])
    red = pixels[..., 0] - np.maximum(pixels[..., 1], pixels[..., 2]) > 40
    if red.any():
        near = np.asarray(Image.fromarray((red * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) > 0
        for lift in (1.0, np.percentile(grey, 90) / np.percentile(pixels[..., 0][red], 60)):   # 章下面印的字仍然是深的
            light = grey.copy()
            light[near] = np.maximum(grey, np.clip(pixels[..., 0] * lift, 0, 255).astype(np.uint8))[near]
            out.append(Image.fromarray(light))
    return out


# ── 线 ───────────────────────────────────────────────────────────────────

def level_lines(dark):
    """横线：[(y, 从, 到)]。找竖线就把整页转置了再来。"""
    along, side = running_mean(dark, int(WINDOW * MM)), max(2, int(SIDE * MM))
    above, below = np.full_like(along, 255), np.full_like(along, 255)
    above[side:], below[:-side] = along[:-side], along[side:]
    above[:side], below[-side:] = 0, 0
    mask = along - np.maximum(above, below) > FAINT
    groups, open_runs = [], []   # 上下两行碰到的是同一条
    for y in range(mask.shape[0]):
        now = []
        for x0, x1 in runs(mask[y]):
            if x1 - x0 < SHORTEST * MM / 2:
                continue
            touching = [g for g, a, b in open_runs if a < x1 and x0 < b]
            group = touching[0] if touching else []
            if not touching:
                groups.append(group)
            for other in touching[1:]:
                if other is not group:
                    group.extend(other)
                    other.clear()
                    now = [(group if g is other else g, a, b) for g, a, b in now]
                    open_runs = [(group if g is other else g, a, b) for g, a, b in open_runs]
            group.append((y, x0, x1))
            now.append((group, x0, x1))
        open_runs = now
    lines = []
    for group in groups:
        if not group:
            continue
        x0, x1 = min(r[1] for r in group), max(r[2] for r in group)
        weight = Counter()
        for y, a, b in group:
            weight[y] += float(along[y, a:b].sum())
        y = round(sum(k * v for k, v in weight.items()) / sum(weight.values()))
        if max(weight) - min(weight) > 2.5 * MM:
            continue   # 是一块深色，不是线
        reach = int(WINDOW * MM)   # 平均把两头冲淡了，回到那一细条上看它到哪里为止
        a, b = max(0, x0 - reach), min(dark.shape[1], x1 + reach)
        strip = running_mean(dark[max(0, y - 2):y + 3, a:b].max(axis=0)[None, :], 5)[0]
        solid = strip > max(FAINT, .45 * float(np.median(strip[max(0, x0 - a):max(1, x1 - a)])))
        # 两边要是纸：这样才和一行字里的横画分得开
        beside = np.minimum(dark[max(0, y - side - 1):max(1, y - side + 2), a:b].max(axis=0), dark[y + side - 1:y + side + 2, a:b].max(axis=0) if y + side - 1 < dark.shape[0] else 0)
        clear = running_mean(((strip - beside) > FAINT).astype(np.float32)[None, :], int(SHORTEST * MM))[0]
        solid &= (running_mean((beside > STEP).astype(np.float32)[None, :], int(3 * MM))[0] < .95) | (clear > .5)   # 底色里面的那一段留给下面两个函数
        pieces = []
        for s, e in runs(solid):
            if pieces and s - pieces[-1][1] <= GAP * MM:
                pieces[-1][1] = e
            else:
                pieces.append([s, e])
        lines += [(y, a + s, a + e) for s, e in pieces if e - s >= SHORTEST * MM and solid[s:e].mean() >= STRAIGHT and clear[s:e].mean() >= STRAIGHT]
    return lines


def light_lines(dark):
    """深色表头里的线，白的、灰的都算：只要比底色浅。"""
    wide = int(NARROW * MM)
    block = running_mean(running_mean(dark, wide).T, wide).T > 2 * STEP
    if not block.any():
        return []
    off, out = max(2, int(SIDE * MM)), []
    for y, a, b in level_lines(np.where(block, 255 - dark, 0).astype(np.float32)):
        if off <= y < dark.shape[0] - off and np.median(dark[y, a:b]) < LIGHTER * min(np.median(dark[y - off, a:b]), np.median(dark[y + off, a:b])):
            out.append((y, a, b))
    return out


def rims(dark, have):
    """有底色的一块，它的边也是格子的边，只是一道台阶而不是一条线。have 是已经找到的线。"""
    along = running_mean(dark, int(WINDOW * MM))
    step = np.zeros_like(along)
    step[2:-2] = along[4:] - along[:-4]
    wide = int(2 * MM)   # 两边各看 2 毫米，这样一条线不算
    band, off = running_mean(np.ascontiguousarray(dark.T), wide).T, wide // 2 + 2
    above, below = np.zeros_like(along), np.zeros_like(along)
    above[off:], below[:-off] = band[:-off], band[off:]
    strong, seen, out = (np.abs(step) > STEP) & (np.abs(above - below) > STEP), [], []
    for y in range(4, dark.shape[0] - 4):
        for a, b in runs(strong[y]):
            if b - a < SHORTEST * MM:
                continue
            for one in seen:
                if y - one[0][-1] <= 3 and a < one[2] and one[1] < b:
                    one[0].append(y)
                    one[1], one[2] = min(one[1], a), max(one[2], b)
                    break
            else:
                seen.append([[y], a, b])
    for ys, a, b in seen:
        y = round(statistics.mean(ys))
        known = any(abs(y - p) <= MEET * MM and min(b, r) - max(a, l) > .6 * (b - a) for p, l, r in have)
        if len(ys) < 2 * MM and not known:
            out.append((y, a, b))
    return out


def ridge(dark):
    """哪些像素在一条横线上：比上下的纸都深。"""
    along, side = running_mean(dark, int(1.5 * MM)), int(.9 * MM)
    above, below = np.full_like(along, 255), np.full_like(along, 255)
    above[side:], below[:-side] = along[:-side], along[side:]
    return along - np.maximum(above, below) > RIDGE


def line_map(dark):
    """横线 [(y, 从, 到)]，和属于某条线的像素，断开的、很淡的地方也算。"""
    lines = level_lines(dark) + light_lines(dark)
    lines = [line for line in lines + rims(dark, lines) if 3 * MM < line[0] < dark.shape[0] - 3 * MM]   # 纸边不算
    drawn = ridge(dark)
    for y, a, b in lines:
        drawn[max(0, y - 1):y + 2, a:b] = True
    return lines, drawn


# ── 摊平 ─────────────────────────────────────────────────────────────────

def lean(dark):
    """横线还斜着几度：转过多少，线上的像素最集中在少数几行。"""
    ys, xs = np.nonzero(ridge(dark))
    if not len(ys):
        return 0.0
    ys, xs = ys.astype(np.float32), xs.astype(np.float32) - dark.shape[1] / 2

    def sharp(angle):
        rows = np.bincount((ys - xs * math.tan(math.radians(angle)) + dark.shape[1]).astype(np.int32))
        return float(np.square(rows.astype(np.float64)).sum())
    best = max((a / 10 for a in range(-30, 31)), key=sharp)
    return max((best + a / 50 for a in range(-5, 6)), key=sharp)


class Bend:
    """弯了的页面上横线怎么走：(x, y) → 那里比平的时候低了几个像素。"""

    def __init__(self, k, wide, high):
        self.k, self.wide, self.high, self.most = [float(n) for n in k], int(wide), int(high), 0.0

    def __call__(self, px, py):
        u, v, k = np.asarray(px) / self.wide * 2 - 1, np.asarray(py) / self.high * 2 - 1, self.k
        return (k[0] * u + k[1] * u * u / 2 + k[2] * u ** 3 / 3 + k[3] * u * v + k[4] * u * u * v / 2) * self.wide / 2


def bend(dark):
    """一小块一小块量横线的斜度，用一个平滑的面穿过它们，再沿着 x 累加起来。量不出来回 None。"""
    on, wide, high = ridge(dark), int(30 * MM), int(40 * MM)
    h, w = dark.shape
    tried, found = np.arange(-.08, .0801, .004), []
    for top in range(0, h - high // 2, high // 2):
        for left in range(0, w - wide // 2, wide // 2):
            ys, xs = np.nonzero(on[top:top + high, left:left + wide])
            if len(ys) < 1.5 * wide:
                continue
            rows = [np.bincount((ys - xs * s + wide).astype(np.int32)) for s in tried]
            sharp = [float(np.square(r.astype(np.float64)).sum()) for r in rows]
            best = int(np.argmax(sharp))
            if 0 < best < len(tried) - 1 and rows[best].max() > .4 * wide:
                a, b, c = sharp[best - 1:best + 2]
                found.append((left + wide / 2, top + high / 2, tried[best] + .004 * .5 * (a - c) / (a - 2 * b + c)))
    if len(found) < 6:
        return None
    x, y, slope = np.array(found).T
    x, y = x / w * 2 - 1, y / h * 2 - 1
    terms, keep = np.stack([np.ones_like(x), x, x * x, y, x * y], axis=1), np.ones(len(x), bool)
    for _ in range(4):
        k, *_rest = np.linalg.lstsq(terms[keep], slope[keep], rcond=None)
        off = np.abs(terms @ k - slope)
        keep = off <= max(.004, 2.5 * float(np.median(off[keep])))
        if keep.sum() < 6:
            return None
    low = Bend(k, w, h)
    seen = [(np.linspace(n[keep].min(), n[keep].max(), 9) + 1) * size / 2 for n, size in ((x, w), (y, h))]
    low.most = float(np.ptp(low(*np.meshgrid(*seen))))   # 只看有线的地方：别处这个面怎么走没有意义
    return low


class Flat:
    """这一页摆平以后的样子：先转正，线弯着的话再摊平。可以存下来，以后照样再做一遍。"""

    def __init__(self, size, angle, low=None, right=None):
        self.size, self.angle, self.low, self.right = tuple(int(n) for n in size), float(angle), low, right

    def stored(self) -> dict:
        return {"size": list(self.size), "angle": self.angle, **({"low": self.low.k, "right": self.right.k} if self.low else {})}

    @staticmethod
    def restored(value: dict) -> "Flat":
        (w, h), bent = value["size"], "low" in value
        return Flat((w, h), value["angle"], Bend(value["low"], w, h) if bent else None, Bend(value["right"], h, w) if bent else None)

    def place(self, x, y):
        """页面上的一点 → 摆平以后在哪。"""
        a, cx, cy = math.radians(self.angle), self.size[0] / 2, self.size[1] / 2
        x, y = cx + (x - cx) * math.cos(a) + (y - cy) * math.sin(a), cy - (x - cx) * math.sin(a) + (y - cy) * math.cos(a)
        return (x - float(self.right(y, x)), y - float(self.low(x, y))) if self.low else (x, y)

    def picture(self, image):
        fill = 255 if image.mode == "L" else (255, 255, 255)
        if self.angle:
            image = image.rotate(self.angle, resample=Image.BICUBIC, fillcolor=fill)
        if not self.low:
            return image
        w, h = self.size
        xs, ys = np.linspace(0, w, 25).round(), np.linspace(0, h, 37).round()
        gx, gy = np.meshgrid(xs, ys)
        fx, fy = gx, gy
        for _ in range(4):
            fx, fy = gx + self.right(fy, fx), gy + self.low(fx, fy)
        mesh = []
        for r in range(len(ys) - 1):
            for c in range(len(xs) - 1):
                corners = [(r, c), (r + 1, c), (r + 1, c + 1), (r, c + 1)]
                mesh.append(((int(xs[c]), int(ys[r]), int(xs[c + 1]), int(ys[r + 1])), [float(n) for p in corners for n in (fx[p], fy[p])]))
        return image.transform(self.size, Image.MESH, mesh, Image.BICUBIC, fillcolor=fill)


def flatten(grey, tilt):
    """把这一页摆平的几种办法，更像的在前。"""
    level = Flat(grey.size, tilt + lean(ink(Flat(grey.size, tilt).picture(grey))))
    dark = ink(level.picture(grey))
    low, right = bend(dark), bend(np.ascontiguousarray(dark.T))
    if low is None and right is None:
        return [level]
    w, h = grey.size
    low, right = low or Bend([0] * 5, w, h), right or Bend([0] * 5, h, w)
    return [Flat(grey.size, level.angle, low, right), level] if max(low.most, right.most) > BENT else [level]


# ── 格子 ─────────────────────────────────────────────────────────────────

class Way:
    """一个方向上的线，和某一段到底画出来了多少。压在字下面的像素不算。"""

    def __init__(self, dark, drawn, print_):
        self.dark, self.drawn, self.open = dark, drawn, ~print_

    def share(self, place, start, end):
        a, b = int(start + .7 * MM), int(end - .7 * MM) + 1
        if b - a < 3:
            return 1.0
        best = (0.0, 0.0)
        for shift in (0, -2, 2, -4, 4):
            y = int(round(place)) + shift
            if y < 2 or y + 3 > self.drawn.shape[0]:
                continue
            hit, free = self.drawn[y - 2:y + 3, a:b].any(axis=0), self.open[y, a:b]
            if free.sum() < MM:   # 全被字挡着：真有线的话，这一行会一路都是深的
                best = max(best, (float((self.dark[y, a:b] > RIDGE).mean() > .95), -abs(shift)))
            else:
                best = max(best, (float(hit[free].mean()), -abs(shift)))
        return best[0]


def local(lines, place, start, end):
    """一条线在另外两条线之间实际走在哪里：纸从来不会完全平。"""
    near = [(max(0, a - end, start - b), -min(b, end) + max(a, start), p) for p, a, b in lines if abs(p - place) <= MM]
    return min(near)[2] if near else place


def without_streaks(lines, crossing):
    """折痕和扫描仪留下的长条会穿过表格，两头都伸出去很远；表格自己的线不会。"""
    long, reach, out = 10 * MM, MEET * MM, set()
    for place in cluster([p for p, _, _ in lines], .5 * MM):
        here = [line for line in lines if abs(line[0] - place) <= .6 * MM]
        a, b = min(line[1] for line in here), max(line[2] for line in here)
        met = [x for x, s, e in crossing if s - reach < place < e + reach and a <= x <= b]
        if len(met) < 2 or min(min(met) - a, b - max(met)) < long / 2 or b - a < max(met) - min(met) + 2 * long or covered([line[1:] for line in here], a, b) < THERE:
            continue
        others = [line for line in lines if abs(line[0] - place) > NARROW * MM and any(s - reach < line[0] < e + reach and line[1] - reach < x < line[2] + reach for x, s, e in crossing if x in met)]
        if len(others) >= 3 and sum(line[1] < min(met) - long / 3 or line[2] > max(met) + long / 3 for line in others) <= .25 * len(others):
            out.update(here)
    return [line for line in lines if line not in out]


def without_ink(part, stains, darks):
    """印章的圈有一段几乎是直的，会多出一条线。表格的线大半没有颜色时，回去掉有颜色的线以后剩下的几组；
    线自己就是红的、蓝的，分不出来，回 None。stains 是有颜色的像素，darks 是墨，横着的和竖着的各一张。"""
    def stained(way, line):
        place, a, b = int(round(line[0])), int(line[1]), int(line[2])
        band = slice(max(0, place - 2), place + 3), slice(a, b)
        inked = darks[way][band] > 40
        return (stains[way][band] & inked).sum() > .5 * inked.sum()
    rows = [[(line, stained(way, line)) for line in lines] for way, lines in enumerate(part)]
    long = lambda which: sum(line[2] - line[1] for row in rows for line, stain in row if stain == which)  # noqa: E731
    return None if long(True) > long(False) else parts(*([line for line, stain in row if not stain] for row in rows))


def parts(level, upright):
    """碰在一起的线是一张表：[(横线, 竖线)]。"""
    nodes, reach = [(0, *line) for line in level] + [(1, *line) for line in upright], MEET * MM
    group = list(range(len(nodes)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    for i, (_, y, x0, x1) in enumerate(nodes[:len(level)]):
        for j, (_, x, y0, y1) in enumerate(nodes[len(level):], len(level)):
            if x0 - reach <= x <= x1 + reach and y0 - reach <= y <= y1 + reach:
                group[root(i)] = root(j)
    members = defaultdict(lambda: ([], []))
    for i, (way, *line) in enumerate(nodes):
        members[root(i)][way].append(tuple(line))
    return [part for part in members.values() if part[0] and part[1]]


def meeting(crossing, place_a, place_b, dark):
    """和它们交叉的那些线，在这两条挨得很近的线之间有多深（和平时比）。dark 摆成那些线往下走的样子。"""
    gap = slice(int(place_a) + 3, max(int(place_a) + 4, int(place_b) - 2))
    here = [x for x, a, b in crossing if min(abs(a - place_b), abs(b - place_a), abs(a - place_a), abs(b - place_b)) < MEET * MM or a < place_a and b > place_b]
    line = lambda x: dark[:, max(0, int(x) - 1):int(x) + 2].max(axis=1)  # noqa: E731
    return [float(line(x)[gap].min() / max(1, np.median(line(x)[max(0, gap.start - 40):gap.stop + 40]))) for x in cluster(here, .5 * MM)]


def close_pairs(places, lines, crossing, dark):
    """两条线之间放不下一行字：可能是同一条线错开了一点，可能是双线，也可能是两张表之间的缝。

    回 (去掉双线以后的位置, 在哪几个之后是另一张表)；说不准的话第二个是 None。"""
    places, cuts, i = list(places), [], 0
    while i + 1 < len(places):
        a, b = places[i], places[i + 1]
        if b - a >= NARROW * MM:
            i += 1
            continue
        spans = [[(s, e) for p, s, e in lines if abs(p - q) <= .25 * MM + 1] for q in (a, b)]
        long = [sum(e - s for s, e in span) for span in spans]
        both = sum(max(0, min(e, f) - max(s, t)) for s, e in spans[0] for t, f in spans[1])
        if both < .2 * min(long):                 # 一前一后：同一条线
            places[i:i + 2] = [a if long[0] >= long[1] else b]
        elif i == 0 or i + 2 == len(places):      # 表格外面的双线框：里面那条算
            places[i:i + 2] = [b if i == 0 else a]
        else:
            goes = meeting(crossing, a, b, dark)
            if goes and min(goes) > .75:
                places[i:i + 2] = [a if long[0] >= long[1] else b]
            elif sum(share > .4 for share in goes) <= .1 * len(goes):
                cuts.append(i)
                i += 1
            else:
                return places, None
    return places, cuts


def solve(h, v, ways, darks, touched=frozenset()):
    """一组碰在一起的线 → ([表格], [不做的，带原因])。touched：哪几边紧挨着另一张表，写成 (方向, 是不是末尾那边)。"""
    box = [min([a for _, a, _ in h] + [x for x, _, _ in v]), min([y for y, _, _ in h] + [a for _, a, _ in v]),
           max([b for _, _, b in h] + [x for x, _, _ in v]), max([y for y, _, _ in h] + [b for _, _, b in v])]
    no = lambda why: ([], [{"box": [float(n) for n in box], "why": why}])  # noqa: E731
    ys, xs = cluster([y for y, _, _ in h], .5 * MM), cluster([x for x, _, _ in v], .5 * MM)
    for _ in range(3):   # 字的一笔碰到了边，不是格子的线：一条线至少要从一条交叉的线走到下一条
        xs = [x for x in xs if any(ways[1].share(local(v, x, a, b), a, b) >= THERE for a, b in zip(ys, ys[1:]) if b - a >= NARROW * MM)]
        ys = [y for y in ys if any(ways[0].share(local(h, y, a, b), a, b) >= THERE for a, b in zip(xs, xs[1:]) if b - a >= NARROW * MM)]
    if len(ys) < 3 or len(xs) < 3:
        return ([], []) if box[2] - box[0] < 20 * MM or box[3] - box[1] < 5 * MM else no("no_inner_lines")
    ys, cut_y = close_pairs(ys, h, v, darks[0])
    xs, cut_x = close_pairs(xs, v, h, darks[1])
    if cut_y is None or cut_x is None:
        return no("lines_too_close")
    for cuts, places, way in ((cut_y, ys, 0), (cut_x, xs, 1)):
        if cuts:   # 两张表几乎碰到：从缝里切开，各算各的
            middle, out = (places[cuts[0]] + places[cuts[0] + 1]) / 2, ([], [])
            for after in (False, True):
                half = [], []
                for w, lines in enumerate((h, v)):
                    for p, a, b in lines:
                        if w == way:
                            if (p > middle) == after:
                                half[w].append((p, a, b))
                        elif (e := (max(a, middle), b) if after else (a, min(b, middle)))[1] - e[0] > MEET * MM:
                            half[w].append((p, *e))
                for part in parts(*half):
                    got = solve(*part, ways, darks, touched | {(way, 0 if after else 1)})
                    out[0].extend(got[0]), out[1].extend(got[1])
            return out
    if len(ys) < 3 or len(xs) < 3:
        return no("only_a_frame")

    def beyond(way, lines, place, end, last, reach):
        start = end if last else end - reach
        return way.share(local(lines, place, start, start + reach), start, start + reach) > THERE
    # 伸到外框以外的线，属于一行或一列外边没有封口的格子。只有一条伸得很远的是折痕或者笔画，谁也不知道它还做了什么
    near, far = [], []
    for w, lines, places, ends in ((0, h, ys, xs), (1, v, xs, ys)):
        for last, e in enumerate((ends[0], ends[-1])):
            if (1 - w, last) not in touched:
                on = [p for p in places if beyond(ways[w], lines, p, e, last, 3.2 * MM)]
                near.append(len(on))
                far.append(sum(beyond(ways[w], lines, p, e, last, 10 * MM) for p in on))
    crossed = []   # 不当成格子线的一笔：(方向, 位置, 从, 到)
    while True:
        rows, cols = len(ys) - 1, len(xs) - 1
        across = [[ways[0].share(local(h, ys[r], xs[c], xs[c + 1]), xs[c], xs[c + 1]) for c in range(cols)] for r in range(rows + 1)]
        down = [[ways[1].share(local(v, xs[c], ys[r], ys[r + 1]), ys[r], ys[r + 1]) for c in range(cols + 1)] for r in range(rows)]
        stroke = next(((way, n, shares) for way, places, table in ((0, ys, across), (1, xs, [list(column) for column in zip(*down)])) for n, shares in enumerate(table[1:-1], 1) if partial(shares)), None)
        if stroke is None or min(rows, cols) < 2:
            break
        way, n, shares = stroke
        places, ends = (ys, xs) if way == 0 else (xs, ys)
        crossed += [(way, places[n], a, b) for a, b, share in zip(ends, ends[1:], shares) if share >= THERE]
        del places[n]
    if len(ys) < 3 or len(xs) < 3:
        return no("no_inner_lines")
    if any(count > 1 for count in near) or min(across[0] + across[rows] + [n for row in down for n in (row[0], row[cols])]) < THERE:
        return no("not_closed")
    if any(far):
        return no("line_goes_on")
    if any(MISSING < share < THERE for row in across + down for share in row):
        return no("worn_border")
    cells = fields(rows, cols, across, down)
    if cells is None:
        return no("odd_cell")
    for cell in cells:
        r, c, r1, c1 = cell["row"], cell["col"], cell["row"] + cell["rowSpan"], cell["col"] + cell["colSpan"]
        cell["worn"] = max([across[i][j] for i in range(r + 1, r1) for j in range(c, c1)] + [down[i][j] for i in range(r, r1) for j in range(c + 1, c1)], default=0) > TRACE
        cell["box"] = l, t, right, low = [local(v, xs[c], ys[r], ys[r1]), local(h, ys[r], xs[c], xs[c1]), local(v, xs[c1], ys[r], ys[r1]), local(h, ys[r1], xs[c], xs[c1])]
        cell["crossed"] = any((t < place < low and a < right and b > l) if way == 0 else (l < place < right and a < low and b > t) for way, place, a, b in crossed)
    return [{"box": [xs[0], ys[0], xs[-1], ys[-1]], "rows": rows, "cols": cols, "cells": cells, "xs": xs, "ys": ys}], []


def partial(shares):
    """只在少数几格里有、还没有画满的一条：章的圈，或者笔划过的一道。真的格子线哪怕只有几格，也从头画到尾。"""
    there = [s for s in shares if s >= THERE]
    return len(shares) >= 4 and 0 < len(there) <= len(shares) / 3 and min(there) < FULL and all(s < MISSING for s in shares if s < THERE)


def fields(rows, cols, across, down):
    """中间没有线的几格是一格。合起来不是长方形就回 None。"""
    owner = {(r, c): (r, c) for r in range(rows) for c in range(cols)}

    def join(a, b):
        old, new = max(owner[a], owner[b]), min(owner[a], owner[b])
        for k in owner:
            if owner[k] == old:
                owner[k] = new
    for r, c in list(owner):
        if c + 1 < cols and down[r][c + 1] < THERE:
            join((r, c), (r, c + 1))
        if r + 1 < rows and across[r + 1][c] < THERE:
            join((r, c), (r + 1, c))
    groups = defaultdict(list)
    for k, head in owner.items():
        groups[head].append(k)
    cells = []
    for (r, c), keys in sorted(groups.items()):
        r1, c1 = max(k[0] for k in keys) + 1, max(k[1] for k in keys) + 1
        if len(keys) != (r1 - r) * (c1 - c) or min(k[1] for k in keys) < c:
            return None
        cells.append({"row": r, "col": c, "rowSpan": r1 - r, "colSpan": c1 - c})
    return cells


def rows_of_lines(level, taken):
    """上下三条以上、两头对齐的长横线：没有竖线的表。不做，但要说出来。taken 是已经说过的地方。"""
    free = sorted(line for line in level if line[2] - line[1] >= 40 * MM and not any(l - MM <= line[1] and line[2] <= r + MM and t - MM <= line[0] <= b + MM for l, t, r, b in taken))
    out = []
    while free:
        first = free.pop(0)
        same = [first] + [line for line in free if abs(line[1] - first[1]) <= 3 * MM and abs(line[2] - first[2]) <= 3 * MM]
        free = [line for line in free if line not in same]
        if len(cluster([line[0] for line in same], NARROW * MM)) >= 3:
            out.append({"box": [float(n) for n in (first[1], first[0], first[2], same[-1][0])], "why": "no_vertical_lines"})
    return out


# ── 一页 ─────────────────────────────────────────────────────────────────

class TooLarge(ValueError):
    """放大后的表格图超出预算。"""


def check_size(size):
    if min(size) < 1 or max(size) > 8192 or math.prod(size) > LARGEST:
        raise TooLarge


def scale(lines, size):
    """原图的像素换成 200 dpi 要乘多少。"""
    by_side = LONG * MM / max(size)
    tall = [math.dist(q[0], q[3]) for line in lines if math.dist((q := line["quad"])[0], q[1]) > 1.5 * math.dist(q[0], q[3])]
    if not tall:
        return by_side
    by_print = PRINT * MM / statistics.median(tall)
    return by_side if 1 / FAR < by_print / by_side < FAR else by_print


def look(image, page) -> dict:
    """image 是字朝上的一页，page 是认字的结果 {"tilt", "lines"}，位置都是这张图上的。

    回 {"tables", "refused", "flat", "zoom", "quads": 每行字摆平以后的四角, "dark": 墨, "image": 摆平的彩图}。"""
    zoom = scale(page["lines"], image.size)
    size = tuple(max(1, round(n * zoom)) for n in image.size)
    check_size(size)
    image = image.resize(size, Image.BICUBIC) if size != image.size else image
    best, greys, tint = None, shades(image), coloured(tinted(image.convert("RGB")))
    for flat in flatten(greys[0], page["tilt"]):
        quads = [[flat.place(x * zoom, y * zoom) for x, y in line["quad"]] for line in page["lines"]]
        print_ = np.zeros(size[::-1], bool)
        for quad in quads:
            xs, ys = [x for x, _ in quad], [y for _, y in quad]
            rim = .15 * (max(ys) - min(ys))
            print_[max(0, int(min(ys) + rim)):max(0, int(max(ys) - rim)) + 1, max(0, int(min(xs))):max(0, int(max(xs))) + 1] = True
        stain = np.asarray(flat.picture(Image.fromarray(np.where(tint, 0, 255).astype(np.uint8)))) < 128 if tint.any() else None
        for grey in greys:
            dark = ink(flat.picture(grey))
            darks = dark, np.ascontiguousarray(dark.T)
            (h, on_h), (v, on_v) = line_map(darks[0]), line_map(darks[1])
            ways, found, refused = (Way(darks[0], on_h, print_), Way(darks[1], on_v, print_.T)), [], []
            for group in parts(without_streaks(h, v), without_streaks(v, h)):
                rest = without_ink(group, (stain, stain.T), darks) if stain is not None else None
                clean = ways if rest is None else (Way(darks[0], on_h & ~stain, print_), Way(darks[1], on_v & ~stain.T, print_.T))
                for part in [group] if rest is None else rest:
                    got = solve(*part, clean, darks)
                    found += got[0]
                    refused += got[1]
            refused += rows_of_lines(h, [t["box"] for t in found + refused])
            if best is None or sum(len(t["cells"]) for t in found) > sum(len(t["cells"]) for t in best["tables"]):
                best = {"tables": found, "refused": refused, "dark": dark, "flat": flat, "quads": quads}
        if best["tables"]:
            break
    framed = lambda r: r["why"] in ("no_inner_lines", "only_a_frame") and any(  # noqa: E731 - 只是画在表格外面的一个框
        r["box"][0] <= t["box"][0] and r["box"][1] <= t["box"][1] and r["box"][2] >= t["box"][2] and r["box"][3] >= t["box"][3] for t in best["tables"])
    best["refused"] = [r for r in best["refused"] if not framed(r)]
    best["tables"].sort(key=lambda t: (t["box"][1], t["box"][0]))
    return {**best, "image": best["flat"].picture(image.convert("RGB")), "zoom": zoom}
