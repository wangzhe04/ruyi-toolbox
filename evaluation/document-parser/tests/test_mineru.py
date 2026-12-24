import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from align_candidate import close_gap, mineru_blocks, propose_page  # noqa: E402
from benchmark import metrics, score_page  # noqa: E402
from candidate_runtime import build_engine, deny_outside_network  # noqa: E402
from run_candidate import selected  # noqa: E402
from table_detail import page_detail  # noqa: E402

BOX = [.1, .1, .9, .5]


def page(*blocks):
    return {"pages": [{"page_idx": 0, "blocks": list(blocks)}]}


def table(html, note=None):
    parts = [{"type": "table_body", "bbox": BOX, "content": html}]
    if note:
        parts.append({"type": "table_footnote", "bbox": [.1, .5, .4, .55], "content": [{"type": "text", "content": note}]})
    return {"type": "table", "bbox": BOX, "content": parts}


def cell(row, col, rows=1, columns=1):
    return {"row": row, "col": col, "rowSpan": rows, "colSpan": columns}


def gold(name, text, where, **more):
    return {"id": name, "text": text, "bbox": [.2, .2, .3, .25], "cell": where, **more}


class Blocks(unittest.TestCase):
    def test_text_tables_notes_and_lists_in_order(self):
        raw = page({"type": "text", "bbox": [0, 0, 1, .1], "content": [{"type": "text", "content": "甲"}, {"type": "inline_equation", "content": "x"}]},
                   table("<table><tr><td rowspan=2>地区</td><td colspan=2>金额</td></tr><tr><td>1</td><td></td></tr></table>", "注"),
                   {"type": "list", "bbox": [0, .6, 1, .8], "content": [{"type": "text", "bbox": [0, .6, 1, .7], "content": [{"type": "text", "content": "一"}]}, {"type": "text", "bbox": [0, .7, 1, .8], "content": "二"}]})
        got = mineru_blocks(raw)
        self.assertEqual([b["text"] for b in got], ["甲x", "地区", "金额", "1", "", "注", "一", "二"])
        self.assertEqual([b["cell"] for b in got[1:5]], [cell(0, 0, 2), cell(0, 1, 1, 2), cell(1, 1), cell(1, 2)])
        self.assertTrue(all(b["bbox"] == BOX for b in got[1:5]), "MinerU names no box per cell, only one for the table")

    def test_two_cells_with_the_same_text(self):
        golds = [gold("a", "本期", cell(0, 1)), gold("b", "本期", cell(0, 0))]   # the id order is the wrong way round
        blocks = mineru_blocks(page(table("<table><tr><td>本期</td><td>本期</td></tr></table>")))
        plain, tied = (propose_page({"blocks": golds}, blocks, "0", 0, tie)[0] for tie in (False, True))
        self.assertNotEqual([b["cell"] for b in plain], [g["cell"] for g in golds], "without the rule the order of the ids decides")
        self.assertEqual([b["cell"] for b in tied], [g["cell"] for g in golds])

    def test_the_rule_does_not_hide_a_wrong_place(self):
        golds = [gold("a", "12", cell(1, 1))]
        blocks = mineru_blocks(page(table("<table><tr><td>x</td></tr><tr><td>12</td><td>y</td></tr></table>")))
        self.assertEqual(propose_page({"blocks": golds}, blocks, "0", 0, True)[0][0]["cell"], cell(1, 0))


def grid(blocks):
    return {(b["cell"]["row"], b["cell"]["col"], b["cell"]["colSpan"]): b["text"] for b in blocks if b["cell"]}


