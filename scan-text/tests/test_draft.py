"""草稿的工作簿：第一行说这是草稿，格子站在原来的位置，旁边的扫描件和认出来的字一行对一行。"""
import io
from pathlib import Path
import re
import sys
import unittest
from xml.etree import ElementTree
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image

from ruyi_scan_text import cells, draft, grid, tables, words
from ruyi_scan_text.xlsx import MAIN
from . import sheets

M = "{%s}" % MAIN


class Workbook:
    """只读回测试要看的：每张工作表里写着什么、什么颜色、图片铺在哪。"""

    def __init__(self, data):
        self.zip = zipfile.ZipFile(io.BytesIO(data))
        styles = self.tree("xl/styles.xml")
        fills = [f.find(".//%sfgColor" % M) for f in styles.find(M + "fills")]
        formats = {f.get("numFmtId"): f.get("formatCode") for f in styles.iter(M + "numFmt")}
        self.styles = [(fills[int(x.get("fillId"))].get("rgb")[2:] if fills[int(x.get("fillId"))] is not None else "", formats.get(x.get("numFmtId"), "")) for x in styles.find(M + "cellXfs")]
        self.names = [s.get("name") for s in self.tree("xl/workbook.xml").iter(M + "sheet")]

    def tree(self, name):
        return ElementTree.fromstring(self.zip.read(name))

    def sheet(self, name):
        """{"A4": (内容, 底色, 数字格式)}。数字是 float，文字是 str，空的是 None。"""
        out = {}
        for c in self.tree("xl/worksheets/sheet%d.xml" % (self.names.index(name) + 1)).iter(M + "c"):
            v = c.find(M + "v")
            text = "".join(t.text or "" for t in c.iter(M + "t")) or None
            out[c.get("r")] = (float(v.text) if v is not None else text, *self.styles[int(c.get("s"))])
        return out

    def merged(self, name):
        return {m.get("ref") for m in self.tree("xl/worksheets/sheet%d.xml" % (self.names.index(name) + 1)).iter(M + "mergeCell")}


def book(*pages, language="zh"):
    """编出来的几页 → (工作簿, write 的回答)。"""
    out = io.BytesIO()
    rows = [{"page": n, "tables": tables.read(s.eyes(), s.image, s.found())} if s else {"page": n, "problem": "坏了"} for n, s in enumerate(pages, 1)]
    said = draft.write(out, rows, lambda n: pages[n - 1].image, language)
    return (Workbook(out.getvalue()) if out.getvalue() else None), said


