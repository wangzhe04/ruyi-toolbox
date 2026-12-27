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
            "bar": 0.0, "left": 0.0, "stroke": 0.0, "hand": False, "wide": 0.0, "raised": False, **more}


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


def stored(*rows):
    """工作簿里写成数字的格子 {(行, 列): 数}，和提醒说「按文字存着」的有几格。"""
    made = sheet(*rows)
    figures, left = cells.stored(made)
    return {(made["cells"][k]["row"], made["cells"][k]["col"]): float(value) for k, (value, _shown) in figures.items()}, left


class Numbers(unittest.TestCase):
    def test_what_is_written_as_a_number(self):
        for text, want in (("12.50", ("12.50", "0.00")), ("1,234", ("1234", "#,##0")), ("-3,000.5", ("-3000.5", "#,##0.0")), ("−7", ("-7", "0")), ("¥1,234.00", ("1234.00", '"¥"#,##0.00')), ("$ 3.75", ("3.75", '"$"0.00')),
                           ("12.5%", ("0.125", "0.0%")), ("(1,234.00)", ("-1234.00", "#,##0.00;(#,##0.00)")), ("+5", ("5", "+0;-0;0")), ("0", ("0", "0")), ("0.05", ("0.05", "0.00")), ("１２", ("12", "0")),
                           ("€1,555.50", ("1555.50", '"€"#,##0.00')), ("£9", ("9", '"£"0')), ("-€45.50", ("-45.50", '"€"0.00')), ("1,200元", ("1200", '#,##0"元"')), ("860.50 元", None), ("12.50€", ("12.50", '0.00"€"')), ("¥2025.10", ("2025.10", '"¥"0.00'))):
            self.assertEqual(cells.number(text), want or ("860.50", '0.00"元"'), text)

    def test_what_stays_text(self):
        """编号、电话、两个数、括号里的序号、日期，和认成「一」的负号：都不替人决定。"""
        for text in ("", "007", "00.5", "13800138000", "123456789012345678", "12 34", "4\n36", "(3)", "2026-04-15", "12/3", "1.2.3", "3.134.58", "1,23", "12元5角", "1.2万元", "一12.5", "—5", "A5", "合计", "="):
            self.assertIsNone(cells.number(text), text)

    def test_a_footnote_mark_is_no_digit(self):
        """1218① 是 1218 加一个注号。折成半角的话，它会变成 12181，两张工作表就说得不一样了。"""
        for text in ("1218①", "503②", "1,198.0①", "75.0③", "305 ③", "88⑴", "35²", "1250¹", "2½", "½", "⑩", "-5③", "¥88②"):
            self.assertIsNone(cells.number(text), text)
            self.assertIsNone(cells.value(text), text)
        self.assertEqual(marks(sheet(["产品", "产量"], ["钢材", "1218①"], ["水泥", "3400"], ["面积", "15 m²"])), {(1, 1): ["footnote"]})
        self.assertEqual(stored(["产品", "产量"], ["钢材", "1218①"], ["水泥", "3400"]), ({(2, 1): 3400.0}, 0))
        self.assertIn("read_differently", marks(judge_one("1218①", "12181"))[0, 0], "folded into digits the two readings would be the same")

    def test_months_and_days_are_no_amounts(self):
        """2025.10 存成数就是 2025.1，十月和一月变成同一个月。"""
        for text in ("2025.10", "2025.1", "1998.07", "20251203", "19991231"):
            self.assertIsNone(cells.number(text), text)
        for text in ("2025.13", "2025.00", "20251303", "20250532", "30251203", "2025"):
            self.assertIsNotNone(cells.number(text), text)
        self.assertEqual(stored(["月份", "产量"], ["2025.12", "3"], ["2025.10", "7"], ["2025.1", "11"])[0], {(1, 1): 3.0, (2, 1): 7.0, (3, 1): 11.0})
        self.assertEqual(stored(["金额"], ["2025.10"], ["417.71"], ["88.60"]), ({(1, 0): 2025.1, (2, 0): 417.71, (3, 0): 88.6}, 0), "among amounts it is an amount")
        self.assertEqual(stored(["金额"], ["2025.10"], ["300"], ["1200"]), ({(2, 0): 300.0, (3, 0): 1200.0}, 1), "and where nobody knows, it is told")
        self.assertEqual(stored(["起止"], ["12/1-12/3"], ["7/7"], ["11.2"], ["1/11"]), ({}, 0))

    def test_a_column_of_codes_is_text_as_a_whole(self):
        """一半是文字、一半是数的一列，筛选和查找都会漏。"""
        codes = [["物料编码", "员工号", "电话", "邮编", "数量"], ["000451", "00731", "62781234", "100083", "12"], ["220019", "20417", "88012245", "710049", "7"], ["102345", "00088", "66031290", "030001", "105"]]
        self.assertEqual(stored(*codes), ({(1, 4): 12.0, (2, 4): 7.0, (3, 4): 105.0}, 0))
        self.assertEqual(stored(["Part no.", "Phone", "Qty"], ["4711", "5550123", "3"], ["812", "5550188", "4"]), ({(1, 2): 3.0, (2, 2): 4.0}, 0))
        self.assertEqual(stored(["物料"], ["000451"], ["220019"]), ({}, 1), "the head says nothing: 220019 is kept as text beside 000451, and that is told")
        self.assertEqual(stored(["客户"], ["100083"], ["200433"], ["710049"]), ({}, 3), "all of one length")
        self.assertEqual(stored(["电话", "62781234", "数量", "15000"]), ({(0, 3): 15000.0}, 0), "a form: the label stands on the left")
        self.assertEqual(stored(["序号", "一号机", "电话费", "手机"], ["1", "15000", "1200", "4300"], ["2", "16000", "980", "4100"])[0],
                         {(1, 0): 1.0, (1, 1): 15000.0, (1, 2): 1200.0, (1, 3): 4300.0, (2, 0): 2.0, (2, 1): 16000.0, (2, 2): 980.0, (2, 3): 4100.0})
        self.assertEqual(stored(["项目", "金额"], ["甲", "120000"], ["乙", "146600"], ["合计", "266600"])[0], {(1, 1): 120000.0, (2, 1): 146600.0, (3, 1): 266600.0}, "a total that agrees: these are amounts")

    def test_a_code_with_a_dot(self):
        """1.10 存成数就是 1.1：第十条和第一条变成同一条。"""
        self.assertEqual(stored(["科目代码", "余额"], ["6001.02", "142"], ["6009.10", "268"]), ({(1, 1): 142.0, (2, 1): 268.0}, 0))
        self.assertEqual(stored(["条款", "页"], ["1.1", "3"], ["1.2", "5"], ["1.10", "12"]), ({(1, 1): 3.0, (2, 1): 5.0, (3, 1): 12.0}, 3))
        self.assertEqual(stored(["长度"], ["1.5"], ["1.25"], ["1.5"]), ({(1, 0): 1.5, (2, 0): 1.25, (3, 0): 1.5}, 0))

    def test_a_form_has_all_kinds_in_one_column(self):
        self.assertEqual(stored(["姓名", "张三", "工号", "00731"], ["电话", "62781234", "入职", "2019.07"], ["工资", "8500.00", "天数", "21"]), ({(2, 1): 8500.0}, 1), "21 stands under a code, and that it stays text is told")

    def test_figures_that_stay_text_are_counted(self):
        self.assertEqual(stored(["名称", "重量", "电压"], ["甲", "12kg", "36V"], ["乙", "3.5kg", "24V"]), ({}, 4))
        self.assertEqual(stored(["内容", "预算"], ["软件", "88,000.00"], ["培训", "6,400（含税）"], ["设备", "HK$1,200.00"])[1], 2)
        self.assertEqual(stored(["日期", "型号", "班次"], ["2025-12-01", "SN-515", "8:30"], ["2025-12-02", "B-2240", "17:05"]), ({}, 0), "nobody adds these up")
        self.assertEqual(stored(["1组", "3"], ["2组", "4"], ["3组", "5"])[1], 0, "the first column names the rows")

    def test_a_dot_that_may_mark_thousands(self):
        """德国的 12.500 是一万二千五。存成 12.5 就小了一千倍，合计还会说对得上。"""
        either = ["thousands_or_decimals"]
        german = sheet(["Artikel", "Menge", "Preis", "Betrag"], ["Schrauben", "12.500", "0,08", "1.000,00"], ["Scheiben", "8.000", "0,03", "240,00"], ["Winkel", "1.250", "1,90", "2.375,00"])
        self.assertEqual({k: v for k, v in marks(german).items() if k[1] == 1}, {(1, 1): either, (2, 1): either, (3, 1): either})
        self.assertEqual(cells.stored(german)[0], {})
        alone = sheet(["Region", "2023"], ["Nord", "12.345"], ["Süd", "9.876"], ["East", "980"], ["Total", "23.201"])
        self.assertEqual(marks(alone), {(1, 1): either, (2, 1): either, (4, 1): either})
        self.assertEqual([s["state"] for s in alone["sums"]], ["unclear"], "nobody knows what these add up to")
        self.assertEqual(marks(sheet(["Teile", "Menge"], ["Muttern", "1.234.567"], ["Bolzen", "12.500"], ["Stifte", "85.00"], ["Splinte", "92.00"]))[2, 1], either, "two dots in one figure: they mark thousands")
        self.assertEqual(marks(sheet(["Gewicht", "Preis"], ["1,250", "0,80"], ["2,400", "12,50"]))[1, 0], either, "and the other way round: here 1,250 is one and a quarter")

    def test_a_dot_that_marks_decimals_for_sure(self):
        for rows in ([["重量"], ["0.125"], ["12.345"], ["8.120"]], [["重量", "金额"], ["12.345", "47,528.25"], ["8.120", "31,262.00"]], [["重量", "金额"], ["12.345", "4752.25"]], [["直径"], ["12.5"], ["3.25"], ["1.125"]], [["占比"], ["12.500%"], ["8.125%"]],
                     [["重量", "单价"], ["2.150", "85.00"], ["1.250", "8.75"]], [["直径", "强度"], ["12.500", "435.2"], ["12.480", "441.0"]], [["数量"], ["1,234"], ["2,500"]]):
            self.assertEqual(marks(sheet(*rows)), {}, rows)


