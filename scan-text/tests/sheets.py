"""自己编的办公纸：画着线的表格，和认字的模型在上面应该看到什么。没有一页来自真的文件。

一页是一个 Sheet：image 是图，lines 是整页那一遍认出来的行，second 是一格一格再读时依次读到的字。
Sheet.eyes() 是一个只认得这一页的假模型；save() 把几页的答案写进文件，给另一个进程里的 KnownEyes 用。
"""
from __future__ import annotations

import hashlib
import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

A4 = (1654, 2339)   # 200 dpi
CHINESE = ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
PEN = ("C:/Windows/Fonts/Inkfree.ttf", "C:/Windows/Fonts/segoesc.ttf")


def font(size, names=CHINESE):
    """没有这些字体的电脑上，汉字画成方框：假模型不看字的样子，只要那里有墨。"""
    for name in names:
        if os.path.exists(name):
            return ImageFont.truetype(name, size)
    return ImageFont.load_default(size)


class Sheet:
    def __init__(self, size=A4):
        self.image = Image.new("RGB", size, "white")
        self.lines, self.second, self.turned, self.tilt = [], [], 0, 0.0
        self.truth = []   # 每张表里真正写着什么：{(行, 列): 字}

    def write(self, text, x, y, *, size=27, colour="black", right=False, seen=None, score=.99, pen=False, stamp=False):
        """在 (x, y) 写一行，y 是正中间。seen：整页那一遍认成什么，写 "" 是没有找到。"""
        draw, face = ImageDraw.Draw(self.image), font(size, PEN if pen else CHINESE)
        wide = face.getlength(text)
        x = x - wide if right else x
        draw.text((x, y), text, font=face, fill=colour, anchor="lm")
        seen = text if seen is None else seen
        if seen:
            tall, rim = 1.55 * size, .25 * size
            quad = [[x - rim, y - tall / 2], [x + wide + rim, y - tall / 2], [x + wide + rim, y + tall / 2], [x - rim, y + tall / 2]]
            ends = [0.0] + [face.getlength(text[:i + 1]) for i in range(len(text))] if seen == text else [wide * i / len(seen) for i in range(len(seen) + 1)]
            at = [(rim + (a + b) / 2) / (wide + 2 * rim) for a, b in zip(ends, ends[1:])]
            self.lines.append({"text": list(seen), "at": at, "score": score, "quad": quad, **({"stamp": True} if stamp else {})})

    def table(self, xs, ys, words, *, merged=(), skip=(), ink="black", width=2, again=(), how=()):
        """画一张表。words：一行行的字，"" 是空格子，"\\n" 换行。merged：[(行, 列, 占几行, 占几列)]。
        skip：不画的边 ("h", 第几条横线, 第几列) 或 ("v", 第几条竖线, 第几行)。again：{(行, 列): 第二遍读成什么}。how：{(行, 列): write 的参数}。"""
        draw, again, how, gone = ImageDraw.Draw(self.image), dict(again), dict(how), set(skip)
        spans = {(r, c): (h, w) for r, c, h, w in merged}
        self.truth.append({(r, c): text for r, row in enumerate(words) for c, text in enumerate(row)})
        covered = {(r + i, c + j) for (r, c), (h, w) in spans.items() for i in range(h) for j in range(w) if i or j}
        for (r, c), (h, w) in spans.items():
            gone |= {("h", r + i, c + j) for i in range(1, h) for j in range(w)} | {("v", c + j, r + i) for i in range(h) for j in range(1, w)}
        for i, y in enumerate(ys):
            for c in range(len(xs) - 1):
                if ("h", i, c) not in gone:
                    draw.line((xs[c], y, xs[c + 1], y), fill=ink, width=width)
        for i, x in enumerate(xs):
            for r in range(len(ys) - 1):
                if ("v", i, r) not in gone:
                    draw.line((x, ys[r], x, ys[r + 1]), fill=ink, width=width)
        for r, row in enumerate(words):
            for c, text in enumerate(row):
                if (r, c) in covered:
                    del self.truth[-1][r, c]
                    continue
                if not text and (r, c) not in again:
                    continue
                h, w = spans.get((r, c), (1, 1))
                left, right, top, low = xs[c], xs[c + w], ys[r], ys[r + h]
                figure, pieces, more = text[:1].isdigit() or text[:1] in "-¥", text.split("\n"), how.get((r, c), {})
                for n, piece in enumerate(pieces):
                    middle = (top + low) / 2 + (n - (len(pieces) - 1) / 2) * 44
                    self.write(piece, right - 14 if figure else left + 14, middle, right=figure, **more)
                self.second += again[r, c].split("\n") if (r, c) in again else pieces
        return self

    def dark(self, x0, y0, x1, y1, colour=(40, 60, 90)):
        """先铺一块深色的底：表头。字和线画在它上面。"""
        ImageDraw.Draw(self.image).rectangle((x0, y0, x1, y1), fill=colour)
        return self

    def stamp(self, x, y, wide=280, colour=(214, 40, 48)):
        """一枚圆章：圈、五角星和一条字。盖在已经写好的东西上面，透出下面的字。"""
        over = Image.new("RGB", self.image.size, "white")
        draw = ImageDraw.Draw(over)
        draw.ellipse((x, y, x + wide, y + wide), outline=colour, width=9)
        cx, cy, r = x + wide / 2, y + wide / 2, wide / 6
        draw.polygon([(cx + r * (1 if i % 2 == 0 else .4) * math.sin(i * math.pi / 5), cy - r * (1 if i % 2 == 0 else .4) * math.cos(i * math.pi / 5)) for i in range(10)], fill=colour)
        draw.text((cx, y + .8 * wide), "财务专用章", font=font(30), fill=colour, anchor="mm")
        self.image = Image.fromarray(np.minimum(np.asarray(self.image), np.asarray(over)))
        return self

    def scanned(self, noise=7.0, seed=1):
        """扫描仪留下的颗粒。"""
        pixels = np.asarray(self.image).astype(np.float32) + np.random.default_rng(seed).normal(0, noise, (*self.image.size[::-1], 1))
        self.image = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
        return self

    def rotated(self, turn):
        """横着或倒着放进扫描仪：要再逆时针转 turn 度才是正的。字的位置跟着变。"""
        w, h = self.image.size
        back = {90: lambda x, y: (h - y, x), 180: lambda x, y: (w - x, h - y), 270: lambda x, y: (y, w - x)}[turn]
        for line in self.lines:
            line["level"], line["quad"] = line["quad"], [list(back(x, y)) for x, y in line["quad"]]
        self.level, self.image, self.turned = (w, h), self.image.rotate(-turn, expand=True), turn
        return self

    def leant(self, angle):
        """纸放歪了 angle 度（逆时针）。"""
        w, h = self.image.size
        a = math.radians(angle)
        for line in self.lines:
            line["level"], line["quad"] = line["quad"], [[w / 2 + (x - w / 2) * math.cos(a) + (y - h / 2) * math.sin(a), h / 2 - (x - w / 2) * math.sin(a) + (y - h / 2) * math.cos(a)] for x, y in line["quad"]]
        self.image, self.tilt = self.image.rotate(angle, resample=Image.BICUBIC, fillcolor="white"), -angle
        return self

    def found(self) -> dict:
        """整页那一遍的结果，形状和 see.Eyes.page 的一样。"""
        size = self.image.size
        lines = [{**line, "level": np.asarray(line.get("level", line["quad"]), float), "quad": np.asarray(line["quad"], float)} for line in self.lines]
        return {"turned": self.turned, "tilt": self.tilt, "size": size, "level": getattr(self, "level", size), "stamps": 0, "colour": False, "lines": lines}

    def eyes(self):
        sheet = self

        class One:
            def page(self, _image):
                return sheet.found()

            def spell_all(self, strips):
                assert len(strips) == len(sheet.second), "%d strips, %d words" % (len(strips), len(sheet.second))
                return [(list(text), [], .99) for text in sheet.second]
        return One()


