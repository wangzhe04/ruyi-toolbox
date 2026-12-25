"""Text and places only: how well does a plain recogniser read the known pages? No tables, no layout model.

    python scan_text.py render  <corpus> <images> [--dpi 200]             needs pypdfium2
    python scan_text.py windows <images> <out.json>                       the OCR of Windows, called as Ruyi's desktop control calls it
    python scan_text.py ppocr   <images> <out.json> --det d.onnx --rec r.onnx [--side 1920] [--threads 4]     PP-OCRv6 through MinerU's code
    python scan_text.py score   <corpus> <out.json> [--json table.json]

Both recognisers end up as single characters with a place on the page. Every character goes to the gold block whose box it
lies in, so a figure counts only if it is read right **and** stands where it belongs. Reading order is worked out by the same
code for both (order_lines), because neither of them knows columns.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))   # Ruyi's own Python does not look here by itself
from benchmark import distance, normalize, read_json  # noqa: E402

LOW = 0.80   # PP-OCRv6: a line below this confidence would be marked for the user


def odd_figure(text):
    """A figure no one writes: 3.134.58, 23,555,47, 7,42&34. Marked for the user, whoever read it. Written after seeing the first of them."""
    for token in re.findall(r"\d[\d.,、&]*\d", text):
        if re.search(r"[.,、&]", token) and not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?|\d+\.\d+", token) and not re.fullmatch(r"(19|20)\d\d\.\d{1,2}(\.\d{1,2})?", token):
            return True
    return False


# ---------- engines: page image -> lines of {text, quad, score} ----------

def windows_lines(result):
    """Windows gives words with upright boxes. A wide gap starts a new piece, otherwise the cells of a table row run together."""
    lines = defaultdict(list)
    for word in result["words"]:
        lines[word["line"]].append(word)
    out = []
    for number in sorted(lines):
        words = sorted(lines[number], key=lambda w: w["left"])
        height = statistics.median(w["height"] for w in words)
        piece = [words[0]]
        for a, b in zip(words, words[1:]):
            if b["left"] - (a["left"] + a["width"]) > 1.2 * height:
                out.append(piece)
                piece = []
            piece.append(b)
        out.append(piece)
    return [{"text": w["text"], "piece": i, "score": None,
             "quad": [[w["left"], w["top"]], [w["left"] + w["width"], w["top"]], [w["left"] + w["width"], w["top"] + w["height"]], [w["left"], w["top"] + w["height"]]]}
            for i, piece in enumerate(out) for w in piece]


def tilt(image):
    """How far the lines of a page are turned, in degrees: the turn that makes the rows of ink sharpest."""
    import numpy as np
    from PIL import Image
    small = image.convert("L").resize((image.width * 700 // image.height, 700))
    ink = Image.fromarray(((np.asarray(small) < np.asarray(small).mean() - 30) * 255).astype("uint8"))

    def sharpness(angle):
        rows = np.asarray(ink.rotate(angle, resample=Image.BILINEAR)).sum(axis=1).astype(float)
        return float(((rows[1:] - rows[:-1]) ** 2).sum())
    best = max((a / 2 for a in range(-12, 13)), key=sharpness)
    return max((best + a / 10 for a in range(-4, 5)), key=sharpness)


def run_windows(images, level):
    """Windows straightens a tilted page by itself and gives the places on the straightened one, without saying by how much.
    So a tilted page is turned level here first, and the places are turned back."""
    from ai_computer_control.tools import ocr
    import io
    from PIL import Image
    for path in images:
        started, data, back = time.perf_counter(), path.read_bytes(), None
        if level:
            with Image.open(path) as image:
                angle = tilt(image)
                if abs(angle) >= 0.3:
                    buffer = io.BytesIO()
                    image.convert("RGB").rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255)).save(buffer, "PNG")
                    data, back = buffer.getvalue(), (math.radians(angle), image.width / 2, image.height / 2)
        result = asyncio.run(ocr._run_ocr(data, "zh"))
        if not result.get("success"):
            raise SystemExit("%s: %s" % (path.name, result.get("error")))
        lines = windows_lines(result)
        if back:
            a, cx, cy = back
            for line in lines:
                line["quad"] = [[cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a), cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a)] for x, y in line["quad"]]
        yield path, lines, time.perf_counter() - started


def run_ppocr(images, det, rec, side, threads):
    import numpy as np
    from PIL import Image
    import onnxruntime as ort
    real = ort.InferenceSession

    class Cpu(real):   # MinerU would pick the graphics card by itself
        def __init__(self, *args, **kwargs):
            kwargs["providers"] = ["CPUExecutionProvider"]
            kwargs.pop("provider_options", None)
            super().__init__(*args, **kwargs)
            if self.get_providers() != ["CPUExecutionProvider"]:
                raise SystemExit("not on the processor")
    ort.InferenceSession = Cpu
    from mineru.model.ocr.pp_ocr_v6_onnx import PPOCRv6ONNX, TextDetectorONNX
    first = TextDetectorONNX.__init__

    def wider(self, *args, **kwargs):
        first(self, *args, **{**kwargs, "limit_side_len": side})
    TextDetectorONNX.__init__ = wider
    engine = PPOCRv6ONNX(det, rec, device="cpu", drop_score=0.0, enable_merge_det_boxes=False, intra_op_num_threads=threads)
    engine.ocr(np.full((200, 600, 3), 255, np.uint8))
    for path in images:
        started = time.perf_counter()
        image = np.asarray(Image.open(path).convert("RGB"))[:, :, ::-1]
        found = engine.ocr(image)[0] or []
        yield path, [{"text": text, "piece": i, "score": float(score), "quad": [[float(x), float(y)] for x, y in quad]} for i, (quad, (text, score)) in enumerate(found)], time.perf_counter() - started


def recognise(args, runner):
    from PIL import Image
    images = sorted(Path(args.images).glob("*.png"))
    pages = {}
    for path, lines, took in runner(images):
        with Image.open(path) as image:
            width, height = image.size
        pages[path.stem] = {"width": width, "height": height, "elapsedSec": took, "lines": lines}
    report = {"engine": args.command, "settings": {k: v for k, v in vars(args).items() if k not in ("command", "images", "out")}, "images": json.loads((Path(args.images) / "render.json").read_text(encoding="utf-8")), "pages": pages}
    try:
        import psutil
        report["peakWorkingSetBytes"] = getattr(psutil.Process().memory_info(), "peak_wset", None)
    except ImportError:
        pass
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    times = [p["elapsedSec"] for p in pages.values()]
    print("%d pages, median %.2f s, longest %.2f s, peak %.0f MB" % (len(pages), statistics.median(times), max(times), (report.get("peakWorkingSetBytes") or 0) / 2**20))


def render(args):
    import pypdfium2
    out = Path(args.images)
    out.mkdir(parents=True, exist_ok=False)
    manifest = read_json(Path(args.corpus) / "manifest.json")
    pages = [p for p in manifest["pages"] if (p["id"] in args.only if args.only else p["split"] == "dev")]   # the held-back pages stay closed
    for page in pages:
        pdf = pypdfium2.PdfDocument(str(Path(args.corpus) / page["file"]))
        pdf[0].render(scale=args.dpi / 72).to_pil().convert("RGB").save(out / (page["id"] + ".png"))
        pdf.close()
    (out / "render.json").write_text(json.dumps({"dpi": args.dpi, "pages": len(pages)}), encoding="utf-8")


# ---------- characters with places ----------

def characters(lines):
    """Spread the characters of a line along its box: full-width ones take twice the room of others."""
    out = []
    for index, line in enumerate(lines):
        text = [c for c in line["text"] if not c.isspace()]
        sizes = [2 if ord(c) > 0x2E7F else 1 for c in text]
        total, at = sum(sizes) or 1, 0
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = line["quad"]
        for c, size in zip(text, sizes):
            f = (at + size / 2) / total
            at += size
            out.append({"c": c, "x": ((ax + dx) / 2) * (1 - f) + ((bx + cx) / 2) * f, "y": ((ay + dy) / 2) * (1 - f) + ((by + cy) / 2) * f,
                        "piece": line["piece"], "line": index, "score": line["score"]})
    return out


def upright(truth):
    """The page was turned; the gold knows both boxes of every block. Fit the turn back, so that rows are level again."""
    pairs = [(b["observedBbox"], b["bbox"]) for b in truth["blocks"] if b.get("observedBbox")]
    if not truth.get("rotation") or len(pairs) < 3:
        return lambda x, y: (x, y)
    import numpy as np
    seen = np.array([[(o[0] + o[2]) / 2, (o[1] + o[3]) / 2, 1] for o, _ in pairs])
    want = np.array([[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] for _, b in pairs])
    m, *_ = np.linalg.lstsq(seen, want, rcond=None)
    if float(np.abs(seen @ m - want).max()) > 0.004:
        raise ValueError("the turn of this page could not be fitted")
    return lambda x, y: (float(x * m[0][0] + y * m[1][0] + m[2][0]), float(x * m[0][1] + y * m[1][1] + m[2][1]))


def place(truth, chars):
    """Character -> gold block. Inside one box, or just beside it (a third of its height); the nearest wins."""
    held, stray = defaultdict(list), []
    boxes = [(b["id"], b["bbox"]) for b in truth["blocks"] if normalize(b["text"])]
    for c in chars:
        best = None
        for key, (l, t, r, b) in boxes:
            reach = min(b - t, 0.03) / 3
            dx, dy = max(l - c["px"], 0, c["px"] - r), max(t - c["py"], 0, c["py"] - b)
            if dx > reach or dy > reach:
                continue
            rank = (dx + dy, abs(c["py"] - (t + b) / 2))
            if best is None or rank < best[0]:
                best = (rank, key)
        (held[best[1]] if best else stray).append(c)
    return held, stray


def read_block(chars, height):
    rows = []
    for c in sorted(chars, key=lambda c: c["py"]):
        if rows and c["py"] - statistics.mean(x["py"] for x in rows[-1]) < 0.6 * height:
            rows[-1].append(c)
        else:
            rows.append([c])
    return "".join(c["c"] for row in rows for c in sorted(row, key=lambda c: c["px"]))


# ---------- reading order, the same for both ----------

def order_lines(pieces):
    """pieces: {id: [l, t, r, b]} on a level page. Rows top to bottom; two or more columns of running text one after the other.
    A table is not a column: its left and right parts share their rows and are short."""
    def rows(ids):
        out = []
        for i in sorted(ids, key=lambda i: (pieces[i][1] + pieces[i][3]) / 2):
            l, t, r, b = pieces[i]
            middle = (t + b) / 2
            if out and middle < out[-1][1]:
                out[-1][0].append(i)
            else:
                out.append([[i], t + 0.8 * (b - t)])
        return [i for row, _ in out for i in sorted(row, key=lambda i: pieces[i][0])]

    def split(ids):
        if len(ids) < 6:
            return rows(ids)
        # Blocks between the wide lines: a heading over two columns ends one block and starts the next.
        widest = max(pieces[i][2] for i in ids) - min(pieces[i][0] for i in ids)
        edges = sorted({pieces[i][2] for i in ids})
        best = None
        for x in edges[:-1]:
            left = [i for i in ids if pieces[i][2] <= x + 1e-9]
            right = [i for i in ids if pieces[i][0] > x + 0.01]
            if len(left) < 3 or len(right) < 3:
                continue
            across = [i for i in ids if i not in set(left) and i not in set(right)]
            long = lambda side: statistics.median(pieces[i][2] - pieces[i][0] for i in side)
            if long(left) < 0.17 or long(right) < 0.17 or len(across) > 0.6 * len(ids):
                continue   # short pieces side by side are a table
            score = min(len(left), len(right)) - len(across)
            if best is None or score > best[0]:
                best = (score, left, right, across)
        if best is None or widest < 0.4:
            return rows(ids)
        _, left, right, across = best
        out, cuts = [], sorted(across, key=lambda i: pieces[i][1])
        level = -1.0
        for cut in [*cuts, None]:
            end = pieces[cut][1] if cut is not None else 2.0
            for side in (left, right):
                part = [i for i in side if level <= (pieces[i][1] + pieces[i][3]) / 2 < end]
                out += split(part) if part else []
            if cut is not None:
                out.append(cut)
                level = end
        return out
    return split(list(pieces))


# ---------- score ----------

def order_with_tables(pieces, grids):
    """A table whose lines were found is one block of the page; inside it the cells follow each other row by row."""
    home, blocks = {}, {}
    for t, grid in enumerate(grids):
        l, top, r, b = grid["box"]
        blocks[("table", t)] = [l, top, r, b]
        for i, (x0, y0, x1, y1) in pieces.items():
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            if i not in home and l <= x <= r and top <= y <= b:
                cell = next((k for k, box in enumerate(grid["cells"]) if box[0] <= x <= box[2] and box[1] <= y <= box[3]), len(grid["cells"]))
                home[i] = (t, cell, y, x)
    order = order_lines({**{i: box for i, box in pieces.items() if i not in home}, **blocks})
    return [i for block in order for i in (sorted((k for k in home if home[k][0] == block[1]), key=home.get) if isinstance(block, tuple) else [block])]


def score_page(truth, page, grids=()):
    turn = upright(truth)
    chars = characters(page["lines"])
    for c in chars:
        c["px"], c["py"] = turn(c["x"] / page["width"], c["y"] / page["height"])
    pieces = {}
    for line in page["lines"]:
        points = [turn(x / page["width"], y / page["height"]) for x, y in line["quad"]]
        # The level box of a turned line: ends from its short sides, height from its middle.
        l, r = (points[0][0] + points[3][0]) / 2, (points[1][0] + points[2][0]) / 2
        t, b = (points[0][1] + points[1][1]) / 2, (points[2][1] + points[3][1]) / 2
        old = pieces.get(line["piece"])
        pieces[line["piece"]] = [min(l, old[0]), min(t, old[1]), max(r, old[2]), max(b, old[3])] if old else [l, t, r, b]
    rank = {piece: i for i, piece in enumerate(order_with_tables(pieces, grids))}
    held, stray = place(truth, chars)
    k, wrong, where = Counter(), [], {}
    for gold in truth["blocks"]:
        expected = normalize(gold["text"])
        if not expected:
            continue
        mine = held.get(gold["id"], [])
        text = normalize(read_block(mine, gold["bbox"][3] - gold["bbox"][1])) if mine else ""
        low = any(c["score"] is not None and c["score"] < LOW for c in mine) or odd_figure(text)
        edits = distance(expected, text)
        k["blocks"] += 1
        k["characters"] += len(expected)
        k["edits"] += edits
        k["exact"] += text == expected
        k["placed"] += edits <= 0.5 * len(expected)          # the right text stands there, at most half of it misread
        k["cells"] += gold.get("cell") is not None
        k["cellTexts"] += gold.get("cell") is not None and text == expected
        if mine:
            where[gold["id"]] = statistics.median(rank[c["piece"]] * 1000 + c["px"] for c in mine)
        numbers = ([None] if gold.get("keyNumber") else []) + gold.get("numbers", [])
        for number in numbers:
            right = text == expected if number is None else bool(re.search(rf"(?<![\d.,]){re.escape(normalize(number))}(?![\d%]|[.,]\d)", text))
            k["numbers"] += 1
            k["numbersRight"] += right
            digits = re.sub(r"\D", "", expected if number is None else normalize(number))
            k["numbersDigitsRight"] += digits in re.sub(r"\D", "", text)     # only a point, comma or sign is wrong
            if not right:
                k["numbersMissing" if not text else "numbersMisread"] += 1
                k["numbersWrongUnmarked"] += bool(text) and not low
                wrong.append([gold["text"], text, low])
        k["marked"] += low
        k["markedForNothing"] += low and text == expected
    for a, b in zip(truth["blocks"], truth["blocks"][1:]):
        if normalize(a["text"]) and normalize(b["text"]):
            k["pairs"] += 1
            k["pairsRight"] += a["id"] in where and b["id"] in where and where[a["id"]] < where[b["id"]]
    k["stray"] += len(stray)
    return k, wrong


def summary(k):
    part = lambda a, b: round(k[a] / k[b], 4) if k[b] else None
    return {"place": part("placed", "blocks"), "numbers": part("numbersRight", "numbers"), "order": part("pairsRight", "pairs"), "characterErrors": part("edits", "characters"),
            "blocksExact": part("exact", "blocks"), "cellTexts": part("cellTexts", "cells"), "digitsOnly": part("numbersDigitsRight", "numbers"), **{key: k[key] for key in ("blocks", "numbers", "numbersMissing", "numbersMisread", "numbersWrongUnmarked", "marked", "markedForNothing", "stray") if key != "numbers"}, "numberCount": k["numbers"]}


def score(args):
    corpus, result = Path(args.corpus), read_json(args.out)
    manifest = {p["id"]: p for p in read_json(corpus / "manifest.json")["pages"]}
    kinds, wrong = defaultdict(Counter), []
    tables = read_json(args.tables)["pages"] if args.tables else {}
    for key, page in result["pages"].items():
        w, h = page["width"], page["height"]
        flat = lambda box: [box[0] / w, box[1] / h, box[2] / w, box[3] / h]
        grids = [{"box": flat(t["box"]), "cells": [flat(c["box"]) for c in t["cells"]]} for t in tables.get(key, {}).get("tables", [])]
        k, bad = score_page(read_json(corpus / manifest[key]["annotation"]), page, grids)
        kinds[manifest[key]["category"]] += k
        kinds["ALL"] += k
        if manifest[key]["category"] in ("scan", "skew", "mixed"):
            kinds["IMAGE PAGES"] += k
        wrong += [[key, *row] for row in bad]
    table = {kind: summary(k) for kind, k in kinds.items()}
    for kind, row in table.items():
        print(kind.ljust(13), "  ".join("%s %s" % (key, row[key]) for key in ("place", "numbers", "order", "characterErrors", "blocksExact", "cellTexts", "digitsOnly", "numberCount", "numbersMissing", "numbersMisread", "numbersWrongUnmarked", "marked", "markedForNothing", "stray")))
    if args.show:
        for row in wrong[:args.show]:
            print(row)
    if args.json:
        times = [p["elapsedSec"] for p in result["pages"].values()]
        Path(args.json).write_text(json.dumps({"engine": result["engine"], "images": result["images"], "medianSec": statistics.median(times), "longestSec": max(times), "peakWorkingSetBytes": result.get("peakWorkingSetBytes"), "kinds": table}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("render"); p.add_argument("corpus"); p.add_argument("images"); p.add_argument("--dpi", type=int, default=200); p.add_argument("--only", nargs="*", help="these pages of another corpus")
    p = commands.add_parser("windows"); p.add_argument("images"); p.add_argument("out"); p.add_argument("--level", action="store_true", help="turn tilted pages level and read them again")
    p = commands.add_parser("ppocr"); p.add_argument("images"); p.add_argument("out"); p.add_argument("--det", required=True); p.add_argument("--rec", required=True); p.add_argument("--side", type=int, default=1920); p.add_argument("--threads", type=int, default=4)
    p = commands.add_parser("score"); p.add_argument("corpus"); p.add_argument("out"); p.add_argument("--json"); p.add_argument("--show", type=int, default=0); p.add_argument("--tables", help="result of table_lines.py: read these tables cell by cell")
    a = parser.parse_args()
    if a.command == "render":
        render(a)
    elif a.command == "windows":
        recognise(a, lambda images: run_windows(images, a.level))
    elif a.command == "ppocr":
        recognise(a, lambda images: run_ppocr(images, a.det, a.rec, a.side, a.threads))
    else:
        score(a)
