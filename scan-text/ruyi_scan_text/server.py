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
from .export import body, heading
from .jobs import KEY, PROFILE, SCHEMA, Refused, Studio, Unreadable, digest, keyed, only_one, patiently, read
from .pages import MAX_PAGES, FileProblem, check_file, check_path, chosen, hold, open_pages

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
READ_LIMIT = 12000

ID = {"id": {"type": "string", "description": "The id that scan_read returned."}}
TOOLS = [
    {"name": "scan_read", "description":
        "Read the printed text of a scanned PDF, a photo or a picture on this computer (pdf, jpg, png, tiff, bmp, webp; up to %d pages at a time). Chinese, English, Japanese and other Latin scripts. "
        "Runs on the CPU, offline; the file never leaves the computer. Returns an id at once. The result is the text page by page in reading order, plus JSON with the place of every line and every figure. "
        "Uncertain places are marked [?]. Nobody has checked the text, so figures and names have to be compared with the page. No handwriting. Tables come as lines of text, without cells: do not rebuild a table from them. "
        "A PDF whose text can be selected needs no recognition: try file_read first. But a text layer that a scanner program wrote is itself only recognised and can be wrong. Read the text with scan_text." % MAX_PAGES,
     "inputSchema": {"type": "object", "required": ["path"], "additionalProperties": False, "properties": {
        "path": {"type": "string", "description": "Full path of one PDF or picture on this computer."},
        "pages": {"type": "string", "description": "Optional, such as 1-3,8. All pages if left out."},
        "idempotencyKey": {"type": "string", "description": "Optional. The same key with the same request returns the same job."}}}},
    {"name": "scan_status", "description": "How far a recognition is, or its files when it is done. Continues a job that was interrupted.",
     "inputSchema": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": {**ID,
        "waitSeconds": {"type": "integer", "minimum": 0, "maximum": 50, "description": "Wait up to this long for the end of the job. Default 0."}}}},
    {"name": "scan_cancel", "description": "Stop a recognition. Text that was already read is deleted, also what a failed job left behind. A finished result is not touched. scan.busy or scan.text_kept means that another program holds the files: ask again a little later.",
     "inputSchema": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": ID}},
    {"name": "scan_text", "description": "Read the text of a finished recognition, page by page. [?] marks what the program itself is not sure of. Long texts come in pieces: call again with the returned next.",
     "inputSchema": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": {**ID,
        "fromPage": {"type": "integer", "minimum": 1, "description": "Start with this page."},
        "toPage": {"type": "integer", "minimum": 1, "description": "Stop after this page."},
        "next": {"type": "integer", "minimum": 0, "description": "Where the last piece stopped."}}}},
]


