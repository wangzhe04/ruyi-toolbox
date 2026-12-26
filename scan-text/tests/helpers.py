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

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))


def sheet(bars):
    """一页白纸上几条黑杠。bars：[宽几格 或 (宽几格, 高几像素), …]，一格 20 像素。假的识别按宽度认字。"""
    image = Image.new("RGB", (400, max(200, 60 + 50 * len(bars))), "white")
    draw, y = ImageDraw.Draw(image), 30
    for bar in bars:
        units, high = bar if isinstance(bar, tuple) else (bar, 20)
        draw.rectangle([40, y, 40 + 20 * units - 1, y + high - 1], fill="black")
        y += high + 18
    return image


def save_pages(path, pages):
    """按扩展名写成 PDF、TIFF 或单页图片。"""
    images, kind = [sheet(bars) for bars in pages], Path(path).suffix.lower()
    if kind == ".pdf":
        images[0].save(path, "PDF", save_all=True, append_images=images[1:], resolution=200)
    elif kind in (".tif", ".tiff"):
        images[0].save(path, "TIFF", save_all=True, append_images=images[1:], compression="tiff_deflate")
    else:
        assert len(images) == 1
        images[0].save(path)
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
        self.process = subprocess.Popen([sys.executable, "-B", "-m", "ruyi_scan_text"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
        self.answers, self.number, self.raw = {}, 0, []
        threading.Thread(target=self._listen, daemon=True).start()
        self.hello = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})

    def _listen(self):
        for line in self.process.stdout:
            self.raw.append(line)
            value = json.loads(line)
            self.answers[value.get("id")] = value

    def send(self, method, params):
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
        while (r := self.tool("scan_status", id=jid, waitSeconds=5)).get("state") in ("queued", "running", "cancelling"):
            if time.monotonic() > end:
                raise AssertionError("not finished: %s" % r)
        return r

    def kill(self):
        self.process.kill()
        self.process.wait(60)   # 电脑很忙时，被结束的进程也要好一会儿才真的没了


class Case(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="扫描件 测试-", ignore_cleanup_errors=True)
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.studio = self.base / "作品"
        self.env = {**os.environ, "RUYI_SCAN_TEXT_STUDIO": str(self.studio), "RUYI_SCAN_TEXT_EYES": "tests.fake_eyes:Eyes", "PYTHONPATH": str(HERE), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        self.clients = []
        self.addCleanup(lambda: [c.kill() for c in self.clients])

    def client(self, **env):
        self.clients.append(Client({**self.env, **env}))
        return self.clients[-1]

    def scan(self, pages, name="合同 一.pdf"):
        return save_pages(self.base / name, pages)
