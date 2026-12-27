"""表格草稿的 .xlsx：每张表一张工作表，格子站在纸上的位置；旁边一张「对照」，扫描件和认出来的字一行对一行。

第一行就说这是草稿。拿得准的数字写成数字，别的照原样写成文字；拿不准的涂成黄色。没有做成的地方也写出来。
"""
from __future__ import annotations

import io
import math
import re
import unicodedata

import numpy as np
from PIL import Image, ImageDraw

from .cells import stored
from .grid import DPI
from .tables import flat_picture
from .words import reasons, said, spot, why, without
from .xlsx import TALLEST, Book, column, sheet_name

LARGER = 1.25               # 屏幕上比纸上大这么多，看得清楚
PIXEL, POINT = 96 / DPI * LARGER, 72 / DPI * LARGER   # 200 dpi 的一个像素，在屏幕上是几个像素、几磅
TABLE = 3                   # 表格从第四行开始：第一行说这是草稿，第二行说哪些要看，第三行空着
WIDE = 760                  # 上面两行的话至少铺这么宽
YELLOW, FRAME, DOUBT, EDGE = "FFF2A8", (30, 120, 220), (225, 120, 0), "8C8C8C"
SUMS = 12                   # 算过的最多写这么多处


def high(text: str, wide: float, size: float) -> float:
    """这段字折行以后要几磅高。汉字宽一个字，别的算半个。"""
    lines = 0
    for part in text.split("\n"):
        units = sum(1 if unicodedata.east_asian_width(c) in "WF" else .55 for c in part)
        lines += max(1, math.ceil(units * size * 4 / 3 / max(12, wide - 8)))
    return lines * size * 1.45 + 4


def sums(table: dict, language: str) -> tuple[list[str], list[str]]:
    """算过的那些，每处一句话；和没法核对的在哪里。行和列用工作表里的叫法。"""
    out, open_, line = [], [], lambda row: row + TABLE + 1  # noqa: E731
    for s in table["sums"]:
        if s.get("state") == "unclear":
            open_.append(said("unclear", language, column(s["col"]), line(s["row"])))
            continue
        if s["kind"] == "total":
            out.append(said(s["state"], language, column(s["col"]), line(s["row"]), *([s["found"]] if s["state"] == "differs" else [])))
        else:
            a, b, c = map(column, s["cols"])
            wrong = [said("rows_wrong", language, a, s["sign"], b, c, s["count"], {"zh": "、", "en": ", "}[language].join(str(line(r)) for r in s["wrong"]))]
            out += wrong if s["wrong"] else [said("rows", language, a, s["sign"], b, c, s["count"])]
    return tuple(rows[:SUMS] + ([said("more_sums", language, len(rows) - SUMS)] if len(rows) > SUMS else []) for rows in (out, open_))


def bands(table: dict) -> list[tuple[int, int]]:
    """哪几行要放在一起对照：有格子跨过去的行不能拆开。[(从, 到)]"""
    out, first = [], 0
    for row in range(1, table["rows"] + 1):
        if not any(c["row"] < row < c["row"] + c["rowSpan"] for c in table["cells"]):
            out.append((first, row))
            first = row
    return out


def shot(picture, table: dict, first: int, last: int) -> bytes:
    """扫描件上的这几行，框出程序认定的格子，拿不准的涂黄。左右正好到表格的边，和下面的列对得上。"""
    xs, ys = table["xs"], table["ys"]
    left, top, right, low = max(0, xs[0]), max(0, ys[first] - 2), min(picture.width, xs[-1] + 1), min(picture.height, ys[last] + 3)
    part = np.asarray(picture.crop((left, top, right, low))).copy()
    inside = [c for c in table["cells"] if first <= c["row"] < last]
    for c in inside:
        if c["check"]:
            l, t, r, b = c["box"]
            area = part[max(0, t - top):max(0, b - top), max(0, l - left):max(0, r - left)]
            np.minimum(area, np.array([255, 238, 140], np.uint8), out=area)
    image = Image.fromarray(part)
    pen = ImageDraw.Draw(image)
    for c in sorted(inside, key=lambda c: bool(c["check"])):
        l, t, r, b = c["box"]
        pen.rectangle((l - left, t - top, r - left, b - top), outline=DOUBT if c["check"] else FRAME, width=4 if c["check"] else 2)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82)
    return out.getvalue()


