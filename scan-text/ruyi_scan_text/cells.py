"""格子里写着什么，哪些要请人看。每一格读两遍：一遍是整页里认出来的，一遍是把这一格单独裁下来再认。

两遍不一样、写法不像、和同一列的别的格子不像、加起来不对，都记下原因（代号在 check 里，给人看的话在 words.py）。
没有原因不等于没有错。
"""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
import itertools
import math
import re
import statistics
import unicodedata

import numpy as np
from PIL import Image

from . import see
from .grid import MM
from .lines import FIGURE as FIGURES, LOW, odd_figure

ROOM = 5.0        # 毫米：一格里两段字隔得这么开，像是中间本来有条线
SURE = .91        # 把握低于这个的格子要标出来：传真上两遍都认错成一样的，把握是 0.88 到 0.90
SPECK = .4        # 平方毫米：认出来的字都没有盖住的墨，比一个脏点大
RELATIONS = 6     # 一张表里真的算式不会比这更多
STROKE = 1.2      # 毫米：空格子里有这么长的一笔，就不能说它是空的
ALIKE = set("Oo○〇0一—-lI1丨|")   # 一格里只有这么一个字时，常常弄混
DASHES = set("-_~一二.,:'`")      # 一条横杠会被认成什么，旁边也许还有个脏点
TICKS = set("✓x")
TOTAL = re.compile(r"(本[日周旬月季期页年])?(合计|总计|小计|共计|总额)(:|\([^\d+=×-]*\))*|(sub|grand)?[ -]?(totals?|sum)(:|\([^\d+=×-]*\))*", re.I)   # 整个标签就是「合计」：上面的数该加得起来
TOTALLED = re.compile(r"合计|总计|小计|共计|总额|\b(sub-?|grand )?(totals?|sum)\b", re.I)   # 标签里有这个词：利润总额、Total assets。也许是合计，也许只是一项
PART = re.compile(r"其中|减[:去免少]|扣[除减]|折扣|优惠|less\b|of which|incl|discount|allowance", re.I)   # 这一行是上一行的一部分，或者要减掉
HEADING = {"年度", "年份", "栏次", "行次", "项目", "名称", "品名", "产品", "指标", "类别", "地区", "科目", "部门", "月份", "日期", "姓名", "year", "item", "description", "region", "product", "category", "account"}   # 旁边的 2025、1 2 3 是表头
FIGURE = re.compile(r"[¥$€£]?[+\-]?[¥$€£]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?[%元€£]?")
OWED = re.compile(r"\([¥$€£]?(\d{1,3}(,\d{3})+(\.\d+)?|\d+\.\d+)\)")   # (1,234.00) 是负数；(3) 是编号
UNIT = re.compile(r"[+\-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?(?![年月日号:/.])\D{1,8}|[A-Z]{1,3}[¥$]?[\d,]+\.\d\d", re.I)   # 12kg、6,400(含税)、HK$88.00：有人会去加的数，却存不成数字
MONTH = re.compile(r"(19|20)\d\d\.(0?[1-9]|1[0-2])")   # 2025.10 是十月，存成数就成了 2025.1
DAY = re.compile(r"(19|20)\d\d(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])")
CODED = re.compile(r".*(?<![序\d一二三四五六七八九十])号码?|.*([编代条邮]码|电话|邮编|日期)|(.*\W)?(codes?|phone|tel|mobile|fax|zip|postcode|dates?|no|id)\W?", re.I)   # 表头这样写的，下面是编号，不是数量
TWINS = re.compile(r"[A-Za-z][0O]|[0O][A-Za-z]|[A-Z][1lI](?![a-z])|\d[OolI]|[OolI]\d")   # PO 还是 P0
CODE = re.compile(r"(?=[A-Za-z0-9./-]*[A-Za-z])(?=[A-Za-z0-9./-]*[0-9-])[A-Za-z0-9./-]*[IlO]|[ΦφØ⌀]")   # HS-1T 还是 HS-IT
SIZE = re.compile(r"(?<![A-Za-z\d.])(\d+(\.\d+)?([mcdk]?m|m[lgA]|k?g|t|k?[WV]|Hz|MPa|pcs)|M\d\d?)(?![A-Za-z\d])")   # 300ml、50kg、M10：0 和 1 挨着字母，也不会是 O 和 l
SPECKLED = re.compile(r"[.,:;][.,:;-]|^[.,:;'`·•*]|[.,;'`·•*]$|[\u4e00-\u9fff][.'`]")


# ── 文字 ─────────────────────────────────────────────────────────────────

def small(c):
    """①、⑴、²、½ 这样的字：旁边的注号或者上标，不是数字的一位。"""
    return unicodedata.category(c) == "No"


def half(text):
    """全角变半角。注号和上标不动：折进来的话，1218① 就成了 12181。"""
    return "".join("".join(part) if kept else unicodedata.normalize("NFKC", "".join(part)) for kept, part in itertools.groupby(text, small))


def plain(text):
    """比较两遍的时候只看这个：空格、全角半角、长短横杠都不算不同。"""
    return half("".join(text.split())).translate(str.maketrans("、。—–−·•一√", ",.---..-✓"))


def value(text):
    """格子里是一个数字时，它是多少；百分数和 Excel 一样除以一百。不是数字、或者像是两个数（412 50），回 None。"""
    if len(re.findall(r"\S*\d\S*", text)) > 1:
        return None
    text = plain(text)
    if OWED.fullmatch(text):
        return -Decimal(re.sub(r"[^\d.]", "", text))
    if FIGURE.fullmatch(text):
        amount = Decimal(re.sub(r"[^\d.\-]", "", text))
        return amount.scaleb(-2) if text.endswith("%") else amount
    return None


def number(text, month=False):
    """能放心写成数字的，回 (写进 Excel 的数, 显示格式)。拿不准的回 None，照原样留着文字。

    编号不是数字：007、手机号、订单号。中间有空格的可能是两个数。认成「一」的负号也不算数。
    2025.10 多半是十月；month 是说这一列看得出是金额，它就是两千多。"""
    if len(re.findall(r"\S*\d\S*", text)) != 1:
        return None
    text = half("".join(text.split())).replace("−", "-")
    owed = bool(OWED.fullmatch(text))
    if not owed and not FIGURE.fullmatch(text) or DAY.fullmatch(text) or MONTH.fullmatch(text) and not month:
        return None
    digits = re.sub(r"\D", "", text)
    whole = re.sub(r"\D", "", text.partition(".")[0])
    if len(digits) > 15 or len(whole) > 1 and whole[0] == "0" or len(whole) >= 11 and "," not in text:
        return None
    amount, parts = value(text), len(re.sub(r"\D", "", text.partition(".")[2]))
    shown = ("#,##0" if "," in text else "0") + ("." + "0" * parts if parts else "")
    before, after = (next(('"%s"' % c for c in "¥$€£元" if c in part), "") for part in (text[:-1], text[-1]))
    shown = before + shown + ("%" if text.endswith("%") else after)
    if owed:
        shown = "%s;(%s)" % (shown, shown)
    elif "+" in text:
        shown = "+%s;-%s;%s" % (shown, shown, shown)
    return format(amount, "f"), shown