class Gap(unittest.TestCase):
    def check(self, before, after):
        self.assertEqual(grid(close_gap(mineru_blocks(page(table(before))))), grid(mineru_blocks(page(table(after)))))

    def test_both_signs(self):
        right = "<table><tr><td>项目</td><td>数量</td><td>单价</td></tr><tr><td>笔</td><td>2</td><td>5</td></tr><tr><td>纸</td><td></td><td>7</td></tr></table>"
        self.check("<table><tr><td>项目</td><td>数量</td><td>单价</td><td></td></tr><tr><td>笔</td><td></td><td>2</td><td>5</td></tr><tr><td>纸</td><td></td><td></td><td>7</td></tr></table>", right)
        self.check("<table><tr><td>项目</td><td>数量</td><td colspan=2>单价</td></tr><tr><td>笔</td><td></td><td>2</td><td>5</td></tr><tr><td>纸</td><td></td><td></td><td>7</td></tr></table>", right)

    def test_tables_that_are_left_alone(self):
        for html in ("<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>1</td><td></td><td>3</td></tr></table>",   # a column nobody filled in, heading complete
                     "<table><tr><td>a</td><td>b</td><td></td></tr><tr><td>1</td><td>2</td><td>3</td></tr></table>",   # a heading without a name, no gap
                     "<table><tr><td rowspan=2>a</td><td colspan=2>b</td></tr><tr><td></td><td>c</td></tr></table>",   # a real two-level heading
                     "<table><tr><td>a</td><td></td></tr></table>"):
            self.check(html, html)


class Numbers(unittest.TestCase):
    def test_a_number_before_a_chinese_comma(self):
        def ratios(text):
            truth = {"blocks": [{"id": "a", "text": "同比 -4.23%，面积", "bbox": [0, 0, 1, 1], "numbers": ["-4.23%"]}]}
            return metrics(score_page(truth, {"status": "succeeded", "blocks": [{"goldId": "a", "text": text, "order": 0}]}, "0"))
        self.assertEqual((ratios("同比 -4.23%，面积")["numberAccuracy"], ratios("同比 -4.23%，面积")["numberAccuracyCommaFixed"]), (0, 1))
        for wrong in ("同比 -4.23，面积", "同比 -4.235%，面积", "同比 14.23%，面积", "同比 -4.23%5"):
            self.assertEqual(ratios(wrong)["numberAccuracyCommaFixed"], 0, wrong)


class Detail(unittest.TestCase):
    def test_right_wrong_missing_and_misplaced_numbers(self):
        golds = [gold("a", "1,234.50", cell(0, 0), keyNumber=True), gold("b", "7", cell(0, 1), keyNumber=True), gold("c", "8", cell(0, 2), keyNumber=True), gold("d", "9", cell(0, 3), keyNumber=True),
                 gold("e", "合计", cell(1, 0, 1, 4))]
        found = [{"goldId": "a", "text": "1，234.50", "cell": cell(0, 0)}, {"goldId": "b", "text": "1", "cell": cell(0, 1)}, {"goldId": "d", "text": "9", "cell": cell(0, 2)},
                 {"goldId": "e", "text": "合计", "cell": cell(1, 0)}]
        got, faults = page_detail({"blocks": golds}, found, {(0, 0): "1,234.50", (0, 1): "1", (0, 2): "9", (0, 3): "5"})
        self.assertEqual(dict(got), {"numbers": 4, "numberRight": 2, "numberWrong": 1, "numberMissing": 1, "numberRightWrongPlace": 1, "otherNumberAtItsPlace": 1, "merged": 1, "mergedRight": 0, "mergedTextRight": 1})
        self.assertEqual([f["want"] for f in faults], ["7", "8"])


class Guards(unittest.TestCase):
    def test_a_part_of_the_pages_never_includes_the_reserved_ones(self):
        pages = [{"id": "%s%d" % (c, i), "category": c, "pilot": i < 2, "split": "dev" if i < 4 else "holdout"} for c in "ab" for i in range(6)]
        self.assertEqual([p["id"] for p in selected({"pages": pages}, "dev", ["b"], 9)], ["b0", "b1", "b2", "b3"])
        self.assertEqual([p["id"] for p in selected({"pages": pages}, "dev", None, 1)], ["a0", "b0"])

    def test_only_loopback(self):
        for args in ((None, ("127.0.0.1", 5)), (None, ("::1", 5, 0, 0))):
            deny_outside_network("socket.connect", args)
        deny_outside_network("open", ("x",))
        for event, args in (("socket.connect", (None, ("203.0.113.5", 443))), ("socket.getaddrinfo", ("huggingface.co", 443, 0, 0, 0))):
            with self.assertRaises(RuntimeError):
                deny_outside_network(event, args)

    def test_a_tier_has_to_be_named(self):
        with self.assertRaises(ValueError):
            build_engine("mineru", ".", 4)


if __name__ == "__main__":
    unittest.main()
