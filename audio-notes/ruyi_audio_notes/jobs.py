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
JOB = re.compile(r"[0-9a-f]{32}")
KEY = re.compile(r"[0-9a-f]{32}")


class Refused(Exception):
    """请求不合格，什么也没做。"""


def keyed(key: str) -> str:
    return hashlib.sha256(("%s/%s/%s" % (SCHEMA, PROFILE, key)).encode()).hexdigest()[:32]


def write(path: Path, value) -> None:
    draft = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
    with open(draft, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    for attempt in range(20):   # 别的进程正在读同一个文件时，Windows 会短暂拒绝替换
        try:
            os.replace(draft, path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(.02)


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


def digest(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    return h.hexdigest()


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
        write(self.folder(jid) / "end.json", value)
        (self.folder(jid) / "progress.json").unlink(missing_ok=True)

    def drop(self, jid: str) -> None:
        """停止之后不留半截文字：它是用户的话，用户不会想到它还在。"""
        folder = self.folder(jid)
        for name in ("log.jsonl", "progress.json"):
            for _attempt in range(50):
                try:
                    (folder / name).unlink(missing_ok=True)
                    break
                except PermissionError:
                    time.sleep(.02)
        for name in ("notes", "notes.tmp"):
            shutil.rmtree(folder / name, ignore_errors=True)
        self.finish(jid, {"state": "cancelled"})
