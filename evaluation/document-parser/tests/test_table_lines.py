"""The grid finder on drawn pages: what it must find, and above all what it must refuse or call doubtful."""
import sys
import tempfile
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


    # What a blind test with office forms found (30 pages, 86 probes). Before, all of these were silent.

    def test_a_dark_header_keeps_its_own_row(self):
        for ink, dividing in ((30, 255), (100, 0), (170, 0), (100, 255)):
            image, pen = page()
            pen.rectangle((200, 300, 1200, 380), fill=ink)         # the lower rim of the header is a step, there is no line
            grid(pen, skip={("h", 0, c) for c in range(3)} | {("h", 1, c) for c in range(3)})
            for x in XS[1:3]:
                pen.line((x, 300, x, 380), fill=dividing, width=2)
            self.assertEqual([(t["rows"], t["cols"], len(t["cells"]), t["doubt"]) for t in find(image)[0]], [(3, 3, 9, [])], (ink, dividing))

    def test_two_tables_that_nearly_touch_are_doubtful(self):
        for gap in (6, 9, 14):                                     # 0.8 to 1.8 mm
            image, pen = page()
            grid(pen)
            grid(pen, ys=[540 + gap, 620, 700])
            found = find(image)[0]
            self.assertTrue(len(found) == 2 or found and all(t["doubt"] for t in found), (gap, found))
            self.assertNotIn(6, [t["rows"] for t in found], "the gap is no row")

    def test_a_page_frame_with_a_double_line_is_no_table(self):
        image, pen = page()
        for off in (0, 12):
            pen.rectangle((60 + off, 60 + off, 1600 - off, 1150 - off), outline=0, width=2)
        grid(pen)
        self.assertEqual([(t["rows"], t["cols"]) for t in find(image)[0]], [(3, 3)])

    def test_a_table_without_vertical_lines_is_reported(self):
        image, pen = page()
        for y in YS:
            pen.line((200, y, 1200, y), fill=0, width=2)
        self.assertEqual([r["why"] for r in find(image)[1]], ["no vertical lines"])

    def test_a_red_stamp_does_not_open_the_grid_and_a_red_grid_is_one(self):
        for ink, stamp in ((0, (210, 30, 40)), (0, (250, 60, 60)), ((170, 60, 40), None), ((170, 60, 40), (225, 40, 50))):
            image = Image.new("RGB", (1654, 1200), "white")
            pen = ImageDraw.Draw(image)
            grid(pen, ink=ink)
            if stamp:
                pen.rectangle((1100, 430, 1400, 560), outline=stamp, width=5)     # its lines stick out of the table
            _, _, found, _ = table_lines.find_tables(image, 200)
            shapes = [(t["rows"], t["cols"]) for t in found]
            if stamp and ink:       # red on red: refusing is right, a wrong grid is not
                self.assertIn(shapes, ([(3, 3)], []))
            else:
                self.assertEqual(shapes, [(3, 3)], (ink, stamp))


class Cells(unittest.TestCase):
    """What a cell says about itself, with invented recognition."""

    def read(self, lines, draw=None):
        image, pen = page()
        grid(pen)
        if draw:
            draw(pen)
        with tempfile.TemporaryDirectory() as folder:
            image.save(Path(folder) / "p.png")
            result = table_lines.read_page(Path(folder) / "p.png", 200, {"lines": [
                {"text": text, "piece": i, "score": score, "quad": [[l, t], [r, t], [r, b], [l, b]]} for i, (text, score, (l, t, r, b)) in enumerate(lines)]})
        return {(c["row"], c["col"]): (c["text"], c["check"]) for c in result["tables"][0]["cells"]}

    def test_figures_below_each_other_are_not_one_figure(self):
        cells = self.read([("4", .99, (300, 304, 312, 326)), ("36", .99, (300, 330, 324, 352)), ("5", .99, (300, 355, 312, 377))])
        self.assertEqual(cells[0, 0], ("4\n36\n5", ["several figures"]))

    def test_a_line_across_a_border_is_marked_in_both_cells(self):
        cells = self.read([("586.38 30%", .99, (400, 325, 620, 355))])
        self.assertEqual([cells[0, c][1] for c in range(3)], [["runs across a border"], ["runs across a border"], []])

    def test_print_that_nobody_recognised(self):
        cells = self.read([("甲", .99, (220, 325, 250, 355))], lambda pen: pen.rectangle((900, 330, 930, 350), fill=0))
        self.assertEqual((cells[0, 2], cells[1, 2], cells[0, 0]), (("", ["something was not read"]), ("", []), ("甲", [])))

    def test_low_confidence_odd_figures_and_a_letter_among_figures(self):
        rows = [("16.209.60", .99, (820, 325, 960, 355)), ("12", .50, (820, 405, 850, 435)), ("一", .99, (220, 325, 250, 355))]
        cells = self.read(rows)
        self.assertEqual((cells[0, 2][1], cells[1, 2][1], cells[0, 0][1]), (["no figure is written like this"], ["not sure"], ["easily mistaken"]))


if __name__ == "__main__":
    unittest.main()
