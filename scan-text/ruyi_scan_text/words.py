"""表格草稿里给人看的话，中文和英文各一份。代号来自 grid.py 和 cells.py。"""
from __future__ import annotations

LANGUAGES = ("zh", "en")

# 为什么整张不做
WHY = {
    "no_vertical_lines": ("只有横线，没有竖线，分不准每一列", "It has level lines only. Without upright lines the columns cannot be told apart for sure"),
    "no_inner_lines": ("里面没有同时画着横线和竖线", "It has no lines inside in both directions"),
    "only_a_frame": ("只是一个框，里面没有格子", "It is only a frame without cells"),
    "not_closed": ("四边的线没有画全，或者太淡、拍得太斜，看不清", "Its lines are not closed on all four sides, or they are too pale or too slanted to be seen for sure"),
    "lines_too_close": ("有两条线挨得太近，分不清是双线还是两张表", "Two lines are so close that it may be a double line or two tables"),
    "line_goes_on": ("有一条线伸到了表格外面，可能是折痕或者一笔", "A line goes on beyond the table. It may be a fold or a stroke of a pen"),
    "worn_border": ("有的格子线磨掉了一半，看不准那里有没有线", "A line is half worn away, so it is not clear whether there is one"),
    "odd_cell": ("有的格子不是长方形", "A cell is not a rectangle"),
    "cells_unclear": ("有一个数字写在可能是好几格的地方", "A figure stands where there may be several cells"),
    "line_through_print": ("有线从好几处字的中间穿过去", "Lines run through the print in several places"),
    "line_divides_nothing": ("有一条竖线像是划过空行的一笔", "An upright line looks like a stroke through empty rows"),
    "row_line_missing": ("两行之间可能少了一条线", "A line may be missing between two rows"),
    "column_line_missing": ("两列之间可能少了一条线", "A line may be missing between two columns"),
    "damaged": ("这一页坏了，没有读出来", "This page is damaged and could not be read"),
    "table_too_large": ("按字高缩放后页面太大，超过表格处理上限（1600 万像素或单边 8192 像素）", "After scaling, the page exceeds the table limit of 16 million pixels or 8,192 pixels on one side"),
    "memory": ("内存不够", "There was not enough memory"),
    "failed": ("找表格的程序内部出错", "The program that looks for tables failed"),
}

# 为什么这一格要请人看
CHECK = {
    "read_differently": ("读了两遍，另一遍是「%s」", "read twice, the other reading was “%s”"),
    "boundary_shift": ("两遍读到的分列位置不同", "the readings put the column boundary in different places"),
    "unsure": ("认得没有把握", "not sure of the reading"),
    "line_through": ("有线穿过字", "a line runs through the print"),
    "several_cells": ("可能是好几格，中间的线磨掉了，或者没有画", "may be several cells: a line between them has worn away or was never drawn"),
    "rare_line": ("旁边的格子线只在少数几行有，可能是一笔，不是线", "the line beside it is drawn in a few rows only, it may be a stroke and no line"),
    "under_stamp": ("有章盖在上面", "a stamp lies on it"),
    "by_hand": ("可能是手写的，手写认不准", "may be written by hand, which it cannot read reliably"),
    "not_read": ("这一格里还有没认出来的东西", "there is something in this cell that was not read"),
    "odd_writing": ("没有人这样写", "nobody writes it like this"),
    "several_figures": ("一格里有好几个数字", "several figures in one cell"),
    "letter_or_digit": ("分不清是字母还是数字", "a letter or a digit, hard to tell"),
    "easily_mistaken": ("这个字容易认错", "this sign is easily mistaken"),
    "footnote": ("数字旁边有注号或者上标，那不是它的一位", "a footnote mark or raised sign stands beside the figure and is no digit of it"),
    "thousands_or_decimals": ("分不清这里的点（或逗号）是小数点还是千位的分隔：12.500 可能是 12500，也可能是 12.5", "the dot (or comma) may mark decimals or thousands: 12.500 may be 12500 or 12.5"),
    "signature": ("可能是签名", "may be a signature"),
    "no_figure": ("这一列别的都是数字", "the others in this column are figures"),
    "unlike_column": ("写法和这一列别的不一样", "written unlike the others in its column"),
    "unlike_row": ("写法和这一行别的不一样", "written unlike the others in its row"),
    "out_of_count": ("顺着数下来对不上", "out of the count of its column"),
    "row_does_not_fit": ("和这一行别的数算不到一起", "does not agree with the other figures of its row"),
    "total_does_not_fit": ("合计和上面的数对不上", "the total does not agree with the figures above it"),
    "column_does_not_fit": ("这个数错一个字的话，合计就对得上", "the total would be right if one sign here were another"),
}

