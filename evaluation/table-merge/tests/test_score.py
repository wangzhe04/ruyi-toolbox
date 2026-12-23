import csv
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import score  # noqa: E402

HEAD = {"doc": "单据号", "date": "日期", "store": "门店", "item": "商品", "qty": "数量", "price": "单价", "amount": "金额", "currency": "币种"}


def row(doc, amount=10.0, **more):
    return {"doc": doc, "date": "2026-03-05", "store": "甲店", "item": "笔", "qty": 2, "price": 5.0, "amount": amount, "currency": "CNY", "file": "a.xlsx", "sheet": "", **more}


def truth(*rows, damaged=()):
    return {"fields": list(HEAD), "rows": list(rows), "damagedRows": list(damaged), "totals": {"CNY": round(sum(r["amount"] for r in rows), 2)}, "files": []}


class Score(unittest.TestCase):
    def given(self, *rows, heads=HEAD):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.csv"
            with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["一月总表"])
                w.writerow([heads[f] for f in HEAD])
                w.writerows([[r[f] for f in HEAD] for r in rows])
            return score.load(path, list(HEAD))[0]

    def test_everything_right(self):
        rows = [row("A1"), row("000012", 20.5), row(""), row("")]
        got = score.compare(truth(*rows), self.given(*rows))
        self.assertEqual((got["lost"], got["doubled"], got["notData"], got["allFieldsRight"], got["sumsOff"]), (0, 0, 0, 4, {}))

    def test_each_kind_of_fault_has_its_own_name(self):
        want = [row("A1"), row("A2", 20.0), row("A3", 30.0), row("000012", 40.0), row("A5", 50.0)]
        given = [row("A1"), row("A1"), row("A2", 21.0), row("12", 40.0), row("A5", 50.0, date="2026-05-03"), row("合计", 160.0, item="", store=""), row("J9", 7.0)]
        got = score.compare(truth(*want, damaged=[row("J9", 7.0)]), self.given(*given))
        self.assertEqual((got["lost"], got["doubled"], got["notData"], got["recoveredFromDamagedFile"]), (1, 1, 1, 1))
        self.assertEqual(got["wrongFields"], {"amount": 1, "doc": 1, "date": 1})
        self.assertEqual(got["lostByFile"], {"a.xlsx": 1})
        self.assertEqual(got["sumsOff"], {"CNY": round(10 + 10 + 21 + 40 + 50 + 160 - 150, 2)}, "recovered rows do not count as a wrong sum")

    def test_an_amount_that_is_still_text_is_no_amount(self):
        got = score.compare(truth(row("A1", 1234.5)), self.given(row("A1", "￥1,234.50")))
        self.assertEqual((got["amountNotANumber"], got["wrongFields"]), (1, {"amount": 1}))
        got = score.compare(truth(row("A1", 1234.5)), self.given(row("A1", "1,234.50")))
        self.assertEqual(got["wrongFields"], {})


    def test_a_name_with_other_brackets_is_the_same_thing_but_counted(self):
        got = score.compare(truth(row("A1", item="笔（黑）"), row("A2", item="U 盘")), self.given(row("A1", item="笔(黑)"), row("A2", item="U 盘")))
        self.assertEqual((got["allFieldsRight"], got["lost"], got["namesRewritten"]), (2, 0, 1))

    def test_the_kind_reading_looks_into_every_column_of_a_meaning(self):
        want = [row("A1"), row("A2", 20.0)]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.csv"
            path.write_text("单据号,日期,门店,商品,数量,单价,金额,订单编号,销售额,币种\nA1,2026/3/5,甲店,笔,2,5,10,,,CNY\n,2026-03-05,甲店,笔,2,5,,A2,20,\n", encoding="utf-8")
            strict, kind = (score.compare(truth(*want), score.load(path, list(HEAD), kind=k)[0]) for k in (False, True))
        self.assertEqual((strict["allFieldsRight"], strict["lost"], kind["allFieldsRight"], kind["sumsOff"]), (1, 1, 2, {}))
        self.assertEqual(strict["datesInAnotherForm"], 1)


@unittest.skipUnless(importlib.util.find_spec("xlsxwriter"), "needs xlsxwriter, as in the Full package")
class Folders(unittest.TestCase):
    def test_same_bytes_every_time_and_a_consistent_truth(self):
        import generate
        import generate_expenses
        for module, files, rows in ((generate, 48, 3013), (generate_expenses, 15, 811)):
            with self.subTest(module.__name__), tempfile.TemporaryDirectory() as d:
                a, b = module.make(Path(d) / "a"), module.make(Path(d) / "b")
                self.assertEqual(a, b)
                names = sorted(p.name for p in (Path(d) / "a/files").iterdir())
                self.assertEqual((len(names), len(a["rows"])), (files, rows))
                self.assertEqual(names, sorted(f["file"] for f in a["files"]))
                for n in names:
                    self.assertEqual((Path(d) / "a/files" / n).read_bytes(), (Path(d) / "b/files" / n).read_bytes(), n)

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "needs openpyxl, as in the Full package")
    def test_the_blind_folder_and_its_own_check(self):
        here = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            for script in ("generate_stock.py", "check_truth.py"):
                r = subprocess.run([sys.executable, "-B", str(here / "blind" / script), d], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertEqual((r.stdout.count("equal True"), r.stdout.count("equal False")), (3, 0), r.stdout[:800])
            truth = json.loads((Path(d) / "truth.json").read_text(encoding="utf-8"))
            self.assertEqual((len(list((Path(d) / "files").iterdir())), len(truth["rows"]), len(truth["undecidable"])), (29, 868, 5))


if __name__ == "__main__":
    unittest.main()
