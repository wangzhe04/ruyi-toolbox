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
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import time

from .cleanup import checked, plain, remove_tree

SCHEMA = "ruyi.hyperlink.v1"
PROFILE = "audio-notes"
RETRY = ("source_changed", "disk", "memory", "unreadable", "not_found", "worker", "internal", "model")   # 毛病不在录音本身，换个时候可能就好了
JOB = re.compile(r"[0-9a-f]{32}")
KEY = re.compile(r"[0-9a-f]{32}")
TEXTS = ("log.jsonl", "notes", "notes.tmp")   # 一个作业里放着用户说的话的地方


class UnsafeJob(PermissionError):
    """作业记录的路径包含链接或无法检查。"""


class Refused(Exception):
    """请求不合格，什么也没做。"""


class Unreadable(PermissionError):
    """记录在那里，但读不出来。读不出来不等于没有，更不等于没做完：靠它才能决定的事，一件也不做。"""

    def __init__(self):
        super().__init__(errno.EACCES, "文件正被占用，或者坏了")


def patiently(do, patience: float):
    """杀毒、备份、同步软件会把文件占住一小会儿：等一等再试。到时候还不行，就照实抛出来。"""
    end = time.monotonic() + patience
    while True:
        try:
            return do()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(.02)


def keyed(key: str) -> str:
    return hashlib.sha256(("%s/%s/%s" % (SCHEMA, PROFILE, key)).encode()).hexdigest()[:32]


def _draft(draft: Path, value) -> None:
    with open(checked(draft), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())


def write(path: Path, value, patience: float = .4) -> None:
    """patience：别的程序占着旧文件时等几秒。"""
    draft = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
    _draft(draft, value)
    try:
        patiently(lambda: os.replace(draft, checked(path)), patience)   # 别的进程正在读同一个文件时，Windows 会短暂拒绝替换
    except PermissionError:
        remove(draft)
        raise


def write_new(path: Path, value) -> bool:
    """还没有这个文件才写下；已经有了就回 False，一个字都不动。两个进程同时来，只有一个写成。"""
    draft = path.with_name(".new.%d.%s" % (os.getpid(), os.urandom(4).hex()))
    _draft(draft, value)
    try:
        patiently(lambda: (os.rename if os.name == "nt" else os.link)(draft, path), .4)   # Windows 上的改名不会盖掉已有的
        return True
    except FileExistsError:
        return False
    finally:
        remove(draft)


def remove(path: Path) -> bool:
    try:
        checked(path).unlink(missing_ok=True)
        return True
    except OSError:
        return False


def read_log(path: Path, patience: float = 2) -> dict:
    """已经转好的部分：{head: 开头那行, rows: 句子, until: 听到哪个采样点, end: 成品已经写好时的结局}。

    一行是一整段话，写完整了才算数。最后一行没写完整就不要它，并从文件里去掉。"""
    checked(path)
    out, good = {"head": {}, "rows": [], "until": 0, "end": None}, 0
    try:
        data = patiently(path.read_bytes, patience)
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
        with patiently(lambda: open(path, "r+b"), patience) as fh:
            fh.truncate(good)
    return out


def read(path: Path, patience: float = 2):
    """没有这个文件才回 None。在那里却读不出来，抛 Unreadable。"""
    try:
        value = json.loads(patiently(path.read_bytes, patience))
    except FileNotFoundError:
        return None
    except (PermissionError, ValueError):
        raise Unreadable from None
    if not isinstance(value, dict):
        raise Unreadable
    return value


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
    patiently(lambda: os.rename(checked(old), checked(new)), patience)