SAID = {
    # 草稿的第一行，工具的回答里也是这一句。4,980 格里有 8 格，见 evaluation/document-parser/REPORT.md 的第六轮
    "draft": ("草稿，请对着「对照」页核对。大约每 1,000 格有 2 格错了没标出来。", "Draft: compare it with the “Check” sheet. About 2 of 1,000 cells are wrong without a mark."),
    # 草稿的第二行：只说会让人用错数的，越短越好。对不上的在最前面。别的写在「对照」的第二行
    "yellow": ("黄色 %d 格拿不准，存成文字，不算进求和。", "Yellow cells are doubtful (%d). They are text and do not count in sums."),
    "as_text": ("有 %d 格数字存成文字，不算进求和。", "Figures kept as text: %d. They do not count in sums."),
    "yellow_and_text": ("黄色 %d 格拿不准，另有 %d 格数字是文字，都不算进求和。", "Yellow cells are doubtful (%d), and more figures are kept as text (%d). None of them count in sums."),
    "differs": ("%s 的合计对不上，上面加起来是 %s。", "The total in %s does not agree, the figures above it add up to %s."),
    "row_differs": ("%s%s%s 和 %s 对不上。", "%s%s%s does not agree with %s."),
    "open": ("%s 的合计没核对：%s。", "The total in %s was not checked: %s."),
    "row_open": ("%s 没核对全：%s。", "%s was not checked in every row: %s."),
    "doubtful": ("%s 拿不准", "%s is doubtful"),
    "not_added": ("%s 算不进去", "%s cannot be added"),
    "open_too": ("%s 也没有对上", "%s is open, too"),
    "which_rows": ("说不准是哪几行的和", "it is not clear which rows it adds up"),
    "more": ("还有 %d 处，见「%s」。", "%d more, see “%s”."),
    "more_open": ("还有 %d 处没核对，见「%s」。", "Not checked either: %d, see “%s”."),
    "all_agree": ("合计对得上。", "The totals agree."),
    "rows_agree": ("每行的算式对得上。", "The rows agree."),
    "no_sums": ("没有找到能核对的合计。", "No total was found that could be checked."),
    "missing": ("有的表没做成，见末页。", "Some tables were not made, see the last sheet."),
    # 「对照」的第二行，和很多时候单独一张的「算式」
    "agrees": ("%s 的合计对得上。", "The totals in %s agree."),
    "rows": ("%s，%d 行都对得上。", "%s agrees in all %d rows."),
    "kept": ("有 %d 格数字存成了文字，因为带单位，或者看着像编号。", "Figures kept as text, because of a unit or because they look like codes: %d."),
    "outside": ("表格外面的字（标题、「单位：万元」）不在草稿里。", "Text outside the table, such as its title or the unit of the figures, is not in the draft."),
    "check_word": ("对照", "Check"),
    "sums_word": ("算式", "Sums"),
    "sum_sheet": ("算式 第%d页 表%d", "Sums p%d table %d"),
    "full_list": ("合计和算式见「%s」。", "Totals and sums: see “%s”."),
    "more_sums": ("还有 %d 处", "%d more"),
    "draft_changed": ("草稿 %s 做好以后被改过。", "Draft %s was changed after it was made."),
    "draft_gone": ("草稿 %s 不见了。", "Draft %s is gone."),
    "draft_busy": ("草稿 %s 正被别的程序占着，看不出有没有改过。", "Draft %s is in use by another program. Nobody can tell whether it was changed."),
    "as_made": ("说的是刚做好时的草稿，现在不一定还是这样。", "This describes the draft as it was made. It may be different now."),
    "compare": ("上面是扫描件，下面是程序认出来的字，一行对一行。蓝框是程序认定的格子，黄色是它拿不准的，原因写在右边。请另存一份，在副本的「%s」里修改。",
                "The scan is above, what the program read is below it, row by row. Blue frames are the cells the program saw, yellow ones it is not sure of, with the reason on the right. Save a separate copy and edit “%s” there."),
    "row": ("第 %d 行", "row %d"),
    "not_done": ("这几处没有做成表格，原因写在后面。请直接看原件。", "These places were not made into a table, for the reasons given. Please look at the original."),
    "page": ("第 %d 页", "page %d"),
    "not_made": ("有表格没有做：", "Not made into a table: "),
    "not_searched": ("没能找表格的页：", "Not searched for tables: "),
    "without": ("这几页上没有找到画着线的表格：%s。", "No table with ruling lines was found on %s."),
    "nothing": ("%s没有找到画着线的表格，所以没有做 Excel 文件。没有线的表格做不了。", "No table with ruling lines was found%s, so no Excel file was made. A table without lines cannot be done."),
    "no_file": ("没有做出 Excel 文件。", "No Excel file was made."),
    "cells": ("%d 格拿不准，涂成了黄色。", "Doubtful cells, marked yellow: %d."),
    "sums_differ": ("%d 处合计或算式对不上：认错了数字，或者纸上就是这样。", "Totals or sums that do not agree: %d. A figure was read wrong, or the paper says so."),
    "sums_open": ("%d 处合计或算式没核对。", "Totals or sums that were not checked: %d."),
    "look_at": ("请看 %s。", " See %s."),
    # 工作表的名字
    "sheet": ("草稿 第%d页 表%d", "Draft p%d table %d"),
    "check_sheet": ("对照 第%d页 表%d", "Check p%d table %d"),
    "missing_sheet": ("没有做的", "Not done"),
    "picture": ("第 %d 页扫描件的一部分", "Part of the scan of page %d"),
    "join": ("；", "; "),
    "colon": ("：", ": "),
}


