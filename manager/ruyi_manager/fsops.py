"""文件操作：长路径、原子写、校验复制、锁、删除、回收站。这里不认识「组件」。

「断点」step()：每个会改变磁盘的动作前后都报一个名字。测试让进程死在任意一个名字上，
再看剩下的东西能不能恢复；平时什么也不做。
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import re
import os
from pathlib import Path
import shutil
import stat
import time

WINDOWS = os.name == "nt"
PATH_MAX = 259   # Windows 没有打开长路径支持时，一条路径最多这么多字符
CHUNK = 1024 * 1024


class ManagerError(Exception):
    """给用户看的错误。code 给程序看，不随文字改变。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ── 断点（只给测试用）────────────────────────────────────────────────────

_count = 0


def step(name: str) -> None:
    trace, kill = os.environ.get("RUYI_MANAGER_TEST_TRACE"), os.environ.get("RUYI_MANAGER_TEST_KILL")
    if not trace and not kill:
        return
    global _count
    _count += 1
    if trace:
        with open(trace, "a", encoding="utf-8") as fh:
            fh.write(name + "\n")
    if kill and kill == str(_count):
        if WINDOWS:   # 与任务管理器「结束任务」一样：不跑 finally，不刷缓冲
            import ctypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.TerminateProcess(ctypes.c_void_p(kernel.GetCurrentProcess()), 137)
        os._exit(137)


# ── 路径 ─────────────────────────────────────────────────────────────────

def long(path) -> str:
    """能超过 260 个字符的写法。只在管理器自己读写文件时用，不写进登记文件。"""
    text = os.path.abspath(str(path))
    if not WINDOWS or text.startswith("\\\\?\\"):
        return text
    return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text


def inside(outer, inner) -> bool:
    try:
        return Path(inner).resolve().is_relative_to(Path(outer).resolve())
    except OSError:
        return False


def is_link(path) -> bool:
    try:
        info = os.lstat(long(path))
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def private_copy(folder: Path) -> str:
    """从商店类应用（例如 Claude 桌面版）里启动时，Windows 会把 %LOCALAPPDATA% 里的新文件夹悄悄放到那个应用自己的目录，
    别的程序看不见。发现这种情况就回真正的位置，否则回空串。

    folder 必须是刚建的：早就存在的文件夹不受影响，但在它里面新建的照样会被挪走。"""
    if not WINDOWS:
        return ""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(folder), 0, 7, None, 3, 0x02000000, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        if not kernel.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0):
            return ""
    finally:
        kernel.CloseHandle(handle)
    real = buffer.value.removeprefix("\\\\?\\")
    parts = [p.lower() for p in Path(real).parts]
    return real if "packages" in parts and "localcache" in parts else ""


def patient(action, *args):
    """杀毒软件或别的程序常会把新文件占住一小会儿。等几秒再试，别因此装不上。"""
    end = time.monotonic() + 4
    while True:
        try:
            return action(*args)
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or time.monotonic() > end:
                raise
            time.sleep(.1)


# ── 读写 ─────────────────────────────────────────────────────────────────

_given_up: dict[str, float] = {}


def open_read(path):
    """打开来读。被别的程序占住时等两秒。刚等过还是不行的，一分钟内不再等：列一次清单会读同一个文件好几回。"""
    text = long(path)
    end = time.monotonic() + (0 if time.monotonic() - _given_up.get(text, -60) < 60 else 2)
    while True:
        try:
            return open(text, "rb")
        except PermissionError:   # Python 的 open 不说是「被占用」还是「不许读」
            if not WINDOWS or os.path.isdir(text) or time.monotonic() > end:
                _given_up[text] = time.monotonic()
                raise
            time.sleep(.1)


def read_json(path):
    """文件不在回 None；在但读不懂抛 ValueError。"""
    try:
        with open_read(path) as fh:
            return json.loads(fh.read().decode("utf-8-sig"))
    except (FileNotFoundError, NotADirectoryError):
        return None
    except RecursionError:
        raise ValueError("嵌套太深") from None


def write_atomic(path, data: bytes, name: str) -> None:
    """同目录写临时文件、落盘、再改名。任何时刻文件要么是旧的、要么是新的。"""
    path = Path(path)
    require_plain(path)
    os.makedirs(long(path.parent), exist_ok=True)
    draft = path.with_name(".%s.ruyi-manager.tmp" % path.name)
    require_plain(draft)
    with open(long(draft), "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    step("written:" + name)
    if WINDOWS and path.exists() and not os.access(long(path), os.W_OK):
        os.chmod(long(path), stat.S_IWRITE | stat.S_IREAD)   # 只读的旧文件挡不住用户自己要求的更新
    patient(os.replace, long(draft), long(path))
    step("replaced:" + name)


def write_json(path, value, name: str) -> None:
    write_atomic(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), name)