def grid_of(book, table: dict, row: int, look) -> tuple[dict, list]:
    """一行里的格子 {第几列: (内容, 样子)}，和从这一行开始的合并。look(格子) 回 (内容, 样子的参数)。"""
    cells, merged = {}, []
    for c in table["cells"]:
        if not c["row"] <= row < c["row"] + c["rowSpan"]:
            continue
        content, style = look(c)
        style = book.style(**style, border=EDGE, fill=YELLOW if c["check"] else "")
        for col in range(c["col"], c["col"] + c["colSpan"]):
            cells[col] = (content if (row, col) == (c["row"], c["col"]) else None, style)
        if row == c["row"] and (c["rowSpan"] > 1 or c["colSpan"] > 1):
            merged.append((c["col"], c["rowSpan"], c["colSpan"]))
    return cells, merged


def room(table: dict, widths: list[float], row: int, size: float) -> float:
    """这一行的字要几磅高。占几行的格子不算在哪一行头上。"""
    return max([high(c["text"], sum(widths[c["col"]:c["col"] + c["colSpan"]]), size) for c in table["cells"] if c["row"] == row and c["rowSpan"] == 1], default=0)


def draft_sheet(book, table: dict, names: dict, language: str) -> None:
    drawn = [(b - a) * PIXEL for a, b in zip(table["xs"], table["xs"][1:])]
    widths = list(drawn)
    for c in table["cells"]:   # 数字放不下时 Excel 只给一串 ####，词也不要从中间折开
        if c["colSpan"] == 1 and (longest := max((len(w) + 2 * ("%" in w) + ("元" in w) for w in re.findall(r"[!-~¥€£元]+", c["text"])), default=0)):
            widths[c["col"]] = max(widths[c["col"]], min(400, longest * 8 + 14))
    doubtful, (checked, unsure), (figures, as_text) = sum(bool(c["check"]) for c in table["cells"]), sums(table, language), stored(table)
    figures = {id(table["cells"][k]): figure for k, figure in figures.items()}
    top = said("draft", language, names["check"])
    more = " ".join([said("yellow", language, doubtful, names["check"]) if doubtful else said("no_yellow", language), *([said("as_text", language, as_text)] if as_text else []),
                     said("sums", language, said("join", language).join(checked)) if checked else said("no_sums", language),
                     *([said("not_checked", language, said("join", language).join(unsure))] if unsure else []), said("outside", language), *([names["missing"]] if names["missing"] else [])])
    across, wide = len(widths), sum(widths)
    while wide < WIDE:
        across, wide = across + 1, wide + 64
    first, second = book.style(size=12, bold=True, colour="9C2A00", fill="FDE9D9", wrap=True, down="center"), book.style(size=10, wrap=True, down="top")
    rows = [(high(top, wide, 12.5), {n: (top if not n else None, first) for n in range(across)}), (high(more, wide, 10), {n: (more if not n else None, second) for n in range(across)}), (8, {})]
    merged = [(0, 0, 1, across), (1, 0, 1, across)]

    def look(c):
        figure = figures.get(id(c))
        return (("n", figure[0]), {"shown": figure[1], "across": c.get("side", "right"), "down": "center"}) if figure else (c["text"], {"wrap": True, "across": c.get("side", ""), "down": "center"})
    for r in range(table["rows"]):
        cells, spans = grid_of(book, table, r, look)
        rows.append((max((table["ys"][r + 1] - table["ys"][r]) * POINT, room(table, widths, r, 11)), cells))
        merged += [(r + TABLE, c, h, w) for c, h, w in spans]
    book.add(widths, rows, merged, still=1)