def said(name: str, language: str, *values) -> str:
    text = SAID[name][LANGUAGES.index(language)]
    return text % values if values else text


def why(code: str, language: str) -> str:
    return WHY.get(code, WHY["failed"])[LANGUAGES.index(language)]


def spot(refused: dict, language: str) -> str:
    """没有做的那一处在哪：第 2 页上部。"""
    parts = {"zh": ("上部", "中部", "下部"), "en": (", top", ", middle", ", bottom")}[language]
    return said("page", language, refused["page"]) + (parts[refused["part"]] if "part" in refused else "")


def listed(numbers, language: str) -> str:
    """1、2、4-9。太多的只说前面几个。"""
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    comma = {"zh": "、", "en": ", "}[language]
    parts = [str(a) if a == b else comma.join((str(a), str(b))) if b == a + 1 else "%d-%d" % (a, b) for a, b in runs]
    return comma.join(parts[:12]) + ({"zh": " 等 %d 页", "en": " and more, %d pages in all"}[language] % len(numbers) if len(parts) > 12 else "")


def without(rows: list[tuple[int, list[int]]], language: str) -> str:
    """哪几页上没有找到表格，合成一句。信和说明书的每一页都是这样，那不是有表格没有做。rows：[(第几份或 0, [页码])]。"""
    if language == "zh":
        return said("without", language, "；".join(("第 %d 份的 " % n if n else "") + listed(pages, language) for n, pages in rows))
    return said("without", language, "; ".join(("file %d, " % n if n else "") + ("page " if len(pages) == 1 else "pages ") + listed(pages, language) for n, pages in rows))