def mark(image) -> str:
    return hashlib.sha256(repr(image.size).encode() + image.convert("RGB").tobytes()).hexdigest()


def save(path, sheets) -> None:
    rows = {mark(s.image): {"turned": s.turned, "tilt": s.tilt, "level": getattr(s, "level", s.image.size), "second": s.second,
                            "lines": [{k: np.asarray(v).tolist() if k in ("quad", "level") else v for k, v in line.items()} for line in s.lines]} for s in sheets}
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


class KnownEyes:
    """另一个进程里的假模型：认得 save() 写下的那几页（RUYI_SCAN_TEXT_EYES=tests.sheets:KnownEyes，FAKE_SHEETS=那个文件）。"""

    def __init__(self):
        with open(os.environ["FAKE_SHEETS"], encoding="utf-8") as fh:
            self.known, self.now = json.load(fh), None

    def page(self, image):
        row, self.now = self.known[mark(image)], None
        sheet = Sheet((1, 1))
        sheet.image, sheet.lines, sheet.second, sheet.turned, sheet.tilt, sheet.level = image, row["lines"], row["second"], row["turned"], row["tilt"], tuple(row["level"])
        self.now = sheet.eyes()
        return self.now.page(image)

    def spell_all(self, strips):
        return self.now.spell_all(strips)