class Drafts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = sheets.goods(again={(2, 2): "18"}), sheets.merged(), sheets.only_level_lines(), None
        cls.book, cls.said = book(*cls.pages)

    def test_the_first_line_says_that_it_is_a_draft(self):
        for name in ("草稿 第1页 表1", "草稿 第2页 表1"):
            first, fill, _shown = self.book.sheet(name)["A1"]
            self.assertEqual(first, "草稿，请对着「对照」页核对。大约每 1,000 格有 2 格错了没标出来。")
            self.assertTrue(fill)

    def test_nothing_is_called_right(self):
        """哪一种语言、哪一种结果，都不说表格是准的。"""
        for name in self.book.names:
            for content, *_rest in self.book.sheet(name).values():
                self.assertNotRegex(str(content or ""), "准确无误|完全正确|已核对|可以放心")

    def test_every_cell_stands_where_it_stood(self):
        got = self.book.sheet("草稿 第1页 表1")
        self.assertEqual([got[c + "4"][0] for c in "ABCDE"], ["序号", "品名", "数量", "单价", "金额"])
        self.assertEqual([got[c + "5"] for c in "ABCDE"], [(1.0, "", "0"), ("铜垫圈", "", ""), (120.0, "", "0"), (.85, "", "0.00"), (102.0, "", "0.00")])
        self.assertEqual((got["A9"][0], got["B9"][0], got["D9"][0], got["E9"][0]), (None, "合计", None, 993.6))
        self.assertEqual(self.book.merged("草稿 第2页 表1") - {"A1:F1", "A2:F2"}, {"A4:A5", "B4:C4", "D4:E4", "A6:A7"})
        self.assertEqual(self.book.sheet("草稿 第2页 表1")["A6"][0], "东区\n门店")

    def test_a_doubtful_figure_is_yellow_and_text(self):
        got = self.book.sheet("草稿 第1页 表1")
        self.assertEqual(got["C6"], ("16", draft.YELLOW, ""))
        self.assertEqual([r for r, (_c, fill, _s) in got.items() if fill == draft.YELLOW], ["C6"])
        self.assertIn("黄色 1 格拿不准，存成文字，不算进求和。", got["A2"][0])

    def test_the_second_line_says_only_what_counts(self):
        """维护者说：说明稍微有点啰嗦。第二行只留会让人用错数的话，别的在「对照」的第二行。"""
        self.assertEqual(self.book.sheet("草稿 第1页 表1")["A2"][0], "C9 的合计没核对：C6 拿不准。黄色 1 格拿不准，存成文字，不算进求和。有的表没做成，见末页。")
        self.assertEqual(self.book.sheet("对照 第1页 表1")["A2"][0], "C9 的合计没核对：C6 拿不准。E9 的合计对得上。C×D=E 没核对全：C6 拿不准。表格外面的字（标题、「单位：万元」）不在草稿里。")
        self.assertEqual(self.book.sheet("草稿 第2页 表1")["A2"][0], "没有找到能核对的合计。有的表没做成，见末页。", "not that there is none: the program may have missed it")
        good, _said = book(sheets.goods())
        self.assertEqual(good.sheet("草稿 第1页 表1")["A2"][0], "合计对得上。")
        self.assertIn("C9、E9 的合计对得上。C×D=E，4 行都对得上。", good.sheet("对照 第1页 表1")["A2"][0])

    def test_a_mismatch_comes_first(self):
        page = sheets.goods(again={(3, 2): "3"})
        page.lines = [{**line, "text": list("933.60")} if "".join(line["text"]) == "993.60" else line for line in page.lines]
        page.second[-1] = "933.60"
        wrong, said = book(page)
        got = wrong.sheet("草稿 第1页 表1")
        self.assertEqual(got["A2"][0], "E9 的合计对不上，上面加起来是 993.60。还有 1 处没核对，见「对照」。黄色 2 格拿不准，存成文字，不算进求和。")
        self.assertEqual((got["E9"][:2], said["tables"][0]["sums"], said["tables"][0]["checkCells"]), (("933.60", draft.YELLOW), {"differs": 1, "unclear": 2}, ["E9", "C7"]))
        self.assertLess(len(got["A2"][0]), 62)

    def test_lines_two_in_words(self):
        """表里写着什么 → 第二行说什么。"""
        from .test_cells import sheet
        def line(*rows, language="zh", missing="", **more):
            return draft.warning(sheet(*rows, **more), {"missing": missing}, language)
        head, body = ["项目", "数", "率"], (["甲", "1,200", "33.3%"], ["乙", "300", "66.9%"])
        self.assertEqual(line(head, *body, ["合计", "1,600", "100.0%"]), "B7 的合计对不上，上面加起来是 1,500。还有 1 处，见「对照」。黄色 6 格拿不准，存成文字，不算进求和。")
        self.assertIn("加起来是 100.2%。", line(head[::2], *(r[::2] for r in body), ["合计", "100.0%"]))
        self.assertEqual(line(["项目", "本年"], ["营业利润", "86,200.00"], ["营业外收入", "3,150.00"], ["营业外支出", "1,250.00"], ["利润总额", "88,100.00"]), "B8 的合计没核对：说不准是哪几行的和。", "no other sum is made up, and it is not called wrong")
        self.assertEqual(line(["项目", "数"], ["甲", "120"], ["乙", "待定"], ["合计", "150"]), "B7 的合计没核对：B6 算不进去。")
        self.assertEqual(line(["名称", "重量"], ["甲", "12kg"], ["乙", "3kg"]), "有 2 格数字存成文字，不算进求和。没有找到能核对的合计。")
        self.assertEqual(line(["名称", "重量", "数"], ["甲", "12kg", "3"], ["乙", "3kg", "5"], ["合计", "", "8"], at={(1, 0): {"stamp": True}}), "黄色 1 格拿不准，另有 2 格数字是文字，都不算进求和。合计对得上。")
        self.assertEqual(line(["Qty", "Price", "Amount"], ["2", "3", "6"], ["5", "3", "15"], ["7", "4", "29"], ["8", "4", "32"], ["3", "9", "27"]), "A7×B7 和 C7 对不上。黄色 3 格拿不准，存成文字，不算进求和。")
        self.assertEqual(line(["Qty", "Price", "Amount"], ["2", "3", "6"], ["5", "3", "15"], ["7", "4", "28"], language="en"), "The rows agree.")
        self.assertEqual(line(["Item", "Amount"], ["Bolt", "1,000"], ["Nut", "250"], ["Total", "1,300"], language="en"), "The total in B7 does not agree, the figures above it add up to 1,250. Yellow cells are doubtful (2). They are text and do not count in sums.")

    def test_the_scan_and_the_text_lie_row_by_row(self):
        name = "对照 第1页 表1"
        got = self.book.sheet(name)
        text = [r for r, (content, *_rest) in got.items() if content in ("铜垫圈", "滚动轴承", "合计")]
        self.assertEqual(text, ["B7", "B10", "B19"], "three rows each: the scan, the text, a gap")
        self.assertEqual([got["F%d" % r][0] for r in (4, 7, 10)], ["第 4 行", "第 5 行", "第 6 行"], "the row on the sheet with the draft")
        self.assertEqual(got["G10"][0], "C：读了两遍，另一遍是「18」")
        self.assertTrue(all(content is None or isinstance(content, str) for content, *_rest in got.values()), "as it was read, not as a number")
        drawing = self.book.tree("xl/drawings/drawing1.xml")
        self.assertEqual([[int(n.text) for n in a.iter() if n.tag.endswith(("}col", "}row"))] for a in drawing], [[0, 2 + 3 * r, 5, 3 + 3 * r] for r in range(6)])

    def test_the_picture_reaches_from_the_first_column_to_the_last(self):
        """画在扫描件上的框就是程序认定的格子：竖线的位置和下面的列宽一样。"""
        with Image.open(io.BytesIO(self.book.zip.read("xl/media/image3.jpeg"))) as image:   # 「滚动轴承」那一行
            pixels = np.asarray(image.convert("RGB")).astype(int)
        wide = np.array([float(c.get("width")) for c in self.book.tree("xl/worksheets/sheet2.xml").iter(M + "col")][:5])
        edges = np.cumsum(wide)[:-1] / wide.sum() * pixels.shape[1]
        rows = pixels[6:-8]
        for x in edges:
            near = rows[:, int(x) - 4:int(x) + 5]
            self.assertTrue(((near[:, :, 2] - near[:, :, 0] > 60) | (near[:, :, 0] - near[:, :, 2] > 100)).any(axis=1).mean() > .9, "a frame stands at %d" % x)
        yellow = (pixels[:, :, 2] < 180) & (pixels[:, :, 0] > 230) & (pixels[:, :, 1] > 210)
        columns = np.flatnonzero(yellow.mean(axis=0) > .5)
        self.assertTrue(edges[1] - 3 < columns.min() < columns.max() < edges[2] + 3, "only the doubtful cell is yellow")

    def test_rows_that_a_cell_runs_over_stay_together(self):
        self.assertEqual(draft.bands(tables.read(sheets.merged().eyes(), sheets.merged().image, sheets.merged().found())["tables"][0]), [(0, 2), (2, 4), (4, 5)])
        got = self.book.sheet("对照 第2页 表1")
        self.assertEqual((got["A5"][0], got["B6"][0], got["A10"][0], got["B11"][0]), ("部门", "收入", "东区\n门店", "980"))
        self.assertIn("A5:A6", self.book.merged("对照 第2页 表1"))

    def test_what_was_not_done_is_written_down(self):
        self.assertEqual(self.book.names, ["草稿 第1页 表1", "对照 第1页 表1", "草稿 第2页 表1", "对照 第2页 表1", "没有做的"])
        got = self.book.sheet("没有做的")
        self.assertEqual([(got["A%d" % r][0], got["B%d" % r][0]) for r in (3, 4)], [("第 3 页上部", words.why("no_vertical_lines", "zh")), ("第 4 页", words.why("damaged", "zh"))])
        self.assertEqual(self.said["refused"], [{"page": 3, "why": "no_vertical_lines", "part": 0}, {"page": 4, "why": "damaged"}])
        self.assertEqual([{k: t[k] for k in ("page", "sheet", "rows", "cols", "cells", "toCheck")} for t in self.said["tables"]],
                         [{"page": 1, "sheet": "草稿 第1页 表1", "rows": 6, "cols": 5, "cells": 30, "toCheck": 1}, {"page": 2, "sheet": "草稿 第2页 表1", "rows": 5, "cols": 5, "cells": 21, "toCheck": 0}])

    def test_the_first_line_stays_and_the_sheet_says_draft(self):
        """往下翻的时候，第一行要一直看得见；工作表的名字里也有「草稿」。"""
        for name in self.book.names[:4]:
            pane = self.book.tree("xl/worksheets/sheet%d.xml" % (self.book.names.index(name) + 1)).find(".//%spane" % M)
            self.assertEqual((pane.get("ySplit"), pane.get("topLeftCell"), pane.get("state")), ("1", "A2", "frozen"), name)

    def test_pages_without_a_table_are_no_tables_that_were_not_made(self):
        """四页信和一张没封口的表：要说的是那张表，不是那几页信。"""
        open_side = sheets.goods(skip={("v", 5, r) for r in range(6)})
        got, said = book(sheets.without_lines(), sheets.without_lines(), sheets.goods(), sheets.Sheet(), sheets.without_lines(), open_side)
        self.assertEqual([r["why"] for r in said["refused"]], ["no_table"] * 4 + ["not_closed"])
        last = got.sheet("没有做的")
        self.assertEqual([last["A%d" % r][0] for r in (3, 4)], ["第 6 页上部", "这几页上没有找到画着线的表格：1、2、4、5。"])
        got, _said = book(sheets.goods(), sheets.without_lines())
        self.assertEqual(got.names, ["草稿 第1页 表1", "对照 第1页 表1"], "nothing was refused, so there is no list of it")
        self.assertIn("这几页上没有找到画着线的表格：2。", got.sheet("对照 第1页 表1")["A2"][0])

    def test_figures_that_stay_text(self):
        """带单位的数求和时是 0：不说的话，人会以为只有黄色的没算进去。"""
        rows = [["名称", "重量", "电话", "金额"], ["铜线", "12kg", "62781234", "€1,200.00"], ["铝排", "3.5kg", "62785678", "€310.00"], ["线鼻", "15kg", "62781235", "€45.50"], ["合计", "30.5kg", "", "€1,555.50"]]
        got, _said = book(sheets.Sheet().table([160, 400, 700, 1000, 1400], [400, 470, 540, 610, 680, 750], rows))
        sheet = got.sheet("草稿 第1页 表1")
        self.assertEqual([sheet[c + "5"] for c in "BCD"], [("12kg", "", ""), ("62781234", "", ""), (1200.0, "", '"€"#,##0.00')])
        self.assertEqual(sheet["A2"][0], "有 4 格数字存成文字，不算进求和。合计对得上。")
        self.assertIn("有 4 格数字存成了文字，因为带单位，或者看着像编号。", got.sheet("对照 第1页 表1")["A2"][0])

    def test_what_cannot_be_checked_is_not_called_wrong(self):
        rows = [["项目", "本年"], ["营业利润", "86,200.00"], ["营业外收入", "3,150.00"], ["营业外支出", "1,250.00"], ["利润总额", "88,100.00"]]
        got, said = book(sheets.Sheet().table([160, 700, 1200], [400, 470, 540, 610, 680, 750], rows))
        self.assertEqual((said["tables"][0]["toCheck"], said["tables"][0]["sums"]), (0, {"unclear": 1}))
        self.assertEqual(got.sheet("草稿 第1页 表1")["A2"][0], "B8 的合计没核对：说不准是哪几行的和。")

    def test_no_table_no_file(self):
        got, said = book(sheets.without_lines())
        self.assertEqual((got, said), (None, {"tables": [], "refused": [{"page": 1, "why": "no_table"}]}))

    def test_in_english(self):
        got, _said = book(sheets.english(), sheets.only_level_lines(), sheets.without_lines(), sheets.without_lines(), language="en")
        self.assertEqual(got.names, ["Draft p1 table 1", "Check p1 table 1", "Not done"])
        first, second = got.sheet("Draft p1 table 1")["A1"][0], got.sheet("Draft p1 table 1")["A2"][0]
        self.assertEqual(first, "Draft: compare it with the “Check” sheet. About 2 of 1,000 cells are wrong without a mark.")
        self.assertEqual(second, "Yellow cells are doubtful (4). They are text and do not count in sums. The totals agree. Some tables were not made, see the last sheet.")
        self.assertIn("The totals in C9, E9 agree. C×D=E agrees in all 4 rows.", got.sheet("Check p1 table 1")["A2"][0])
        self.assertEqual([got.sheet("Not done")["A%d" % r][0] for r in (3, 4)], ["page 2, top", "No table with ruling lines was found on pages 3, 4."])
        self.assertEqual(got.sheet("Draft p1 table 1")["D5"], (3.75, "", '"$"0.00'))
        chinese = re.compile("[\u4e00-\u9fff]")
        self.assertFalse([c for name in got.names for c, *_rest in got.sheet(name).values() if chinese.search(str(c or ""))])

    def test_the_same_pages_give_the_same_file(self):
        rows = [{"page": 1, "tables": tables.read(self.pages[0].eyes(), self.pages[0].image, self.pages[0].found())}]
        files = [io.BytesIO(), io.BytesIO()]
        for out in files:
            draft.write(out, rows, lambda n: self.pages[0].image, "zh")
        self.assertEqual(files[0].getvalue(), files[1].getvalue())


