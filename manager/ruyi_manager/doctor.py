"""体检：文件齐不齐、依赖能不能用、照如意的办法能不能启动。只读，不改安装，不联网，不读用户的作品。

每一项回 {name, status, code, message}。status 是 passed、failed 或 skipped；code 给程序看，不随文字改变。
"""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
import time

from . import __version__
from .fsops import ManagerError, free_bytes, read_json
from .home import Home
from .package import refused_by_ruyi
from .store import compare, python_listing

SCHEMA = "ruyi.toolbox.doctor.v1"
START_SEC = int(os.environ.get("RUYI_MANAGER_START_SEC") or 60)   # 如意自己只等 20 秒；第一次启动杀毒软件要扫一遍，这里放宽，超过 20 秒会提醒
OWN_SEC = 180


def row(name: str, status: str, code: str, message: str) -> dict:
    return {"name": name, "status": status, "code": code, "message": message}


def folder_problems(home: Home, cid: str, folder: str, deep: bool) -> list[str]:
    """程序、依赖、Python 和模型，一处不对就算坏了。"""
    base = home.component(cid) / folder
    try:
        m = home.manifest(cid, folder)
        files = read_json(base / "files.json")
        kept = read_json(base / "lib.json")
        if not isinstance(files, dict) or not files or m.get("adopt") and not kept:
            return ["%s 的文件清单丢了" % folder]
        return (compare(base, files, deep, folder) or (compare(base / "lib", kept["files"], deep, folder + " 的运行库") if kept else [])
                or python_problems(base, deep) or [p for x in m.get("models", []) for p in model_problems(base, x, deep)])
    except (ValueError, TypeError, KeyError, OSError, ManagerError):
        return ["%s 的清单损坏" % folder]


def python_problems(base: Path, deep: bool) -> list[str]:
    if os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
        return []
    listing = python_listing(base / "python")
    return compare(base / "python", listing["files"], deep, "自带的 Python") if listing else ["自带的 Python 不完整"]


def model_problems(base: Path, model: dict, deep: bool) -> list[str]:
    folder = base / "models" / model["id"]
    if not folder.is_dir():
        return [] if model.get("optional") else ["缺少模型「%s」" % model["name"]]
    return compare(folder, model["files"], deep, "模型「%s」" % model["name"])


def examine(home: Home, cid: str, folder: str, deep: bool) -> list[dict]:
    """检查一个版本文件夹。它不必已经登记，所以安装时能先体检再切换。"""
    try:
        m = home.manifest(cid, folder)
    except ManagerError as exc:
        return [row("files", "failed", "manifest_damaged", str(exc))]
    bad = folder_problems(home, cid, folder, deep)
    out = [row("files", "failed", "files_damaged", bad[0] + "。用组件包重新安装可以修好") if bad else row("files", "passed", "ok", "程序、运行库和模型的文件都完整，内容逐个核对过" if deep else "程序、运行库和模型的文件都在，大小也对（没有逐个核对内容；怀疑文件坏了，用组件包重新安装会逐个核对）")]
    out += [row("model", "skipped", "model_optional", "可选的模型「%s」没有装" % x["name"]) for x in m.get("models", [])
            if x.get("optional") and not (home.component(cid) / folder / "models" / x["id"]).is_dir()]
    if bad:
        return out + [row("start", "skipped", "not_tried", "文件不完整，没有试着启动")]
    try:
        record = home.registration(m, folder)
    except (ManagerError, KeyError, TypeError) as exc:
        return out + [row("registration", "failed", "registration_invalid", str(exc))]
    if m.get("doctor"):
        out.append(own_doctor(record, m["doctor"]))
    out.append(start_service(record) if m["kind"] == "service" else start_mcp(record))
    return out


# ── 起一个子进程，保证它不会留下 ────────────────────────────────────────

class Child:
    """照登记启动。放进一个作业对象：管理器正常结束、报错或被强杀，它都会跟着结束。"""

    def __init__(self, record: dict, extra: dict | None = None, args: list | None = None, stdin=subprocess.DEVNULL):
        run = record["run"]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "RUYI_MANAGER_TEST"))}
        env.update({**run["env"], "RUYI_TOOLBOX_PARENT_PID": str(os.getpid()), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **(extra or {})})
        flags = 0x08000000 if os.name == "nt" else 0   # 不闪黑窗口
        self.tail: list[bytes] = []
        self.process = subprocess.Popen([run["command"], *run["args"], *(args or [])], cwd=run["cwd"], env=env, stdin=stdin,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        self.job = _job(self.process)
        self.reader = threading.Thread(target=self._drain, daemon=True)
        self.reader.start()

    def _drain(self):
        while block := self.process.stderr.read1(4096):
            self.tail.append(block)
            del self.tail[:-8]

    def last_words(self) -> str:
        self.reader.join(1)
        lines = [x.strip() for x in b"".join(self.tail).decode("utf-8", "replace").splitlines() if x.strip()]
        return lines[-1][:300] if lines else ""

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(10)
        for pipe in (self.process.stdout, self.process.stdin):
            if pipe:
                try:
                    pipe.close()
                except OSError:
                    pass
        if self.job:
            import ctypes
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(self.job))


