from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))


def tones(script, rate=16000):
    """[(音高或 0, 秒), …] → int16。0 是安静。"""
    parts = [(8000 * np.sin(2 * np.pi * f * np.arange(int(rate * s)) / rate) if f else np.zeros(int(rate * s))) for f, s in script]
    return np.concatenate(parts).astype(np.int16) if parts else np.zeros(0, np.int16)


def save_wav(path, data, rate=16000, channels=1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.repeat(data, channels) if channels > 1 else data).astype("<i2").tobytes())
    return Path(path)


@contextlib.contextmanager
def held(path, share=0):
    """别的程序占着一个文件。share：0 谁都不能再开，1 只许读，3 许读写、不许删。"""
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateFileW(str(path), 0x80000000, share, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "cannot hold it")
    done = []

    def let_go():
        if not done:
            done.append(kernel.CloseHandle(handle))
    try:
        yield let_go
    finally:
        let_go()


class Client:
    """最小的 MCP 客户端。"""

    def __init__(self, env):
        self.process = subprocess.Popen([sys.executable, "-B", "-m", "ruyi_audio_notes"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
        self.answers, self.number, self.raw = {}, 0, []
        threading.Thread(target=self._listen, daemon=True).start()
        self.hello = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})

    def _listen(self):
        for line in self.process.stdout:
            self.raw.append(line)
            value = json.loads(line)
            self.answers[value.get("id")] = value

    def send(self, method, params, timeout=0):
        self.number += 1
        self.process.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params}, ensure_ascii=False) + "\n").encode())
        self.process.stdin.flush()
        return self.number

    def request(self, method, params, timeout=60):
        key, end = self.send(method, params), time.monotonic() + timeout
        while key not in self.answers:
            if time.monotonic() > end or self.process.poll() is not None:
                raise AssertionError("no answer to %s %s" % (method, params))
            time.sleep(.005)
        return self.answers[key]

    def tool(self, name, **args):
        return json.loads(self.request("tools/call", {"name": name, "arguments": args})["result"]["content"][0]["text"])

    def finish(self, jid, timeout=90):
        end = time.monotonic() + timeout
        while (r := self.tool("notes_status", id=jid, waitSeconds=5)).get("state") in ("queued", "running", "cancelling"):
            if time.monotonic() > end:
                raise AssertionError("not finished: %s" % r)
        return r

    def kill(self):
        self.process.kill()
        self.process.wait(10)


class Case(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="长录音 测试-", ignore_cleanup_errors=True)
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.studio = self.base / "作品"
        self.env = {**os.environ, "RUYI_AUDIO_NOTES_STUDIO": str(self.studio), "RUYI_AUDIO_NOTES_EARS": "tests.fake_ears:Ears", "PYTHONPATH": str(HERE), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        self.clients = []
        self.addCleanup(lambda: [c.kill() for c in self.clients])

    def client(self, **env):
        self.clients.append(Client({**self.env, **env}))
        return self.clients[-1]

    def recording(self, script, name="录音 一.wav", **more):
        return save_wav(self.base / name, tones(script, more.get("rate", 16000)), **more)
