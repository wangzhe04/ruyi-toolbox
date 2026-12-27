"""用真的认字模型读 tests/sheets.py 里自己编的几页，看哪些格子错了、错的有没有标出来。只在开发时用，不联网。

    python scan-text/scripts/try-tables.py <放结果的文件夹>

先设好 RUYI_SCAN_TEXT_DETECT、RUYI_SCAN_TEXT_READ（两个模型的文件夹）和 RUYI_SCAN_TEXT_ONNXRUNTIME（onnxruntime.dll）。
这些页面很容易，和做表格的程序又是一起写的：数字只用来发现改坏了什么，不能当作准确率。
"""
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from ruyi_scan_text import draft, see, tables  # noqa: E402
from ruyi_scan_text.cells import plain  # noqa: E402
from tests import sheets  # noqa: E402


def stamped():
    return sheets.goods().stamp(1180, 560)


PAGES = {"goods": sheets.goods, "faint": lambda: sheets.goods(ink=(178, 178, 178), width=1).leant(1.6).scanned(), "merged": sheets.merged, "two": sheets.two, "stamp": stamped,
         "quarter": lambda: sheets.goods().rotated(90), "head down": lambda: sheets.payroll().rotated(180), "three quarters": lambda: sheets.merged().rotated(270), "handwriting": sheets.handwriting, "dashes": sheets.dashed,
         "payroll": lambda: sheets.payroll().scanned(9), "english": sheets.english, "bent": sheets.bent, "no lines": sheets.without_lines, "level lines": sheets.only_level_lines}


def main(out: Path, only) -> None:
    out.mkdir(parents=True, exist_ok=True)
    eyes, pages, pictures, count, silent = see.make(), [], {}, 0, 0
    for number, (name, make) in enumerate(PAGES.items(), 1):
        if only and name not in only:
            continue
        sheet = make()
        began = time.perf_counter()
        found = eyes.page(sheet.image)
        middle = time.perf_counter()
        got = tables.read(eyes, sheet.image, found)
        pages.append({"page": number, "tables": got})
        pictures[number] = sheet.image
        print("%2d %-15s text %.1f s, tables %.1f s, turned %d, %s" % (number, name, middle - began, time.perf_counter() - middle, found["turned"], [r["why"] for r in got["refused"]] or "%d tables" % len(got["tables"])))
        for table, truth in zip(got["tables"], sheet.truth):
            read = {(c["row"], c["col"]): c for c in table["cells"]}
            count += len(truth)
            if set(read) != set(truth):
                print("     OTHER CELLS", sorted(set(read) ^ set(truth))[:9])
            for place, text in truth.items():
                cell = read.get(place)
                if cell and plain(cell["text"]) != plain(text):
                    silent += not cell["check"]
                    print("     %s %-9s %r read as %r %s" % ("marked  " if cell["check"] else "UNMARKED", place, text, cell["text"], cell["check"]))
            right = [c for p, c in read.items() if c["check"] and plain(c["text"]) == plain(truth.get(p, "?"))]
            print("     %d right cells with a mark: %s" % (len(right), [(c["text"], *c["check"]) for c in right][:8]))
    (out / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    for language in ("zh", "en"):
        draft.write(out / ("draft-%s.xlsx" % language), pages, pictures.__getitem__, language)
    print("%d cells, %d wrong without a mark" % (count, silent))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
