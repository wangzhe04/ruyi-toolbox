"""Tables with ruling lines, without a model: find the lines, close the grid, put the recognised characters into the cells.

    python table_lines.py read  <images> <recognised.json> <out.json>          recognised.json comes from scan_text.py
    python table_lines.py score <corpus> <out.json> [--json table.json] [--show 20]
    python table_lines.py look  <image.png> <out.png>                          draws what was found

A table counts only if it is closed on all four sides and has at least one line inside in each direction. Everything else is
refused with a reason: a table without vertical lines, an open side, a cell that is no rectangle. A border that is neither
clearly there nor clearly missing makes the table doubtful; the user would be told, no guess is made.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import statistics
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark import normalize, read_json  # noqa: E402
from scan_text import characters, read_block, tilt  # noqa: E402

# All lengths in millimetres on the page.
WINDOW, SIDE = 5.0, 1.0      # a line is darker than its two sides, averaged along this window
SHORTEST, GAP = 5.0, 1.5     # shorter strokes are letters; a scan may break a line this far
SNAP = 1.2                   # two lines meet, or are the same line, within this distance
THERE, MISSING = 0.75, 0.25  # covered share of a border: a line, no line, and doubtful in between
STRAIGHT = 0.8               # a line is there, with paper beside it, along this share of its length
FAINT = 24                   # of 255: how much darker than its sides a line has to be


# ---------- lines ----------

def running_mean(a, n):
    """Mean of n neighbours along the last axis, same shape."""
    n |= 1
    pad = np.pad(a, [(0, 0)] * (a.ndim - 1) + [(n // 2 + 1, n // 2)], mode="edge")
    total = np.cumsum(pad, axis=-1, dtype=np.float64)
    return ((total[..., n:] - total[..., :-n]) / n).astype(np.float32)


def runs(flags):
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def level_lines(dark, mm):
    """Horizontal lines of a page (rows of `dark`): [(y, x0, x1)]. For vertical ones the page is handed over transposed."""
    along = running_mean(dark, int(WINDOW * mm))
    side = max(2, int(SIDE * mm))
    above, below = np.full_like(along, 255), np.full_like(along, 255)
    above[side:], below[:-side] = along[:-side], along[side:]
    above[:side], below[-side:] = 0, 0
    mask = along - np.maximum(above, below) > FAINT
    # Runs that touch from row to row are one line.
    groups, open_runs = [], []
    for y in range(mask.shape[0]):
        now = []
        for x0, x1 in runs(mask[y]):
            if x1 - x0 < SHORTEST * mm / 2:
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
        if max(weight) - min(weight) > 2.5 * mm:
            continue   # a dark block, not a line
        # The window has washed out the ends: look at the thin strip itself.
        reach = int(WINDOW * mm)
        a, b = max(0, x0 - reach), min(dark.shape[1], x1 + reach)
        strip = running_mean(dark[max(0, y - 2):y + 3, a:b].max(axis=0)[None, :], 5)[0]
        solid = strip > max(FAINT, 0.45 * float(np.median(strip[max(0, x0 - a):max(1, x1 - a)])))
        # Paper on both sides: that is what tells a line from the strokes of a row of letters.
        beside = np.minimum(dark[max(0, y - side - 1):max(1, y - side + 2), a:b].max(axis=0), dark[y + side - 1:y + side + 2, a:b].max(axis=0) if y + side - 1 < dark.shape[0] else 0)
        clear = running_mean(((strip - beside) > FAINT).astype(np.float32)[None, :], int(SHORTEST * mm))[0]
        pieces = []
        for s, e in runs(solid):
            if pieces and s - pieces[-1][1] <= GAP * mm:
                pieces[-1][1] = e
            else:
                pieces.append([s, e])
        lines += [(y, a + s, a + e) for s, e in pieces if e - s >= SHORTEST * mm and solid[s:e].mean() >= STRAIGHT and clear[s:e].mean() >= STRAIGHT]
    return lines


def page_lines(image, dpi):
    grey = np.asarray(image.convert("L"), dtype=np.float32)
    mm = dpi / 25.4
    paper = running_mean(running_mean(grey, int(12 * mm)).T, int(12 * mm)).T      # shading of the scan
    dark = np.clip(np.maximum(paper, float(np.percentile(grey, 70))) - grey, 0, 255)
    return level_lines(dark, mm), level_lines(np.ascontiguousarray(dark.T), mm), mm


# ---------- grid ----------

def cluster(values, reach):
    out = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= reach:
            out[-1].append(v)
        else:
            out.append([v])
    return [statistics.mean(group) for group in out]


def covered(segments, start, end):
    """Share of [start, end] that the segments cover."""
    hit = np.zeros(max(1, int(round(end - start))), dtype=bool)
    for a, b in segments:
        hit[max(0, int(round(a - start))):max(0, int(round(b - start)))] = True
    return float(hit.mean())


def tables(level, upright, mm):
    """[{"box", "rows", "cols", "cells": [{row, col, rowSpan, colSpan, box}], "doubt": [...]}] and what was refused and why."""
    reach = SNAP * mm
    nodes = [("h", *line) for line in level] + [("v", *line) for line in upright]
    group = list(range(len(nodes)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    for i, (kind, y, x0, x1) in enumerate(nodes):
        if kind != "h":
            continue
        for j, (other, x, y0, y1) in enumerate(nodes):
            if other == "v" and x0 - reach <= x <= x1 + reach and y0 - reach <= y <= y1 + reach:
                group[root(i)] = root(j)
    members = defaultdict(list)
    for i in range(len(nodes)):
        members[root(i)].append(nodes[i])
    found, refused = [], []
    for part in members.values():
        h, v = [n[1:] for n in part if n[0] == "h"], [n[1:] for n in part if n[0] == "v"]
        box = [min([a for _, a, _ in h] + [x for x, _, _ in v]), min([y for y, _, _ in h] + [a for _, a, _ in v]),
               max([b for _, _, b in h] + [x for x, _, _ in v]), max([y for y, _, _ in h] + [b for _, _, b in v])]
        if not v or not h:
            continue
        ys, xs = cluster([y for y, _, _ in h], reach), cluster([x for x, _, _ in v], reach)
        # A stroke of a letter that touches a border must not become a row of its own: a line has to reach from one crossing
        # line to the next at least once.
        at = lambda lines, place: [(a, b) for p, a, b in lines if abs(p - place) <= reach]
        for _ in range(2):
            xs = [x for x in xs if any(covered(at(v, x), a, b) >= THERE for a, b in zip(ys, ys[1:]))]
            ys = [y for y in ys if any(covered(at(h, y), a, b) >= THERE for a, b in zip(xs, xs[1:]))]
        if len(ys) < 3 or len(xs) < 3:
            refused.append({"box": box, "why": "no lines inside in both directions"})
            continue
        rows, cols, doubt = len(ys) - 1, len(xs) - 1, []

        def border(share, where):
            if MISSING < share < THERE:
                doubt.append(where)
            return share >= (THERE + MISSING) / 2
        # Lines that stick out belong to a column or row whose outer border is missing. Without it that part would be lost.
        if box[0] < xs[0] - 2 * reach or box[1] < ys[0] - 2 * reach or box[2] > xs[-1] + 2 * reach or box[3] > ys[-1] + 2 * reach:
            refused.append({"box": box, "why": "not closed on all sides"})
            continue
        across = [[border(covered(at(h, ys[r]), xs[c], xs[c + 1]), ["row", r, c]) for c in range(cols)] for r in range(rows + 1)]
        down = [[border(covered(at(v, xs[c]), ys[r], ys[r + 1]), ["col", r, c]) for c in range(cols + 1)] for r in range(rows)]
        if not (all(across[0]) and all(across[rows]) and all(row[0] and row[cols] for row in down)):
            refused.append({"box": box, "why": "not closed on all sides"})
            continue
        # Fields without a line between them are one cell.
        cell = {(r, c): (r, c) for r in range(rows) for c in range(cols)}

        def head(k):
            while cell[k] != k:
                k = cell[k]
            return k
        for r in range(rows):
            for c in range(cols):
                if c + 1 < cols and not down[r][c + 1]:
                    a, b = sorted((head((r, c)), head((r, c + 1))))
                    cell[b] = a
                if r + 1 < rows and not across[r + 1][c]:
                    a, b = sorted((head((r, c)), head((r + 1, c))))
                    cell[b] = a
        fields = defaultdict(list)
        for k in cell:
            fields[head(k)].append(k)
        cells, crooked = [], False
        for keys in fields.values():
            r0, r1, c0, c1 = min(k[0] for k in keys), max(k[0] for k in keys), min(k[1] for k in keys), max(k[1] for k in keys)
            crooked |= len(keys) != (r1 - r0 + 1) * (c1 - c0 + 1)
            cells.append({"row": r0, "col": c0, "rowSpan": r1 - r0 + 1, "colSpan": c1 - c0 + 1, "box": [xs[c0], ys[r0], xs[c1 + 1], ys[r1 + 1]]})
        if crooked:
            refused.append({"box": box, "why": "a cell that is no rectangle"})
            continue
        found.append({"box": [xs[0], ys[0], xs[-1], ys[-1]], "rows": rows, "cols": cols, "cells": sorted(cells, key=lambda k: (k["row"], k["col"])), "doubt": doubt})
    return found, refused


# ---------- page ----------

def read_page(path, dpi, page):
    with Image.open(path) as image:
        image = image.convert("L")
        angle = tilt(image)
        if abs(angle) >= 0.1:
            image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
        width, height = image.size
        found, refused = tables(*page_lines(image, dpi))
    a, cx, cy = math.radians(angle) if abs(angle) >= 0.1 else 0.0, width / 2, height / 2
    chars = characters(page["lines"])
    for c in chars:   # onto the level page
        dx, dy = c["x"] - cx, c["y"] - cy
        c["px"], c["py"] = cx + dx * math.cos(a) + dy * math.sin(a), cy - dx * math.sin(a) + dy * math.cos(a)
    for table in found:
        table["outside"] = 0
        inside = defaultdict(list)
        for c in chars:
            l, t, r, b = table["box"]
            if not (l <= c["px"] <= r and t <= c["py"] <= b):
                continue
            k = next((i for i, cell in enumerate(table["cells"]) if cell["box"][0] <= c["px"] <= cell["box"][2] and cell["box"][1] <= c["py"] <= cell["box"][3]), None)
            if k is None:
                table["outside"] += 1
            else:
                inside[k].append(c)
        # A recognised line that runs across a border was not read cell by cell.
        homes = defaultdict(set)
        for k, group in inside.items():
            for c in group:
                homes[c["line"]].add(k)
        table["across"] = sum(len(v) > 1 for v in homes.values())
        for k, cell in enumerate(table["cells"]):
            group = inside.get(k, [])
            tall = statistics.median([abs(page["lines"][c["line"]]["quad"][3][1] - page["lines"][c["line"]]["quad"][0][1]) for c in group]) if group else 1
            cell["text"] = read_block(group, tall)
            cell["box"] = [round(v, 1) for v in cell["box"]]
        table["box"] = [round(v, 1) for v in table["box"]]
    return {"tilt": round(angle, 2), "tables": found, "refused": refused}


def read(args):
    recognised = read_json(args.recognised)
    out = {"recognised": Path(args.recognised).name, "pages": {}}
    for key, page in recognised["pages"].items():
        out["pages"][key] = read_page(Path(args.images) / (key + ".png"), recognised["images"]["dpi"], page)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(len(out["pages"]), "pages,", sum(len(p["tables"]) for p in out["pages"].values()), "tables,", sum(len(p["refused"]) for p in out["pages"].values()), "refused")


# ---------- score ----------

def score(args):
    corpus, result = Path(args.corpus), read_json(args.out)
    manifest = {p["id"]: p for p in read_json(corpus / "manifest.json")["pages"]}
    lined = set(args.lined)       # pages whose table has vertical lines: from the generator, not from the picture
    kinds, faults = defaultdict(Counter), []
    for key, page in result["pages"].items():
        truth = read_json(corpus / manifest[key]["annotation"])
        gold = [b for b in truth["blocks"] if b.get("cell")]
        k = kinds[manifest[key]["category"]]
        if key not in lined:
            k["pagesWithout"] += 1
            k["takenForLined"] += len(page["tables"])
            continue
        k["tables"] += 1
        k["found"] += bool(page["tables"])
        k["extra"] += max(0, len(page["tables"]) - 1)
        table = page["tables"][0] if page["tables"] else {"cells": [], "doubt": [], "across": 0, "outside": 0}
        k["doubtful"] += bool(table["doubt"])
        mine = {(c["row"], c["col"]): c for c in table["cells"]}
        whole = len(mine) == len(gold)
        for g in gold:
            want, cell = normalize(g["text"]), mine.get((g["cell"]["row"], g["cell"]["col"]))
            shape = bool(cell) and all(cell[n] == g["cell"][n] for n in ("rowSpan", "colSpan"))
            text = normalize(cell["text"]) if cell else None
            right = shape and text == want
            whole &= right
            k["cells"] += 1
            k["cellsRight"] += right
            k["shapeRight"] += shape
            k["merged"] += g["cell"]["rowSpan"] * g["cell"]["colSpan"] > 1
            k["mergedRight"] += right and g["cell"]["rowSpan"] * g["cell"]["colSpan"] > 1
            if re.search(r"\d", want):
                k["figures"] += 1
                k["figuresRight"] += right
            if g.get("keyNumber"):
                k["keyFigures"] += 1
                k["keyFiguresRight"] += right
            if not right:
                faults.append([key, g["cell"], g["text"], cell and cell["text"], shape])
        k["faultless"] += whole
    total = Counter()
    for c in kinds.values():
        total += c
    kinds["ALL"] = total
    share = lambda c, a, b: round(c[a] / c[b], 4) if c[b] else None
    table = {}
    for kind, c in kinds.items():
        table[kind] = {"cells": share(c, "cellsRight", "cells"), "keyFigures": share(c, "keyFiguresRight", "keyFigures"), "figures": share(c, "figuresRight", "figures"),
                       **{n: c[n] for n in ("tables", "found", "faultless", "doubtful", "extra", "cellsRight", "keyFiguresRight", "merged", "mergedRight", "shapeRight", "pagesWithout", "takenForLined")},
                       "cellCount": c["cells"], "keyFigureCount": c["keyFigures"], "figureCount": c["figures"]}
        print(kind.ljust(13), "  ".join("%s %s" % kv for kv in table[kind].items()))
    for fault in faults[:args.show]:
        print(fault)
    refusals = Counter(r["why"] for p in result["pages"].values() for r in p["refused"])
    print("refused:", dict(refusals))
    if args.json:
        Path(args.json).write_text(json.dumps({"recognised": result["recognised"], "kinds": table, "refused": refusals, "faults": faults}, ensure_ascii=False, indent=1), encoding="utf-8")


def look(args):
    from PIL import ImageDraw
    with Image.open(args.image) as image:
        image = image.convert("L")
        angle = tilt(image)
        image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
    level, upright, mm = page_lines(image, args.dpi)
    found, refused = tables(level, upright, mm)
    canvas = image.convert("RGB")
    pen = ImageDraw.Draw(canvas)
    for y, a, b in level:
        pen.line((a, y, b, y), fill=(230, 60, 40), width=3)
    for x, a, b in upright:
        pen.line((x, a, x, b), fill=(30, 90, 230), width=3)
    for table in found:
        for cell in table["cells"]:
            l, t, r, b = cell["box"]
            pen.rectangle((l + 5, t + 5, r - 5, b - 5), outline=(20, 160, 60), width=2)
    canvas.save(args.out)
    print("tilt %.2f, %d level and %d upright lines, %d tables, refused %s" % (angle, len(level), len(upright), len(found), [r["why"] for r in refused]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("read"); p.add_argument("images"); p.add_argument("recognised"); p.add_argument("out")
    p = commands.add_parser("score"); p.add_argument("corpus"); p.add_argument("out"); p.add_argument("--lined", nargs="*", required=True); p.add_argument("--json"); p.add_argument("--show", type=int, default=0)
    p = commands.add_parser("look"); p.add_argument("image"); p.add_argument("out"); p.add_argument("--dpi", type=int, default=200)
    a = parser.parse_args()
    {"read": read, "score": score, "look": look}[a.command](a)
