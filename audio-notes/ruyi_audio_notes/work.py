"""工人进程：一次做一个作业，做完所有等着的就退出。

每转好一句就写进 log.jsonl 并落盘。进程没了，下一个工人从最后写下的位置接着听，做过的不重做。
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

from . import __version__, listen
from .export import documents, save
from .jobs import Studio, digest, only_one, write
from .sound import MAX_MS, RATE, SoundError, check_file, open_sound


class Changed(Exception):
    """录音在处理途中变了，已经转好的部分对不上了。"""


def read_log(path: Path) -> tuple[dict, list[dict], int]:
    """(开头那行, 已经转好的句子, 听到哪个采样点)。最后一行没写完整就不要它，并从文件里去掉。"""
    head, rows, until, good = {}, [], 0, 0
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return head, rows, until
    for line in data.splitlines(keepends=True):
        try:
            value = json.loads(line) if line.endswith(b"\n") else None
        except ValueError:
            value = None
        if not isinstance(value, dict):
            break
        good += len(line)
        if "sha256" in value:
            head = value
        elif "text" in value:
            rows.append(value)
        until = max(until, value.get("until", 0))
    if good < len(data):
        with open(path, "r+b") as fh:
            fh.truncate(good)
    return head, rows, until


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
            while waiting := self.studio.waiting():
                self.now = waiting[0]
                self._one(self.now)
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
            write(self.studio.folder(self.now) / "progress.json", self.state)

    def _one(self, jid: str) -> None:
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
        except OSError as exc:
            end = {"state": "failed", "code": "disk", "error": "读写文件失败：%s。磁盘可能满了，或者录音所在的磁盘被拔掉了。" % (exc.strerror or type(exc).__name__)}
        except Exception as exc:   # noqa: BLE001 - 一个坏作业不能挡住后面的
            traceback.print_exc(file=sys.stderr)
            end = {"state": "failed", "code": "internal", "error": "转写时出错：%s" % str(exc)[:200]}
        with self.guard:
            self.studio.finish(jid, end) if end else self.studio.drop(jid)

    def _transcribe(self, jid: str, folder: Path, request: dict) -> dict:
        self._tell(True, stage="reading", progress=0)
        source = check_file(request["path"])
        info = source.stat()
        stamp = {"bytes": info.st_size, "mtimeNs": info.st_mtime_ns}
        head, rows, until = read_log(folder / "log.jsonl")
        log = open(folder / "log.jsonl", "a", encoding="utf-8", newline="\n")
        try:
            def note(value):
                log.write(json.dumps(value, ensure_ascii=False) + "\n")
                log.flush()
                os.fsync(log.fileno())
            if not head:
                rows, until = [], 0
                head = {"sha256": digest(source), **stamp}
                note(head)
            elif {k: head[k] for k in stamp} != stamp and digest(source) != head["sha256"]:
                raise Changed
            sound = open_sound(source)
            try:
                total = sound.duration_ms
                if total and total > MAX_MS:
                    raise SoundError("too_long", "这段录音有 %d 分钟，一次最多两小时。请先分成几段。" % (total // 60000))
                self._tell(True, stage="loading", durationMs=total)
                ears = listen.make(request["language"])
                heard = base = until   # 单位都是采样点；base 是这一次从哪里开始听
                noted = until

                def take(found):
                    nonlocal noted
                    for a, b, text, language in found:
                        row = {"startMs": (base + a) * 1000 // RATE, "endMs": (base + b) * 1000 // RATE, "text": text, "language": language}
                        noted = base + ears.quiet_until
                        note({**row, "until": noted})
                        rows.append(row)
                skip = until
                for block in sound.blocks():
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
        after = source.stat()
        if {"bytes": after.st_size, "mtimeNs": after.st_mtime_ns} != stamp and digest(source) != head["sha256"]:
            raise Changed
        length = heard * 1000 // RATE
        if not length:
            raise SoundError("empty", "这个文件里没有声音。")
        self._tell(True, stage="writing", progress=.99)
        return self._deliver(folder, request, head, rows, length, total)

    def _deliver(self, folder: Path, request: dict, head: dict, rows: list[dict], length: int, total) -> dict:
        import shutil
        for name in ("notes.tmp", "notes"):
            shutil.rmtree(folder / name, ignore_errors=True)
        (folder / "notes.tmp").mkdir()
        spoken = {}
        for r in rows:
            spoken[r["language"]] = spoken.get(r["language"], 0) + r["endMs"] - r["startMs"]
        about = {"component": "audio-notes " + __version__, "model": "SenseVoiceSmall", "language": request["language"], "audioSha256": head["sha256"]}
        files = save(folder / "notes.tmp", documents([{k: r[k] for k in ("startMs", "endMs", "text", "language")} for r in rows], length, about))
        os.rename(folder / "notes.tmp", folder / "notes")
        short = bool(total) and length < total - max(2000, total // 100)
        end = {"state": "done", "files": files, "source": {"sha256": head["sha256"], "bytes": head["bytes"]}, "durationMs": length, "sentences": len(rows),
               "speechMs": sum(r["endMs"] - r["startMs"] for r in rows), "characters": sum(len(r["text"]) for r in rows),
               "languages": sorted((k for k in spoken if k), key=lambda k: -spoken[k]), "short": short, "expectedMs": total,
               "spans": [[r["startMs"], r["endMs"]] for r in rows]}
        try:
            (folder / "log.jsonl").unlink()   # 文字已经在成品里了
        except OSError:
            pass
        return end


def main(studio: Studio) -> int:
    Worker(studio).run()
    return 0
