"""Tables with ruling lines from scans: close the grid, read every cell twice, mark what is not certain.

    python tables.py read <folder of page images> <out.json> [--text recognised.json]

The lines come from table_lines.py, the characters from the scan-text component (folder in RUYI_SCAN_TEXT, its two models in
RUYI_SCAN_TEXT_DETECT and RUYI_SCAN_TEXT_READ). A table whose grid is not certain is refused with a reason. Every cell has a
"check": empty, or why a person should look at it. No reading is chosen silently: where the two readings differ, the cell says so.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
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
from table_lines import ALIKE, cluster, ink, level_lines, light_lines, rims, rows_of_lines, running_mean, runs, shades  # noqa: E402

DPI, LONG = 200, 297.0       # every page is brought to 200 dpi: its long side is taken as A4 ...
PRINT, FAR = 5.8, 1.6        # ... unless the print, usually so many mm high with its margin, says it is this many times off
MM = DPI / 25.4
MEET = 1.2                   # mm: two lines that come this close meet
NARROW = 2.5                 # mm: no row of print fits between two lines this close
RIDGE = 16                   # of 255: how much darker than both sides a line has to be, over 1.5 mm
THERE, MISSING = 0.6, 0.2    # share of a border that is drawn: a line, no line, and refused in between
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


def line_map(dark):
    """Level lines [(y, x0, x1)] and the pixels that belong to one, also where it is broken or faint."""
    lines = level_lines(dark, MM) + light_lines(dark, MM)
    edges = rims(dark, MM, lines)
    drawn = ridge(dark)
    for y, a, b in lines + edges:
        drawn[max(0, y - 1):y + 2, a:b] = True
    return lines + edges, drawn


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
    """Of the crossing lines that end on one of two close lines, the share that goes on to the other. `dark` lies so that the
    crossing lines run down it."""
    gap = slice(int(place_a) + 3, max(int(place_a) + 4, int(place_b) - 2))
    here = [x for x, a, b in crossing if min(abs(a - place_b), abs(b - place_a), abs(a - place_a), abs(b - place_b)) < MEET * MM or a < place_a and b > place_b]
    here = cluster(here, 0.5 * MM)
    line = lambda x: dark[:, max(0, int(x) - 1):int(x) + 2].max(axis=1)
    return [float(line(x)[gap].min()) > 0.4 * float(np.median(line(x)[max(0, gap.start - 40):gap.stop + 40])) for x in here]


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
            if goes and all(goes):
                places[i:i + 2] = [a if long[0] >= long[1] else b]
            elif sum(goes) <= 0.1 * len(goes):
                cuts.append(i)
                i += 1
            else:
                return places, None
    return places, cuts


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
                if half[0] and half[1]:
                    got = solve(*half, ways, darks, touched | {(way, 0 if after else 1)})
                    out[0].extend(got[0]), out[1].extend(got[1])
            return out
    if len(ys) < 3 or len(xs) < 3:
        return no("a frame, no table")
    rows, cols = len(ys) - 1, len(xs) - 1
    # Lines that go on beyond the outer border belong to a row or column that is not closed there.
    side = 3.2 * MM
    beyond = []
    for w, lines, places, ends in ((0, h, ys, xs), (1, v, xs, ys)):
        beyond += [[ways[w].share(local(lines, p, e, e + side), e, e + side) for p in places] for last, e in enumerate((ends[0] - side, ends[-1])) if (1 - w, last) not in touched]
    across = [[ways[0].share(local(h, ys[r], xs[c], xs[c + 1]), xs[c], xs[c + 1]) for c in range(cols)] for r in range(rows + 1)]
    down = [[ways[1].share(local(v, xs[c], ys[r], ys[r + 1]), ys[r], ys[r + 1]) for c in range(cols + 1)] for r in range(rows)]
    if any(sum(share > THERE for share in edge) > 1 for edge in beyond) or min(across[0] + across[rows] + [n for row in down for n in (row[0], row[cols])]) < THERE:
        return no("not closed on all sides")
    if any(MISSING < share < THERE for row in across + down for share in row):
        return no("a border that is neither there nor missing")
    cells = fields(rows, cols, across, down)
    if cells is None:
        return no("a cell that is no rectangle")
    for cell in cells:
        r, c, r1, c1 = cell["row"], cell["col"], cell["row"] + cell["rowSpan"], cell["col"] + cell["colSpan"]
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
    """The page made level and brought to 200 dpi, with its tables, what is refused, and where the recognised lines lie on it."""
    zoom = scale(page, image.size)
    size = tuple(round(n * zoom) for n in image.size)
    image = image.resize(size, Image.BICUBIC) if size != image.size else image
    flat = lambda picture, angle: picture.rotate(angle, resample=Image.BICUBIC, fillcolor=255 if picture.mode == "L" else (255, 255, 255)) if angle else picture
    angle, best = None, None
    for grey in shades(image):
        if angle is None:
            angle = page["tilt"] + lean(ink(flat(grey, page["tilt"]), DPI)[0])
            quads = [[level_place(x * zoom, y * zoom, angle, size) for x, y in line["quad"]] for line in page["lines"]]
            print_ = np.zeros(size[::-1], bool)
            for quad in quads:
                xs, ys = [x for x, _ in quad], [y for _, y in quad]
                rim = 0.15 * (max(ys) - min(ys))
                print_[max(0, int(min(ys) + rim)):max(0, int(max(ys) - rim)) + 1, max(0, int(min(xs))):max(0, int(max(xs))) + 1] = True
        dark, _ = ink(flat(grey, angle), DPI)
        darks = dark, np.ascontiguousarray(dark.T)
        (h, on_h), (v, on_v) = line_map(darks[0]), line_map(darks[1])
        ways = Way(darks[0], on_h, print_), Way(darks[1], on_v, print_.T)
        found, refused = [], []
        for part in parts(h, v):
            got = solve(*part, ways, darks)
            found += got[0]
            refused += got[1]
        refused += rows_of_lines(h, [t["box"] for t in found + refused], MM)
        if best is None or sum(len(t["cells"]) for t in found) > sum(len(t["cells"]) for t in best["tables"]):
            best = {"tables": found, "refused": refused, "dark": dark}
    return {**best, "image": flat(image.convert("RGB"), angle), "quads": quads, "angle": angle, "zoom": zoom}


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


def twice(seen, page, spell_all):
    """Both readings of every cell. cell: "first", "second", "sure" (the lower confidence of the two), "across"."""
    waiting, homes = [], defaultdict(set)
    for table in seen["tables"]:
        for k, group in table["inside"].items():
            for c in group:
                homes[c["line"]].add((id(table), k))
        unread = seen["dark"].copy()
        for quad in seen["quads"]:
            xs, ys = [x for x, _ in quad], [y for _, y in quad]
            unread[max(0, int(min(ys)) - 2):max(0, int(max(ys)) + 3), max(0, int(min(xs)) - 2):max(0, int(max(xs)) + 3)] = 0
        table["dark"] = unread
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
            left = unread[int(box[1]) + rim:int(box[3]) - rim, int(box[0]) + rim:int(box[2]) - rim] > 45
            cell["left"] = float(left.sum()) / MM / MM
            spans = [(statistics.mean(c["py"] for c in row) - tall / 2, statistics.mean(c["py"] for c in row) + tall / 2) for row in rows]
            if not rows and cell["left"] > SPECK:     # print that was not found at all
                ys = np.flatnonzero(left.sum(axis=1) >= 2)
                if len(ys):
                    top, low = box[1] + rim + ys[0], box[1] + rim + ys[-1]
                    more = max(1.0 * MM, 0.2 * (low - top))
                    spans = [(top - more, low + more)]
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


# ---------- what is certain ----------

NUMBER = re.compile(r"[¥￥$]?[+\-(]?[¥￥$]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?%?\)?")
MARKS = set("✓√×xXvV✗✕")
TWINS = re.compile(r"[A-Za-z][0O]|[0O][A-Za-z]|[A-Za-z][1lI](?![a-z])|\d[OolI]|[OolI]\d")   # PO or P0?


def value(text):
    text = plain(text)
    return float(re.sub(r"[^\d.\-]", "", text)) if NUMBER.fullmatch(text) else None


def judge(table):
    """Chooses the text of every cell and writes down why a person should look at it."""
    for cell in table["cells"]:
        first, second = cell["first"], cell["second"]
        why = cell["check"] = []
        cell["text"] = first
        if plain(first) != plain(second):
            why.append("read differently the second time: " + second.replace("\n", " "))
            if not first or cell["across"]:
                cell["text"] = second
        parts = [p for p in re.split(r"\s", cell["text"]) if p]
        if cell["sure"] < LOW:
            why.append("not sure")
        if cell["stamp"]:
            why.append("a stamp over the print")
        if cell["left"] > SPECK:
            why.append("something was not read")
        if any(odd_figure(p) or re.search(r"(^|\D)[.,:]\d|\d[.,:]$", p) for p in parts):
            why.append("no figure is written like this")
        if len(parts) > 1 and sum(value(p) is not None for p in parts) > 1:
            why.append("several figures")
        if TWINS.search(cell["text"]):
            why.append("a letter or a figure")
        if cell["text"] in ALIKE and not cell["text"].isdigit():
            why.append("easily mistaken")


def output(seen):
    zoom = seen["zoom"]
    box = lambda b: [round(float(n) / zoom, 1) for n in b]
    return {"tilt": round(seen["angle"], 2),
            "tables": [{"box": box(t["box"]), "rows": t["rows"], "cols": t["cols"], "doubt": [],
                        "cells": [{**{n: c[n] for n in ("row", "col", "rowSpan", "colSpan", "text", "check")}, "box": box(c["box"])} for c in t["cells"]]} for t in seen["tables"]],
            "refused": [{"box": box(r["box"]), "why": r["why"]} for r in seen["refused"]]}
