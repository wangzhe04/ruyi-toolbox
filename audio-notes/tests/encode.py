"""用 Windows 自带的编码器写 m4a 和 mp3，测试就不用带音频文件。"""
import ctypes
from ctypes import wintypes
import uuid

P = ctypes.c_void_p


def guid(text):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def call(thing, index, types=(), *args):
    table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(P))[0], ctypes.POINTER(P))
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, P, *types)(table[index])(thing, *args)


def free(thing):
    table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(P))[0], ctypes.POINTER(P))
    ctypes.WINFUNCTYPE(ctypes.c_ulong, P)(table[2])(thing)


KIND = {"pcm": "00000001-0000-0010-8000-00AA00389B71", "aac": "00001610-0000-0010-8000-00AA00389B71", "mp3": "00000055-0000-0010-8000-00AA00389B71"}


def encode(data, rate, path, kind, average=0):
    plat, rw = ctypes.OleDLL("mfplat"), ctypes.OleDLL("mfreadwrite")
    plat.MFStartup(0x20070, 1)

    def media(name, average):
        out = P()
        plat.MFCreateMediaType(ctypes.byref(out))
        for key, value in (("48eba18e-f8c9-4687-bf11-0a74c9f96a8f", "73647561-0000-0010-8000-00AA00389B71"), ("f7e34c9a-42e8-4714-b74b-cb29d72c35e5", KIND[name])):
            call(out, 24, (P, P), ctypes.byref(guid(key)), ctypes.byref(guid(value)))
        rows = [("5faeeae7-0290-4c31-9e8a-c534f68d9dba", rate), ("37e48bf5-645e-4c5b-89de-ada9e29b696a", 1), ("1aab75c8-cfef-451c-ab95-ac034b8e1731", average)]
        if name != "mp3":
            rows.append(("f2deb57f-40fa-4764-aa33-ed4f2d1ff669", 16))
        if name == "pcm":
            rows.append(("322de230-9eeb-43bd-ab7a-ff412251541d", 2))
        for key, value in rows:
            call(out, 21, (P, ctypes.c_uint32), ctypes.byref(guid(key)), value)
        return out
    writer, index = P(), wintypes.DWORD()
    rw.MFCreateSinkWriterFromURL(ctypes.c_wchar_p(str(path)), None, None, ctypes.byref(writer))
    call(writer, 3, (P, P), media(kind, average or (12000 if kind == "aac" else 16000)), ctypes.byref(index))
    call(writer, 4, (wintypes.DWORD, P, P), index, media("pcm", 2 * rate), None)
    call(writer, 5)
    raw = data.astype("<i2").tobytes()
    for i in range(0, len(raw), 2 * rate):
        piece, buffer, where, sample = raw[i:i + 2 * rate], P(), P(), P()
        plat.MFCreateMemoryBuffer(len(piece), ctypes.byref(buffer))
        call(buffer, 3, (P, P, P), ctypes.byref(where), None, None)
        ctypes.memmove(where, piece, len(piece))
        call(buffer, 4)
        call(buffer, 6, (wintypes.DWORD,), len(piece))
        plat.MFCreateSample(ctypes.byref(sample))
        call(sample, 42, (P,), buffer)
        call(sample, 36, (ctypes.c_int64,), i // 2 * 10_000_000 // rate)
        call(sample, 38, (ctypes.c_int64,), len(piece) // 2 * 10_000_000 // rate)
        call(writer, 6, (wintypes.DWORD, P), index, sample)
        free(sample)
        free(buffer)
    call(writer, 11)
    free(writer)
