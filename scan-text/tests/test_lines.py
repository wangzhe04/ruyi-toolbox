"""先后、要核对的地方、数字的位置。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ruyi_scan_text import lines
from ruyi_scan_text.export import documents


def line(text, box, score=.99, size=(1000, 1000)):
    l, t, r, b = (v * size[i % 2] for i, v in enumerate(box))
    quad = [[l, t], [r, t], [r, b], [l, b]]
    return {"text": list(text), "at": [(i + .5) / len(text) for i in range(len(text))], "score": score, "level": quad, "quad": quad}


def page(*rows, size=(1000, 1000)):
    return {"size": size, "level": size, "lines": list(rows)}


class Order(unittest.TestCase):
    def names(self, pieces):
        return "".join(lines.order(pieces))

    def test_rows_from_left_to_right(self):
        self.assertEqual(self.names({"c": [.1, .2, .2, .23], "b": [.5, .1, .6, .13], "a": [.1, .105, .2, .135]}), "abc")

    def test_two_columns_under_a_heading(self):
        pieces = {"H": [.1, .05, .9, .08], "Z": [.1, .9, .9, .93]}
        pieces |= {n: [.1, .1 + i * .05, .45, .13 + i * .05] for i, n in enumerate("abcd")}
        pieces |= {n: [.55, .1 + i * .05, .9, .13 + i * .05] for i, n in enumerate("efgh")}
        self.assertEqual(self.names(pieces), "HabcdefghZ")

    def test_long_names_with_their_amounts_stay_together(self):
        names, sums = ("设备总价含税含运输", "第一期付款签约后付", "第二期付款验收后付", "第三期付款质保期满", "履约保证金合同生效", "违约金上限按总价算", "质量保证金尾款扣留"), "abcdefg"
        found = page(*(line(n, (.1, .1 + i * .04, .42, .125 + i * .04)) for i, n in enumerate(names)), *(line("人民币%d,280.00元整" % i, (.55, .1 + i * .04, .88, .125 + i * .04)) for i, _ in enumerate(sums)))
        self.assertEqual([r["text"][:4] for r in lines.arrange(found)[:4]], ["设备总价", "人民币0", "第一期付", "人民币1"])

    def test_two_columns_of_prose_stay_columns_although_one_is_full_of_figures(self):
        left = [line("截至2025年12月31日，本公司账面余额为%d万元，较上年" % (120 + i), (.1, .1 + i * .04, .46, .125 + i * .04)) for i in range(14)]
        right = [line("管理层在编制财务报表时需要作出判断和估计，这些判断", (.54, .1 + i * .04, .9, .125 + i * .04)) for i in range(14)]
        self.assertEqual("".join(r["text"][0] for r in lines.arrange(page(*left, *right))), "截" * 14 + "管" * 14)

    def test_a_table_with_a_number_in_every_right_cell_is_read_row_by_row(self):
        """修前先读完左边一列、再读右边一列：百分之几不再挨着它说的是哪一笔。"""
        rows = (("合同签订后预付款项", "支付合同总价的30%"), ("设备运到工地验收后", "支付合同总价的40%"), ("安装调试全部完成后", "支付合同总价的20%"), ("质保期满以后付尾款", "支付合同总价的10%"), ("逾期付款的滞纳金额", "每天按欠款的0.5%"))
        cells = [line(t, (x, .1 + i * .04, x + .3, .125 + i * .04)) for i, row in enumerate(rows) for x, t in zip((.1, .5), row)]
        self.assertEqual([r["text"] for r in lines.arrange(page(*cells))], [t for row in rows for t in row])

    def test_numbered_lists_side_by_side_stay_columns(self):
        names = ("安全生产责任", "消防检查制度", "设备维修记录", "人员培训计划", "仓库管理办法", "车辆使用规定")
        for left, right in (("%d、", "1%d、"), ("1.%d", "2.%d"), ("(%d)", "(1%d)")):
            cells = [line((mark % (i + 1)) + name, (x, .1 + i * .04, x + .3, .125 + i * .04)) for x, mark in ((.1, left), (.55, right)) for i, name in enumerate(names)]
            self.assertEqual([r["text"] for r in lines.arrange(page(*cells))], ["".join(c["text"]) for c in cells], left)
        self.assertEqual([lines.mostly_figures(t) for t in ("(300)", "30%", "1,284,560.00", "12.50元", "支付总价的30%", "3、保养", "2.1项目概况")], [True] * 5 + [False] * 2)

    def test_a_table_is_not_two_columns(self):
        pieces = {n: [.1 + .3 * (i % 3), .1 + .05 * (i // 3), .2 + .3 * (i % 3), .13 + .05 * (i // 3)] for i, n in enumerate("abcdefghi")}
        self.assertEqual(self.names(pieces), "abcdefghi")


class Marks(unittest.TestCase):
    def test_figures_nobody_writes_like_this(self):
        for text in ("3.134.58", "16.209.60", "23,555,47", "1,23", "12,3456", "-1.2,3", "072.00"):
            self.assertTrue(lines.odd_figure(text), text)
        for text in ("1,234.56", "23,555", "0.5", "12", "-4.23%", "2026.12.24", "2026.12", "10:30", "1/2", "12/24/2026", "¥1,280.00", "1.2.3", "1，234.50", "85%", "+7.5"):
            self.assertFalse(lines.odd_figure(text), text)

    def test_letters_among_figures(self):
        for text in ("IS0 8601", "P0-26-1187", "1O5", "3l.5"):
            self.assertTrue(lines.mixed(text), text)
        for text in ("ISO 8601", "PO-26-1187", "RY-2081-01", "A4", "H2O", "GB18030", "Q0123", "10 Oct", "v2.0", "5 l"):
            self.assertFalse(lines.mixed(text), text)

    def test_reasons_and_where_the_sign_stands(self):
        rows = lines.arrange(page(line("金额 16.209.60 元，数量 12", (.1, .1, .6, .13)), line("看不清的一行", (.1, .2, .6, .23), .5), line("∞", (.1, .3, .12, .33)), line("一切正常 58", (.1, .4, .4, .43))))
        self.assertEqual([r.get("check") for r in rows], [["odd_figure"], ["unsure"], ["easily_mistaken"], None])
        self.assertEqual([lines.marked(r) for r in rows], ["金额 16.209.60[?] 元，数量 12", "看不清的一行[?]", "∞[?]", "一切正常 58"])
        self.assertEqual([f["text"] for r in rows for f in r.get("figures", ())], ["16.209.60", "12", "58"])

    def test_print_under_a_stamp_and_a_figure_without_its_beginning(self):
        stamped = {**line("1,280.00", (.1, .1, .3, .13)), "stamp": True}
        rows = lines.arrange(page(stamped, line(",072.00", (.1, .2, .3, .23)), line("，另附", (.1, .3, .3, .33))))
        self.assertEqual([r.get("check") for r in rows], [["under_stamp"], ["odd_figure", "cut_off"], None])
        self.assertEqual(lines.arrange(page({**line("共计 6,035.0", (.4, .1, 1, .13)), "edge": True}))[0]["check"], ["cut_off"])   # 写到了纸边
        self.assertNotIn("check", lines.arrange(page(line("共计 6,035.0", (.4, .1, 1, .13))))[0])   # 只是裁得紧
        self.assertEqual(lines.marked(rows[0]), "1,280.00[?]")

    def test_a_figure_has_its_own_place(self):
        (row,) = lines.arrange(page(line("共计 1,250 元", (.2, .1, .6, .14))))
        l, t, r, b = row["figures"][0]["box"]
        self.assertEqual((t, b), (.1, .14))
        step = .4 / 10
        self.assertAlmostEqual(l, .2 + 3 * step, places=3)
        self.assertAlmostEqual(r, .2 + 8 * step, places=3)

    def test_a_character_of_two_code_units_does_not_shift_or_crash(self):
        odd = line("ab12", (.1, .1, .5, .13))
        odd["text"], odd["at"] = ["ab", "1", "2"], [.2, .6, .9]
        self.assertEqual(lines.arrange(page(odd))[0]["figures"][0]["text"], "12")


class Text(unittest.TestCase):
    def test_same_row_new_line_new_block(self):
        found = page(line("项目", (.1, .1, .16, .13)), line("金额", (.5, .1, .56, .13)), line("耗材", (.1, .14, .16, .17)), line("说明", (.1, .3, .16, .33)))
        rows = lines.arrange(found)
        self.assertEqual([r["break"] for r in rows], ["block", "", "line", "block"])
        self.assertEqual(lines.page_text(rows), "项目" + " " * rows[1]["gap"] + "金额\n耗材\n\n说明")
        self.assertGreater(rows[1]["gap"], 20)   # 纸上空得宽，这里也空得宽

    def test_files_are_the_same_every_time_and_say_what_they_are(self):
        rows = lines.arrange(page(line("甲 1.2,3", (.1, .1, .3, .13))))
        pages = [{"page": 2, "lines": rows}, {"page": 5, "lines": []}, {"page": 6, "lines": [], "problem": "这一页坏了，画不出来。"}]
        first, second = (documents({"pages": pages}, {"component": "x"}) for _ in range(2))
        self.assertEqual(first, second)
        text = first[0]["data"].decode("utf-8")
        for part in ("没有人工核对", "== 第 2 页 ==\n\n甲 1.2,3[?]", "== 第 5 页 ==\n\n（没有找到文字）", "== 第 6 页 ==\n\n（这一页没有读出来：这一页坏了"):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
