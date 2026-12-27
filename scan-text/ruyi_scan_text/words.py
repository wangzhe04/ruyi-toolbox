"""表格草稿里给人看的话，中文和英文各一份。代号来自 grid.py 和 cells.py。"""
from __future__ import annotations

LANGUAGES = ("zh", "en")

# 为什么整张不做
WHY = {
    "no_table": ("没有找到画着线的表格。没有线的表格做不了", "No table with ruling lines was found. A table without lines cannot be done"),
    "no_vertical_lines": ("只有横线，没有竖线，分不准每一列", "It has level lines only. Without upright lines the columns cannot be told apart for sure"),
    "no_inner_lines": ("里面没有同时画着横线和竖线", "It has no lines inside in both directions"),
    "only_a_frame": ("只是一个框，里面没有格子", "It is only a frame without cells"),
    "not_closed": ("四边的线没有画全", "Its lines are not closed on all four sides"),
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
    "memory": ("内存不够", "There was not enough memory"),
    "failed": ("找表格的程序内部出错", "The program that looks for tables failed"),
}

# 为什么这一格要请人看
CHECK = {
    "read_differently": ("读了两遍，第二遍是「%s」", "read twice, the second time as “%s”"),
    "unsure": ("认得没有把握", "not sure of the reading"),
    "line_through": ("有线穿过字", "a line runs through the print"),
    "several_cells": ("可能是好几格，中间的线磨掉了", "may be several cells, a line between them has worn away"),
    "rare_line": ("旁边的格子线只在少数几行有，可能是一笔，不是线", "the line beside it is drawn in a few rows only, it may be a stroke and no line"),
    "under_stamp": ("有章盖在上面", "a stamp lies on it"),
    "by_hand": ("可能是手写的，手写认不准", "may be written by hand, which it cannot read reliably"),
    "not_read": ("这一格里还有没认出来的东西", "there is something in this cell that was not read"),
    "odd_writing": ("没有人这样写", "nobody writes it like this"),
    "several_figures": ("一格里有好几个数字", "several figures in one cell"),
    "letter_or_digit": ("分不清是字母还是数字", "a letter or a digit, hard to tell"),
    "easily_mistaken": ("这个字容易认错", "this sign is easily mistaken"),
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
    # 第一行，和工具回答里的那句话
    "draft": ("草稿，请先核对再用：这张表是电脑从扫描件上认出来的。请对照旁边那张工作表「%s」里的原图，一行一行地看。两次试验里，每 1,000 格大约有 2 格错了，却没有标出来。",
              "Draft. Check it before you use it: a computer read this table from a scan. Compare it row by row with the picture on the next sheet, “%s”. In two trials, about 2 of 1,000 cells were wrong without a mark."),
    "tell": ("这是草稿，请对照原图核对：每张表的旁边有一张「对照」工作表，原图和认出来的字上下挨着。两次试验里，每 1,000 格大约有 2 格错了，却没有标出来。",
             "This is a draft, check it against the picture: beside every table there is a “check” sheet with the scan and the recognised text one below the other. In two trials, about 2 of 1,000 cells were wrong without a mark."),
    "yellow": ("黄色的 %d 格程序自己也拿不准，原因写在「%s」里。里面的数字存成了文字，求和的时候不会算进去。", "The program is not sure of the %d yellow cells; the reasons are on “%s”. Figures in them are stored as text and do not count in a sum."),
    "no_yellow": ("程序没有发现拿不准的格子，这不等于每一格都对。", "The program found no doubtful cell. That does not mean that every cell is right."),
    "sums": ("算过的：%s。对得上也不等于每一格都对。", "Sums that were checked: %s. A sum that agrees does not mean that every cell is right."),
    "no_sums": ("这张表里没有能算一遍来核对的数。", "This table has no sums that could be checked."),
    "agrees": ("%s 列的合计（第 %d 行）对得上", "the total of column %s (row %d) agrees"),
    "differs": ("%s 列的合计（第 %d 行）对不上，上面的数加起来是 %s", "the total of column %s (row %d) does not agree, the figures above it add up to %s"),
    "unclear": ("%s 列的合计（第 %d 行）没法核对，上面有一格不是数字", "the total of column %s (row %d) cannot be checked, a cell above it is no figure"),
    "rows": ("%s 列 %s %s 列 = %s 列，%d 行都对得上", "column %s %s %s = %s agrees in all %d rows"),
    "rows_wrong": ("%s 列 %s %s 列 = %s 列，%d 行里第 %s 行对不上", "column %s %s %s = %s, of %d rows these do not agree: %s"),
    "more_sums": ("还有 %d 处", "%d more"),
    "compare": ("上面是扫描件，下面是程序认出来的字，一行对一行。蓝框是程序认定的格子，黄色是它拿不准的，原因写在右边。改请改在「%s」那张表里。",
                "The scan is above, what the program read is below it, row by row. Blue frames are the cells the program saw, yellow ones it is not sure of, with the reason on the right. Make corrections on the sheet “%s”."),
    "row": ("第 %d 行", "row %d"),
    "missing": ("还有没做成的地方，写在最后一张工作表「%s」里。", "Some places were not done, see the last sheet, “%s”."),
    "not_done": ("这几处没有做成表格，原因写在后面。请直接看原件。", "These places were not made into a table, for the reasons given. Please look at the original."),
    "page": ("第 %d 页", "page %d"),
    "not_made": ("有表格没有做：", "Not made into a table: "),
    "cells": ("表格里有 %d 格程序自己也拿不准，涂成了黄色。请对照原图。", "The program is not sure of %d cells in the tables. They are yellow. Compare them with the picture."),
    "sums_differ": ("有 %d 处合计或算式对不上：要么有数字认错了，要么纸上本来就这样算。表格第二行写着是哪里。", "%d sums do not agree: either a figure was read wrong, or the paper adds up differently. The second line of the sheet says where."),
    # 工作表的名字
    "sheet": ("第%d页 表%d", "Page %d table %d"),
    "check_sheet": ("第%d页 表%d 对照", "Page %d table %d check"),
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


def drafted(rows: list[tuple], language: str) -> tuple[list[dict], dict]:
    """做完以后怎么说这些表格。rows：[(第几份或 0, 结局里 tables 那一项)]。回 (交付单里的检查, 回答里的 tables)。

    检查会存进项目记录，所以只有页码和原因，没有文件里的字。它从不说表格是对的。"""
    zh = language == "zh"
    whose = lambda n: "" if not n else "第 %d 份" % n if zh else "file %d, " % n  # noqa: E731
    made = [{**({"file": n} if n else {}), **t} for n, d in rows for t in d.get("tables", ())]
    refused = [{**({"file": n} if n else {}), "page": r["page"], "place": spot(r, language), "why": why(r["why"], language)} for n, d in rows for r in d.get("refused", ())]
    broken = [whose(n) + d["problem"] for n, d in rows if "problem" in d]
    missing = [whose(r.get("file")) + r["place"] + said("colon", language) + r["why"] for r in refused] + broken
    differs, agrees = (sum(t["sums"].get(state, 0) for t in made) for state in ("differs", "agrees"))
    yellow, more = sum(t["toCheck"] for t in made), len(missing) - 3

    def failed(name, reason):
        return {"name": name, "status": "failed", "reason": reason}
    checks = [{"name": "table_draft", "status": "not_verified", "reason": said("tell", language)}] if made else []
    if missing:
        checks.append(failed("tables_found", said("not_made", language) + said("join", language).join(missing[:3]) + (said("join", language) + said("more_sums", language, more) if more > 0 else "")))
    elif made:
        checks.append({"name": "tables_found", "status": "passed"})
    if yellow:
        checks.append(failed("doubtful_cells", said("cells", language, yellow)))
    if differs:
        checks.append(failed("table_sums", said("sums_differ", language, differs)))
    elif agrees:
        checks.append({"name": "table_sums", "status": "passed"})
    return checks, {**({"note": said("tell", language)} if made else {}), "made": made[:40], **({"moreMade": len(made) - 40} if len(made) > 40 else {}),
                    "notMade": refused[:40], **({"moreNotMade": len(refused) - 40} if len(refused) > 40 else {}), **({"problems": broken} if broken else {})}


def reasons(cell: dict, language: str) -> str:
    """一格为什么要请人看。"""
    rows = []
    for code in cell["check"]:
        text = CHECK[code][LANGUAGES.index(language)]
        rows.append(text % (" ".join(cell.get("again", "").split()) or {"zh": "空的", "en": "nothing"}[language]) if "%s" in text else text)
    return {"zh": "，", "en": ", "}[language].join(rows)
