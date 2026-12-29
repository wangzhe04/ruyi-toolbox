"""Regression cases with invented readings and local, short-lived test jobs."""
from unittest.mock import patch

from ruyi_scan_text import cells, grid, tables, words, draft
from .test_cells import sheet, cell, marks
from . import sheets
from .test_grid import table, line


def test_boundary():
    page = {"tilt": 0., "lines": [line("1110", 440, 325, 560, 355)]}
    seen = grid.look(table(), page)
    cells.place(seen, page)
    with patch.object(cells, "strip", return_value=object()):
        cells.twice(seen, page, lambda _: [(["1"], [], .99), (list("110"), [], .99)])
    made = seen["tables"][0]
    cells.judge(made)
    assert [(c["first"], c["second"]) for c in made["cells"][:2]] == [("11", "1"), ("10", "110")]
    assert all("read_differently" in c["check"] for c in made["cells"][:2])
    assert not cells.stored(made)[0]


def test_comma():
    for figures in (["1,250", "2,4", "3,500"], ["1,250%", "2,750%", "0,50%"]):
        made = sheet(*[[s] for s in figures])
        assert not cells.stored(made)[0]
        assert len(marks(made)) == 3


def merged_sheet(rows, spans):
    made = {"rows": len(rows), "cols": len(rows[0]), "cells": [
        cell(r, c, text, **spans.get((r, c), {}))
        for r, row in enumerate(rows) for c, text in enumerate(row) if text is not None]}
    cells.judge(made)
    return made


def test_missing_divider():
    rows = [["Item", "Qty", "Amount"], ["Alpha", "5", "120"], ["Beta", "8", "30"],
            ["Freight", "55", None], ["Total", None, "205"]]
    made = merged_sheet(rows, {(3, 1): {"colSpan": 2, "home": 2}, (4, 0): {"colSpan": 2}})
    assert "several_cells" in marks(made)[3, 1]
    assert made["sums"][-1]["state"] == "unclear"
    assert made["sums"][-1]["because"] == [3, 1]
    for amount, state in ("150", "agrees"), ("160", "differs"):   # 合计那一行合并了，数站在金额下面：就和金额比
        made = merged_sheet([*rows[:3], ["Total", amount, None]], {(3, 1): {"colSpan": 2, "home": 2}})
        assert made["sums"][-1]["state"] == state
        assert bool(marks(made)) == (state == "differs")
    # 画出来的一页：Freight 那一行少了数量和金额之间的线
    drawn = [["Item", "Qty", "Amount"], ["Alpha", "5", "120"], ["Beta", "8", "30"], ["Freight", "", "55"], ["Total", "", "205"]]
    lines = [160, 700, 1000, 1400], [400, 470, 540, 610, 680, 750]
    for skip, want in ([("v", 2, 3)], {(3, 1): ["several_cells"]}), ([], {}):
        got = tables.read((page := sheets.Sheet().table(*lines, drawn, skip=skip, merged=[(4, 0, 1, 2)])).eyes(), page.image, page.found())["tables"][0]
        assert marks(got) == want
        assert [s["state"] for s in got["sums"]] == ["unclear" if want else "agrees"]
    # 印好的合并格，数写在正中间，或者是合计那一行：不涂黄
    middle = [["Item", "Qty", "Price", "Amount"], ["Alpha", "5", "2", "10"], ["Beta", "8", "3", "24"], ["Note", "", "", ""], ["Total", "34", "", ""]]
    page = sheets.Sheet().table([160, 500, 800, 1100, 1400], [400, 470, 540, 610, 680, 750], middle, merged=[(4, 1, 1, 3), (3, 1, 1, 3)])
    page.write("77", 935, 645)
    page.second.insert(-2, "77")
    got = tables.read(page.eyes(), page.image, page.found())["tables"][0]
    assert not marks(got)
    assert [(s["row"], s["state"]) for s in got["sums"] if s["kind"] == "total"] == [(4, "unclear")], "77 belongs to no column"


def test_rate():
    for factor in (5, 500):
        made = sheet(["Net", "Rate", "Tax"], *[[str(n * 100), "5%", str(n * factor)] for n in range(1, 4)])
        assert bool(made["sums"]) == (factor == 5)
    made = sheet(["Net", "Rate", "Tax"], *[[str(n), "5%", str(5*n+1)+"%"] for n in range(2, 5)])
    assert not made["sums"]


