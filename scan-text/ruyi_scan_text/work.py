"""工人进程：一次做一个作业，做完所有等着的就退出。

每读好一页就写进 log.jsonl 并落盘。进程没了，下一个工人从下一页接着读，做过的不重做。
有一个专门的线程盯着「停止」：看到就立刻退出，不等正在读的那一页。已经写下的文字由要求停止的那一方删掉（这里正打开着，删不了）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time
import traceback

from . import SEEN_BY, __version__
from .export import documents, save
from .jobs import Studio, digest, only_one, patiently, read_log, remove, rename, write
from .lines import arrange
from .pages import DPI, FileProblem, check_file, chosen, hold, open_pages
from .see import ModelError, make


class Changed(Exception):
    """文件在处理途中变了，已经读好的部分对不上了。"""


class Worker:
    def __init__(self, studio: Studio):
        self.studio, self.now, self.eyes = studio, None, None
        self.told, self.state = 0.0, {}
        self.guard = threading.Lock()   # 写结局和「停止」只能有一个先到

    def run(self) -> None:
        with only_one(self.studio.lock) as mine:
            if not mine:
                return
            threading.Thread(target=self._watch, daemon=True).start()
            stuck = set()   # 要停止、但文字正被别的程序占着删不掉的
            while waiting := self.studio.waiting():
                self.now = next((j for j in waiting if j not in stuck), None)
                if self.now is None:
                    time.sleep(1)
                    stuck.clear()
                elif self._one(self.now) is False:
                    stuck.add(self.now)
                self.now = None

    def _watch(self) -> None:
        while True:
            time.sleep(.3)
            jid = self.now
            if jid and self.studio.cancelled(jid):
                with self.guard:
                    if self.now == jid:
                        os._exit(0)   # 还有别的作业等着的话，下一个工人接着做

    def _tell(self, force=False, **more) -> None:
        self.state.update(more)
        if force or time.monotonic() - self.told > 1:
            self.told = time.monotonic()
            try:
                write(self.studio.folder(self.now) / "progress.json", self.state)
            except OSError:
                pass   # 只是给人看的进度，写不进去不能耽误正事

    def _one(self, jid: str):
        folder = self.studio.folder(jid)
        self.state = {}
        try:
            if self.studio.cancelled(jid):
                end = None
            else:
                end = self._begin(jid, folder, self.studio.job(jid)["request"])
        except Changed:
            end = {"state": "failed", "code": "source_changed", "error": "文件在处理途中被改动了，已经读好的部分对不上。请重新提交。"}
        except FileProblem as exc:
            end = {"state": "failed", "code": exc.code, "error": str(exc)}
        except ModelError as exc:
            end = {"state": "failed", "code": "model", "error": str(exc)}
        except MemoryError:
            end = {"state": "failed", "code": "memory", "error": "内存不够。请关掉一些程序再试。"}
        except PermissionError:
            end = {"state": "failed", "code": "disk", "error": "有文件一直被别的程序（备份、同步、杀毒）占着，没法接着做。请过一会儿再交一次。"}
        except OSError as exc:
            end = {"state": "failed", "code": "disk", "error": "读写文件失败（%s）。磁盘可能满了，或者文件所在的磁盘被拔掉了。" % (exc.strerror or type(exc).__name__).rstrip("。.")}
        except Exception as exc:   # noqa: BLE001 - 一个坏作业不能挡住后面的
            for f in traceback.extract_tb(exc.__traceback__)[-6:]:   # 只说在哪一行，不带路径和内容
                print("%s:%s %s" % (Path(f.filename).name, f.lineno, f.name), file=sys.stderr)
            end = {"state": "failed", "code": "internal", "error": "识别程序内部出错（%s）。" % type(exc).__name__}
        with self.guard:
            return self.studio.finish(jid, end) if end else self.studio.drop(jid)

    def _begin(self, jid: str, folder: Path, request: dict) -> dict:
        self._tell(True, stage="opening", progress=0)
        before = read_log(folder / "log.jsonl", 10)
        if before["end"] and self._placed(folder, before["end"]):   # 上次成品都写好了，只差最后记一笔
            return before["end"]
        with hold(check_file(request["path"])) as source:
            return self._read(jid, folder, request, before, source)

    def _read(self, jid: str, folder: Path, request: dict, before: dict, source) -> dict:
        def stamp_of(info):
            return {"bytes": info.st_size, "mtimeNs": info.st_mtime_ns}
        stamp = stamp_of(os.fstat(source.fileno()))
        head, rows, until = before["head"], before["rows"], before["until"]
        log = patiently(lambda: open(folder / "log.jsonl", "a", encoding="utf-8", newline="\n"), 10)
        try:
            def note(value):
                log.write(json.dumps(value, ensure_ascii=False) + "\n")
                log.flush()
                os.fsync(log.fileno())
            if not head:
                head = {"sha256": digest(source), **stamp, "by": SEEN_BY}
                old = self.studio.leftovers(jid, head)
                if old:
                    rows, until = old[0][0]["rows"], old[0][0]["until"]
                note({**head, "read": rows, "until": until})
                for _log, spent in old:
                    remove(spent)
            elif {k: head[k] for k in stamp} != stamp and digest(source) != head["sha256"]:
                raise Changed
            book = open_pages(source)
            try:
                wanted = chosen(request["pages"], book.count)
                self._tell(True, stage="loading", pages=len(wanted), page=until, progress=round(until / len(wanted), 3))
                if until < len(wanted) and self.eyes is None:   # 下一个作业接着用，不重新载入
                    self.eyes = make()
                for at in range(until, len(wanted)):
                    self._tell(True, stage="reading", page=at + 1, progress=round(at / len(wanted), 3))
                    page = {"page": wanted[at], "lines": []}
                    try:
                        image = book.page(wanted[at])
                    except FileProblem as exc:
                        if len(wanted) == 1:
                            raise
                        check_file(request["path"])   # 磁盘被拔掉也可能这样报：那就停在这里，插回来再接着做
                        page["problem"] = str(exc)
                    else:
                        found = self.eyes.page(image)
                        page = {"page": wanted[at], "size": list(image.size), "turned": found["turned"], "tilt": round(found["tilt"], 1), "stamps": found.get("stamps", 0), "colour": found.get("colour", True), "hasText": book.has_text(wanted[at]), "lines": arrange(found)}
                    rows.append(page)
                    note({"read": [page], "until": at + 1})
            finally:
                book.close()
        finally:
            log.close()
        if stamp_of(os.fstat(source.fileno())) != stamp and digest(source) != head["sha256"]:   # 看的是一直开着的那个文件，改名、移走都不要紧
            raise Changed
        if all(p.get("problem") for p in rows):
            raise FileProblem("damaged", "这几页都坏了，一页也没有读出来。")
        self._tell(True, stage="writing", progress=.99)
        return self._deliver(folder, head, rows)

    @staticmethod
    def _placed(folder: Path, end: dict) -> bool:
        """成品是不是完好地在那里。还在临时名字下的话，放到位。"""
        def whole(place):
            try:
                return all(patiently(lambda path=place / f["file"]: digest(path), 10) == f["sha256"] for f in end["files"])
            except OSError:
                return False
        if whole(folder / "text"):
            return True
        if not whole(folder / "text.tmp"):
            return False
        shutil.rmtree(folder / "text", ignore_errors=True)
        rename(folder / "text.tmp", folder / "text")
        return True

    def _deliver(self, folder: Path, head: dict, rows: list[dict]) -> dict:
        for name in ("text.tmp", "text"):
            shutil.rmtree(folder / name, ignore_errors=True)
        (folder / "text.tmp").mkdir()
        about = {"component": "scan-text " + __version__, "models": "PP-OCRv6 small", "dpi": DPI, "sourceSha256": head["sha256"]}
        files = save(folder / "text.tmp", documents(rows, about))
        lines = [(p["page"], line) for p in rows for line in p["lines"]]
        end = {"state": "done", "files": files, "source": {"sha256": head["sha256"], "bytes": head["bytes"]}, "pages": len(rows), "lines": len(lines),
               "characters": sum(len(line["text"]) for _n, line in lines), "figures": sum(len(line.get("figures", ())) for _n, line in lines),
               "toCheck": sum("check" in line for _n, line in lines), "checkPages": sorted({n for n, line in lines if "check" in line}),
               "stampPages": [p["page"] for p in rows if p.get("stamps")], "greyPages": [p["page"] for p in rows if p["lines"] and not p.get("colour")], "badPages": [p["page"] for p in rows if p.get("problem")], "emptyPages": [p["page"] for p in rows if not p["lines"] and not p.get("problem")],
               "textPages": [p["page"] for p in rows if p.get("hasText")]}
        with patiently(lambda: open(folder / "log.jsonl", "a", encoding="utf-8", newline="\n"), 10) as log:   # 先记下「写好了」再放到位，这时断电也不用重来
            log.write(json.dumps({"end": end}, ensure_ascii=False) + "\n")
            log.flush()
            os.fsync(log.fileno())
        rename(folder / "text.tmp", folder / "text")
        for _log, spent in self.studio.leftovers(folder.name, head):   # 接手到一半断过电的话，那边可能还留着一份
            remove(spent)
        return end


def main(studio: Studio) -> int:
    Worker(studio).run()
    return 0
