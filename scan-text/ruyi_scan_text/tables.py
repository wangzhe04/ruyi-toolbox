"""一页里画着线的表格 → 存得下来的草稿：每一格在哪、写着什么、为什么要请人看，和怎样再把这一页摆平一次。

做不了的地方带着原因的代号。出了什么错都只丢这一页的表格，不连累读好的文字。
"""
from __future__ import annotations

import sys

from . import cells, grid


def upright(image, found):
    """字朝上的一页，和字在它上面的位置。found 里的位置是原图上的，而有的页面是横着、倒着扫的。"""
    turn, (w, h) = found["turned"], image.size
    if not turn:
        return image, found
    move = {90: lambda x, y: (y, w - x), 180: lambda x, y: (w - x, h - y), 270: lambda x, y: (h - y, x)}[turn]
    return image.rotate(turn, expand=True), {**found, "lines": [{**line, "quad": [move(x, y) for x, y in line["quad"]]} for line in found["lines"]]}


def read(eyes, image, found) -> dict:
    """{"turned", "zoom", "flat", "tables": [...], "refused": [{"why", "box"}]}。位置是摆平以后的，200 dpi 的像素。"""
    try:
        page, found_there = upright(image.convert("RGB"), found)
        seen = grid.look(page, found_there)
        cells.place(seen, found_there)
        cells.twice(seen, found_there, eyes.spell_all)
        for table in seen["tables"]:
            cells.judge(table)
    except grid.TooLarge:
        return {"tables": [], "refused": [{"why": "table_too_large"}]}
    except MemoryError:
        return {"tables": [], "refused": [{"why": "memory"}]}
    except Exception as exc:   # noqa: BLE001 - 什么毛病都不能连累文字
        print("the tables of a page failed: %s" % type(exc).__name__, file=sys.stderr, flush=True)
        return {"tables": [], "refused": [{"why": "failed"}]}
    if not seen["tables"] and not seen["refused"]:
        return {"tables": [], "refused": [{"why": "no_table"}]}
    whole = lambda box: [round(float(n)) for n in box]  # noqa: E731
    return {"turned": found["turned"], "zoom": seen["zoom"], "flat": seen["flat"].stored(),
            "tables": [{"box": whole(t["box"]), "rows": t["rows"], "cols": t["cols"], "xs": whole(t["xs"]), "ys": whole(t["ys"]), "sums": t["sums"],
                        "cells": [{**{n: c[n] for n in ("row", "col", "rowSpan", "colSpan", "text", "check")}, **({"again": c["second"] if c["text"] == c["first"] else c["first"]} if "read_differently" in c["check"] else {}), **({"side": c["side"]} if c["side"] else {}), "box": whole(c["box"])}
                                  for c in t["cells"]]} for t in seen["tables"]],
            "refused": [{"why": r["why"], "box": whole(r["box"])} for r in seen["refused"]]}


def flat_picture(image, stored: dict):
    """照存下来的办法，把同一页再摆平一次。格子的位置就是这张图上的。"""
    from PIL import Image
    grid.check_size(stored["flat"]["size"])
    image = image.convert("RGB")
    if stored["turned"]:
        image = image.rotate(stored["turned"], expand=True)
    flat = grid.Flat.restored(stored["flat"])
    return flat.picture(image.resize(flat.size, Image.BICUBIC) if image.size != flat.size else image)
