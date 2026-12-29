"""显卡上放不放得下两个：听写的模型，和同时在算的动作。

只有一种电脑给答案：英伟达显卡，而且只有一张。别的情况都回 None，照原来的规矩一次只让一家用。AMD 的驱动在 Windows 上
把空闲显存报得太多，看不见别的程序占了多少，所以不算。

数字来自 nvml.dll，它跟着显卡驱动一起装好，读一次不到 0.01 毫秒，也不在显卡上占地方；torch 的那一个读数要先在显卡上占
一两百 MB，只在模型已经装上以后才对照着看。

读 nvml 的那几行住在队伍文件 ruyi_compute.py 里，它核对显存时也要用；那个文件和动作引擎里的那一份必须一字不差。放不放得下的算法只有听写要，放在这里。
"""

from __future__ import annotations

import os

from . import ruyi_compute as compute

MIB = 1024 * 1024
SLACK_MIB = 512       # 比对方自己要核对的数再多留一点：量完到它核对之间，数字还会动
ENCODER_MIB = 16384   # 动作引擎把读文字的那一份也放上显卡时，多要这么多（ruyi_compute 的说明见 docs/11）
FULL_MIB = 512        # 空闲比这还少，就是快满了


def nvidia_free() -> int | None:
    """整张卡现在空着多少 MiB，别的程序占的都算在内。不是「只有一张英伟达显卡」就回 None。"""
    return compute.card_free_mib()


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


def usual_need() -> int:
    """动作或编辑器自己估计要多少。只在动作引擎那一边设的值，这里看不见（见 docs/11）。"""
    return compute.setting("RUYI_MOTION_ESTIMATE_MIB", 2048, 65536) or 2048


def may_stay(free_mib: int, held: int, owed: int) -> bool:
    """模型已经装着，有人在排队：留下来，他的核对还过得去吗。held：我们占了多少。owed：我们算起来还会再要多少。

    他也许要把读文字的那一份也放上显卡。我们整个让开、他就放得下的话，留下来也要让他放得下；让开也放不下的，他本来就不会放。"""
    need = usual_need()
    if free_mib + held >= need + ENCODER_MIB + reserve():
        need += ENCODER_MIB
    return free_mib >= need + reserve() + SLACK_MIB + owed


def running_need() -> int:
    """正用着显卡的那一个最多还会要多少。他已经装了多少看不出来，所以总按还没装算；读文字的那一份只有设了才算。"""
    encoder = os.environ.get("RUYI_KIMODO_ENCODER", "").strip().lower()
    return usual_need() + (ENCODER_MIB if encoder not in ("", "cpu") else 0)


def left_beside(free_mib: int) -> int:
    """替正用着显卡的那一个留够以后，听写能用多少。"""
    return free_mib - running_need() - reserve() - SLACK_MIB


def still_fits_beside(free_mib: int, left: int, need: int) -> bool:
    """看过以后又过了一会儿（要拉 torch、挑设备），核对时的读数还够不够。left：看的时候算出来的 left_beside。

    正用着的那一个可能在这中间装了一部分。那一份看的时候已经替他留了，不能再留一次：少掉的先加回来，最多加到他要的那么多。"""
    now = nvidia_free()
    promised = running_need() + reserve()
    gone = 0 if now is None else max(0, left + promised + SLACK_MIB - now)
    return free_mib + min(gone, running_need()) >= need + promised


def leave_below(roles: list[str]) -> int:
    """没有票却占着显存的时候，空闲少于这么多就该走。roles：队伍里现在有谁，第一个正用着。

    后面还有人等的话早一点走：轮到他时，他只看一眼显存就决定做不做，等不到我们。动作做完至少还回来一 GB；编辑器占得少，不能指望。"""
    if len(roles) < 2:
        return FULL_MIB
    return usual_need() + reserve() if roles[0] == "editor" else 3 * FULL_MIB
