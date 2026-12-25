"""Tables from scans on small drawn pictures, without a model: what is read, what is refused, and what carries a warning."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import numpy as np
    from PIL import Image, ImageDraw
    import tables
except ImportError as missing:
    raise unittest.SkipTest(f"needs {missing.name}")

SIZE = (2339, 900)
XS, YS = [200, 500, 800, 1100, 1400], [300, 380, 460, 540, 620]
NOTHING = {"tilt": 0.0, "lines": []}


def grid(xs=XS, ys=YS, skip=(), ink=0, noise=0):
    """A strip as long as an A4 page at 200 dpi, with one table. skip: ("h", line, column) or ("v", line, row) that is not drawn."""
    image = Image.new("L", SIZE, 255)
    pen = ImageDraw.Draw(image)
    for i, y in enumerate(ys):
        for c in range(len(xs) - 1):
            if ("h", i, c) not in skip:
                pen.line((xs[c], y, xs[c + 1], y), fill=ink, width=2)
    for i, x in enumerate(xs):
        for r in range(len(ys) - 1):
            if ("v", i, r) not in skip:
                pen.line((x, ys[r], x, ys[r + 1]), fill=ink, width=2)
    if noise:
        pixels = np.asarray(image).astype(float) + np.random.default_rng(1).normal(0, noise, SIZE[::-1])
        image = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
    return image


def find(image, page=NOTHING):
    seen = tables.look(image, page)
    return [(t["rows"], t["cols"]) for t in seen["tables"]], [r["why"] for r in seen["refused"]]


def line(text, x0, y0, x1, y1, score=0.99):
    return {"text": list(text), "at": [(i + 0.5) / len(text) for i in range(len(text))], "score": score, "quad": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def cell(row, col, first, second=None, **more):
    return {"row": row, "col": col, "rowSpan": 1, "colSpan": 1, "first": first, "second": first if second is None else second, "sure": 0.99,
            "across": False, "stamp": False, "struck": False, "worn": False, "bar": 0.0, "left": 0.0, **more}


def judged(*cells):
    tables.judge({"cells": cells, "rows": 1 + max(c["row"] for c in cells)})
    return [(c["text"], bool(c["check"])) for c in cells]


class Grid(unittest.TestCase):
    def test_the_size_of_the_picture_does_not_matter(self):
        image = grid(skip={("v", 1, 0)})
        for part in (0.75, 1, 1.5):
            self.assertEqual(find(image.resize((round(SIZE[0] * part), round(SIZE[1] * part)), Image.BICUBIC)), ([(4, 4)], []), part)

    def test_faint_broken_and_tilted(self):
        image = grid(ink=150, noise=8)
        pen = ImageDraw.Draw(image)
        for x in range(230, 1400, 60):              # breaks of 1 mm every 7.5 mm
            pen.rectangle((x, 290, x + 8, 630), fill=255)
        self.assertEqual(find(image.rotate(1.3, resample=Image.BICUBIC, fillcolor=255)), ([(4, 4)], []))

    def test_photographed_at_an_angle(self):
        image = grid(ys=list(range(60, 861, 80)))
        bent = image.transform(image.size, Image.QUAD, (-20, -10, 20, 910, 2320, 880, 2360, 30), Image.BICUBIC, fillcolor=255)
        self.assertEqual(find(bent), ([(10, 4)], []))

    def test_two_tables_that_nearly_touch(self):
        image = grid()
        image.paste(grid(ys=[300, 380, 460]).crop((0, 295, SIZE[0], 470)), (0, 624))
        self.assertEqual(find(image), ([(4, 4), (2, 4)], []))

    def test_an_open_side_is_refused(self):
        self.assertEqual(find(grid(skip={("v", 4, r) for r in range(4)}))[0], [])

    def test_a_border_half_worn_away_is_refused(self):
        image = grid()
        ImageDraw.Draw(image).rectangle((530, 370, 690, 390), fill=255)
        self.assertEqual(find(image)[0], [])

    def test_a_line_worn_away_between_rows_of_figures_is_refused(self):
        page = {"tilt": 0.0, "lines": [line("12.50", XS[c] + 100, y - 14, XS[c] + 200, y + 14) for c in range(4) for y in (340, 420, 500, 580)]}
        self.assertEqual(self.whole(grid(), page), 1)
        self.assertEqual(self.whole(grid(skip={("h", 2, c) for c in range(4)}), page), 0)

    def test_a_stroke_through_empty_cells_is_refused(self):
        page = {"tilt": 0.0, "lines": [line("12.50", XS[c] + 40, y - 14, XS[c] + 120, y + 14) for c in range(4) for y in (340, 580)]}
        self.assertEqual(self.whole(grid(), page), 1)
        image = grid()
        ImageDraw.Draw(image).line((650, 380, 650, 540), fill=0, width=3)
        self.assertEqual(self.whole(image, page), 0)

    def whole(self, image, page):
        seen = tables.look(image, page)
        tables.place(seen, page)
        return len(seen["tables"])


class Reading(unittest.TestCase):
    def test_a_cell_is_read_alone_and_without_its_lines(self):
        image, strips = grid(), []
        pen = ImageDraw.Draw(image)
        pen.rectangle((470, 330, 494, 350), fill=0)
        pen.rectangle((506, 330, 530, 350), fill=0)
        page = {"tilt": 0.0, "lines": [line("3080", 440, 325, 560, 355)]}      # one line over two cells
        seen = tables.look(image, page)
        tables.place(seen, page)

        def spell_all(pictures):
            strips.extend(pictures)
            return [(list("30"), [], 0.99) for _ in pictures]
        tables.twice(seen, page, spell_all)
        self.assertEqual(len(strips), 2)
        for strip in strips:                      # a border would be a dark column from top to bottom
            self.assertLess((np.asarray(strip.convert("L")) < 128).all(axis=0).sum(), 1)
        self.assertEqual([(c["first"], c["second"], c["across"]) for c in seen["tables"][0]["cells"][:2]], [("30", "30", True), ("80", "30", True)])


class Judging(unittest.TestCase):
    def test_two_readings(self):
        self.assertEqual(judged(cell(0, 0, "586.38"), cell(1, 0, "合计"), cell(2, 0, "586.3", "586.38"), cell(3, 0, "586.3", "586.38", across=True)),
                         [("586.38", False), ("合计", False), ("586.3", True), ("586.38", True)])

    def test_what_no_one_writes(self):
        for text in ("3.134.58", ".9.5", "品名.", "P0-26", "HS-IT", "1,2345.0", "l"):
            self.assertEqual(judged(cell(0, 0, text)), [(text, True)])
        for text in ("3,134.58", "35×52×7", "2026-04-15", "A5", "备注：", ""):
            self.assertEqual(judged(cell(0, 0, text)), [(text, False)])

    def test_a_figure_against_its_column_and_its_row(self):
        rows = [("1", "2", "3.00", "6.00"), ("2", "4", "1.50", "6.00"), ("3", "5", "2.00", "10.00"), ("4", "2", "4.00", "8.00"), ("6", "3", "2.00", "8.00")]
        got = judged(*[cell(r, c, text) for r, row in enumerate(rows) for c, text in enumerate(row)])
        self.assertEqual([i for i, (_, marked) in enumerate(got) if marked], [16, 17, 18, 19])    # 6 after 4, and 3 x 2.00 is not 8.00

    def test_a_date_that_lost_its_stroke(self):
        got = judged(cell(0, 0, "日期"), *[cell(i, 0, text) for i, text in enumerate(("7/1", "7/2", "7/3", "717", "7/12", "7/30"), 1)])
        self.assertEqual([marked for _, marked in got], [False, False, False, False, True, False, False])

    def test_a_single_stroke_is_a_dash_unless_the_column_counts(self):
        self.assertEqual(judged(cell(0, 0, "12.50"), cell(1, 0, "一", bar=1.0)), [("12.50", False), ("—", False)])
        self.assertEqual(judged(cell(0, 0, "一", bar=1.0), cell(1, 0, "二"), cell(2, 0, "三"))[0], ("一", True))
        self.assertGreater(tables.bar(np.pad(np.ones((2, 27), bool), 20)), 0.9)
        for upright_or_long in (np.ones((20, 3), bool), np.ones((2, 120), bool)):
            self.assertEqual(tables.bar(np.pad(upright_or_long, 20)), 0.0)
        self.assertEqual(judged(cell(0, 0, "", bar=1.0)), [("—", True)])

    def test_a_signature_is_no_word(self):
        got = judged(cell(0, 0, "签收"), cell(1, 0, "NN"), cell(2, 0, "MV"), cell(3, 0, "0"), cell(1, 1, "PVC"), cell(2, 1, "PVC"), cell(3, 1, "PVC"))
        self.assertEqual([marked for _, marked in got], [False, True, True, True, False, False, False])

    def test_a_total_that_one_wrong_figure_explains(self):
        got = judged(cell(0, 0, "甲"), cell(0, 1, "12.50"), cell(1, 0, "乙"), cell(1, 1, "71.00"), cell(2, 0, "合计"), cell(2, 1, "23.50"))
        self.assertEqual([marked for _, marked in got], [False, False, False, True, False, True])   # 11.00, or a total of 83.50


if __name__ == "__main__":
    unittest.main()
