"""用真的认字模型读 tests/sheets.py 里自己编的几页，看哪些格子错了、错的有没有标出来。只在开发时用，不联网。

    python scan-text/scripts/try-tables.py <放结果的文件夹> [页面的名字 …]

先设好 RUYI_SCAN_TEXT_DETECT、RUYI_SCAN_TEXT_READ（两个模型的文件夹）和 RUYI_SCAN_TEXT_ONNXRUNTIME（onnxruntime.dll）。
这些页面很容易，和做表格的程序又是一起写的：数字只用来发现改坏了什么，不能当作准确率。
"""
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

from ruyi_scan_text import draft, see, tables  # noqa: E402
from ruyi_scan_text.xlsx import column  # noqa: E402
from tests import sheets  # noqa: E402
from tests.test_draft import Workbook  # noqa: E402

BLUE, GREY = (60, 70, 190), (45, 45, 45)
ALIKE = {**{n: n - 0xFEE0 for n in range(0xFF01, 0xFF5F)}, **str.maketrans("—–−√、", "---✓,")}


def same(a, b):
    """不借程序自己的比法，不然它看错的地方这里也看不出来：全角半角、长短横杠不算不同，1218① 和 12181 不同。"""
    return "".join(a.split()).translate(ALIKE) == "".join(b.split()).translate(ALIKE)


def amount(text):
    """这几个字是多少。不是一个数就回 None。"""
    text = "".join(text.split()).translate(ALIKE)
    share, owed = text.endswith("%"), text.startswith("(") and text.endswith(")")
    try:
        value = Decimal("".join(c for c in text if c not in ",¥$€£元%()+"))
    except InvalidOperation:
        return None
    return (-value if owed else value) / (100 if share else 1)


def worse(sheet, part=.75, blur=.8, noise=8, quality=60, ink=1.0):
    """扫得差的样子：缩小、模糊、颗粒、压得很小的 JPG；ink 小于 1 是印得淡。"""
    image = sheet.image.filter(ImageFilter.GaussianBlur(blur))
    image = image.resize([int(n * part) for n in image.size], Image.BICUBIC)
    pixels = 255 - (255 - np.asarray(image).astype(np.float32)) * ink
    pixels += np.random.default_rng(len(sheet.second)).normal(0, noise, (*pixels.shape[:2], 1))
    data = io.BytesIO()
    Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8)).save(data, "JPEG", quality=quality)
    sheet.image = Image.open(io.BytesIO(data.getvalue())).convert("RGB")
    return sheet


def fax(sheet):
    grey = np.asarray(sheet.image.convert("L").filter(ImageFilter.GaussianBlur(1.1))).astype(np.float32)
    sheet.image = Image.fromarray(((grey + np.random.default_rng(len(sheet.second)).normal(0, 25, grey.shape) > 150) * 255).astype(np.uint8)).convert("RGB")
    return sheet


PAGES = {
    "goods": sheets.goods, "faint": lambda: sheets.goods(ink=(178, 178, 178), width=1).leant(1.6).scanned(), "merged": sheets.merged, "two": sheets.two,
    "red stamp": lambda: sheets.goods().stamp(1180, 560), "blue stamp": lambda: sheets.goods().stamp(850, 480, colour=BLUE), "grey stamp": lambda: sheets.goods().stamp(850, 480, colour=GREY), "stamp on payroll": lambda: sheets.payroll().stamp(1500, 700, 360),
    "quarter": lambda: sheets.goods().rotated(90), "head down": lambda: sheets.payroll().rotated(180), "three quarters": lambda: sheets.merged().rotated(270), "bent": sheets.bent, "leant payroll": lambda: worse(sheets.payroll().leant(-3.2), .9),
    "handwriting": sheets.handwriting, "handwriting 150": lambda: worse(sheets.handwriting()), "dashes": sheets.dashed, "dashes 150": lambda: worse(sheets.dashed()), "dashes fax": lambda: fax(sheets.dashed()),
    "payroll": lambda: sheets.payroll().scanned(9), "payroll 150": lambda: worse(sheets.payroll()), "payroll 120": lambda: worse(sheets.payroll(), .6, noise=6, quality=50), "payroll pale": lambda: worse(sheets.payroll(), 1, .9, 9, ink=.45), "payroll fax": lambda: fax(sheets.payroll()),
    "goods 150": lambda: worse(sheets.goods()), "goods fax": lambda: fax(sheets.goods()), "english": sheets.english, "english 130": lambda: worse(sheets.english(), .65), "english fax": lambda: fax(sheets.english()),
    "statistics": sheets.statistics, "statistics 150": lambda: worse(sheets.statistics()), "dark header": sheets.dark_header, "dark header 150": lambda: worse(sheets.dark_header()), "dark header without lines": lambda: sheets.dark_header((40, 60, 90)), "euro": sheets.invoice,
    "no lines": sheets.without_lines, "level lines": sheets.only_level_lines}


