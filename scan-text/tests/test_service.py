"""整条路：真的 MCP 服务、真的工人进程，识别模型是假的。"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

from . import heic
from .helpers import Case, held
from ruyi_scan_text import pages as pages_module, photo
from ruyi_scan_text.jobs import Refused, Studio, Unreadable, keyed, only_one, read_log
from ruyi_scan_text.pages import FileProblem

BOOK = [[3, 5], [4], [7, 2, 9]]
LONG = [[i % 12 + 1, (i * 5) % 11 + 1] for i in range(24)]
FILE = re.compile(r"[\w-](?:[\w-]|\.(?=[\w-])){0,79}")   # 工作台对文件名的要求
windows_only = unittest.skipUnless(os.name == "nt", "only Windows locks open files")


def words(page):
    return "\n".join("第%d条" % n for n in page)


def told(book, numbers=None):
    """scan_text 应该给出的全文。"""
    return "\n\n".join("== 第 %d 页 ==\n%s" % (n, words(book[n - 1])) for n in numbers or range(1, len(book) + 1))


def check(r, name):
    return next(k for k in r["rlink"]["checks"] if k["name"] == name)


class Whole(Case):
    def test_from_pdf_to_receipt(self):
        path = self.scan(BOOK)
        c = self.client()
        r = c.tool("scan_read", path=str(path), idempotencyKey="0f" * 16)
        self.assertEqual((r["ok"], r["id"]), (True, keyed("0f" * 16)))
        self.assertIn(r["state"], ("queued", "running"))
        r = c.finish(r["id"])
        self.assertEqual((r["state"], r["result"]), ("done", {"pages": 3, "lines": 6, "characters": 18, "figures": 6, "toCheck": 0}), r)
        link = r["rlink"]
        self.assertEqual((link["schema"], link["profile"], link["operation"]), ("ruyi.hyperlink.v1", "scan-text", "scan_read"))
        self.assertEqual(link["sources"], [{"type": "document", "role": "source", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}])
        self.assertEqual(r["files"], [a["path"] for a in link["artifacts"]])
        self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / r["id"] / "text").iterdir()), ["text.json", "text.txt"])
        for a in link["artifacts"]:
            root, jid, *rest = a["path"].split("/")
            self.assertEqual((root, jid), ("jobs", r["id"]))
            self.assertTrue(all(FILE.fullmatch(p) for p in rest))
            data = (self.studio / a["path"]).read_bytes()
            self.assertEqual((a["bytes"], a["sha256"]), (len(data), hashlib.sha256(data).hexdigest()))
        self.assertEqual([(a["role"], a["type"]) for a in link["artifacts"]], [("master", "text.scan"), ("data", "data.scan")])
        master = (self.studio / r["files"][0]).read_text(encoding="utf-8")
        self.assertEqual(master.split("\n\n", 1)[1], "".join("== 第 %d 页 ==\n\n%s\n\n" % (i + 1, words(p)) for i, p in enumerate(BOOK))[:-1])
        data = json.loads((self.studio / r["files"][1]).read_text(encoding="utf-8"))
        self.assertEqual((data["schema"], data["sourceSha256"]), ("ruyi.scan-text.v1", link["sources"][0]["sha256"]))
        self.assertEqual([[line["text"] for line in p["lines"]] for p in data["pages"]], [["第%d条" % n for n in p] for p in BOOK])
        self.assertTrue(all(0 <= v <= 1 for p in data["pages"] for line in p["lines"] for v in line["box"]))
        self.assertNotIn("条", json.dumps(link, ensure_ascii=False), "the receipt never holds the text")
        self.assertNotIn("合同", json.dumps(link, ensure_ascii=False))
        self.assertEqual({k["name"]: k["status"] for k in link["checks"]}, {"artifact_integrity": "passed", "every_page_read": "passed", "text_found": "passed",
                                                                            "doubtful_places": "passed", "nothing_under_a_red_stamp": "not_checked", "text_accuracy": "not_checked", "table_structure": "not_checked"})
        self.assertEqual(c.tool("scan_text", id=r["id"])["text"], told(BOOK))
        self.assertEqual(c.tool("scan_text", id=r["id"], fromPage=2, toPage=2)["text"], told(BOOK, [2]))
        self.assertEqual(c.tool("scan_text", id=r["id"], fromPage=2)["text"], told(BOOK, [2, 3]))
        self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / r["id"]).iterdir()), ["end.json", "job.json", "text"])
        again = c.tool("scan_read", path=str(path), idempotencyKey="0f" * 16)
        self.assertEqual((again["state"], again["rlink"]), ("done", link), "the same key gives the finished job, not a second one")
        self.assertEqual(c.tool("scan_cancel", id=r["id"])["state"], "done")
        self.assertTrue(path.is_file())

    def test_pictures_and_tiff(self):
        c = self.client()
        for name, book in (("照片 一.png", [[6, 8]]), ("传真.tif", BOOK)):
            with self.subTest(name):
                r = c.finish(c.tool("scan_read", path=str(self.scan(book, name)))["id"])
                self.assertEqual((r["state"], r["result"]["pages"]), ("done", len(book)), r)
                self.assertEqual(c.tool("scan_text", id=r["id"])["text"], told(book))

    def test_a_heic_photo_from_a_phone(self):
        (self.base / "IMG_0001.HEIC").write_bytes(heic.SMALL)
        c = self.client()
        r = c.tool("scan_read", path=str(self.base / "IMG_0001.HEIC"))
        try:
            photo.picture(heic.SMALL, 1, 10 ** 6)
        except photo.PhotoError as exc:   # 少了 HEIF 扩展的一开始就说；只少 HEVC 扩展的量得出大小，读的时候才说
            r = c.finish(r["id"]) if "id" in r else r
            self.assertEqual(r["code"], "scan.format", r)
            self.assertTrue("HEIF" in r["error"] and "HEVC" in r["error"] and "JPG" in r["error"], r)
            self.skipTest("this computer cannot open HEIC: %s" % exc)
        r = c.finish(r["id"])
        self.assertEqual((r["state"], r["result"]["pages"]), ("done", 1), r)

    def test_chosen_pages_come_in_the_order_of_the_file(self):
        c, path = self.client(), str(self.scan(BOOK))
        r = c.finish(c.tool("scan_read", path=path, pages="3, 1", idempotencyKey="ab" * 16)["id"])
        self.assertEqual((r["state"], r["result"]["pages"]), ("done", 2), r)
        self.assertEqual(c.tool("scan_text", id=r["id"])["text"], told(BOOK, [1, 3]))
        self.assertEqual(c.tool("scan_read", path=path, pages="3,1", idempotencyKey="ab" * 16)["id"], r["id"], "spaces do not make another request")
        self.assertEqual(c.tool("scan_read", path=path, pages="1", idempotencyKey="ab" * 16)["code"], "scan.refused")

    def test_a_changed_result_is_not_called_done(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(self.scan(BOOK)))["id"])
        (self.studio / r["files"][1]).write_text("other")
        r = c.tool("scan_status", id=r["id"])
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.artifact_changed"))
        text = c.tool("scan_text", id=r["id"])
        self.assertEqual((text.get("code"), "text" in text), ("scan.artifact_changed", False))

    def test_blank_pages_are_named(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(self.scan([[3], [], [5]])))["id"])
        got = check(r, "text_found")
        self.assertEqual((r["state"], got["status"], check(r, "every_page_read")["status"]), ("done", "failed", "passed"), r)
        self.assertTrue(got["reason"].startswith("第 2 页上没有找到"), got)
        self.assertEqual(c.tool("scan_text", id=r["id"], fromPage=2, toPage=2)["text"], "== 第 2 页 ==\n（没有找到文字）")
        r = c.finish(c.tool("scan_read", path=str(self.scan([[], []], "白纸.pdf")))["id"])
        self.assertEqual((r["state"], r["result"]["lines"]), ("done", 0), r)
        self.assertTrue(check(r, "text_found")["reason"].startswith("整个文件里没有找到"), r)
        r = c.finish(c.tool("scan_read", path=str(self.scan([[2]] + [[]] * 13, "多.pdf")))["id"])
        self.assertIn("第 %s 等 13 页上" % "、".join(map(str, range(2, 14))), check(r, "text_found")["reason"])

    def test_doubtful_places_are_counted_and_named(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(self.scan([[(3, 32), 4], [5], [13]])))["id"])
        got = check(r, "doubtful_places")
        self.assertEqual((r["state"], r["result"]["toCheck"], got["status"]), ("done", 2, "failed"), r)
        self.assertIn("有 2 处", got["reason"])
        self.assertIn("第 1、3 页", got["reason"])
        self.assertNotIn("134", json.dumps(r["rlink"]["checks"], ensure_ascii=False))
        self.assertEqual(c.tool("scan_text", id=r["id"])["text"], "== 第 1 页 ==\n第3条[?]\n第4条\n\n== 第 2 页 ==\n第5条\n\n== 第 3 页 ==\n3.134.58[?]")

    def test_a_page_with_a_red_stamp_says_what_may_be_missing(self):
        from PIL import Image, ImageDraw
        path = self.scan([[4]], "盖章.png")
        with Image.open(path) as image:
            image = image.convert("RGB")
        w, h = image.size
        ImageDraw.Draw(image).ellipse((w * .6, h - w * .25, w * .8, h - w * .05), outline=(220, 40, 40), width=4)
        image.save(path)
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(path))["id"])
        got = check(r, "nothing_under_a_red_stamp")
        self.assertEqual((r["state"], got["status"]), ("done", "failed"), r)
        self.assertIn("第 1 页上有印章", got["reason"])
        self.assertIn("stamps on pages 1", r["hint"])

    def test_many_pdfs_handed_in_at_once(self):
        """PDFium 不许几个线程同时用。修前，四个一起交来，服务有时整个倒下。"""
        paths = [str(self.scan(BOOK, "一起 %d.pdf" % i)) for i in range(6)]
        c = self.client()
        keys = [c.send("tools/call", {"name": "scan_read", "arguments": {"path": p}}) for p in paths * 3]
        end = time.monotonic() + 60
        while not all(k in c.answers for k in keys) and time.monotonic() < end:
            time.sleep(.05)
            self.assertIsNone(c.process.poll(), "the server is still there")
        self.assertTrue(all(json.loads(c.answers[k]["result"]["content"][0]["text"])["ok"] for k in keys))

    def test_one_damaged_page_among_good_ones(self):
        from PIL import Image
        path = self.scan(BOOK, "传真.tif")
        with Image.open(path) as image:
            image.seek(1)
            at, size = image.tag_v2[273][0], image.tag_v2[279][0]
        data = bytearray(path.read_bytes())
        data[at:at + size] = b"\xff" * size
        path.write_bytes(data)
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(path))["id"])
        got = check(r, "every_page_read")
        self.assertEqual((r["state"], got["status"], got["reason"], check(r, "text_found")["status"], r["result"]["pages"]), ("done", "failed", "第 2 页坏了，没有读出来。", "passed", 3), r)
        text = c.tool("scan_text", id=r["id"])["text"]
        self.assertIn("== 第 2 页 ==\n（这一页没有读出来：", text)
        self.assertIn(told(BOOK, [3]), text)
        r = c.finish(c.tool("scan_read", path=str(path), pages="2")["id"])
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.damaged"), r)

    def test_refusals_leave_no_job(self):
        (self.base / "x.docx").write_text("no picture")
        (self.base / "empty.pdf").write_bytes(b"")
        (self.base / "broken.pdf").write_bytes(b"%PDF-1.4\nrubbish")
        (self.base / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\nrubbish")
        (self.base / "phone.jpg").write_bytes(b"\x00\x00\x00\x18ftypheic" + bytes(20))
        c, good = self.client(), str(self.scan(BOOK))
        for args, code in (({"path": "https://example.com/a.pdf"}, "scan.path"), ({"path": "a.pdf"}, "scan.path"), ({"path": "\\\\server\\share\\a.pdf"}, "scan.path"), ({"path": str(self.base / "no.pdf")}, "scan.not_found"),
                           ({"path": str(self.base)}, "scan.not_found"), ({"path": str(self.base / "x.docx")}, "scan.format"), ({"path": str(self.base / "phone.jpg")}, "scan.format"), ({"path": str(self.base / "empty.pdf")}, "scan.empty"),
                           ({"path": str(self.base / "broken.pdf")}, "scan.damaged"), ({"path": str(self.base / "broken.png")}, "scan.damaged"), ({}, "scan.path"),
                           ({"path": good, "pages": "4"}, "scan.pages"), ({"path": good, "pages": "2-9"}, "scan.pages"), ({"path": good, "pages": "0"}, "scan.pages"), ({"path": good, "pages": "3-1"}, "scan.pages"),
                           ({"path": good, "pages": "one"}, "scan.pages"), ({"path": good, "pages": 2}, "scan.refused"), ({"path": good, "idempotencyKey": "short"}, "scan.refused"), ({"path": good, "quality": "best"}, "scan.refused"), ({"path": good, "language": "fr"}, "scan.refused"), ({"path": good, "tableDraft": "yes"}, "scan.refused"), ({"path": good, "tableDraft": True, "temporary": True}, "scan.refused")):
            with self.subTest(args):
                r = c.tool("scan_read", **args)
                self.assertEqual((r["ok"], r["code"], r["executed"]), (False, code, False), r)
        self.assertIn("只有 3 页", c.tool("scan_read", path=good, pages="4")["error"])
        self.assertEqual(list((self.studio / "jobs").iterdir()) if (self.studio / "jobs").exists() else [], [])
        for tool in ("scan_status", "scan_cancel", "scan_text"):
            self.assertEqual(c.tool(tool, id="../../x")["code"], "scan.unknown_job")
        for tool, args in (("scan_status", {"waitSeconds": -1}), ("scan_text", {"fromPage": "1"}), ("scan_text", {"next": True})):
            self.assertEqual(c.tool(tool, id="0" * 32, **args)["code"], "scan.refused", args)
        self.assertIn("error", c.request("tools/call", {"name": "nope", "arguments": {}}))
        self.assertIn("error", c.request("resources/list", {}))

    def test_the_server_starts_without_the_heavy_libraries(self):
        code = "import sys, ruyi_scan_text.server; sys.exit(any(m in sys.modules for m in ('numpy', 'PIL', 'pypdfium2', 'onnxruntime')))"
        self.assertEqual(subprocess.run([sys.executable, "-B", "-c", code], env=self.env).returncode, 0)

    def test_protocol_output_is_clean(self):
        c = self.client()
        c.process.stdin.write(b"not json\n" + b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        names = [t["name"] for t in c.request("tools/list", {})["result"]["tools"]]
        self.assertEqual(names, ["scan_read", "scan_status", "scan_cancel", "scan_text"])
        self.assertEqual(c.hello["result"]["protocolVersion"], "2025-06-18")
        c.finish(c.tool("scan_read", path=str(self.scan(BOOK)))["id"])
        self.assertTrue(all(json.loads(x)["jsonrpc"] == "2.0" for x in c.raw))

    def test_long_text_comes_in_pieces(self):
        book = [[i + 1, i + 2, i + 3] for i in range(10)]
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(self.scan(book)))["id"])
        whole = told(book).split("\n")
        with patch("ruyi_scan_text.server.READ_LIMIT", 60):
            from ruyi_scan_text.server import Service
            service, at, seen, pieces = Service(Studio(self.studio)), 0, [], 0
            while True:
                piece = service.read({"id": r["id"], "next": at})
                self.assertLessEqual(len(piece["text"]), 60)
                seen.append(piece["text"])
                pieces += 1
                if "next" not in piece:
                    break
                self.assertEqual(piece["left"], len(whole) + 1 - piece["next"])
                at = piece["next"]
            self.assertGreater(pieces, 3)
            self.assertEqual([x for x in "\n".join(seen).split("\n") if x], [x for x in whole if x])
            part = service.read({"id": r["id"], "fromPage": 8})
            self.assertEqual(part["text"].split("\n")[:2], ["== 第 8 页 ==", "第8条"], "a piece from the middle")
            self.assertEqual(service.read({"id": r["id"], "next": part["next"]})["text"].split("\n")[0],
                             service.read({"id": r["id"], "fromPage": 8, "next": part["next"]})["text"].split("\n")[0])


class Begun(Case):
    """共用：开一个长作业，做到一半。"""

    def outcome(self, jid):
        return {p.name: p.read_bytes() for p in (self.studio / "jobs" / jid / "text").iterdir()}

    def begun(self, c, path, lines=3, **more):
        jid = c.tool("scan_read", path=str(path), **more)["id"]
        log = self.studio / "jobs" / jid / "log.jsonl"
        end = time.monotonic() + 60
        while (not log.exists() or log.read_bytes().count(b"\n") < lines) and time.monotonic() < end:
            time.sleep(.02)
        return jid, log

    def in_this_process(self, path, opener=None):
        """工人在这个进程里跑，页面的来源换成 opener。"""
        from ruyi_scan_text import work
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": str(path), "pages": ""}, "")
        with patch.dict(os.environ, {"RUYI_SCAN_TEXT_EYES": "tests.fake_eyes:Eyes"}), patch.object(work, "open_pages", opener or work.open_pages):
            work.Worker(studio).run()
        return studio, jid


class Interrupted(Begun):
    def test_killed_again_and_again_the_result_is_the_same(self):
        path = str(self.scan(LONG))
        c = self.client()
        whole = self.outcome(c.finish(c.tool("scan_read", path=path)["id"])["id"])
        self.assertEqual(len(json.loads(whole["text.json"])["pages"]), 24)
        c.kill()
        jid, log = keyed("aa" * 16), self.studio / "jobs" / keyed("aa" * 16) / "log.jsonl"
        lines = kills = 0
        while True:
            c = self.client(FAKE_PAGE_SEC="0.05")
            c.tool("scan_read", path=path, idempotencyKey="aa" * 16)
            end = time.monotonic() + 30
            while time.monotonic() < end:
                try:
                    now = log.read_bytes().count(b"\n")
                except OSError:
                    now = 0
                if (self.studio / "jobs" / jid / "end.json").exists() or now >= lines + 4:
                    break
                time.sleep(.01)
            if (self.studio / "jobs" / jid / "end.json").exists():
                break
            try:
                before = log.read_bytes()
            except FileNotFoundError:   # 就在刚才做完了，或者还没开始写
                c.kill()
                continue
            c.kill()   # 服务没了，工人也要跟着停
            time.sleep(.3)
            if (self.studio / "jobs" / jid / "end.json").exists():
                break
            data = log.read_bytes()
            self.assertTrue(data.startswith(before))
            time.sleep(.3)
            self.assertEqual(log.read_bytes(), data, "nobody goes on working in the background")
            log.write_bytes(data + b'{"read": [{"pa')   # 写到一半断电
            lines, kills = data.count(b"\n"), kills + 1
        self.assertGreater(kills, 3)
        r = self.client().finish(jid)
        self.assertEqual(r["state"], "done")
        self.assertEqual(self.outcome(jid), whole)

    def test_killed_while_the_files_are_written(self):
        path = str(self.scan(BOOK))
        c = self.client()
        r = c.finish(c.tool("scan_read", path=path, idempotencyKey="cc" * 16)["id"])
        whole, folder = self.outcome(r["id"]), self.studio / "jobs" / r["id"]
        rows = json.loads(whole["text.json"])["pages"]
        for left in ("text.tmp", "text"):   # 成品写了一半；成品放好了但结局还没写
            (folder / "end.json").unlink()
            shutil.rmtree(folder / "text.tmp", ignore_errors=True)
            if left == "text.tmp":
                os.rename(folder / "text", folder / "text.tmp")
                (folder / "text.tmp" / "text.json").write_bytes(b"half")
            sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            info = os.stat(path)
            (folder / "log.jsonl").write_text("".join(json.dumps(x) + "\n" for x in [{"sha256": sha, "bytes": info.st_size, "mtimeNs": info.st_mtime_ns, "by": "0.1.0"},
                                                                                     *({"read": [row], "until": i + 1} for i, row in enumerate(rows))]), encoding="utf-8")
            self.assertEqual(c.finish(r["id"])["state"], "done")
            self.assertEqual(self.outcome(r["id"]), whole)
            self.assertFalse((folder / "text.tmp").exists())
            self.assertFalse((folder / "log.jsonl").exists())

    def test_killed_when_everything_is_written_but_the_last_note(self):
        """这时候原件就算不在了，也要把做好的交出去。"""
        path = self.scan(BOOK)
        c = self.client()
        r = c.finish(c.tool("scan_read", path=str(path))["id"])
        whole, folder = self.outcome(r["id"]), self.studio / "jobs" / r["id"]
        end = json.loads((folder / "end.json").read_text(encoding="utf-8"))
        path.unlink()
        for place in ("text", "text.tmp"):
            with self.subTest(place):
                (folder / "end.json").unlink()
                (folder / "log.jsonl").write_text(json.dumps({"sha256": "x"}) + "\n" + json.dumps({"end": end}) + "\n", encoding="utf-8")
                if place == "text.tmp":
                    os.rename(folder / "text", folder / "text.tmp")
                self.assertEqual(c.finish(r["id"])["rlink"], r["rlink"])
                self.assertEqual((self.outcome(r["id"]), sorted(p.name for p in folder.iterdir())), (whole, ["end.json", "job.json", "text"]))

    def test_the_file_is_moved_away_on_the_way(self):
        c, path = self.client(FAKE_PAGE_SEC="0.1"), self.scan(LONG)
        jid, _log = self.begun(c, path)
        os.rename(path, self.base / "整理好了.pdf")
        r = c.finish(jid)
        self.assertEqual((r["state"], r["result"]["pages"]), ("done", 24), r)
        jid, _log = self.begun(c, self.base / "整理好了.pdf")
        os.rename(self.base / "整理好了.pdf", self.base / "旧的.pdf")
        self.scan(BOOK, "整理好了.pdf")   # 原来的名字下换成了另一个文件
        r = c.finish(jid)
        self.assertEqual((r["state"], r["result"]["pages"], r["rlink"]["sources"][0]["bytes"]), ("done", 24, (self.base / "旧的.pdf").stat().st_size), r)

    def test_the_file_changes_on_the_way(self):
        path = self.scan(LONG)
        c = self.client(FAKE_PAGE_SEC="0.2")
        jid, log = self.begun(c, path)
        c.kill()
        time.sleep(.5)
        os.utime(path, (1, 1))   # 只是时间变了，内容一样：接着做
        c = self.client()
        self.assertEqual(c.finish(jid)["state"], "done")
        (self.studio / "jobs" / jid / "end.json").unlink()
        log.write_text(json.dumps({"sha256": "0" * 64, "bytes": 1, "mtimeNs": 1}) + "\n")
        r = c.finish(jid)
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.source_changed"))

    def test_a_file_replaced_while_the_job_was_paused(self):
        path = self.scan(LONG)
        c = self.client(FAKE_PAGE_SEC="0.2")
        jid, log = self.begun(c, path)
        c.kill()
        time.sleep(.5)
        self.scan(list(reversed(LONG)), path.name)
        c = self.client()
        r = c.finish(jid)
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.source_changed"), r)
        self.assertNotIn("先留着", r["error"], "nothing can go on from the pages of the old file")
        self.assertFalse(log.exists(), "so they do not stay")
        other = c.finish(c.tool("scan_read", path=str(path))["id"])
        self.assertEqual(c.tool("scan_text", id=other["id"])["text"], told(list(reversed(LONG))), "pages of the old file are not taken over")
        self.assertIn("没有需要停止的", c.tool("scan_cancel", id=jid)["note"])

    def test_the_disk_is_pulled_out_while_a_page_is_read(self):
        from ruyi_scan_text import work
        path, real = self.scan(LONG), work.open_pages

        def unplugged(source):
            book = real(source)
            page = book.page

            def later(number):
                if number == 9:
                    path.unlink()
                    raise FileProblem("damaged", "x")
                return page(number)
            book.page = later
            return book
        studio, jid = self.in_this_process(path, unplugged)
        end = studio.end(jid)
        self.assertEqual((end["state"], end["code"], end.get("kept")), ("failed", "not_found", 8), end)

    def test_a_worker_that_falls_down_but_gets_on_is_started_again(self):
        c = self.client(RUYI_SCAN_TEXT_EYES="tests.fake_eyes:Tired")
        r = c.finish(c.tool("scan_read", path=str(self.scan(LONG)))["id"], timeout=90)
        self.assertEqual((r["state"], r["result"]["pages"]), ("done", 24), r)
        self.assertEqual(c.tool("scan_text", id=r["id"])["text"], told(LONG))

    def test_a_failed_job_keeps_its_text_until_it_is_continued_or_cancelled(self):
        path = self.scan(LONG, "张三 离职协议.pdf")
        c = self.client(FAKE_PAGE_SEC="0.1")
        whole = self.outcome(c.finish(c.tool("scan_read", path=str(path))["id"])["id"])
        for wish in ("again", "cancel"):
            with self.subTest(wish):
                jid, log = self.begun(c, path, 6)
                c.kill()
                time.sleep(.5)
                moved = self.base / "别处.pdf"
                os.rename(path, moved)
                c = self.client(FAKE_PAGE_SEC="0.1")
                r = c.finish(jid)
                seen = read_log(log)["rows"]
                self.assertEqual((r["state"], r["code"]), ("failed", "scan.not_found"))
                self.assertIn("已经读好的 %d 页" % len(seen), r["error"])
                self.assertNotIn("张三", (log.parent / "end.json").read_text(encoding="utf-8"), "the workbench stores this message")
                if wish == "again":
                    began = time.monotonic()
                    jid2 = c.tool("scan_read", path=str(moved))["id"]
                    self.assertEqual(c.finish(jid2)["state"], "done")
                    self.assertLess(time.monotonic() - began, 30)
                    self.assertEqual(self.outcome(jid2), whole)
                else:
                    self.assertIn("删掉", c.tool("scan_cancel", id=jid)["note"])
                self.assertFalse(log.exists())
                os.rename(moved, path)

    def test_taking_over_is_cut_off_by_a_kill(self):
        """接手的那一行写好了、旧的还没删就断了电：做完以后两边都不留半截文字，也不会重复。"""
        path = self.scan(LONG)
        studio = Studio(self.studio)
        head = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "by": "0.1.0", "bytes": 1, "mtimeNs": 1}
        rows = [{"page": 1, "size": [400, 200], "turned": 0, "tilt": 0.0, "hasText": False, "lines": []}]
        olds = []
        for pages in ("", "", "1-2"):
            old, _new = studio.accept({"path": "x", "pages": pages}, "")
            (studio.folder(old) / "log.jsonl").write_text(json.dumps(head) + "\n" + json.dumps({"read": rows, "until": 1}) + "\n", encoding="utf-8")
            studio.finish(old, {"state": "failed", "code": "disk", "error": "x"})
            olds.append(old)
        self.assertIn("1 页先留着", self.client().tool("scan_status", id=olds[1])["error"])
        jid, _new = studio.accept({"path": str(path), "pages": ""}, "")
        info = path.stat()
        (studio.folder(jid) / "log.jsonl").write_text(json.dumps({**head, "bytes": info.st_size, "mtimeNs": info.st_mtime_ns, "read": rows, "until": 1}) + "\n", encoding="utf-8")
        r = self.client().finish(jid)
        self.assertEqual((r["state"], r["result"]["pages"], [p.parent.name for p in self.studio.rglob("log.jsonl")]), ("done", 24, [olds[2]]), "other chosen pages are another job")
        self.assertNotIn("先留着", self.client().tool("scan_status", id=olds[1])["error"])

    def test_another_server_goes_on_when_the_first_one_dies(self):
        a, b = self.client(FAKE_PAGE_SEC="0.1"), self.client(FAKE_PAGE_SEC="0.1")
        jid, log = self.begun(a, self.scan(LONG))
        self.assertEqual(b.tool("scan_status", id=jid)["state"], "running")
        a.kill()   # b 只问过那一次，之后没有人再问
        end = time.monotonic() + 60
        while not (log.parent / "end.json").exists():
            self.assertLess(time.monotonic(), end, "nobody goes on with it")
            time.sleep(.05)
        self.assertEqual(b.tool("scan_status", id=jid)["result"]["pages"], 24)

    def test_a_job_that_comes_while_the_worker_is_leaving_is_not_forgotten(self):
        c = self.client()
        for i in range(6):
            jid = c.tool("scan_read", path=str(self.scan([[i + 1]], "%d.png" % i)))["id"]
            end = time.monotonic() + 30
            while not (self.studio / "jobs" / jid / "end.json").exists():   # 只看磁盘，不问状态：问了就会叫醒它
                self.assertLess(time.monotonic(), end, "nobody works on job %d" % i)
                time.sleep(.01)

    def test_no_worker_is_started_for_nothing(self):
        from ruyi_scan_text import server
        studio = Studio(self.studio)
        studio.accept({"path": str(self.scan(BOOK)), "pages": ""}, "")
        with only_one(studio.lock) as mine, patch.object(server.subprocess, "Popen") as started:
            self.assertTrue(mine)
            for _ in range(5):
                server.Service(studio).wake()
        started.assert_not_called()

    def test_a_worker_that_keeps_crashing_ends_the_job(self):
        c = self.client(RUYI_SCAN_TEXT_EYES="tests.fake_eyes:Crash")
        r = c.finish(c.tool("scan_read", path=str(self.scan(BOOK)))["id"], timeout=60)
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.worker"))
        self.assertIn("体检", r["error"])

    def test_one_bad_job_does_not_stop_the_next(self):
        c = self.client(FAKE_PAGE_SEC="0.2")
        first = c.tool("scan_read", path=str(self.scan(LONG)))["id"]
        gone = self.scan(BOOK, "gone.pdf")
        lost = c.tool("scan_read", path=str(gone))["id"]
        gone.unlink()
        last = c.tool("scan_read", path=str(self.scan(BOOK, "last.pdf")))["id"]
        c.tool("scan_cancel", id=first)
        self.assertEqual(c.finish(lost)["code"], "scan.not_found")
        self.assertEqual(c.finish(last)["state"], "done")


class Cancel(Begun):
    def test_cancel(self):
        for mode in ("", "soft", "hard"):
            with self.subTest(mode or "between pages"):
                c = self.client(FAKE_PAGE_SEC="0.3", FAKE_STUCK=mode)
                jid = c.tool("scan_read", path=str(self.scan(LONG)))["id"]
                end = time.monotonic() + 30
                while not (self.studio / "jobs" / jid / "log.jsonl").exists() and time.monotonic() < end:
                    time.sleep(.02)
                time.sleep(.8)
                began = time.monotonic()
                r = c.tool("scan_cancel", id=jid)
                self.assertLess(time.monotonic() - began, 5)
                self.assertEqual(r["state"], "cancelled")
                self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / jid).iterdir()), ["cancel", "end.json", "job.json"], "no half text stays")
                self.assertEqual(c.tool("scan_status", id=jid)["state"], "cancelled")
                self.assertEqual(c.tool("scan_text", id=jid)["state"], "cancelled")
                c.kill()

    def test_cancelling_a_waiting_job_does_not_disturb_the_running_one(self):
        c = self.client(FAKE_PAGE_SEC="0.1")
        first = c.tool("scan_read", path=str(self.scan(LONG)))["id"]
        waiting = [c.tool("scan_read", path=str(self.scan(BOOK, "%d.pdf" % i)))["id"] for i in range(2)]
        self.assertEqual(c.tool("scan_text", id=waiting[0])["code"], "scan.not_ready")
        log = self.studio / "jobs" / first / "log.jsonl"
        end = time.monotonic() + 30
        while (not log.exists() or log.read_bytes().count(b"\n") < 2) and time.monotonic() < end:
            time.sleep(.02)
        began = time.monotonic()
        self.assertEqual(c.tool("scan_cancel", id=waiting[0])["state"], "cancelled")
        self.assertLess(time.monotonic() - began, 1.5)
        self.assertEqual(c.finish(first)["result"]["pages"], 24)
        self.assertEqual(c.finish(waiting[1])["state"], "done")
        self.assertEqual(c.tool("scan_status", id=waiting[0])["state"], "cancelled")

    def test_two_programs_share_one_worker(self):
        """两个引擎各起一个服务：作业排队，谁都能停，不会同时做两份。"""
        a, b = self.client(FAKE_PAGE_SEC="0.1"), self.client(FAKE_PAGE_SEC="0.1")
        first = a.tool("scan_read", path=str(self.scan(LONG)))["id"]
        time.sleep(.3)
        second = b.tool("scan_read", path=str(self.scan(BOOK, "二.pdf")))
        self.assertEqual((second["state"], second["queue"]["ahead"]), ("queued", 1))
        began = time.monotonic()
        self.assertEqual(b.tool("scan_cancel", id=first)["state"], "cancelled")
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(b.finish(second["id"])["state"], "done")

    def test_cancel_does_not_wait_behind_others(self):
        c = self.client(FAKE_PAGE_SEC="0.3")
        jid, _log = self.begun(c, self.scan(LONG))
        for _ in range(12):
            c.send("tools/call", {"name": "scan_status", "arguments": {"id": jid, "waitSeconds": 20}})
        began = time.monotonic()
        self.assertEqual(c.tool("scan_cancel", id=jid)["state"], "cancelled")
        self.assertLess(time.monotonic() - began, 5)

    @windows_only
    def test_text_that_cannot_be_deleted_yet(self):
        """停止的时候文字正被别的程序占着：没删掉就不说停止了，放开以后自己删掉。"""
        c = self.client(FAKE_PAGE_SEC="0.2")
        jid, log = self.begun(c, self.scan(LONG))
        with held(log, 3):
            self.assertEqual(c.tool("scan_cancel", id=jid)["state"], "cancelling")
            other = c.tool("scan_read", path=str(self.scan(BOOK, "b.pdf")))["id"]
            self.assertEqual(c.finish(other)["state"], "done", "others do not wait for it")
            self.assertEqual(c.tool("scan_status", id=jid)["state"], "cancelling")
        self.assertEqual(c.finish(jid)["state"], "cancelled")
        self.assertFalse(log.exists())

    def test_the_new_ending_is_grabbed_at_once(self):
        """停下了，刚写好的结局马上被别的程序占住：答案不能反过来说什么都没删，排在后面的作业也要接着做。"""
        from ruyi_scan_text.server import Service

        def grabbed(real):
            def end(jid):
                if real(jid) is not None:
                    raise Unreadable
            return end
        for case in ("running", "queued", "somebody else's worker"):
            with self.subTest(case):
                service = Service(Studio(self.base / case))
                ids = [service.studio.accept({"path": "x%d" % i, "pages": ""}, "")[0] for i in range(2)]
                ids = service.studio.waiting()
                jid = ids[case == "queued"]
                if case != "queued":
                    (service.studio.folder(jid) / "log.jsonl").write_text("{}\n", encoding="utf-8")
                with patch.object(service.studio, "end", grabbed(service.studio.end)), patch.object(service, "wake") as wake:
                    if case.startswith("somebody"):
                        with only_one(service.studio.lock) as mine:
                            self.assertTrue(mine)
                            (service.studio.folder(jid) / "end.json").write_text('{"state": "cancelled"}', encoding="utf-8")
                            real, asked = service.studio.end, []

                            def later(which):   # 头一次看时还没有结局
                                asked.append(which)
                                return None if len(asked) == 1 else real(which)
                            with patch.object(service.studio, "end", later):
                                r = service.cancel({"id": jid})
                    else:
                        r = service.cancel({"id": jid})
                        self.assertFalse((service.studio.folder(jid) / "log.jsonl").exists())
                    wake.assert_called()
                self.assertEqual((r["ok"], r["state"]), (True, "cancelling" if case.startswith("somebody") else "cancelled"))
                self.assertEqual(service.studio.waiting(), [i for i in ids if i != jid])


class Ended(Begun):
    """停止一个已经结束的作业，和别的程序占着文件的时候。"""

    def finished(self, c, **more):
        jid = c.finish(c.tool("scan_read", path=str(self.scan(BOOK)), **more)["id"])["id"]
        folder = self.studio / "jobs" / jid
        return jid, folder, self.outcome(jid)

    def assertKept(self, folder, before):
        self.assertEqual({p.name: p.read_bytes() for p in (folder / "text").iterdir()}, before, "a finished result is never touched")
        self.assertEqual(json.loads((folder / "end.json").read_text(encoding="utf-8"))["state"], "done")

    @windows_only
    def test_cancel_while_the_end_of_a_finished_job_cannot_be_read(self):
        """读不出结局不等于没有结局：不许停止，不许删，说清楚；放开以后一切照旧。"""
        c = self.client()
        jid, folder, before = self.finished(c, idempotencyKey="ab" * 16)
        with held(folder / "end.json"):
            for tool in ("scan_cancel", "scan_status", "scan_text"):
                r = c.tool(tool, id=jid)
                self.assertEqual((r["ok"], r["code"], "state" in r), (False, "scan.busy", False), (tool, r))
            self.assertIn("什么都没有删", r["error"])
            with only_one(self.studio / "worker.lock") as mine:
                self.assertTrue(mine)
                self.assertFalse(Studio(self.studio).drop(jid), "it has ended, so there is nothing to drop")
            self.assertFalse(Studio(self.studio).withdraw(jid))
        self.assertKept(folder, before)
        for seconds in (.05, .5, 1.2):
            with self.subTest(seconds), held(folder / "end.json") as let_go:
                threading.Timer(seconds, let_go).start()
                r = c.tool("scan_cancel", id=jid)
                self.assertEqual((r["ok"], r["state"]), (True, "done"), r)
                self.assertIn("文字都留着", r["note"])
            self.assertKept(folder, before)
        with held(folder / "job.json"):
            for tool, args in (("scan_cancel", {"id": jid}), ("scan_read", {"path": str(self.base / "合同 一.pdf"), "idempotencyKey": "ab" * 16})):
                self.assertEqual(c.tool(tool, **args)["code"], "scan.busy", "neither an unknown job nor another request")
        self.assertKept(folder, before)
        self.assertEqual(c.tool("scan_status", id=jid)["state"], "done")

    @windows_only
    def test_a_finished_file_that_is_held_has_not_changed(self):
        c = self.client()
        jid, folder, before = self.finished(c)
        with held(folder / "text" / "text.txt"):
            self.assertEqual(c.tool("scan_status", id=jid)["code"], "scan.busy", "the workbench would take back the delivery otherwise")
        self.assertEqual(c.tool("scan_status", id=jid)["state"], "done")
        self.assertKept(folder, before)

    def test_a_damaged_end_is_not_a_missing_one(self):
        c = self.client()
        jid, folder, before = self.finished(c)
        whole = (folder / "end.json").read_bytes()
        for data in (b"", whole[:40], b"[]"):
            (folder / "end.json").write_bytes(data)
            self.assertEqual(c.tool("scan_cancel", id=jid)["code"], "scan.busy")
        (folder / "end.json").write_bytes(whole)
        self.assertKept(folder, before)

    def test_it_finishes_at_the_moment_it_is_stopped(self):
        """看的时候还没有结局，动手的时候有了；或者工人写完结局、还没删掉记录就被结束了。"""
        from ruyi_scan_text.server import Service
        c = self.client()
        jid, folder, before = self.finished(c)
        c.kill()
        time.sleep(.3)
        said = json.dumps({"sha256": "0" * 64, "read": [], "until": 0}) + "\n"
        for left in (False, True):
            for others in (False, True):
                with self.subTest(left=left, others=others):
                    service = Service(Studio(self.studio))
                    if others:
                        service.studio.accept({"path": str(self.base / "还在排队.pdf"), "pages": ""}, "")
                    if left:
                        (folder / "log.jsonl").write_text(said, encoding="utf-8")
                    real, asked = service.studio.end, []

                    def end(which):
                        asked.append(which)
                        return None if len(asked) == 1 else real(which)
                    with patch.object(service.studio, "end", end), patch.object(service, "wake"):
                        r = service.cancel({"id": jid})
                    self.assertGreater(len(asked), 1)
                    self.assertEqual((r["state"], (folder / "log.jsonl").exists()), ("done", False), r)
                    self.assertKept(folder, before)

    @windows_only
    def test_stopping_a_failed_job_has_three_answers(self):
        c, path = self.client(FAKE_PAGE_SEC="0.1"), self.scan(LONG)
        jid, log = self.begun(c, path, 6)
        c.kill()
        time.sleep(.5)
        path.unlink()
        c = self.client()
        self.assertEqual(c.finish(jid)["code"], "scan.not_found")
        with held(log, 3):
            r = c.tool("scan_cancel", id=jid)
            self.assertEqual((r["ok"], r["code"], "state" in r), (False, "scan.text_kept", False), r)
            self.assertIn("还没能删掉", r["error"])
            self.assertIn("先留着", c.tool("scan_status", id=jid)["error"])
        self.assertTrue(log.exists())
        r = c.tool("scan_cancel", id=jid)
        self.assertEqual((r["ok"], r["state"], log.exists()), (True, "failed", False))
        self.assertIn("已经删掉", r["note"])
        self.assertNotIn("先留着", r["error"], "one answer does not say both")
        self.assertIn("没有需要停止的", c.tool("scan_cancel", id=jid)["note"])

    def test_a_result_that_the_user_deleted_is_not_called_kept(self):
        c = self.client()
        jid, folder, _before = self.finished(c)
        (folder / "text" / "text.txt").unlink()
        r = c.tool("scan_cancel", id=jid)
        self.assertEqual((r["code"], "note" in r), ("scan.artifact_changed", False), r)

    @windows_only
    def test_a_backup_reads_the_text_of_a_paused_job(self):
        path = self.scan(LONG)
        for share in (0, 1):
            with self.subTest(share=share):
                c = self.client(FAKE_PAGE_SEC="0.05")
                jid, log = self.begun(c, path, 6)
                c.kill()
                time.sleep(.5)
                with held(log, share) as let_go:
                    threading.Timer(3, let_go).start()
                    r = self.client().finish(jid)
                self.assertEqual((r["state"], r.get("result", {}).get("pages")), ("done", 24), r)

    @windows_only
    def test_text_that_cannot_be_counted_is_kept(self):
        from ruyi_scan_text.server import Service
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": "x", "pages": ""}, "")
        log = studio.folder(jid) / "log.jsonl"
        log.write_text(json.dumps({"read": [{"page": 1}], "until": 1}) + "\n", encoding="utf-8")
        with held(log):
            studio.finish(jid, {"state": "failed", "code": "disk", "error": "x。"})
            self.assertIn("已经读好的部分先留着", Service(studio).status({"id": jid})["error"])
        self.assertTrue(log.exists())
        self.assertIn("已经读好的 1 页先留着", Service(studio).status({"id": jid})["error"], "it can be counted again")

    def test_nothing_of_a_failed_job_stays(self):
        """成品已经放到位、结局却记成了失败：不要了，就连那一份也删掉。"""
        c = self.client()
        jid, folder, _before = self.finished(c)
        (folder / "end.json").write_text(json.dumps({"state": "failed", "code": "worker", "error": "x"}), encoding="utf-8")
        self.assertIn("已经删掉", c.tool("scan_cancel", id=jid)["note"])
        self.assertFalse((folder / "text").exists())

    @windows_only
    def test_another_program_holds_the_progress_file(self):
        c = self.client(FAKE_PAGE_SEC="0.15")
        jid, log = self.begun(c, self.scan(LONG))
        with held(log.with_name("progress.json"), 1):
            self.assertEqual(c.finish(jid)["state"], "done")

    @windows_only
    def test_a_scanner_looks_at_the_finished_files(self):
        from ruyi_scan_text import work
        real, handles = work.rename, []

        def slow(old, new):
            handles.append(open(old / "text.txt", "rb"))
            threading.Timer(1, handles[0].close).start()
            real(old, new)
        with patch.object(work, "rename", slow):
            studio, jid = self.in_this_process(self.scan(BOOK))
        self.assertEqual((len(handles), studio.end(jid)["state"]), (1, "done"))

    @windows_only
    def test_somebody_elses_locked_text_does_not_fail_a_new_job(self):
        path = self.scan(BOOK)
        studio = Studio(self.studio)
        old, _new = studio.accept({"path": "x", "pages": ""}, "")
        log = studio.folder(old) / "log.jsonl"
        log.write_text(json.dumps({"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "by": "0.1.0"}) + "\n" + json.dumps({"read": [{"page": 1, "lines": []}], "until": 1}) + "\n", encoding="utf-8")
        studio.finish(old, {"state": "failed", "code": "disk", "error": "x"})
        c = self.client()
        for name in ("log.jsonl", "end.json"):
            with self.subTest(name), held(studio.folder(old) / name):
                r = c.finish(c.tool("scan_read", path=str(path))["id"])
                self.assertEqual((r["state"], r.get("result", {}).get("lines")), ("done", 6), r)

    def test_a_known_key_needs_no_file(self):
        path, c = self.scan(BOOK), self.client()
        r = c.finish(c.tool("scan_read", path=str(path), idempotencyKey="ee" * 16)["id"])
        path.unlink()
        self.assertEqual(c.tool("scan_read", path=str(path), idempotencyKey="ee" * 16)["rlink"], r["rlink"])
        self.assertEqual(c.tool("scan_read", path=str(self.base / "x.pdf"), idempotencyKey="ee" * 16)["code"], "scan.refused")


class Several(Begun):
    """一次交来好几份：一个编号，一份成品，一份没做成不耽误别的。"""

    def hand_in(self, c, paths, **more):
        return c.tool("scan_read", paths=[str(p) for p in paths], **more)

    def test_good_and_bad_files_together(self):
        broken = self.base / "坏的 五.pdf"
        broken.write_bytes(b"%PDF-1.7 nothing in here")
        paths = [self.scan(BOOK), self.scan([[4, 5]], "照片 二.png"), self.base / "没有 三.pdf", self.scan([[6], [7, 8]], "合同 四.pdf"), broken]
        c = self.client()
        r = c.finish(self.hand_in(c, paths, idempotencyKey="0e" * 16)["id"])
        self.assertEqual((r["state"], r["id"], r["result"]["pages"]), ("done", keyed("0e" * 16), 6), r)
        self.assertEqual([(d["file"], d["name"], d["state"], d.get("pages")) for d in r["documents"]],
                         [(1, "合同 一.pdf", "done", 3), (2, "照片 二.png", "done", 1), (3, "没有 三.pdf", "failed", None), (4, "合同 四.pdf", "done", 2), (5, "坏的 五.pdf", "failed", None)])
        self.assertIn("找不到", r["documents"][2]["error"])
        self.assertIn("Files 3, 5 could not be read", r["hint"])
        link, checks = r["rlink"], {k["name"]: k for k in r["rlink"]["checks"]}
        self.assertEqual([s["sha256"] for s in link["sources"]], [hashlib.sha256(paths[i].read_bytes()).hexdigest() for i in (0, 1, 3)])
        self.assertEqual([a["path"] for a in link["artifacts"]], ["jobs/%s/text/text.txt" % r["id"], "jobs/%s/text/text.json" % r["id"]])
        self.assertEqual((checks["every_file_read"]["status"], checks["every_file_read"]["reason"]), ("failed", "第 3、5 份没有读出来，其余的都读了。"))
        for word in ("合同", "照片", "条"):
            self.assertNotIn(word, json.dumps(link, ensure_ascii=False), "the receipt holds neither names nor text")
        self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / r["id"]).iterdir()), ["end.json", "job.json", "text"])
        whole = "\n\n".join(["==== 第 1 份：合同 一.pdf ====", told(BOOK), "==== 第 2 份：照片 二.png ====", told([[4, 5]]), "==== 第 3 份：没有 三.pdf ====\n（这一份没有读出来：%s）" % r["documents"][2]["error"],
                              "==== 第 4 份：合同 四.pdf ====", told([[6], [7, 8]]), "==== 第 5 份：坏的 五.pdf ====\n（这一份没有读出来：%s）" % r["documents"][4]["error"]])
        flat = lambda text: "\n".join(line for line in text.split("\n") if line)  # noqa: E731
        self.assertEqual(flat(c.tool("scan_text", id=r["id"])["text"]), flat(whole))
        self.assertEqual(flat(c.tool("scan_text", id=r["id"], file=4, fromPage=2)["text"]), flat("==== 第 4 份：合同 四.pdf ====\n" + told([[6], [7, 8]], [2])))
        for more, said in (({"fromPage": 1}, "用 file 说明"), ({"file": 6}, "一共只有 5 份"), ({"file": 3, "fromPage": 1}, "没有读出来"), ({"file": 4, "fromPage": 3}, "读过的是第 1 到第 2 页")):
            answer = c.tool("scan_text", id=r["id"], **more)
            self.assertFalse(answer["ok"])
            self.assertIn(said, answer["error"])
        again = self.hand_in(c, paths, idempotencyKey="0e" * 16)
        self.assertEqual((again["state"], again["rlink"]), ("done", link))
        self.assertEqual(self.hand_in(c, paths[:2], idempotencyKey="0e" * 16)["code"], "scan.refused")

    def test_long_text_of_several_files_comes_in_pieces(self):
        from ruyi_scan_text import server
        paths = [self.scan([[n + 1, n + 2]] * 3, "%d.pdf" % n) for n in range(4)]
        c = self.client()
        jid = c.finish(self.hand_in(c, paths)["id"])["id"]
        service = server.Service(Studio(self.studio))
        whole = service.read({"id": jid})["text"]
        with patch.object(server, "READ_LIMIT", 60):
            pieces, at = [], 0
            while at is not None:
                r = service.read({"id": jid, "next": at})
                pieces.append(r["text"])
                at = r.get("next")
        self.assertGreater(len(pieces), 5)
        self.assertEqual([x for p in pieces for x in p.split("\n") if x], [x for x in whole.split("\n") if x])

    def test_what_is_refused(self):
        c, one, two = self.client(), self.scan(BOOK), self.scan([[1]] * 160, "a.pdf")
        three = self.scan([[2]] * 160, "b.pdf")
        for args, said in (({"paths": [one, two], "pages": "1"}, "只能和一个文件一起用"), ({"paths": [self.base / ("%d.png" % n) for n in range(51)]}, "一次最多 50 个文件，这次有 51 个"),
                           ({"paths": [one, two, three]}, "一共有 323 页。请分几次交，例如先交前 2 份"), ({"paths": [two, self.base / "gone.pdf", three]}, "例如先交前 1 份"), ({"paths": [self.base / "gone.pdf", two, three]}, "例如先交前 2 份"),
                           ({"paths": []}, "没有给出文件"), ({"paths": ["b.pdf"]}, "完整路径"), ({"paths": [one, 7]}, "每一项都应是"), ({"paths": [one, " "]}, "每一项都应是")):
            r = c.tool("scan_read", **{k: [str(p) if isinstance(p, Path) else p for p in v] if isinstance(v, list) else v for k, v in args.items()})
            self.assertEqual((r["ok"], r["executed"]), (False, False), r)
            self.assertIn(said, r["error"])
        r = self.hand_in(c, [self.base / "x.pdf", self.base / "y.pdf"])
        self.assertEqual((r["ok"], r["code"], r["executed"], [d["state"] for d in r["documents"]]), (False, "scan.not_found", False, ["failed", "failed"]))
        self.assertEqual(list((self.studio / "jobs").glob("*")) if (self.studio / "jobs").exists() else [], [], "nothing was begun")

    def test_one_file_is_an_ordinary_job_however_it_is_written(self):
        path = self.scan(BOOK)
        c = self.client()
        a, b, d = (c.finish(c.tool("scan_read", **args)["id"]) for args in ({"path": str(path)}, {"paths": [str(path)], "pages": "1-3"}, {"paths": [str(path), str(path).upper()] if os.name == "nt" else [str(path)] * 2}))
        self.assertEqual(self.outcome(a["id"]), self.outcome(b["id"]))
        self.assertEqual(self.outcome(a["id"]), self.outcome(d["id"]), "the same file written twice is read once")
        self.assertNotIn("documents", d)

    def test_killed_again_and_again_the_result_is_the_same(self):
        paths = [self.scan(LONG[:6], "1.pdf"), self.scan(LONG[6:9], "2.pdf"), self.base / "3.pdf", self.scan(LONG[9:20], "4.pdf"), self.scan([[3]], "5.png")]
        c = self.client()
        whole = self.outcome(c.finish(self.hand_in(c, paths)["id"])["id"])
        c.kill()
        jid = keyed("ab" * 16)
        folder, kills, far = self.studio / "jobs" / jid, 0, 0
        while not (folder / "end.json").exists():
            c = self.client(FAKE_PAGE_SEC="0.12")
            r = self.hand_in(c, paths, idempotencyKey="ab" * 16)
            end = time.monotonic() + 30
            while not (folder / "end.json").exists() and time.monotonic() < end and r.get("page", 0) < far + 3:
                r = c.tool("scan_status", id=jid)
                time.sleep(.02)
            far, kills = max(far, r.get("page", 0)), kills + 1
            c.kill()
            time.sleep(.3)
        self.assertGreater(kills, 3)
        self.assertEqual(self.client().finish(jid)["state"], "done")
        self.assertEqual(self.outcome(jid), whole)

    def test_no_way_of_being_broken_stops_the_others(self):
        """TIFF 坏起来什么错都抛得出，修前整个调用都没了。"""
        good, tiff = self.scan(BOOK), self.scan([[1]], "好的.tif").read_bytes()
        broken = []
        for n, (at, value) in enumerate(((4, b"\xff\xff\xff\x7f"), (8, b"\x00\x00"), (12, b"\x07\x00\xff\xff"), (len(tiff) // 2, b"\0" * 60))):
            broken.append(self.base / ("坏的 %d.tif" % n))
            broken[-1].write_bytes(tiff[:at] + value + tiff[at + len(value):])
        c = self.client()
        r = c.finish(self.hand_in(c, [good, *broken, r"\\server\share\x.pdf", "b.pdf"])["id"])
        self.assertEqual((r["state"], r["documents"][0]["state"], r["documents"][5]["state"], r["documents"][6]["state"]), ("done", "done", "failed", "failed"), r)
        self.assertIn("不支持网址和网络共享", r["documents"][5]["error"])
        from ruyi_scan_text import server
        for error in (TypeError, KeyError, RuntimeError, ZeroDivisionError):
            service = server.Service(Studio(self.base / error.__name__))
            opened = server.open_pages

            def odd(source, error=error):
                if source.name and os.fstat(source.fileno()).st_size == broken[0].stat().st_size:
                    raise error("odd")
                return opened(source)
            with patch.object(server, "open_pages", odd), patch.object(service, "wake"), patch.object(service.studio, "accept", side_effect=lambda request, key, files: self.assertEqual([("pages" in f, f.get("code")) for f in files], [(True, None), (False, "damaged")]) or ("0" * 32, True)):
                self.assertEqual(service.recognise({"paths": [str(good), str(broken[0])]})["code"], "scan.unknown_job")

    def test_numbers_that_a_model_fills_in_without_need(self):
        c = self.client()
        for paths in ([self.scan(BOOK)], [self.scan(BOOK), self.scan([[4]], "b.png")]):
            jid = c.finish(self.hand_in(c, paths)["id"])["id"]
            whole = c.tool("scan_text", id=jid)["text"]
            self.assertEqual(c.tool("scan_text", id=jid, file=0, fromPage=0, toPage=0, next=0)["text"], whole)
            r = c.tool("scan_text", id=jid, next=999)
            self.assertEqual((r["ok"], "没有文字了" in r["error"]), (False, True))

    def several(self, paths, eyes, **patched):
        """在这个进程里做完一个好几份的作业。"""
        from ruyi_scan_text import work
        studio = Studio(self.studio)
        jid, _new = studio.accept({"paths": [str(p) for p in paths]}, "", files=[{"path": str(p), "pages": n} for p, n in paths.items()])
        with patch.object(work, "make", lambda: eyes), patch.multiple(work, **{"DPI": work.DPI, **patched}):
            work.Worker(studio).run()
        return studio, jid

    def test_a_failure_of_the_whole_job_keeps_what_was_read(self):
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        paths = {self.scan(BOOK): 3, self.scan(LONG[:4], "b.pdf"): 4}
        studio, plain = self.several(paths, fake_eyes.Eyes())
        want = self.outcome(plain)

        class Counting(fake_eyes.Eyes):
            seen = 0

            def page(self, image):
                Counting.seen += 1
                return super().page(image)
        from ruyi_scan_text import work

        def full(folder, docs):
            if "files" not in folder.parts:
                raise OSError(28, "No space left on device")
            return save(folder, docs)
        save = work.save
        studio, jid = self.several(paths, Counting(), save=full)
        r = Service(studio).status({"id": jid})
        self.assertEqual((r["state"], r["code"], Counting.seen), ("failed", "scan.disk", 7), r)
        self.assertIn("已经读好的 7 页先留着", r["error"])
        self.assertFalse((studio.folder(jid) / "text.tmp").exists())
        studio, again = self.several(paths, Counting())
        self.assertEqual((Counting.seen, self.outcome(again)), (7, want), "nothing is read twice")
        self.assertNotIn("先留着", Service(studio).status({"id": jid})["error"], "what was taken over is no longer offered")
        self.assertEqual(studio.texts(jid), [])
        self.several(paths, Counting(), save=full)
        last = max((p for p in studio.jobs.iterdir()), key=lambda p: (p / "job.json").stat().st_mtime).name
        self.assertTrue(studio.texts(last))
        Service(studio).cancel({"id": last})
        self.assertEqual(studio.texts(last), [], "stopping it deletes what was kept")

    def test_what_was_taken_over_is_neither_offered_nor_kept(self):
        """成品放不到位（杀毒软件占着），或者几份里先接走了一份：剩下多少说多少，用不上的文字不留。"""
        from ruyi_scan_text import work
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        a, b = self.scan(BOOK), self.scan(LONG[:4], "b.pdf")
        real, save = work.rename, work.save

        def held(old, new, patience=10):
            if "files" in Path(old).parts:
                return real(old, new, patience)
            raise PermissionError(13, "in use")

        def full(folder, docs):
            if "files" not in folder.parts:
                raise OSError(28, "No space left on device")
            return save(folder, docs)

        def alone(studio, path, **patched):
            jid, _new = studio.accept({"path": str(path), "pages": ""}, "")
            with patch.object(work, "make", fake_eyes.Eyes), patch.multiple(work, **{"DPI": work.DPI, **patched}):
                work.Worker(studio).run()
            return jid
        for several in (False, True):
            with self.subTest(several=several):
                studio, jid = self.several({a: 3, b: 4}, fake_eyes.Eyes(), rename=held) if several else (Studio(self.base / "one"), None)
                jid = jid or alone(studio, a, rename=held)
                self.assertIn("已经读好的 %d 页先留着" % (7 if several else 3), Service(studio).status({"id": jid})["error"])
                self.assertEqual([p.name for p in studio.texts(jid)], ["files" if several else "log.jsonl"], "a result that never got its name is of no use")
                alone(studio, a)
                if several:
                    self.assertIn("已经读好的 4 页先留着", Service(studio).status({"id": jid})["error"], "three of the seven are gone")
                    alone(studio, b)
                self.assertNotIn("先留着", json.dumps(Service(studio).status({"id": jid}), ensure_ascii=False))
                self.assertEqual(studio.texts(jid), [])

    def test_a_file_that_changed_among_others_keeps_nothing(self):
        from ruyi_scan_text import work
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        a, b = self.scan(BOOK), self.scan(LONG[:4], "b.pdf")
        read, save = work.Worker._read, work.save

        def changed(worker, jid, *more):
            end = read(worker, jid, *more)
            if jid.endswith("/2"):
                raise work.Changed
            return end

        def full(folder, docs):
            if "files" not in folder.parts:
                raise OSError(28, "No space left on device")
            return save(folder, docs)
        with patch.object(work.Worker, "_read", changed):
            studio, jid = self.several({a: 3, b: 4}, fake_eyes.Eyes(), save=full)
        r = Service(studio).status({"id": jid})
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.disk"), r)
        self.assertIn("已经读好的 3 页先留着", r["error"], "the four of the file that changed fit nothing any more")

    def test_a_file_that_was_half_read_can_be_continued_alone(self):
        from ruyi_scan_text.server import Service
        from . import fake_eyes

        class Short(fake_eyes.Eyes):
            seen, limit = 0, 6

            def page(self, image):
                Short.seen += 1
                if Short.seen == Short.limit:
                    raise MemoryError
                return super().page(image)
        paths = {self.scan(BOOK): 3, self.scan(LONG[:4], "b.pdf"): 4, self.scan([[7]], "c.png"): 1}
        studio, jid = self.several(paths, Short())
        r = Service(studio).status({"id": jid})
        self.assertEqual((r["state"], [d["state"] for d in r["documents"]]), ("done", ["done", "failed", "done"]))
        self.assertIn("已经读好的 2 页先留着", r["documents"][1]["error"])
        self.assertEqual(sorted(p.relative_to(studio.folder(jid)).as_posix() for p in (studio.folder(jid) / "files").rglob("log.jsonl")), ["files/2/log.jsonl"], "nothing else is kept")
        Short.seen, Short.limit = 0, 0
        alone, _new = studio.accept({"path": str(list(paths)[1]), "pages": ""}, "")
        from ruyi_scan_text import work
        with patch.object(work, "make", Short):
            work.Worker(studio).run()
        self.assertEqual((Short.seen, studio.end(alone)["pages"]), (2, 4), "only the two missing pages are read")
        self.assertNotIn("先留着", json.dumps(Service(studio).status({"id": jid}), ensure_ascii=False))
        self.assertFalse((studio.folder(jid) / "files").exists())

    def test_a_reader_that_falls_while_loading_blames_no_file(self):
        from ruyi_scan_text.server import Service
        service = Service(Studio(self.studio))
        folder = service.studio.folder("ab" * 16)
        (folder / "files" / "2").mkdir(parents=True)
        for stage, skipped in (("loading", False), ("opening", True)):
            (folder / "progress.json").write_text(json.dumps({"stage": stage, "file": 2}), encoding="utf-8")
            service._skip("ab" * 16)
            self.assertEqual((folder / "files" / "2" / "skip").exists(), skipped, stage)

    def test_a_file_that_brings_the_reader_down_does_not_stop_the_others(self):
        paths = [self.scan([[1], [2]], "a.pdf"), self.scan([[3], [17], [4]], "b.pdf"), self.scan([[5]], "c.pdf")]
        c = self.client(RUYI_SCAN_TEXT_EYES="tests.fake_eyes:Trap")
        r = c.finish(self.hand_in(c, paths)["id"], timeout=120)
        self.assertEqual((r["state"], [d["state"] for d in r["documents"]]), ("done", ["done", "failed", "done"]), r)
        self.assertIn("连着两次没有正常运行", r["documents"][1]["error"])

    def test_a_reader_that_cannot_start_ends_the_whole_job(self):
        c = self.client(RUYI_SCAN_TEXT_EYES="tests.fake_eyes:Crash")
        r = c.finish(self.hand_in(c, [self.scan(BOOK), self.scan([[1]], "b.png")])["id"], timeout=60)
        self.assertEqual((r["state"], r["code"]), ("failed", "scan.worker"))

    def test_files_that_disappear_and_progress_over_all_of_them(self):
        paths = [self.scan(LONG[:8], "1.pdf"), self.scan([[1]] * 2, "2.pdf"), self.scan([[2]] * 6, "3.pdf")]
        c = self.client(FAKE_PAGE_SEC="0.15")
        jid = self.hand_in(c, paths)["id"]
        paths[1].unlink()
        seen = []
        while (r := c.tool("scan_status", id=jid)).get("state") in ("queued", "running"):
            if "file" in r:
                seen.append((r["file"], r["page"], r["progress"]))
                self.assertEqual((r["fileCount"], r["pages"]), (3, 16))
            time.sleep(.05)
        self.assertEqual([d["state"] for d in r["documents"]], ["done", "failed", "done"])
        self.assertEqual(seen, sorted(seen), "neither the file nor the page nor the progress goes back")
        self.assertEqual({s[0] for s in seen} | {2}, {1, 2, 3})
        gone = self.hand_in(c, [paths[0], paths[2]])["id"]
        paths[0].unlink(), paths[2].unlink()
        self.assertIn(c.finish(gone)["state"], ("done", "failed"))

    def test_stopping_leaves_no_text_of_any_file(self):
        paths = [self.scan(LONG[:4], "1.pdf"), self.scan(LONG, "2.pdf")]
        c = self.client(FAKE_PAGE_SEC="0.1")
        jid = self.hand_in(c, paths)["id"]
        folder, end = self.studio / "jobs" / jid, time.monotonic() + 60
        while not (folder / "files" / "2" / "log.jsonl").exists() and time.monotonic() < end:
            time.sleep(.02)
        self.assertTrue((folder / "files" / "1" / "text" / "text.txt").exists())
        r = c.tool("scan_cancel", id=jid)
        self.assertEqual(c.finish(jid)["state"], "cancelled", r)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["cancel", "end.json", "job.json"])


class Searchable(Begun):
    """一份看上去一样、可以搜索的 PDF。"""

    def words(self, path):
        import pypdfium2
        copy = pypdfium2.PdfDocument(path)
        try:
            return ["".join(page.get_textpage().get_text_range().split()) for page in copy]
        finally:
            copy.close()

    def copies(self, r):
        return [a["path"] for a in r["rlink"]["artifacts"] if a["role"] == "copy"]

    def test_only_who_asks_gets_one(self):
        path = self.scan(BOOK, "张三 合同.pdf")
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        c = self.client()
        plain = c.finish(c.tool("scan_read", paths=[str(path)])["id"])
        self.assertEqual((len(plain["files"]), self.copies(plain)), (2, []))
        self.assertNotIn("searchable_pdf", json.dumps(plain))
        r = c.finish(c.tool("scan_read", paths=[str(path)], searchablePdf=True)["id"])
        self.assertEqual((r["state"], check(r, "searchable_pdf")["status"]), ("done", "passed"), r)
        name, = self.copies(r)
        self.assertEqual(name, "jobs/%s/text/searchable.pdf" % r["id"])
        copy = self.studio / name
        self.assertEqual(self.words(copy), ["".join("第%d条" % n for n in page) for page in BOOK])
        entry = next(a for a in r["rlink"]["artifacts"] if a["role"] == "copy")
        self.assertEqual((entry["type"], entry["bytes"], entry["sha256"]), ("document.pdf", copy.stat().st_size, hashlib.sha256(copy.read_bytes()).hexdigest()))
        self.assertIn(str(copy), r["hint"])
        self.assertIn("can be wrong", r["hint"])
        self.assertNotIn("张三", json.dumps(r["rlink"], ensure_ascii=False), "the workbench stores the receipt")
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before, "the original is only read")
        self.assertEqual(c.tool("scan_text", id=r["id"])["text"], c.tool("scan_text", id=plain["id"])["text"])

    def test_what_was_read_before_is_not_read_again(self):
        from ruyi_scan_text import work
        from . import fake_eyes
        one, two = self.scan(BOOK), self.scan(LONG[:4], "b.pdf")
        studio = Studio(self.studio)

        class Counting(fake_eyes.Eyes):
            seen = 0

            def page(self, image):
                Counting.seen += 1
                return super().page(image)

        def run(request, **more):
            jid, _new = studio.accept(request, "", **more)
            Counting.seen = 0
            with patch.object(work, "make", Counting):
                work.Worker(studio).run()
            return studio.end(jid), Counting.seen, studio.folder(jid) / "text"
        both = {"paths": [str(one), str(two)]}, {"files": [{"path": str(one), "pages": 3}, {"path": str(two), "pages": 4}]}
        self.assertEqual(run(both[0], **both[1])[1], 7)
        end, seen, folder = run({"path": str(two), "pages": "", "searchablePdf": True})
        self.assertEqual((seen, end["pages"]), (0, 4), "taken from the job with several files")
        self.assertEqual(self.words(folder / "searchable.pdf"), ["".join("第%d条" % n for n in page) for page in LONG[:4]])
        end, seen, folder = run({"path": str(two), "pages": "2-3", "searchablePdf": True})
        self.assertEqual((seen, end["pages"], self.words(folder / "searchable.pdf")), (0, 2, ["", *("".join("第%d条" % n for n in page) for page in LONG[1:3]), ""]))
        self.assertEqual(run({**both[0], "searchablePdf": True}, **both[1])[1], 0)
        self.assertEqual(run({"path": str(two), "pages": ""})[1], 4, "who asks for a new reading gets one")
        for text in studio.jobs.glob("*/text/text.json"):   # 用户自己改过的，不拿来用
            text.write_text(text.read_text(encoding="utf-8").replace("条", "項"), encoding="utf-8")
        self.assertEqual(run({"path": str(two), "pages": "", "searchablePdf": True})[1], 4)

    def test_several_files_and_one_that_cannot_have_a_copy(self):
        words, c = self.base / "有字.pdf", self.client()
        first = c.finish(c.tool("scan_read", paths=[str(self.scan([[4, 5], [6]], "b.pdf"))], searchablePdf=True)["id"])
        shutil.copy(self.studio / self.copies(first)[0], words)   # 已经可以搜索的扫描件
        paths = [self.scan(BOOK), words, self.scan([[7]], "c.png"), self.base / "没有.pdf"]
        r = c.finish(c.tool("scan_read", paths=[str(p) for p in paths], searchablePdf=True)["id"])
        self.assertEqual(r["state"], "done", r)
        self.assertEqual([Path(p).name for p in self.copies(r)], ["searchable-1.pdf", "searchable-3.pdf"])
        self.assertEqual(self.words(self.studio / self.copies(r)[1]), ["第7条"])
        said = check(r, "searchable_pdf")
        self.assertEqual(said["status"], "failed")
        self.assertIn("第 2 份", said["reason"])
        self.assertIn("已经可以搜索", said["reason"])
        self.assertNotIn("第 4 份", said["reason"], "that one was not read at all")
        self.assertEqual([bool(d.get("searchablePdf")) for d in r["documents"]], [True, False, True, False])
        self.assertFalse((self.studio / "jobs" / r["id"] / "files").exists())

    def test_a_signature_is_not_valid_in_the_copy_and_that_is_said(self):
        from ruyi_scan_text import searchable, work
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        real, studio = searchable.make, Studio(self.studio)
        jid, _new = studio.accept({"path": str(self.scan(BOOK)), "pages": "", "searchablePdf": True}, "")
        with patch.object(work, "make", fake_eyes.Eyes), patch.object(searchable, "make", lambda *a: {**real(*a), "signed": True}):
            work.Worker(studio).run()
        self.assertIn("signature", Service(studio).status({"id": jid})["hint"])

    def test_when_the_copy_fails_the_text_is_delivered(self):
        from ruyi_scan_text import searchable, work
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        path = self.scan(BOOK)

        def falls(*_a):
            raise OSError(28, "No space left on device")
        for name, how, said in (("make", falls, "磁盘"), ("check", lambda *_a: (_ for _ in ()).throw(searchable.CopyProblem("看上去不一样。")), "看上去不一样"), ("make", lambda *_a: (_ for _ in ()).throw(MemoryError()), "内存"), ("check", lambda *_a: 1 / 0, "内部出错")):
            with self.subTest(said):
                studio = Studio(self.studio / said)
                jid, _new = studio.accept({"path": str(path), "pages": "", "searchablePdf": True}, "")
                with patch.object(work, "make", fake_eyes.Eyes), patch.object(searchable, name, how):
                    work.Worker(studio).run()
                r = Service(studio).status({"id": jid})
                self.assertEqual((r["state"], r["result"]["pages"], self.copies(r)), ("done", 3, []))
                self.assertEqual(check(r, "searchable_pdf")["status"], "failed")
                self.assertIn(said, check(r, "searchable_pdf")["reason"])
                self.assertEqual(sorted(p.name for p in (studio.folder(jid) / "text").iterdir()), ["text.json", "text.txt"], "no half copy stays")

    def test_a_copy_that_brings_the_program_down_costs_only_the_copy(self):
        path = self.scan(BOOK)
        (self.base / "sitecustomize.py").write_text("import os\nfrom ruyi_scan_text import searchable\nsearchable.make = lambda *a: os._exit(3)\n", encoding="utf-8")   # 每次起来都倒在做副本的地方
        c = self.client(PYTHONPATH=os.pathsep.join([self.env["PYTHONPATH"], str(self.base)]))
        r = c.finish(c.tool("scan_read", paths=[str(path)], searchablePdf=True)["id"])
        self.assertEqual((r["state"], r["result"]["pages"], self.copies(r)), ("done", 3, []), r)
        self.assertIn("没有正常运行", check(r, "searchable_pdf")["reason"])

    def test_in_a_set_of_files_too_the_words_are_delivered(self):
        paths = [self.scan(BOOK), self.scan([[4], [5]], "b.pdf"), self.scan([[6]], "c.pdf")]
        (self.base / "sitecustomize.py").write_text(   # 只倒在第二份上
            "import os\nfrom ruyi_scan_text import searchable\nreal = searchable.make\nsearchable.make = lambda source, rows, out: os._exit(3) if len(rows) == 2 else real(source, rows, out)\n", encoding="utf-8")
        c = self.client(PYTHONPATH=os.pathsep.join([self.env["PYTHONPATH"], str(self.base)]))
        r = c.finish(c.tool("scan_read", paths=[str(p) for p in paths], searchablePdf=True)["id"], timeout=60)
        self.assertEqual((r["state"], r["result"]["pages"], [d["state"] for d in r["documents"]]), ("done", 6, ["done"] * 3), r)
        self.assertEqual([Path(p).name for p in self.copies(r)], ["searchable-1.pdf", "searchable-3.pdf"])
        self.assertIn("第 2 份", check(r, "searchable_pdf")["reason"])

    def run_here(self, studio, paths, *patches, during=None):
        """在这个进程里做完一批，中间可以动手脚。"""
        from ruyi_scan_text import work
        from . import fake_eyes
        jid, _new = studio.accept({"paths": [str(p) for p in paths], "searchablePdf": True}, "", files=[{"path": str(p), "pages": n} for p, n in paths.items()])
        with patch.object(work, "make", fake_eyes.Eyes):
            for one in patches:
                one.start()
            try:
                work.Worker(studio).run()
            finally:
                for one in patches:
                    one.stop()
        return jid

    def test_a_copy_that_is_lost_before_everything_is_put_together_costs_only_itself(self):
        from ruyi_scan_text import work
        from ruyi_scan_text.server import Service
        paths = {self.scan(BOOK): 3, self.scan([[4], [5]], "b.pdf"): 2}
        real = work.Worker._bind

        def spoil(how):
            def bind(worker, jid, files, ends):
                how(worker.studio.folder(jid) / "files" / "1" / "text" / "searchable.pdf")
                return real(worker, jid, files, ends)
            return patch.object(work.Worker, "_bind", bind)

        def full(*_a):
            raise OSError(28, "No space left on device")
        for name, patches in (("deleted", [spoil(lambda path: path.unlink())]), ("changed", [spoil(lambda path: path.write_bytes(b"other"))]), ("full", [patch.object(work.os, "link", full), patch.object(work.shutil, "copyfile", full)])):
            with self.subTest(name):
                studio = Studio(self.studio / name)
                jid = self.run_here(studio, paths, *patches)
                r = Service(studio).status({"id": jid})
                self.assertEqual((r["state"], r["result"]["pages"]), ("done", 5), r)
                self.assertEqual([Path(p).name for p in self.copies(r)], [] if name == "full" else ["searchable-2.pdf"])
                self.assertIn("第 1 份", check(r, "searchable_pdf")["reason"])
                self.assertIn("第4条", (studio.folder(jid) / "text" / "text.txt").read_text(encoding="utf-8"))

    @unittest.skipUnless(os.name == "nt", "files are held only on Windows")
    def test_a_refused_copy_that_somebody_holds_does_not_take_the_words_with_it(self):
        from ruyi_scan_text import searchable, work
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        studio, holding = Studio(self.studio), []

        def refuse(_source, out, _rows, _made):
            holding.append(held(out, 1))
            holding[0].__enter__()
            raise searchable.CopyProblem("看上去不一样。")
        jid, _new = studio.accept({"path": str(self.scan(BOOK)), "pages": "", "searchablePdf": True}, "")
        with patch.object(work, "make", fake_eyes.Eyes), patch.object(searchable, "check", refuse):
            work.Worker(studio).run()
        r = Service(studio).status({"id": jid})
        self.assertEqual((r["state"], r["result"]["pages"], self.copies(r)), ("done", 3, []))
        self.assertIn("看上去不一样", check(r, "searchable_pdf")["reason"])
        holding[0].__exit__(None, None, None)
        Service(studio)
        self.assertEqual(sorted(p.name for p in studio.folder(jid).iterdir()), ["end.json", "job.json", "text"], "the half copy is gone the next time")

    def test_the_progress_does_not_go_back(self):
        from ruyi_scan_text import work
        told_, real = [], work.write
        paths = {self.scan(LONG[:4]): 4, self.scan(LONG[:3], "b.pdf"): 3}
        self.run_here(Studio(self.studio), paths, patch.object(work, "write", lambda path, value, *more: (told_.append((value.get("stage"), value["progress"])) if "progress" in value else None, real(path, value, *more))))
        self.assertIn("copying", [stage for stage, _p in told_])
        self.assertEqual([p for _s, p in told_], sorted(p for _s, p in told_))

    def test_pages_that_were_left_alone_are_named(self):
        from ruyi_scan_text import searchable, work
        from ruyi_scan_text.server import Service
        from . import fake_eyes
        real, studio = searchable.make, Studio(self.studio)
        jid, _new = studio.accept({"path": str(self.scan(BOOK)), "pages": "", "searchablePdf": True}, "")
        with patch.object(work, "make", fake_eyes.Eyes), patch.object(searchable, "make", lambda *a: {**real(*a), "had": [2, 3]}):
            work.Worker(studio).run()
        self.assertIn("already had words of their own, nothing was added to them in the copy: pages 2, 3.", Service(studio).status({"id": jid})["hint"])

    def test_a_reading_by_an_older_program_or_at_another_size_is_not_used(self):
        from ruyi_scan_text import SEEN_BY, work
        from .fake_eyes import Eyes
        path, studio = self.scan(BOOK), Studio(self.studio)
        jid, _new = studio.accept({"path": str(path), "pages": ""}, "")
        with patch.object(work, "make", Eyes):
            work.Worker(studio).run()
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(len(studio.finished(sha256, SEEN_BY, work.DPI, [1, 2, 3])), 3)
        self.assertIsNone(studio.finished(sha256, SEEN_BY, work.DPI + 1, [1, 2, 3]))
        self.assertIsNone(studio.finished(sha256, "99.0.0", work.DPI, [1, 2, 3]))
        self.assertIsNone(studio.finished(sha256, SEEN_BY, work.DPI, [1, 4]))
        self.assertIsNone(studio.finished("0" * 64, SEEN_BY, work.DPI, [1]))

    def test_killed_again_and_again_the_copy_is_the_same(self):
        path = self.scan(LONG[:6])
        c = self.client()
        want = c.finish(c.tool("scan_read", paths=[str(path)], searchablePdf=True)["id"])
        want = self.studio / self.copies(want)[0]
        want = self.words(want), want.stat().st_size   # PDFium 每次写一个新的随机编号，所以不会逐字节一样
        shutil.rmtree(self.studio)
        c = self.client(FAKE_PAGE_SEC="0.05")
        jid = c.tool("scan_read", paths=[str(path)], searchablePdf=True)["id"]
        for wait in (.4, .7, 1.0):
            time.sleep(wait)
            c.kill()
            time.sleep(.3)
            c = self.client(FAKE_PAGE_SEC="0.05")
            c.tool("scan_status", id=jid)
        r = c.finish(jid)
        self.assertEqual(r["state"], "done", r)
        got = self.studio / self.copies(r)[0]
        self.assertEqual((self.words(got), got.stat().st_size), want)

    def test_the_request_is_checked(self):
        c = self.client()
        r = c.request("tools/call", {"name": "scan_read", "arguments": {"paths": [str(self.scan(BOOK))], "searchablePdf": "yes"}})
        self.assertIn("searchablePdf", json.dumps(r, ensure_ascii=False))
        self.assertFalse(list((self.studio / "jobs").glob("*")) if (self.studio / "jobs").exists() else [])

    def test_a_copy_that_was_changed_is_no_longer_called_done(self):
        c = self.client()
        r = c.finish(c.tool("scan_read", paths=[str(self.scan(BOOK))], searchablePdf=True)["id"])
        copy = self.studio / self.copies(r)[0]
        self.assertEqual(c.tool("scan_status", id=r["id"])["state"], "done")
        whole = copy.read_bytes()
        copy.write_bytes(whole[:-1] + b" ")   # 一样长
        self.assertEqual(c.tool("scan_status", id=r["id"])["code"], "scan.artifact_changed")


class Temporary(Begun):
    """读一次就删：给只要文字、不要文件的程序用，例如贴进对话的图片。"""

    def left(self):
        jobs = self.studio / "jobs"
        return sorted(p.name for p in jobs.iterdir()) if jobs.exists() else []

    def test_it_is_gone_as_soon_as_everything_was_read(self):
        path = self.scan([[4], [5]])
        c = self.client()
        jid = c.tool("scan_read", paths=[str(path)], temporary=True)["id"]
        r = c.finish(jid)
        self.assertEqual(r["state"], "done")
        self.assertEqual(c.tool("scan_status", id=jid)["state"], "done", "asking how far it is deletes nothing")
        self.assertIn("第4条", c.tool("scan_text", id=jid, fromPage=1, toPage=1)["text"])
        self.assertEqual(self.left(), [jid], "only one page was read")
        self.assertEqual(c.tool("scan_text", id=jid)["text"], told([[4], [5]]))
        self.assertEqual(self.left(), [])
        self.assertEqual(c.tool("scan_text", id=jid)["code"], "scan.unknown_job")
        self.assertTrue(path.exists())
        kept = c.finish(c.tool("scan_read", paths=[str(path)])["id"])["id"]
        c.tool("scan_text", id=kept)
        self.assertEqual(self.left(), [kept], "an ordinary result stays")

    def test_a_long_text_goes_with_its_last_piece(self):
        path = self.scan([[n] * 12 for n in range(1, 13)] * 20, "long.pdf")
        c = self.client()
        jid = c.finish(c.tool("scan_read", paths=[str(path)], temporary=True)["id"])["id"]
        r, pieces = c.tool("scan_text", id=jid), 1
        while "next" in r:
            self.assertEqual(self.left(), [jid])
            r, pieces = c.tool("scan_text", id=jid, next=r["next"]), pieces + 1
        self.assertGreater(pieces, 1)
        self.assertEqual(self.left(), [])

    def test_a_failed_one_keeps_no_text_and_forgotten_ones_are_tidied_up(self):
        from ruyi_scan_text import work
        from ruyi_scan_text.server import Service
        from . import fake_eyes

        class Falls(fake_eyes.Eyes):
            seen = 0

            def page(self, image):
                Falls.seen += 1
                if Falls.seen == 3:
                    raise MemoryError
                return super().page(image)
        studio, path = Studio(self.studio), self.scan(BOOK)
        failed, _new = studio.accept({"path": str(path), "pages": "", "temporary": True}, "")
        with patch.object(work, "make", Falls):
            work.Worker(studio).run()
        self.assertEqual((studio.end(failed)["state"], studio.end(failed).get("kept"), studio.texts(failed)), ("failed", None, []))
        forgotten, _new = studio.accept({"path": str(path), "pages": "", "temporary": True}, "")
        ordinary, _new = studio.accept({"path": str(path), "pages": ""}, "")
        with patch.object(work, "make", fake_eyes.Eyes):
            work.Worker(studio).run()
        Service(studio)
        self.assertEqual(self.left(), sorted([failed, forgotten, ordinary]), "somebody may still come for them")
        for jid in (failed, forgotten, ordinary):
            job = json.loads((studio.folder(jid) / "job.json").read_text(encoding="utf-8"))
            (studio.folder(jid) / "job.json").write_text(json.dumps({**job, "created": time.time() - 3700}), encoding="utf-8")
        Service(studio)
        self.assertEqual(self.left(), [ordinary])

    def test_stopping_a_finished_one_deletes_it(self):
        c = self.client()
        jid = c.finish(c.tool("scan_read", paths=[str(self.scan(BOOK))], temporary=True)["id"])["id"]
        self.assertEqual(c.tool("scan_cancel", id=jid)["state"], "cancelled")
        self.assertEqual(self.left(), [])

    def test_stopping_an_unfinished_one_leaves_nothing_either(self):
        c = self.client(FAKE_PAGE_SEC="5")
        jid = c.tool("scan_read", paths=[str(self.scan(BOOK))], temporary=True)["id"]
        c.tool("scan_status", id=jid, waitSeconds=1)
        self.assertEqual(c.tool("scan_cancel", id=jid)["state"], "cancelled")
        self.assertEqual(self.left(), [])

    @unittest.skipUnless(os.name == "nt", "files are held only on Windows")
    def test_words_that_somebody_holds_are_deleted_the_next_time(self):
        from ruyi_scan_text.server import Service
        for how in ("scan_text", "scan_cancel"):
            with self.subTest(how):
                c = self.client()
                jid = c.finish(c.tool("scan_read", paths=[str(self.scan(BOOK))], temporary=True)["id"])["id"]
                text = self.studio / "jobs" / jid / "text" / "text.txt"
                with held(text, 1):
                    r = c.tool(how, id=jid)
                    if how == "scan_text":
                        self.assertTrue(r["deletionPending"])
                    self.assertEqual((r["ok"], r.get("code")), (True, None) if how == "scan_text" else (False, "scan.text_kept"), r)
                self.assertTrue(text.exists())
                Service(Studio(self.studio))
                self.assertEqual(self.left(), [], "without waiting for an hour")

    def test_pages_kept_for_the_user_are_not_taken_and_deleted(self):
        from ruyi_scan_text import work
        from . import fake_eyes

        class Falls(fake_eyes.Eyes):
            seen = 0

            def page(self, image):
                Falls.seen += 1
                if Falls.seen == 3:
                    raise MemoryError
                return super().page(image)
        studio, path = Studio(self.studio), self.scan(BOOK)
        ordinary, _new = studio.accept({"path": str(path), "pages": ""}, "")
        with patch.object(work, "make", Falls):
            work.Worker(studio).run()
        self.assertEqual(studio.end(ordinary)["kept"], 2)
        once, _new = studio.accept({"path": str(path), "pages": "", "temporary": True}, "")
        with patch.object(work, "make", fake_eyes.Eyes):
            work.Worker(studio).run()
        self.assertEqual((studio.end(once)["state"], studio.kept(studio.folder(ordinary))), ("done", 2))

    def test_one_that_was_never_finished_is_deleted_after_the_hour_too(self):
        from ruyi_scan_text.jobs import only_one
        from ruyi_scan_text.server import Service
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": str(self.scan(BOOK)), "pages": "", "temporary": True}, "")
        (studio.folder(jid) / "log.jsonl").write_text("words", encoding="utf-8")
        Service(studio)
        self.assertEqual(self.left(), [jid], "it may go on")
        job = json.loads((studio.folder(jid) / "job.json").read_text(encoding="utf-8"))
        (studio.folder(jid) / "job.json").write_text(json.dumps({**job, "created": time.time() - 3700}), encoding="utf-8")
        with only_one(studio.lock) as mine:
            self.assertTrue(mine)
            Service(studio)
            self.assertEqual(self.left(), [jid], "somebody is reading it just now")
        Service(studio)
        self.assertEqual(self.left(), [])

    @unittest.skipUnless(os.name == "nt", "files are held only on Windows")
    def test_a_deleted_one_is_not_read_again(self):
        """请求被别的程序占着、删不掉的时候，结局不能先没了。"""
        from ruyi_scan_text.server import Service
        for ended in (True, False):
            with self.subTest(ended=ended):
                studio = Studio(self.studio)
                jid, _new = studio.accept({"path": str(self.scan(BOOK)), "pages": "", "temporary": True}, "")
                if ended:
                    studio.finish(jid, {"state": "cancelled"})
                with held(studio.folder(jid) / "job.json", 1):
                    self.assertFalse(studio.vanish(jid))
                self.assertEqual(studio.waiting(), [])
                Service(studio)
                self.assertEqual(self.left(), [])

    def test_the_hour_is_kept_while_the_program_runs(self):
        from ruyi_scan_text import server
        service, asked = server.Service(Studio(self.studio)), []
        with patch.object(server.threading, "Timer", side_effect=lambda after, do: asked.append((after, do)) or threading.Thread(target=lambda: None)), patch.object(service, "wake"):
            service.recognise({"path": str(self.scan(BOOK)), "temporary": True})
            service.recognise({"path": str(self.scan(BOOK))})
        self.assertEqual(asked, [(3660, service.studio.tidy)])

    def test_it_cannot_be_wished_for_together_with_a_file(self):
        c = self.client()
        for more in ({"temporary": "yes"}, {"temporary": True, "searchablePdf": True}):
            r = c.request("tools/call", {"name": "scan_read", "arguments": {"paths": [str(self.scan(BOOK))], **more}})
            self.assertIn("temporary", json.dumps(r, ensure_ascii=False))
        self.assertEqual(self.left(), [])


class Installed(Case):
    def test_started_the_way_the_component_manager_starts_it(self):
        """装好的样子：<版本>/start.py 加 app/，Python 是隔离的，不认 PYTHONPATH，也不认当前文件夹。"""
        import tests.helpers as helpers
        home = self.base / "0.1.0"
        for name in ("ruyi_scan_text", "tests"):
            shutil.copytree(helpers.HERE / name, home / "app" / name, ignore=shutil.ignore_patterns("__pycache__"))
        spec = (helpers.HERE.parent / "manager" / "pack.py").read_text(encoding="utf-8")
        start = spec[spec.index("START = '''") + 11:spec.index("'''\n\n\ndef pattern")]
        (home / "start.py").write_text(start % "ruyi_scan_text", encoding="utf-8")
        env = {k: v for k, v in self.env.items() if k != "PYTHONPATH"}
        real = subprocess.Popen
        with patch.object(helpers.subprocess, "Popen", lambda cmd, **more: real([sys.executable, "-I", "-B", str(home / "start.py")], cwd=self.base, **more)):
            c = helpers.Client(env)
        self.clients.append(c)
        r = c.finish(c.tool("scan_read", path=str(self.scan(BOOK)))["id"], timeout=60)
        self.assertEqual((r["state"], r["result"]["lines"]), ("done", 6), r)


class Pieces(Case):
    def test_same_key_with_another_request_is_refused(self):
        studio = Studio(self.studio)
        jid, new = studio.accept({"path": "a"}, "ab" * 16)
        self.assertEqual((studio.accept({"path": "a"}, "ab" * 16), new), ((jid, False), True))
        with self.assertRaises(Refused):
            studio.accept({"path": "b"}, "ab" * 16)

    def test_log_with_a_torn_end(self):
        path = self.base / "log.jsonl"
        good = b'{"sha256": "x"}\n{"read": [{"page": 1}, {"page": 2}], "until": 2}\n{"until": 9}\n'
        for tail in (b"", b'{"sa', b'{"read": [{"page": 3}], "until": 50}', b"\x00\x00\x00", b"\xe4\xbd"):
            path.write_bytes(good + tail)
            log = read_log(path)
            self.assertEqual((log["head"], len(log["rows"]), log["until"], path.read_bytes()), ({"sha256": "x"}, 2, 9, good))

    def test_only_one_ending(self):
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": "x", "pages": ""}, "")
        self.assertEqual((studio.withdraw(jid), studio.withdraw(jid), studio.end(jid)), (True, False, {"state": "cancelled"}))
        self.assertEqual(sorted(p.name for p in studio.folder(jid).iterdir()), ["end.json", "job.json"])
        (studio.folder(jid) / "job.json").write_text("{", encoding="utf-8")
        with self.assertRaises(Unreadable):
            studio.job(jid)

    def test_more_pages_than_one_job_takes(self):
        from ruyi_scan_text.server import Server, Service
        path = str(self.scan(BOOK))
        with patch.object(pages_module, "MAX_PAGES", 2):
            service = Service(Studio(self.studio))
            with patch.object(service, "wake"):
                for args in ({"path": path}, {"path": path, "pages": "1-3"}):
                    answer = Server(service).call({"name": "scan_read", "arguments": args})
                    r = json.loads(answer["content"][0]["text"])
                    self.assertEqual((answer["isError"], r["code"], r["executed"]), (True, "scan.too_many", False), r)
                    self.assertIn("一次最多读 2 页", r["error"])
                self.assertFalse((self.studio / "jobs").exists(), "refused before a job is made")
                self.assertTrue(service.recognise({"path": path, "pages": "2-3"})["ok"])


if __name__ == "__main__":
    unittest.main()