class Words(unittest.TestCase):
    def test_every_code_has_words_in_both_languages(self):
        """grid.py 和 cells.py 里写的每一个代号，都有话说；没有用不到的话。"""
        source = lambda module: Path(module.__file__).read_text(encoding="utf-8")  # noqa: E731
        whys = set(re.findall(r'(?:no\(|"why": |return )"([a-z_]+)"', source(grid) + source(cells) + source(tables) + source(draft)))
        whys = whys - {"right", "agrees", "unclear"} - {"no_table"} | {"row_line_missing", "column_line_missing"}   # 靠右、合计的结果；没有表格的页合成一句话（without）；最后两个写在同一行里
        self.assertEqual(whys, set(words.WHY))
        checks = set(re.findall(r'(?:why\.append\(|mark\([^\n]*)"([a-z_]+)"\)', source(cells)))
        self.assertEqual(checks, set(words.CHECK))
        for table in (words.WHY, words.CHECK, words.SAID):
            for code, texts in table.items():
                self.assertEqual(len(texts), 2, code)
                self.assertEqual(texts[0].count("%"), texts[1].count("%"), code)
                self.assertNotRegex(texts[1], "[\u4e00-\u9fff]", code)

    def test_what_the_receipt_says(self):
        table = {"page": 1, "sheet": "草稿 第1页 表1", "rows": 2, "cols": 2, "cells": 4, "toCheck": 0, "sums": {}}
        states = lambda checks: {c["name"]: c["status"] for c in checks}  # noqa: E731
        reason = lambda checks: next(c["reason"] for c in checks if c["name"] == "tables_found")  # noqa: E731
        none = lambda *pages: [{"page": n, "why": "no_table"} for n in pages]  # noqa: E731
        checks, answer = words.drafted([(0, {"tables": [table], "refused": []})], "zh")
        self.assertEqual(states(checks), {"table_draft": "not_verified", "tables_found": "passed"}, "it is never passed as a whole")
        self.assertEqual((answer["made"], answer["notMade"], "withoutTable" in answer), ([table], [], False))
        checks, answer = words.drafted([(1, {"tables": [{**table, "toCheck": 3, "sums": {"agrees": 1, "differs": 2}}], "refused": [{"page": n, "why": "not_closed", "part": 0} for n in range(2, 9)]}), (2, {"problem": "磁盘满了。"})], "zh")
        self.assertEqual(states(checks), {"table_draft": "not_verified", "tables_found": "failed", "doubtful_cells": "failed", "table_sums": "failed"})
        for part in ("有表格没有做：第 1 份第 2 页上部", "还有 4 处", "第 2 份磁盘满了。"):
            self.assertIn(part, reason(checks))
        self.assertEqual((answer["made"][0]["file"], len(answer["notMade"]), answer["problems"]), (1, 7, ["第 2 份磁盘满了。"]))
        # 六页的文件：一张表做了，一张没封口的没做，四页是信
        checks, answer = words.drafted([(0, {"tables": [table], "refused": [*none(1, 2, 4, 5), {"page": 6, "why": "not_closed", "part": 2}]})], "zh")
        self.assertTrue(reason(checks).startswith("有表格没有做：第 6 页下部："), reason(checks))
        self.assertTrue(reason(checks).endswith("看不清。这几页上没有找到画着线的表格：1、2、4、5。"), reason(checks))
        self.assertEqual(([r["page"] for r in answer["notMade"]], answer["withoutTable"]), ([6], "这几页上没有找到画着线的表格：1、2、4、5。"))
        checks, answer = words.drafted([(0, {"tables": [table], "refused": none(2, *range(4, 10))})], "en")
        self.assertEqual((states(checks)["tables_found"], answer["withoutTable"]), ("passed", "No table with ruling lines was found on pages 2, 4-9."), "letters are no failure")
        checks, answer = words.drafted([(0, {"tables": [table], "refused": [{"page": 3, "why": "damaged"}]})], "zh")
        self.assertEqual(reason(checks), "没能找表格的页：第 3 页：这一页坏了，没有读出来。", "nobody knows whether there was a table on it")

    def test_a_total_that_could_not_be_checked_is_not_passed(self):
        for sums, want in (({"agrees": 2}, ("passed", None)), ({"agrees": 2, "unclear": 1}, ("not_checked", "1 处合计或算式没核对。")), ({"agrees": 1, "unclear": 1, "differs": 1}, ("failed", words.said("sums_differ", "zh", 1))), ({}, None)):
            table = {"page": 1, "sheet": "草稿 第1页 表1", "rows": 2, "cols": 2, "cells": 4, "toCheck": 0, "sums": sums}
            checks, _answer = words.drafted([(0, {"tables": [table], "refused": []})], "zh")
            self.assertEqual(next(((c["status"], c.get("reason")) for c in checks if c["name"] == "table_sums"), None), want, sums)

    def test_when_there_is_no_table_at_all(self):
        """一封信里没有表格：不能说「有表格没有做」。"""
        none = lambda *pages: {"tables": [], "refused": [{"page": n, "why": "no_table"} for n in pages]}  # noqa: E731
        table = {"page": 1, "sheet": "草稿 第1页 表1", "rows": 2, "cols": 2, "cells": 4, "toCheck": 0, "sums": {}}
        for language, said, there in (("zh", "没有找到画着线的表格，所以没有做 Excel 文件。没有线的表格做不了。", "第 2、3 份里"), ("en", "No table with ruling lines was found%s, so no Excel file was made. A table without lines cannot be done.", " in files 2, 3")):
            checks, answer = words.drafted([(0, none(1, 2))], language)
            self.assertEqual(checks, [{"name": "tables_found", "status": "failed", "reason": said.replace("%s", "")}])
            self.assertEqual((answer["made"], answer["notMade"], answer["withoutTable"]), ([], [], said.replace("%s", "")))
            checks, answer = words.drafted([(1, {"tables": [table], "refused": []}), (2, none(1)), (3, none(1))], language)
            self.assertEqual((checks[1]["status"], checks[1]["reason"]), ("failed", said.replace("%s", there) if language == "en" else there + said))
        checks, answer = words.drafted([(0, {"tables": [], "refused": [{"page": 1, "why": "not_closed", "part": 1}]})], "zh")
        self.assertTrue(checks[0]["reason"].endswith("。没有做出 Excel 文件。"), checks[0]["reason"])


if __name__ == "__main__":
    unittest.main()