def judge_one(first, second):
    made = {"cells": [cell(0, 0, first, second)], "rows": 1, "cols": 1}
    cells.judge(made)
    return made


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
        self.assertEqual(marks(sheet(["Item", "Qty"], ["Bolt", "Steel"], ["Nut", "Brass"])), {}, "short words are common in an English table")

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


    def states(self, *rows):
        return [(s["row"], s["state"]) for s in sheet(*rows)["sums"] if s["kind"] == "total"]

    def test_words_that_only_contain_a_total(self):
        """Consumables 和 Summer 里面有 sum，工资总额是一项，不是合计。"""
        self.assertEqual(self.states(["Description", "Amount"], ["Consumables, small", "45.00"], ["Oil filter", "36.00"], ["Summer tyres", "340.00"], ["Labour", "120.00"], ["Total", "541.00"]), [(5, "agrees")])
        self.assertEqual(self.states(["Resource", "Q1"], ["Paper", "410"], ["Water consumption", "1,260"], ["Summer staff", "0"], ["Consumables", "515"], ["Total", "2,185"]), [(5, "agrees")])
        self.assertEqual(self.states(["项目", "十月"], ["工资总额", "120,000.00"], ["社会保险", "18,600.00"], ["福利费", "8,000.00"], ["合计", "146,600.00"]), [(4, "agrees")])
        got = sheet(["项目", "本年"], ["营业利润", "86,200.00"], ["营业外收入", "3,150.00"], ["营业外支出", "1,250.00"], ["利润总额", "88,100.00"])
        self.assertEqual(([s["state"] for s in got["sums"]], marks(got)), (["unclear"], {}), "it is not said that it is wrong")
        for label in ("合计", "合 计：", "本页合计", "合计（元）", "小计", "Total", "Sub-total", "Grand total:", "TOTAL (EUR)", "Sum"):
            self.assertEqual(self.states(["名称", "金额"], ["甲", "120.50"], ["乙", "111.00"], [label, "999.00"]), [(3, "differs")], label)
        for label in ("支出合计", "Total assets", "Sum insured"):
            self.assertEqual(self.states(["名称", "金额"], ["甲", "120.50"], ["乙", "111.00"], [label, "999.00"]), [(3, "unclear")], label)
            self.assertEqual(self.states(["名称", "金额"], ["甲", "120.50"], ["乙", "111.00"], [label, "231.50"]), [(3, "agrees")], label)

    def test_a_right_total_that_is_no_plain_sum(self):
        """纸上没有错的合计，不能说它对不上。"""
        for name, rows in (("a part of the row above that is not named", (["职工", "120"], ["女", "45"], ["干部", "30"], ["合计", "150"])), ("three deductions", (["学费", "5000"], ["书费", "300"], ["住宿", "1200"], ["减：奖学金", "1000"], ["减：助学金", "500"], ["减：折扣", "77"], ["合计", "4923"])), ("a deduction", (["Goods", "500.00"], ["Freight", "20.00"], ["Discount", "50.00"], ["Total", "470.00"])),
                           ("after a subtotal", (["甲", "300"], ["乙", "200"], ["小计", "500"], ["折扣", "50"], ["运费", "20"], ["合计", "470"])), ("an average", (["甲", "4.2%"], ["乙", "3.1%"], ["丙", "9.6%"], ["合计", "5.7%"]))):
            self.assertEqual(self.states(["项目", "数"], *rows)[-1][1], "unclear", name)
        self.assertEqual(self.states(["项目", "数"], ["甲", "300"], ["乙", "200"], ["小计", "500"], ["运费", "20"], ["合计", "520"]), [(3, "agrees"), (5, "agrees")])
        self.assertEqual(self.states(["项目", "数"], ["上年结转", "300"], ["小计", "500"], ["运费", "20"], ["合计", "520"])[-1], (4, "unclear"), "the subtotal conflicts with the only detail")
        self.assertEqual(self.states(["项目", "数"], ["小计", "500"], ["小计", "300"], ["总计", "900"]), [(3, "differs")], "nothing but subtotals above it")
        self.assertEqual(self.states(["项目", "金额"], ["年度", "2025"], ["甲", "120"], ["乙", "111"], ["合计", "231"]), [(4, "agrees")], "a year in the second row of the head")
        self.assertEqual(self.states(["项目", "甲", "乙", "丙"], ["栏次", "1", "2", "3"], ["一月", "120", "14", "8"], ["二月", "111", "21", "3"], ["合计", "231", "35", "11"]), [(4, "agrees")] * 3, "the columns are numbered")

    def test_a_figure_with_a_mark_beside_it_adds_up_to_nothing(self):
        """1250² 读成了 12502，或者读对了注号：两种都不能拿去说合计错了。"""
        for text, more in (("12502", {"raised": True}), ("1250②", {})):
            made = sheet(["名称", "数"], ["甲", text], ["乙", "300"], ["丙", "50"], ["合计", "1600"], at={(1, 1): more})
            self.assertEqual(([s["state"] for s in made["sums"]], list(marks(made))), (["unclear"], [(1, 1)]), text)
        self.assertEqual(self.states(["名称", "数"], ["甲", "1250"], ["乙", "300"], ["合计", "1550①"]), [(3, "unclear")])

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

    def test_a_small_sign_high_up_is_no_digit(self):
        """12³ 会读成 123，两遍都是，还很有把握。最后一个字又小又高，就要请人看。"""
        def inked(*signs):
            paper, x = np.zeros((40, 200), bool), 10
            for top, low in signs:
                paper[top:low, x:x + 8] = True
                x += 12
            return paper
        digit, comma, point, high, dash = (8, 30), (27, 34), (27, 30), (4, 17), (18, 21)
        for signs, want in (((digit, digit, high), True), ((digit, high), True), ((digit, comma, digit, digit, digit, high), True), ((digit, point, digit, high), True), ((digit, digit, digit), False), ((digit, point), False), ((digit, dash), False),
                            ((dash, digit, digit), False), ((high,), False), ((), False), (((10, 30), (8, 30), (9, 30)), False), ((digit, digit, (14, 30)), False)):
            self.assertEqual(cells.raised(inked(*signs)), want, signs)
        self.assertEqual(marks(sheet(["面积"], ["123"], ["106"], ["甲"], at={(1, 0): {"raised": True}, (3, 0): {"raised": True}})), {(1, 0): ["footnote"]})
        self.assertEqual(marks(sheet(["面积"], ["123"], at={(1, 0): {"raised": True, "stamp": True}})), {(1, 0): ["under_stamp"]}, "that is a piece of the stamp")

    def test_a_bar_is_as_long_as_a_dash(self):
        self.assertGreater(cells.bar(np.pad(np.ones((2, 27), bool), 20)), .9)
        for other in (np.ones((20, 3), bool), np.ones((2, 120), bool)):
            self.assertEqual(cells.bar(np.pad(other, 20)), 0.0)
        self.assertEqual(cells.longest(np.array([[1, 1, 0, 1], [1, 1, 1, 0]], bool)), 3)


if __name__ == "__main__":
    unittest.main()
