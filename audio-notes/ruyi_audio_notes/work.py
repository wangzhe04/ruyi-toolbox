"""工人进程：一次做一个作业，做完所有等着的就退出。

每转好一段话就写进 log.jsonl 并落盘。进程没了，下一个工人从最后写下的位置接着听，做过的不重做。
有一个专门的线程盯着「停止」：看到就立刻退出，不等正在算的那一句。已经写下的文字由要求停止的那一方删掉（这里正打开着，删不了）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback

from .cleanup import checked, remove_tree
from . import HEARD_BY, __version__, listen
from .export import documents, save
from .jobs import Studio, digest, only_one, patiently, read_log, remove, rename, write
from .sound import MAX_MS, NOTHING, RATE, SoundError, check_file, hold, open_sound


class Changed(Exception):
    """录音在处理途中变了，已经转好的部分对不上了。"""


class Worker:
    def __init__(self, studio: Studio):
        self.studio, self.now = studio, None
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
                end = self._transcribe(jid, folder, self.studio.job(jid)["request"])
        except Changed:
            end = {"state": "failed", "code": "source_changed", "error": "录音文件在处理途中被改动了，已经转好的部分对不上。请重新提交。"}
        except SoundError as exc:
            end = {"state": "failed", "code": exc.code, "error": str(exc)}
        except MemoryError:
            end = {"state": "failed", "code": "memory", "error": "内存不够。请关掉一些程序再试。"}
        except PermissionError:
            end = {"state": "failed", "code": "disk", "error": "有文件一直被别的程序（备份、同步、杀毒）占着，没法接着做。请过一会儿再交一次。"}
        except OSError as exc:
            end = {"state": "failed", "code": "disk", "error": "读写文件失败（%s）。磁盘可能满了，或者录音所在的磁盘被拔掉了。" % (exc.strerror or type(exc).__name__).rstrip("。.")}
        except Exception as exc:   # noqa: BLE001 - 一个坏作业不能挡住后面的
            for f in traceback.extract_tb(exc.__traceback__)[-6:]:   # 只说在哪一行，不带路径和内容
                print("%s:%s %s" % (Path(f.filename).name, f.lineno, f.name), file=sys.stderr)
            end = {"state": "failed", "code": "internal", "error": "转写程序内部出错（%s）。" % type(exc).__name__}
        with self.guard:
            return self.studio.finish(jid, end) if end else self.studio.drop(jid)

    def _transcribe(self, jid: str, folder: Path, request: dict) -> dict:
        self._tell(True, stage="reading", progress=0)
        before = read_log(folder / "log.jsonl", 10)
        if before["end"] and self._placed(folder, before["end"]):   # 上次成品都写好了，只差最后记一笔
            return before["end"]
        with hold(check_file(request["path"])) as source:
            return self._listen(jid, folder, request, before, source)

    def _listen(self, jid: str, folder: Path, request: dict, before: dict, source) -> dict:
        def stamp_of(info):
            return {"bytes": info.st_size, "mtimeNs": info.st_mtime_ns}
        mine = os.fstat(source.fileno())
        stamp = stamp_of(mine)
        head, rows, until, broken = before["head"], before["rows"], before["until"], False
        log = patiently(lambda: open(checked(folder / "log.jsonl"), "a", encoding="utf-8", newline="\n"), 10)
        try:
            def note(value):
                log.write(json.dumps(value, ensure_ascii=False) + "\n")
                log.flush()
                os.fsync(log.fileno())
            if not head:
                head = {"sha256": digest(source), **stamp, "by": HEARD_BY}
                old = self.studio.leftovers(jid, head)
                if old:
                    rows, until = old[0][0]["rows"], old[0][0]["until"]
                note({**head, "said": rows, "until": until})
                for _log, spent in old:
                    remove(spent)
            elif {k: head[k] for k in stamp} != stamp and digest(source) != head["sha256"]:
                raise Changed
            sound = open_sound(Path(request["path"]))
            try:
                if not os.path.samestat(os.stat(request["path"]), mine):   # 就在这一瞬间换成了别的文件
                    raise Changed
                total = sound.duration_ms
                if total and total > MAX_MS:
                    raise SoundError("too_long", "这段录音有 %d 分钟，一次最多两小时。请先分成几段。" % (total // 60000))
                self._tell(True, stage="loading", durationMs=total)
                ears = listen.make(request["language"])
                heard = base = until   # 单位都是采样点；base 是这一次从哪里开始听
                noted = until

                def take(found):
                    nonlocal noted
                    for group in found:   # 一段话里的几句一次写下：只写了一半的话，接着做时要么少一句，要么多一句
                        said = [{"startMs": (base + a) * 1000 // RATE, "endMs": (base + b) * 1000 // RATE, "text": text, "language": language} for a, b, text, language in group]
                        noted = base + ears.quiet_until
                        note({"said": said, "until": noted})
                        rows.extend(said)
                skip, blocks = until, sound.blocks()
                while True:
                    try:
                        block = next(blocks, None)
                    except SoundError as exc:
                        if exc.code != "damaged" or not heard:
                            raise
                        check_file(request["path"])   # 磁盘被拔掉也可能这样报：那就停在这里，插回来再接着做
                        broken = True   # 文件从这里起坏了：前面的照样交出去，并说明只读到哪里
                        break
                    if block is None:
                        break
                    if skip >= len(block):   # 上次已经听过的：解码要从头来，识别不用
                        skip -= len(block)
                        continue
                    if skip:
                        block, skip = block[skip:], 0
                    heard += len(block)
                    if heard * 1000 // RATE > MAX_MS:
                        raise SoundError("too_long", "这段录音超过两小时。请先分成几段。")
                    take(ears.feed(block))
                    if base + ears.quiet_until - noted > 60 * RATE:   # 长时间没人说话也要留下记号
                        noted = base + ears.quiet_until
                        note({"until": noted})
                    self._tell(stage="transcribing", progress=round(min(.99, heard * 1000 / RATE / total), 3) if total else 0, positionMs=heard * 1000 // RATE, sentences=len(rows))
                take(ears.close())
            finally:
                sound.close()
        finally:
            log.close()
        if stamp_of(os.fstat(source.fileno())) != stamp and digest(source) != head["sha256"]:   # 看的是一直开着的那个文件，改名、移走都不要紧
            raise Changed
        length = heard * 1000 // RATE
        if not length:
            raise SoundError("empty", NOTHING)
        self._tell(True, stage="writing", progress=.99)
        return self._deliver(folder, request, head, rows, length, sound.stated_ms, broken, sound.hole)

    @staticmethod
    def _placed(folder: Path, end: dict) -> bool:
        """成品是不是完好地在那里。还在临时名字下的话，放到位。"""
        def whole(place):
            try:
                return all(patiently(lambda path=place / f["file"]: digest(path), 10) == f["sha256"] for f in end["files"])
            except OSError:
                return False
        if whole(folder / "notes"):
            return True
        if not whole(folder / "notes.tmp"):
            return False
        remove_tree(folder / "notes")
        rename(folder / "notes.tmp", folder / "notes")
        return True

    def _deliver(self, folder: Path, request: dict, head: dict, rows: list[dict], length: int, total, broken: bool, hole: bool) -> dict:
        for name in ("notes.tmp", "notes"):
            remove_tree(folder / name)
        checked(folder / "notes.tmp").mkdir()
        spoken = {}
        for r in rows:
            spoken[r["language"]] = spoken.get(r["language"], 0) + r["endMs"] - r["startMs"]
        about = {"component": "audio-notes " + __version__, "model": "SenseVoiceSmall", "language": request["language"], "audioSha256": head["sha256"]}
        files = save(folder / "notes.tmp", documents([{k: r[k] for k in ("startMs", "endMs", "text", "language")} for r in rows], length, about))
        short = broken or bool(total) and length < total - max(2000, total // 100)
        end = {"state": "done", "files": files, "source": {"sha256": head["sha256"], "bytes": head["bytes"]}, "durationMs": length, "sentences": len(rows),
               "speechMs": sum(r["endMs"] - r["startMs"] for r in rows), "characters": sum(len(r["text"]) for r in rows),
               "languages": sorted((k for k in spoken if k), key=lambda k: -spoken[k]), "short": short, "broken": broken, "hole": hole, "expectedMs": total,
               "spans": [[r["startMs"], r["endMs"]] for r in rows]}
        with patiently(lambda: open(checked(folder / "log.jsonl"), "a", encoding="utf-8", newline="\n"), 10) as log:   # 先记下「写好了」再放到位，这时断电也不用重来
            log.write(json.dumps({"end": end}, ensure_ascii=False) + "\n")
            log.flush()
            os.fsync(log.fileno())
        rename(folder / "notes.tmp", folder / "notes")
        for _log, spent in self.studio.leftovers(folder.name, head):   # 接手到一半断过电的话，那边可能还留着一份
            remove(spent)
        return end


def main(studio: Studio) -> int:
    Worker(studio).run()
    return 0