# ── 编出来的几页 ─────────────────────────────────────────────────────────

XS, YS = [160, 330, 700, 900, 1120, 1400], [400, 470, 540, 610, 680, 750, 820]
GOODS = [["序号", "品名", "数量", "单价", "金额"], ["1", "铜垫圈", "120", "0.85", "102.00"], ["2", "滚动轴承", "16", "23.50", "376.00"], ["3", "密封胶", "8", "41.20", "329.60"],
         ["4", "六角螺栓", "300", "0.62", "186.00"], ["", "合计", "444", "", "993.60"]]


def goods(**more):
    """一张送货单：线都在，乘得对，加得对。"""
    return Sheet().table(XS, YS, GOODS, **more)


def merged():
    """两层表头，和一列占几行的部门。"""
    xs, ys = [160, 400, 640, 880, 1120, 1400], [400, 470, 540, 610, 680, 750]
    return Sheet().table(xs, ys, [["部门", "一月", "", "二月", ""], ["", "收入", "支出", "收入", "支出"], ["东区\n门店", "1,200", "830", "1,460", "905"], ["", "980", "410", "1,015", "388"], ["西区", "2,100", "1,350", "2,240", "1,402"]],
                         merged=[(0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 1, 2), (2, 0, 2, 1)])


def two():
    """一页两张表，上下排着，中间一行字。"""
    sheet = goods()
    sheet.write("本月另购办公用品如下", 160, 1000)
    return sheet.table([160, 700, 1000, 1400], [1100, 1170, 1240, 1310], [["名称", "数量", "金额"], ["复印纸", "12", "264.00"], ["墨盒", "3", "417.00"]])


def without_lines():
    """字排得整整齐齐，一条线也没有。"""
    sheet = Sheet()
    for r, row in enumerate(GOODS):
        for c, text in enumerate(row):
            if text:
                sheet.write(text, XS[c] + 14, (YS[r] + YS[r + 1]) / 2)
    return sheet


def handwriting():
    """签收单：印好的格子，蓝笔填的数量、日期和名字。"""
    pen = {"pen": True, "colour": (28, 60, 170), "size": 34}
    words = [["品名", "应收", "实收", "日期", "签收人"], ["铜垫圈", "120", "118", "12/3", "Lin"], ["密封胶", "8", "8", "12/4", "Zhao"], ["六角螺栓", "300", "300", "12/4", "Zhao"]]
    return Sheet().table([160, 480, 700, 920, 1160, 1400], [400, 480, 560, 640, 720], words, how={(r, c): pen for r in range(1, 4) for c in (2, 3, 4)})


def dashed():
    """空着的写一条横杠，层次用一二三数。"""
    words = [["层次", "项目", "上月", "本月"], ["一", "房租", "3,200.00", "3,200.00"], ["二", "水电", "—", "486.30"], ["三", "维修", "750.00", "—"], ["四", "保洁", "—", "—"], ["", "合计", "3,950.00", "3,686.30"]]
    return Sheet().table([160, 400, 760, 1080, 1400], [400, 470, 540, 610, 680, 750, 820], words)


