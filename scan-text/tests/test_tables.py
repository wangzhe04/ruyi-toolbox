"""自己编的几页办公纸，从图走到草稿里的格子。认字的模型是假的：答案由画页面的人给。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np

from ruyi_scan_text import tables
from . import sheets


def read(sheet, eyes=None):
    return tables.read(eyes or sheet.eyes(), sheet.image, sheet.found())


def words(table):
    return {(c["row"], c["col"]): c["text"] for c in table["cells"]}


def marks(table):
    return {(c["row"], c["col"]): c["check"] for c in table["cells"] if c["check"]}


class Pages(unittest.TestCase):
    def whole(self, sheet, marked=None):
        got = read(sheet)
        self.assertEqual([r["why"] for r in got["refused"]], [])
        self.assertEqual([words(t) for t in got["tables"]], sheet.truth)
        for table in got["tables"]:
            self.assertEqual(marks(table), marked or {})
        return got

    def test_a_delivery_note(self):
        got = self.whole(sheets.goods())
        self.assertEqual([(s["kind"], s.get("state"), s.get("wrong")) for s in got["tables"][0]["sums"]], [("rows", None, []), ("total", "agrees", None), ("total", "agrees", None)])
        self.assertEqual({c["side"] for c in got["tables"][0]["cells"] if c["row"] and c["col"] == 4}, {"right"})

    def test_faint_lines_on_a_page_that_leans(self):
        self.whole(sheets.goods(ink=(178, 178, 178), width=1).leant(1.6).scanned())

    def test_merged_cells(self):
        got = self.whole(sheets.merged())
        spans = {(c["row"], c["col"]): (c["rowSpan"], c["colSpan"]) for c in got["tables"][0]["cells"] if c["rowSpan"] * c["colSpan"] > 1}
        self.assertEqual(spans, {(0, 0): (2, 1), (0, 1): (1, 2), (0, 3): (1, 2), (2, 0): (2, 1)})

    def test_two_tables_on_a_page(self):
        self.assertEqual([(t["rows"], t["cols"]) for t in self.whole(sheets.two())["tables"]], [(6, 5), (3, 3)])

    def test_pages_lying_on_their_side_and_on_their_head(self):
        for turn in (90, 180, 270):
            with self.subTest(turn):
                sheet = sheets.merged().rotated(turn)
                got = self.whole(sheet)
                flat, table = tables.flat_picture(sheet.image, got), got["tables"][0]
                self.assertEqual(flat.size, sheets.A4, "it stands upright again")
                x, y = table["xs"][0], table["ys"][0]
                self.assertLess(np.asarray(flat.convert("L"))[y - 3:y + 4, x + 50:x + 200].min(axis=0).max(), 100, "the stored places lie on the lines of the picture")

    def test_a_stamp_over_figures(self):
        """章盖住的几格，读得对不对都要请人看。红章、蓝章都不会多出格子来。"""
        got = read(sheets.goods().stamp(1180, 560))
        self.assertEqual((len(got["tables"]), words(got["tables"][0])), (1, sheets.goods().truth[0]))
        self.assertEqual({k for k, why in marks(got["tables"][0]).items() if "under_stamp" in why}, {(r, 4) for r in range(2, 6)})
        blue = sheets.goods().stamp(850, 480, colour=(60, 70, 190))
        got = tables.read(Anything(), blue.image, blue.found())
        self.assertEqual([(t["rows"], t["cols"]) for t in got["tables"]], [(6, 5)])
        self.assertTrue(all(marks(got["tables"][0]).get((r, 3)) for r in range(2, 5)))

    def test_a_dark_header(self):
        got = self.whole(sheets.dark_header())
        self.assertEqual({(c["row"], c["col"]): (c["rowSpan"], c["colSpan"]) for c in got["tables"][0]["cells"] if c["rowSpan"] * c["colSpan"] > 1}, {(0, 0): (2, 1), (0, 1): (1, 2), (0, 3): (1, 2)})
        bare = sheets.dark_header((40, 60, 90))   # 表头里一条线也看不出来
        got = tables.read(Anything(), bare.image, bare.found())["tables"][0]
        head = [c for c in got["cells"] if c["row"] == 0]
        self.assertEqual([(c["colSpan"], "several_cells" in c["check"]) for c in head], [(5, True)])

    def test_an_invoice_in_euros(self):
        got = self.whole(sheets.invoice(), {(0, 0): ["odd_writing"], (2, 1): ["letter_or_digit"]})
        self.assertEqual([(s["kind"], s.get("state")) for s in got["tables"][0]["sums"]], [("rows", None), ("total", "agrees")])

    def test_figures_that_are_no_plain_numbers(self):
        got = read(sheets.statistics())
        self.assertEqual({k: v for k, v in marks(got["tables"][0]).items() if k[0]}, {(r, 2): ["footnote"] for r in (1, 2, 3)})
        self.assertEqual({k: v for k, v in marks(got["tables"][1]).items() if k[0]}, {(r, 1): ["thousands_or_decimals"] for r in (1, 2)})
        self.assertEqual([s["state"] for s in got["tables"][0]["sums"]], ["unclear", "agrees"])

    def test_what_was_written_with_a_pen(self):
        got = read(sheets.handwriting())
        self.assertEqual({k for k, why in marks(got["tables"][0]).items() if "by_hand" in why}, {(r, c) for r in range(1, 4) for c in (2, 3, 4)})

    def test_dashes_and_counting_words(self):
        got = read(sheets.dashed())["tables"][0]
        self.assertEqual(words(got)[1, 0], "一")
        self.assertEqual({words(got)[k] for k in ((2, 2), (3, 3), (4, 2), (4, 3))}, {"—"})
        self.assertEqual([(s["state"], s["because"]) for s in got["sums"]], [("unclear", [2, 2]), ("unclear", [3, 3])], "two of the dashes were not read, only seen: they are yellow")

    def test_two_readings_that_differ(self):
        got = read(sheets.goods(again={(2, 4): "376.80"}, how={(1, 3): {"seen": "O.85"}, (3, 4): {"score": .7}}))["tables"][0]
        first = {(c["row"], c["col"]): c for c in got["cells"]}
        self.assertEqual((first[2, 4]["text"], first[2, 4]["again"]), ("376.00", "376.80"))
        self.assertIn("read_differently", first[1, 3]["check"])
        self.assertEqual(first[3, 4]["check"], ["unsure"])

    def test_what_is_refused_says_why(self):
        for name, sheet, why in (("no lines", sheets.without_lines(), "no_table"), ("level lines", sheets.only_level_lines(), "no_vertical_lines"), ("an open side", sheets.goods(skip={("v", 5, r) for r in range(6)}), "not_closed"),
                                 ("white paper", sheets.Sheet(), "no_table")):
            with self.subTest(name):
                got = read(sheet)
                self.assertEqual((got["tables"], [r["why"] for r in got["refused"]]), ([], [why]))

    def test_a_fault_costs_only_the_tables_of_this_page(self):
        for fault, why in ((ZeroDivisionError, "failed"), (MemoryError, "memory")):
            self.assertEqual(read(sheets.goods(), Anything(fault)), {"tables": [], "refused": [{"why": why}]})


class Anything:
    """每一格都读成同一个字的假模型；给了 fault 就在这时出错。"""

    def __init__(self, fault=None):
        self.fault = fault

    def spell_all(self, strips):
        if self.fault:
            raise self.fault
        return [(["一"], [], .5) for _ in strips]


if __name__ == "__main__":
    unittest.main()