def test_zero():
    made = sheet(["Qty", "Price", "Amount"], ["2", "3", "6"], ["5", "3", "15"], ["7", "3", "21"], ["0", "3", "99"])
    assert made["sums"][0]["wrong"] == [4]
    assert set(marks(made)) == {(4, i) for i in range(3)}


def test_subtotals():
    for amount in ("65", "5", "30", "35", "2060"):
        made = sheet(["Item", "2025"], ["Alpha", "10"], ["Beta", "20"], ["Subtotal", "30"],
                     ["Freight", "5"], ["Grand Total", amount])
        last = made["sums"][-1]
        assert (last["state"] == "agrees") == (amount == "35")
        assert last["found"] == "35"


def test_vertical_and_credit():
    made = merged_sheet([["Item", "Qty", "Amount"], ["Alpha", "2", "50"], ["Beta", "3", None],
                         ["Paper", "4", "20"], ["Oil", "5", "10"], ["Total", "", "80"]], {(1, 2): {"rowSpan": 2}})
    assert made["sums"][-1]["state"] == "agrees"
    made = sheet(["Item", "Amount"], ["Credit", "(100)"], ["Paper", "250"], ["Oil", "500"], ["Total", "650"])
    assert made["sums"][-1]["state"] == "unclear"
    assert (1, 1) in marks(made)


def test_omitted():
    for text, extra in (("10", {"second": "70"}), ("12 34", {}), ("10kg", {}), ("0010", {})):
        made = sheet(["Item", "Amount"], ["Paper", text], ["Oil", "20"], ["Salt", "30"],
                     ["Total", "60" if text == "10" else "50"], at={(1, 1): extra})
        assert draft.count_sums(made) == {"unclear": 1}
        assert made["sums"][0]["because"] == [1, 1]
        for lang in words.LANGUAGES:
            assert "B5" in str(draft.sums(made, lang))
    for text in ("", "12 34", "10"):   # 都盖着章
        made = sheet(["Qty", "Price", "Amount"], ["2", "3", "6"], ["5", "3", "15"], ["7", "3", "21"],
                     [text, "3", "30"], at={(4, 0): {"stamp": True}})
        assert draft.count_sums(made) == {"unclear": 1}
        assert "A8" in str(draft.sums(made, "en"))


def test_an_empty_cell_or_a_clean_dash_is_nothing():
    """加班费空着、运费没有数量、还没有填的合计：纸上就是这样，没有什么要看的。墨没有认出来的格子另有 not_read。"""
    dash = {(1, 2): {"bar": 1.0}}
    for hole, at in (("", {}), ("—", dash)):
        made = sheet(["姓名", "基本工资", "加班费", "应发"], ["周明", "5200", hole, "5200"], ["吴芳", "5337", "419", "5756"], ["郑凯", "5474", "838", "6312"], ["王静", "5611", "120", "5731"], ["合计", "21622", "1377", "22999"], at=at)
        assert not marks(made)
        assert draft.count_sums(made) == {"agrees": 4}
    made = sheet(["品名", "数量", "单价", "金额"], ["垫圈", "120", "0.85", "102.00"], ["轴承", "16", "23.50", "376.00"], ["密封胶", "8", "41.20", "329.60"], ["运费", "", "", "50.00"], ["毛巾", "2", "赠品", "赠品"], ["", "", "", ""], ["合计", "146", "", "857.60"])
    assert set(marks(made)) == {(5, 3)}, "赠品 among figures was marked before, too"
    assert draft.count_sums(made) == {"agrees": 3}
    # 有墨、没有认出来：不是空的
    made = sheet(["Item", "Amount"], ["Paper", ""], ["Oil", "20"], ["Salt", "30"], ["Total", "50"], at={(1, 1): {"left": 1.0}})
    assert draft.count_sums(made) == {"unclear": 1}


def test_extras_reset():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ruyi_scan_text.work import Worker

    with TemporaryDirectory() as folder:
        worker, job = Worker(None), Path(folder) / "jobs" / ("a" * 32)
        job.mkdir(parents=True)
        with patch.object(worker, "_tell"):
            for _ in range(3):
                made, _ = worker._extra(job, job, "searchable.pdf", "PDF", lambda p: p.write_bytes(b"ok"))
                assert made