def odd(text):
    """里面有没有人这样写的数字：3.134.58。"""
    return any(odd_figure(m[0]) for m in FIGURES.finditer(text))


def broad(text):
    """这段字最宽该有几个字宽。①、■、✓ 和汉字一样宽，大写的数字笔画更满。"""
    return sum(1.2 if c in "壹贰叁肆伍陆柒捌玖拾佰仟" else 1 if ord(c) > 0x245F else .3 if c in ".,:;-/ " else .62 for c in text if not c.isspace())


def decimals(text):
    return len(plain(text).rstrip("%)元€£").partition(".")[2])


def precision(text):
    return decimals(text) + (2 if plain(text).endswith("%") else 0)


def shape(text):
    """7/12 和 10/3 是一种写法，717 是另一种。"""
    if value(text) is not None:
        return "n%" if plain(text).endswith("%") else "n"
    text = plain(text)
    return re.sub(r"[\u4e00-\u9fff]+", "字", re.sub(r"[A-Za-z]+", "A", re.sub(r"\d+", "9", text)))


# ── 字归到格子 ───────────────────────────────────────────────────────────

def place(seen, page) -> None:
    """每个字按它自己的位置归到格子里：table["inside"] = {第几格: [字]}。字和格子对不上的表挪到 refused。"""
    good = []
    for table in seen["tables"]:
        table["inside"], (l, t, r, b) = defaultdict(list), table["box"]
        for index, (line, quad) in enumerate(zip(page["lines"], seen["quads"])):
            (ax, ay), (bx, by), (cx, cy), (dx, dy) = quad
            space = False
            for c, f in zip(line["text"], line["at"]):
                x, y = (ax + dx) / 2 * (1 - f) + (bx + cx) / 2 * f, (ay + dy) / 2 * (1 - f) + (by + cy) / 2 * f
                if not c.isspace() and l <= x <= r and t <= y <= b:
                    k = min(range(len(table["cells"])), key=lambda i: outside(table["cells"][i]["box"], x, y))
                    table["inside"][k].append({"c": c, "px": x, "py": y, "line": index, "space": space})   # 空格记在它后面那个字上
                space = c.isspace()
        if why := unsound(table, seen):
            seen["refused"].append({"box": table["box"], "why": why})
        else:
            good.append(table)
    seen["tables"] = good


def outside(box, x, y):
    return max(box[0] - x, x - box[2], 0) + max(box[1] - y, y - box[3], 0)


def unsound(table, seen):
    """字和格子对得上吗？对不上就说为什么，整张不做。只有一两处可疑的格子记下来：struck 有线穿过字，worn 可能是好几格。"""
    pieces = defaultdict(list)   # 第几格 -> 里面的一段段字
    for k, group in table["inside"].items():
        for index in sorted({c["line"] for c in group}):
            part = [c for c in group if c["line"] == index]
            pieces[k].append((min(c["px"] for c in part), max(c["px"] for c in part), statistics.mean(c["py"] for c in part), value("".join(c["c"] for c in part)) is not None))
    struck = set()
    for k, cell in enumerate(table["cells"]):
        cell["struck"], cell["worn"] = cell["crossed"], (cell["worn"] or cell["colSpan"] > 1) and spread(cell, table["inside"].get(k, []), table, seen["quads"])
        for index in {c["line"] for c in table["inside"].get(k, [])}:
            quad = seen["quads"][index]
            top, low = (quad[0][1] + quad[1][1]) / 2, (quad[2][1] + quad[3][1]) / 2
            if any(top + (low - top) * .3 < edge < low - (low - top) * .3 for edge in (cell["box"][1], cell["box"][3])):
                cell["struck"] = True
                struck.add(index)
    for index in {c["line"] for group in table["inside"].values() for c in group}:
        chars = sorted((c["px"], k, c["c"]) for k, group in table["inside"].items() for c in group if c["line"] == index)
        tall, here = seen["quads"][index][3][1] - seen["quads"][index][0][1], [k for _x, k, _c in chars]
        for (x, k, c), (x1, k1, c1) in zip(chars, chars[1:]):
            wide = [ord(n) > 0x2E7F for n in (c, c1)]
            if k != k1 and wide[0] == wide[1] and min(here.count(k), here.count(k1)) > 1 and x1 - x < .2 * tall * (2 + sum(wide)):   # 一个词被分到两格
                struck.add(index)
                table["cells"][k]["struck"] = table["cells"][k1]["struck"] = True
    for k, cell in enumerate(table["cells"]):
        if pieces[k] and all(p[3] for p in pieces[k]) and lonely(cell, table):
            return "cells_unclear"
    if len(struck) > 2:
        return "line_through_print"
    if idle(table):
        return "line_divides_nothing"
    for way, span in (("row", "rowSpan"), ("col", "colSpan")):   # 好几格都在同一处空开：两行或两列之间的线磨没了
        for n in range(table[way + "s"]):
            split, whole = [], 0
            for k, cell in enumerate(table["cells"]):
                if cell[way] != n or cell[span] != 1 or not pieces[k]:
                    continue
                if way == "row":
                    at = sorted(pieces[k], key=lambda p: p[2])
                    apart = any(b[2] - a[2] > (ROOM if a[3] and b[3] else 1.4 * ROOM) * MM for a, b in zip(at, at[1:]))
                else:
                    at = sorted(pieces[k])
                    apart = any(b[0] - a[1] > ROOM * MM and abs(b[2] - a[2]) < MM for a, b in zip(at, at[1:]))
                split, whole = split + [cell] * apart, whole + 1
            if len(split) >= 3 and len(split) >= .6 * whole:
                return "row_line_missing" if way == "row" else "column_line_missing"
            if len(split) == 2 >= .6 * whole:   # 表太小，证据不够整张不做：这两格请人看
                split[0]["worn"] = split[1]["worn"] = True
    return None


def spread(cell, group, table, quads):
    """合并的一格里，几段字各在原来的一小格里：中间的线磨掉了，或者像深色的表头那样，本来就没有画。真的合并的一格，字从中间跨过去。

    上下两行字各占一小行很平常，只有那里剩着一点线的痕迹时才算。"""
    if TOTAL.fullmatch(plain("".join(c["c"] for c in sorted(group, key=lambda c: c["px"])))):   # 「合      计」分开写
        return False
    homes, pieces = set(), []
    for c in sorted(group, key=lambda c: (c["line"], c["px"])):
        tall = quads[c["line"]][3][1] - quads[c["line"]][0][1]
        if pieces and pieces[-1][-1]["line"] == c["line"] and c["px"] - pieces[-1][-1]["px"] < 1.2 * tall:
            pieces[-1].append(c)
        else:   # 一行里空开一大段，也是两段
            pieces.append([c])
    for piece in pieces:
        fields = {(next((i for i in range(cell["row"], cell["row"] + cell["rowSpan"]) if table["ys"][i] <= c["py"] <= table["ys"][i + 1]), None) if cell["worn"] else 0,
                   next((i for i in range(cell["col"], cell["col"] + cell["colSpan"]) if table["xs"][i] <= c["px"] <= table["xs"][i + 1]), None)) for c in piece}
        if len(fields) == 1:
            homes |= fields
    if len(homes) == 1 and len(pieces) == 1 and any(c["c"].isdigit() for c in group):   # 一个数偏在一边，正好在后面那一小格里：前面那格也许本来是空的。写在正中间的不算
        (_row, col), (l, _t, r, _b) = next(iter(homes)), cell["box"]
        if col != cell["col"] and abs((min(c["px"] for c in group) + max(c["px"] for c in group) - l - r) / 2) > .1 * (r - l):
            cell["home"] = col
    return len(homes) > 1


