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

from . import SEEN_BY, TABLES_BY, __version__, draft, searchable, tables
from .export import documents, save
from .jobs import RETRY, Studio, digest, only_one, patiently, read, read_log, remove, rename, write
from .lines import arrange
from .pages import DPI, FileProblem, check_file, chosen, hold, open_pages
from .see import ModelError, make


EXTRAS = {"copy": "copy", "draft": "tables"}   # 文字以外的成品：文件说明里的 role -> 结局里说它的那一项


class Changed(Exception):
    """文件在处理途中变了，已经读好的部分对不上了。"""


class Worker:
    def __init__(self, studio: Studio):
        self.studio, self.now, self.eyes = studio, None, None
        self.told, self.state = 0.0, {}
        self.part = None   # 好几份里正在做的这一份：(第几份, 一共几份, 前面几份有几页, 这一份几页, 一共几页)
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
        if self.part:
            number, count, before, own, total = self.part
            page = before + more["page"] if "page" in more else max(before, self.state.get("page", 0))
            more = {**{k: v for k, v in more.items() if k == "stage"}, "file": number, "fileCount": count, "pages": total, "page": min(total, page),
                    "progress": round(min(.99, (before + own * more.get("progress", 0)) / total), 3)}
        self.state.update(more)
        if force or time.monotonic() - self.told > 1:
            self.told = time.monotonic()
            try:
                write(self.studio.folder(self.now) / "progress.json", self.state)
            except OSError:
                pass   # 只是给人看的进度，写不进去不能耽误正事

    def _one(self, jid: str):
        self.state, self.part, end = {}, None, None
        if not self.studio.cancelled(jid):
            end = self._ending(lambda: self._start(jid))
        with self.guard:
            return self.studio.finish(jid, end) if end else self.studio.drop(jid)

    def _start(self, jid: str) -> dict:
        job = self.studio.job(jid)
        return self._several(jid, job["files"], job["request"]) if "files" in job else self._begin(jid, job["request"])

    def _ending(self, do) -> dict:
        """做完它。出了什么错都变成一个写得下来的结局。"""
        try:
            return do()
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
        return end

    def _several(self, jid: str, files: list[dict], request: dict) -> dict:
        """一次交来的好几份：一份一份做，每份有自己的结局，一份没做成不耽误别的。断电后，做完的不重做，做到一半的接着做。"""
        folder, total, before = self.studio.folder(jid), sum(f.get("pages", 0) for f in files), 0
        done = read_log(folder / "log.jsonl", 10)["end"]
        if done and self._placed(folder, done):
            return done
        ends = []
        for number, file in enumerate(files, 1):
            name = "%s/files/%d" % (jid, number)
            end = {"state": "failed", "code": file["code"], "error": file["error"]} if "error" in file else read(self.studio.folder(name) / "end.json", 10)
            if end is None:
                self.part = (number, len(files), before, file["pages"], total)
                if self.eyes is None:   # 先载入：载入时倒下，怪不到这一份头上。服务看的是 stage
                    self._tell(True, stage="loading")
                    self.eyes = make()
                self.studio.folder(name).mkdir(parents=True, exist_ok=True)
                if (self.studio.folder(name) / "skip").exists():   # 服务看到它让工人倒下了两次
                    end = {"state": "failed", "code": "worker", "error": "识别程序在这个文件上连着两次没有正常运行。请把它另存为图片，单独再试。"}
                else:
                    end = self._ending(lambda n=name, f=file: self._begin(n, {**request, "path": f["path"], "pages": ""}))
                write(self.studio.folder(name) / "end.json", end, 10)   # 读好的每一页都还在它的记录里，整个作业有了结局才清
            ends.append(end)
            before += file.get("pages", 0)
        self._tell(True, stage="writing", progress=1)
        self.part = None
        return self._bind(jid, files, ends)

    def _bind(self, jid: str, files: list[dict], ends: list[dict]) -> dict:
        """每份都有了结局：合成一份成品。"""
        folder, content, rows = self.studio.folder(jid), [], []
        for number, (file, end) in enumerate(zip(files, ends), 1):
            name, part = Path(file["path"]).name, folder / "files" / str(number)
            if end["state"] == "done" and not self._placed(part, end):
                core = [f for f in end["files"] if f["role"] not in EXTRAS]
                if core and self._placed(part, {"files": core}):
                    original = end["files"]
                    ends[number - 1] = end = {**end, "files": core}
                    for f in original:
                        if f["role"] not in EXTRAS:
                            continue
                        if self._placed(part, {"files": [*core, f]}):
                            core.append(f)
                        else:
                            end[EXTRAS[f["role"]]] = {"problem": "它在合起来之前被改动或删除了。请单独再交一次。"}
            if end["state"] == "done" and not self._placed(part, end):
                end = {"state": "failed", "code": "artifact_changed", "error": "它的识别结果在合起来之前被改动或删除了。请单独再交一次。"}
            if end["state"] == "done":
                content.append({"number": number, "name": name, "sourceSha256": end["source"]["sha256"], "pages": read(part / "text" / "text.json", 10)["pages"]})
                rows.append({"name": name, **{k: v for k, v in end.items() if k != "files"}})
            else:
                content.append({"number": number, "name": name, "problem": end["error"]})
                rows.append({"name": name, **{k: end[k] for k in ("state", "code", "error")}})
        good = [r for r in rows if r["state"] == "done"]
        if not good:
            code = next((r["code"] for r in rows if r["code"] in RETRY), rows[0]["code"])   # 有一份以后还能接着做，读好的就都留着
            return {"state": "failed", "code": code, "error": "这 %d 份文件都没有读出来。第一份：%s" % (len(rows), rows[0]["error"]), "documents": rows}
        end = {"state": "done", "documents": rows, **{k: sum(r[k] for r in good) for k in ("pages", "lines", "characters", "figures", "toCheck")}}

        def gather(place: Path):
            """各份的副本和表格放到一起。原处的那份先留着：这时断电，还要靠它重来。"""
            found = []
            for number, (one, row) in enumerate(zip(ends, rows), 1):
                for f in one.get("files", ()) if row["state"] == "done" else ():
                    if f["role"] in EXTRAS:
                        old = folder / "files" / str(number) / "text" / f["file"]
                        name = "%s-%d%s" % (old.stem, number, old.suffix)
                        try:
                            try:
                                os.link(old, place / name)
                            except OSError:
                                shutil.copyfile(old, place / name)
                        except OSError:   # 多半是磁盘满了：少的只是这一样
                            remove(place / name)
                            row[EXTRAS[f["role"]]] = {"problem": "放好它的时候磁盘满了，或者它正被别的程序占着。请单独再交一次。"}
                            continue
                        found.append({**f, "file": name, "name": "%s（第 %d 份）" % (f["name"], number)})
            return found, {}
        return self._put(folder, {"files": content}, {}, end, gather)

    def _begin(self, jid: str, request: dict) -> dict:
        folder = self.studio.folder(jid)
        self._tell(True, stage="opening", progress=0)
        before = read_log(folder / "log.jsonl", 10)
        if before["end"] and self._placed(folder, before["end"]):   # 上次成品都写好了，只差最后记一笔
            return before["end"]
        with hold(check_file(request["path"])) as source:
            try:
                return self._read(jid, folder, request, before, source)
            except Changed:   # 旧内容的那几页，新内容接不上，留着没有用
                remove(folder / "log.jsonl")
                raise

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
                head = {"sha256": digest(source), **stamp, "by": SEEN_BY + ("+tables-" + TABLES_BY if request.get("tableDraft") else "")}   # 带表格读的和不带的，互相接不上
                old = [] if request.get("temporary") else self.studio.leftovers(jid, head, request["pages"])   # 读一次就删的，不能把用户留着的那几页接走一起删掉
                if old:
                    rows, until = old[0][0]["rows"], old[0][0]["until"]
                note({**head, "read": rows, "until": until})
                for _log, spent in old:
                    self.studio.spend(spent)
            elif {k: head[k] for k in stamp} != stamp and digest(source) != head["sha256"]:
                raise Changed
            book = open_pages(source)
            try:
                wanted = chosen(request["pages"], book.count)
                drafted = bool(request.get("tableDraft"))
                partial = {}
                if not until and (drafted or request.get("searchablePdf")) and (known := self.studio.finished(head["sha256"], TABLES_BY if drafted else SEEN_BY, DPI, wanted, "tables" if drafted else "", partial)):   # 读完以后才想要副本：不用再读一遍
                    rows, until = [{k: v for k, v in page.items() if drafted or k != "tables"} for page in known], len(wanted)
                    note({"read": rows, "until": until})
                self._tell(True, stage="loading" if until < len(wanted) and self.eyes is None else "reading", pages=len(wanted), page=until, progress=round(until / len(wanted), 3))
                if until < len(wanted) and self.eyes is None:   # 下一个作业接着用，不重新载入
                    self.eyes = make()
                for at in range(until, len(wanted)):
                    self._tell(True, stage="reading", page=at + 1, progress=round(at / len(wanted), 3))
                    if wanted[at] in partial:
                        rows.append(partial[wanted[at]])
                        note({"read": rows[-1:], "until": at + 1})
                        continue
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
                        if drafted:
                            page["tables"] = tables.read(self.eyes, image, found)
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
        end = self._put(folder, {"pages": rows}, {"sourceSha256": head["sha256"]}, {"state": "done", "source": {"sha256": head["sha256"], "bytes": head["bytes"]}, **facts(rows)},
                        lambda place: self._extras(folder, place, source, rows, request))
        for _log, spent in [] if request.get("temporary") else self.studio.leftovers(jid, head, request["pages"]):   # 接手到一半断过电的话，那边可能还留着一份
            self.studio.spend(spent)
        return end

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

    def _extras(self, folder: Path, place: Path, source, rows: list[dict], request: dict):
        """用户另外要的：可搜索的副本、表格的草稿。回 (文件, 写进结局的话)。"""
        def copy(out):
            made = searchable.make(source, rows, out)
            searchable.check(source, out, rows, made)
            return {**({"signed": True} if made["signed"] else {}), **({"own": made["had"]} if made["had"] else {})}

        def sheets(out):
            book = open_pages(source)
            try:
                return draft.write(out, rows, book.page, request.get("language", "zh"))
            finally:
                book.close()
        files, said = [], {}
        for wish, role, name, title, what, do in (("searchablePdf", "copy", "searchable.pdf", "可搜索的 PDF", "副本", copy), ("tableDraft", "draft", "tables-draft.xlsx", "表格草稿", "表格", sheets)):
            if request.get(wish):
                about, said[EXTRAS[role]] = self._extra(folder, place, name, what, do)
                files += [{**about, "role": role, "type": "document" + Path(name).suffix, "name": title}] if about else []
        return files, said

    def _extra(self, folder: Path, place: Path, name: str, what: str, do):
        """做一样另外要的东西，回 (文件的说明或 None, 写进结局的话)。做不了就说为什么：文字已经读好了，不能因为它没有了。"""
        making, tries = folder / "copy.tmp", folder / ("making-" + Path(name).stem)   # 做的时候倒下过几次。断电也算，所以给两次机会
        out = making / name   # 另放一处：没做成的那份要是被别的程序占着，不能挡住文字
        count = tries.stat().st_size if tries.exists() else 0
        try:
            if count >= 2:
                raise searchable.CopyProblem("做%s的时候，程序连着两次没有正常运行。" % what)
            tries.write_bytes(b"." * (count + 1))
            shutil.rmtree(making, ignore_errors=True)
            making.mkdir(exist_ok=True)
            self._tell(True, stage="copying", progress=.99)
            words = do(out)
            if not out.exists():   # 一张表也没有
                remove(tries)
                return None, words
            with open(out, "rb") as fh:
                sha256 = digest(fh)
            patiently(lambda: os.replace(out, place / name), 10)
            remove(tries)
            return {"file": name, "bytes": (place / name).stat().st_size, "sha256": sha256}, words
        except searchable.CopyProblem as exc:
            said = str(exc)
        except MemoryError:
            said = "做%s的内存不够。" % what
        except OSError:
            said = "写%s失败了，磁盘可能满了。" % what
        except Exception as exc:   # noqa: BLE001 - 什么毛病都不能连累文字
            print("%s failed: %s" % (name, type(exc).__name__), file=sys.stderr, flush=True)
            said = "做%s的程序内部出错（%s）。" % (what, type(exc).__name__)
        finally:
            shutil.rmtree(making, ignore_errors=True)
        return None, {"problem": said}

    def _put(self, folder: Path, content: dict, more: dict, end: dict, add=None) -> dict:
        """写出成品，整个文件夹一次放到位。add(文件夹) 再放进别的文件，回 (它们的说明, 写进结局的话)。"""
        for name in ("text.tmp", "text"):
            shutil.rmtree(folder / name, ignore_errors=True)
        (folder / "text.tmp").mkdir()
        about = {"component": "scan-text " + __version__, "models": "PP-OCRv6 small", "dpi": DPI, **more}
        try:
            if any("tables" in page for f in content.get("files", [content]) for page in f.get("pages", ())):
                about["tablesBy"] = TABLES_BY
            files = save(folder / "text.tmp", documents(content, about))
            others, said = add(folder / "text.tmp") if add else ([], {})
            end = {**end, "files": files + others, **said}
        except OSError:   # 磁盘满了：半份成品不留，读好的页还在记录里
            shutil.rmtree(folder / "text.tmp", ignore_errors=True)
            raise
        with patiently(lambda: open(folder / "log.jsonl", "a", encoding="utf-8", newline="\n"), 10) as log:   # 先记下「写好了」再放到位，这时断电也不用重来
            log.write(json.dumps({"end": end}, ensure_ascii=False) + "\n")
            log.flush()
            os.fsync(log.fileno())
        rename(folder / "text.tmp", folder / "text")
        for tries in folder.glob("making-*"):
            remove(tries)
        return end


def facts(rows: list[dict]) -> dict:
    """读出了多少，哪几页要当心。"""
    lines = [(p["page"], line) for p in rows for line in p["lines"]]
    return {"pages": len(rows), "lines": len(lines), "characters": sum(len(line["text"]) for _n, line in lines), "figures": sum(len(line.get("figures", ())) for _n, line in lines),
            "toCheck": sum("check" in line for _n, line in lines), "checkPages": sorted({n for n, line in lines if "check" in line}),
            "stampPages": [p["page"] for p in rows if p.get("stamps")], "greyPages": [p["page"] for p in rows if p["lines"] and not p.get("colour")], "badPages": [p["page"] for p in rows if p.get("problem")],
            "emptyPages": [p["page"] for p in rows if not p["lines"] and not p.get("problem")], "textPages": [p["page"] for p in rows if p.get("hasText")]}


def main(studio: Studio) -> int:
    Worker(studio).run()
    return 0