class Service:
    def __init__(self, studio: Studio):
        self.studio, self.worker, self.guard = studio, None, threading.Lock()
        self.looking = False
        self.opening = threading.Lock()   # PDFium 不许几个线程同时用，一起交来几个文件时一个一个试开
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
            return (self.studio.folder(jid) / "log.jsonl").stat().st_size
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
        key, pages = args.get("idempotencyKey") or "", args.get("pages") or ""
        if not isinstance(key, str) or not isinstance(pages, str):
            raise Refused("pages 和 idempotencyKey 应是文字。")
        request = {"path": str(check_path(args.get("path"))), "pages": "".join(pages.split())}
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

    def status(self, args: dict) -> dict:
        jid = args.get("id")
        job = self.studio.job(jid)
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
        return {"ok": True, "id": jid, "state": "running", **{k: progress[k] for k in ("stage", "progress", "page", "pages") if progress.get(k) is not None}}

    def ended(self, jid: str, end: dict) -> dict:
        if end["state"] == "cancelled":
            return {"ok": True, "id": jid, "state": "cancelled"}
        if end["state"] == "failed":
            kept = end.get("kept") and (self.studio.folder(jid) / "log.jsonl").exists()
            more = "已经读好的%s先留着：再交一次同一个文件，会从那里接着做；不要了就停止它。" % ("部分" if end["kept"] is True else " %d 页" % end["kept"]) if kept else ""
            return {"ok": True, "id": jid, "state": "failed", "code": "scan." + end["code"], "error": end["error"] + more}
        base = "jobs/%s/text/" % jid
        for f in end["files"]:   # 每次回答「完成」之前都重新核对
            try:
                same = patiently(lambda path=self.studio.folder(jid) / "text" / f["file"]: digest(path), 2) == f["sha256"]
            except PermissionError:   # 被占着，不等于被改动了
                raise Unreadable from None
            except OSError:
                same = False
            if not same:
                return {"ok": True, "id": jid, "state": "failed", "code": "scan.artifact_changed", "error": "识别结果的文件在完成之后被改动或删除了：%s。请重新识别。" % f["file"]}
        def pages(numbers):   # 原因会存进项目记录，所以只说第几页，不带文字
            return "第 " + "、".join(map(str, numbers[:12])) + (" 等 %d 页" % len(numbers) if len(numbers) > 12 else " 页")
        checks = [{"name": "artifact_integrity", "status": "passed"},
                  {"name": "every_page_read", **({"status": "failed", "reason": pages(end["badPages"]) + "坏了，没有读出来。"} if end["badPages"] else {"status": "passed"})},
                  {"name": "text_found", **({"status": "failed", "reason": ("整个文件里" if len(end["emptyPages"]) == end["pages"] else pages(end["emptyPages"]) + "上") + "没有找到印刷的文字。可能是空白页、手写或照片太模糊。"} if end["emptyPages"] else {"status": "passed"})},
                  {"name": "doubtful_places", **({"status": "failed", "reason": "有 %d 处程序自己也拿不准，在%s。文字里标了 [?]，请对照原件。" % (end["toCheck"], pages(end["checkPages"]))} if end["toCheck"] else {"status": "passed"})},
                  {"name": "nothing_under_a_stamp", **({"status": "failed", "reason": pages(end["stampPages"]) + "上有印章或彩笔盖在字上。下面的字可能读错，也可能漏掉，请对照原件。"} if end["stampPages"]
                                                         else {"status": "not_checked", "reason": pages(end["greyPages"]) + "是黑白的，看不出哪里盖着章。"} if end["greyPages"] else {"status": "passed"})},
                  {"name": "text_accuracy", "status": "not_checked"}, {"name": "table_structure", "status": "not_checked"}]
        stamped = " There are stamps on pages %s: print under them may be wrong or missing." % ", ".join(map(str, end["stampPages"][:20])) if end["stampPages"] else ""
        already = " Pages %s already contain text of their own: file_read gives it exactly, prefer it there." % ", ".join(map(str, end["textPages"][:20])) if end["textPages"] else ""
        return {
            "ok": True, "id": jid, "state": "done", "files": [base + f["file"] for f in end["files"]],
            "result": {k: end[k] for k in ("pages", "lines", "characters", "figures", "toCheck")},
            "hint": "Read the text with scan_text. Nobody has checked it: tell the user to compare figures and names with the page, above all where [?] stands. Tables are only lines of text." + stamped + already
                    + " The files are in the work folder of the component: " + str(self.studio.root),
            "rlink": {"schema": SCHEMA, "profile": PROFILE, "operation": "scan_read", "sources": [{"type": "document", "role": "source", **end["source"]}],
                      "artifacts": [{"path": base + f["file"], **{k: v for k, v in f.items() if k != "file"}} for f in end["files"]], "checks": checks},
        }

    def cancel(self, args: dict) -> dict:
        jid = args.get("id")
        if self.studio.job(jid) is None:
            return {"ok": False, "code": "scan.unknown_job", "error": "没有这个编号的识别：%s" % str(jid)[:64]}
        if end := self.studio.end(jid):   # 有结局却读不出来，就在这里抛出去：不知道它做完没有，什么都不能删
            return self._clear(jid, end)
        (self.studio.folder(jid) / "cancel").touch()   # 工人看到它就退出，不管是哪个进程起的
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
            return {"ok": True, "id": jid, "state": "cancelled"}
        if end is None:
            return {"ok": True, "id": jid, "state": "cancelling"}
        return self.ended(jid, end) if end["state"] == "cancelled" else self._clear(jid, end)   # 就在这时候它自己结束了

    def _clear(self, jid: str, end: dict) -> dict:
        """停止一个已经结束的作业：成品不动，只清掉半截文字。没有、删掉了、没能删掉，是三种回答。"""
        text = self.studio.forget(jid, end)
        if end["state"] == "done":
            now = self.ended(jid, end)
            return {**now, "note": "它已经读完了，文字都留着，没有需要停止的。"} if now["state"] == "done" else now   # 成品被用户自己删改过的话，不能说都留着
        if text == "stays":
            return {"ok": False, "id": jid, "code": "scan.text_kept", "error": "这次识别没有做成，它留下的半截文字还没能删掉：别的程序（备份、同步、杀毒）正占着那个文件。请过一会儿再停止它一次。"}
        return {**self.ended(jid, end), "note": "它已经结束了。留下的半截文字已经删掉。" if text == "gone" else "它已经结束了，没有需要停止的。"}

    def read(self, args: dict) -> dict:
        jid = args.get("id")
        status = self.status({"id": jid})
        if status.get("state") != "done":
            return status if not status["ok"] or status["state"] in ("failed", "cancelled") else {"ok": False, "code": "scan.not_ready", "error": "还没有读完，请先用 scan_status 查看进度。", "state": status["state"]}
        first, last = args.get("fromPage") or 0, args.get("toPage")
        have = read(self.studio.folder(jid) / "text" / "text.json")["pages"]
        if not any(p["page"] >= first and (last is None or p["page"] <= last) for p in have):
            raise Refused("读过的页里没有这几页。读过的是第 %d 到第 %d 页。" % (have[0]["page"], have[-1]["page"]))
        rows = []   # next 数的是全文里的第几行，不是筛过以后的：下一次漏写了 fromPage 也接得上
        for p in have:
            rows += [(p["page"], line) for line in [heading(p), *body(p).split("\n"), ""]]
        rows = [(i, line) for i, (page, line) in enumerate(rows) if i >= (args.get("next") or 0) and page >= first and (last is None or page <= last)]
        lines, size = [], 0
        for _i, line in rows:
            if lines and size + len(line) > READ_LIMIT:
                break
            lines.append(line)
            size += len(line) + 1
        rest = rows[len(lines):]
        return {"ok": True, "id": jid, "text": "\n".join(lines).strip("\n"), **({"next": rest[0][0], "left": len(rest)} if rest else {})}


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
            if unknown := set(args) - set(known):
                raise Refused("不认识的参数：%s" % "、".join(sorted(map(str, unknown))))
            for key, value in args.items():
                if known[key]["type"] == "integer" and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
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
