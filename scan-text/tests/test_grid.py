"""画着线的表格：哪些找得到，更要紧的是哪些说不做。都是自己画的小图，不用模型。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ruyi_scan_text import cells, grid

SIZE = (2339, 900)   # 和 A4 一样长的一条，所以就是 200 dpi
XS, YS = [200, 500, 800, 1100, 1400], [300, 380, 460, 540, 620]
NOTHING = {"tilt": 0.0, "lines": []}


def table(xs=XS, ys=YS, skip=(), ink=0, noise=0, width=2, mode="L", size=SIZE):
    """skip：不画的边 ("h", 第几条横线, 第几列) 或 ("v", 第几条竖线, 第几行)。"""
    image = Image.new(mode, size, "white")
    pen = ImageDraw.Draw(image)
    for i, y in enumerate(ys):
        for c in range(len(xs) - 1):
            if ("h", i, c) not in skip:
                pen.line((xs[c], y, xs[c + 1], y), fill=ink, width=width)
    for i, x in enumerate(xs):
        for r in range(len(ys) - 1):
            if ("v", i, r) not in skip:
                pen.line((x, ys[r], x, ys[r + 1]), fill=ink, width=width)
    if noise:
        pixels = np.asarray(image).astype(float) + np.random.default_rng(1).normal(0, noise, image.size[::-1])
        image = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
    return image


def find(image, page=NOTHING):
    seen = grid.look(image, page)
    return [(t["rows"], t["cols"]) for t in seen["tables"]], [r["why"] for r in seen["refused"]]


def line(text, x0, y0, x1, y1, score=.99):
    return {"text": list(text), "at": [(i + .5) / len(text) for i in range(len(text))], "score": score, "quad": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


class Found(unittest.TestCase):
    def test_the_size_of_the_picture_does_not_matter(self):
        image = table(skip={("v", 1, 0)})
        for part in (.75, 1, 1.5):
            self.assertEqual(find(image.resize((round(SIZE[0] * part), round(SIZE[1] * part)), Image.BICUBIC)), ([(4, 4)], []), part)

    def test_merged_cells(self):
        seen = grid.look(table(skip={("v", 1, 0), ("h", 2, 2)}), NOTHING)   # 第一行前两格合并，第三列第二、三行合并
        got = {(c["row"], c["col"]): (c["rowSpan"], c["colSpan"]) for c in seen["tables"][0]["cells"]}
        self.assertEqual((got[0, 0], got[1, 2], len(got)), ((1, 2), (2, 1), 14))

    def test_faint_broken_and_tilted(self):
        image = table(ink=150, noise=8)
        pen = ImageDraw.Draw(image)
        for x in range(230, 1400, 60):   # 每 7.5 毫米断开 1 毫米
            pen.rectangle((x, 290, x + 8, 630), fill=255)
        self.assertEqual(find(image.rotate(1.3, resample=Image.BICUBIC, fillcolor=255)), ([(4, 4)], []))

    def test_photographed_at_an_angle(self):
        image = table(ys=list(range(60, 861, 80)))
        bent = image.transform(image.size, Image.QUAD, (-20, -10, 20, 910, 2320, 880, 2360, 30), Image.BICUBIC, fillcolor=255)
        self.assertEqual(find(bent), ([(10, 4)], []))

    def test_a_page_is_laid_flat_again_from_what_was_stored(self):
        image = table(ys=list(range(60, 861, 80)))
        bent = image.transform(image.size, Image.QUAD, (-20, -10, 20, 910, 2320, 880, 2360, 30), Image.BICUBIC, fillcolor=255)
        flat = grid.look(bent, NOTHING)["flat"]
        self.assertTrue(flat.low, "it was bent")
        again = grid.Flat.restored(flat.stored())
        self.assertEqual(again.picture(bent).tobytes(), flat.picture(bent).tobytes())
        self.assertEqual(again.place(300, 400), flat.place(300, 400))

    def test_two_tables_that_nearly_touch(self):
        image = table()
        image.paste(table(ys=[300, 380, 460]).crop((0, 295, SIZE[0], 470)), (0, 624))
        self.assertEqual(find(image), ([(4, 4), (2, 4)], []))

    def test_a_dark_header_keeps_its_own_row(self):
        for shade, dividing in ((30, 255), (100, 0), (170, 0), (100, 255)):
            image = table(skip={("h", 0, c) for c in range(4)} | {("h", 1, c) for c in range(4)})
            pen = ImageDraw.Draw(image)
            pen.rectangle((200, 300, 1400, 380), fill=shade)   # 表头的底边没有线，只是一道台阶
            for x in XS[1:4]:
                pen.line((x, 300, x, 380), fill=dividing, width=2)
            self.assertEqual(find(image), ([(4, 4)], []), (shade, dividing))

    def test_grey_lines_in_a_dark_header(self):
        """线比底色浅一点点，也是线：不然表头的几格、甚至两层表头，会并成一格。"""
        for shade, dividing in ((60, 150), (60, 128), (0, 120), (110, 170), (80, 191)):
            image = table()
            pen = ImageDraw.Draw(image)
            pen.rectangle((200, 300, 1400, 460), fill=shade)   # 两层
            pen.line((500, 380, 1400, 380), fill=dividing, width=2)
            for x in XS[1:4]:
                pen.line((x, 300 if x != 800 else 380, x, 460), fill=dividing, width=2)
            for x, y in ((230, 380), (560, 340), (560, 420), (830, 420), (1130, 420)):   # 白字
                for n in range(3):
                    pen.line((x + 34 * n, y - 9, x + 34 * n + 24, y - 9), fill=255, width=3)
                    pen.line((x + 34 * n + 12, y - 12, x + 34 * n + 12, y + 14), fill=255, width=3)
            image = image.filter(ImageFilter.GaussianBlur(.7))
            image = Image.fromarray(np.clip(np.asarray(image) + np.random.default_rng(3).normal(0, 6, image.size[::-1]), 0, 255).astype(np.uint8))
            seen = grid.look(image, NOTHING)
            self.assertEqual([(t["rows"], t["cols"]) for t in seen["tables"]], [(4, 4)], (shade, dividing))
            self.assertEqual({(c["row"], c["col"], c["rowSpan"], c["colSpan"]) for c in seen["tables"][0]["cells"] if c["row"] < 2 and c["rowSpan"] * c["colSpan"] > 1}, {(0, 0, 2, 1), (0, 1, 1, 2)}, (shade, dividing))

    def test_a_frame_around_the_page_and_a_letter_that_touches_a_border(self):
        image = table()
        pen = ImageDraw.Draw(image)
        pen.rectangle((60, 60, 2280, 840), outline=0, width=3)
        pen.line((502, 420, 560, 420), fill=0, width=3)
        self.assertEqual(find(image), ([(4, 4)], []), "the frame around it is no second table that was not done")

    def test_a_stamp_adds_no_line(self):
        """章的圈有一段几乎是直的。有颜色的线不算；线自己就是红的，就还是线。"""
        for ink, colour in (("black", (214, 40, 48)), ("black", (60, 70, 190)), ((190, 60, 50), None)):
            image = table(ink=ink, mode="RGB")
            if colour:
                pen = ImageDraw.Draw(image)
                pen.line((650, 385, 652, 535), fill=colour, width=6)
                pen.line((1000, 300, 1000, 470), fill=colour, width=6)
            self.assertEqual(find(image), ([(4, 4)], []), (ink, colour))


    def test_a_ring_on_a_black_and_white_copy(self):
        """黑白复印件上的章没有颜色：圈的一段像一条竖线，但没有从头画到尾。那几格要请人看。"""
        image = table(ys=list(range(100, 661, 80)))
        ImageDraw.Draw(image).line((650, 368, 650, 502), fill=0, width=5)
        seen = grid.look(image, NOTHING)
        self.assertEqual([(t["rows"], t["cols"]) for t in seen["tables"]], [(7, 4)])
        self.assertEqual({(c["row"], c["col"]) for c in seen["tables"][0]["cells"] if c["crossed"]} & {(4, 1)}, {(4, 1)})
        image = table(ys=list(range(100, 661, 80)))
        ImageDraw.Draw(image).line((650, 340, 650, 500), fill=0, width=2)
        self.assertEqual(find(image)[0], [(7, 5)], "a line from border to border is one, even in two rows only")


class Refused(unittest.TestCase):
    def test_reasons(self):
        every = range(4)
        half = table()
        ImageDraw.Draw(half).rectangle((530, 370, 690, 390), fill=255)
        far = table()
        ImageDraw.Draw(far).line((800, 460, 1700, 460), fill=0, width=2)
        for name, image, why in (("open at the right", table(skip={("v", 4, r) for r in every}), "not_closed"), ("open at the top", table(skip={("h", 0, c) for c in every}), "not_closed"),
                                 ("half of a border is gone", half, "worn_border"), ("no upright lines", table(skip={("v", i, r) for i in range(5) for r in every}), "no_vertical_lines"),
                                 ("an L of three fields", table(skip={("v", 1, 0), ("h", 1, 0)}), "odd_cell"), ("a stroke that goes on", far, "line_goes_on"), ("only a frame", table([200, 1400], [300, 620]), "no_inner_lines")):
            with self.subTest(name):
                self.assertEqual(find(image), ([], [why]))

    def test_nothing_on_a_page_of_text(self):
        image = Image.new("L", SIZE, 255)
        pen = ImageDraw.Draw(image)
        for y in range(100, 800, 40):
            for x in range(100, 1500, 26):
                pen.line((x, y, x + 20, y), fill=0, width=3)
                pen.line((x + 10, y - 9, x + 10, y + 14), fill=0, width=3)
        self.assertEqual(find(image.filter(ImageFilter.GaussianBlur(.6)))[0], [])

    def left(self, image, page):
        """格子和字放在一起看以后，还剩几张表，和不做的原因。"""
        seen = grid.look(image, page)
        cells.place(seen, page)
        return len(seen["tables"]), [r["why"] for r in seen["refused"]]

    def test_a_line_worn_away_between_rows_of_figures(self):
        page = {"tilt": 0.0, "lines": [line("12.50", XS[c] + 100, y - 14, XS[c] + 200, y + 14) for c in range(4) for y in (340, 420, 500, 580)]}
        self.assertEqual(self.left(table(), page), (1, []))
        self.assertEqual(self.left(table(skip={("h", 2, c) for c in range(4)}), page), (0, ["row_line_missing"]))

    def test_two_columns_without_lines_between_the_rows(self):
        """只有两列的时候凑不够证据整张不做，但那两格里的好几行要请人看。"""
        xs, ys = [200, 700, 1200], [300, 380, 620]
        words = [line(word, x, y - 14, x + 27 * len(word), y + 14) for y, row in ((340, ("品名", "数量")), (420, ("铜线", "30")), (500, ("铝排", "12")), (580, ("线鼻", "200"))) for word, x in zip(row, (212, 712))]
        for name, lines, marked in (("three rows in one", words, True), ("one row", words[:2] + [line("铜线", 212, 486, 266, 514), line("30", 712, 486, 766, 514)], False), ("a text on two lines", words[:4] + [line("铝排", 212, 450, 266, 478)], False)):
            page = {"tilt": 0.0, "lines": lines}
            seen = grid.look(table(xs, ys), page)
            cells.place(seen, page)
            self.assertEqual([c["worn"] for c in seen["tables"][0]["cells"]], [False, False, marked, marked], name)

    def test_a_header_without_lines_in_it(self):
        """深色的表头常常不画里面的线。五个词并成一格，这一格就要请人看。"""
        body = [line("12.50", XS[c] + 40, y - 14, XS[c] + 120, y + 14) for c in range(4) for y in (420, 500, 580)]
        names = lambda *words: [line(word, x, 326, x + 27 * len(word), 354) for word, x in words]  # noqa: E731
        apart = names(("品名", 320), ("规格", 620), ("数量", 920), ("单价", 1220))
        at_once = line("品名规格数量单价", 320, 326, 1274, 354)   # 认字的模型把它们连成了一行
        at_once["at"] = [((XS[i // 2] + 120 + 27 * (i % 2 + .5)) - 320) / (1274 - 320) for i in range(8)]
        inner = {("v", i, 0) for i in (1, 2, 3)}
        for name, head, skip, worn in (("four words", apart, inner, True), ("read as one line", [at_once], inner, True), ("two storeys in one", [*names(("一月", 473), ("二月", 1073)), *names(("甲", 330), ("乙", 1230))], inner, True),
                                       ("a title", names(("二〇二五年十一月送货明细表", 640)), inner, False), ("合 计 set wide", names(("合", 560), ("计", 1010)), inner, False), ("one name at the left", names(("制单：王芳", 212)), inner, False),
                                       ("every line is there", apart, (), False)):
            page = {"tilt": 0.0, "lines": [*body, *head]}
            seen = grid.look(table(skip=skip), page)
            cells.place(seen, page)
            self.assertEqual([c["worn"] for t in seen["tables"] for c in t["cells"] if c["row"] == 0][0], worn, name)
            self.assertFalse(any(c["worn"] for t in seen["tables"] for c in t["cells"] if c["row"]), name)

    def test_a_stroke_through_empty_rows(self):
        page = {"tilt": 0.0, "lines": [line("12.50", XS[c] + 40, y - 14, XS[c] + 120, y + 14) for c in range(4) for y in (340, 580)]}
        image = table()
        ImageDraw.Draw(image).line((650, 380, 650, 540), fill=0, width=3)
        self.assertEqual(self.left(image, page), (0, ["line_divides_nothing"]))


if __name__ == "__main__":
    unittest.main()