def digest(path) -> str:
    h = hashlib.sha256()
    with open_read(path) as fh:
        while block := fh.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def copy_checked(source, target, size: int, sha: str, tick=None, label: str = "") -> None:
    """把 source（可读的二进制流）写到 target，边写边算；大小或摘要不对就删掉并报错。"""
    os.makedirs(long(Path(target).parent), exist_ok=True)
    h, done = hashlib.sha256(), 0
    with open(long(target), "wb") as out:
        while block := source.read(CHUNK):
            done += len(block)
            if done > size:
                break
            h.update(block)
            out.write(block)
            if tick:
                tick(len(block))
        out.flush()
        os.fsync(out.fileno())
    if done != size or h.hexdigest() != sha:
        os.unlink(long(target))
        raise ManagerError("file_damaged", "文件与清单不一致，可能下载或复制时损坏：%s" % (label or Path(target).name))


def link_or_copy(source, target, size: int, sha: str, tick=None) -> None:
    """同一个磁盘用硬链接，不多占空间；做不到就复制。调用方已核对过 source 的摘要，或在复制时核对。"""
    try:
        try:
            os.link(long(source), long(target))
        except FileNotFoundError:
            os.makedirs(long(Path(target).parent), exist_ok=True)
            os.link(long(source), long(target))
        if tick:
            tick(size)
    except OSError:
        with open(long(source), "rb") as fh:
            copy_checked(fh, target, size, sha, tick, Path(source).name)


def free_bytes(folder) -> int:
    folder = Path(folder)
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return shutil.disk_usage(folder).free


def first_redirect(path) -> Path | None:
    """Check ancestors first. Never resolve a redirect to decide what to delete."""
    path = Path(os.path.abspath(path))
    if WINDOWS and path.drive.startswith("\\\\"):
        return Path(path.anchor)
    try:
        for part in (*reversed(path.parents), path):
            if part == part.parent:
                continue
            info = os.lstat(long(part))
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or stat.S_ISDIR(info.st_mode) and os.path.ismount(long(part)):
                return part
    except FileNotFoundError:
        pass
    return None


def plain(path) -> bool:
    try:
        return first_redirect(path) is None
    except OSError:
        return False


def require_plain(path):
    if not plain(path):
        raise ManagerError("unsafe_path", "路径包含链接、挂载点或无法检查，已保留 / Unsafe path, kept: %s" % path)


def contents(folder):
    """Enumerate without crossing any reparse point, including nested mounts."""
    if not plain(folder):
        raise OSError("链接或挂载点 / Link or mount")
    stack = [long(folder)]
    while stack:
        top = stack.pop()
        with os.scandir(top) as rows:
            for entry in rows:
                info = entry.stat(follow_symlinks=False)
                directory = stat.S_ISDIR(info.st_mode)
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or directory and os.path.ismount(entry.path):
                    raise OSError("链接或挂载点 / Link or mount")
                if directory:
                    stack.append(entry.path)
                yield entry.path, directory, info.st_size


def holds_files(folder) -> bool:
    try:
        return any(not directory for _, directory, _ in contents(folder))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def tree_bytes(folder, strict=False) -> int:
    """里面的文件一共多大。看不了的文件夹略过；strict 时报错。"""
    try:
        return sum(size for _, directory, size in contents(folder) if not directory)
    except FileNotFoundError:
        return 0
    except OSError:
        if strict:
            raise
        return 0


# ── 删除 ─────────────────────────────────────────────────────────────────

def _unlink_read_only(path) -> bool:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0x10000, 7, None, 3, 0x00200000 | 0x02000000, None)   # DELETE 权限；链接只删链接
    if handle in (None, wintypes.HANDLE(-1).value):
        return False
    try:
        flags = wintypes.DWORD(0x1 | 0x2 | 0x10)   # 删除、马上消失、不理会只读
        return bool(kernel.SetFileInformationByHandle(handle, 21, ctypes.byref(flags), ctypes.sizeof(flags)))
    finally:
        kernel.CloseHandle(handle)


def removable(folder, allowed):
    """核对整个目录。Python 运行时还会给清单里的源文件写缓存。"""
    rows = list(contents(folder))
    if allowed is None:
        return rows
    base = Path(long(folder))
    files = {base / name for name in allowed}
    dirs = {parent for path in files for parent in path.parents if parent.is_relative_to(base)}
    caches = {p.parent / "__pycache__" for p in files if p.suffix == ".py"}
    for path, directory, _ in rows:
        p = Path(path)
        if directory:
            if p in dirs or p in caches:
                continue
        elif p in files:
            continue
        elif p.parent in caches:
            match = re.fullmatch(r"(.+)\.cpython-\d+(?:\.opt-\d+)?\.pyc(?:\.\d+)?", p.name)
            if match and p.parent.parent / (match[1] + ".py") in files:
                continue
        raise OSError("未登记的文件 / Unrecognized file", path)
    return rows


def remove_tree(folder, allowed=None) -> bool:
    """Preflight the entire tree. Delete only the entries we checked, bottom up."""
    try:
        rows = removable(folder, allowed)
        marker = long(Path(folder) / ".ruyi-files.json")
        rows.sort(key=lambda item: item[0] != marker)
        for path, directory, _ in reversed(rows):
            if directory:
                os.rmdir(path)
            else:
                try:
                    os.unlink(path)
                except PermissionError:
                    if not WINDOWS or not _unlink_read_only(path):
                        raise
        os.rmdir(long(folder))
    except OSError:
        return plain(folder) and not os.path.lexists(long(folder))
    return True