def test_extras_bind():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ruyi_scan_text import work

    with TemporaryDirectory() as folder:
        studio = work.Studio(Path(folder))
        jid = "b" * 32
        part = studio.folder(jid) / "files" / "1" / "text"
        part.mkdir(parents=True)
        files = []
        for role, name in [("data", "text.json"), ("copy", "searchable.pdf"), ("draft", "tables-draft.xlsx")]:
            path = part / name
            path.write_bytes(b'{"pages":[]}')
            files.append({"role": role, "file": name, "name": name, "sha256": work.digest(path)})
        for damaged in ("copy", "draft"):
            path = part / next(f["file"] for f in files if f["role"] == damaged)
            path.write_bytes(b"changed")
            end = dict(state="done", source={"sha256": "a"}, files=files, copy={}, tables={}, **work.facts([]))
            got = work.Worker(studio)._bind(jid, [{"path": "a"}], [end])
            assert [f["role"] for f in got["files"][2:]] == (["copy"] if damaged == "draft" else ["draft"])
            assert "problem" in got["documents"][0][work.EXTRAS[damaged]]
            path.write_bytes(b'{"pages":[]}')


def test_cache():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ruyi_scan_text import work, jobs

    with TemporaryDirectory() as folder:
        studio = jobs.Studio(Path(folder))
        root = studio.folder("a" * 32)
        (root / "text").mkdir(parents=True)
        path = root / "text" / "text.json"
        for reason in ("memory", "failed", "no_table"):
            pages = [{"page": 1, "tables": {"refused": []}}, {"page": 2, "tables": {"refused": [{"why": reason}]}}]
            jobs.write(path, dict(dpi=200, sourceSha256="a", component=work.TABLES_BY, tablesBy=work.TABLES_BY, pages=pages))
            jobs.write(root / "end.json", dict(state="done", source={"sha256": "a"}, files=[dict(file=path.name, sha256=jobs.digest(path))]))
            assert studio.finished("a", work.SEEN_BY, 200, [1, 2]) == pages
            assert studio.finished("a", work.TABLES_BY, 200, [1, 2], "tables") == (pages if reason == "no_table" else None)
            partial = {}
            studio.finished("a", work.TABLES_BY, 200, [1, 2], "tables", partial)
            assert partial[1] == pages[0]
            assert (2 in partial) == (reason == "no_table")


def test_zoom():
    from unittest.mock import Mock
    import pytest

    picture = Mock(size=(3000, 4000))
    picture.convert.return_value = picture
    found = {"turned": 0, "tilt": 0., "lines": [line("123", 0, 0, 90, 16)]}
    picture.resize.side_effect = AssertionError("oversized allocation")
    assert tables.read(None, picture, found)["refused"] == [{"why": "table_too_large"}]
    for size in ([8563, 11417], [9000, 40]):
        with pytest.raises(grid.TooLarge):
            tables.flat_picture(picture, {"turned": 0, "flat": {"size": size, "angle": 0}})
    picture.resize.assert_not_called()


def test_many_totals():
    import io
    from PIL import Image
    from .test_draft import Workbook

    for lang in words.LANGUAGES:
        made = sheet(["Item", "Amount"], *[row for i in range(13) for row in
                     (["Paper", "10"], ["Oil", "20"], ["Subtotal", "30" if i == 3 else "31"])])
        made.update(xs=[0, 100, 200], ys=list(range(0, 821, 20)))
        for c in made["cells"]:
            c["box"] = [100*c["col"], 20*c["row"], 100*c["col"]+99, 20*c["row"]+19]
        found = {"turned": 0, "flat": {"size": [200, 820], "angle": 0}, "tables": [made], "refused": []}
        out = io.BytesIO()
        result = draft.write(out, [{"page": 1, "tables": found}], lambda _: Image.new("RGB", (200, 820)), lang)
        book = Workbook(out.getvalue())
        summary = book.sheet(book.names[0])["A2"][0]
        assert "B7" in summary
        assert {"zh": "「算式」", "en": "“Sums”"}[lang] in summary
        assert len(book.sheet(book.names[2])) >= 13
        assert book.names[2] in book.sheet(book.names[1])["A2"][0]
        assert "B7" in str(book.sheet(book.names[2])["A1"])
        assert "B7, B10" in words.drafted([(0, result)], lang)[0][-1]["reason"]