def drafted(rows: list[tuple], language: str) -> tuple[list[dict], dict]:
    """做完以后怎么说这些表格。rows：[(第几份或 0, 结局里 tables 那一项)]。回 (交付单里的检查, 回答里的 tables)。

    检查会存进项目记录，所以只有页码和原因，没有文件里的字。它从不说表格是对的。页面上有一张表而没有做，和那一页上根本没有表格，是两回事，分开说。"""
    zh = language == "zh"
    whose = lambda n: "" if not n else "第 %d 份" % n if zh else "file %d, " % n  # noqa: E731
    made = [{**({"file": n} if n else {}), **t} for n, d in rows for t in d.get("tables", ())]
    refused = [(n, r) for n, d in rows for r in sorted(d.get("refused", ()), key=lambda r: "part" not in r) if r["why"] != "no_table"]
    not_made = [{**({"file": n} if n else {}), "page": r["page"], "place": spot(r, language), "why": why(r["why"], language)} for n, r in refused]
    broken = [whose(n) + d["problem"] for n, d in rows if "problem" in d]
    letters = [(n, [r["page"] for r in d.get("refused", ()) if r["why"] == "no_table"]) for n, d in rows]
    empty = [n for n, pages in letters if pages and all(m != n for m, _r in refused) and all(t.get("file", 0) != n for t in made)]   # 整份里一张也没有
    letters = [(n, pages) for n, pages in letters if pages and n not in empty]
    differs, unclear, agrees = (sum(t["sums"].get(state, 0) for t in made) for state in ("differs", "unclear", "agrees"))
    yellow = sum(t["toCheck"] for t in made)

    def failed(name, reason):
        return {"name": name, "status": "failed", "reason": reason}

    def places(name, there):
        """一类地方合成一句，说前三处。"""
        parts = [whose(n) + spot(r, language) + said("colon", language) + why(r["why"], language) for n, r in refused if ("part" in r) == there]
        more = [said("more_sums", language, len(parts) - 3)] if len(parts) > 3 else []
        return [said(name, language) + said("join", language).join(parts[:3] + more) + "。."[not zh]] if parts else []
    whole = [said("nothing", language, "" if empty == [0] else "第 %s 份里" % listed(empty, language) if zh else " in file%s %s" % ("s" * (len(empty) > 1), listed(empty, language)))] if empty else []
    some = [without(letters, language)] if letters else []
    checks = [{"name": "table_draft", "status": "not_verified", "reason": said("draft", language)}] if made else []
    if missing := [*places("not_made", True), *places("not_searched", False), *broken, *whole]:   # 真的没做成的在前
        checks.append(failed("tables_found", ("" if zh else " ").join([*missing, *some, *([] if made or whole else [said("no_file", language)])])))
    elif made:
        checks.append({"name": "tables_found", "status": "passed"})
    if yellow:
        checks.append(failed("doubtful_cells", said("cells", language, yellow)))
    if differs:
        checks.append(failed("table_sums", said("sums_differ", language, differs)))
    elif unclear or agrees:
        checks.append({"name": "table_sums", **({"status": "not_checked", "reason": said("sums_open", language, unclear)} if unclear else {"status": "passed"})})
    if differs or unclear:
        locations = [whose(t.get("file", 0)) + t["sheet"] + " " + ", ".join(t["checkCells"]) for t in made if t.get("checkCells")]
        if locations:
            checks[-1]["reason"] += said("look_at", language, said("join", language).join(locations[:3]))
    return checks, {"made": made[:40], **({"moreMade": len(made) - 40} if len(made) > 40 else {}),
                    "notMade": not_made[:40], **({"moreNotMade": len(not_made) - 40} if len(not_made) > 40 else {}), **({"problems": broken} if broken else {}),
                    **({"withoutTable": ("" if zh else " ").join(whole + some)} if whole or some else {})}


def reasons(cell: dict, language: str) -> str:
    """一格为什么要请人看。"""
    rows = []
    for code in cell["check"]:
        text = CHECK[code][LANGUAGES.index(language)]
        rows.append(text % (" ".join(cell.get("again", "").split()) or {"zh": "空的", "en": "nothing"}[language]) if "%s" in text else text)
    return {"zh": "，", "en": ", "}[language].join(rows)