def _known_work(folder):
    """The two studios own specific outputs in jobs/<job id>, never the whole work tree."""
    if folder.name not in ("audio-notes", "scan-text"):
        return False
    base = Path(long(folder))
    job = r"jobs/[0-9a-f]{32}"
    record = r"(?:job\.json|end\.json|progress\.json|log\.jsonl|cancel|\.new\.\d+\.[0-9a-f]{8}|\.(?:end|progress)\.json\.\d+\.tmp)"
    if folder.name == "audio-notes":
        output = r"notes(?:\.tmp)?/(?:transcript|part-\d+)\.(?:txt|json|srt|vtt)"
        subdir = r"notes(?:\.tmp)?"
    else:
        output = (r"spent|(?:files/\d+/)?(?:log\.jsonl|end\.json|\.end\.json\.\d+\.tmp|copying|skip|"
                  r"(?:text(?:\.tmp)?|copy\.tmp)/(?:text\.(?:txt|json)|searchable(?:-\d+)?\.(?:pdf|layer)))")
        subdir = r"files(?:/\d+)?|(?:files/\d+/)?(?:text(?:\.tmp)?|copy\.tmp)"
    for path, directory, _ in contents(folder):
        name = Path(path).relative_to(base).as_posix()
        if directory:
            if name != "jobs" and not re.fullmatch(job + "(?:/(?:" + subdir + "))?", name):
                return False
        elif name != "worker.lock" and not re.fullmatch(job + "/(?:" + record + "|" + output + ")", name):
            return False
    return True


def recycle_problem(folder) -> str:
    """这个文件夹为什么进不了回收站；进得了回空串。

    网络盘、U 盘、关掉的回收站和太大的文件夹，Windows 都会不声不响地直接删掉，所以要先问清楚。
    """
    if not WINDOWS:
        return "这个系统上没有回收站"
    import ctypes
    import winreg
    folder = Path(os.path.abspath(folder))
    if str(folder).startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) != 3:
        return "它不在这台电脑自己的硬盘上"
    if not plain(folder):
        return "它是链接、挂载点或不可访问 / Unsafe path"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer") as key:
                if winreg.QueryValueEx(key, "NoRecycleFiles")[0]:
                    return "这台电脑关掉了回收站"
        except OSError:
            pass
    volume = ctypes.create_unicode_buffer(64)
    limit = None
    if ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(folder.anchor, volume, 64):
        guid = volume.value[volume.value.find("{"):volume.value.find("}") + 1]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume" + "\\" + guid) as key:
                try:
                    if winreg.QueryValueEx(key, "NukeOnDelete")[0]:
                        return "这个磁盘设成了删除时不经过回收站"
                except OSError:
                    pass
                limit = int(winreg.QueryValueEx(key, "MaxCapacity")[0]) * 1048576
        except OSError:
            pass
    if limit is None:   # 没有单独设过：Windows 缺省大约是磁盘的百分之五，这里取得更保守
        limit = shutil.disk_usage(folder.anchor).total // 50
    try:
        if tree_bytes(folder, strict=True) > limit:
            return "它比回收站的容量还大"
        return "" if _known_work(folder) else "无法确认全部文件的归属 / Unrecognized work files"
    except OSError:
        return "里面有不许打开的文件夹、链接或挂载点 / Cannot safely inspect work"


def to_recycle_bin(folder) -> None:
    """放进回收站，用户还能找回来。放不进去就报错，绝不改成直接删除。"""
    if why := recycle_problem(folder):
        raise ManagerError("recycle_unavailable", "作品没有删除，因为%s，删了就找不回来。请自己在文件资源管理器里处理：%s" % (why, folder))
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]
    # 删除 | 可撤销 | 不问确认 | 不弹错误框 | 不弹进度窗 | 万一只能永久删除就弹窗问用户
    op = Operation(None, 3, str(Path(os.path.abspath(folder))) + "\0", None, 0x40 | 0x10 | 0x400 | 0x4 | 0x4000, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.fAnyOperationsAborted or Path(folder).exists():
        raise ManagerError("recycle_failed", "作品放不进回收站（可能太大，或正在被使用），没有删除：%s" % folder)


# ── 只许一个管理器同时改东西 ────────────────────────────────────────────

@contextlib.contextmanager
def exclusive(path):
    """进程没了锁就没了，不会留下死锁。"""
    require_plain(path)
    os.makedirs(long(Path(path).parent), exist_ok=True)
    try:
        fd = os.open(long(path), os.O_RDWR | os.O_CREAT, 0o600)
    except PermissionError:   # 这个空文件是我们自己的，被设成只读也不该挡住人
        os.chmod(long(path), stat.S_IWRITE | stat.S_IREAD)
        fd = os.open(long(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            if WINDOWS:
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise ManagerError("busy", "另一个组件管理器正在工作，请等它做完再试。") from None
        yield
    finally:
        os.close(fd)