def payroll(rows=16):
    """工资表：横着的一张纸，九列小字，实发等于应发减扣款。"""
    names = "周明 吴芳 郑凯 王静 冯磊 陈雪 褚强 卫兰 蒋涛 沈悦 韩冰 杨帆 朱琳 秦川 尤佳 许诺 何俊 吕萍".split()
    words, total = [["序号", "姓名", "基本工资", "加班费", "应发", "社保", "个税", "扣款合计", "实发"]], [0] * 7
    for n in range(rows):
        base, extra, social, tax = 520000 + n * 13700, (n * 7919) % 90000, 41250 + n * 610, (n * 3571) % 21000
        line = [base, extra, base + extra, social, tax, social + tax, base + extra - social - tax]
        total = [a + b for a, b in zip(total, line)]
        words.append([str(n + 1), names[n % len(names)]] + ["{:,.2f}".format(v / 100) for v in line])
    words.append(["", "合计"] + ["{:,.2f}".format(v / 100) for v in total])
    return Sheet(A4[::-1]).table([140, 250, 420, 660, 880, 1110, 1330, 1540, 1780, 2060], [220 + 62 * i for i in range(len(words) + 1)], words, how={(r, c): {"size": 23} for r in range(len(words)) for c in range(9)})


def english():
    words = [["Item", "Description", "Qty", "Unit price", "Amount"], ["PO-1042", "Steel bracket", "24", "$3.75", "$90.00"], ["PO-1043", "Rubber seal", "150", "$0.42", "$63.00"], ["PO-1051", "Hinge, left", "36", "$2.10", "$75.60"],
             ["PO-1077", "Hinge, right", "36", "$2.15", "$77.40"], ["", "Total", "246", "", "$306.00"]]
    return Sheet().table(XS, YS, words)


def bent():
    """手机斜着拍的：上下两边不一样长。"""
    sheet = payroll()
    w, h = sheet.image.size
    sheet.image = sheet.image.transform((w, h), Image.QUAD, (-30, -20, 24, h + 24, w - 30, h - 30, w + 34, 40), Image.BICUBIC, fillcolor="white")
    sheet.lines = []   # 字在哪里由真的模型去找；假的模型不用这一页
    return sheet


def only_level_lines():
    return goods(skip={("v", i, r) for i in range(6) for r in range(6)})


def statistics():
    """带注号的数、上标、年月、编号，和一列带单位的数：看着像数，存成数就错了。"""
    words = [["代码", "指标", "2025.10", "2025.9", "面积"], ["010451", "常住人口", "1218①", "1200", "12kg"], ["020019", "用电量", "503②", "486", "7kg"], ["031120", "排放量", "88③", "79", "3.5kg"], ["", "合计", "1809", "1765", ""]]
    sheet = Sheet().table(XS, YS[:6], words)
    return sheet.table([160, 480, 800, 1120, 1400], [1000, 1070, 1140, 1210], [["Region", "Sales", "Growth", "Staff"], ["North", "12.500", "4.2", "35"], ["South", "9.875", "3.1", "106"]])


def dark_header(line=(150, 150, 150)):
    """深色的两层表头，线是灰的，字是白的。"""
    xs, ys, white = [160, 400, 640, 880, 1120, 1400], [400, 470, 540, 610, 680], {"colour": "white"}
    words = [["部门", "一月", "", "二月", ""], ["", "收入", "支出", "收入", "支出"], ["东区", "1,200", "830", "1,460", "905"], ["西区", "2,100", "1,350", "2,240", "1,402"]]
    return Sheet().dark(160, 400, 1400, 540).table(xs, ys, words, ink=line, merged=[(0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 1, 2)], how={(r, c): white for r in (0, 1) for c in range(5)})


def invoice():
    """欧元的发票：品名里有 Consumables 和 Summer，合计是对的。"""
    words = [["No.", "Description", "Qty", "Price", "Amount"], ["1", "Consumables", "10", "€4.50", "€45.00"], ["2", "Oil filter", "3", "€12.00", "€36.00"], ["3", "Summer tyres", "4", "€85.00", "€340.00"], ["", "Total", "", "", "€421.00"]]
    return Sheet().table(XS, YS[:6], words)