def idle(table):
    """一条竖线有的行没有，有的行里两边又都是空的：是划过空行的一笔，不是格子的线。"""
    owner = {(r, c): k for k, cell in enumerate(table["cells"]) for r in range(cell["row"], cell["row"] + cell["rowSpan"]) for c in range(cell["col"], cell["col"] + cell["colSpan"])}
    for col in range(1, table["cols"]):
        pairs = [(owner[r, col - 1], owner[r, col]) for r in range(table["rows"])]
        apart = [pair for pair in pairs if pair[0] != pair[1]]
        if len(apart) < len(pairs) and not any(table["inside"].get(k) for pair in apart for k in pair):
            return True
    return False


def rare(table) -> None:
    """一条线只在少数几行（或几列）里画着，别处都跨过去：可能是章的边或者一笔，它两边的格子要请人看。

    整张表都是这样的是登记表，格子本来就不整齐，不算。"""
    owner = {(r, c): k for k, cell in enumerate(table["cells"]) for r in range(cell["row"], cell["row"] + cell["rowSpan"]) for c in range(cell["col"], cell["col"] + cell["colSpan"])}
    found, count = [], table["rows"] + table["cols"] - 2
    for way in (0, 1):   # 竖线、横线
        lines, along = (table["cols"], table["rows"]) if way == 0 else (table["rows"], table["cols"])
        for n in range(1, lines):
            pairs = [(owner[(i, n - 1) if way == 0 else (n - 1, i)], owner[(i, n) if way == 0 else (n, i)]) for i in range(along)]
            apart = {pair for pair in pairs if pair[0] != pair[1]}
            if along >= 4 and sum(a != b for a, b in pairs) <= along / 3:
                found.append(apart)
    for apart in found if len(found) <= max(1, .3 * count) else ():
        for pair in apart:
            for k in pair:
                mark(table["cells"][k], "rare_line")


def lonely(cell, table):
    """四周都是单独的小格，只有它是合并的：前后的线都在，偏偏这里少了一条。"""
    r, c, r1, c1 = cell["row"], cell["col"], cell["row"] + cell["rowSpan"], cell["col"] + cell["colSpan"]
    if (r1 - r > 1) == (c1 - c > 1):
        return False
    single = {(k["row"], k["col"]) for k in table["cells"] if k["rowSpan"] == k["colSpan"] == 1}
    around = [(q, n) for q in (r - 1, r1) for n in range(c, c1)] if c1 - c > 1 else [(n, q) for q in (c - 1, c1) for n in range(r, r1)]
    return all(spot in single for spot in around)


def side(cell, group) -> str:
    """字在格子里靠哪边："" 是靠左或者写满了，"right"、"center"。草稿里也这样放，好对照。"""
    if not group:
        return ""
    before, after = min(c["px"] for c in group) - cell["box"][0], cell["box"][2] - max(c["px"] for c in group)
    if before + after < .3 * (cell["box"][2] - cell["box"][0]) or before < .5 * after:
        return ""
    return "right" if after < .5 * before else "center"


# ── 读第二遍 ─────────────────────────────────────────────────────────────

def rows_of(group, tall):
    """一格里的字，从上到下一行行。"""
    rows = []
    for c in sorted(group, key=lambda c: c["py"]):
        if rows and c["py"] - statistics.mean(x["py"] for x in rows[-1]) < .5 * tall:
            rows[-1].append(c)
        else:
            rows.append([c])
    return [sorted(row, key=lambda c: c["px"]) for row in rows]


def joined(row):
    """分开认出来的几段之间空一格：12 和 34 挨着，不是 1234。"""
    out, before = "", None
    for c in row:
        out += (" " if out and (c["space"] or c["line"] != before) else "") + c["c"]
        before = c["line"]
    return out


def strip(seen, box, top, low):
    """格子里的一行，单独裁下来，不带四周的线，做成认字的模型要的样子。没有墨就回 None。"""
    rim, tall = .45 * MM, low - top
    l, t, r, b = int(box[0] + rim), int(max(box[1] + rim, top)), int(box[2] - rim) + 1, int(min(box[3] - rim, low)) + 1
    if r - l < 3 or b - t < 3:
        return None
    columns = np.flatnonzero((seen["dark"][t:b, l:r] > 40).sum(axis=0) >= 2)
    if not len(columns):
        return None
    l, r = max(l, l + int(columns[0]) - 3), min(r, l + int(columns[-1]) + 4)
    part = seen["image"].crop((l, t, r, b))
    paper, side = tuple(int(n) for n in np.percentile(np.asarray(part).reshape(-1, 3), 75, axis=0)), int(.25 * tall)
    whole = Image.new("RGB", (r - l + 2 * side, max(1, int(tall))), paper)
    whole.paste(part, (side, t - int(top)))
    return whole.resize((max(16, min(see.WIDEST, math.ceil(see.HIGH * whole.width / whole.height))), see.HIGH), Image.BICUBIC)


def longest(flags):
    """一行里连着有墨的最长一段，几个像素。"""
    edges = np.flatnonzero(np.diff(np.pad(flags.astype(np.int8), ((0, 0), (1, 1))).ravel()))
    return int((edges[1::2] - edges[::2]).max()) if len(edges) else 0


def bar(inked):
    """墨有多大一部分在一条横杠里，横杠的长短像个破折号。没有这样的一条就是 0。"""
    rows, high = inked.sum(axis=1), int(MM)
    if inked.sum() < .2 * MM * MM or len(rows) < high:
        return 0.0
    bands = np.convolve(rows, np.ones(high, int), "valid")
    top = int(np.argmax(bands))
    columns = np.flatnonzero(inked[top:top + high].any(axis=0))
    long = max((len(run) for run in np.split(columns, np.flatnonzero(np.diff(columns) > 2) + 1)), default=0)
    return float(bands[top] / inked.sum()) if 1.5 * MM <= long <= 8 * MM else 0.0