def test_digit_spaces():
    for a, b in [("1234", "12 34"), ("12 34", "1234"), ("1234", "12\n34"), ("１ ２３４", "1234")]:
        made = sheet([a], at={(0, 0): {"second": b}})
        assert "read_differently" in marks(made)[0, 0]
        assert not cells.stored(made)[0]
    assert not marks(sheet(["Steel bracket"], at={(0, 0): {"second": "Steelbracket"}}))


def test_blue_ink_note():
    from pathlib import Path
    for name in ("README.md", "README_EN.md"):
        assert "80%" in (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")


def test_range_edges():
    dated = sheet(["项目", "2025.10", "2025.9"], ["甲", "10", "20"], ["乙", "20", "30"], ["合计", "30", "50"])
    assert draft.count_sums(dated) == {"agrees": 2}
    missing = sheet(["Paper", "12 34"], ["Salt", "20"], ["Soap", "30"], ["Total", "50"])
    assert missing["sums"][-1]["because"] == [0, 1]
    items = [["Item", "Amount"], ["Paper", "10"], ["Soap", "20"], ["Total", "30"]]
    for last, state in ("5", "unclear"), ("35", "agrees"), ("65", "unclear"):   # 一个数的一段碰巧相等，不算
        assert sheet(*items, ["Salt", "5"], ["Total", last])["sums"][-1]["state"] == state
    assert sheet(*items, ["Salt", "5"], ["Oil", "7"], ["Total", "12"])["sums"][-1]["state"] == "agrees", "every part has its own total"
    for text in ("?", "(100)"):
        made = sheet(["Item", "Amount"], ["Paper", text], ["Salt", "20"], ["Total", "20"])
        assert (1, 1) in marks(made)
        assert made["sums"][-1]["because"] == [1, 1]


def test_shift_past_equal_digits():
    group = [cell(0, i, a, b, across=True) for i, (a, b) in enumerate(zip(["1", "11", "10"], ["11", "11", "0"]))]
    made = {"rows": 1, "cols": 3, "cells": group}
    cells.judge(made)
    assert set(marks(made)) == {(0, 0), (0, 1), (0, 2)}


def test_unresolved_operand_in_receipt():
    from .test_draft import book
    from . import sheets
    _, answer = book(sheets.goods(again={(2, 2): "18"}))
    for lang in words.LANGUAGES:
        checks, _ = words.drafted([(0, answer)], lang)
        check = next(c for c in checks if c["name"] == "table_sums")
        assert check["status"] == "not_checked"
        assert "C6" in check["reason"]


def test_missing_total_and_blank_product():
    made = sheet(["Item", "Amount"], ["Paper", "10"], ["Soap", "20"], ["Total", ""])
    assert (made["sums"], marks(made)) == ([], {}), "nothing is written there, and nothing is said about it"
    made = sheet(["Item", "Amount"], ["Paper", ""], ["Soap", ""], ["Total", "15"])
    assert draft.count_sums(made) == {"unclear": 1}, "a total of nothing: perhaps the figures were not found"
    made = sheet(["Qty", "Price", "Amount"], ["2", "3", "6"], ["5", "3", "15"], ["7", "3", "21"], ["", "25", "25"])
    assert (made["sums"][0]["count"], draft.count_sums(made), marks(made)) == (3, {"agrees": 1}, {}), "freight: there is nothing to multiply"


ORDINARY = {   # 平常的表，每一格都读对了：不该有黄格，合计也都该对得上
    "a column called 合计": ([["姓名", "基本工资", "奖金", "合计"], ["周明", "5200", "300", "5500"], ["吴芳", "5337", "419", "5756"], ["郑凯", "5474", "838", "6312"], ["合计", "16011", "1557", "17568"]], {}, 4),
    "months": ([["项目", "1月", "2月", "3月", "合计"], ["房租", "3200", "3200", "3200", "9600"], ["水电", "486", "512", "430", "1428"], ["保洁", "600", "600", "600", "1800"], ["合计", "4286", "4312", "4230", "12828"]], {}, 4),
    "a header of two storeys": ([["部门", "2025年", None, None, "全年"], [None, "1季度", "2季度", "3季度", None], ["东区", "120", "135", "150", "405"], ["西区", "98", "110", "102", "310"], ["合计", "218", "245", "252", "715"]],
                                {(0, 0): {"rowSpan": 2}, (0, 1): {"colSpan": 3}, (0, 4): {"rowSpan": 2}}, 4),
    "amounts of six digits": ([["项目", "本年"], ["工资", "120000"], ["材料", "146600"], ["合计", "266600"]], {}, 1),
    "sizes as heads": ([["款式", "35", "40", "45", "合计"], ["红", "3", "4", "5", "12"], ["蓝", "6", "7", "8", "21"], ["合计", "9", "11", "13", "33"]], {}, 4),
    "one year as a head": ([["产品", "2025"], ["钢材", "1218"], ["水泥", "3400"], ["合计", "4618"]], {}, 1),
    "columns that are numbered": ([["项目", "单位", "数量", "金额"], ["甲", "乙", "1", "2"], ["钢材", "吨", "12", "48000"], ["水泥", "吨", "30", "13500"], ["合计", "", "42", "61500"]], {}, 2),
    "a balance sheet": ([["资产", "行次", "期末余额"], ["流动资产：", "", ""], ["货币资金", "1", "120500.00"], ["存货", "2", "88300.00"], ["流动资产合计", "3", "208800.00"], ["非流动资产：", "", ""], ["固定资产", "4", "310000.00"], ["无形资产", "5", "42000.00"],
                         ["非流动资产合计", "6", "352000.00"], ["资产总计", "7", "560800.00"]], {}, 3),
    "of which": ([["类别", "人数"], ["在职", "120"], ["其中：女", "45"], ["退休", "30"], ["其中：女", "10"], ["劳务", "8"], ["其中：女", "3"], ["合计", "158"]], {}, 1),
    "shares": ([["类别", "金额", "占比"], ["人工", "333", "33.3%"], ["材料", "333", "33.3%"], ["其他", "334", "33.3%"], ["合计", "1000", "100%"]], {}, 2),
    "tax": ([["名称", "数量", "单价", "金额", "税率", "税额", "价税合计"], ["轴承", "16", "23.50", "376.00", "13%", "48.88", "424.88"], ["密封胶", "8", "41.20", "329.60", "13%", "42.85", "372.45"], ["垫圈", "120", "0.85", "102.00", "13%", "13.26", "115.26"],
             ["合计", "", "", "807.60", "", "104.99", "912.59"]], {}, 6),
    "a journal": ([["日期", "摘要", "借方", "贷方"], ["12-01", "购料", "320.00", ""], ["12-08", "收款", "", "1,200.00"], ["12-20", "运费", "80.00", ""], ["", "本月合计", "400.00", "1,200.00"], ["", "本年累计", "5,300.00", "9,800.00"]], {}, 2),
    "a total in one wide cell": ([["品名", "数量", "单价", "金额"], ["垫圈", "120", "0.85", "102.00"], ["轴承", "16", "23.50", "376.00"], ["密封胶", "8", "41.20", "329.60"], ["合计", "807.60", None, None]], {(4, 1): {"colSpan": 3}}, 2),
    "numbers that go on": ([["序号", "品名", "数量"], ["1", "甲", "5"], ["2", "乙", "6"], ["3", "丙", "7"], ["合计", "", "18"]], {}, 1),
    "sizes with a unit": ([["品名", "规格", "数量"], ["密封胶", "300ml", "8"], ["螺栓", "M10", "300"], ["焊条", "50kg", "2"], ["合计", "", "310"]], {}, 1),
    "lists with commas": ([["名称", "数量", "附件"], ["甲", "1,250.50", "3,5"], ["乙", "2,400.00", ""], ["合计", "3,650.50", ""]], {}, 1),
}


def test_ordinary_tables_stay_white():
    for name, (rows, spans, count) in ORDINARY.items():
        made = merged_sheet(rows, spans)
        assert {k: v for k, v in marks(made).items() if "3,5" not in rows[k[0]][k[1]]} == {}, name
        assert draft.count_sums(made) == {"agrees": count}, name


def test_a_figure_that_goes_wrong_is_never_covered_by_a_sum():
    """平常的表里，一个数错了一位、没有读出来，或者读得没有把握：不能还说都对得上。"""
    for name in ("a column called 合计", "months", "a header of two storeys", "amounts of six digits", "a balance sheet", "one year as a head", "a total in one wide cell"):
        rows, spans, _count = ORDINARY[name]
        for c in [c for c in merged_sheet(rows, spans)["cells"] if c["row"] > 1 and c["col"] and cells.value(c["text"]) is not None and rows[0][c["col"]] not in ("行次", "数量", "单价")]:
            r, k, text = c["row"], c["col"], c["text"]
            for new, more in (text[:-1] + str((int(text[-1]) + 3) % 10), {}), (text[1:], {}), (text, {"sure": .5}):
                spoiled = [[new if (i, n) == (r, k) else t for n, t in enumerate(row)] for i, row in enumerate(rows)]
                assert set(draft.count_sums(merged_sheet(spoiled, {**spans, (r, k): {**spans.get((r, k), {}), **more}}))) != {"agrees"}, (name, r, k, new)


def test_a_grand_total_covers_every_part():
    parts = [["Item", "Amount"], ["Apple", "120"], ["Pear", "180"], ["Total", "300"], ["Melon", "340"], ["Mint", "110"]]
    assert sheet(*parts, ["Grand Total", "750"])["sums"][-1]["state"] == "agrees"
    assert sheet(*parts, ["Grand Total", "450"])["sums"][-1]["state"] == "unclear", "the last part alone is no grand total"
    # 小计自己没有核对，就不能替总计作证
    made = sheet(parts[0], ["Apple", "120kg"], ["Pear", "180"], ["Subtotal", "300"], ["Melon", "340"], ["Mint", "110"], ["Grand Total", "750"])
    assert [s["state"] for s in made["sums"]] == ["unclear", "unclear"]
    made = sheet(["项目", "数"], ["上年结转", "300"], ["小计", "500"], ["运费", "20"], ["合计", "520"])
    assert "B8 的合计没核对：B6 也没有对上。" in draft.sums(made, "zh")[1]


def test_a_row_of_small_figures_is_no_header():
    """苹果 1 2：不能在一列里当表头，在另一列里当数。"""
    made = sheet(["Item", "Jan", "Feb"], ["Apple", "1", "2"], ["Pear", "12", "13"], ["Total", "12", "15"])
    assert [s["state"] for s in made["sums"]] == ["unclear", "agrees"]
    for total, states in (("33", ["agrees", "agrees"]), ("37", ["agrees", "differs"])):   # 说不准的一行，每一列都用同一种看法
        assert [s["state"] for s in sheet(["甲", "2025", "x"], ["乙", "10", "15"], ["丙", "20", "18"], ["合计", "30", total])["sums"]] == states


def test_quantities_are_no_serial_numbers():
    rows = ["Milk", "2", "10", "20"], ["Apple", "3", "11", "33"], ["Tea", "4", "12", "48"], ["Bread", "6", "21", "126"], ["Total", "", "", "227"]
    made = sheet(["Item", "Qty", "Price", "Amount"], *rows)
    assert (marks(made), draft.count_sums(made)) == ({}, {"agrees": 2})
    assert "out_of_count" in marks(sheet(["品名", "行次"], ["甲", "1"], ["乙", "2"], ["丙", "8"], ["丁", "4"]))[3, 1]


def test_a_mismatch_marks_every_figure_that_may_explain_it():
    made = sheet(["Item", "Amount"], ["Apple", "120"], ["Pear", "230"], ["Melon", "330"], ["Total", "690"])
    assert set(marks(made)) == {(1, 1), (2, 1), (3, 1), (4, 1)}
    # 数量乘单价对得上的金额不用怀疑：错的是合计，或者没有单价的那一行
    made = sheet(["Item", "Qty", "Price", "Amount"], ["Apple", "2", "60", "120"], ["Pear", "5", "46", "230"], ["Melon", "3", "110", "330"], ["Freight", "", "", "35"], ["Total", "", "", "716"])
    assert set(marks(made)) == {(4, 3), (5, 3)}


def test_a_comma_in_a_list_does_not_colour_the_table():
    made = sheet(["名称", "数量", "附件"], ["甲", "1,250", "3,5"], ["乙", "2,400", ""], ["合计", "3,650", ""])
    assert set(marks(made)) == {(1, 2)}


def test_gaps_in_dates_and_codes():
    for a, b in ("2025-12-01 10:30", "2025-12-0110:30"), ("WPA 50", "WPA50"):
        assert not marks(sheet([a], at={(0, 0): {"second": b}}))


def test_a_longer_reading_is_no_shift():
    """第一格少认了一个字，后面几格两遍都一样：只标第一格。"""
    group = [cell(0, i, a, b, across=True) for i, (a, b) in enumerate([("铜垫", "铜垫圈"), ("120", "120"), ("0.85", "0.85")])]
    made = {"rows": 1, "cols": 3, "cells": group}
    cells.judge(made)
    assert set(marks(made)) == {(0, 0)}
