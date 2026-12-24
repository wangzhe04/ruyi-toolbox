"""把录音变成 16 kHz 单声道。Windows 上用系统自带的解码器（Media Foundation），不带任何第三方解码库。

只打开本机文件：先看文件头认格式，再用文件句柄交给系统，不给它网址，也就不会联网。

numpy 用到时才载入：服务一启动就要答得上来，载入它在很忙的电脑上要好几秒。
"""
from __future__ import annotations

import os
from pathlib import Path
import struct
import wave

RATE = 16000
MAX_MS = 125 * 60 * 1000   # 两小时，留五分钟余地
NOTHING = "这个文件里没有声音。如果是录音机或录音软件录的 WAV，可能是录的时候断了电，文件没有正常收尾：请用录音软件的修复功能另存一份再试。"


class SoundError(Exception):
    """给用户看的原因。code 给程序看。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def sniff(path) -> str:
    """按文件头认格式，不信扩展名。认不出回空串。"""
    with open(path, "rb") as fh:
        head = fh.read(4096)
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE" or head[:4] == b"RF64":
        return "wav"
    if head[4:8] == b"ftyp":
        return "mp4"   # m4a、mp4、mov
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:16] == bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c"):
        return "wma"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    if head[:3] == b"ID3" or len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        return "mp3"   # 也包括裸的 AAC
    return ""


def check_path(value) -> Path:
    """只看写法，不碰磁盘。"""
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise SoundError("path", "没有给出录音文件的位置。")
    path = Path(value.strip().strip('"'))
    if not path.is_absolute() or str(path).startswith("\\\\"):
        raise SoundError("path", "请给出这台电脑上录音文件的完整路径，例如 D:\\录音\\周会.m4a。不支持网址和网络共享。")
    return path


def check_file(value) -> Path:
    """提示里不写文件名：做到一半出的错会存进如意的项目记录。"""
    path = check_path(value)
    try:
        if not path.is_file():
            raise SoundError("not_found", "找不到这个录音文件。它可能被移动、改名或删除了，请核对位置。")
        if not path.stat().st_size:
            raise SoundError("empty", "这个录音文件是空的。")
        kind = sniff(path)
    except OSError as exc:
        raise SoundError("unreadable", "读不了这个录音文件（%s）。它可能正被别的程序占用。" % (exc.strerror or exc)) from None
    if not kind:
        raise SoundError("format", "认不出这个文件的格式。支持 wav、mp3、m4a、aac、flac、wma，以及 mp4、mov 视频里的声音。")
    return path


def hold(path):
    """一直开着录音文件：别人还能改名、移走、删除它，但改不了里面的内容。这样名字后来指着谁都不要紧。"""
    if os.name != "nt":
        return open(path, "rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0x80000000, 1 | 4, None, 3, 0, None)   # 读；许别人读和删，不许写
    if handle in (None, wintypes.HANDLE(-1).value):
        raise SoundError("unreadable", "读录音文件时出错（代码 %d）。它可能正被别的程序占用，例如还在录。" % ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")


_V1, _V2 = (44100, 48000, 32000), (22050, 24000, 16000)
_RATES = {3: _V1, 2: _V2, 0: (11025, 12000, 8000)}
_LOW = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
_KBPS = {(3, 1): (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), (3, 2): (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
         (3, 3): tuple(range(0, 449, 32)), (2, 3): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256), (2, 1): _LOW, (2, 2): _LOW}


def _frame(d, at: int):
    """这里是不是一帧 mp3 或 AAC：回 (多少字节, 多少秒)，不是就回 None。"""
    if at + 7 > len(d) or d[at] != 0xFF or d[at + 1] & 0xE0 != 0xE0:
        return None
    a, b = d[at + 1], d[at + 2]
    if a & 0xF6 == 0xF0:   # AAC
        rate = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350, 0, 0, 0)[b >> 2 & 15]
        size = (d[at + 3] & 3) << 11 | d[at + 4] << 3 | d[at + 5] >> 5
        return (size, 1024 * ((d[at + 6] & 3) + 1) / rate) if rate and size > 7 else None
    version, layer = a >> 3 & 3, a >> 1 & 3
    if version == 1 or layer == 0 or b >> 4 in (0, 15) or b >> 2 & 3 == 3:
        return None
    rate, bits, pad = _RATES[version][b >> 2 & 3], _KBPS[3 if version == 3 else 2, layer][b >> 4] * 1000, b >> 1 & 1
    if layer == 3:
        return (12 * bits // rate + pad) * 4, 384 / rate
    many = 576 if layer == 1 and version != 3 else 1152
    return many // 8 * bits // rate + pad, many / rate


def count(path) -> tuple[int, bool]:
    """mp3 和裸 AAC 里没有写总长度，系统只按开头的码率估，能差好几倍。逐帧数一遍：(毫秒, 中间有没有坏掉的一截)。"""
    import mmap
    seconds, hole, lost = 0.0, False, 0
    with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as d:
        at = 0
        while at < len(d):
            if frame := _frame(d, at):
                if lost > 4096 and seconds:   # 结尾的歌名、封面之类后面不会再有声音，不算
                    hole = True
                at, seconds, lost = at + frame[0], seconds + frame[1], 0
                continue
            if d[at:at + 3] == b"ID3" and at + 10 <= len(d):   # 开头，或几个文件接起来时的中间
                at += 10 + (d[at + 6] << 21 | d[at + 7] << 14 | d[at + 8] << 7 | d[at + 9])
                continue
            while True:   # 找下一处连着两帧都对的地方
                after = d.find(b"\xff", at + 1)
                lost += (after if after > 0 else len(d)) - at
                at = after if after > 0 else len(d)
                if after < 0 or (frame := _frame(d, at)) and (at + frame[0] >= len(d) or _frame(d, at + frame[0])):
                    break
    return round(seconds * 1000), hole


def stated(path):
    """文件自己写明有多长（毫秒）。没写、写的是「还不知道」，回 None；这里看不出来的格式回 False，由解码器说。

    解码器说的长度是照现有的内容算的：复制到一半的文件，它说一半就是全部。要知道缺没缺，只能看文件自己的话。"""
    kind = sniff(path)
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        if kind == "wav":
            head, rate, large = fh.read(12), 0, None
            while len(row := fh.read(8)) == 8:
                name, many = row[:4], int.from_bytes(row[4:], "little")
                if name == b"data":
                    if many == 0xFFFFFFFF and large is not None:   # 超过 4 GB 的写法
                        many = large
                    here = size - fh.tell()
                    if not rate or not many or many >= 0x7FFFF000 and many > here:   # 边录边写的程序先填一个「还不知道」
                        return None
                    at = fh.tell() + many
                    for after in (at, at + 1, 8 + int.from_bytes(head[4:8], "little")):   # 后面又接着一个 WAV：解码器只念第一个，不能说念完了
                        fh.seek(after)
                        if fh.read(4) == b"RIFF":
                            return None
                    return many * 1000 // rate
                body = fh.read(many + many % 2) if many < 1 << 16 else b""
                if name == b"fmt ":
                    form, _channels, hertz, rate, block = struct.unpack_from("<HHIIH", body.ljust(14, b"\0"))
                    if form in (1, 3, 0xFFFE):   # 没有压缩的：每秒多少字节自己算。有的程序这一格写错，Windows 不看它
                        rate = hertz * block
                elif name == b"ds64" and head[:4] == b"RF64":
                    large = int.from_bytes(body[8:16], "little")
                elif len(body) < many:
                    fh.seek(many + many % 2, 1)
            return None
        if kind != "mp3":
            return False
        at = 0
        while (row := fh.read(10))[:3] == b"ID3" and len(row) == 10:   # 歌名和封面，封面可能有好几 MB
            at += 10 + (row[6] << 21 | row[7] << 14 | row[8] << 7 | row[9])
            fh.seek(at)
        fh.seek(at)
        data = fh.read(1 << 20)
    at = 0
    while 0 <= at < len(data) and not ((frame := _frame(data, at)) and _frame(data, at + frame[0])):
        at = data.find(b"\xff", at + 1)
    if not 0 <= at < len(data) - 200 or data[at + 1] & 0xF6 == 0xF0:   # AAC 没有这样的表
        return None
    first = data[at:at + 200]
    mono, side = first[3] >> 6 == 3, first[1] >> 3 & 3 == 3   # 第一帧里可能放着一张表：总共多少帧
    table = 4 + ((17 if mono else 32) if side else (9 if mono else 17))
    if first[table:table + 4] in (b"Xing", b"Info") and first[table + 7] & 1:
        many = int.from_bytes(first[table + 8:table + 12], "big")
    elif first[36:40] == b"VBRI":
        many = int.from_bytes(first[50:54], "big")
    else:
        return None
    return round(many * _frame(data, at)[1] * 1000) or None


def open_sound(path):
    """回一个可以逐块读的来源：.duration_ms（现有的内容有多长，可能不知道，为 None）、.stated_ms（文件自己写明有多长，没写就是 None）、
    .hole（中间坏了一截）、.blocks()、.close()。"""
    return WindowsSound(path) if os.name == "nt" else PlainWave(path)


class PlainWave:
    """只认 16 bit 的 WAV。给非 Windows 上跑测试用。"""
    hole = False

    def __init__(self, path):
        try:
            self.file = wave.open(str(path), "rb")
        except (wave.Error, EOFError):
            raise SoundError("format", "这个系统上只能读 WAV。") from None
        if self.file.getsampwidth() != 2:
            raise SoundError("format", "这个系统上只能读 16 bit 的 WAV。")
        self.duration_ms = self.file.getnframes() * 1000 // self.file.getframerate()
        self.stated_ms = stated(path)

    def blocks(self):
        import numpy as np
        rate, channels = self.file.getframerate(), self.file.getnchannels()
        while data := self.file.readframes(rate):
            a = np.frombuffer(data, "<i2").reshape(-1, channels).mean(axis=1)
            if rate != RATE:
                n = len(a) * RATE // rate
                a = np.interp(np.arange(n) * rate / RATE, np.arange(len(a)), a)
            yield a.astype(np.int16)

    def close(self):
        self.file.close()


# ── Media Foundation ────────────────────────────────────────────────────

REASONS = {
    0xC00D36C4: "Windows 解不开这种格式。请先另存为 m4a、mp3 或 wav 再试。",
    0xC00D36B4: "Windows 解不开这种格式。请先另存为 m4a、mp3 或 wav 再试。",
    0xC00D5212: "Windows 里没有这种声音的解码器。请先另存为 m4a、mp3 或 wav 再试。",
    0xC00D36B3: "这个文件里没有声音。",
    0xC00D36E5: "这个文件不完整或已经损坏，可能没有录完或没有复制完。",
    0xC00D3E85: "这个文件损坏了，读到一半读不下去。",
}


def _guid(text: str):
    import ctypes
    import uuid
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


class WindowsSound:
    ANY, FIRST_AUDIO, SOURCE = 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF
    _started = False

    def __init__(self, path):
        import ctypes
        from ctypes import wintypes
        self.counted, self.hole = count(path) if sniff(path) == "mp3" else (None, False)
        self.c, self.w = ctypes, wintypes
        self.reader = self.stream = None
        try:
            ole, self.plat, readwrite = ctypes.OleDLL("ole32"), ctypes.OleDLL("mfplat"), ctypes.OleDLL("mfreadwrite")
        except OSError:
            raise SoundError("no_media", "这个 Windows 没有媒体功能（常见于名字带 N 的版本）。请在「设置 → 系统 → 可选功能」里安装「媒体功能包」。") from None
        try:
            ole.CoInitializeEx(None, 0)
        except OSError:
            pass   # 这个线程已经初始化过，方式不同也能用
        try:
            if not WindowsSound._started:
                self.plat.MFStartup(0x20070, 1)   # 1 = 不要网络部分
                WindowsSound._started = True
            self.stream = ctypes.c_void_p()
            self.plat.MFCreateFile(1, 0, 0, ctypes.c_wchar_p(str(path)), ctypes.byref(self.stream))
            self.reader = ctypes.c_void_p()
            readwrite.MFCreateSourceReaderFromByteStream(self.stream, None, ctypes.byref(self.reader))
            self._call(self.reader, 4, (wintypes.DWORD, wintypes.BOOL), self.ANY, 0)
            self._call(self.reader, 4, (wintypes.DWORD, wintypes.BOOL), self.FIRST_AUDIO, 1)
            wanted = self._wanted()
            try:
                self._call(self.reader, 7, (wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p), self.FIRST_AUDIO, None, wanted)
            finally:
                self._release(wanted)
            self.duration_ms = self._duration() if self.counted is None else self.counted
            self.stated_ms = self.duration_ms if (told := stated(path)) is False else told
        except OSError as exc:
            self.close()
            raise self._explain(exc) from None

    @staticmethod
    def _explain(exc: OSError) -> SoundError:
        code = (exc.winerror or 0) & 0xFFFFFFFF
        if code >> 16 == 0x8007 and code not in REASONS:   # 读文件本身出的错，不是格式的问题
            return SoundError("unreadable", "读录音文件时出错（代码 0x%08X）。它所在的磁盘可能被拔掉了，或者正被别的程序占用。" % code)
        return SoundError("format", REASONS.get(code, "Windows 打不开这个录音（代码 0x%08X）。请先另存为 m4a、mp3 或 wav 再试。" % code))

    def _call(self, thing, index, types=(), *args):
        c = self.c
        table = c.cast(c.cast(thing, c.POINTER(c.c_void_p))[0], c.POINTER(c.c_void_p))
        return c.WINFUNCTYPE(c.HRESULT, c.c_void_p, *types)(table[index])(thing, *args)

    def _release(self, thing):
        c = self.c
        if thing:
            table = c.cast(c.cast(thing, c.POINTER(c.c_void_p))[0], c.POINTER(c.c_void_p))
            c.WINFUNCTYPE(c.c_ulong, c.c_void_p)(table[2])(thing)

    def _wanted(self):
        """16 kHz、单声道、16 bit。重采样和合并声道都由 Windows 做。"""
        c = self.c
        kind = c.c_void_p()
        self.plat.MFCreateMediaType(c.byref(kind))
        audio, pcm = _guid("73647561-0000-0010-8000-00AA00389B71"), _guid("00000001-0000-0010-8000-00AA00389B71")
        for key, value in (("48eba18e-f8c9-4687-bf11-0a74c9f96a8f", audio), ("f7e34c9a-42e8-4714-b74b-cb29d72c35e5", pcm)):
            self._call(kind, 24, (c.c_void_p, c.c_void_p), c.byref(_guid(key)), c.byref(value))
        for key, value in (("5faeeae7-0290-4c31-9e8a-c534f68d9dba", RATE), ("37e48bf5-645e-4c5b-89de-ada9e29b696a", 1), ("f2deb57f-40fa-4764-aa33-ed4f2d1ff669", 16),
                           ("322de230-9eeb-43bd-ab7a-ff412251541d", 2), ("1aab75c8-cfef-451c-ab95-ac034b8e1731", 2 * RATE)):
            self._call(kind, 21, (c.c_void_p, c.c_uint32), c.byref(_guid(key)), value)
        return kind

    def _duration(self):
        c = self.c
        value = (c.c_uint64 * 3)()   # PROPVARIANT：前 8 字节里是类型，后面是数
        try:
            self._call(self.reader, 12, (self.w.DWORD, c.c_void_p, c.c_void_p), self.SOURCE, c.byref(_guid("6c990d33-bb8e-477a-8598-0d5d96fcd88a")), c.byref(value))
        except OSError:
            return None
        return value[1] // 10000 if value[0] & 0xFFFF == 21 else None

    def blocks(self):
        """逐块给出 int16。时间轴上缺的一小段补成静音，后面的时间才不会往前错。"""
        import numpy as np
        c, w, at = self.c, self.w, 0
        while True:
            index, flags, stamp, sample = w.DWORD(), w.DWORD(), c.c_int64(), c.c_void_p()
            try:
                self._call(self.reader, 9, (w.DWORD, w.DWORD, c.c_void_p, c.c_void_p, c.c_void_p, c.c_void_p),
                           self.FIRST_AUDIO, 0, c.byref(index), c.byref(flags), c.byref(stamp), c.byref(sample))
                if sample:
                    buffer, data, size = c.c_void_p(), c.c_void_p(), w.DWORD()
                    self._call(sample, 41, (c.c_void_p,), c.byref(buffer))
                    self._call(buffer, 3, (c.c_void_p, c.c_void_p, c.c_void_p), c.byref(data), None, c.byref(size))
                    block = np.frombuffer(c.string_at(data, size.value), "<i2")
                    self._call(buffer, 4)
                    self._release(buffer)
                    self._release(sample)
                    gap = stamp.value * RATE // 10_000_000 - at
                    if self.counted is None and RATE // 10 < gap < 600 * RATE:   # mp3 的时间戳也是估的，不能照着补
                        yield np.zeros(gap, np.int16)
                        at += gap
                    at += len(block)
                    yield block
            except OSError as exc:
                error = self._explain(exc)
                error.code = "damaged" if error.code == "format" else error.code   # 打得开，读到一半不行了
                raise error from None
            if flags.value & 1:
                raise SoundError("damaged", REASONS[0xC00D3E85])
            if flags.value & 2:
                return

    def close(self):
        self._release(self.reader)
        self._release(self.stream)
        self.reader = self.stream = None
