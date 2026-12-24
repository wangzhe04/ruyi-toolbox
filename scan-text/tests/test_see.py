"""前后的计算，不用模型：找块、量框、裁行、去重、摆正、换算回原图。"""
import math
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ruyi_scan_text import see


def bar(size, box, angle=0.0):
    """一张把握图：框里是 0.9，别处是 0。"""
    image = Image.new("L", size, 0)
    ImageDraw.Draw(image).polygon([tuple(p) for p in see.corners(*box, math.radians(angle)).tolist()], fill=255)
    return np.asarray(image, np.float32) / 255 * .9


class Finding(unittest.TestCase):
    def test_touching_pixels_are_one_piece(self):
        rows = ["11..1", "...1.", "1.1..", "1.1.1", "111.."]   # 一条斜线，一个 U，一个单独的点
        found = see.blobs(np.array([[c == "1" for c in r] for r in rows]))
        self.assertEqual(sorted(sum(b - a for _y, a, b in runs.tolist()) for runs in found), [1, 2, 9])
        self.assertEqual(see.blobs(np.zeros((4, 4), bool)), [])

    def test_the_frame_follows_the_line_and_grows_like_the_model_expects(self):
        for angle in (0, 2.5, -4):
            chance = bar((400, 200), (200, 100, 300, 20), angle)
            (runs,) = see.blobs(chance > see.INK)
            cx, cy, w, h, turned = see.frame(runs, chance)
            grow = 300 * 20 * 1.5 / (2 * 320)
            self.assertAlmostEqual(math.degrees(turned), angle, delta=.3)
            for got, want, off in ((cx, 200, 1.5), (cy, 100, 1.5), (w, 300 + 2 * grow, 4), (h, 20 + 2 * grow, 4)):
                self.assertAlmostEqual(got, want, delta=off)

    def test_an_upright_strip_is_measured_too(self):
        chance = bar((200, 400), (100, 200, 20, 300), 2)
        (runs,) = see.blobs(chance > see.INK)
        _x, _y, w, h, turned = see.frame(runs, chance)
        self.assertLess(w, h)
        self.assertAlmostEqual(math.degrees(turned), 2, delta=.4)

    def test_specks_and_faint_smudges_are_no_text(self):
        self.assertIsNone(see.frame(np.array([[5, 5, 7], [6, 5, 7]]), np.full((20, 20), .9, np.float32)))
        faint = bar((100, 60), (50, 30, 60, 12)) * .45
        (runs,) = see.blobs(faint > see.INK)
        self.assertIsNone(see.frame(runs, faint))


class Cutting(unittest.TestCase):
    def picture(self):
        image = Image.new("RGB", (300, 300), "white")
        ImageDraw.Draw(image).rectangle((50, 100, 149, 139), fill=(255, 0, 0))    # 左半红
        ImageDraw.Draw(image).rectangle((150, 100, 249, 139), fill=(0, 0, 255))   # 右半蓝
        return image

    def test_a_line_keeps_its_direction_and_shape(self):
        strip = see.cut(self.picture(), np.array([[50, 100], [250, 100], [250, 140], [50, 140]], float))
        self.assertEqual(strip.size, (240, 48))
        self.assertEqual((strip.getpixel((20, 24)), strip.getpixel((220, 24))), ((255, 0, 0), (0, 0, 255)))

    def test_a_standing_line_is_laid_down(self):
        image = self.picture().rotate(-90)   # 顺时针转：红的在上，蓝的在下
        strip = see.cut(image, np.array([[160, 50], [200, 50], [200, 250], [160, 250]], float))
        self.assertEqual(strip.size, (240, 48))
        self.assertEqual((strip.getpixel((20, 24)), strip.getpixel((220, 24))), ((255, 0, 0), (0, 0, 255)))   # 逆时针放倒：原来在上的到了左边

    def test_a_very_long_line_is_not_wider_than_the_model_can_take(self):
        self.assertEqual(see.cut(Image.new("RGB", (6000, 40)), np.array([[0, 0], [6000, 0], [6000, 40], [0, 40]], float)).width, see.WIDEST)