def main(out: Path, only) -> None:
    out.mkdir(parents=True, exist_ok=True)
    eyes, pages, pictures, truths = see.make(), [], {}, {}
    for number, (name, make) in enumerate(PAGES.items(), 1):
        if only and name not in only:
            continue
        sheet = make()
        began = time.perf_counter()
        found = eyes.page(sheet.image)
        middle = time.perf_counter()
        got = tables.read(eyes, sheet.image, found)
        pages.append({"page": number, "tables": got})
        pictures[number], truths[number] = sheet.image, (name, sheet.truth)
        print("%2d %-16s text %.1f s, tables %.1f s, turned %d, %s" % (number, name, middle - began, time.perf_counter() - middle, found["turned"], [r["why"] for r in got["refused"]] or "%d tables" % len(got["tables"])), flush=True)
    (out / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    for language in ("en", "zh"):
        path = out / ("draft-%s.xlsx" % language)
        path.unlink(missing_ok=True)   # 上一次的不能当成这一次的
        said = draft.write(path, pages, pictures.__getitem__, language)
    book, count, wrong, silent, needless, numbers = Workbook(path.read_bytes()) if said["tables"] else None, 0, 0, 0, 0, 0
    names = iter(t["sheet"] for t in said["tables"])
    for page in pages:
        name, truth = truths[page["page"]]
        for table, words in zip(page["tables"]["tables"], [*truth, *[{}] * len(page["tables"]["tables"])]):
            print("%2d %s" % (page["page"], name))
            sheet, read = book.sheet(next(names)), {(c["row"], c["col"]): c for c in table["cells"]}
            print("     " + sheet["A2"][0])
            if {place[0] for place in read} != {place[0] for place in words}:   # 少了一行，后面的都对不上号：看多出来的那一格有没有标
                print("     OTHER ROWS, not counted; marked: %s" % [(place, cell["text"], cell["check"]) for place, cell in read.items() if cell["check"]][:3])
                continue
            count += len(words)
            if set(read) != set(words):
                print("     OTHER CELLS", sorted(set(read) ^ set(words))[:9])
            for place, text in words.items():
                if (cell := read.get(place)) is None:
                    continue
                if not same(cell["text"], text):
                    wrong += 1
                    silent += not cell["check"]
                    print("     %s %-9s %r read as %r %s" % ("marked  " if cell["check"] else "UNMARKED", place, text, cell["text"], cell["check"]))
                stored, want = sheet["%s%d" % (column(place[1]), place[0] + draft.TABLE + 1)][0], amount(text)
                if isinstance(stored, float) and (want is None or abs(stored - float(want)) > 1e-9):   # 看工作簿里真正存着的数
                    numbers += 1
                    print("     WRONG NUMBER %s %r is stored as %r" % (place, text, stored))
                elif not isinstance(stored, float) and want is not None and not cell["check"]:
                    print("     kept as text %s %r" % (place, text))
            right = [c for p, c in read.items() if c["check"] and same(c["text"], words.get(p, "?"))]
            needless += len(right)
            if right:
                print("     %d right cells with a mark: %s" % (len(right), [(c["text"], *c["check"]) for c in right][:6]))
    print("%d pages, %d cells, %d wrong, %d of them without a mark, %d wrong numbers in the workbook; %d right cells with a mark" % (len(pages), count, wrong, silent, numbers, needless))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