def raised(inked):
    """最后一个字又小又高：1250 后面的注号，或者 12³。认字的模型会把它当成又一位数字。"""
    columns = np.flatnonzero(inked.sum(axis=0) >= 2)
    signs = [np.flatnonzero(inked[:, run].any(axis=1)) for run in np.split(columns, np.flatnonzero(np.diff(columns) > 1) + 1) if len(run)]
    tall = [rows[-1] - rows[0] for rows in signs]
    if len(signs) < 2:
        return False
    first = signs[int(np.argmax(tall[:-1]))]   # 前面最高的那个字：它的上边、下边和高矮
    return .3 * max(tall[:-1]) < tall[-1] < .75 * max(tall[:-1]) and signs[-1][0] < first[0] + .2 * max(tall[:-1]) and signs[-1][-1] < first[-1] - .25 * max(tall[:-1])


def twice(seen, page, spell_all) -> None:
    """每一格的两遍，和判断要用的东西：first、second、sure（两遍里较低的把握）、across（那一行跨过了格子的边）、
    stamp（在章的范围里，或者章压着字）、left（没有认出来的墨，平方毫米）、stroke（里面最长的一笔，毫米）、bar、
    hand（有颜色、又不是红色的墨：多半是蓝笔写的）、raised（只有一行字时，最后一个字又小又高）、wide（只有一行字时，有墨的地方一共多宽，按这一行的高矮算）。"""
    if not seen["tables"]:
        return
    waiting, homes, unread, pixels = [], defaultdict(set), seen["dark"].copy(), see.tinted(seen["image"])
    reds = see.red(pixels)
    marks, pen = see.stamps(reds) if reds.any() else [], see.coloured(pixels) & ~reds
    for quad in seen["quads"]:
        xs, ys = [x for x, _ in quad], [y for _, y in quad]
        unread[max(0, int(min(ys)) - 2):max(0, int(max(ys)) + 3), max(0, int(min(xs)) - 2):max(0, int(max(xs)) + 3)] = 0
    for table in seen["tables"]:
        for k, group in table["inside"].items():
            for c in group:
                homes[c["line"]].add((id(table), k))
        for k, cell in enumerate(table["cells"]):
            group, box = table["inside"].get(k, []), cell["box"]
            heights = [seen["quads"][c["line"]][3][1] - seen["quads"][c["line"]][0][1] for c in group]
            tall = statistics.median(heights) if heights else 0
            rows, rim = rows_of(group, tall), int(.7 * MM)
            inner = slice(max(0, int(box[1]) + rim), max(0, int(box[3]) - rim)), slice(max(0, int(box[0]) + rim), max(0, int(box[2]) - rim))
            here = seen["dark"][inner]
            ground = 45 + (float(np.median(here)) if here.size else 0)   # 格子自己可能有底色
            left, inked = unread[inner] > ground, here > ground
            under = np.zeros_like(inked)
            for l, t, r, b in marks:   # 章的范围里，又真的有红色
                rows_in, cols_in = slice(max(0, t - inner[0].start), max(0, b - inner[0].start)), slice(max(0, l - inner[1].start), max(0, r - inner[1].start))
                under[rows_in, cols_in] |= reds[inner][rows_in, cols_in]
            cell.update(first="\n".join(joined(row) for row in rows), side=side(cell, group), sure=min((page["lines"][c["line"]]["score"] for c in group), default=1.0),
                        across=any(len(homes[c["line"]]) > 1 for c in group), stamp=any(page["lines"][c["line"]].get("stamp") for c in group) or under.sum() > SPECK * MM * MM,
                        left=float(left.sum()) / MM / MM, bar=bar(inked), stroke=max(longest(left), longest(left.T)) / MM if left.size else 0.0,
                        raised=len(rows) == 1 and raised(inked), hand=bool(inked.any()) and float((pen[inner] & inked).sum()) > .3 * inked.sum(), wide=float((inked.sum(axis=0) >= 2).sum() / tall) if len(rows) == 1 and tall else 0.0)
            spans = [(statistics.mean(c["py"] for c in row) - tall / 2, statistics.mean(c["py"] for c in row) + tall / 2) for row in rows]
            if not rows and cell["left"] > SPECK:   # 整页那一遍根本没有找到的字
                ys = np.flatnonzero(left.sum(axis=1) >= 2)
                if len(ys):
                    top, low = box[1] + rim + ys[0], box[1] + rim + ys[-1]
                    more = max(1.0 * MM, .2 * (low - top))
                    spans = [(top - more, low + more)]
            for n, span in enumerate(spans):
                picture = strip(seen, box, *span)
                if picture is not None:
                    waiting.append((cell, n, picture))
            cell["second"] = [""] * len(spans)
    for (cell, n, _picture), (text, _at, sure) in zip(waiting, spell_all([w[2] for w in waiting])):
        cell["second"][n] = "".join(text).strip()
        cell["sure"] = min(cell["sure"], sure)
    for table in seen["tables"]:
        for cell in table["cells"]:
            cell["second"] = "\n".join(cell["second"])


# ── 哪些拿不准 ───────────────────────────────────────────────────────────

def dashes(table) -> None:
    """一格里只有一条横杠，是破折号；同一列或同一行在用一、二、三数数的不算。"""
    counts = {(way, cell[way]) for cell in table["cells"] for way in ("row", "col") if cell["first"] in ("二", "三") and cell["bar"] < .8}
    for cell in table["cells"]:
        both = set(plain(cell["first"] + cell["second"]))
        cell["dash"] = cell["bar"] >= .8 and bool(both) and both <= DASHES and not counts & {("row", cell["row"]), ("col", cell["col"])}