def _job(process):
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    job = kernel.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.LimitFlags = 0x2000   # 最后一个句柄关掉时，里面的进程全部结束
    if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) and kernel.AssignProcessToJobObject(job, int(process._handle)):
        return job
    return None


# ── 三种检查 ─────────────────────────────────────────────────────────────

ADVICE = "注意："


def own_doctor(record: dict, args: list) -> dict:
    """组件自己的体检命令。退出码 0 算通过。它写的「注意：……」给用户看，别的不看。"""
    said = []
    try:
        with Child(record, args=args) as child:
            def listen():
                for line in child.process.stdout:   # 一直读完，不然它写满了会停在那里
                    text = line.decode("utf-8", "replace").strip()
                    if text.startswith(ADVICE) and len(said) < 3:
                        said.append(text[:300])
            reader = threading.Thread(target=listen, daemon=True)
            reader.start()
            try:
                code = child.process.wait(OWN_SEC)
            except subprocess.TimeoutExpired:
                return row("component", "failed", "doctor_timeout", "组件自己的体检 %d 秒没有做完" % OWN_SEC)
            if code:
                return row("component", "failed", "doctor_failed", "组件自己的体检没有通过：%s" % (child.last_words() or "退出码 %d" % code))
            reader.join(2)
    except OSError as exc:
        return row("component", "failed", "cannot_start", "程序启动不了：%s" % exc)
    return row("component", "passed", "advice", " ".join(said)) if said else row("component", "passed", "ok", "依赖都能用")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_service(record: dict) -> dict:
    """照如意的办法拉起来，看健康检查认不认得出是它，然后关掉。用的是空闲端口，不碰正在运行的那一个。"""
    service, port, began = record["service"], free_port(), time.monotonic()
    try:
        with Child(record, {service["portEnv"]: str(port)}) as child:
            while time.monotonic() - began < START_SEC:
                if child.process.poll() is not None:
                    return row("start", "failed", "exited", "启动后马上退出了：%s" % (child.last_words() or "退出码 %d" % child.process.returncode))
                try:
                    link = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    link.request("GET", service["health"])
                    answer = link.getresponse()
                    body = json.loads(answer.read(1 << 16))
                    link.close()
                except (OSError, ValueError, http.client.HTTPException):
                    time.sleep(.1)
                    continue
                if answer.status != 200 or not isinstance(body, dict) or body.get("component") != service["component"]:
                    return row("start", "failed", "wrong_health", "健康检查的回答不对，如意不会认它")
                if body.get("version") != record["version"]:
                    return row("start", "failed", "wrong_version", "启动的是 %s 版，应该是 %s" % (body.get("version"), record["version"]))
                models = {p.get("type"): p.get("model") for p in record.get("provides", []) if isinstance(p, dict)}
                if {"asr-stream", "asr"} <= models.keys():
                    offline = body.get("offline")
                    if not isinstance(offline, dict) or not offline.get("model") or offline["model"] != models["asr"]:
                        return row("start", "failed", "offline_unavailable",
                                   "整句识别模型未就绪，请检查模型文件和可用内存。 / Offline recognition unavailable. Check model files and memory.")
                took = time.monotonic() - began
                if took > 20:
                    return row("start", "passed", "slow_start", "能启动，但用了 %d 秒。如意只等 20 秒，第一次可能显示没起来，重试即可" % took)
                return row("start", "passed", "ok", "能启动，用了 %.1f 秒" % took)
            return row("start", "failed", "start_timeout", "%d 秒内没有启动好" % START_SEC)
    except OSError as exc:
        return row("start", "failed", "cannot_start", "程序启动不了：%s" % exc)


