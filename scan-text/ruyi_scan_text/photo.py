"""苹果手机的 HEIC 照片，交给 Windows 自己的解码器（WIC）。不带第三方解码库：常见的几个是 LGPL 或 GPL，还牵涉专利。

照片怎么拿、有没有镜像，写在文件里，Windows 交出来时已经摆正，这里不再转（用自己改过方向的照片试过）。
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import os
import uuid

LARGEST_FILE = 200 * 1024 * 1024
CANNOT = "这张 HEIC 照片打不开。可能是文件坏了，也可能是这台电脑的 Windows 少了「HEIF 图像扩展」或「HEVC 视频扩展」，两个都在微软商店里。也可以把照片另存为 JPG 再读。"
_FACTORY, _FACTORY_KIND = "cacaf262-9370-4615-a13b-9f5539da4c0a", "ec5ec8a9-c395-4314-9c77-54d7a935ff70"
_RGB = "6fddc324-4e03-4bfe-b185-3d77768dc90d"   # 每点三个字节，红绿蓝


class PhotoError(Exception):
    """Windows 打不开它。里面是 Windows 给的代码。"""


def _name(text: str):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _ask(thing, number: int, kinds=(), *values) -> None:
    """叫 COM 对象的第几个方法。编号照 wincodec.h 里的次序，从 IUnknown 的三个数起。"""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    code = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[number])(thing, *values)
    if code < 0:
        raise PhotoError("0x%08X" % (code & 0xFFFFFFFF))


@contextmanager
def _opened(data: bytes):
    """回 (取下一个对象的办法, 工厂, 解码器)。用过的对象出去时都还掉。"""
    if os.name != "nt":
        raise PhotoError("only on Windows")
    pointer, number, taken = ctypes.c_void_p, ctypes.c_uint, []
    ole, shell = ctypes.WinDLL("ole32"), ctypes.WinDLL("shlwapi")
    shell.SHCreateMemStream.restype, shell.SHCreateMemStream.argtypes = pointer, [ctypes.c_char_p, number]

    def take(thing, method, kinds=(), *values):
        new = pointer()
        _ask(thing, method, (*kinds, pointer), *values, ctypes.byref(new))
        taken.append(new)
        return new

    begun = ole.CoInitializeEx(None, 0) >= 0   # 这条线程已经用别的方式开过，也能用，只是不归我们关
    try:
        factory = pointer()
        code = ole.CoCreateInstance(_name(_FACTORY), None, 1, _name(_FACTORY_KIND), ctypes.byref(factory))
        if code < 0:
            raise PhotoError("0x%08X" % (code & 0xFFFFFFFF))
        taken.append(factory)
        stream = pointer(shell.SHCreateMemStream(data, len(data)))
        if not stream:
            raise PhotoError("no memory")
        taken.append(stream)
        yield take, factory, take(factory, 4, (pointer, pointer, ctypes.c_int), stream, None, 0)   # CreateDecoderFromStream
    finally:
        for thing in reversed(taken):
            _release(thing)
        if begun:
            ole.CoUninitialize()


def _release(thing) -> None:
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(thing)


def _size(source) -> tuple[int, int]:
    width, height = ctypes.c_uint(), ctypes.c_uint()
    _ask(source, 3, (ctypes.c_void_p, ctypes.c_void_p), ctypes.byref(width), ctypes.byref(height))
    return width.value, height.value


def sizes(data: bytes) -> list[tuple[int, int]]:
    """里面有几张照片，各多大。通常一张；附带的小图和景深不算。"""
    with _opened(data) as (take, _factory, decoder):
        many = ctypes.c_uint()
        _ask(decoder, 12, (ctypes.c_void_p,), ctypes.byref(many))
        out = [_size(take(decoder, 13, (ctypes.c_uint,), n)) for n in range(many.value)]
        if not out or not all(w and h for w, h in out):
            raise PhotoError("no picture in it")
        return out


def picture(data: bytes, number: int, largest: int):
    """第几张（从 1 数起），彩色。点数超过 largest 的让 Windows 边取边缩小，不占满内存。"""
    from PIL import Image
    with _opened(data) as (take, factory, decoder):
        source = take(decoder, 13, (ctypes.c_uint,), number - 1)
        width, height = _size(source)
        large = width * height / largest
        if large > 1:
            width, height = (max(1, int(n / large ** .5)) for n in (width, height))
            scaler = take(factory, 11)
            _ask(scaler, 8, (ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_int), source, width, height, 3)   # 按面积平均
            source = scaler
        colour = take(factory, 10)
        _ask(colour, 8, (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_double, ctypes.c_int), source, _name(_RGB), 0, None, 0.0, 0)
        space = ctypes.create_string_buffer(width * 3 * height)
        _ask(colour, 7, (ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p), None, width * 3, len(space), space)
        return Image.frombuffer("RGB", (width, height), space, "raw", "RGB", 0, 1).copy()