def judge(table) -> None:
    """定下每一格写什么，记下为什么要请人看：cell["text"]、cell["check"]。加起来对不对记在 table["sums"]。"""
    dashes(table)
    written = [c for c in table["cells"] if c["first"] or c["second"]]
    hands = sum(c["hand"] for c in written) <= .8 * len(written)   # 几乎每一格都有颜色：是印成那样的
    for cell in table["cells"]:
        first, second = cell["first"], cell["second"]
        why = cell["check"] = []
        if cell["dash"]:
            cell["text"] = "—"
            if cell["bar"] < .9 or cell["struck"] or cell["worn"]:
                why.append("easily_mistaken")
            if cell["stamp"]:
                why.append("under_stamp")
            continue
        cell["text"] = "○" if first in ("O", "o", "〇") else first
        # 数字中间的空白可能隔开两个数：12 34 不是 1234。日期和型号里的空白不要紧
        if plain(first) != plain(second) or number("".join(first.split())) and re.findall(r"\d+", half(first)) != re.findall(r"\d+", half(second)):
            why.append("read_differently")
            # 一行跨过了格子的边时，在已知的页面上 40 格里有 37 格第二遍对，第一遍一格都不对。别的时候第二遍不比第一遍好，
            # 除非第一遍是没有人这样写的数字
            if cell["across"] or odd(first) and not odd(second) and value(second) is not None or not first and cell["sure"] >= LOW and (cell["bar"] >= .8 or plain(second) not in ALIKE):
                cell["text"] = second
        if not cell["text"] and cell["bar"] >= .8:
            cell["text"] = "—"
            why.append("easily_mistaken")
        pieces, text = cell["text"].split(), plain(cell["text"])
        if cell["sure"] < SURE:
            why.append("unsure")
        if cell["struck"]:
            why.append("line_through")
        if cell["worn"]:
            why.append("several_cells")
        if cell["stamp"]:
            why.append("under_stamp")
        if cell["hand"] and hands:
            why.append("by_hand")
        if cell["left"] > SPECK or not cell["text"] and cell["stroke"] > STROKE or cell["wide"] > .62 * broad(first) + .1:   # 墨占的地方比认出来的字宽：漏了字
            why.append("not_read")
        if any(odd(p) or re.search(r"(^|\D)[.,:]\d", p) or re.search(r"\d", p) and SPECKLED.search(plain(p)) for p in pieces) or SPECKLED.search(text) or "\n" not in cell["text"] and value(text) is not None and re.search("[一—–]", cell["text"]):
            why.append("odd_writing")
        if sum(value(p) is not None for p in pieces) > 1:
            why.append("several_figures")
        if not TOTAL.fullmatch(text) and (TWINS.search(bare := SIZE.sub("", text)) or CODE.search(bare)):
            why.append("letter_or_digit")
        if len(text) == 1 and not text.isdigit() and (text in ALIKE or text.isascii() and text not in TICKS):
            why.append("easily_mistaken")
        if any(map(small, text)) and value("".join(c for c in text if not small(c))) is not None or cell["raised"] and not cell["stamp"] and value(text) is not None and text[-1].isdecimal():
            why.append("footnote")
        cell["check"] = list(dict.fromkeys(why))
    # 两遍的字一样多，只是分在哪一格不同：夹在中间的一格碰巧两遍相同，也不算数
    for (_row, over), group in itertools.groupby(table["cells"], lambda c: (c["row"], c["across"])):
        group = list(group) if over else []
        offsets = [0, *itertools.accumulate(len(plain(c["first"])) - len(plain(c["second"])) for c in group)]
        for k, cell in enumerate(group):
            if offsets[k] and offsets[k] == offsets[k + 1] and 0 in offsets[k + 1:]:
                mark(cell, "boundary_shift")
    for cell in either(table):
        mark(cell, "thousands_or_decimals")
    compare(table)


def mark(cell, why) -> None:
    if why not in cell["check"]:
        cell["check"].append(why)


def unlike(shapes, share=.7, least=4):
    """{哪一格: 写法} 里和大多数不一样的。第一个是那种写法的格子以前的不算：那是表头。"""
    if not shapes:
        return []
    usual, count = Counter(shapes.values()).most_common(1)[0]
    if count < least or len(usual) == 1 and usual not in "n字":   # 打勾的一列里也有别的记号
        return []
    first = min(k for k, form in shapes.items() if form == usual)
    body = {k: form for k, form in shapes.items() if k > first}
    odd = [k for k, form in body.items() if form != usual and not ("字" in form and usual in ("字", "n", "n%"))]
    return odd if count >= share * (len(body) + 1) else []