class Spelling(unittest.TestCase):
    def test_repeats_and_blanks(self):
        best, letters = np.array([0, 2, 2, 0, 2, 3, 0, 0]), ["", "甲", "乙", "丙", " "]
        text, at, score = see.spell(best, np.full(8, .5) + best / 10, letters, 1.0)
        self.assertEqual("".join(text), "乙乙丙")
        self.assertEqual(at, [1.5 / 8, 4.5 / 8, 5.5 / 8])
        self.assertAlmostEqual(score, (.7 + .7 + .8) / 3)

    def test_places_count_from_the_line_and_not_from_the_padding(self):
        _text, at, _score = see.spell(np.array([0, 1, 0, 1, 0, 0, 0, 0]), np.ones(8), ["", "甲"], .5)
        self.assertEqual(at, [1.5 / 4, 3.5 / 4])

    def test_nothing_recognised(self):
        self.assertEqual(see.spell(np.zeros(5, int), np.ones(5), [""], 1.0), ([], [], 0.0))


class Turning(unittest.TestCase):
    def test_places_on_the_level_page_go_back_to_the_original(self):
        original = Image.new("L", (400, 600), 255)
        ImageDraw.Draw(original).rectangle((90, 190, 109, 209), fill=0)
        for turn in (0, 90, 180, 270):
            for angle in (0, 3):
                level = original.rotate(turn, expand=True)
                size = level.size
                level = level.rotate(angle, resample=Image.BICUBIC, fillcolor=255) if angle else level
                ys, xs = np.nonzero(np.asarray(level) < 128)
                centre = [[xs.mean() + .5, ys.mean() + .5]] * 4
                back = see.back(centre, angle, turn, size, original.size)
                self.assertTrue(np.allclose(back, [100, 200], atol=1), (turn, angle, back[0]))

    def test_tilt_of_a_page_with_lines(self):
        page = Image.new("RGB", (1000, 1400), "white")
        for y in range(100, 1300, 40):
            ImageDraw.Draw(page).rectangle((100, y, 900, y + 14), fill="black")
        for angle in (0, 1.5, -3, 7, -12, 18):
            turned = page.rotate(angle, resample=Image.BICUBIC, fillcolor="white")
            self.assertAlmostEqual(see.tilt(turned), -angle, delta=.15)

    def test_faint_print_and_light_print_are_levelled_too_and_blank_pages_left_alone(self):
        for paper, ink in ((255, 170), (255, 225), (250, 90), (40, 240)):
            page = Image.new("RGB", (1000, 1400), (paper,) * 3)
            for y in range(100, 1300, 60):
                for x in (100, 500, 800):      # 短的，像表格
                    ImageDraw.Draw(page).rectangle((x, y, x + 60, y + 12), fill=(ink,) * 3)
            for angle in (0, 4):
                turned = page.rotate(angle, resample=Image.BICUBIC, fillcolor=(paper,) * 3)
                self.assertAlmostEqual(see.tilt(turned), -angle, delta=.2, msg=(paper, ink))
        self.assertEqual(see.tilt(Image.new("RGB", (800, 1000), "white")), 0)


