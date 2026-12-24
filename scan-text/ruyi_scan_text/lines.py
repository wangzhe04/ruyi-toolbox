"""认出来的一行行文字 → 先后顺序、要核对的地方、每个数字在哪。只看位置和写法，不碰图像。"""
from __future__ import annotations

import re
import statistics

LOW = .80              # 把握低于这个的，整行请人核对
FIGURE = re.compile(r"[¥￥$€]?[-−+]?\d(?:[\d.,，:/%]*[\d%])?")
ALIKE = set("Oo○〇一—lI丨|∞")   # 一格里只有这么一个字时，常和数字或符号弄混


def odd_figure(text: str) -> bool:
    """没有人这样写的数字：3.134.58、23,555,47。"""
    if re.fullmatch(r"\d+([:/]\d+)+%?", text) or re.fullmatch(r"(19|20)\d\d\.\d{1,2}(\.\d{1,2})?", text):   # 时间、日期、几分之几
        return False
    body = re.sub(r"^[¥￥$€]?[-−+]?|%$", "", text).replace("，", ",")
    if re.fullmatch(r"0\d+[.,]\d+", body):   # 072.00：前面多半少了一截
        return True
    if not re.search(r"[.,]", body) or re.fullmatch(r"\d{1,3}(\.\d{1,3}){2,}", body) and not re.search(r"\.\d{3}\.", body + "."):   # 1.2.3 这样的编号
        return False
    return not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?|\d+\.\d+", body)


def mixed(text: str) -> bool:
    """字母里的零、数字里的字母：IS0 8601、P0-26、1O5。"""
    return bool(re.search(r"(?<![A-Za-z0-9])[A-Z]+0(?![0-9A-Za-z.])|\d[OoIl]\d|\d[OoIl](?![A-Za-z])(?=[.,\d])", text))


def between(quad, a: float, b: float) -> list[list[float]]:
    """一行的四个角里，从左数 a 到 b（0 到 1）的那一段的四个角。"""
    (lx, ly), (rx, ry), (bx, by), (dx, dy) = quad
    top, low = (rx - lx, ry - ly), (bx - dx, by - dy)
    return [[lx + top[0] * a, ly + top[1] * a], [lx + top[0] * b, ly + top[1] * b], [dx + low[0] * b, dy + low[1] * b], [dx + low[0] * a, dy + low[1] * a]]


def around(quad, size) -> list[float]:
    """[左, 上, 右, 下]，按整页的宽和高算成 0 到 1。"""
    w, h = size
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    clip = lambda v: round(min(1.0, max(0.0, v)), 4)  # noqa: E731
    return [clip(min(xs) / w), clip(min(ys) / h), clip(max(xs) / w), clip(max(ys) / h)]


def figures(line: dict, size) -> list[dict]:
    """这一行里的数字，各在哪里，写法对不对。"""
    text, at, out = "".join(line["text"]), line["at"], []
    if len(text) != len(at):   # 有的字占两个码位，对不上号就只给整行的位置
        at = [(i + .5) / len(text) for i in range(len(text))]
    for m in FIGURE.finditer(text):
        a, b = m.start(), m.end() - 1
        left = (at[a - 1] + at[a]) / 2 if a else 0.0
        right = (at[b] + at[b + 1]) / 2 if b + 1 < len(at) else 1.0
        row = {"text": m[0], "from": a, "box": around(between(line["quad"], left, right), size)}
        if odd_figure(m[0]):
            row["check"] = ["odd_figure"]
        out.append(row)
    return out


def mostly_figures(text: str) -> bool:
    """「人民币 1,284,560.00 元整」「合同总价的 30%」是表里的一格；一整行正文里带着几个数字的不是，「12、车辆使用规定」前面的编号也不算数字。"""
    text = re.sub(r"\s", "", text)
    text = re.sub(r"^(?:[（(]?\d{1,3}(?:\.\d{1,3})*[、）)．](?=\D)|\d{1,3}\.(?=\D)|\d{1,2}(?:\.\d{1,2})+(?=[^\W\d_]{3}))", "", text)
    if len(text) <= 12 and re.search(r"\d[\d.,]*[\d%％]", text):
        return True
    return len(re.findall(r"[\d.,，%¥￥$€()（）+\-−]", text)) >= .5 * len(text) if re.search(r"\d", text) else False


def reasons(text: str, score: float, found: list[dict]) -> list[str]:
    out = []
    if score < LOW:
        out.append("unsure")
    if any("check" in f for f in found):
        out.append("odd_figure")
    if mixed(text):
        out.append("letter_or_digit")
    if text.strip() in ALIKE:
        out.append("easily_mistaken")
    if re.match(r"\s*[.,]\d", text):
        out.append("cut_off")
    return out


# ── 先后 ─────────────────────────────────────────────────────────────────

