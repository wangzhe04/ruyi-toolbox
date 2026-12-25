"""Tables with ruling lines from scans: close the grid, read every cell twice, mark what is not certain.

    python tables.py read <folder of page images> <out.json> [--text recognised.json]

The lines come from table_lines.py, the characters from the scan-text component (folder in RUYI_SCAN_TEXT, its two models in
RUYI_SCAN_TEXT_DETECT and RUYI_SCAN_TEXT_READ). A table whose grid is not certain is refused with a reason. Every cell has a
"check": empty, or why a person should look at it. No reading is chosen silently: where the two readings differ, the cell says so.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import itertools
import json
import math
import os
from pathlib import Path
import re
import statistics
import sys
import time
import unicodedata

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_text import LOW, odd_figure  # noqa: E402
from table_lines import ALIKE, cluster, covered, ink, level_lines, light_lines, rims, rows_of_lines, running_mean, shades, spread  # noqa: E402

DPI, LONG = 200, 297.0       # every page is brought to 200 dpi: its long side is taken as A4 ...
PRINT, FAR = 5.8, 1.6        # ... unless the print, usually so many mm high with its margin, says it is this many times off
MM = DPI / 25.4
MEET = 1.2                   # mm: two lines that come this close meet
NARROW = 2.5                 # mm: no row of print fits between two lines this close
RIDGE = 16                   # of 255: how much darker than both sides a line has to be, over 1.5 mm
THERE, MISSING = 0.6, 0.3    # share of a border that is drawn: a line, no line, and refused in between
TRACE = 0.1                  # ... and from here on a trace of one, that makes a merged cell doubtful if its print fits separate cells
BENT = 6                     # pixels a line may bend or lean before the page is laid flat
ROOM = 5.0                   # mm between two pieces of print in one cell, as if a line had stood there
SURE = 0.91                  # below this confidence a cell is marked: cells read wrongly twice in the same way were at 0.88 to 0.90 on a fax
SPECK = 0.4                  # square mm of ink that no recognised line covers: more than a speck


# ---------- the lines of a page ----------

def ridge(dark):
    """Where a level line passes: darker than the paper above and below."""
    along, side = running_mean(dark, int(1.5 * MM)), int(0.9 * MM)
    above, below = np.full_like(along, 255), np.full_like(along, 255)
    above[side:], below[:-side] = along[:-side], along[side:]
    return along - np.maximum(above, below) > RIDGE


def lean(dark):
    """How many degrees the level lines still lean: the turn that puts most of them into the fewest rows."""
    ys, xs = np.nonzero(ridge(dark))
    ys, xs = ys.astype(np.float32), xs.astype(np.float32) - dark.shape[1] / 2

    def sharp(angle):
        rows = np.bincount((ys - xs * math.tan(math.radians(angle)) + dark.shape[1]).astype(np.int32))
        return float(np.square(rows.astype(np.float64)).sum())
    best = max((a / 10 for a in range(-30, 31)), key=sharp) if len(ys) else 0.0
    return max((best + a / 50 for a in range(-5, 6)), key=sharp) if len(ys) else 0.0


def bend(dark):
    """How level lines run on a page that is curved or was photographed at an angle: (x, y) -> how far they lie too low, in
    pixels. The slope is measured in blocks of the page, a smooth surface goes through the slopes, and that is summed up along x."""
    on, wide, high = ridge(dark), int(30 * MM), int(40 * MM)
    h, w = dark.shape
    tried, found = np.arange(-0.08, 0.0801, 0.004), []
    for top in range(0, h - high // 2, high // 2):
        for left in range(0, w - wide // 2, wide // 2):
            ys, xs = np.nonzero(on[top:top + high, left:left + wide])
            if len(ys) < 1.5 * wide:
                continue
            rows = [np.bincount((ys - xs * s + wide).astype(np.int32)) for s in tried]
            sharp = [float(np.square(r.astype(np.float64)).sum()) for r in rows]
            best = int(np.argmax(sharp))
            if 0 < best < len(tried) - 1 and rows[best].max() > 0.4 * wide:
                a, b, c = sharp[best - 1:best + 2]
                found.append((left + wide / 2, top + high / 2, tried[best] + 0.004 * 0.5 * (a - c) / (a - 2 * b + c)))
    if len(found) < 6:
        return None
    x, y, slope = np.array(found).T
    x, y = x / w * 2 - 1, y / h * 2 - 1
    terms, keep = np.stack([np.ones_like(x), x, x * x, y, x * y], axis=1), np.ones(len(x), bool)
    for _ in range(4):
        k, *_rest = np.linalg.lstsq(terms[keep], slope[keep], rcond=None)
        off = np.abs(terms @ k - slope)
        keep = off <= max(0.004, 2.5 * float(np.median(off[keep])))
        if keep.sum() < 6:
            return None

    def low(px, py):
        u, v = np.asarray(px) / w * 2 - 1, np.asarray(py) / h * 2 - 1
        return (k[0] * u + k[1] * u * u / 2 + k[2] * u ** 3 / 3 + k[3] * u * v + k[4] * u * u * v / 2) * w / 2
    seen = [(np.linspace(n[keep].min(), n[keep].max(), 9) + 1) * size / 2 for n, size in ((x, w), (y, h))]
    low.most = float(np.ptp(low(*np.meshgrid(*seen))))          # where there are lines; what the surface does elsewhere means nothing
    return low


def straight(px, py):
    return 0.0 * np.asarray(px)


straight.most = 0.0


class Flat:
    """The page as it would lie flat: turned level, and unbent where the lines ask for it."""

    def __init__(self, size, angle, low=None, right=None):
        self.size, self.angle, self.low, self.right = size, angle, low, right

    def place(self, x, y):
        x, y = level_place(x, y, self.angle, self.size)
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
    """The ways to lay this page flat, the likelier first."""
    flat = Flat(grey.size, tilt)
    level = Flat(grey.size, tilt + lean(ink(flat.picture(grey), DPI)[0]))
    dark = ink(level.picture(grey), DPI)[0]
    low, right = bend(dark), bend(np.ascontiguousarray(dark.T))
    if low is None and right is None:
        return [level]
    low, right = low or straight, right or straight
    return [Flat(grey.size, level.angle, low, right), level] if max(low.most, right.most) > BENT else [level]


def line_map(dark):
    """Level lines [(y, x0, x1)] and the pixels that belong to one, also where it is broken or faint."""
    lines = level_lines(dark, MM) + light_lines(dark, MM)
    lines = [line for line in lines + rims(dark, MM, lines) if 3 * MM < line[0] < dark.shape[0] - 3 * MM]    # not the edge of the paper
    drawn = ridge(dark)
    for y, a, b in lines:
        drawn[max(0, y - 1):y + 2, a:b] = True
    return lines, drawn


class Way:
    """The lines of one direction, and how much of a stretch of them is drawn. Pixels under recognised print do not count."""

    def __init__(self, dark, drawn, print_):
        self.dark, self.drawn, self.open = dark, drawn, ~print_

    def share(self, place, start, end):
        a, b = int(start + 0.7 * MM), int(end - 0.7 * MM) + 1
        if b - a < 3:
            return 1.0
        best = (0.0, 0.0)
        for shift in (0, -2, 2, -4, 4):
            y = int(round(place)) + shift
            if y < 2 or y + 3 > self.drawn.shape[0]:
                continue
            hit, free = self.drawn[y - 2:y + 3, a:b].any(axis=0), self.open[y, a:b]
            if free.sum() < MM:     # hidden by print: a line would be dark without a break
                best = max(best, (float((self.dark[y, a:b] > RIDGE).mean() > 0.95), -abs(shift)))
            else:
                best = max(best, (float(hit[free].mean()), -abs(shift)))
        return best[0]


def local(lines, place, start, end):
    """Where a grid line runs between two others: a page is never quite flat."""
    near = [(max(0, a - end, start - b), -min(b, end) + max(a, start), p) for p, a, b in lines if abs(p - place) <= MM]
    return min(near)[2] if near else place


# ---------- grid ----------

def without_streaks(lines, crossing):
    """A fold of the paper or a streak of the scanner crosses a table and goes on far beyond it on both sides, which the lines
    of the table itself do not."""
    long, reach, out = 10 * MM, MEET * MM, set()
    for place in cluster([p for p, _, _ in lines], 0.5 * MM):
        here = [line for line in lines if abs(line[0] - place) <= 0.6 * MM]
        a, b = min(line[1] for line in here), max(line[2] for line in here)
        met = [x for x, s, e in crossing if s - reach < place < e + reach and a <= x <= b]
        if len(met) < 2 or min(min(met) - a, b - max(met)) < long / 2 or b - a < max(met) - min(met) + 2 * long or covered([line[1:] for line in here], a, b) < THERE:
            continue
        others = [line for line in lines if abs(line[0] - place) > NARROW * MM and any(s - reach < line[0] < e + reach and line[1] - reach < x < line[2] + reach for x, s, e in crossing if x in met)]
        if len(others) >= 3 and sum(line[1] < min(met) - long / 3 or line[2] > max(met) + long / 3 for line in others) <= 0.25 * len(others):
            out.update(here)
    return [line for line in lines if line not in out]


def parts(level, upright):
    """Lines that meet belong together: [(level lines, upright lines)]."""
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


def meeting(lines, crossing, place_a, place_b, dark):
    """How dark the crossing lines are between two close lines, against their usual darkness. `dark` lies so that they run down it."""
    gap = slice(int(place_a) + 3, max(int(place_a) + 4, int(place_b) - 2))
    here = [x for x, a, b in crossing if min(abs(a - place_b), abs(b - place_a), abs(a - place_a), abs(b - place_b)) < MEET * MM or a < place_a and b > place_b]
    here = cluster(here, 0.5 * MM)
    line = lambda x: dark[:, max(0, int(x) - 1):int(x) + 2].max(axis=1)
    return [float(line(x)[gap].min() / max(1, np.median(line(x)[max(0, gap.start - 40):gap.stop + 40]))) for x in here]


def close_pairs(places, lines, crossing, dark):
    """Two lines with no room for print between them: one line with a step, a double line, or the space between two tables.
    -> (places without doubles, places after which another table begins, or None if it cannot be told)"""
    places, cuts, i = list(places), [], 0
    while i + 1 < len(places):
        a, b = places[i], places[i + 1]
        if b - a >= NARROW * MM:
            i += 1
            continue
        spans = [[(s, e) for p, s, e in lines if abs(p - q) <= 0.25 * MM + 1] for q in (a, b)]
        long = [sum(e - s for s, e in span) for span in spans]
        both = sum(max(0, min(e, f) - max(s, t)) for s, e in spans[0] for t, f in spans[1])
        if both < 0.2 * min(long):                      # one after the other: the same line
            places[i:i + 2] = [a if long[0] >= long[1] else b]
        elif i == 0 or i + 2 == len(places):            # the frame around a table: its inner line counts
            places[i:i + 2] = [b if i == 0 else a]
        else:
            goes = meeting(lines, crossing, a, b, dark)
            if goes and min(goes) > 0.75:
                places[i:i + 2] = [a if long[0] >= long[1] else b]
            elif sum(share > 0.4 for share in goes) <= 0.1 * len(goes):
                cuts.append(i)
                i += 1
            else:
                return places, None
    return places, cuts


def beyond(way, lines, place, end, last, reach):
    start = end if last else end - reach
    return way.share(local(lines, place, start, start + reach), start, start + reach) > THERE


def solve(h, v, ways, darks, touched=frozenset()):
    """One group of lines -> ([tables], [refused]). touched: (direction, first or last) of the sides
    where another table nearly touches this one."""
    box = [min([a for _, a, _ in h] + [x for x, _, _ in v]), min([y for y, _, _ in h] + [a for _, a, _ in v]),
           max([b for _, _, b in h] + [x for x, _, _ in v]), max([y for y, _, _ in h] + [b for _, _, b in v])]
    no = lambda why: ([], [{"box": [float(n) for n in box], "why": why}])
    ys, xs = cluster([y for y, _, _ in h], 0.5 * MM), cluster([x for x, _, _ in v], 0.5 * MM)
    for _ in range(3):                                  # a stroke of a letter that touches a border is no line of the grid
        xs = [x for x in xs if any(ways[1].share(local(v, x, a, b), a, b) >= THERE for a, b in zip(ys, ys[1:]) if b - a >= NARROW * MM)]
        ys = [y for y in ys if any(ways[0].share(local(h, y, a, b), a, b) >= THERE for a, b in zip(xs, xs[1:]) if b - a >= NARROW * MM)]
    small = box[2] - box[0] < 20 * MM or box[3] - box[1] < 5 * MM
    if len(ys) < 3 or len(xs) < 3:
        return ([], []) if small else no("no lines inside in both directions")
    ys, cut_y = close_pairs(ys, h, v, darks[0])
    xs, cut_x = close_pairs(xs, v, h, darks[1])
    if cut_y is None or cut_x is None:
        return no("two lines close together")
    for cuts, places, way in ((cut_y, ys, 0), (cut_x, xs, 1)):
        if cuts:                                        # tables that nearly touch
            middle = (places[cuts[0]] + places[cuts[0] + 1]) / 2
            out = ([], [])
            for after in (False, True):
                keep = lambda p: (p > middle) == after
                half = [], []
                for w, lines in enumerate((h, v)):
                    for p, a, b in lines:
                        if w == way:
                            if keep(p):
                                half[w].append((p, a, b))
                        elif (e := (max(a, middle), b) if after else (a, min(b, middle)))[1] - e[0] > MEET * MM:
                            half[w].append((p, *e))
                for part in parts(*half):
                    got = solve(*part, ways, darks, touched | {(way, 0 if after else 1)})
                    out[0].extend(got[0]), out[1].extend(got[1])
            return out
    if len(ys) < 3 or len(xs) < 3:
        return no("a frame, no table")
    rows, cols = len(ys) - 1, len(xs) - 1
    # Lines that go on beyond the outer border belong to a row or column that is not closed there. One alone that goes on far
    # is a fold or a stroke of a pen, and nobody knows what else it does.
    near, far = [], []
    for w, lines, places, ends in ((0, h, ys, xs), (1, v, xs, ys)):
        for last, e in enumerate((ends[0], ends[-1])):
            if (1 - w, last) not in touched:
                on = [p for p in places if beyond(ways[w], lines, p, e, last, 3.2 * MM)]
                near.append(len(on))
                far.append(sum(beyond(ways[w], lines, p, e, last, 10 * MM) for p in on))
    across = [[ways[0].share(local(h, ys[r], xs[c], xs[c + 1]), xs[c], xs[c + 1]) for c in range(cols)] for r in range(rows + 1)]
    down = [[ways[1].share(local(v, xs[c], ys[r], ys[r + 1]), ys[r], ys[r + 1]) for c in range(cols + 1)] for r in range(rows)]
    if any(count > 1 for count in near) or min(across[0] + across[rows] + [n for row in down for n in (row[0], row[cols])]) < THERE:
        return no("not closed on all sides")
    if any(far):
        return no("a line that goes on beyond the table")
    if any(MISSING < share < THERE for row in across + down for share in row):
        return no("a border that is neither there nor missing")
    cells = fields(rows, cols, across, down)
    if cells is None:
        return no("a cell that is no rectangle")
    for cell in cells:
        r, c, r1, c1 = cell["row"], cell["col"], cell["row"] + cell["rowSpan"], cell["col"] + cell["colSpan"]
        cell["worn"] = max([across[i][j] for i in range(r + 1, r1) for j in range(c, c1)] + [down[i][j] for i in range(r, r1) for j in range(c + 1, c1)], default=0) > TRACE
        cell["box"] = [local(v, xs[c], ys[r], ys[r1]), local(h, ys[r], xs[c], xs[c1]), local(v, xs[c1], ys[r], ys[r1]), local(h, ys[r1], xs[c], xs[c1])]
    return [{"box": [xs[0], ys[0], xs[-1], ys[-1]], "rows": rows, "cols": cols, "cells": cells, "xs": xs, "ys": ys}], []


def fields(rows, cols, across, down):
    """Fields without a border between them are one cell. None if such a cell is no rectangle."""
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


# ---------- page ----------

def scale(page, size):
    """Pixels -> pixels at 200 dpi."""
    by_side = LONG * MM / max(size)
    tall = [math.dist(q[0], q[3]) for line in page["lines"] if math.dist((q := line["quad"])[0], q[1]) > 1.5 * math.dist(q[0], q[3])]
    if not tall:
        return by_side
    by_print = PRINT * MM / statistics.median(tall)
    return by_side if 1 / FAR < by_print / by_side < FAR else by_print


def level_place(x, y, angle, size):
    """A place on the page -> the same place after the page was turned level."""
    a, cx, cy = math.radians(angle), size[0] / 2, size[1] / 2
    return cx + (x - cx) * math.cos(a) + (y - cy) * math.sin(a), cy - (x - cx) * math.sin(a) + (y - cy) * math.cos(a)


def look(image, page):
    """The page laid flat and brought to 200 dpi, with its tables, what is refused, and where the recognised lines lie on it."""
    zoom = scale(page, image.size)
    size = tuple(round(n * zoom) for n in image.size)
    image = image.resize(size, Image.BICUBIC) if size != image.size else image
    best, greys = None, shades(image)
    for flat in flatten(greys[0], page["tilt"]):
        quads = [[flat.place(x * zoom, y * zoom) for x, y in line["quad"]] for line in page["lines"]]
        print_ = np.zeros(size[::-1], bool)
        for quad in quads:
            xs, ys = [x for x, _ in quad], [y for _, y in quad]
            rim = 0.15 * (max(ys) - min(ys))
            print_[max(0, int(min(ys) + rim)):max(0, int(max(ys) - rim)) + 1, max(0, int(min(xs))):max(0, int(max(xs))) + 1] = True
        for grey in greys:
            dark, _ = ink(flat.picture(grey), DPI)
            darks = dark, np.ascontiguousarray(dark.T)
            (h, on_h), (v, on_v) = line_map(darks[0]), line_map(darks[1])
            ways = Way(darks[0], on_h, print_), Way(darks[1], on_v, print_.T)
            found, refused = [], []
            for part in parts(without_streaks(h, v), without_streaks(v, h)):
                got = solve(*part, ways, darks)
                found += got[0]
                refused += got[1]
            refused += rows_of_lines(h, [t["box"] for t in found + refused], MM)
            if best is None or sum(len(t["cells"]) for t in found) > sum(len(t["cells"]) for t in best["tables"]):
                best = {"tables": found, "refused": refused, "dark": dark, "flat": flat, "quads": quads}
        if best["tables"]:
            break
    return {**best, "image": best["flat"].picture(image.convert("RGB")), "angle": best["flat"].angle, "zoom": zoom}


# ---------- cells ----------

def plain(text):
    """What counts when two readings are compared."""
    return unicodedata.normalize("NFKC", "".join(text.split())).translate(str.maketrans("、。—–−·•一√", ",.---..-✓"))


def place(seen, page):
    """The recognised characters of every cell, each at its own place: table["inside"] = {cell: [character]}."""
    for table in seen["tables"]:
        table["inside"], (l, t, r, b) = defaultdict(list), table["box"]
        for index, (line, quad) in enumerate(zip(page["lines"], seen["quads"])):
            (ax, ay), (bx, by), (cx, cy), (dx, dy) = quad
            for c, f in zip(line["text"], line["at"]):
                x, y = (ax + dx) / 2 * (1 - f) + (bx + cx) / 2 * f, (ay + dy) / 2 * (1 - f) + (by + cy) / 2 * f
                if l <= x <= r and t <= y <= b and not c.isspace():
                    k = min(range(len(table["cells"])), key=lambda i: outside(table["cells"][i]["box"], x, y))
                    table["inside"][k].append({"c": c, "px": x, "py": y, "line": index})
    good = []
    for table in seen["tables"]:
        if why := sound(table, seen):
            seen["refused"].append({"box": table["box"], "why": why})
        else:
            good.append(table)
    seen["tables"] = good


def sound(table, seen):
    """Does the print agree with the grid? -> None, or why the table is refused. Cells next to a doubtful line are marked."""
    pieces = defaultdict(list)              # cell -> recognised lines in it
    for k, group in table["inside"].items():
        for index in sorted({c["line"] for c in group}):
            part = [c for c in group if c["line"] == index]
            pieces[k].append((min(c["px"] for c in part), max(c["px"] for c in part), statistics.mean(c["py"] for c in part), value("".join(c["c"] for c in part)) is not None))
    struck = set()
    for k, cell in enumerate(table["cells"]):
        cell["struck"], cell["worn"] = False, cell["worn"] and spread(cell, table["inside"].get(k, []), table)
        for index in {c["line"] for c in table["inside"].get(k, [])}:
            quad = seen["quads"][index]
            top, low = (quad[0][1] + quad[1][1]) / 2, (quad[2][1] + quad[3][1]) / 2
            if any(top + (low - top) * 0.3 < edge < low - (low - top) * 0.3 for edge in (cell["box"][1], cell["box"][3])):
                cell["struck"] = True
                struck.add(index)
    for index in {c["line"] for group in table["inside"].values() for c in group}:
        chars = sorted((c["px"], k, c["c"]) for k, group in table["inside"].items() for c in group if c["line"] == index)
        tall = seen["quads"][index][3][1] - seen["quads"][index][0][1]
        for (x, k, c), (x1, k1, c1) in zip(chars, chars[1:]):
            wide = [ord(n) > 0x2E7F for n in (c, c1)]
            here = [k_ for _, k_, _ in chars]
            if k != k1 and wide[0] == wide[1] and min(here.count(k), here.count(k1)) > 1 and x1 - x < 0.2 * tall * (2 + sum(wide)):     # one word in two cells
                struck.add(index)
                table["cells"][k]["struck"] = table["cells"][k1]["struck"] = True
    for k, cell in enumerate(table["cells"]):
        if pieces[k] and all(p[3] for p in pieces[k]) and lonely(cell, table):
            return "a figure in a cell that may be several cells"
    if len(struck) > 2:
        return "a line runs through the print"
    if idle(table):
        return "a line inside that divides nothing"
    # The same gap in the print of several cells: a line that has worn away between two rows or two columns.
    for way, span in (("row", "rowSpan"), ("col", "colSpan")):
        for n in range(table[way + "s"]):
            split = whole = 0
            for k, cell in enumerate(table["cells"]):
                if cell[way] != n or cell[span] != 1 or not pieces[k]:
                    continue
                if way == "row":
                    at = sorted(pieces[k], key=lambda p: p[2])
                    apart = any(b[2] - a[2] > (ROOM if a[3] and b[3] else 1.4 * ROOM) * MM for a, b in zip(at, at[1:]))
                else:
                    at = sorted(pieces[k])
                    apart = any(b[0] - a[1] > ROOM * MM and abs(b[2] - a[2]) < MM for a, b in zip(at, at[1:]))
                split, whole = split + apart, whole + 1
            if split >= 3 and split >= 0.6 * whole:
                return "a line may be missing between two %s" % ("rows" if way == "row" else "columns")
    return None


def idle(table):
    """An upright line that is missing in some rows, and where it is drawn both sides are empty: a stroke through empty rows."""
    owner = {(r, c): k for k, cell in enumerate(table["cells"]) for r in range(cell["row"], cell["row"] + cell["rowSpan"]) for c in range(cell["col"], cell["col"] + cell["colSpan"])}
    for col in range(1, table["cols"]):
        pairs = [(owner[r, col - 1], owner[r, col]) for r in range(table["rows"])]
        apart = [pair for pair in pairs if pair[0] != pair[1]]
        if len(apart) < len(pairs) and not any(table["inside"].get(k) for pair in apart for k in pair):
            return True
    return False


def lonely(cell, table):
    """A merged cell among cells that are not: the lines go on before and after it, only here one is missing."""
    r, c, r1, c1 = cell["row"], cell["col"], cell["row"] + cell["rowSpan"], cell["col"] + cell["colSpan"]
    if (r1 - r > 1) == (c1 - c > 1):
        return False
    plain_ = {(k["row"], k["col"]) for k in table["cells"] if k["rowSpan"] == k["colSpan"] == 1}
    around = [(q, n) for q in (r - 1, r1) for n in range(c, c1)] if c1 - c > 1 else [(n, q) for q in (c - 1, c1) for n in range(r, r1)]
    return all(place in plain_ for place in around)


def outside(box, x, y):
    return max(box[0] - x, x - box[2], 0) + max(box[1] - y, y - box[3], 0)


def rows_of(group, tall):
    """The rows of print in a cell, from top to bottom."""
    rows = []
    for c in sorted(group, key=lambda c: c["py"]):
        if rows and c["py"] - statistics.mean(x["py"] for x in rows[-1]) < 0.5 * tall:
            rows[-1].append(c)
        else:
            rows.append([c])
    return [sorted(row, key=lambda c: c["px"]) for row in rows]


def strip(seen, box, top, low):
    """One row of a cell alone, without the lines around it, as the recogniser wants it. None if there is no ink."""
    rim, tall = 0.45 * MM, low - top
    l, t, r, b = int(box[0] + rim), int(max(box[1] + rim, top)), int(box[2] - rim) + 1, int(min(box[3] - rim, low)) + 1
    if r - l < 3 or b - t < 3:
        return None
    columns = np.flatnonzero((seen["dark"][t:b, l:r] > 40).sum(axis=0) >= 2)
    if not len(columns):
        return None
    l, r = max(l, l + int(columns[0]) - 3), min(r, l + int(columns[-1]) + 4)
    part = seen["image"].crop((l, t, r, b))
    paper = tuple(int(n) for n in np.percentile(np.asarray(part).reshape(-1, 3), 75, axis=0))
    side = int(0.25 * tall)
    whole = Image.new("RGB", (r - l + 2 * side, int(tall)), paper)
    whole.paste(part, (side, t - int(top)))
    return whole.resize((max(16, min(3200, math.ceil(48 * whole.width / whole.height))), 48), Image.BICUBIC)


def bar(inked):
    """The share of the ink that lies in one level stroke as long as a dash; 0 if there is no such stroke."""
    rows, high = inked.sum(axis=1), int(MM)
    if inked.sum() < 0.2 * MM * MM or len(rows) < high:
        return 0.0
    bands = np.convolve(rows, np.ones(high, int), "valid")
    top = int(np.argmax(bands))
    columns = np.flatnonzero(inked[top:top + high].any(axis=0))
    long = max((len(run) for run in np.split(columns, np.flatnonzero(np.diff(columns) > 2) + 1)), default=0)
    return float(bands[top] / inked.sum()) if 1.5 * MM <= long <= 8 * MM else 0.0


def twice(seen, page, spell_all):
    """Both readings of every cell. cell: "first", "second", "sure" (the lower confidence of the two), "across"."""
    waiting, homes, unread = [], defaultdict(set), seen["dark"].copy()
    for quad in seen["quads"]:
        xs, ys = [x for x, _ in quad], [y for _, y in quad]
        unread[max(0, int(min(ys)) - 2):max(0, int(max(ys)) + 3), max(0, int(min(xs)) - 2):max(0, int(max(xs)) + 3)] = 0
    for table in seen["tables"]:
        for k, group in table["inside"].items():
            for c in group:
                homes[c["line"]].add((id(table), k))
        for k, cell in enumerate(table["cells"]):
            group, box = table["inside"].get(k, []), cell["box"]
            heights = [seen["quads"][c["line"]][3][1] - seen["quads"][c["line"]][0][1] for c in group]
            tall = statistics.median(heights) if heights else 0
            rows = rows_of(group, tall)
            cell["first"] = "\n".join("".join(c["c"] for c in row) for row in rows)
            cell["sure"] = min((page["lines"][c["line"]]["score"] for c in group), default=1.0)
            cell["across"] = any(len(homes[c["line"]]) > 1 for c in group)
            cell["stamp"] = any(page["lines"][c["line"]].get("stamp") for c in group)
            rim = int(0.7 * MM)
            inner = slice(int(box[1]) + rim, int(box[3]) - rim), slice(int(box[0]) + rim, int(box[2]) - rim)
            ground = 45 + (float(np.median(seen["dark"][inner])) if seen["dark"][inner].size else 0)      # the cell itself may be shaded
            left, inked = unread[inner] > ground, seen["dark"][inner] > ground
            cell["left"] = float(left.sum()) / MM / MM
            spans = [(statistics.mean(c["py"] for c in row) - tall / 2, statistics.mean(c["py"] for c in row) + tall / 2) for row in rows]
            if not rows and cell["left"] > SPECK:     # print that was not found at all
                ys = np.flatnonzero(left.sum(axis=1) >= 2)
                if len(ys):
                    top, low = box[1] + rim + ys[0], box[1] + rim + ys[-1]
                    more = max(1.0 * MM, 0.2 * (low - top))
                    spans = [(top - more, low + more)]
            cell["bar"] = bar(inked)
            for n, span in enumerate(spans):
                picture = strip(seen, box, *span)
                if picture is not None:
                    waiting.append((cell, n, picture))
            cell["second"] = [""] * len(spans)
    for (cell, n, _), (text, _, sure) in zip(waiting, spell_all([w[2] for w in waiting])):
        cell["second"][n] = "".join(text).strip()
        cell["sure"] = min(cell["sure"], sure)
    for table in seen["tables"]:
        for cell in table["cells"]:
            cell["second"] = "\n".join(cell["second"])
        # The place of a character within a line is only estimated. If the cells read alone give the same characters as the line
        # that runs over them, the readings agree, and the cells say where they belong.
        for index in {c["line"] for group in table["inside"].values() for c in group}:
            ks = sorted(k for owner, k in homes[index] if owner == id(table))
            here, alone = [table["cells"][k] for k in ks], all({c["line"] for c in table["inside"][k]} == {index} for k in ks)
            if len(here) == len(homes[index]) > 1 and alone and plain("".join(c["second"] for c in here)) == plain("".join(page["lines"][index]["text"])):
                for cell in here:
                    cell["first"], cell["across"] = cell["second"], False


# ---------- what is certain ----------

NUMBER = re.compile(r"[¥$]?[+\-(]?[¥$]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?%?\)?")
TWINS = re.compile(r"[A-Za-z][0O]|[0O][A-Za-z]|[A-Z][1lI](?![a-z])|\d[OolI]|[OolI]\d")   # PO or P0?
CODE = re.compile(r"(?=[A-Za-z0-9./-]*[A-Za-z])(?=[A-Za-z0-9./-]*[0-9-])[A-Za-z0-9./-]*[IlO]|[ΦφØ⌀]")          # HS-1T or HS-IT?
SPECKLED = re.compile(r"[.,:;][.,:;-]|^[.,:;'`·•*]|[.,;'`·•*]$|[\u4e00-\u9fff][.'`]")
DASHES = set("-_~一二.,:'`")    # how a single level stroke is read, with a speck beside it
TICKS, TOTAL = set("✓x"), re.compile("合计|总计|小计|共计|总额|Total", re.I)


def value(text):
    text = plain(text)
    return float(re.sub(r"[^\d.\-]", "", text)) if NUMBER.fullmatch(text) else None


def decimals(text):
    return len(text.rstrip("%)").partition(".")[2])


def shape(text):
    """7/12 and 10/3 have one form, 717 another."""
    text = plain(text)
    if NUMBER.fullmatch(text):
        return "n%" if text.endswith("%") else "n"
    return re.sub(r"[\u4e00-\u9fff]+", "字", re.sub(r"[A-Za-z]+", "A", re.sub(r"\d+", "9", text)))


def unlike(shapes, share=0.7, least=4):
    """Of {place: form} the places that differ from the form most others have, those before the first of that form left out."""
    if not shapes:
        return []
    usual, count = Counter(shapes.values()).most_common(1)[0]
    if count < least or len(usual) == 1 and usual not in "n字":      # a column of ticks has other signs as well
        return []
    first = min(k for k, form in shapes.items() if form == usual)
    body = {k: form for k, form in shapes.items() if k > first}
    odd = [k for k, form in body.items() if form != usual and not ("字" in form and usual in ("字", "n", "n%"))]
    return odd if count >= share * (len(body) + 1) else []


def dashes(table):
    """A single level stroke alone in a cell is a dash, unless its column or row counts with the Chinese figures one, two, three."""
    counts = {(way, cell[way]) for cell in table["cells"] for way in ("row", "col") if cell["first"] in ("二", "三") and cell["bar"] < 0.8}
    for cell in table["cells"]:
        both = set(plain(cell["first"] + cell["second"]))
        cell["dash"] = cell["bar"] >= 0.8 and bool(both) and both <= DASHES and not counts & {("row", cell["row"]), ("col", cell["col"])}


def judge(table):
    """Chooses the text of every cell and writes down why a person should look at it."""
    dashes(table)
    for cell in table["cells"]:
        first, second = cell["first"], cell["second"]
        why = cell["check"] = []
        if cell["dash"]:
            cell["text"] = "—"
            if cell["bar"] < 0.9 or cell["struck"] or cell["worn"]:
                why.append("easily mistaken")
            continue
        cell["text"] = "○" if first in ("O", "o", "〇") else first
        if plain(first) != plain(second):
            why.append("read differently the second time: " + second.replace("\n", " "))
            # Where a line of print ran over a border, the second reading was right in 37 of 40 cells of the known pages and the
            # first in none. Elsewhere it is hardly better than the first, so that one stays. Either way the cell is marked.
            if cell["across"] or not first and cell["sure"] >= LOW and (cell["bar"] >= 0.8 or plain(second) not in ALIKE):
                cell["text"] = second
        if not cell["text"] and cell["bar"] >= 0.8:
            cell["text"] = "—"
            why.append("easily mistaken")
        parts, text = [p for p in re.split(r"\s", cell["text"]) if p], plain(cell["text"])
        if cell["sure"] < SURE:
            why.append("not sure")
        if cell["struck"]:
            why.append("a line through the print")
        if cell["worn"]:
            why.append("may be several cells")
        if cell["stamp"]:
            why.append("a stamp over the print")
        if cell["left"] > SPECK:
            why.append("something was not read")
        if any(odd_figure(p) or re.search(r"(^|\D)[.,:]\d", p) or SPECKLED.search(plain(p)) for p in parts):
            why.append("not written like this")
        if len(parts) > 1 and sum(value(p) is not None for p in parts) > 1:
            why.append("several figures")
        if TWINS.search(text) or CODE.search(text):
            why.append("a letter or a figure")
        if len(text) == 1 and not text.isdigit() and (text in ALIKE or text.isascii() and text not in TICKS):
            why.append("easily mistaken")
        cell["check"] = list(dict.fromkeys(why))
    compare(table)


def scribbles(table, mark):
    """A signature is read as a few letters. Letters that stand nowhere else in the table, and what else is written by hand in
    their column, get a mark."""
    texts = Counter(plain(cell["text"]) for cell in table["cells"] if not cell["check"])
    found = defaultdict(int)
    for cell in table["cells"]:
        text = plain(cell["text"])
        if re.fullmatch(r"[A-Za-z]{1,5}", text) and text.lower() not in TICKS and texts[text] < 3:
            mark(cell, "may be a signature")
            found[cell["col"]] += 1
    for cell in table["cells"]:
        if found[cell["col"]] >= 2 and cell["text"] and cell["row"] and not cell["dash"] and len(plain(cell["text"])) <= 5:
            mark(cell, "may be a signature")


def compare(table):
    """A cell against its column and its row."""
    columns = defaultdict(dict)
    for cell in table["cells"]:
        if cell["colSpan"] == cell["rowSpan"] == 1 and cell["text"] and not cell["dash"]:
            columns[cell["col"]][cell["row"]] = cell
    figures = {}

    def mark(cell, why):
        if why not in cell["check"]:
            cell["check"].append(why)
    for col, column in columns.items():
        known = figures[col] = {r: v for r, c in column.items() if (v := value(c["text"])) is not None}
        if len(known) >= 4 and len(known) >= 0.7 * (len(column) - 1):
            for r, c in column.items():
                if r not in known and r > min(known):
                    mark(c, "no figure in a column of figures")
            usual, count = Counter(decimals(plain(column[r]["text"])) for r in known).most_common(1)[0]
            if count >= 0.75 * len(known):
                for r in known:
                    if decimals(plain(column[r]["text"])) != usual:
                        mark(column[r], "written unlike the others in its column")
            step, count = Counter(v - r for r, v in known.items()).most_common(1)[0]
            if count >= 0.7 * len(known):              # 1, 2, 3, ...
                for r, v in known.items():
                    if v - r != step:
                        mark(column[r], "out of the count")
        shapes = {r: shape(c["text"]) for r, c in column.items()}
        for r in unlike(shapes):
            mark(column[r], "written unlike the others in its column")
        if sum(plain(c["text"]) in TICKS for c in column.values()) >= 2:
            for c in column.values():
                if len(plain(c["text"])) == 1 and plain(c["text"]) not in TICKS:
                    mark(c, "easily mistaken")
    for row in range(table["rows"]):
        cells = {col: column[row] for col, column in columns.items() if row in column}
        for col in unlike({col: shape(c["text"]) for col, c in cells.items()}, 0.8, 5):
            if sum(shape(c["text"]) == shape(cells[col]["text"]) for c in columns[col].values()) < 3:     # a column may have a form of its own
                mark(cells[col], "written unlike the others in its row")
    scribbles(table, mark)
    # Columns that multiply or add up in most rows: where they do not, one of the three figures is wrong.
    for a, b, c in itertools.permutations(figures, 3):
        for op in (float.__mul__, float.__add__):
            if a > b:
                continue
            rows = [r for r in figures[c] if figures[a].get(r) and figures[b].get(r)]
            wrong = [r for r in rows if abs(op(figures[a][r], figures[b][r]) - figures[c][r]) > 0.51 * 10 ** -decimals(plain(columns[c][r]["text"]))]
            if len(rows) - len(wrong) >= max(3, 0.7 * len(rows)):
                for r in wrong:
                    for col in (a, b, c):
                        mark(columns[col][r], "does not agree with its row")
    # A total that would be right if one character of one figure were another one.
    totals = [c["row"] for c in table["cells"] if TOTAL.search(c["text"])]
    for col, known in figures.items():
        for row in totals:
            above = {r: v for r, v in known.items() if r < row and r not in totals}
            if row not in known or len(above) < 2 or abs(rest := known[row] - sum(above.values())) < 0.006:
                continue
            for r, v in [*above.items(), (row, known[row])]:
                text = plain(columns[col][r]["text"])
                wanted = "%.*f" % (max(decimals(text), decimals(plain(columns[col][row]["text"]))), v + rest if r != row else v - rest)
                if near(re.sub(r"[^\d.]", "", text), wanted):
                    mark(columns[col][r], "the column does not add up")


def near(a, b):
    """Two texts that differ in one character, or by one that is missing."""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    a, b = sorted((a, b), key=len)
    return len(b) - len(a) == 1 and any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def output(seen, turned=0):
    zoom = seen["zoom"]
    box = lambda b: [round(float(n) / zoom, 1) for n in b]
    return {"tilt": round(seen["angle"], 2), "turned": turned,
            "tables": [{"box": box(t["box"]), "rows": t["rows"], "cols": t["cols"], "doubt": [],
                        "cells": [{**{n: c[n] for n in ("row", "col", "rowSpan", "colSpan", "text", "check")}, "box": box(c["box"])} for c in t["cells"]]} for t in seen["tables"]],
            "refused": [{"box": box(r["box"]), "why": r["why"]} for r in seen["refused"]]}


# ---------- command ----------

def upright(eyes, image):
    """The page turned the right way up, what the recogniser sees on it, and by how many degrees it was turned."""
    page = eyes.page(image)
    turned = page["turned"]
    if turned:
        image = image.rotate(turned, expand=True)
        page = eyes.page(image)
    return image, page, turned


def read_page(eyes, image, page=None):
    """The whole way for one page image. `page`: what the recogniser saw, if that is known already."""
    turned = 0
    if page is None:
        image, page, turned = upright(eyes, image)
    seen = look(image, page)
    place(seen, page)
    twice(seen, page, eyes.spell_all)
    for table in seen["tables"]:
        judge(table)
    return output(seen, turned)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    command = parser.add_subparsers(dest="command", required=True).add_parser("read")
    command.add_argument("images"), command.add_argument("out"), command.add_argument("--text")
    args = parser.parse_args()
    sys.path.insert(0, os.environ.get("RUYI_SCAN_TEXT") or str(Path(__file__).resolve().parents[2] / "scan-text"))
    from ruyi_scan_text import see
    eyes, known = see.make(), json.loads(Path(args.text).read_text("utf-8"))["pages"] if args.text else {}
    out = {"recognised": "PP-OCRv6 small, every cell twice", "pages": {}}
    for path in sorted(p for p in Path(args.images).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")):
        started = time.perf_counter()
        with Image.open(path) as image:
            image = image.convert("L" if image.mode in ("1", "L", "I;16") else "RGB")
        try:
            result = read_page(eyes, image, known.get(path.stem))
        except Exception as exc:                       # one bad page must not take the others with it
            result = {"tilt": 0, "tables": [], "refused": [{"box": [0, 0, *image.size], "why": "failed: %s: %s" % (type(exc).__name__, exc)}]}
        out["pages"][path.stem] = {**result, "seconds": round(time.perf_counter() - started, 1)}
        print(path.stem, len(result["tables"]), "read,", len(result["refused"]), "refused", out["pages"][path.stem]["seconds"], "s", flush=True)
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
