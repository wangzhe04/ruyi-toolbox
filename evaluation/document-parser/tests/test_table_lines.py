"""The grid finder on drawn pages: what it must find, and above all what it must refuse or call doubtful."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    import table_lines
    from scan_text import tilt
except ImportError as missing:
    raise unittest.SkipTest(f"needs {missing.name}")

XS, YS = [200, 500, 800, 1200], [300, 380, 460, 540]


def page():
    image = Image.new("L", (1654, 1200), 255)
    return image, ImageDraw.Draw(image)


def grid(pen, xs=XS, ys=YS, width=2, ink=0, skip=()):
    """skip: ("h", row line, column) or ("v", column line, row) that is not drawn."""
    for i, y in enumerate(ys):
        for c in range(len(xs) - 1):
            if ("h", i, c) not in skip:
                pen.line((xs[c], y, xs[c + 1], y), fill=ink, width=width)
    for i, x in enumerate(xs):
        for r in range(len(ys) - 1):
            if ("v", i, r) not in skip:
                pen.line((x, ys[r], x, ys[r + 1]), fill=ink, width=width)


def find(image, dpi=200):
    return table_lines.tables(*table_lines.page_lines(image, dpi))


class Grid(unittest.TestCase):
    def test_plain_grid(self):
        image, pen = page()
        grid(pen)
        found, refused = find(image)
        self.assertEqual([(t["rows"], t["cols"], len(t["cells"]), t["doubt"]) for t in found], [(3, 3, 9, [])])
        self.assertEqual(refused, [])

    def test_merged_cells(self):
        image, pen = page()
        grid(pen, skip={("v", 1, 0), ("h", 2, 2)})   # first row: two columns in one; last column: rows 2 and 3 in one
        cells = {(c["row"], c["col"]): (c["rowSpan"], c["colSpan"]) for c in find(image)[0][0]["cells"]}
        self.assertEqual((cells[0, 0], cells[1, 2], len(cells)), ((1, 2), (2, 1), 7))

    def test_a_table_without_vertical_lines_is_refused(self):
        image, pen = page()
        for y in YS:
            pen.line((200, y, 1200, y), fill=0, width=2)
        self.assertEqual(find(image)[0], [])

    def test_an_open_side_is_refused(self):
        for skip in ({("v", 0, r) for r in range(3)}, {("h", 0, c) for c in range(3)}):
            image, pen = page()
            grid(pen, skip=skip)
            found, refused = find(image)
            # Taking the closed rest for the table would drop a whole column without a word.
            self.assertEqual(found, [], skip)
            self.assertEqual([r["why"] for r in refused], ["not closed on all sides"])

    def test_a_small_break_is_bridged_and_a_large_one_is_doubtful(self):
        image, pen = page()
        grid(pen)
        pen.rectangle((600, 377, 607, 383), fill=255)          # 1 mm out of a line
        self.assertEqual([t["doubt"] for t in find(image)[0]], [[]])
        pen.rectangle((560, 377, 700, 383), fill=255)          # half of a border is gone
        found = find(image)[0]
        self.assertEqual([len(t["doubt"]) for t in found], [1])
        self.assertEqual(found[0]["doubt"][0], ["row", 1, 1])

    def test_a_cell_that_is_no_rectangle_is_refused(self):
        image, pen = page()
        grid(pen, skip={("v", 1, 0), ("h", 1, 0)})             # an L of three fields
        found, refused = find(image)
        self.assertEqual((found, [r["why"] for r in refused]), ([], ["a cell that is no rectangle"]))

    def test_a_letter_that_touches_a_border_adds_no_row(self):
        image, pen = page()
        grid(pen)
        pen.line((502, 420, 560, 420), fill=0, width=3)        # like the bar of a large letter right beside the line
        self.assertEqual([(t["rows"], t["cols"], t["doubt"]) for t in find(image)[0]], [(3, 3, [])])

    def test_two_tables_and_a_frame(self):
        image, pen = page()
        grid(pen)
        grid(pen, ys=[700, 780, 860])
        pen.rectangle((60, 60, 1600, 1150), outline=0, width=3)   # a frame around the page is no table
        found, _ = find(image)
        self.assertEqual(sorted((t["rows"], t["cols"]) for t in found), [(2, 3), (3, 3)])

    def test_faint_noisy_and_tilted(self):
        image, pen = page()
        grid(pen, ink=120, width=1)
        noise = np.random.default_rng(3).normal(0, 9, (1200, 1654))
        image = Image.fromarray(np.clip(np.asarray(image.filter(ImageFilter.GaussianBlur(0.6)), dtype=float) + noise, 0, 255).astype("uint8")).rotate(2.3, resample=Image.BICUBIC, fillcolor=255)
        angle = tilt(image)
        self.assertAlmostEqual(angle, -2.3, delta=0.15)
        found, _ = find(image.rotate(angle, resample=Image.BICUBIC, fillcolor=255))
        self.assertEqual([(t["rows"], t["cols"], len(t["cells"])) for t in found], [(3, 3, 9)])

    def test_nothing_on_a_page_of_text_strokes(self):
        image, pen = page()
        for y in range(100, 1100, 40):          # rows of short strokes, as dense print makes them
            for x in range(100, 1500, 26):
                pen.line((x, y, x + 20, y), fill=0, width=3)
                pen.line((x + 10, y - 9, x + 10, y + 14), fill=0, width=3)
                pen.line((x, y + 14, x + 20, y + 14), fill=0, width=3)
        self.assertEqual(find(image)[0], [])


if __name__ == "__main__":
    unittest.main()
