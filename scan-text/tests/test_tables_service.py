"""要表格草稿的整条路：真的 MCP 服务、真的工人进程，编出来的页面，认字的模型是假的。"""
import hashlib
import json
from pathlib import Path
import shutil
import time
import unittest
import zipfile

from . import sheets
from .helpers import Case
from .test_service import FILE, check


class Drafts(Case):
    def setUp(self):
        super().setUp()
        self.env.update(RUYI_SCAN_TEXT_EYES="tests.sheets:KnownEyes", FAKE_SHEETS=str(self.base / "known.json"))

    def paper(self, pages, name="单据 一.tif"):
        """把编出来的几页写成一个文件，像素一个不差。"""
        self.known = [*getattr(self, "known", []), *pages]
        sheets.save(self.base / "known.json", self.known)
        first, *rest = [page.image for page in pages]
        more = {"save_all": True, "append_images": rest, "compression": "tiff_deflate"} if name.endswith(".tif") else {}
        first.save(self.base / name, **more)
        return str(self.base / name)

    def names(self, r, n=0):
        """交出来的工作簿里有哪几张工作表。"""
        path = [f for f in r["files"] if f.endswith(".xlsx")][n]
        with zipfile.ZipFile(self.studio / path) as z:
            self.assertIsNone(z.testzip())
            return z.read("xl/workbook.xml").decode()

    def test_tables_are_a_draft_and_that_is_said_everywhere(self):
        path = self.paper([sheets.goods(again={(2, 2): "18"}), sheets.only_level_lines(), sheets.two()])
        c = self.client()
        r = c.finish(c.tool("scan_read", path=path, tableDraft=True, idempotencyKey="0f" * 16)["id"])
        self.assertEqual((r["state"], r["result"]["pages"]), ("done", 3), r)
        self.assertEqual([a["role"] for a in r["rlink"]["artifacts"]], ["master", "data", "draft"])
        book = r["rlink"]["artifacts"][2]
        data = (self.studio / book["path"]).read_bytes()
        self.assertEqual((book["bytes"], book["sha256"], book["type"]), (len(data), hashlib.sha256(data).hexdigest(), "document.xlsx"))
        self.assertTrue(all(FILE.fullmatch(part) for part in book["path"].split("/")[2:]))
        self.assertEqual([(t["page"], t["rows"], t["cols"], t["toCheck"]) for t in r["tables"]["made"]], [(1, 6, 5, 1), (3, 6, 5, 0), (3, 3, 3, 0)])
        self.assertEqual([(t["page"], "竖线" in t["why"]) for t in r["tables"]["notMade"]], [(2, True)])
        for text in (check(r, "table_draft")["reason"], r["hint"]):
            self.assertIn("草稿", text)
            self.assertIn("大约每 1,000 格有 2 格错了没标出来", text)
        self.assertNotIn("note", r["tables"], "it is said once for the user and once for the record")
        self.assertEqual({name: check(r, name)["status"] for name in ("table_draft", "tables_found", "doubtful_cells", "table_sums", "table_structure")},
                         {"table_draft": "not_verified", "tables_found": "failed", "doubtful_cells": "failed", "table_sums": "not_checked", "table_structure": "not_checked"})
        self.assertIn("第 2 页", check(r, "tables_found")["reason"])
        self.assertIn(book["path"].replace("/", "\\") if "\\" in str(self.studio) else book["path"], r["hint"])
        workbook = self.names(r)
        for name in ("草稿 第1页 表1", "对照 第1页 表1", "草稿 第3页 表2", "没有做的"):
            self.assertIn('"%s"' % name, workbook)
        for word in ("轴承", "993.60", "单据"):   # 交付单会存进项目记录：不带文件里的字，也不带文件名
            self.assertNotIn(word, json.dumps([r["rlink"], r["tables"]], ensure_ascii=False))
        self.assertIn("滚动轴承", c.tool("scan_text", id=r["id"])["text"])

    def test_without_the_wish_everything_is_as_before(self):
        path = self.paper([sheets.goods()])
        c = self.client()
        r = c.finish(c.tool("scan_read", path=path)["id"])
        self.assertEqual((r["state"], len(r["files"]), "tables" in r), ("done", 2, False), r)
        self.assertNotIn("tables", json.loads((self.studio / r["files"][1]).read_text("utf-8"))["pages"][0])
        self.assertFalse({"table_draft", "tables_found"} & {k["name"] for k in r["rlink"]["checks"]})

    def test_a_file_without_a_ruled_table_gives_the_text_and_the_reason(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", path=self.paper([sheets.without_lines()]), tableDraft=True)["id"])
        self.assertEqual((r["state"], len(r["files"]), r["tables"]["made"]), ("done", 2, []), r)
        said = "没有找到画着线的表格，所以没有做 Excel 文件。没有线的表格做不了。"
        self.assertEqual((check(r, "tables_found")["status"], check(r, "tables_found")["reason"], r["tables"]["withoutTable"], r["tables"]["notMade"]), ("failed", said, said, []))
        self.assertNotIn("table_draft", [k["name"] for k in r["rlink"]["checks"]])
        self.assertIn(said, r["hint"])
        self.assertNotIn("Some tables were not made", r["hint"], "there was none")

    def test_in_english(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", path=self.paper([sheets.english(), sheets.without_lines()]), tableDraft=True, language="en")["id"])
        self.assertIn('"Check p1 table 1"', self.names(r))
        for text in (check(r, "table_draft")["reason"], r["hint"]):
            self.assertIn("About 2 of 1,000 cells are wrong without a mark", text)
        self.assertEqual((check(r, "tables_found")["status"], r["tables"]["withoutTable"]), ("passed", "No table with ruling lines was found on page 2."))
        self.assertIn(r["tables"]["withoutTable"], r["hint"])

    def test_several_files_and_one_without_a_table(self):
        one, two = self.paper([sheets.goods()], "一.png"), self.paper([sheets.without_lines()], "二.png")
        three = self.paper([sheets.merged()], "三.png")
        c = self.client()
        r = c.finish(c.tool("scan_read", paths=[one, two, three], tableDraft=True)["id"])
        self.assertEqual((r["state"], [Path(f).name for f in r["files"]]), ("done", ["text.txt", "text.json", "tables-draft-1.xlsx", "tables-draft-3.xlsx"]), r)
        self.assertEqual(([t["file"] for t in r["tables"]["made"]], r["tables"]["notMade"]), ([1, 3], []))
        self.assertEqual([a["name"] for a in r["rlink"]["artifacts"][2:]], ["表格草稿（第 1 份）", "表格草稿（第 3 份）"])
        self.assertTrue(check(r, "tables_found")["reason"].startswith("第 2 份里没有找到画着线的表格"), check(r, "tables_found"))

    def test_killed_between_the_pages_the_result_is_the_same(self):
        path = self.paper([sheets.goods(), sheets.only_level_lines(), sheets.two()])
        c = self.client()
        whole = c.finish(c.tool("scan_read", path=path, tableDraft=True)["id"])
        c.kill()
        shutil.rmtree(self.studio / "jobs" / whole["id"])   # 不然第二次直接用读好的
        c = self.client()
        jid = c.tool("scan_read", path=path, tableDraft=True)["id"]
        log = self.studio / "jobs" / jid / "log.jsonl"
        for _ in range(6000):
            if log.exists() and log.read_bytes().count(b"\n") > 1:   # 第一页读好了
                break
            time.sleep(.01)
        c.kill()
        self.assertFalse((self.studio / "jobs" / jid / "end.json").exists())
        again = self.client().finish(jid)
        self.assertEqual([a["sha256"] for a in again["rlink"]["artifacts"]], [a["sha256"] for a in whole["rlink"]["artifacts"]])

    def test_what_was_read_before(self):
        """只读过文字的，要表格得再读一遍；读过表格的，不用再读：换成英文、或者只要副本，都接着用。"""
        path = self.paper([sheets.goods()], "单据.png")
        c = self.client()
        c.finish(c.tool("scan_read", path=path)["id"])
        first = c.finish(c.tool("scan_read", path=path, tableDraft=True)["id"])
        self.assertEqual(len(first["tables"]["made"]), 1, first)
        c.kill()
        c = self.client(RUYI_SCAN_TEXT_EYES="tests.fake_eyes:Crash")   # 这一回认字的模型一载入就倒下
        second = c.finish(c.tool("scan_read", path=path, tableDraft=True, language="en")["id"])
        self.assertIn('"Draft p1 table 1"', self.names(second))
        third = c.finish(c.tool("scan_read", path=path, searchablePdf=True)["id"])
        self.assertEqual((third["state"], "tables" in third), ("done", False), third)
        self.assertNotIn("tables", json.loads((self.studio / third["files"][1]).read_text("utf-8"))["pages"][0])

    def test_when_the_draft_fails_the_text_is_delivered(self):
        path = self.paper([sheets.goods()], "单据.png")
        c = self.client(RUYI_SCAN_TEXT_EYES="tests.test_tables_service:NoRoom")
        r = c.finish(c.tool("scan_read", path=path, tableDraft=True, searchablePdf=True)["id"])
        self.assertEqual((r["state"], [Path(f).name for f in r["files"]]), ("done", ["text.txt", "text.json", "searchable.pdf"]), r)
        self.assertEqual((r["tables"]["made"], r["tables"]["problems"]), ([], ["写表格失败了，磁盘可能满了。"]))
        self.assertIn("磁盘可能满了", check(r, "tables_found")["reason"])
        self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / r["id"]).iterdir()), ["end.json", "job.json", "text"])

    def test_a_changed_draft_leaves_the_text_available(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", path=self.paper([sheets.goods()], "单据.png"), tableDraft=True)["id"])
        with open(self.studio / r["files"][2], "ab") as fh:
            fh.write(b"x")
        integrity = json.loads((Path(__file__).resolve().parents[1] / "package.json").read_text("utf-8"))["register"]["hyperlink"]["checks"]["integrity"]
        for word, files in (("被改过", r["files"]), ("不见了", r["files"][:2])):
            status = c.tool("scan_status", id=r["id"])
            self.assertEqual((status["state"], status["files"]), ("done", files))
            # 如意的规矩：integrity 里的检查要有一项 passed，不能有 failed；记下的成品要一个不少，不然整个交付都不算数
            self.assertEqual([(k["name"], k["status"]) for k in status["rlink"]["checks"] if k["name"] in integrity], [("text_integrity", "passed")])
            self.assertEqual(status["rlink"]["artifacts"], r["rlink"]["artifacts"], "the record says what was delivered")
            self.assertEqual((check(status, "draft_unchanged")["status"], word in check(status, "draft_unchanged")["reason"]), ("failed", True))
            self.assertIn(word, status["hint"])
            self.assertEqual((check(status, "table_sums")["status"], check(status, "table_draft")["status"]), ("not_checked", "not_verified"))
            self.assertIn("滚动轴承", c.tool("scan_text", id=r["id"])["text"])
            (self.studio / r["files"][2]).unlink(missing_ok=True)
        with open(self.studio / r["files"][1], "ab") as fh:
            fh.write(b"x")
        self.assertEqual(c.tool("scan_status", id=r["id"])["code"], "scan.artifact_changed")

    def test_the_tool_says_what_it_is(self):
        tool = next(t for t in self.client().request("tools/list", {})["result"]["tools"] if t["name"] == "scan_read")
        about = tool["inputSchema"]["properties"]["tableDraft"]["description"]
        for word in ("DRAFT", "a person has to check", "refused with the reason", "Handwriting"):
            self.assertIn(word, about)
        self.assertIn("tableDraft", tool["description"])
        self.assertEqual(tool["inputSchema"]["properties"]["language"]["enum"], ["zh", "en"])


class NoRoom(sheets.KnownEyes):
    """写表格的时候磁盘满了。"""

    def __init__(self):
        super().__init__()
        from ruyi_scan_text import draft

        def full(*_args):
            raise OSError(28, "No space left on device")
        draft.write = full


if __name__ == "__main__":
    unittest.main()