def order(pieces: dict, counted=()) -> list:
    """{编号: [左, 上, 右, 下]}（摆正的页面，0 到 1）→ 先后。counted 是里面写着数字的那些。从上到下一行行读；两栏或更多栏的正文，读完一栏再读下一栏。
    表格不是分栏：它左右两边同在一行，而且都很短。"""
    def rows(ids):
        out = []
        for i in sorted(ids, key=lambda i: (pieces[i][1] + pieces[i][3]) / 2):
            _l, t, _r, b = pieces[i]
            if out and (t + b) / 2 < out[-1][1]:
                out[-1][0].append(i)
            else:
                out.append([[i], t + .8 * (b - t)])
        return [i for row, _ in out for i in sorted(row, key=lambda i: pieces[i][0])]

    def beside(left, right):
        """两边一行对一行，而且长短不一，或者有一边几乎行行是数字：是「名称 金额」这样的表，不是两栏正文。正文的行大多写满一栏。"""
        def middle(i):
            return (pieces[i][1] + pieces[i][3]) / 2

        def full(side):
            wide = [pieces[i][2] - pieces[i][0] for i in side]
            return sum(w >= .8 * max(wide) for w in wide) / len(wide)
        few, many = sorted((left, right), key=len)
        paired = sum(any(abs(middle(i) - middle(j)) < .4 * (pieces[i][3] - pieces[i][1]) for j in many) for i in few)
        figures = max(sum(i in counted for i in side) / len(side) for side in (left, right))
        return paired >= .8 * len(few) and (min(full(left), full(right)) < .5 or figures >= .8)

    def split(ids):
        if len(ids) < 6:
            return rows(ids)
        widest = max(pieces[i][2] for i in ids) - min(pieces[i][0] for i in ids)
        best = None
        for x in sorted({pieces[i][2] for i in ids})[:-1]:
            left = [i for i in ids if pieces[i][2] <= x + 1e-9]
            right = [i for i in ids if pieces[i][0] > x + .01]
            if len(left) < 3 or len(right) < 3:
                continue
            sides = {*left, *right}
            across = [i for i in ids if i not in sides]
            long = lambda side: statistics.median(pieces[i][2] - pieces[i][0] for i in side)  # noqa: E731
            if long(left) < .17 or long(right) < .17 or len(across) > .6 * len(ids):
                continue   # 并排的短块是表格
            score = min(len(left), len(right)) - len(across)
            if best is None or score > best[0]:
                best = (score, left, right, across)
        if best is None or widest < .4:
            return rows(ids)
        _, left, right, across = best
        if beside(left, right):
            return rows(ids)
        # 横跨两栏的标题把页面分成几段：上一段的两栏都读完，再读标题，再读下一段
        out, level = [], -1.0
        for cut in [*sorted(across, key=lambda i: pieces[i][1]), None]:
            end = pieces[cut][1] if cut is not None else 2.0
            for side in (left, right):
                part = [i for i in side if level <= (pieces[i][1] + pieces[i][3]) / 2 < end]
                out += split(part) if part else []
            if cut is not None:
                out.append(cut)
                level = end
        return out
    return split(list(pieces))


def arrange(found: dict) -> list[dict]:
    """一页 → 按先后排好的行：{text, box, confidence, check, figures, break, gap}。

    break 说的是它和上一行怎么接："" 同一行，"line" 换行，"block" 隔开一段。
    gap 是同一行里中间空了多宽，按半个汉字算：表格里空着的一格，看得出这里空了一大截。"""
    level = {i: around(line["level"], found["level"]) for i, line in enumerate(found["lines"])}
    shape = found["level"][0] / found["level"][1]
    out, last = [], None
    for i in order(level, {i for i, line in enumerate(found["lines"]) if mostly_figures("".join(line["text"]))}):
        line, box = found["lines"][i], level[i]
        text = "".join(line["text"]).strip()
        numbers = figures(line, found["size"])
        gap = "line"
        if last is None:
            gap = "block"
        else:
            tall = min(last[3] - last[1], box[3] - box[1])
            if abs((last[1] + last[3]) - (box[1] + box[3])) / 2 < .5 * tall and box[0] >= last[2] - .5 * tall:
                gap = ""
            elif box[1] < last[1] or box[1] - last[3] > 1.1 * tall:   # 到了下一栏，或者中间空出一行
                gap = "block"
        row = {"text": text, "box": around(line["quad"], found["size"]), "confidence": round(line["score"], 3), "break": gap}
        if not gap:
            row["gap"] = max(1, round((box[0] - last[2]) * shape / (.4 * tall)))
        check = reasons(text, line["score"], numbers) + ["under_stamp"] * bool(line.get("stamp"))
        if line.get("edge") and "cut_off" not in check:   # 写到了纸边：后面可能还有，没扫进来
            check.append("cut_off")
        if check:
            row["check"] = check
        if numbers:
            row["figures"] = [{k: v for k, v in f.items() if k != "from"} for f in numbers]
        out.append(row)
        last = box
    return out


def marked(row: dict) -> str:
    """给人看的一行：拿不准的后面跟着 [?]。写法不对的数字，标在那个数字后面。"""
    text, check = row["text"], set(row.get("check", ()))
    if "odd_figure" in check:
        at = 0
        for f in row["figures"]:
            at = text.find(f["text"], at)
            if at < 0:
                check.add("unsure")
                break
            at += len(f["text"])
            if "check" in f:
                text = text[:at] + "[?]" + text[at:]
                at += 3
    return text + ("[?]" if check - {"odd_figure"} else "")


def page_text(rows: list[dict]) -> str:
    out = ""
    for row in rows:
        out += ("" if not out else {"": " " * min(60, max(3, row.get("gap", 0))), "line": "\n", "block": "\n\n"}[row["break"]]) + marked(row)
    return out