@contextlib.contextmanager
def only_one(path: Path):
    """拿到锁给 True，已经有人拿着给 False。进程没了锁就没了。"""
    checked(path).parent.mkdir(parents=True, exist_ok=True)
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
        # 工具箱、或者只是作品文件夹，可能被搬到别的盘上，原处留一个联接。
        # 只解析作品文件夹本身；它下面每一级仍由 plain() 检查，绝不顺着联接删东西。
        if self.root.name == PROFILE and self.root.parent.name == "work":
            toolbox = self.root.parent.parent.resolve()
            marker = toolbox / "ruyi-toolbox.json"
            if plain(marker) and marker.is_file():
                self.root = toolbox / "work" / PROFILE
        self.root = Path(os.path.realpath(self.root))
        self.jobs = self.root / "jobs"
        self.lock = self.root / "worker.lock"

    def folder(self, jid: str) -> Path:
        return self.jobs / jid

    def job(self, jid):
        if not isinstance(jid, str) or not JOB.fullmatch(jid):
            return None
        folder = self.folder(jid)
        if not self._safe_records(folder):
            raise UnsafeJob
        return read(folder / "job.json")

    @staticmethod
    def _safe_records(folder):
        return plain(folder / "job.json") and plain(folder / "end.json")

    def end(self, jid):
        return read(self.folder(jid) / "end.json")

    def ended(self, jid) -> bool:
        """有没有结局。只看在不在，所以别的程序占着它的时候也答得对。"""
        return (self.folder(jid) / "end.json").exists()

    def texts(self, jid) -> list[Path]:
        return [p for n in TEXTS if (p := self.folder(jid) / n).exists()]

    def cancelled(self, jid) -> bool:
        return (self.folder(jid) / "cancel").exists()

    def waiting(self) -> list[str]:
        """还没有结局的作业，先来的在前。"""
        rows = []
        if plain(self.jobs) and self.jobs.is_dir():
            for folder in self.jobs.iterdir():
                if JOB.fullmatch(folder.name) and self._safe_records(folder) and not self.ended(folder.name):
                    try:
                        job = read(folder / "job.json", .1)
                    except Unreadable:   # 下次再看
                        continue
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
            checked(folder).mkdir(parents=True, exist_ok=True)
            if write_new(folder / "job.json", {"schema": 1, "id": jid, "request": request, "created": time.time()}):
                return jid, True
            old = self.job(jid)
        if (old or {}).get("request") != request:
            raise Refused("这个 idempotencyKey 已经用在另一个请求上了。")
        return jid, False

    def finish(self, jid: str, value: dict) -> None:
        """先写结局，再删用不上的。中间断了电，下次看到的是一个有结局的作业。kept 是留着几句；数不出来就写 true，照样留着。"""
        folder = self.folder(jid)
        if value["state"] == "failed" and value["code"] in RETRY:
            try:
                kept = len(read_log(folder / "log.jsonl")["rows"])
            except PermissionError:
                kept = True
            value = {**value, "kept": kept} if kept else value
        write(folder / "end.json", value, 10)
        remove(folder / "progress.json")
        if not value.get("kept"):
            remove(folder / "log.jsonl")

    def leftovers(self, jid: str, head: dict) -> list[tuple[dict, Path]]:
        """同一个录音以前没做成的作业留下的 (已经转好的部分, 它的文件)，做得最远的在前。"""
        language, rows = self.job(jid)["request"]["language"], []
        for folder in self.jobs.iterdir():
            if folder.name == jid or not JOB.fullmatch(folder.name) or not self._safe_records(folder) or not (folder / "log.jsonl").is_file():
                continue
            try:
                if (self.end(folder.name) or {}).get("state") != "failed":
                    continue
                old = read_log(folder / "log.jsonl")
                if (old["head"].get("sha256"), old["head"].get("by")) == (head["sha256"], head["by"]) and (self.job(folder.name) or {}).get("request", {}).get("language") == language:
                    rows.append((old, folder / "log.jsonl"))
            except PermissionError:   # 那边的文件正被占着：不接手就是了，不能让这个作业跟着失败
                continue
        return sorted(rows, key=lambda r: -r[0]["until"])

    def withdraw(self, jid: str) -> bool:
        """还没轮到的作业直接撤掉。这里什么文字都不删；它要是已经有了结局，就维持原样，回 False。"""
        done = write_new(self.folder(jid) / "end.json", {"state": "cancelled"})
        if done:
            remove(self.folder(jid) / "progress.json")
        return done

    def _erase(self, jid: str, names, retained=None) -> bool:
        """删到真的没了才回 True。别的程序占着就试一秒左右。"""
        if retained is None:
            retained = []
        places = [self.folder(jid) / n for n in names]
        for _attempt in range(50):
            for place in places:
                if place.name in ("job.json", "log.jsonl"):
                    if plain(place) and place.is_dir():
                        retained.append(place)
                    else:
                        remove(place)
                else:
                    remove_tree(place, retained)
            retained.extend(p for p in places if not plain(p))
            if retained:
                return False
            if not any(p.exists() for p in places):
                return True
            time.sleep(.02)
        return False

    def forget(self, jid: str, end: dict) -> str:
        """已经结束的作业留下的半截文字，用户说不要了。回 "none" 本来就没有，"gone" 删掉了，"stays" 还在，没能删掉。

        end 是读出来的结局。转写完的只清掉多余的那份记录，成品不动。"""
        names = ("log.jsonl", "notes.tmp") if end["state"] == "done" else TEXTS
        if not any(not plain(self.folder(jid) / n) or (self.folder(jid) / n).exists() for n in names):
            return "none"
        return "gone" if self._erase(jid, names) else "stays"

    def drop(self, jid: str) -> bool:
        """文字删干净才回 True。占用时重试，遇到需要保留的条目则记下原因，结束排队。

        要先拿到工人的锁。已经有结局的不归这里管，回 False，一个字都不删，哪怕那份结局这会儿读不出来。"""
        if self.ended(jid):
            return False
        retained = []
        if not self._erase(jid, TEXTS, retained):
            if retained:
                name = retained[0].relative_to(self.folder(jid))
                write(self.folder(jid) / "end.json", {
                    "state": "failed", "code": "cleanup_blocked",
                    "error": "已保留无法安全清理的条目，请检查并移走后再次停止。 / Check and move this entry out of the job folder, then retry cancellation: %s" % name,
                })
            return False
        self.finish(jid, {"state": "cancelled"})
        return True
