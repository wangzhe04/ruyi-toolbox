"""造小组件包、开一个隔离的用户目录、把管理器当子进程跑。不联网，不碰真的用户目录。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

MANAGER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MANAGER))

from ruyi_manager import doctor  # noqa: E402
from ruyi_manager.engine import Engine  # noqa: E402
from ruyi_manager.home import Home  # noqa: E402

# 一个真的小服务：读端口、答健康检查、看着父进程。BROKEN 让它启动失败。
SERVICE = '''
import http.server, json, os, sys, threading, time
if len(sys.argv) > 1 and sys.argv[1] == "doctor":
    sys.exit(0)
if %(broken)r:
    print("missing part", file=sys.stderr); sys.exit(3)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"ok": True, "component": "fake-service", "version": %(version)r}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(os.environ["FAKE_PORT"])), H).serve_forever()
'''
MCP = '''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "initialize": r = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}
    elif m.get("method") == "tools/list": r = {"tools": [{"name": "fake_make", "inputSchema": {}}, {"name": "fake_status", "inputSchema": {}}]}
    else: continue
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''
START = '''import os, runpy, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "app")]
runpy.run_module("fake", run_name="__main__", alter_sys=True)
'''
MODEL = b"weights" * 50


def row(data: bytes):
    return [len(data), hashlib.sha256(data).hexdigest()]


def manifest(version="1.0.0", cid="fake", kind="service", **more) -> dict:
    m = {
        "schema": "ruyi.toolbox.package.v1", "id": cid, "version": version, "kind": kind, "name": "假组件", "nameEn": "Fake", "python": "3.12.10",
        "needs": {"workbench": "3.0.0", "contract": [1, 1]}, "hardware": {"gpu": "none", "memoryMiB": 10}, "sizeMiB": {"program": 1, "models": 1}, "storesText": False, "sendsOut": False,
        "licences": [{"part": "code", "name": "fake", "licence": "Apache-2.0", "source": "https://example.com/fake"},
                     {"part": "weights", "name": "tiny", "licence": "Apache-2.0", "source": "https://example.com/tiny", "model": "tiny-model"}],
        "models": [{"id": "tiny-model", "name": "小模型", "files": {"model.bin": row(MODEL)}, "urls": []}],
        "register": {"module": "fake", "env": {"FAKE_MODEL": "{model:tiny-model}"}, "service": {"port": 8999, "portEnv": "FAKE_PORT", "health": "/health", "component": "fake-service"},
                     "provides": [{"type": "asr", "basePath": "/v1", "model": "m"}]},
        "doctor": ["doctor"],
    }
    if kind == "mcp":
        m["register"] = {"module": "fake", "mcp": {"transport": "stdio"}, "hyperlink": {"schema": 1, "studio": "{work}", "tools": {"fake_make": {"role": "submit"}, "fake_status": {"role": "status"}}}}
        m["storesText"] = True
        del m["doctor"]
    m.update(more)
    return m


def package(folder: Path, version="1.0.0", *, broken=False, models=True, extra=None, files=None, name=None, m=None, **more) -> Path:
    """写一个组件包。files 改动包里的内容而不改清单，用来模拟损坏；models 可以是「带哪几份模型」；m 是整份清单。"""
    m = m or manifest(version, **more)
    code = MCP if m["kind"] == "mcp" else SERVICE % {"broken": broken, "version": version}
    content = {"start.py": START.encode(), "app/fake/__init__.py": b"", "app/fake/__main__.py": code.encode(), "app/fake/数据.txt": ("v" + version).encode(), **(extra or {})}
    table = {n: row(d) for n, d in content.items()}
    content.update(files or {})
    target = Path(folder) / (name or "%s-%s.ruyi.zip" % (m["id"], version))
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("component.json", json.dumps(m, ensure_ascii=False))
        z.writestr("files.json", json.dumps(table, ensure_ascii=False))
        for n, d in content.items():
            z.writestr(n, d)
        for x in m["models"]:
            if models is True or models and x["id"] in models:
                for n in x["files"]:
                    z.writestr("models/%s/%s" % (x["id"], n), MODEL)
    return target


class Profile(unittest.TestCase):
    """每个用例一个带空格和中文的临时用户目录。REAL_START 之外的用例不真的启动组件，省下大半时间；None 表示全都真的启动。"""

    REAL_START: tuple | None = None

    def setUp(self):
        if self.REAL_START is not None and self._testMethodName not in self.REAL_START:
            for name in ("own_doctor", "start_service", "start_mcp"):
                stub = patch.object(doctor, name, lambda *_a: doctor.row("start", "passed", "ok", ""))
                stub.start()
                self.addCleanup(stub.stop)
        area = tempfile.TemporaryDirectory(prefix="ruyi 管理器-", ignore_cleanup_errors=True)
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.records = self.base / "用户 目录" / ".ruyi-toolbox" / "components"
        self.root = self.base / "用户 目录" / "Local" / "RuyiToolbox"
        self.env = {**os.environ, "RUYI_TOOLBOX_HOME": str(self.records.parent), "RUYI_TOOLBOX_ROOT": str(self.root), "RUYI_MANAGER_TEST_PYTHON": sys.executable,
                    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(MANAGER), "RUYI_MANAGER_PACKAGES": str(self.base / "packages")}
        for key in ("RUYI_MANAGER_TEST_KILL", "RUYI_MANAGER_TEST_TRACE"):
            self.env.pop(key, None)
        old = os.environ.get("RUYI_MANAGER_TEST_PYTHON")
        os.environ["RUYI_MANAGER_TEST_PYTHON"] = sys.executable
        self.addCleanup(lambda: os.environ.pop("RUYI_MANAGER_TEST_PYTHON") if old is None else os.environ.__setitem__("RUYI_MANAGER_TEST_PYTHON", old))
        place = patch.dict(os.environ, {"RUYI_TOOLBOX_ROOT": str(self.root), "RUYI_TOOLBOX_HOME": str(self.records.parent),
                                        "RUYI_TOOLBOX_COMPONENTS_DIR": ""})   # 不看这台电脑上真的装在哪
        place.start()
        self.addCleanup(place.stop)
        self.home = Home(self.root, self.records)
        self.recycled: list[Path] = []
        self.engine = Engine(self.home, recycle=self.recycle)

    def recycle(self, folder):
        self.recycled.append(Path(folder))
        os.rename(folder, self.base / ("recycled-%d" % len(self.recycled)))

    def package(self, version="1.0.0", **more) -> Path:
        return package(self.base / "packages", version, **more)

    def run_manager(self, *args, **env) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "ruyi_manager", *map(str, args)], env={**self.env, **env}, capture_output=True, text=True, encoding="utf-8", timeout=120)

    def record(self, cid="fake"):
        path = self.home.record(cid)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def external(self, cid="fake", version="0.0.9") -> dict:
        """用旧办法装的一份：登记指着管理器以外的目录。"""
        old = self.base / "旧 安装"
        (old / "models" / "tiny").mkdir(parents=True, exist_ok=True)
        (old / "models" / "tiny" / "model.bin").write_bytes(MODEL)
        value = {"schema": 1, "id": cid, "kind": "service", "name": "旧的", "version": version, "run": {"command": sys.executable, "args": ["-m", "x"], "cwd": str(old), "env": {"MODELS": str(old / "models")}},
                 "service": {"port": 8999, "portEnv": "FAKE_PORT", "health": "/health", "component": "old-service"}, "provides": [{"type": "asr", "model": "m"}]}
        self.records.mkdir(parents=True, exist_ok=True)
        self.home.record(cid).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return value