def start_mcp(record: dict) -> dict:
    """当一次 MCP 客户端：握手、要工具清单，核对声明里的工具都在。"""
    declared = set((record.get("hyperlink") or {}).get("tools") or {})
    began, answers = time.monotonic(), {}
    try:
        with Child(record, stdin=subprocess.PIPE) as child:
            def listen():
                for line in child.process.stdout:
                    try:
                        value = json.loads(line)
                        answers[value.get("id")] = value
                    except (ValueError, AttributeError):
                        answers["noise"] = line[:80]
            threading.Thread(target=listen, daemon=True).start()

            def send(value):
                child.process.stdin.write((json.dumps(value) + "\n").encode())
                child.process.stdin.flush()

            def wait(key):
                while key not in answers and time.monotonic() - began < START_SEC and child.process.poll() is None:
                    time.sleep(.02)
                return answers.get(key)
            send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                  "clientInfo": {"name": "ruyi-manager", "version": __version__}}})
            hello = wait(1)
            if hello and "result" in hello:
                send({"jsonrpc": "2.0", "method": "notifications/initialized"})
                send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                listed = wait(2)
                names = {t.get("name") for t in ((listed or {}).get("result") or {}).get("tools", [])}
                if "noise" in answers:
                    return row("start", "failed", "stdout_noise", "它往标准输出写了协议以外的内容，如意会读错")
                if names and declared <= names:
                    return row("start", "passed", "ok", "能启动，有 %d 个工具，用了 %.1f 秒" % (len(names), time.monotonic() - began))
                if names:
                    return row("start", "failed", "tools_missing", "声明里的工具没有提供：%s" % "、".join(sorted(declared - names)))
            return row("start", "failed", "exited" if child.process.poll() is not None else "start_timeout",
                       "没有按 MCP 协议回答：%s" % (child.last_words() or "没有说明原因"))
    except OSError as exc:
        return row("start", "failed", "cannot_start", "程序启动不了：%s" % exc)


# ── 整份报告 ─────────────────────────────────────────────────────────────

def tidy(value, home: Home):
    """报告可能被发给别人看：把用户主目录换成 ~，安装根目录换成 <根>。"""
    if isinstance(value, dict):
        return {k: tidy(v, home) for k, v in value.items()}
    if isinstance(value, list):
        return [tidy(v, home) for v in value]
    if isinstance(value, str):
        for real, short in ((str(home.root), "<根>"), (str(Path.home()), "~")):
            for form in (real, real.replace("\\", "/"), real.replace("\\", "\\\\")):
                value = re.sub(re.escape(form), lambda _m: short, value, flags=re.IGNORECASE)
    return value


def report(home: Home, only: str | None = None, deep: bool = False) -> dict:
    out = {"schema": SCHEMA, "manager": __version__, "root": str(home.root), "freeMiB": free_bytes(home.root) // 1048576, "components": []}
    if home.owned() and home.hidden():
        out["privateFolder"] = True
    for cid in home.components():
        if only and cid != only:
            continue
        how, now = home.current(cid)
        entry = {"id": cid, "registered": how, "version": "", "back": home.ways_back(cid), "checks": []}
        if how == "managed":
            entry["version"] = now.partition("~")[0]
            if not (home.component(cid) / now).is_dir():
                entry["checks"] = [row("registration", "failed", "folder_gone", "登记指着 %s，但那个文件夹不在了。用组件包重新安装可以修好" % now)]
            else:
                entry["checks"] = examine(home, cid, now, deep)
                same = home.as_registered(cid, now)
                entry["checks"].insert(0, row("registration", "passed", "ok", "登记正确") if same else
                                       row("registration", "failed", "registration_changed", "登记文件被改动过，和装的不一致。用组件包重新安装可以修好"))
                entry["offlineReady"] = not any(r["name"] == "files" and r["status"] == "failed" for r in entry["checks"])
                try:
                    m = home.manifest(cid, now)
                    entry.update({k: m.get(k) for k in ("needs", "hardware", "storesText", "sendsOut")})
                except ManagerError:
                    pass
        elif how == "external":
            entry["version"] = str(now.get("version") or "")
            where = refused_by_ruyi(now)
            entry["checks"] = [row("registration", "failed", "registration_invalid", "登记文件不合格（%s），如意会当它没有装" % where) if where
                               else row("registration", "passed", "external", "是用旧办法装的，能用，但不归管理器更新和回退") if os.path.isfile(now["run"]["command"])
                               else row("registration", "failed", "command_gone", "登记的程序不在了，如意会当它没有装")]
        elif how == "broken":
            entry["checks"] = [row("registration", "failed", "registration_damaged", "登记文件读不懂，如意会当它没有装。用组件包重新安装可以修好")]
        else:
            entry["checks"] = [row("registration", "skipped", "not_registered", "没有启用")]
        entry["ok"] = not any(r["status"] == "failed" for r in entry["checks"])
        out["components"].append(entry)
    out["ok"] = all(c["ok"] for c in out["components"]) and not out.get("privateFolder")
    return tidy(out, home)
