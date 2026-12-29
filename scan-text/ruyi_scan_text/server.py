"""标准输入输出上的 MCP 服务。只收请求、回答状态；识别在另一个进程里做，所以随时答得上来，也随时能停。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from . import COMPONENT_ID, __version__
from .export import body, heading, missing, title
from .cleanup import checked
from .jobs import KEY, PROFILE, SCHEMA, Refused, Studio, Unreadable, UnsafeJob, digest, keyed, only_one, patiently, read
from .pages import MAX_FILES, MAX_PAGES, FileProblem, check_file, check_path, chosen, hold, open_pages
from .words import LANGUAGES, drafted, said as phrase

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
READ_LIMIT = 12000

ID = {"id": {"type": "string", "description": "The id that scan_read returned."}}
TOOLS = [
    {"name": "scan_read", "description":
        "扫描件识字 (OCR). Read the printed text of scanned PDFs, photos and pictures on this computer (pdf, jpg, png, tiff, bmp, webp, heic). Chinese, English, Japanese and other Latin scripts. "
        "Hand in all files that belong to the request in ONE call, up to %d files and %d pages together (2 to 3 seconds a page, dense ones more): one id, one result, and a file that cannot be read does not stop the others. "
        "Runs on the CPU, offline; the files never leave the computer. Returns an id at once. The result is the text page by page in reading order, plus JSON with the place of every line and every figure. "
        "Uncertain places are marked [?]. Nobody has checked the text, so figures and names have to be compared with the page. No handwriting. Tables come as lines of text, without cells: do not rebuild a table from them. For a table in Excel (xlsx, spreadsheet, 表格转 Excel) set tableDraft. "
        "A PDF whose text can be selected needs no recognition: try file_read first. But a text layer that a scanner program wrote is itself only recognised and can be wrong. Read the text with scan_text." % (MAX_FILES, MAX_PAGES),
     "inputSchema": {"type": "object", "required": ["paths"], "additionalProperties": False, "properties": {
        "paths": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_FILES, "description": "Full paths of the PDFs and pictures on this computer. Files, not folders."},
        "pages": {"type": "string", "description": "Optional and only with a single file, such as 1-3,8. All pages if left out."},
        "searchablePdf": {"type": "boolean", "description": "Only when the user wants a searchable PDF: also make a copy of each file as a PDF that looks the same and in which the words can be found and copied. A file that was read before is not read again."},
        "tableDraft": {"type": "boolean", "description": "Only when the user wants the tables of the scan in Excel: also make an .xlsx of every file, as a DRAFT that a person has to check. Every ruled table gets a sheet with its cells in their places (doubtful ones yellow, sums checked) and beside it a sheet with the scan and the recognised text row by row. A table without ruling lines, or one whose lines are unclear, is refused with the reason. Handwriting is not read reliably. Takes about 10 more seconds a page, on a busy computer longer."},
        "language": {"type": "string", "enum": list(LANGUAGES), "description": "Only with tableDraft: the language of the notes in the .xlsx, as the user speaks. Default zh."},
        "temporary": {"type": "boolean", "description": "For programs that only need the words once: the result is deleted as soon as scan_text has returned all of it or the job is cancelled, otherwise after an hour. Not for a scan that the user wants to keep."},
        "idempotencyKey": {"type": "string", "description": "Optional. The same key with the same request returns the same job."}}}},
    {"name": "scan_status", "description": "How far a recognition is, or its files when it is done. Continues a job that was interrupted.",
     "inputSchema": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": {**ID,
        "waitSeconds": {"type": "integer", "minimum": 0, "maximum": 50, "description": "Wait up to this long for the end of the job. Default 0."}}}},
    {"name": "scan_cancel", "description": "Stop a recognition. Text that was already read is deleted, also what a failed job left behind. A finished result is not touched. scan.busy or scan.text_kept means that another program holds the files: ask again a little later.",
     "inputSchema": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": ID}},
    {"name": "scan_text", "description": "Read the text of a finished recognition, page by page. [?] marks what the program itself is not sure of. Long texts come in pieces: call again with the returned next. If deletionPending is true, tell the user that temporary files remain.",
     "inputSchema": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": {**ID,
        "file": {"type": "integer", "minimum": 1, "description": "Only this file when several were handed in: 1 is the first of the paths. All of them one after the other if left out."},
        "fromPage": {"type": "integer", "minimum": 1, "description": "Start with this page. With several files, only together with file."},
        "toPage": {"type": "integer", "minimum": 1, "description": "Stop after this page."},
        "next": {"type": "integer", "minimum": 0, "description": "Where the last piece stopped."}}}},
]


class Service:
    def __init__(self, studio: Studio):
        self.studio, self.worker, self.guard = studio, None, threading.Lock()
        self.looking, self.counted = False, {}
        self.opening = threading.Lock()   # PDFium 不许几个线程同时用，一起交来几个文件时一个一个试开
        studio.tidy()
        self.crashed = ("", 0, -1)   # 哪个作业让工人连着倒下了几次，上次倒下时做到哪

    # ── 工人 ──
    def wake(self) -> None:
        """有活而没人做，就起一个工人。两个服务同时各起一个的话，拿不到锁的那个会自己退出。"""
        with self.guard:
            if self.worker and self.worker.poll() is None:
                return
            waiting = self.studio.waiting()
            if not waiting:
                return
            give_up = False
            if self.worker and self.worker.returncode:   # 正常做完、被要求停止或没抢到锁，都是 0
                jid, count, far = self.crashed
                now = self._written(waiting[0])
                self.crashed = (waiting[0], count + 1 if (jid, far) == (waiting[0], now) else 1, now)   # 有进展就重新数
                give_up = self.crashed[1] >= 3
                if self.crashed[1] == 2:
                    self._skip(waiting[0])
            with only_one(self.studio.lock) as free:   # 别的服务的工人正在做，就不白起一个
                if free and give_up and not self.studio.ended(waiting[0]):   # 拿着锁才能替它写结局：没有别的工人正在把它做完
                    self.studio.finish(waiting[0], {"state": "failed", "code": "worker", "error": "识别程序连续三次没有正常运行。请在组件管理器里做一次体检；如果只有这个文件这样，请另存为图片再试。"})
            if free and give_up:
                self.worker = None
                if len(waiting) == 1:
                    return
            if not free:   # 过几秒再看：那边可能正随着它的服务一起退出，作业还没做完
                self.worker = None
                if not self.looking:
                    self.looking = True
                    threading.Thread(target=self._look_again, daemon=True).start()
                return
            # 不闪窗口。优先级不降低：别的程序占满处理器时，低一档的进程在 Windows 上几乎一点都分不到（实测 25 秒没动）。
            # 不拖慢电脑靠的是少用线程，见 see.threads。
            flags = 0x08000000 if os.name == "nt" else 0
            self.worker = subprocess.Popen([sys.executable, *_again(), "worker"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=None, creationflags=flags)
            tie(self.worker)
            threading.Thread(target=self._after, args=(self.worker,), daemon=True).start()

    def _skip(self, jid: str) -> None:
        """好几份里有一份让工人在同一个地方倒下了两次：下一个工人跳过它，别的照做。如意被关掉不算倒下，那时数的人也没了。"""
        try:
            now = read(self.studio.folder(jid) / "progress.json", .1) or {}
            if (number := now.get("file")) and now.get("stage") not in ("loading", "copying"):   # 载入模型时倒下的，和哪一份都没有关系；做副本时倒下的，字已经读好了，少的只是副本
                checked(self.studio.folder(jid) / "files" / str(number) / "skip").touch()
        except OSError:
            pass   # 那就再倒一次，整个作业说没做成

    def _after(self, process) -> None:
        """工人退出后再看一眼：它正要退出时来的新作业，和它倒下时手里的那个，都不用等别人来问才开始。"""
        process.wait()
        with self.guard:
            ended_itself = self.worker is process   # 是我们停掉的就算了
        if ended_itself:
            self._try_wake()

    def _look_again(self) -> None:
        time.sleep(3)
        with self.guard:
            self.looking = False
        self._try_wake()

    def _try_wake(self) -> None:
        try:
            self.wake()
        except OSError:
            pass   # 下次有人问起时再试

    def _written(self, jid: str) -> int:
        try:
            return sum(p.stat().st_size for name in ("log.jsonl", "files/*/log.jsonl", "files/*/end.json") for p in self.studio.folder(jid).glob(name))
        except OSError:
            return 0

    def stop_worker(self) -> None:
        with self.guard:
            if self.worker and self.worker.poll() is None:
                self.worker.kill()
                self.worker.wait(10)
                self.worker = None   # 是我们结束的，不算它自己倒下

    # ── 工具 ──
    def recognise(self, args: dict) -> dict:
        key, pages, paths = args.get("idempotencyKey") or "", args.get("pages") or "", args.get("paths") or args.get("path")
        if not isinstance(key, str) or not isinstance(pages, str):
            raise Refused("pages 和 idempotencyKey 应是文字。")
        if not isinstance(args.get("searchablePdf") or False, bool):
            raise Refused("searchablePdf 应是 true 或 false。")
        if not isinstance(args.get("tableDraft") or False, bool) or (args.get("language") or "zh") not in LANGUAGES:
            raise Refused("tableDraft 应是 true 或 false，language 应是 zh 或 en。")
        if not isinstance(args.get("temporary") or False, bool) or args.get("temporary") and (args.get("searchablePdf") or args.get("tableDraft")):
            raise Refused("temporary 应是 true 或 false，而且不能和 searchablePdf、tableDraft 一起用：做好的文件会跟着删掉。")
        wish = {name: True for name in ("searchablePdf", "tableDraft", "temporary") if args.get(name)}
        if args.get("tableDraft") and args.get("language") == "en":
            wish["language"] = "en"
        if "temporary" in wish:
            self.studio.tidy()
            later = threading.Timer(3660, self.studio.tidy)
            later.daemon = True
            later.start()
        paths = paths if isinstance(paths, list) and paths else [paths]
        if len(paths) > 1:
            if not all(isinstance(p, str) and p.strip() for p in paths):
                raise Refused("paths 里每一项都应是一个文件的完整路径。")
            paths = [p.strip().strip('"') for p in paths]
            paths = list({os.path.normcase(os.path.normpath(p)): p for p in reversed(paths)}.values())[::-1]   # 写了两遍的只读一遍
        if len(paths) > 1:
            return self._several(paths, pages, key, wish)
        request = {"path": str(check_path(paths[0])), "pages": "".join(pages.split()), **wish}
        if not (KEY.fullmatch(key) and self.studio.job(keyed(key))):   # 收过的键直接回原来的作业，文件后来被移走了也一样
            with self.opening, hold(check_file(request["path"])) as source:   # 马上试开一次：打不开的当场说，不让用户等到后面才知道
                book = open_pages(source)
                try:
                    chosen(request["pages"], book.count)
                finally:
                    book.close()
        jid, _new = self.studio.accept(request, key)
        self.wake()
        return self.status({"id": jid})

    def _several(self, paths: list[str], pages: str, key: str, wish: dict) -> dict:
        """一次交来好几份。打不开的当场记下原因，其余的照做。"""
        if pages:
            raise Refused("页码只能和一个文件一起用。好几个文件时，要只读某几页的请单独交。")
        if len(paths) > MAX_FILES:
            raise Refused("一次最多 %d 个文件，这次有 %d 个。请分几次交。" % (MAX_FILES, len(paths)))
        files, total, fits = [], 0, 0
        if not (KEY.fullmatch(key) and self.studio.job(keyed(key))):
            for number, path in enumerate(paths, 1):
                try:
                    with self.opening, hold(check_file(path)) as source:
                        book = open_pages(source)
                        try:
                            count = len(chosen("", book.count))
                        finally:
                            book.close()
                except FileProblem as exc:
                    files.append({"path": path, "code": exc.code, "error": str(exc)})
                    continue
                except Exception as exc:   # noqa: BLE001 - 一份打不开，不管是怎么打不开的，都不耽误别的
                    print("opening a file failed: %s" % type(exc).__name__, file=sys.stderr, flush=True)
                    files.append({"path": path, "code": "damaged", "error": "这个文件打不开（%s）。" % type(exc).__name__})
                    continue
                files.append({"path": path, "pages": count})
                total += count
                fits = number if total <= MAX_PAGES else fits
            if total > MAX_PAGES:
                raise Refused("一次最多读 %d 页，这 %d 份一共有 %d 页。请分几次交，例如先交前 %d 份。" % (MAX_PAGES, len(paths), total, fits))
            if not total:
                return {"ok": False, "code": "scan." + files[0]["code"], "executed": False, "error": "这 %d 份文件都读不了。" % len(files), "documents": told([{"name": Path(f["path"]).name, "state": "failed", **f} for f in files])}
        jid, _new = self.studio.accept({"paths": paths, **wish}, key, files=files)
        self.wake()
        return self.status({"id": jid})

    def status(self, args: dict) -> dict:
        jid = args.get("id")
        try:
            job = self.studio.job(jid)
        except UnsafeJob:
            return {"ok": False, "id": jid, "code": "scan.unsafe_path", "error": "无法安全访问作业路径。 / Cannot safely access the job path."}
        if job is None:
            return {"ok": False, "code": "scan.unknown_job", "error": "没有这个编号的识别：%s" % str(jid)[:64]}
        until = time.monotonic() + min(50, max(0, args.get("waitSeconds") or 0))
        while True:
            end = self.studio.end(jid)
            if end or time.monotonic() >= until:
                break
            self.wake()
            time.sleep(.2)
        if end:
            return self.ended(jid, end)
        self.wake()
        if self.studio.cancelled(jid):
            return {"ok": True, "id": jid, "state": "cancelling"}
        try:
            progress = read(self.studio.folder(jid) / "progress.json", .1)
        except Unreadable:   # 只是给人看的
            progress = None
        if progress is None:
            waiting = self.studio.waiting()
            return {"ok": True, "id": jid, "state": "queued", "queue": {"lane": "cpu", "ahead": waiting.index(jid) if jid in waiting else 0}}
        return {"ok": True, "id": jid, "state": "running", **{k: progress[k] for k in ("stage", "progress", "page", "pages", "file", "fileCount") if progress.get(k) is not None}}

    def _digest(self, path: Path) -> str:
        """没有动过的文件不用每次从头算：可搜索的副本可能有几百 MB。"""
        with open(path, "rb") as fh:   # 打不开就在这里说：别的程序正占着它
            info = os.fstat(fh.fileno())
            key = (str(path), info.st_size, info.st_mtime_ns)
            if key not in self.counted:
                if len(self.counted) > 1000:
                    self.counted.clear()
                self.counted[key] = digest(fh)
            return self.counted[key]

    def ended(self, jid: str, end: dict) -> dict:
        if end.get("code") == "cleanup_blocked":
            return {"ok": False, "id": jid, "code": "scan.cleanup_blocked", "error": end["error"]}
        self.studio.sweep(jid, end)   # 平时早就清掉了；当时被别的程序占着的话，这里再试
        documents = end.get("documents")
        if end["state"] == "cancelled":
            return {"ok": True, "id": jid, "state": "cancelled"}
        if end["state"] == "failed":
            folder = self.studio.folder(jid)
            kept = self.studio.kept(folder) if end.get("kept") else 0   # 重新数：可能已经被别的作业接走了一部分
            more = waits(kept, "同样的文件" if (folder / "files").exists() else "同一个文件") if kept else ""
            return {"ok": True, "id": jid, "state": "failed", "code": "scan." + end["code"], "error": end["error"] + more, **({"documents": told(documents, self.studio.folder(jid))} if documents else {})}
        base = "jobs/%s/text/" % jid
        changed, gone, busy = [], [], []
        for f in end["files"]:   # 每次回答「完成」之前都重新核对
            try:
                same = patiently(lambda path=self.studio.folder(jid) / "text" / f["file"]: self._digest(path), 2) == f["sha256"]
            except PermissionError:   # 被占着，不等于被改动了
                if f["role"] == "draft":
                    busy.append(f["file"])
                    continue
                raise Unreadable from None
            except OSError:
                same = False
            if not same and f["role"] == "draft":   # 草稿就是给人改的：改过、删掉都不碍着文字
                (changed if os.path.exists(self.studio.folder(jid) / "text" / f["file"]) else gone).append(f["file"])
                continue
            if not same:
                return {"ok": True, "id": jid, "state": "failed", "code": "scan.artifact_changed", "error": "识别结果的文件在完成之后被改动或删除了：%s。请重新识别。" % f["file"]}
        # 原因会存进项目记录，所以只说第几份、第几页，不带文字，也不带文件名
        def some(rows, unit):
            return "、".join(map(str, rows[:12])) + (" 等 %d %s" % (len(rows), unit) if len(rows) > 12 else " " + unit)

        def places(key, whole="", on=""):
            """哪几页是这样。whole：整份都是时怎么说；on：只是几页时，后面跟什么。"""
            said = []
            for number, d in (enumerate(documents, 1) if documents else [(0, end)]):
                if d["state"] == "done" and d[key]:
                    said.append(("第 %d 份" % number if number else "") + (whole if whole and len(d[key]) == d["pages"] else ("第 " if not number else "的第 ") + some(d[key], "页") + on))
            return "；".join(said[:6]) + ("；等 %d 份" % len(said) if len(said) > 6 else "")
        lost = [n for n, d in enumerate(documents or (), 1) if d["state"] != "done"]
        rows = [(n, d["tables"]) for n, d in (enumerate(documents, 1) if documents else [(0, end)]) if "tables" in d]
        language = ((self.studio.job(jid) or {}).get("request") or {}).get("language", "zh") if rows else "zh"
        about, tables = drafted(rows, language) if rows else ([], None)
        other = " ".join(phrase(key, language, ", ".join(names)) for key, names in (("draft_changed", changed), ("draft_gone", gone), ("draft_busy", busy)) if names)
        if other:   # 核对和黄格说的是做好时的样子
            about = [{**c, "status": "not_checked", "reason": phrase("as_made", language)} if c["name"] in ("table_sums", "doubtful_cells") else c for c in about]
        # artifact_integrity 说的是每一个成品，而且它一旦 failed，如意会把读好的文字也当成坏的：草稿改过以后，分开说文字和草稿
        checks = [*([{"name": "text_integrity", "status": "passed"}, {"name": "draft_unchanged", "status": "failed" if changed or gone else "not_verified", "reason": other}] if other else [{"name": "artifact_integrity", "status": "passed"}]),
                  *([{"name": "every_file_read", **({"status": "failed", "reason": "第 " + some(lost, "份") + "没有读出来，其余的都读了。"} if lost else {"status": "passed"})}] if documents else []),
                  {"name": "every_page_read", **({"status": "failed", "reason": bad + "坏了，没有读出来。"} if (bad := places("badPages")) else {"status": "passed"})},
                  {"name": "text_found", **({"status": "failed", "reason": empty + "没有找到印刷的文字。可能是空白页、手写或照片太模糊。"} if (empty := places("emptyPages", "整个文件里", "上")) else {"status": "passed"})},
                  {"name": "doubtful_places", **({"status": "failed", "reason": "有 %d 处程序自己也拿不准，在%s。文字里标了 [?]，请对照原件。" % (end["toCheck"], places("checkPages"))} if end["toCheck"] else {"status": "passed"})},
                  {"name": "nothing_under_a_red_stamp", **({"status": "failed", "reason": stamped + "上有印章或彩笔盖在字上。下面的字可能读错，也可能漏掉，请对照原件。"} if (stamped := places("stampPages"))
                                                         else {"status": "not_checked", "reason": grey + "是黑白的，看不出哪里盖着章。"} if (grey := places("greyPages")) else {"status": "passed"})},
                  {"name": "text_accuracy", "status": "not_checked"}, {"name": "table_structure", "status": "not_checked"}]
        copies = {f["file"]: str(self.studio.folder(jid) / "text" / f["file"]) for f in end["files"] if f["role"] == "copy"}
        failed = [("第 %d 份：" % n if n else "") + d["copy"]["problem"] for n, d in (enumerate(documents, 1) if documents else [(0, end)]) if d.get("copy", {}).get("problem")]
        if copies or failed:
            checks.append({"name": "searchable_pdf", **({"status": "failed", "reason": "没有做出可搜索的副本。" + " ".join(failed[:6]) + (" 等 %d 份。" % len(failed) if len(failed) > 6 else "")} if failed else {"status": "passed"})})

        checks += about
        books = [str(self.studio.folder(jid) / "text" / f["file"]) for f in end["files"] if f["role"] == "draft" and f["file"] not in gone]

        def where(key):
            """同样的地方，写给模型看。"""
            rows = [(n, d[key][:20]) for n, d in (enumerate(documents, 1) if documents else [(0, end)]) if d["state"] == "done" and d[key]]
            return "; ".join(("file %d, " % n if n else "") + "pages " + ", ".join(map(str, numbers)) for n, numbers in rows[:20])
        hints = ["Read the text with scan_text" + (" (all files one after the other, or one of them with file)." if documents else "."),
                 "Files %s could not be read, documents says why: tell the user." % ", ".join(map(str, lost)) if lost else "",
                 "Nobody has checked it: tell the user to compare figures and names with the page, above all where [?] stands." + ("" if books or gone else " Tables are only lines of text."),
                 'Table drafts: %s. Say to the user in plain words, every time: "%s" Never call them finished, exact or checked, and before a person has compared them do not compute with them. '
                 'If the user named a folder, copy them there with file_copy; if that is refused, tell the user where they are.' % ("; ".join(books[:20]), phrase("draft", language)) if books else "",
                 'About the drafts: "%s" What this answer says about tables describes them as they were made. If the user corrected one, read the figures from the file itself.' % other if other else "",
                 "Some tables were not made, tables.notMade says where and why: tell the user." if tables and (tables["notMade"] or tables.get("problems")) else "",
                 'Tell the user this, too: "%s"' % tables["withoutTable"] if tables and "withoutTable" in tables else "",
                 "There are stamps on %s: print under them may be wrong or missing." % where("stampPages") if stamped else "",
                 "These already contain text of their own, file_read gives it exactly, prefer it there: %s." % where("textPages") if where("textPages") else "",
                 "Searchable copies that look like the originals: %s. If the user named a folder, copy them there with file_copy; if that is refused, tell the user where they are. Words found or copied in them are what the program read and can be wrong, above all figures." % "; ".join(list(copies.values())[:20]) if copies else "",
                 "An original has a digital signature: it is not valid in the copy, the original keeps it." if any(d.get("copy", {}).get("signed") for d in documents or [end]) else "",
                 "These pages already had words of their own, nothing was added to them in the copy: %s." % own if (own := "; ".join(("file %d, " % n if n else "") + "pages " + ", ".join(map(str, d["copy"]["own"][:20])) for n, d in list(enumerate(documents, 1) if documents else [(0, end)])[:20] if d.get("copy", {}).get("own"))) else "",
                 "No searchable copy: " + " ".join(failed[:6]) if failed else "",
                 "The files are in the work folder of the component: " + str(self.studio.root)]
        sources = [d["source"] for d in documents if d["state"] == "done"] if documents else [end["source"]]
        return {
            "ok": True, "id": jid, "state": "done", "files": [base + f["file"] for f in end["files"] if f["file"] not in gone],
            "result": {k: end[k] for k in ("pages", "lines", "characters", "figures", "toCheck")}, **({"documents": told(documents, self.studio.folder(jid))} if documents else {}), **({"tables": tables} if tables else {}),
            "hint": " ".join(h for h in hints if h),
            "rlink": {"schema": SCHEMA, "profile": PROFILE, "operation": "scan_read", "sources": [{"type": "document", "role": "source", **s} for s in sources],
                      "artifacts": [{"path": base + f["file"], **{k: v for k, v in f.items() if k != "file"}} for f in end["files"]], "checks": checks},
        }

    def cancel(self, args: dict) -> dict:
        jid = args.get("id")
        if (job := self.studio.job(jid)) is None:
            return {"ok": False, "code": "scan.unknown_job", "error": "没有这个编号的识别：%s" % str(jid)[:64]}
        if end := self.studio.end(jid):   # 有结局却读不出来，就在这里抛出去：不知道它做完没有，什么都不能删
            return self._clear(jid, end)
        checked(self.studio.folder(jid) / "cancel").touch()   # 工人看到它就退出，不管是哪个进程起的
        ahead = next((j for j in self.studio.waiting() if j == jid or not self.studio.cancelled(j)), jid)
        if ahead != jid and (self.studio.ended(jid) or not self.studio.texts(jid)):   # 前面还有别的作业，没轮到它：直接撤掉，不打扰正在做的那一个
            stopped = self.studio.withdraw(jid)   # 刚好已经有了结局的话，这一步什么也不做
        else:
            stopped = False
            self.stop_worker()   # 是自己起的就不用等它发现
        until = time.monotonic() + 4
        try:
            while not stopped and (end := self.studio.end(jid)) is None and time.monotonic() < until:
                with only_one(self.studio.lock) as mine:   # 没有工人了，才能把半截文字删干净
                    stopped = mine and self.studio.drop(jid)
                if not stopped:
                    time.sleep(.05)
        except Unreadable:   # 刚刚有了结局，还看不出是停下了还是做完了：不说停了，也不说什么都没删
            end = None
        finally:
            self._try_wake()   # 被停下的工人手里可能还有别的作业
        if stopped:   # 是这里亲手停下的，不用再去读
            return self._forgotten(jid) if job["request"].get("temporary") else {"ok": True, "id": jid, "state": "cancelled"}
        if end is None:
            return {"ok": True, "id": jid, "state": "cancelling"}
        if end.get("code") == "cleanup_blocked":
            return self.ended(jid, end)
        return self.ended(jid, end) if end["state"] == "cancelled" and not job["request"].get("temporary") else self._clear(jid, end)   # 就在这时候它自己结束了

    def _forgotten(self, jid: str) -> dict:
        """说好读一次就删的，停止就是删掉。"""
        return {"ok": True, "id": jid, "state": "cancelled"} if self.studio.vanish(jid) else {
            "ok": False, "id": jid, "code": "scan.text_kept", "error": "临时文件还没能删掉，稍后会重试。 / Temporary files remain. Cleanup will retry."}

    def _clear(self, jid: str, end: dict) -> dict:
        """停止一个已经结束的作业：成品不动，只清掉半截文字。没有、删掉了、没能删掉，是三种回答。"""
        if end.get("code") == "cleanup_blocked":
            if self.studio.forget(jid, end) == "stays":
                return self.ended(jid, end)
            end = {"state": "cancelled"}
            self.studio.finish(jid, end)
            return self._forgotten(jid) if (self.studio.job(jid) or {}).get("request", {}).get("temporary") else self.ended(jid, end)
        if (self.studio.job(jid) or {}).get("request", {}).get("temporary"):   # 说好不留的：不等人来取完了
            return self._forgotten(jid)
        text = self.studio.forget(jid, end)
        if text == "stays":
            return {"ok": False, "id": jid, "code": "scan.text_kept", "error": "临时文件还没能删掉，请稍后再次停止。 / Temporary files remain. Retry cancellation later."}
        if end["state"] == "done":
            now = self.ended(jid, end)
            return {**now, "note": "它已经读完了，读好的文字都留着。没读完的那几份留下的半截文字已经删掉。" if text == "gone" else "它已经读完了，文字都留着，没有需要停止的。"} if now["state"] == "done" else now   # 成品被用户自己删改过的话，不能说都留着
        return {**self.ended(jid, end), "note": "它已经结束了。留下的半截文字已经删掉。" if text == "gone" else "它已经结束了，没有需要停止的。"}

    def read(self, args: dict) -> dict:
        jid = args.get("id")
        status = self.status({"id": jid})
        if status.get("state") != "done":
            return status if not status["ok"] or status["state"] in ("failed", "cancelled") else {"ok": False, "code": "scan.not_ready", "error": "还没有读完，请先用 scan_status 查看进度。", "state": status["state"]}
        first, last, file = args.get("fromPage") or 0, args.get("toPage") or None, args.get("file") or None   # 用不上的数字，模型常会填 0
        have = read(self.studio.folder(jid) / "text" / "text.json")
        files = have.get("files") or [{"number": 1, "pages": have["pages"]}]
        if file and file > len(files):
            raise Refused("这次一共只有 %d 份文件。" % len(files))
        if len(files) > 1 and not file and (first or last is not None):
            raise Refused("这次读了 %d 份文件。要读某几页，请用 file 说明是第几份。" % len(files))
        numbers = [p["page"] for f in files if f["number"] == (file or 1) for p in f.get("pages", ())]
        if (first or last is not None) and not any(n >= first and (last is None or n <= last) for n in numbers):
            raise Refused("读过的页里没有这几页。读过的是第 %d 到第 %d 页。" % (numbers[0], numbers[-1]) if numbers else "这一份没有读出来，没有可以读的页。")
        rows = []   # next 数的是全文里的第几行，不是筛过以后的：下一次漏写了 fromPage 也接得上
        for f in files:
            if "name" in f:
                rows += [(f["number"], first, line) for line in [title(f["number"], f["name"]), *([missing(f)] if "problem" in f else []), ""]]
            for p in f.get("pages", ()):
                rows += [(f["number"], p["page"], line) for line in [heading(p), *body(p).split("\n"), ""]]
        rows = [(i, line) for i, (number, page, line) in enumerate(rows) if i >= (args.get("next") or 0) and file in (None, number) and page >= first and (last is None or page <= last)]
        if not rows:
            raise Refused("从 next 这里往后没有文字了。next 要用上一次返回的那个数。")
        lines, size = [], 0
        for _i, line in rows:
            if lines and size + len(line) > READ_LIMIT:
                break
            lines.append(line)
            size += len(line) + 1
        rest = rows[len(lines):]
        result = {"ok": True, "id": jid, "text": "\n".join(lines).strip("\n")}
        if rest:
            result.update(next=rest[0][0], left=len(rest))
        elif not (first or last or file) and (self.studio.job(jid) or {}).get("request", {}).get("temporary"):
            if not self.studio.vanish(jid):
                result.update(deletionPending=True, note="临时文件尚未删完，稍后会重试。 / Some temporary files remain. Cleanup will retry.")
        return result



def told(documents: list[dict], folder: Path | None = None) -> list[dict]:
    """一次交来的好几份各自怎样，file 是第几份。读到一半的那些字还在，才说可以接着做。"""
    def more(n, d):
        return waits(d["kept"], "这一份") if d.get("kept") and folder and (folder / "files" / str(n) / "log.jsonl").exists() else ""

    def copy(n, d):
        return {} if "copy" not in d else {"noSearchablePdf": d["copy"]["problem"]} if "problem" in d["copy"] else {"searchablePdf": "searchable-%d.pdf" % n}
    return [{"file": n, "name": d["name"], "state": d["state"], **({k: d[k] for k in ("pages", "toCheck")} | copy(n, d) if d["state"] == "done" else {"error": d["error"] + more(n, d)})}
            for n, d in enumerate(documents, 1)]


def waits(kept, what: str) -> str:
    return "已经读好的%s先留着：再交一次%s，会从那里接着做；不要了就停止它。" % ("部分" if kept is True else " %d 页" % kept, what)


def _again() -> list[str]:
    """用同样的办法再起一个自己。装好的组件从 <版本>/start.py 进来；sys.argv[0] 靠不住，runpy 会改它。"""
    entry = Path(__file__).resolve().parents[2] / "start.py"
    return [str(entry)] if entry.is_file() else ["-m", "ruyi_scan_text"]


_jobs = []


def tie(process) -> None:
    """服务没了，工人也跟着没：不在用户关掉如意以后继续占着处理器。"""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD), ("f", ctypes.c_size_t),
                    ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    if not _jobs:
        job, info = kernel.CreateJobObjectW(None, None), Extended()
        info.Basic.LimitFlags = 0x2000
        kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        _jobs.append(job)   # 句柄一直留着，进程结束时由系统关掉
    kernel.AssignProcessToJobObject(_jobs[0], int(process._handle))


# ── 协议 ─────────────────────────────────────────────────────────────────

class Server:
    def __init__(self, service: Service, source=None, sink=None):
        self.service, self.source, self.sink = service, source or sys.stdin.buffer, sink or sys.stdout.buffer
        self.pool, self.guard = ThreadPoolExecutor(8), threading.Lock()

    def send(self, value: dict) -> None:
        data = (json.dumps({"jsonrpc": "2.0", **value}, ensure_ascii=False) + "\n").encode("utf-8")
        with self.guard:
            self.sink.write(data)
            self.sink.flush()

    def call(self, params: dict) -> dict:
        name, args = params.get("name"), params.get("arguments") or {}
        tools = {"scan_read": self.service.recognise, "scan_status": self.service.status, "scan_cancel": self.service.cancel, "scan_text": self.service.read}
        if name not in tools or not isinstance(args, dict):
            raise KeyError(name)
        known = next(t for t in TOOLS if t["name"] == name)["inputSchema"]["properties"]
        try:
            if unknown := set(args) - set(known) - ({"path"} if name == "scan_read" else set()):   # 只有一个文件时写成 path 也认，不为这个退回去再问用户一次
                raise Refused("不认识的参数：%s" % "、".join(sorted(map(str, unknown))))
            for key, value in args.items():
                if known.get(key, {}).get("type") == "integer" and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                    raise Refused("%s 应是不小于 0 的整数。" % key)
            value = tools[name](args)
        except Refused as exc:
            value = {"ok": False, "code": "scan.refused", "executed": False, "error": str(exc)}
        except FileProblem as exc:
            value = {"ok": False, "code": "scan." + exc.code, "executed": False, "error": str(exc)}
        except Unreadable:
            value = {"ok": False, "code": "scan.busy", "error": "这次识别的文件现在读不出来，多半是别的程序（备份、同步、杀毒）正占着它。什么都没有删，请过一会儿再试。"}
        except OSError as exc:
            value = {"ok": False, "code": "scan.disk", "error": "读写文件失败：%s" % (exc.strerror or type(exc).__name__)}
        return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}], "isError": not value["ok"]}

    def answer(self, message: dict) -> None:
        method, params, key = message.get("method"), message.get("params") or {}, message["id"]
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                self.send({"id": key, "result": {"protocolVersion": asked if asked in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
                                                 "serverInfo": {"name": COMPONENT_ID, "title": "Scan text", "version": __version__}}})
            elif method == "tools/list":
                self.send({"id": key, "result": {"tools": TOOLS}})
            elif method == "tools/call":
                self.send({"id": key, "result": self.call(params)})
            elif method == "ping":
                self.send({"id": key, "result": {}})
            else:
                self.send({"id": key, "error": {"code": -32601, "message": "Unknown method"}})
        except KeyError as exc:
            self.send({"id": key, "error": {"code": -32602, "message": "Unknown tool: %s" % exc}})
        except Exception as exc:   # noqa: BLE001 - 一个请求出错不能带倒整个服务
            print("%s failed: %s" % (method, type(exc).__name__), file=sys.stderr, flush=True)
            self.send({"id": key, "error": {"code": -32603, "message": "Internal error: %s" % type(exc).__name__}})

    def run(self) -> int:
        for line in self.source:
            try:
                message = json.loads(line)
            except ValueError:
                self.send({"id": None, "error": {"code": -32700, "message": "Not JSON"}})
                continue
            if isinstance(message, dict) and "id" in message and "method" in message:
                if (message.get("params") or {}).get("name") == "scan_cancel":   # 等着状态的请求再多，停止也不排队
                    threading.Thread(target=self.answer, args=(message,), daemon=True).start()
                else:
                    self.pool.submit(self.answer, message)
        self.service.stop_worker()   # 对方关掉了输入：做到一半的留着，下次有人问起再接着做
        self.pool.shutdown(wait=False, cancel_futures=True)
        return 0