def either(table):
    """12.500 在有的国家是一万二千五，存成 12.5 就小了一千倍。分不清的格子。

    表里别处把逗号当小数点（0,08），或者一个数里有两个点（1.234.567），点就是千位。没有这样的证据时，看这一列：带点的几乎都正好是三位小数，
    又没有一个是 0. 开头的，也分不清；除非别处写着 1,234.50、3850.00、435.2 这样的数，那里的点只能是小数点。"""
    bare = [re.sub(r"[¥$€£元+()−–—-]", "", half("".join(c["text"].split()))) for c in table["cells"]]
    has = lambda form: [t for t in bare if re.fullmatch(form, t)]  # noqa: E731
    comma = has(r"\d{1,3}(\.\d{3})+,\d+|\d+,(\d{1,2}|\d{4,})%?|0,\d+%?|\d{1,3}(\.\d{3}){2,}")
    point = has(r"\d{1,3}(,\d{3})+\.\d+") + [t for t in has(r"\d{4,}\.\d+") if not MONTH.fullmatch(t)]
    plain_ones = [t for t in has(r"\d+\.\d\d?") if int(t.partition(".")[0]) > 31 or int(t.partition(".")[2]) > 59]   # 435.2、12.80：不会是几号，也不会是几点几分
    columns, out = defaultdict(list), []
    for cell, t in zip(table["cells"], bare):
        if re.fullmatch(r"\d+\.\d+", t):
            columns[cell["col"]].append((cell, t))
    for column in columns.values():
        three = [cell for cell, t in column if re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", t)]
        if comma or not (point or len(plain_ones) > 1 or any(t.startswith("0.") for _cell, t in column) or len(column) - len(three) > .25 * len(column)):
            out += three
    # 反过来也一样：在这样的表里，1,250 是一又四分之一。只有一处 2,4 时，它只说明它那一列：「附件 3,5」不会让整张表都不算数
    sure = not point and (has(r"\d{1,3}(\.\d{3})+,\d+|0,\d+%?") or len(has(r"\d+,\d\d%?")) > 1)
    beside = {cell["col"] for cell, t in zip(table["cells"], bare) if re.fullmatch(r"\d+,\d\d?%?", t)}
    return out + [cell for cell, t in zip(table["cells"], bare) if re.fullmatch(r"\d+,\d+%?", t) and not point and (sure or cell["col"] in beside)]


def scribbles(table) -> None:
    """签名会被认成几个字母。别处没有出现过的字母，和同一列里别的手写的，都标出来。英文的表里短词很平常，只看没有元音的。"""
    texts = Counter(plain(cell["text"]) for cell in table["cells"] if not cell["check"])
    found = defaultdict(int)
    english = sum(bool(re.search(r"[A-Za-z]{3}", c["text"])) for c in table["cells"]) > sum(bool(re.search(r"[\u4e00-\u9fff]", c["text"])) for c in table["cells"])
    for cell in table["cells"]:
        text = plain(cell["text"])
        if cell["row"] and not TOTAL.fullmatch(text) and re.fullmatch(r"[A-Za-z]{1,5}", text) and text.lower() not in TICKS and texts[text] < 3 and not (english and re.search("[aeiou]", text, re.I)):
            mark(cell, "signature")
            found[cell["col"]] += 1
    for cell in table["cells"]:
        if found[cell["col"]] >= 2 and cell["text"] and cell["row"] and not cell["dash"] and not TOTAL.fullmatch(plain(cell["text"])) and len(plain(cell["text"])) <= 5:
            mark(cell, "signature")


def compare(table) -> None:
    """一格和它那一列、那一行的别的格子比。"""
    columns, figures, table["sums"] = defaultdict(dict), {}, []
    heads, maybe = headed(table)
    labels = {c["row"]: c for c in table["cells"] if TOTAL.fullmatch(plain(c["text"])) and c["row"] not in heads | maybe}
    loose = {c["row"] for c in table["cells"] if value(c["text"]) is None and TOTALLED.search(half(c["text"]))} - labels.keys() - heads - maybe
    for cell in table["cells"]:
        if cell["colSpan"] == 1 and cell["text"] and not cell["dash"]:
            columns[cell["col"]][cell["row"]] = cell
    for col, column in columns.items():
        known = figures[col] = {r: v for r, c in column.items() if r not in heads and (v := value(c["text"])) is not None}
        if len(known) >= 4 and len(known) >= .7 * (len(column) - 1):
            for r, c in column.items():
                if r not in known and r > min(known) and c is not labels.get(r):
                    mark(c, "no_figure")
            usual, count = Counter(decimals(column[r]["text"]) for r in known).most_common(1)[0]
            if count >= .75 * len(known) and not any("thousands_or_decimals" in c["check"] for c in column.values()):
                for r in known:
                    if decimals(column[r]["text"]) != usual and not (r in labels and plain(column[r]["text"]) == "100%"):
                        mark(column[r], "unlike_column")
            step, count = Counter(v - r for r, v in known.items()).most_common(1)[0]
            if count >= .7 * len(known) and (not col or any(c["row"] in heads and re.fullmatch(r"[序行编]号|行次|页码|no\.?|#", plain(c["text"]), re.I) for c in column.values())):   # 1、2、3……。数量是 2、3、4、6 很平常
                for r, v in known.items():
                    if v - r != step and r not in labels:
                        mark(column[r], "out_of_count")
        for r in unlike({r: shape(c["text"]) for r, c in column.items()}):
            mark(column[r], "unlike_column")
        if sum(plain(c["text"]) in TICKS for c in column.values()) >= 2:
            for c in column.values():
                if len(plain(c["text"])) == 1 and plain(c["text"]) not in TICKS:
                    mark(c, "easily_mistaken")
    for row in range(table["rows"]):
        cells = {col: column[row] for col, column in columns.items() if row in column}
        for col in unlike({col: shape(c["text"]) for col, c in cells.items()}, .8, 5):
            if sum(shape(c["text"]) == shape(cells[col]["text"]) for c in columns[col].values()) < 3:   # 一列可以有自己的写法
                mark(cells[col], "unlike_row")
    for cell in table["cells"]:   # 数字中间的横杠是「没有」；一列都是字，它更可能是「一」
        if cell["dash"] and len(figures.get(cell["col"], ())) < .5 * len(columns.get(cell["col"], ())):
            mark(cell, "easily_mistaken")
        if figures.get(cell.get("home")) and cell["row"] not in heads | labels.keys() | loose:   # 合并的一格，数却写在后面那一列数字的下面：也许少画了一条线，前面那格本来是空的。合计那几行本来就常常合并
            mark(cell, "several_cells")
    scribbles(table)
    rare(table)
    owners = {(r, c): cell for cell in table["cells"] for r in range(cell["row"], cell["row"] + cell["rowSpan"]) for c in range(cell["col"], cell["col"] + cell["colSpan"])}
    vague = False
    if maybe:   # 说不准是不是表头：整张表用同一种看法，哪一种对得上的合计多就用哪一种
        ways, checks = [], [list(c["check"]) for c in table["cells"]]
        for way in (heads | maybe, heads):
            downward(table, figures, owners, way, labels, loose, False)
            ways.append((sum(s["state"] == "agrees" for s in table["sums"]), way))
            table["sums"] = []
            for c, check in zip(table["cells"], checks):
                c["check"] = list(check)
        count, heads = max(ways, key=lambda way: way[0])
        vague = not count
    downward(table, figures, owners, heads, labels, loose, vague)
    proved = across(table, figures, owners, heads, labels.keys() | loose)
    for c in itertools.chain(*(s.pop("suspects", ()) for s in table["sums"])):
        if id(c) not in proved:
            mark(c, "column_does_not_fit")
    stale = True
    while stale:   # 后来才标出来的，或者工作簿里会存成文字的：对得上也不能说
        sound, stale = {id(table["cells"][k]) for k in stored(table)[0]}, False
        for s in table["sums"]:
            if bad := next((c for c in s.get("inputs", ()) if c["check"] or id(c) not in sound), None):
                s.update(unclear(bad), inputs=())
                stale = True
    for s in table["sums"]:
        s.pop("inputs", None)
    table["sums"].sort(key=lambda s: s["kind"] != "rows")


def headed(table):
    """(表头是哪几行, 说不准是不是表头的)。表头里也有数字：1月、2025、栏次的 1 2 3。"""
    heads, deep = set(), 1   # deep：合并的格子说明，表头至少到这一行以前
    for row in range(min(5, table["rows"])):
        here = [c for c in table["cells"] if c["row"] == row and c["text"]]
        texts = [plain(c["text"]).lower() for c in here]
        numbers = [t for t in texts if re.search(r"\d", t) and not re.search(r"[a-z\u4e00-\u9fff]", t)]
        others = {t for t in texts if t not in numbers}
        if numbers:
            years = all(re.fullmatch(r"(19|20)\d\d", t) or MONTH.fullmatch(t) for t in numbers)
            counted = len(numbers) > 1 and all(t.isdecimal() for t in numbers) and all(int(b) - int(a) == 1 for a, b in zip(numbers, numbers[1:]))
            if not others or not (years or counted) or row >= deep and not (HEADING & others or counted):
                return heads, {row} if not row and others and all(value(c["text"]) is not None and not c["check"] for c in here if plain(c["text"]) in numbers) else set()   # 第一行是「规格 35 40 45」，还是「铜垫圈 35 40 45」
            if not (HEADING & others or {"甲", "乙"} <= others or row < deep and len(numbers) > (1 if years else 2)):
                return heads, {row} if row < deep or others <= {"甲", "乙", "丙", "a", "b"} else set()   # 「苹果 1 2」是一行数
        elif row >= deep:
            break
        elif sum(bool(UNIT.fullmatch(t)) for t in texts) == 1:   # 只有一格带单位：也许是「1季度」，也许已经是第一行数
            return heads, {row}
        heads.add(row)
        deep = max([deep, *(row + max(c["rowSpan"], 1 + (c["colSpan"] > 1)) for c in here)])
    return heads, set()


def nothing(cell) -> bool:
    """纸上这里没有数：空着、一条横杠，或者「赠品」「待定」这样的字。读不准的不算。"""
    words = set(cell["check"]) <= {"no_figure", "unlike_column", "unlike_row"} and re.search("[\u4e00-\u9fff]|[ac-fhjkmnpr-zACEFHJ-NPRT-Y]{2}", cell["text"])   # lOO 可能是 100
    return (not cell["check"] or bool(words)) and (cell["dash"] or not re.search(r"\d", cell["text"]))


def unclear(cell) -> dict:
    return {"state": "unclear", "because": [cell["row"], cell["col"]]}


def across(table, figures, owners, heads, totals) -> set:
    """大多数行里两列相乘或相加等于第三列：不等的那几行，三个数里有一个错了。有拿不准的数，就不能说都对得上。
    空着的在加法里当零；乘法里空着一格，或者写着「赠品」，那一行就没有算式：运费常常只有金额。

    1 × 1 = 1 和行行都一样的不算：考勤表里满是这样的巧合。一下子冒出很多条，也是巧合。回：在哪个合计或哪一行里对得上的数。"""
    def fits(sign, r, a, b, c):
        x, y, z = (figures[i].get(r, 0) for i in (a, b, c))
        return abs((x * y if sign == "×" else x + y) - z) <= Decimal("0.5").scaleb(-precision(owners[r, c]["text"]))
    found, rows = [], [r for r in range(table["rows"]) if r not in heads]
    for a, b, c in itertools.permutations((i for i, known in figures.items() if len(known) >= 3), 3):
        for sign in "×+" if a < b else "":
            known = [r for r in rows if figures[a].get(r) and figures[b].get(r) and r in figures[c] and not (sign == "×" and r in totals)]   # 有零的行说明不了什么，后面再核对
            right = [r for r in known if fits(sign, r, a, b, c)]
            if len(right) >= max(3, .7 * len(known)) and len({(figures[a][r], figures[b][r]) for r in right if not (sign == "×" and 1 in (figures[a][r], figures[b][r]))}) >= 2:
                found.append((sign, (a, b, c)))
    checked = []
    for sign, cols in found if len(found) <= RELATIONS else ():
        sound, good, wrong, doubt = {id(table["cells"][k]) for k in stored(table, cols)[0]}, [], [], None
        for r in rows:
            cells = [owners[r, i] for i in cols]
            void = [c for c in cells if nothing(c)]
            if (sign == "×" and r in totals or len(void) > (sign == "+") or cells[2] in void or any(c["text"] and not c["dash"] for c in void)
                    or any(c["rowSpan"] * c["colSpan"] > 1 and not c["check"] for c in cells)):
                continue
            if bad := next((c for c in cells if c["check"] or id(c) not in sound and c not in void), None):
                doubt = doubt or bad
            else:
                (good if fits(sign, r, *cols) else wrong).append(r)
        one = {"kind": "rows", "sign": sign, "cols": list(cols), "count": len(good) + len(wrong), "wrong": wrong, **(unclear(doubt) if doubt and not wrong else {})}
        checked.append((one, [c for r in good for i in cols if not nothing(c := owners[r, i])]))
    proved = {id(c) for inputs in [*(s.get("inputs", ()) for s in table["sums"]), *(inputs for one, inputs in checked if not one["wrong"])] for c in inputs}
    for one, inputs in checked:
        # 在别的算式里对得上的数，错的不是它。三个都是这样，就是这条算式不对：基本工资加奖金等于实发，只是有几个人没有扣款
        suspects = {r: cells for r in one["wrong"] if (cells := [c for i in one["cols"] if not nothing(c := owners[r, i]) and id(c) not in proved])}
        if one["wrong"] and not suspects:
            continue
        for c in itertools.chain(*suspects.values()):
            mark(c, "row_does_not_fit")
        table["sums"].append({**one, "wrong": list(suspects), **({"inputs": inputs} if not suspects and "state" not in one else {})})
        proved |= {id(c) for c in inputs}
    return proved


def downward(table, figures, owners, heads, labels, loose, vague) -> None:
    """「合计」那一行，和它上面的数加起来比。对得上、对不上、没法核对，三种都记下来。"""
    for col in range(table["cols"]):
        numbers = [v for _r, v in sorted(figures.get(col, {}).items())]
        if len(numbers) > 3 and all(b - a == 1 for a, b in zip(numbers, numbers[1:])):   # 行次、序号：接着数下来的，不是加起来的
            continue
        agreed = set()   # 这一列里对得上的合计在哪几行
        for row in sorted(labels.keys() | loose):
            cell = owners[row, col]
            if (cell["row"], cell["col"]) != (row, col) or cell is labels.get(row) or nothing(cell) or row in loose and cell["colSpan"] > 1:
                continue
            checks = [(i, total(table, i, row, cell, owners, heads, labels, loose, agreed, vague)) for i in ([cell["home"]] if "home" in cell else range(col, col + cell["colSpan"])) if figures.get(i)]
            checks = sorted((c for _i, c in checks if c), key=lambda c: c["state"] != "agrees")
            if not checks:
                continue
            check = checks[0]
            if check["state"] == "agrees":
                agreed.add(row)
                cell["check"] = []   # 只可能是「可能是好几格」：加得起来，就知道它是哪一列的
            elif len(checks) > 1:   # 跨着好几列数，说不出是哪一列的
                check = {**check, **unclear(cell)}
            wrong = check.pop("wrong", ())
            table["sums"].append({"kind": "total", "col": col, "row": row, **check})
            if check["state"] == "differs":
                mark(cell, "total_does_not_fit")
                table["sums"][-1]["suspects"] = wrong


def total(table, col, row, target, owners, heads, labels, loose, agreed, vague):
    """这一列的合计对不对得上：{"state", "found", …}；上面没有数就回 None。

    合计是哪几行加起来的，先看标签和位置，再看数：小计和它下面的明细从不一起算。说它「对不上」之前先排除别的可能：
    标签不只是「合计」两个字（利润总额）、有「其中」和「减」、上面写着「待定」、它是平均数。这些都是 unclear：纸上没有错的数，不能说它错了。"""
    sound, before = {id(table["cells"][k]) for k in stored(table, [col])[0]}, [r for r in range(row) if r not in heads]
    tops, subs = [r for r in before if r in labels], {r for r, c in labels.items() if re.search("小计|sub", plain(c["text"]), re.I)}
    items = [r for r in before if r not in labels]
    plainly, last = [r for r in items if r not in loose], max((r for r in before if r in labels or r in loose), default=-1)
    named = {r: plain(c["text"]) for r in before for c in table["cells"] if c["row"] == r and PART.match(plain(c["text"]))}
    own, again = [r for r in plainly if r > last], [r for r in tops if r not in subs]
    whole = row in labels and re.search("总计|grand", plain(labels[row]["text"]), re.I)
    ranges = [(own, 1), ([r for r in items if r > max(tops, default=-1)], 1)] if row in subs else [
        (plainly or tops, 1), ([r for r in items if not (r in loose and r in agreed)], 1),   # 「工资总额」是一项，「材料小计」不是：它自己就是上面几行的和
        ([r for r in plainly if not named.get(r, "").startswith("其中")], 1),
        (own if row in loose or again and not whole else [], 1 if row in labels and plain(labels[row]["text"]).startswith("本") else 2)]   # 前面已经有过一个合计：只有一个数的一段，碰巧相等说明不了什么

    def add(rows):
        """(加得起来的格子, 第一个拿不准的, 第一个写着字的)"""
        cells, stop, word = [], None, None
        for r in rows:
            c = owners[r, col]
            if nothing(c):
                word = word or (c if c["text"] and not c["dash"] else None)
            elif c["colSpan"] > 1 and not c["check"] and value(c["text"]) is None or c["row"] != r and c["row"] in rows:   # 横着一整行的小标题；竖着合并的一格只算一次
                continue
            elif c["check"] or c["row"] != r or id(c) not in sound:
                stop = stop or c
                if re.fullmatch(r"\([¥$€£]?\d+\)", plain(c["text"])):   # (100) 是负一百，还是一百旁边的括号？
                    mark(c, "no_figure")
            else:
                cells.append(c)
        return cells, stop, word
    tried = [add(rows) for rows, _least in ranges]
    (cells, stop, word), amount = tried[0], value(target["text"])
    if not any(some or bad for some, bad, _word in tried):   # 上面一个数也没有：空着的话，也许是没有读出来
        return {**unclear(target), "found": ""} if row in labels and amount and not word and any(rows for rows, _least in ranges) else None
    if row in loose and max(len(some) + bool(bad) for some, bad, _word in tried) < 2:
        return None
    found = sum(value(c["text"]) for c in cells)
    said = {"found": format(Decimal(found), "f")}
    if amount is None or set(target["check"]) - {"several_cells"} or id(target) not in sound and not target["check"]:
        return {**unclear(target if target["check"] else stop or target), **said} if row in labels or amount is not None else None
    for (some, bad, _word), (_rows, least) in zip(tried, ranges):
        numbers = [value(c["text"]) for c in some]
        # 各占百分之几，四舍五入以后加起来差一点，也是 100%
        spare = max(6, 5 * len(some) + 1) if plain(target["text"]) in ("100%", "100.0%", "100.00%") else 6
        if len(some) >= least and not bad and abs(sum(numbers) - amount) < Decimal(spare).scaleb(-max(precision(c["text"]) for c in [*some, target]) - 1):
            return {"state": "agrees", "found": format(sum(numbers), "f"), "inputs": [*some, target]}
    if stop := stop or next((bad for _some, bad, _word in tried if bad), None):
        return {**unclear(stop), **said}
    if plainly and row not in subs and (open_ := next((owners[r, col] for r in tops if r in subs and r not in agreed and not nothing(owners[r, col])), None)):   # 上面的小计自己还没有对上
        return {**unclear(open_), **said}
    numbers = [value(c["text"]) for c in cells]
    wrong = []
    for c in [*cells, target]:   # 哪几个数错一个字的话就对得上
        rest = value(c["text"]) + amount - found if c is not target else found
        if near(re.sub(r"[^\d.]", "", plain(c["text"])), "%.*f" % (max(decimals(c["text"]), decimals(target["text"])), rest * (100 if "%" in plain(c["text"]) else 1))):
            wrong.append(c)
    average = not wrong and min(numbers, default=0) < amount < max(numbers, default=0)
    if row in loose or items != plainly or vague or named or again or word or len(numbers) < 2 or average or partly(numbers, amount):
        return {**unclear(word or target), **said}
    return {"state": "differs", **said, "wrong": wrong}


def partly(numbers, total):
    """比加起来的少，少的正好是其中一两行（其中：女 45），或者一两行的两倍（减：折扣）：那几行多半本来就不该加。"""
    short = sum(numbers) - total
    return short != 0 and any(short in (sum(some), 2 * sum(some)) for n in (1, 2) if n < len(numbers) for some in itertools.combinations(numbers, n))


def near(a, b):
    """两段文字只差一个字，或者少一个字。"""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    a, b = sorted((a, b), key=len)
    return len(b) - len(a) == 1 and any(b[:i] + b[i + 1:] == a for i in range(len(b)))


# ── 哪些存成数字 ─────────────────────────────────────────────────────────

def stored(table, amounts=()):
    """({第几格: (数, 显示格式)}, 几格看着像数、却按文字存着)。只看 text、check 和 sums，所以从存下来的表也算得出来。
    amounts：假定这几列是数量，不是编号，看看哪些格子能写成数字。

    黄的不存成数字。编号、电话、日期和年月也不存：00451 会丢掉前面的零，2025.10 会变成 2025.1。一列编号要么全是数，要么全是文字：
    一半一半的话，筛选和查找都会漏掉一半。看得出是编号的不用提醒；只是像编号的，和带单位的，要告诉人求和时没有它们。"""
    cells, columns, out, left = table["cells"], defaultdict(list), {}, 0
    proved = {*amounts, *(c for s in table["sums"] for c in ([s["col"]] if s.get("state") == "agrees" else s.get("cols", ())))}   # 算得到一起的是数量，不是编号
    before = {(c["row"], c["col"] + c["colSpan"]): c["text"] for c in cells}
    coded = lambda text: bool(CODED.fullmatch(name := re.sub(r"\(.*", "", half(text)).strip()) or CODED.fullmatch(plain(name)))  # noqa: E731
    for k, c in enumerate(cells):
        columns[c["col"], c["colSpan"]].append((plain(c["text"]), c, k))
    for (col, _wide), column in columns.items():
        figures = {k: number(c["text"], True) for _t, c, k in column}
        body = [row for row in column if re.search(r"\d", row[0])]
        while body and not (figures[body[0][2]] or body[0][0].isdecimal() or UNIT.fullmatch(body[0][0])):   # 表头里的「2025年」
            body.pop(0)
        if not body:
            continue
        whole = [t for t, _c, _k in body if t.isdecimal()]
        dotted = [t for t, _c, _k in body if re.fullmatch(r"\d+\.\d+", t)]
        months = 2 * sum(bool(MONTH.fullmatch(t)) for t in dotted) >= len(dotted) and col not in proved   # 一列年月；不然 2025.10 就是金额
        named = any(len(t) > 3 for t in whole + dotted) and any(coded(c["text"]) for _t, c, _k in column if c["row"] < body[0][1]["row"])
        dated = 2 * sum(bool(re.match(r"\d{1,4}[-/年月]\d", t)) for t, _c, _k in body) >= len(body)
        named_amounts = any(t.lower() in ("金额", "amount") for t, c, _k in column if c["row"] < body[0][1]["row"])
        alike = any(len(t) > 1 and t[0] == "0" or len(t) > 10 for t in whole) or col not in proved and not named_amounts and len(whole) == len(body) and len(set(map(len, whole))) == 1 and len(whole[0]) > 5
        numbered = col not in proved and len(set(map(Decimal, dotted))) < len(set(dotted))   # 又有 1.1 又有 1.10
        codes = {k for t, c, k in body if (named and t in whole + dotted) or t in whole and len(t) > 3 and coded(before.get((c["row"], c["col"]), "")) or dated and re.fullmatch(r"\d{1,2}\.\d{1,2}", t)}
        clear = [(t, c, k) for t, c, k in body if k not in codes and not c["check"]]
        for t, c, k in clear:
            if not (alike and t in whole or numbered and t in dotted) and (figure := number(c["text"], not months)):
                out[k] = figure
        kept = [(t, c, k) for t, c, k in clear if k not in out]
        amounts = len(clear) - len(kept) >= len(kept)   # 一列数字里混着几格文字
        left += sum(bool(amounts or number(c["text"]) or col and UNIT.fullmatch(t)) for t, c, _k in kept)
    return out, left
