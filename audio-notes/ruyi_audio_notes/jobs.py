"""作业放在哪、现在怎样。全部状态都在磁盘上，哪个进程来问都一样。

    <作品文件夹>/worker.lock              同一时刻只有一个工人进程
    <作品文件夹>/jobs/<编号>/job.json      请求。写下它才算收下
                            /progress.json 做到哪了
                            /log.jsonl     已经转好的每一句，边做边写；断电后从这里接着做
                            /cancel        有人要求停止
                            /notes/        成品。整个文件夹一次改名放到位
                            /end.json      结局：完成、失败或已停止
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time

SCHEMA = "ruyi.hyperlink.v1"
PROFILE = "audio-notes"
RETRY = ("source_changed", "disk", "memory", "unreadable", "not_found", "worker", "internal", "model")   # 毛病不在录音本身，换个时候可能就好了
JOB = re.compile(r"[0-9a-f]{32}")
KEY = re.compile(r"[0-9a-f]{32}")


class Refused(Exception):
    """请求不合格，什么也没做。"""


def keyed(key: str) -> str:
    return hashlib.sha256(("%s/%s/%s" % (SCHEMA, PROFILE, key)).encode()).hexdigest()[:32]


def write(path: Path, value, patience: float = .4) -> None:
    """patience：别的程序占着旧文件时等几秒。"""
    draft = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
    with open(draft, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    end = time.monotonic() + patience
    while True:   # 别的进程正在读同一个文件时，Windows 会短暂拒绝替换
        try:
            os.replace(draft, path)
            return
        except PermissionError:
            if time.monotonic() > end:
                remove(draft)
                raise
            time.sleep(.02)


def remove(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def read_log(path: Path) -> dict:
    """已经转好的部分：{head: 开头那行, rows: 句子, until: 听到哪个采样点, end: 成品已经写好时的结局}。

    一行是一整段话，写完整了才算数。最后一行没写完整就不要它，并从文件里去掉。"""
    out, good = {"head": {}, "rows": [], "until": 0, "end": None}, 0
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return out
    for line in data.splitlines(keepends=True):
        try:
            value = json.loads(line) if line.endswith(b"\n") else None
        except ValueError:
            value = None
        if not isinstance(value, dict):
            break
        good += len(line)
        if "sha256" in value:
            out["head"] = {k: v for k, v in value.items() if k not in ("said", "until")}
        out["rows"] += value.get("said", [])
        out["until"] = max(out["until"], value.get("until", 0))
        out["end"] = value.get("end", out["end"])
    if good < len(data):
        with open(path, "r+b") as fh:
            fh.truncate(good)
    return out


def read(path: Path):
    for attempt in range(5):
        try:
            with open(path, encoding="utf-8") as fh:
                value = json.load(fh)
            return value if isinstance(value, dict) else None
        except FileNotFoundError:
            return None
        except (PermissionError, ValueError):
            if attempt == 4:
                return None
            time.sleep(.02)
    return None


def digest(source) -> str:
    """source 是路径，或已经打开的文件。"""
    if not hasattr(source, "read"):
        with open(source, "rb") as fh:
            return digest(fh)
    h = hashlib.sha256()
    source.seek(0)
    while block := source.read(1 << 20):
        h.update(block)
    return h.hexdigest()


def rename(old: Path, new: Path, patience: float = 10) -> None:
    """杀毒软件常会把刚写好的文件占住一小会儿，那时连它所在的文件夹都改不了名。"""
    end = time.monotonic() + patience
    while True:
        try:
            os.rename(old, new)
            return
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(.05)


@contextlib.contextmanager
def only_one(path: Path):
    """拿到锁给 True，已经有人拿着给 False。进程没了锁就没了。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            got = True
        except OSError:
            got = False
        yield got
    finally:
        os.close(fd)


