"""ONNX Runtime 的一层薄皮：只有这里用得到的十几个函数，直接按它的 C 接口调用。

不用 onnxruntime 的 Python 包：它要系统里装过 Visual C++ 运行库，刚装好的 Windows 没有。sherpa-onnx 带的这一份
（长录音转写用的也是它）全编在一个文件里，什么都不缺。C 接口的函数表只往后加、不改次序，微软写明了这一条；
用哪一份 DLL 由 requirements-win.txt 里的摘要定死。
"""
from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_char_p, c_int, c_int64, c_size_t, c_void_p
import os
from pathlib import Path

import numpy as np

API = 17   # 要的是这一版的函数表，后面的版本都带着它
# 函数在表里的第几个
_TABLE = {"message": 2, "env": 3, "quiet": 6, "session": 8, "run": 9, "options": 10, "level": 22, "intra": 24, "inter": 25, "input": 36, "output": 37, "tensor": 49, "data": 51,
          "kind": 60, "rank": 61, "shape": 62, "info": 65, "memory": 69, "free": 76, "allocator": 78, "drop_env": 92, "drop_status": 93, "drop_memory": 94, "drop_session": 95, "drop_value": 96,
          "drop_info": 99, "drop_options": 100}
_FLOAT = 1


class RuntimeProblem(Exception):
    pass


class _Base(ctypes.Structure):
    _fields_ = [("GetApi", ctypes.CFUNCTYPE(c_void_p, ctypes.c_uint32)), ("GetVersionString", ctypes.CFUNCTYPE(c_char_p))]


def library() -> Path:
    """DLL 在哪。组件包里在 lib/sherpa_onnx/lib 下面。"""
    if custom := os.environ.get("RUYI_SCAN_TEXT_ONNXRUNTIME"):
        return Path(custom)
    import importlib.util
    found = importlib.util.find_spec("sherpa_onnx")
    places = [Path(p) for p in (found.submodule_search_locations if found else ())]
    return next((p / "lib" / "onnxruntime.dll" for p in places if (p / "lib" / "onnxruntime.dll").is_file()), Path("onnxruntime.dll"))


class Runtime:
    def __init__(self, path=None):
        path = Path(path or library())
        if not path.is_absolute():   # 不写全路径的话，Windows 会拿系统文件夹里别的版本来用
            raise RuntimeProblem("找不到 onnxruntime.dll")
        try:
            dll = ctypes.CDLL(str(path), winmode=0x100 | 0x800) if os.name == "nt" else ctypes.CDLL(str(path))   # 它要的只从自己的文件夹和系统文件夹里找
        except OSError as exc:
            raise RuntimeProblem("onnxruntime.dll 载入失败：%s" % (exc.strerror or exc)) from None
        if not hasattr(dll, "OrtGetApiBase"):
            raise RuntimeProblem("这个 onnxruntime.dll 不对")
        dll.OrtGetApiBase.restype = POINTER(_Base)
        base = dll.OrtGetApiBase().contents
        self.version, table = base.GetVersionString().decode(), base.GetApi(API)
        if not table:
            raise RuntimeProblem("onnxruntime.dll 太旧（%s）" % self.version)
        self.dll, self.table = dll, ctypes.cast(table, POINTER(c_void_p))
        self.env, self.memory, self.allocator = c_void_p(), c_void_p(), c_void_p()
        self.do("env", c_int(3), c_char_p(b"ruyi"), byref(self.env))   # 3：只报错误
        self.do("quiet", self.env)   # 微软的库在 Windows 上会记使用情况，这里不要
        self.do("memory", c_int(1), c_int(0), byref(self.memory))
        self.do("allocator", byref(self.allocator))

    def call(self, name, restype, *args):
        return ctypes.CFUNCTYPE(restype, *[type(a) if isinstance(a, ctypes._SimpleCData) else c_void_p for a in args])(self.table[_TABLE[name]])(*args)

    def do(self, name, *args) -> None:
        """会出错的函数都回一个「状态」，没出错是空的。"""
        if status := self.call(name, c_void_p, *args):
            text = self.call("message", c_char_p, c_void_p(status)).decode("utf-8", "replace")
            self.call("drop_status", None, c_void_p(status))
            raise RuntimeProblem(text)

    def _name(self, what, session) -> bytes:
        text = c_void_p()
        self.do(what, session, c_size_t(0), self.allocator, byref(text))
        name = ctypes.string_at(text)
        self.do("free", self.allocator, text)
        return name


class Session:
    """一个模型：一个浮点数组进，一个浮点数组出。"""

    def __init__(self, runtime: Runtime, model: bytes, threads: int):
        self.runtime, self.handle, options = runtime, c_void_p(), c_void_p()
        runtime.do("options", byref(options))
        try:
            runtime.do("intra", options, c_int(threads))
            runtime.do("inter", options, c_int(1))
            runtime.do("level", options, c_int(3))
            runtime.do("session", runtime.env, c_char_p(model), c_size_t(len(model)), options, byref(self.handle))   # 给内容，不给路径：文件夹的名字里有中文也不要紧
        finally:
            runtime.call("drop_options", None, options)
        self.input, self.output = runtime._name("input", self.handle), runtime._name("output", self.handle)

    def run(self, value: np.ndarray) -> np.ndarray:
        if not self.handle:
            raise RuntimeProblem("模型已经关掉了")
        r, value = self.runtime, np.ascontiguousarray(value, np.float32)
        given, made, info = c_void_p(), c_void_p(), c_void_p()
        shape = (c_int64 * value.ndim)(*value.shape)
        r.do("tensor", r.memory, c_void_p(value.ctypes.data), c_size_t(value.nbytes), ctypes.cast(shape, c_void_p), c_size_t(value.ndim), c_int(_FLOAT), byref(given))
        try:
            names, outs = (c_char_p * 1)(self.input), (c_char_p * 1)(self.output)
            r.do("run", self.handle, c_void_p(), ctypes.cast(names, c_void_p), byref(given), c_size_t(1), ctypes.cast(outs, c_void_p), c_size_t(1), byref(made))
            r.do("info", made, byref(info))
            kind, rank, data = c_int(), c_size_t(), c_void_p()
            r.do("kind", info, byref(kind))
            r.do("rank", info, byref(rank))
            if kind.value != _FLOAT:
                raise RuntimeProblem("模型给出的不是浮点数")
            size = (c_int64 * rank.value)()
            r.do("shape", info, ctypes.cast(size, c_void_p), rank)
            r.do("data", made, byref(data))
            return np.ctypeslib.as_array(ctypes.cast(data, POINTER(ctypes.c_float)), tuple(size)).copy()
        finally:
            for name, one in (("drop_info", info), ("drop_value", made), ("drop_value", given)):
                if one:
                    r.call(name, None, one)

    def close(self) -> None:
        if self.handle:
            self.runtime.call("drop_session", None, self.handle)
            self.handle = c_void_p()
