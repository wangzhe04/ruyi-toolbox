"""把读好的页面写成文字和 JSON。同样的输入写出逐字节相同的文件，断电后重写一遍也一样。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .lines import page_text

ABOUT = "由这台电脑上的程序识别，没有人工核对。请对照原件核对数字和人名；后面带 [?] 的地方，程序自己也拿不准。"
NOTES = ["位置是这一行或这个数字在页面上的范围：左、上、右、下，按整页的宽和高算成 0 到 1。", "先后是按版面推出来的。表格只当作一行行文字，不分格子；同一行里空得宽的地方，纸上也空得宽。", "文字由本机模型识别，没有人工核对。"]

TABLES = "tables 是画着线的表格的草稿，没有人核对过。里面的位置是页面摆平以后的像素（200 dpi）；check 写着为什么要请人看，refused 写着哪里没有做、为什么。"


def heading(page: dict) -> str:
    return "== 第 %d 页 ==" % page["page"]


def body(page: dict) -> str:
    if page.get("problem"):
        return "（这一页没有读出来：%s）" % page["problem"]
    return page_text(page["lines"]) or "（没有找到文字）"


def title(number: int, name: str) -> str:
    return "==== 第 %d 份：%s ====" % (number, name)


def whole(pages: list[dict]) -> str:
    return "\n\n".join(heading(p) + "\n\n" + body(p) for p in pages)


def missing(file: dict) -> str:
    return "（这一份没有读出来：%s）" % file["problem"]


def documents(content: dict, about: dict) -> list[dict]:
    """要写的全部文件：{file, role, type, name, data}。第一份是主件。content 是 {pages}，或者好几份时的 {files: [{number, name, pages 或 problem}]}。"""
    parts = [title(f["number"], f["name"]) + "\n\n" + (missing(f) if "problem" in f else whole(f["pages"])) for f in content["files"]] if "files" in content else [whole(content["pages"])]
    text = ABOUT + "\n\n" + "\n\n".join(parts) + "\n"
    drafted = any("tables" in p for f in content.get("files", [content]) for p in f.get("pages", ()))
    data = json.dumps({"schema": "ruyi.scan-text.v1", **about, "notes": NOTES + [TABLES] * drafted, **content}, ensure_ascii=False, indent=1) + "\n"
    return [{"file": "text.txt", "role": "master", "type": "text.scan", "name": "全文", "data": text.encode("utf-8")},
            {"file": "text.json", "role": "data", "type": "data.scan", "name": "全文和位置（数据）", "data": data.encode("utf-8")}]


def save(folder: Path, docs: list[dict]) -> list[dict]:
    """写到 folder，回每个文件的说明（不含内容）。"""
    rows = []
    for d in docs:
        with open(folder / d["file"], "wb") as fh:
            fh.write(d["data"])
            fh.flush()
            os.fsync(fh.fileno())
        rows.append({**{k: v for k, v in d.items() if k != "data"}, "bytes": len(d["data"]), "sha256": hashlib.sha256(d["data"]).hexdigest()})
    return rows
