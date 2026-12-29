"""Ruyi HyperLink GPU queue. Stdlib only; vendored in the two standalone components.

The first live ticket owns the device until its descriptor is closed. No process
is ever signalled and no timeout can steal a live ticket. No project data, paths,
prompts, model names, PIDs or keys are written to the queue.
"""
from __future__ import annotations

import contextlib
import ctypes
import errno
import os
from pathlib import Path
import platform
import re
import secrets
import stat
import time

SCHEMA = "ruyi.compute.v1"
_TICKET = re.compile(r"([0-9]{16})-(motion|asr|editor)-[a-f0-9]{24}\.gpu")
_CAP = 64
_MIB = 1024 * 1024
BUSY = "GPU queue registry busy"
DENIED = ("The queue folder {} cannot be opened. It was probably made when the program ran as administrator. "
          "Close the programs that use it, delete that folder and try again. Windows may ask for administrator rights.")


def setting(name, default, limit):
    try:
        return min(limit, max(0, int(os.environ.get(name, default))))
    except ValueError:
        return default


def _root():
    custom = os.environ.get("RUYI_COMPUTE_HOME")
    path = Path(custom) if custom else Path.home() / ".ruyi-toolbox" / "compute-v1"
    if not path.is_absolute():
        raise ValueError("RUYI_COMPUTE_HOME must be absolute")
    return path


def _check(info):
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o022))):
        raise PermissionError("GPU queue must be private and not a link")


def _open(path, *, create=False, exclusive=False):
    # Never truncate or write an existing file. Ignore symlinks, junctions and hardlinks.
    if not exclusive:
        try:
            _check(path.lstat())
        except FileNotFoundError:
            if not create:
                raise
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    if create:
        flags |= os.O_CREAT
    if exclusive:
        flags |= os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        _check(info)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError("Invalid GPU ticket")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _lock(fd):
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as exc:
        if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
            raise
        return False


@contextlib.contextmanager
def _gate(root, timeout=1.0):
    """Serialize ticket creation, ordering and OS-lock probes across interpreters."""
    # On Windows this mode would shut out everyone but the maker. For a program that once ran as administrator
    # that is the group of administrators, and the same person could not use the folder afterwards.
    root.mkdir(mode=0o700 if os.name == "posix" else 0o777, parents=True, exist_ok=True)
    try:
        _check(root.lstat())
        fd = _open(root / "queue.lock", create=True)
    except PermissionError as exc:
        if exc.errno is None or os.name == "posix":
            raise
        raise PermissionError(DENIED.format(root)) from exc
    try:
        end = time.monotonic() + timeout
        while not _lock(fd):
            if time.monotonic() >= end:
                raise TimeoutError(BUSY)
            time.sleep(.01)
        yield
    finally:
        os.close(fd)


def _live(root):
    # Must hold _gate. File names alone never grant or reserve a device.
    live = []
    with os.scandir(root) as items:
        for index, item in enumerate(items):
            if index >= 4 * _CAP:
                raise OSError("GPU queue directory is not dedicated")
            if not _TICKET.fullmatch(item.name):
                continue
            path = root / item.name
            try:
                fd = _open(path)
            except FileNotFoundError:  # peer just released
                continue
            except PermissionError:
                # Usually a deletion is pending, but here the ticket order is the lease
                # itself: an entry that cannot be inspected must keep blocking until it is gone.
                live.append(item.name)
                continue
            try:
                stale = _lock(fd)
            finally:
                os.close(fd)
            if stale:
                # A crash releases the kernel lock even on Windows.
                with contextlib.suppress(FileNotFoundError, PermissionError):
                    path.unlink()
            else:
                live.append(item.name)
    return sorted(live)


def snapshot():
    """Lightweight status for MCP info / ASR health; never load torch or run probes."""
    try:
        root = _root()
        if root.exists():
            with _gate(root, .05):
                roles = [name.split("-")[1] for name in _live(root)]
        else:
            roles = []
        return dict(schema=SCHEMA, state="busy" if roles else "idle",
                    owner=roles[0] if roles else None, waiting=len(roles[1:]),
                    waitingByRole={r: roles[1:].count(r) for r in sorted(set(roles[1:]))},
                    reserveMiB=setting("RUYI_GPU_RESERVE_MIB", 512, 65536))
    except (OSError, ValueError):
        return dict(schema=SCHEMA, state="unavailable")