class Studio:
    def __init__(self, root):
        self.root = Path(root)
        self.jobs = self.root / "jobs"
        self.lock = self.root / "worker.lock"

    def folder(self, jid: str) -> Path:
        return self.jobs / jid

    def job(self, jid):
        return read(self.folder(jid) / "job.json") if isinstance(jid, str) and JOB.fullmatch(jid) else None

    def end(self, jid):
        return read(self.folder(jid) / "end.json")

    def cancelled(self, jid) -> bool:
        return (self.folder(jid) / "cancel").exists()

    def waiting(self) -> list[str]:
        """还没有结局的作业，先来的在前。"""
        rows = []
        if self.jobs.is_dir():
            for folder in self.jobs.iterdir():
                if JOB.fullmatch(folder.name) and not (folder / "end.json").exists():
                    job = read(folder / "job.json")
                    if job:
                        rows.append((job.get("created", 0), folder.name))
        return [name for _at, name in sorted(rows)]

    def accept(self, request: dict, key: str) -> tuple[str, bool]:
        """收下一个请求，回 (编号, 是不是新的)。同一个键同一个请求回原来那个；请求不同就拒绝。"""
        if key and not KEY.fullmatch(key):
            raise Refused("idempotencyKey 应是 32 位小写十六进制字符。")
        jid = keyed(key) if key else os.urandom(16).hex()
        folder = self.folder(jid)
        old = self.job(jid)
        if old is None:
            folder.mkdir(parents=True, exist_ok=True)
            draft = folder / (".new.%d.%s" % (os.getpid(), os.urandom(4).hex()))
            with open(draft, "w", encoding="utf-8", newline="\n") as fh:
                json.dump({"schema": 1, "id": jid, "request": request, "created": time.time()}, fh, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            try:
                os.rename(draft, folder / "job.json")   # Windows 上不会盖掉已有的：两个进程同时来，只有一个写成
                return jid, True
            except FileExistsError:
                draft.unlink(missing_ok=True)
                old = self.job(jid)
        if (old or {}).get("request") != request:
            raise Refused("这个 idempotencyKey 已经用在另一个请求上了。")
        return jid, False

    def finish(self, jid: str, value: dict) -> None:
        """先写结局，再删用不上的。中间断了电，下次看到的是一个有结局的作业。"""
        folder = self.folder(jid)
        if value["state"] == "failed" and value["code"] in RETRY and (n := len(read_log(folder / "log.jsonl")["rows"])):
            value = {**value, "kept": n}
        write(folder / "end.json", value, 10)
        remove(folder / "progress.json")
        if not value.get("kept"):
            remove(folder / "log.jsonl")

    def leftovers(self, jid: str, head: dict) -> list[tuple[dict, Path]]:
        """同一个录音以前没做成的作业留下的 (已经转好的部分, 它的文件)，做得最远的在前。"""
        language, rows = self.job(jid)["request"]["language"], []
        for folder in self.jobs.iterdir():
            if folder.name == jid or not JOB.fullmatch(folder.name) or not (folder / "log.jsonl").is_file() or (self.end(folder.name) or {}).get("state") != "failed":
                continue
            old = read_log(folder / "log.jsonl")
            if (old["head"].get("sha256"), old["head"].get("by")) == (head["sha256"], head["by"]) and (self.job(folder.name) or {}).get("request", {}).get("language") == language:
                rows.append((old, folder / "log.jsonl"))
        return sorted(rows, key=lambda r: -r[0]["until"])

    def forget(self, jid: str) -> bool:
        """失败的作业留下的半截文字，用户说不要了。"""
        return (self.folder(jid) / "log.jsonl").exists() and remove(self.folder(jid) / "log.jsonl")

    def drop(self, jid: str) -> bool:
        """停止之后不留半截文字：它是用户的话，用户不会想到它还在。文字真的没了，才算停止；删不掉就回 False，以后再来。"""
        folder = self.folder(jid)
        texts = [folder / n for n in ("log.jsonl", "notes", "notes.tmp")]
        for _attempt in range(50):
            remove(texts[0])
            for place in texts[1:]:
                shutil.rmtree(place, ignore_errors=True)
            if not any(p.exists() for p in texts):
                self.finish(jid, {"state": "cancelled"})
                return True
            time.sleep(.02)
        return False
