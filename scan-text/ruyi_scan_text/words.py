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
    "memory": ("内存不够", "There was not enough memory"),
    "failed": ("找表格的程序内部出错", "The program that looks for tables failed"),
}

# 为什么这一格要请人看
CHECK = {
    "read_differently": ("读了两遍，第二遍是「%s」", "read twice, the second time as “%s”"),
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
    # 第一行，和工具回答里的那句话
    "draft": ("草稿，请先核对再用：这张表是电脑从扫描件上认出来的。请对照旁边那张工作表「%s」里的原图，一行一行地看。两次试验里，每 1,000 格大约有 2 格错了，却没有标出来。",
              "Draft. Check it before you use it: a computer read this table from a scan. Compare it row by row with the picture on the next sheet, “%s”. In two trials, about 2 of 1,000 cells were wrong without a mark."),
    "tell": ("这是草稿，请对照原图核对：每张表的旁边有一张「对照」工作表，原图和认出来的字上下挨着。两次试验里，每 1,000 格大约有 2 格错了，却没有标出来。",
             "This is a draft, check it against the picture: beside every table there is a “check” sheet with the scan and the recognised text one below the other. In two trials, about 2 of 1,000 cells were wrong without a mark."),
    "yellow": ("黄色的 %d 格程序自己也拿不准，原因写在「%s」里。里面的数字存成了文字，求和的时候不会算进去。", "The program is not sure of the %d yellow cells; the reasons are on “%s”. Figures in them are stored as text and do not count in a sum."),
    "no_yellow": ("程序没有发现拿不准的格子，这不等于每一格都对。", "The program found no doubtful cell. That does not mean that every cell is right."),
    "as_text": ("另有 %d 格带数字的内容按文字存着，例如带单位的、看着像编号的，求和的时候不会算进去。", "%d more cells with figures are stored as text, for example because of a unit or because they look like codes. They do not count in a sum."),
    "outside": ("表格外面的字（标题、「单位：万元」这样的说明）不在这张表里。", "Text outside the table, such as its title or the unit of the figures, is not on this sheet."),
    "sums": ("算过的：%s。对得上也不等于每一格都对。", "Sums that were checked: %s. A sum that agrees does not mean that every cell is right."),
    "no_sums": ("程序没有找到能算一遍来核对的合计或算式。", "The program found no sums that it could check."),
    "agrees": ("%s 列的合计（第 %d 行）对得上", "the total of column %s (row %d) agrees"),
    "differs": ("%s 列的合计（第 %d 行）对不上，上面的数加起来是 %s", "the total of column %s (row %d) does not agree, the figures above it add up to %s"),
    "unclear": ("%s 列第 %d 行", "column %s, row %d"),
    "not_checked": ("没法核对的：%s。说不准它是不是上面这些行加起来的，或者上面有的格子不是拿得准的数字。", "Not checked: %s. It may not be the sum of the rows above it, or a cell above it is no certain figure."),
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
    "not_searched": ("没能找表格的页：", "Not searched for tables: "),
    "without": ("这几页上没有找到画着线的表格：%s。", "No table with ruling lines was found on %s."),
    "nothing": ("%s没有找到画着线的表格，所以没有做 Excel 文件。没有线的表格做不了。", "No table with ruling lines was found%s, so no Excel file was made. A table without lines cannot be done."),
    "no_file": ("没有做出 Excel 文件。", "No Excel file was made."),
    "cells": ("表格里有 %d 格程序自己也拿不准，涂成了黄色。请对照原图。", "The program is not sure of %d cells in the tables. They are yellow. Compare them with the picture."),
    "sums_differ": ("有 %d 处合计或算式对不上：要么有数字认错了，要么纸上本来就这样算。表格第二行写着是哪里。", "%d sums do not agree: either a figure was read wrong, or the paper adds up differently. The second line of the sheet says where."),
    "sums_open": ("有 %d 处合计没法核对。表格第二行写着是哪里。", "%d totals could not be checked. The second line of the sheet says where."),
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
    checks = [{"name": "table_draft", "status": "not_verified", "reason": said("tell", language)}] if made else []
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
    return checks, {**({"note": said("tell", language)} if made else {}), "made": made[:40], **({"moreMade": len(made) - 40} if len(made) > 40 else {}),
                    "notMade": not_made[:40], **({"moreNotMade": len(not_made) - 40} if len(not_made) > 40 else {}), **({"problems": broken} if broken else {}),
                    **({"withoutTable": ("" if zh else " ").join(whole + some)} if whole or some else {})}


def reasons(cell: dict, language: str) -> str:
    """一格为什么要请人看。"""
    rows = []
    for code in cell["check"]:
        text = CHECK[code][LANGUAGES.index(language)]
        rows.append(text % (" ".join(cell.get("again", "").split()) or {"zh": "空的", "en": "nothing"}[language]) if "%s" in text else text)
    return {"zh": "，", "en": ", "}[language].join(rows)