class Reader(see.Eyes):
    """没有模型的眼睛：黑块就是文字。黑块左边一格是红的，正着读才有把握。"""

    def __init__(self):
        self.letters, self.detect, self.read, self.calls = ["", "正", " "], "detect", "read", 0

    def _run(self, session, value):
        self.calls += session == "read"
        if session == "detect":
            return (value.mean(axis=1, keepdims=True) < 0).astype(np.float32) * .9
        out = np.zeros((len(value), value.shape[3] // 8, 3), np.float32)
        for row, strip in enumerate(value):
            blue, _green, red = strip[:, 10:38].mean(axis=1)
            wide = int(np.flatnonzero(red < .9).max()) if (red < .9).any() else 0
            right = red[:wide // 3].mean() - blue[:wide // 3].mean() > red[-(wide // 3):].mean() - blue[-(wide // 3):].mean() if wide > 30 else False
            left_red = (red - blue)[:max(1, wide // 3)].mean() > (red - blue)[wide - wide // 3:max(1, wide)].mean()
            out[row, 1, 1] = .95 if left_red or right and left_red else .4
            out[row, :, 0] = .01
        return out


class WholePage(unittest.TestCase):
    def page(self):
        image = Image.new("RGB", (800, 1100), "white")
        pen = ImageDraw.Draw(image)
        for y in range(100, 1000, 90):
            pen.rectangle((100, y, 600, y + 30), fill="black")
            pen.rectangle((100, y, 200, y + 30), fill=(200, 0, 0))
        return image

    def test_every_way_up_gives_the_same_lines_on_the_original(self):
        for turn in (0, 90, 180, 270):
            image = self.page().rotate(turn, expand=True)
            found = Reader().page(image)
            self.assertEqual((found["turned"], len(found["lines"])), ((360 - turn) % 360, 10), turn)
            for line in found["lines"]:   # 第一个角总是这一行开头的那个角，那里是红的
                a, b, _c, d = (np.array(p) for p in line["quad"])
                x, y = a + .15 * (b - a) + .5 * (d - a)
                r, g, _b2 = image.getpixel((int(x), int(y)))
                self.assertTrue(r > 150 and g < 90, (turn, x, y, (r, g)))

    def test_a_sideways_page_full_of_short_pieces(self):
        image = self.page()
        for y in range(100, 1000, 45):         # 比长行多得多的短块，看不出方向
            ImageDraw.Draw(image).rectangle((660, y, 685, y + 22), fill="black")
        found = Reader().page(image.rotate(90, expand=True))
        self.assertEqual((found["turned"], len(found["lines"])), (270, 30))

    def test_a_long_screenshot_is_read_in_pieces_and_nothing_is_cut(self):
        image = Image.new("RGB", (600, 6000), "white")
        tops = list(range(40, 5900, 70))
        for y in tops:
            ImageDraw.Draw(image).rectangle((40, y, 540, y + 28), fill="black")
        found = Reader().page(image)
        middles = sorted(float(line["quad"][:, 1].mean()) for line in found["lines"])
        self.assertEqual(len(middles), len(tops))
        self.assertTrue(np.allclose(middles, [y + 14 for y in tops], atol=4))

    def test_an_upright_page_is_read_only_once(self):
        eyes = Reader()
        eyes.page(self.page())
        self.assertEqual(eyes.calls, 2)   # 十行，一批最多八行

    def test_an_empty_page(self):
        self.assertEqual(Reader().page(Image.new("RGB", (500, 700), "white"))["lines"], [])


class Stamps(unittest.TestCase):
    def sheet(self):
        image = Image.new("RGB", (1000, 1400), "white")
        return image, ImageDraw.Draw(image)

    def test_a_round_stamp_is_one_stamp(self):
        image, pen = self.sheet()
        pen.ellipse((600, 900, 780, 1080), outline=(220, 40, 40), width=5)
        pen.regular_polygon((690, 990, 25), 5, fill=(220, 40, 40))
        (found,) = see.stamps(see.red(see.tinted(image)))
        self.assertTrue(all(abs(a - b) <= 15 for a, b in zip(found, (600, 900, 780, 1080))), found)

    def test_red_lines_of_a_form_and_red_words_are_none(self):
        image, pen = self.sheet()
        for y in range(200, 801, 100):
            pen.line((100, y, 900, y), fill=(170, 60, 40), width=3)
        for x in (100, 500, 900):
            pen.line((x, 200, x, 800), fill=(170, 60, 40), width=3)
        pen.rectangle((100, 1000, 140, 1020), fill=(220, 0, 0))
        self.assertEqual(see.stamps(see.red(see.tinted(image))), [])

    def test_a_stamp_on_the_lines_of_a_form_of_nearly_the_same_colour(self):
        """增值税发票：褐色的格子和表头，红章盖在右下角。修前章和格子连成一片，就说「没有章」，章下面的字没了也不提。"""
        for ink in ((152, 85, 45), (205, 45, 45)):
            image, pen = self.sheet()
            for y in (200, 300, 340, 600, 700, 900):
                pen.line((100, y, 900, y), fill=ink, width=3)
            for x in (100, 250, 400, 520, 640, 760, 900):
                pen.line((x, 200, x, 900), fill=ink, width=3)
            for y in range(620, 700, 20):                                  # 表里还有一块小格子
                pen.line((400, y, 640, y), fill=ink, width=3)
            for x in (110, 140, 270, 300, 330, 410, 440, 530, 560, 650, 680, 770, 800):
                self.sign(pen, x, 305, ink)
            self.assertEqual(see.stamps(see.red(see.tinted(image))), [], ink)
            pen.ellipse((680, 830, 840, 990), outline=(225, 90, 95), width=6)
            pen.regular_polygon((760, 910, 24), 5, fill=(225, 90, 95))
            for soft in (image, image.filter(ImageFilter.GaussianBlur(.8))):
                found = see.stamps(see.red(see.tinted(soft)))
                self.assertTrue(any(all(abs(a - b) <= 25 for a, b in zip(box, (680, 830, 840, 990))) for box in found), (ink, found))

    def test_a_coloured_ground_is_no_paper(self):
        """幻灯片的底色、照片里的桌面。按它折算的话，灰的方块会变成红的。"""
        for ground in ((100, 160, 220), (120, 180, 235), (110, 190, 190), (190, 140, 105)):
            image = Image.new("RGB", (1000, 700), ground)
            ImageDraw.Draw(image).rectangle((400, 200, 600, 340), fill=(120, 120, 120))
            self.assertEqual(see.stamps(see.red(see.tinted(image))), [], ground)

    def sign(self, pen, x, y, ink):
        """有空隙的字：外框加一横一竖。实心的方块看不出底色从笔画中间透出来。"""
        pen.rectangle((x, y, x + 25, y + 29), outline=ink, width=3)
        pen.line((x, y + 15, x + 25, y + 15), fill=ink, width=3)
        pen.line((x + 12, y, x + 12, y + 29), fill=ink, width=3)

    def test_words_on_a_coloured_ground_are_under_no_stamp(self):
        for ink in ((255, 235, 120), (255, 255, 0), (170, 240, 140), (255, 180, 210)):
            image, pen = self.sheet()
            pen.rectangle((90, 190, 400, 240), fill=ink)                   # 整行都涂了
            pen.rectangle((150, 290, 220, 340), fill=ink)                  # 只涂了两个字
            pen.ellipse((140, 330, 290, 480), outline=(220, 50, 50), width=7)
            for y in (200, 300, 400):
                for x in range(100, 300, 32):
                    self.sign(pen, x, y, "black")
            self.assertEqual(self.crossed(image, 200, 300, 400), [False, False, True], ink)

    def test_only_black_print_with_red_across_it_is_marked(self):
        image, pen = self.sheet()
        for y, ink in ((100, "black"), (200, "black"), (300, (220, 0, 0))):
            for x in range(100, 300, 20):
                pen.rectangle((x, y, x + 9, y + 30), fill=ink)
        pen.line((90, 80, 310, 150), fill=(220, 40, 40), width=8)      # 红的压在第一行上
        pen.line((90, 236, 310, 236), fill=(220, 40, 40), width=3)     # 第二行下面有一条红线
        self.assertEqual(self.crossed(image, 100, 200, 300), [True, False, False])

    def test_a_blue_stamp_counts_and_a_coloured_background_does_not(self):
        image, pen = self.sheet()
        pen.rectangle((90, 190, 310, 240), fill=(255, 235, 120))      # 荧光笔
        for y in (100, 200):
            for x in range(100, 300, 20):
                pen.rectangle((x, y, x + 9, y + 30), fill="black")
        pen.line((90, 80, 310, 150), fill=(40, 60, 200), width=8)
        for x in range(100, 300, 20):                                  # 蓝笔写的一行
            pen.rectangle((x, 300, x + 9, 330), fill=(25, 35, 95), outline=(60, 80, 190))
        self.assertEqual(self.crossed(image, 100, 200, 300), [True, False, False])

    def test_a_blue_link_or_a_highlighted_word_inside_a_black_line_is_no_stamp(self):
        image, pen = self.sheet()
        pen.rectangle((95, 190, 185, 240), fill=(255, 235, 120))
        for y in (100, 200):
            for x in range(100, 300, 20):
                pen.rectangle((x, y, x + 9, y + 30), fill=(30, 60, 210) if y == 100 and x > 190 else "black")
        self.assertEqual(self.crossed(image, 100, 200), [False, False])

    def test_coloured_paper_changes_nothing(self):
        for paper in ((250, 238, 170), (250, 205, 215), (205, 230, 250)):
            image = Image.new("RGB", (1000, 1400), paper)
            pen = ImageDraw.Draw(image)
            for y in (100, 200):
                for x in range(100, 300, 20):
                    pen.rectangle((x, y, x + 9, y + 30), fill=(25, 24, 20))
            pen.ellipse((150, 90, 330, 190), outline=(205, 40, 45), width=6)
            self.assertEqual(self.crossed(image, 100, 200), [True, False], paper)
            self.assertEqual(len(see.stamps(see.red(see.tinted(image)))), 1, paper)

    def crossed(self, image, *tops):
        return [see.crossed(np.asarray(image), np.array([[95, y - 5], [305, y - 5], [305, y + 36], [95, y + 36]], float)) for y in tops]

    def test_print_that_runs_off_the_picture(self):
        """直着的、有点歪的、暗的都一样。扫描仪的黑边和表格的竖线不是字；裁得紧的，字没碰到边就不算。"""
        rows = list(range(150, 1300, 150))
        for tilt in (0, .3, 1, 2, -1.5):
            for bright in (255, 150):
                for left, want in ((-96, True), (60, False)):
                    big = Image.new("L", (1800, 2200), 255)
                    pen = ImageDraw.Draw(big)
                    for y in rows:
                        for x in range(400 + left, 1000, 32):
                            self.sign(pen, x, 400 + y, 75)
                    scan = big.rotate(-tilt, Image.BICUBIC, fillcolor=255).crop((400, 400, 1400, 1800)).point(lambda v, b=bright: v * b // 255).convert("RGB")
                    level = np.asarray((scan.rotate(tilt, resample=Image.BICUBIC, fillcolor=(255, 255, 255)) if tilt else scan).convert("L"))
                    got = []
                    for y in rows:
                        ink = np.flatnonzero((level[y + 2:y + 28] < .6 * bright).any(axis=0))
                        x0, x1 = max(0, int(ink.min()) - 6), int(ink.max()) + 6
                        quad = np.array([[x0, y - 6], [x1, y - 6], [x1, y + 36], [x0, y + 36]], float)
                        got.append(see.at_the_edge(np.asarray(scan), see.back(quad, tilt, 0, scan.size, scan.size)))
                    if want:
                        self.assertGreaterEqual(sum(got), len(rows) - 2, (tilt, bright, got))   # 转歪以后，有的行头正好落在两个字中间
                    else:
                        self.assertFalse(any(got), (tilt, bright, got))
        for name, box in (("black border", (0, 0, 5, 1400)), ("line of a table", (0, 60, 2, 400))):
            image, pen = self.sheet()
            pen.rectangle(box, fill="black")
            for x in range(12, 300, 32):
                self.sign(pen, x, 200, "black")
            self.assertFalse(see.at_the_edge(np.asarray(image), np.array([[2, 194], [300, 194], [300, 236], [2, 236]], float)), name)

    def test_the_sheet_counts_and_not_what_lies_around_it(self):
        """照片里桌子占了大半，或者桌子是黑的；很黄的纸。"""
        for around, paper in (((60, 50, 45), (228, 226, 220)), ((40, 40, 42), (228, 226, 220)), ((190, 140, 105), (228, 226, 220)), ((255, 247, 153),) * 2, ((255, 225, 140),) * 2):
            image = Image.new("RGB", (1000, 1400), around)
            pen = ImageDraw.Draw(image)
            pen.rectangle((60, 60, 560, 660), fill=paper)
            for y in (200, 400):
                for x in range(100, 300, 32):
                    self.sign(pen, x, y, (30, 30, 30))
            pen.ellipse((140, 130, 290, 280), outline=(210, 45, 45), width=7)
            self.assertEqual(self.crossed(image, 200, 400), [True, False], (around, paper))

    def test_the_reds_of_stamps(self):
        for ink in ((220, 50, 50), (230, 80, 40), (240, 90, 40), (235, 95, 45), (225, 85, 45), (255, 69, 0), (240, 100, 60), (200, 40, 60)):
            image, pen = self.sheet()
            pen.ellipse((600, 900, 780, 1080), outline=ink, width=6)
            self.assertEqual(len(see.stamps(see.red(see.tinted(image)))), 1, ink)


class Models(unittest.TestCase):
    def test_a_missing_model_is_named(self):
        with self.assertRaisesRegex(see.ModelError, "找文字的模型"):
            see.Eyes(Path(__file__).parent, Path(__file__).parent)

    def test_without_the_folders_nothing_is_guessed(self):
        kept = {n: os.environ.pop(n, None) for n in (see.DETECT, see.READ, "RUYI_SCAN_TEXT_EYES")}
        try:
            with self.assertRaisesRegex(see.ModelError, "组件管理器"):
                see.make()
        finally:
            os.environ.update({k: v for k, v in kept.items() if v is not None})

    def test_every_class_of_the_model_has_its_letter(self):
        letters = see.LETTERS.read_text("utf-8").rstrip("\n").split("\n")
        self.assertEqual((len(letters), len(set(letters))), (18708, 18708))   # 模型有 18710 类：再加空白和空格


@unittest.skipUnless(all(os.environ.get(n) for n in (see.DETECT, see.READ)), "needs the two models")
class Real(unittest.TestCase):
    def test_the_sheet_that_comes_with_it(self):
        with Image.open(Path(see.__file__).with_name("check.png")) as sheet:
            for turn in (0, 90, 180):
                found = see.make().page(sheet.convert("RGB").rotate(turn, expand=True))
                self.assertEqual("".join("".join(line["text"]) for line in found["lines"]).replace(" ", ""), "RUYI20261,234.56")


if __name__ == "__main__":
    unittest.main()