class Lease:
    def __init__(self, role):
        if role not in ("motion", "asr", "editor"):
            raise ValueError("Unsupported compute role")
        self.role = role
        self.root = _root()
        self.fd = self.path = None
        self.wait_ms = 0

    def _join(self):
        with _gate(self.root):
            names = _live(self.root)
            if len(names) >= _CAP:
                raise TimeoutError("GPU queue full")
            seq = int(names[-1].split("-")[0]) + 1 if names else 1
            if seq >= 10**16:
                raise OSError("Invalid GPU ticket sequence")
            self.path = self.root / f"{seq:016}-{self.role}-{secrets.token_hex(12)}.gpu"
            self.fd = _open(self.path, create=True, exclusive=True)
            if not _lock(self.fd):
                raise OSError("Could not lock GPU ticket")
            return len(names)

    def acquire(self, timeout, progress=None):
        """FIFO, finite wait. A progress callback may raise InterruptedError."""
        if self.fd is not None:
            raise RuntimeError("Already queued")
        start = time.monotonic()
        try:
            # A busy registry delays a waiter within its budget. It never costs the job.
            def patiently(step):
                while True:
                    try:
                        return step()
                    except TimeoutError as exc:
                        if str(exc) != BUSY or time.monotonic() >= start + timeout:
                            raise
                    if progress:
                        progress("queued for GPU")

            def position():
                with _gate(self.root):
                    return _live(self.root).index(self.path.name)
            ahead = patiently(self._join)
            while ahead:
                if progress:
                    progress(f"queued for GPU ({ahead} ahead)")
                remaining = start + timeout - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("GPU busy. Retry later or request CPU.")
                time.sleep(min(.25, remaining))
                ahead = patiently(position)
            self.wait_ms = round(1000 * (time.monotonic() - start))
            return self
        except BaseException:
            self.release()
            raise

    def contended(self):
        if self.fd is None:
            return False
        try:
            with _gate(self.root):
                return len(_live(self.root)) > 1
        except (OSError, ValueError):
            return True  # shed idle GPU weights on registry failures

    def release(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
            with contextlib.suppress(OSError):
                self.path.unlink()


class _Memory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


_card = None   # (library, handle) of the only NVIDIA card; () if there is no answer, and then nobody asks again


def _open_card():
    try:
        if os.name == "nt":
            library = ctypes.WinDLL(os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "nvml.dll"))
        else:
            library = ctypes.CDLL("libnvidia-ml.so.1")
        count, card = ctypes.c_uint(), ctypes.c_void_p()
        if library.nvmlInit_v2() or library.nvmlDeviceGetCount_v2(ctypes.byref(count)) or count.value != 1:
            return ()
        return () if library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)) else (library, card)
    except Exception:   # no NVIDIA driver, or one that is too old
        return ()


def card_free_mib():
    """Free MiB of the whole card as the driver sees it, what other programs hold included. None unless there is exactly one NVIDIA card."""
    global _card
    if _card is None:
        _card = _open_card()
    if not _card:
        return None
    library, card = _card
    now = _Memory()
    try:
        failed = library.nvmlDeviceGetMemoryInfo(card, ctypes.byref(now))
    except Exception:
        return None
    if failed or not 0 <= now.free <= now.total or not now.total:
        return None
    return int(now.free // _MIB)


def _whole_card(torch):
    """card_free_mib where it speaks about the card that torch computes on: a CUDA build, and not under WSL, where it was never tried."""
    version = getattr(torch, "version", None)
    if not isinstance(getattr(version, "cuda", None), str) or getattr(version, "hip", None) is not None:
        return None
    if os.name != "nt" and "microsoft" in platform.release().lower():
        return None
    return card_free_mib()


def preflight(torch, need_mib):
    """Check current CUDA/ROCm capacity *after* grant. Unknown is never reported as verified."""
    reserve = setting("RUYI_GPU_RESERVE_MIB", 512, 65536)
    try:
        free, total = torch.cuda.mem_get_info()
        free, total = int(free // _MIB), int(total // _MIB)
        if not 0 <= free <= total or total <= 0:
            raise ValueError("invalid memory probe")
        # On Windows torch does not see what other programs hold (measured: 15019 MiB free by torch, 10969 by the driver).
        seen = None
        with contextlib.suppress(Exception):   # if the driver fails, the reading of torch still counts
            seen = _whole_card(torch)
        if seen is not None:
            free = min(free, seen)
    except Exception:
        free = total = None
    return dict(freeMiB=free, totalMiB=total, estimateMiB=need_mib, reserveMiB=reserve,
                fits=None if free is None else free >= need_mib + reserve)