def check_sheet(book, table: dict, picture, page: int, names: dict, language: str) -> None:
    widths, count = [(b - a) * PIXEL for a, b in zip(table["xs"], table["xs"][1:])], table["cols"]
    top, wide = said("compare", language, names["draft"]), sum(widths) + 460
    rows, merged, pictures = [(high(top, wide, 11), {n: (top if not n else None, book.style(wrap=True, down="center", fill="EAF2FB")) for n in range(count + 2)}), (8, {})], [(0, 0, 1, count + 2)], []
    small, note = book.style(size=9, colour="7F7F7F", down="center"), book.style(size=10, colour="9C5700", wrap=True, down="center")
    for first, last in bands(table):
        at = len(rows)
        rows += [(min(TALLEST, (table["ys"][r + 1] - table["ys"][r]) * POINT), {}) for r in range(first, last)]
        pictures.append((shot(picture, table, first, last), (at, len(rows)), count, said("picture", language, page)))
        for r in range(first, last):
            cells, spans = grid_of(book, table, r, lambda c: (c["text"], {"colour": "1F4E9E", "wrap": True, "across": c.get("side", ""), "down": "center"}))
            told = said("join", language).join(column(c["col"]) + said("colon", language) + reasons(c, language) for c in table["cells"] if c["row"] == r and c["check"])
            merged += [(len(rows), c, h, w) for c, h, w in spans]
            rows.append((max(20, room(table, widths, r, 11), high(told, 400, 10)), {**cells, count: (said("row", language, r + TABLE + 1), small), **({count + 1: (told, note)} if told else {})}))
        rows.append((10, {}))
    book.add([*widths, 60, 400], rows, merged, pictures, still=1)


def write(out, pages: list[dict], picture_of, language: str) -> dict:
    """写出整本。pages 是读好的页（表格在 page["tables"] 里），picture_of(页码) 给出那一页的图。

    回 {"tables": [{page, sheet, rows, cols, cells, toCheck, sums}], "refused": [{page, why, part}]}；一张表都没有就不写文件。part 是在页面的上部、中部还是下部。"""
    made, refused, names, sheets = [], [], {}, []

    def name(text, pictures=False):
        sheets.append((sheet_name(text, [n for n, _p in sheets]), pictures))
        return sheets[-1][0]
    for page in pages:
        found = page.get("tables") or {"tables": [], "refused": [{"why": "damaged"}]}   # 坏了的页什么也没有读出来
        refused += [{"page": page["page"], "why": r["why"], **({"part": min(2, 3 * (r["box"][1] + r["box"][3]) // (2 * found["flat"]["size"][1]))} if "box" in r else {})} for r in found["refused"]]
        for n, table in enumerate(found["tables"], 1):
            names[page["page"], n] = {"draft": name(said("sheet", language, page["page"], n)), "check": name(said("check_sheet", language, page["page"], n), True)}
            made.append({"page": page["page"], "sheet": names[page["page"], n]["draft"], "rows": table["rows"], "cols": table["cols"], "cells": len(table["cells"]),
                         "toCheck": sum(bool(c["check"]) for c in table["cells"]), "sums": count_sums(table)})
    if not made:
        return {"tables": [], "refused": refused}
    real, letters = sorted((r for r in refused if r["why"] != "no_table"), key=lambda r: "part" not in r), [r["page"] for r in refused if r["why"] == "no_table"]
    letters = without([(0, letters)], language) if letters else ""
    missing = said("missing", language, name(said("missing_sheet", language))) if real else letters   # 没有表格的页不算没做成：没有别的可说时，在第二行说一句就够了
    with Book(out, sheets) as book:
        for page in pages:
            found = page.get("tables") or {"tables": []}
            picture = flat_picture(picture_of(page["page"]), found) if found["tables"] else None
            for n, table in enumerate(found["tables"], 1):
                mine = {**names[page["page"], n], "missing": missing}
                draft_sheet(book, table, mine, language)
                check_sheet(book, table, picture, page["page"], mine, language)
        if real:
            plain, wrap = book.style(down="top"), book.style(wrap=True, down="top")
            book.add([150, 620], [(high(said("not_done", language), 700, 12), {0: (said("not_done", language), book.style(size=12, bold=True, down="center"))}), (8, {}),
                                 *((high(why(r["why"], language), 620, 11), {0: (spot(r, language), plain), 1: (why(r["why"], language), wrap)}) for r in real), *([(high(letters, 770, 11), {0: (letters, wrap)})] if letters else [])],
                     [(2 + len(real), 0, 1, 2)] if letters else [])
    return {"tables": made, "refused": refused}


def count_sums(table: dict) -> dict:
    """算过几处，几处对不上。"""
    states = ["differs" if s.get("wrong") else "agrees" if s["kind"] == "rows" else s["state"] for s in table["sums"]]
    return {state: states.count(state) for state in ("agrees", "differs", "unclear") if state in states}
