"""把工作台自带剧本「合并多个 Excel 表格」逐字照做一遍，用的是它自己的 excel_read 和 write_excel。

    <Full 包里的 python.exe> recipe.py <样本文件夹> <输出.xlsx>

剧本没写怎么找表头，这里直接告诉它正确的表头行（相当于模型每次都看对了），其余只做剧本写了的：同名列对齐、多出的列放末尾、加「来源文件」、去掉完全相同的行。
量的是这份做法本身，不是哪个模型。
"""
import json
from pathlib import Path
import sys

from ai_computer_control.tools.document import write_excel
from ai_computer_control.tools.office_read import excel_read


def sheet(path, name, start=None):
    """一张表的全部行，照剧本用 next_range 续读。"""
    lines, area = [], None
    while True:
        r = excel_read(str(path), sheet=name, range=area)
        if "error" in r:
            raise ValueError(r["error"])
        lines += [r["headers"], *r["data"]]
        if not r["truncated"]:
            return lines, r["sheets"]
        area = r["truncated"]["next_range"]


def main(samples: Path, output: Path):
    truth = json.loads((samples / "truth.json").read_text(encoding="utf-8"))
    about = {f["file"]: f for f in truth["files"]}
    tables, skipped, folder = [], [], samples / "files"
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in (".xlsx", ".xlsm") or path.name.startswith("~$"):
            skipped.append((path.name, "剧本只处理 .xlsx / .xlsm"))
            continue
        try:
            first, sheets = sheet(path, None)
        except ValueError as exc:
            skipped.append((path.name, str(exc)[:80]))
            continue
        for s in sheets:
            lines, _ = sheet(path, s["name"])
            top = (about[path.name].get("header") or [0])[0]
            if len(lines) > top + 1:
                tables.append((path.name + " / " + s["name"], [str(h if h is not None else "") for h in lines[top]], lines[top + 1:]))
    base = max(tables, key=lambda t: sum(1 for h in t[1] if h))
    heads = list(dict.fromkeys([h for h in base[1] if h] + [h for t in tables for h in t[1] if h]))
    seen, rows, doubles = set(), [], 0
    for source, names, lines in tables:
        for line in lines:
            row = dict.fromkeys(heads)
            row.update({h: v for h, v in zip(names, line) if h})
            values = tuple(str(row[h]) for h in heads)
            if not any(v not in (None, "") for v in row.values()):
                continue
            if values in seen:
                doubles += 1
                continue
            seen.add(values)
            rows.append([v.isoformat() if hasattr(v, "isoformat") else v for v in (row[h] for h in heads)] + [source])
    print("表 %d 张，%d 行，去重 %d 行，%d 列" % (len(tables), len(rows), doubles, len(heads)))
    print(write_excel(str(output), rows, headers=[*heads, "来源文件"]))
    for name, why in skipped:
        print("跳过", name, why)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
