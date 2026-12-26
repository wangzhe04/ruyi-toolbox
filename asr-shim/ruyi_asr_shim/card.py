"""显卡上放不放得下两个：听写的模型，和同时在算的动作。

只有一种电脑给答案：英伟达显卡，而且只有一张。别的情况都回 None，照原来的规矩一次只让一家用。AMD 的驱动在 Windows 上
把空闲显存报得太多，看不见别的程序占了多少，所以不算。

数字来自 nvml.dll，它跟着显卡驱动一起装好，读一次不到 0.01 毫秒，也不在显卡上占地方；torch 的那一个读数要先在显卡上占
一两百 MB，只在模型已经装上以后才对照着看。

队伍文件 ruyi_compute.py 和动作引擎里的那一份必须一字不差，所以这些算法放在这里，不放在那里。
"""

from __future__ import annotations

import ctypes
import os
import threading

from . import ruyi_compute as compute

MIB = 1024 * 1024
SLACK_MIB = 512       # 比对方自己要核对的数再多留一点：量完到它核对之间，数字还会动
ENCODER_MIB = 16384   # 动作引擎把读文字的那一份也放上显卡时，多要这么多（ruyi_compute 的说明见 docs/11）
FULL_MIB = 512        # 空闲比这还少，就是快满了


class _Memory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


_lock = threading.Lock()
_opened: tuple | None = None   # (库, 显卡)；打不开是 ()，不再试


def _open() -> tuple:
    try:
        if os.name == "nt":
            library = ctypes.WinDLL(os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "nvml.dll"))
        else:
            library = ctypes.CDLL("libnvidia-ml.so.1")
        count, card = ctypes.c_uint(), ctypes.c_void_p()
        if library.nvmlInit_v2() or library.nvmlDeviceGetCount_v2(ctypes.byref(count)) or count.value != 1:
            return ()
        return () if library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)) else (library, card)
    except (OSError, AttributeError):   # 没有英伟达的驱动，或者太旧
        return ()


def nvidia_free() -> int | None:
    """整张卡现在空着多少 MiB，别的程序占的都算在内。不是「只有一张英伟达显卡」就回 None。"""
    global _opened
    with _lock:
        if _opened is None:
            _opened = _open()
        if not _opened:
            return None
        library, card = _opened
        now = _Memory()
        if library.nvmlDeviceGetMemoryInfo(card, ctypes.byref(now)) or not 0 <= now.free <= now.total or not now.total:
            return None
        return int(now.free // MIB)


def switched_on() -> bool:
    return compute.setting("RUYI_ASR_GPU_SHARE", 1, 1) == 1


def free(torch=None, *, resident: bool = False) -> int | None:
    """空闲显存 MiB；说不准就回 None。resident：本进程的模型已经在显卡上，两个读数取小的那个。"""
    if not switched_on() or (torch is not None and getattr(getattr(torch, "version", None), "hip", None) is not None):
        return None
    seen = nvidia_free()
    if seen is None or not resident:
        return seen
    own = compute.preflight(torch, 0)["freeMiB"]   # 动作引擎核对的就是这个读数
    return None if own is None else min(seen, own)


def others(mine: str = "") -> list[str] | None:
    """队伍里除了自己还有谁，按先后。一时读不到回 None。"""
    try:
        with compute._gate(compute._root()):
            return [name.split("-")[1] for name in compute._live(compute._root()) if name != mine]
    except (OSError, ValueError):
        return None


def reserve() -> int:
    return compute.setting("RUYI_GPU_RESERVE_MIB", 512, 65536)


def next_need(at_most: int) -> int:
    """动作或编辑器最多会要多少。at_most：听写整个让开的话，它看得到多少空闲。
    连那也不够它把读文字的一份放上显卡，它就不会放，照小的算。"""
    usual = compute.setting("RUYI_MOTION_ESTIMATE_MIB", 2048, 65536) or 2048
    return usual + ENCODER_MIB if at_most >= usual + ENCODER_MIB + reserve() else usual


def may_stay(free_mib: int, held: int, owed: int) -> bool:
    """模型已经装着，有人在排队：留下来，他的核对还过得去吗。held：我们占了多少。owed：我们算起来还会再要多少。"""
    return free_mib >= next_need(free_mib + held) + reserve() + SLACK_MIB + owed


def left_beside(free_mib: int) -> int:
    """显卡有人在用，也许他还没装完：替他留够以后，听写能用多少。"""
    return free_mib - next_need(free_mib) - reserve() - SLACK_MIB
