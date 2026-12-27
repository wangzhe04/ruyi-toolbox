"""格子里的字：两遍怎么比，哪些要请人看，哪些数字放心写成数字，加起来对不对。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import ImageDraw

from ruyi_scan_text import cells, grid
from .test_grid import line, table


def cell(row, col, first, second=None, **more):
    return {"row": row, "col": col, "rowSpan": 1, "colSpan": 1, "first": first, "second": first if second is None else second, "sure": .99, "across": False, "stamp": False, "struck": False, "worn": False,
            "bar": 0.0, "left": 0.0, "stroke": 0.0, "hand": False, "wide": 0.0, **more}


def sheet(*rows, **more):
    """一行行的字 → 一张看过的表。"""
    made = {"cells": [cell(r, c, text, **more.get("at", {}).get((r, c), {})) for r, row in enumerate(rows) for c, text in enumerate(row)], "rows": len(rows), "cols": len(rows[0])}
    cells.judge(made)
    return made


def judged(*given):
    made = {"cells": list(given), "rows": 1 + max(c["row"] for c in given), "cols": 1 + max(c["col"] for c in given)}
    cells.judge(made)
    return [(c["text"], bool(c["check"])) for c in given]


def marks(made):
    return {(c["row"], c["col"]): c["check"] for c in made["cells"] if c["check"]}


class Numbers(unittest.TestCase):
    def test_what_is_written_as_a_number(self):
        for text, want in (("12.50", ("12.50", "0.00")), ("1,234", ("1234", "#,##0")), ("-3,000.5", ("-3000.5", "#,##0.0")), ("−7", ("-7", "0")), ("¥1,234.00", ("1234.00", '"¥"#,##0.00')), ("$ 3.75", ("3.75", '"$"0.00')),
                           ("12.5%", ("0.125", "0.0%")), ("(1,234.00)", ("-1234.00", "#,##0.00;(#,##0.00)")), ("+5", ("5", "+0;-0;0")), ("0", ("0", "0")), ("0.05", ("0.05", "0.00")), ("１２", ("12", "0"))):
            self.assertEqual(cells.number(text), want, text)

    def test_what_stays_text(self):
        """编号、电话、两个数、括号里的序号、日期，和认成「一」的负号：都不替人决定。"""
        for text in ("", "007", "00.5", "13800138000", "123456789012345678", "12 34", "4\n36", "(3)", "2026-04-15", "12/3", "1.2.3", "3.134.58", "1,23", "12元", "一12.5", "—5", "A5", "合计", "="):
            self.assertIsNone(cells.number(text), text)


class Judging(unittest.TestCase):
    def test_two_readings(self):
        self.assertEqual(judged(cell(0, 0, "586.38"), cell(1, 0, "合计"), cell(2, 0, "586.3", "586.38"), cell(3, 0, "586.3", "586.38", across=True)),
                         [("586.38", False), ("合计", False), ("586.3", True), ("586.38", True)])
        self.assertEqual(judged(cell(0, 0, "5.337.00", "5,337.00"), cell(1, 0, "5,337.00", "5.337.00")), [("5,337.00", True)] * 2, "of the two the one that somebody writes")

    def test_what_no_one_writes(self):
        for text in ("3.134.58", ".9.5", "品名.", "P0-26", "HS-IT", "1,2345.0", "l", "一12.5", "12 34"):
            self.assertEqual(judged(cell(0, 0, text)), [(text, True)])
        for text in ("3,134.58", "35×52×7", "2026-04-15", "A5", "备注：", "", "Hinge, left", "Steel bracket"):
            self.assertEqual(judged(cell(0, 0, text)), [(text, False)])

    def test_something_that_was_not_read(self):
        """第二次盲测里，有三格的横杠没有认出来，留成空的又没有提醒。"""
        self.assertEqual(marks(sheet(["甲", ""], at={(0, 1): {"stroke": 2.0, "left": .3}})), {(0, 1): ["not_read"]})
        self.assertEqual(marks(sheet(["甲", ""], at={(0, 1): {"stroke": .4, "left": .3}})), {}, "a few specks are nothing")
        self.assertEqual(marks(sheet(["甲", "乙"], at={(0, 1): {"left": 1.0}})), {(0, 1): ["not_read"]})
        self.assertEqual(marks(sheet(["数", "数量"], at={(0, 0): {"wide": 1.04}, (0, 1): {"wide": 1.14}})), {(0, 0): ["not_read"]}, "on a fax 数量 was read as 数, both times and with confidence")

    def test_stamp_and_pen(self):
        self.assertEqual(marks(sheet(["12.50", "3.00"], at={(0, 0): {"stamp": True}, (0, 1): {"stamp": True, "bar": 1.0}})), {(0, 0): ["under_stamp"], (0, 1): ["under_stamp"]})
        pen = {"hand": True}
        self.assertEqual(marks(sheet(["品名", "数量"], ["铜垫圈", "120"], at={(1, 1): pen})), {(1, 1): ["by_hand"]})
        self.assertEqual(marks(sheet(["品名", "数量"], ["铜垫圈", "120"], at={(r, c): pen for r in (0, 1) for c in (0, 1)})), {}, "the whole form is printed in blue")

    def test_a_figure_against_its_column_and_its_row(self):
        made = sheet(["1", "2", "3.00", "6.00"], ["2", "4", "1.50", "6.00"], ["3", "5", "2.00", "10.00"], ["4", "2", "4.00", "8.00"], ["6", "3", "2.00", "8.00"])
        self.assertEqual(marks(made), {(4, 0): ["out_of_count"], **{(4, c): ["row_does_not_fit"] for c in (1, 2, 3)}})
        self.assertIn({"kind": "rows", "sign": "×", "cols": [1, 2, 3], "count": 5, "wrong": [4]}, made["sums"])

    def test_a_date_that_lost_its_stroke(self):
        made = sheet(["日期"], *[[text] for text in ("7/1", "7/2", "7/3", "717", "7/12", "7/30")])
        self.assertEqual(list(marks(made)), [(4, 0)])

    def test_a_single_stroke_between_figures_and_among_words(self):
        dash = {"bar": 1.0}
        made = sheet(["金额", "备注"], ["12.50", "一"], ["一", "已付"], ["3.00", "未付"], at={(1, 1): dash, (2, 0): dash})
        self.assertEqual([c["text"] for c in made["cells"] if c["bar"]], ["—", "—"])
        self.assertEqual(marks(made), {(1, 1): ["easily_mistaken"]}, "in the second blind trial two cells with 一 became a dash and nobody was told")
        self.assertEqual(judged(cell(0, 0, "一", bar=1.0), cell(1, 0, "二"), cell(2, 0, "三"))[0], ("一", True))
        self.assertEqual(judged(cell(0, 0, "", bar=1.0)), [("—", True)])

    def test_a_signature_is_no_word(self):
        self.assertEqual(list(marks(sheet(["签收", "材料"], ["NN", "PVC"], ["MV", "PVC"], ["0", "PVC"]))), [(1, 0), (2, 0), (3, 0)])
        self.assertEqual(marks(sheet(["Item", "Note"], ["Bolt", "Steel"], ["Nut", "Brass"])), {}, "short words are common in an English table")

    def test_a_line_that_only_two_rows_have(self):
        """一笔或者章的边多分出一格来：别的行都跨过去。"""
        words = ["甲", "乙", "丙", "丁", "戊", "己", "庚"]
        given = [c for r, w in enumerate(words) for c in ([cell(r, 0, w), cell(r, 1, "12"), cell(r, 2, "")] if r == 3 else [cell(r, 0, w), cell(r, 1, "12", colSpan=2)])]
        made = {"cells": given, "rows": 7, "cols": 3}
        cells.judge(made)
        self.assertEqual(marks(made), {(3, 1): ["rare_line"], (3, 2): ["rare_line"]})


class Sums(unittest.TestCase):
    def totals(self, *rows):
        made = sheet(*rows)
        return [(s["col"], s["state"], s["found"]) for s in made["sums"] if s["kind"] == "total"], marks(made)

    def test_a_total_that_agrees_and_one_that_does_not(self):
        self.assertEqual(self.totals(["名称", "金额"], ["甲", "12.50"], ["乙", "11.00"], ["合计", "23.50"]), ([(1, "agrees", "23.50")], {}))
        got, marked = self.totals(["名称", "金额"], ["甲", "12.50"], ["乙", "71.00"], ["合计", "23.50"])
        self.assertEqual(got, [(1, "differs", "83.50")])
        self.assertEqual(marked, {(2, 1): ["column_does_not_fit"], (3, 1): ["total_does_not_fit", "column_does_not_fit"]})   # 该是 11.00，或者合计是 83.50
        self.assertEqual(self.totals(["Item", "Amount"], ["Bolt", "1,000"], ["Nut", "250"], ["Total", "1,300"])[0], [(1, "differs", "1250")])

    def test_partial_totals_and_a_year_in_the_header(self):
        rows = [["项目", "2026"], ["甲", "10"], ["乙", "20"], ["小计", "30"], ["丙", "5"], ["丁", "7"], ["小计", "12"], ["总计", "42"]]
        self.assertEqual([state for _c, state, _f in self.totals(*rows)[0]], ["agrees"] * 3)
        self.assertEqual([state for _c, state, _f in self.totals(*rows[:-1], ["总计", "44"])[0]], ["agrees", "agrees", "differs"])

    def test_a_column_with_a_word_in_it_cannot_be_checked(self):
        for word in ("待定", "412 50"):
            got, marked = self.totals(["名称", "金额"], ["甲", "12.50"], ["乙", word], ["丙", "3.00"], ["合计", "99.00"])
            self.assertEqual((got[0][1], (4, 1) in marked), ("unclear", False), word)


    def test_a_sheet_full_of_ones_is_no_sum(self):
        """考勤表：满是 1 和 8，凑得出上千条算式，一条都不算数。"""
        rows = [["%d 日" % d for d in range(1, 13)], *[["1" if (r + d) % 5 else "0.5" for d in range(12)] for r in range(9)]]
        self.assertEqual(sheet(*rows)["sums"], [])
        eights = sheet(["早", "晚", "一共"], *[["4", "4", "8"]] * 5)
        self.assertEqual(eights["sums"], [], "the same row again and again proves nothing")


class Reading(unittest.TestCase):
    def test_a_cell_is_read_alone_and_without_its_lines(self):
        image, strips = table(), []
        pen = ImageDraw.Draw(image)
        pen.rectangle((470, 330, 494, 350), fill=0)
        pen.rectangle((506, 330, 530, 350), fill=0)
        page = {"tilt": 0.0, "lines": [line("3080", 440, 325, 560, 355)]}   # 一行跨过两格
        seen = grid.look(image, page)
        cells.place(seen, page)

        def spell_all(pictures):
            strips.extend(pictures)
            return [(list("30"), [], .99) for _ in pictures]
        cells.twice(seen, page, spell_all)
        self.assertEqual([s.height for s in strips], [48, 48])
        for strip in strips:   # 带着格子的线的话，会有一列从上黑到下
            self.assertLess((np.asarray(strip.convert("L")) < 128).all(axis=0).sum(), 1)
        self.assertEqual([(c["first"], c["second"], c["across"]) for c in seen["tables"][0]["cells"][:2]], [("30", "30", True), ("80", "30", True)])

    def test_words_keep_their_spaces_and_pieces_stay_apart(self):
        page = {"tilt": 0.0, "lines": [line("Steel bracket", 520, 325, 700, 355), line("12", 210, 325, 240, 355), line("34", 300, 325, 330, 355), line("甲", 210, 485, 240, 515), line("乙", 210, 505, 240, 535)]}
        seen = grid.look(table(ys=[300, 380, 540, 620]), page)
        cells.place(seen, page)
        cells.twice(seen, page, lambda pictures: [([], [], .99) for _ in pictures])
        got = {(c["row"], c["col"]): c["first"] for c in seen["tables"][0]["cells"]}
        self.assertEqual((got[0, 0], got[0, 1], got[1, 0]), ("12 34", "Steel bracket", "甲\n乙"))

    def test_a_bar_is_as_long_as_a_dash(self):
        self.assertGreater(cells.bar(np.pad(np.ones((2, 27), bool), 20)), .9)
        for other in (np.ones((20, 3), bool), np.ones((2, 120), bool)):
            self.assertEqual(cells.bar(np.pad(other, 20)), 0.0)
        self.assertEqual(cells.longest(np.array([[1, 1, 0, 1], [1, 1, 1, 0]], bool)), 3)


if __name__ == "__main__":
    unittest.main()
