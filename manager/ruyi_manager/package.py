"""组件包：一个 .ruyi.zip（或解开的同样形状的文件夹）。

    component.json   清单：身份、需要什么、许可、怎样登记
    files.json       每个文件的字节数和 SHA-256
    start.py app/ lib/ licences/
    models/<编号>/   可选。离线包才带；清单里总有它们的字节数、SHA-256 和下载地址

清单写错就不装。字段说明见 docs/14-component-packages.md。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import zipfile
import zlib

from .fsops import ManagerError, long

SCHEMA = "ruyi.toolbox.package.v1"
SUFFIX = ".ruyi.zip"
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
SHA = re.compile(r"[0-9a-f]{64}")
PARTS = ("code", "library", "embedded", "weights")
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
CONTRACT = 1   # 工作台的 RUYI_HYPERLINK_CONTRACT
LIMIT_JSON = 64 * 1024 * 1024
FIELDS = {"schema", "id", "version", "kind", "name", "nameEn", "python", "needs", "hardware", "sizeMiB", "storesText", "sendsOut",
          "licences", "models", "adopt", "register", "doctor", "homepage"}


def version_key(text: str):
    return tuple(int(x) for x in str(text).partition("~")[0].split("."))


def bad(message: str, code: str = "package_invalid") -> ManagerError:
    return ManagerError(code, "组件包不能用：" + message)


def safe_name(name: str) -> str:
    """包里的相对路径。挡住跳出目录、盘符、Windows 保留名，以及只差大小写或结尾空格的重名。"""
    path = PurePosixPath(name)
    parts = path.parts
    if (not parts or path.is_absolute() or "\\" in name or ":" in name or "\0" in name or str(path) != name
            or any(p in ("..", ".") or p != p.rstrip(". ") or RESERVED.fullmatch(p) or any(ord(c) < 32 or c in '<>"|?*' for c in p) for p in parts)):
        raise bad("里面有不安全的路径 %r" % name)
    return name


def file_table(value, where: str) -> dict:
    if not isinstance(value, dict) or not value:
        raise bad("%s 没有列出文件" % where)
    seen = set()
    for name, row in value.items():
        safe_name(name)
        if name.lower() in seen:
            raise bad("%s 里有只差大小写的重名 %r" % (where, name))
        seen.add(name.lower())
        if (not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], int) or isinstance(row[0], bool) or row[0] < 0
                or not isinstance(row[1], str) or not SHA.fullmatch(row[1])):
            raise bad("%s 里 %r 没有写对字节数和 SHA-256" % (where, name))
    return value


def text(value, where: str, limit=200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise bad("%s 没有写或太长" % where)
    return value.strip()


def check_manifest(m) -> dict:
    """核对清单，回它自己。少一项许可就不通过。"""
    if not isinstance(m, dict) or m.get("schema") != SCHEMA:
        raise bad("清单的 schema 应为 %s" % SCHEMA)
    if unknown := set(m) - FIELDS:
        raise bad("清单里有不认识的字段 %s。请先更新组件管理器" % "、".join(sorted(unknown)), "manager_too_old")
    if not isinstance(m.get("id"), str) or not ID.fullmatch(m["id"]) or RESERVED.fullmatch(m["id"]):
        raise bad("编号 %r 不对" % m.get("id"))
    if not isinstance(m.get("version"), str) or not VERSION.fullmatch(m["version"]):
        raise bad("版本 %r 应写成 1.2.3" % m.get("version"))
    if m.get("kind") not in ("service", "mcp"):
        raise bad("kind 只能是 service 或 mcp")
    text(m.get("name"), "name", 80)
    text(m.get("nameEn"), "nameEn", 80)
    if not isinstance(m.get("python"), str) or not VERSION.fullmatch(m["python"]):
        raise bad("python 应写明完整版本，例如 3.12.10")
    needs = m.get("needs")
    if not isinstance(needs, dict) or not VERSION.fullmatch(str(needs.get("workbench"))):
        raise bad("needs.workbench 应写明需要的最低工作台版本")
    low_high = needs.get("contract")
    if (not isinstance(low_high, list) or len(low_high) != 2 or not all(isinstance(x, int) and not isinstance(x, bool) for x in low_high)
            or low_high[0] > low_high[1]):
        raise bad("needs.contract 应写成 [最低, 最高]")
    hardware = m.get("hardware")
    if not isinstance(hardware, dict) or hardware.get("gpu") not in ("none", "optional", "required") or not isinstance(hardware.get("memoryMiB"), int):
        raise bad("hardware 应写明 gpu（none、optional 或 required）和 memoryMiB")
    size = m.get("sizeMiB")
    if not isinstance(size, dict) or not all(isinstance(size.get(k), int) and size[k] >= 0 for k in ("program", "models")):
        raise bad("sizeMiB 应写明 program 和 models")
    if not isinstance(m.get("storesText"), bool):
        raise bad("storesText 应写明 true 或 false：组件会不会把用户的文字存在磁盘上")
    if not isinstance(m.get("sendsOut", False), bool):   # 0.1.0 时期的包没有这一项，照样能装；新打的包必须有，见 pack.py
        raise bad("sendsOut 只能是 true 或 false：交给组件的内容会不会离开这台电脑")
    models = m.get("models", [])
    if not isinstance(models, list):
        raise bad("models 应是列表")
    for row in models:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not MODEL_ID.fullmatch(row["id"]) or not isinstance(row.get("optional", False), bool):
            raise bad("models 里有一项的编号不对")
        safe_name(row["id"])
        text(row.get("name"), "模型 %s 的 name" % row["id"], 120)
        file_table(row.get("files"), "模型 " + row["id"])
        if not isinstance(row["files"], dict) or not all(isinstance(k, str) for k in row["files"]):
            raise bad("模型 %s 的文件清单不对" % row["id"])
        urls = row.get("urls")
        if not isinstance(urls, list) or not all(isinstance(u, str) and re.match(r"https://|http://127\.0\.0\.1:\d+/", u) and "{file}" in u for u in urls):
            raise bad("模型 %s 的下载地址应以 https:// 开头，并含有 {file}" % row["id"])
    if len({r["id"].lower() for r in models}) != len(models):
        raise bad("models 里有重复的编号")
    check_licences(m)
    adopt = m.get("adopt")
    if adopt is not None and (not isinstance(adopt, dict) or not isinstance(adopt.get("needs"), dict) or not adopt["needs"]):
        raise bad("adopt 应写明 needs：要从旧安装里沿用哪些运行库")
    register = m.get("register")
    if not isinstance(register, dict) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", str(register.get("module"))):
        raise bad("register.module 没有写对")
    if m["kind"] == "service" and not all(isinstance(register.get(k), want) for k, want in (("service", dict), ("provides", list))):
        raise bad("服务要写明 register.service 和 register.provides")
    if (not isinstance(register.get("env", {}), dict) or not isinstance(register.get("args", []), list)
            or not all(isinstance(x, str) for x in [*register.get("args", []), *register.get("env", {}).values()])):
        raise bad("register 的 args 和 env 里只能是文字")
    if not set(register) <= {"module", "args", "env", "service", "provides", "mcp", "hyperlink"}:
        raise bad("register 里有不认识的字段")
    if not isinstance(m.get("doctor", []), list) or not all(isinstance(x, str) for x in m.get("doctor", [])):
        raise bad("doctor 应是一串参数")
    return m


def check_licences(m) -> None:
    rows = m.get("licences")
    if not isinstance(rows, list) or not rows:
        raise bad("没有写许可", "licence_missing")
    for row in rows:
        if not isinstance(row, dict) or row.get("part") not in PARTS:
            raise bad("许可的 part 只能是 %s" % "、".join(PARTS), "licence_missing")
        for key in ("name", "licence", "source"):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise bad("许可「%s」缺少 %s" % (row.get("name") or "?", key), "licence_missing")
        if not isinstance(row.get("model", ""), str):
            raise bad("许可「%s」的 model 应是一个模型编号" % row["name"], "licence_missing")
        if not row["source"].startswith("https://"):
            raise bad("许可「%s」的 source 应是 https:// 开头的出处" % row["name"], "licence_missing")
    if not any(r["part"] == "code" for r in rows):
        raise bad("没有写组件自己代码的许可", "licence_missing")
    covered = {r.get("model") for r in rows if r["part"] == "weights"}
    for model in m.get("models", []):
        if model["id"] not in covered:
            raise bad("没有写模型 %s 的许可" % model["id"], "licence_missing")


def refused_by_ruyi(row) -> str:
    """如意会不会不认这份登记。与工作台 sanitizeToolboxComponent 同一套规则；认得回空串，否则回哪里不对。"""
    if not isinstance(row, dict) or row.get("schema") != 1:
        return "schema"
    if not isinstance(row.get("id"), str) or not ID.fullmatch(row["id"]):
        return "id"
    if row.get("kind") not in ("service", "mcp"):
        return "kind"
    run = row.get("run")
    if not isinstance(run, dict):
        return "run"
    for key in ("command", "cwd"):
        value = run.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 1000 or not os.path.isabs(value):
            return "run." + key
    args, env = run.get("args", []), run.get("env", {})
    if not isinstance(args, list) or len(args) > 32 or any(not isinstance(a, str) or len(a) > 1000 for a in args):
        return "run.args"
    if (not isinstance(env, dict) or len(env) > 32
            or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,119}", k) or not isinstance(v, str) or len(v) > 2048 for k, v in env.items())):
        return "run.env"
    if row["kind"] == "mcp":
        mcp = row.get("mcp")
        return "" if not isinstance(mcp, dict) or mcp.get("transport", "stdio") == "stdio" else "mcp.transport"
    service = row.get("service")
    if not isinstance(service, dict):
        return "service"
    port = service.get("port")
    if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 65535:
        return "service.port"
    if not isinstance(service.get("portEnv"), str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,119}", service["portEnv"]):
        return "service.portEnv"
    for key in ("health", "unload"):
        if (key == "health" or key in service) and not re.fullmatch(r"/[A-Za-z0-9._~/-]{0,199}", str(service.get(key) or "")):
            return "service." + key
    if not isinstance(service.get("component"), str) or not 0 < len(service["component"].strip()) <= 80:
        return "service.component"
    provides = row.get("provides")
    if (not isinstance(provides, list) or not provides or len(provides) > 8
            or any(not isinstance(p, dict) or not isinstance(p.get("type"), str) or not isinstance(p.get("model"), str) or not p["model"].strip() for p in provides)):
        return "provides"
    return ""


class Package:
    """打开一个包。只读；用完 close()。"""

    def __init__(self, path):
        self.path = Path(path)
        self.zip = None
        if self.path.is_dir():
            self.names = None
        else:
            try:
                self.zip = zipfile.ZipFile(self.path)
            except FileNotFoundError:
                raise ManagerError("package_not_found", "找不到这个包：%s" % path) from None
            except (OSError, zipfile.BadZipFile):
                raise bad("%s 不是完整的压缩包，可能没有下载完" % self.path.name) from None
            infos = self.zip.infolist()
            self.names = {i.filename: i for i in infos if not i.is_dir()}
            if len(self.names) != sum(not i.is_dir() for i in infos):
                raise bad("压缩包里有重名文件")
        try:
            self.manifest = check_manifest(self._json("component.json"))
            raw = self._bytes("files.json")
            self.files = file_table(json.loads(raw.decode("utf-8")), "files.json")
            self.fingerprint = hashlib.sha256(raw + self._bytes("component.json")).hexdigest()
            if "start.py" not in self.files:
                raise bad("缺少 start.py")
            if any(n.split("/")[0].lower() in (".ruyi-files.json", "models", "python", "component.json", "files.json", "ready.json", "lib.json") for n in self.files):
                raise bad("files.json 里有管理器自己的文件名")
        except (UnicodeDecodeError, ValueError, RecursionError, TypeError, AttributeError) as exc:
            self.close()
            raise bad("清单读不懂（%s）" % exc) from None
        except ManagerError:
            self.close()
            raise

    def _open(self, name: str, limit=None):
        if self.zip is None:
            try:
                return open(long(self.path / safe_name(name)), "rb")
            except FileNotFoundError:
                raise bad("缺少 %s" % name) from None
        info = self.names.get(name)
        if info is None:
            raise bad("缺少 %s" % name)
        if limit is not None and info.file_size > limit:
            raise bad("%s 太大" % name)
        try:
            return self.zip.open(info)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError):
            raise bad("%s 已损坏" % name) from None

    def _bytes(self, name: str) -> bytes:
        try:
            with self._open(name, LIMIT_JSON) as fh:
                return fh.read(LIMIT_JSON)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError):
            raise bad("%s 已损坏" % name) from None

    def _json(self, name: str):
        return json.loads(self._bytes(name).decode("utf-8"))

    def has(self, name: str) -> bool:
        return name in self.names if self.zip is not None else os.path.isfile(long(self.path / name))

    def open(self, name: str):
        """读一个文件。压缩包里的损坏在读的时候才会发现，统一成「文件损坏」。"""
        return _Guard(self._open(name), name)

    def close(self) -> None:
        if self.zip is not None:
            self.zip.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


class _Guard(io.RawIOBase):
    def __init__(self, stream, name):
        self.stream, self.name = stream, name

    def read(self, size=-1):
        try:
            return self.stream.read(size)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError) as exc:
            raise ManagerError("file_damaged", "包里的文件已损坏：%s（%s）" % (self.name, exc)) from None

    def close(self):
        self.stream.close()
        super().close()


def find_packages(folders) -> list[Path]:
    """这些文件夹里的组件包。打不开的不在这里报错，选中它的时候再说清楚。"""
    out = []
    for folder in folders:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            path = Path(folder) / name
            if name.endswith(SUFFIX) and path.is_file() or path.is_dir() and (path / "component.json").is_file() and (path / "files.json").is_file():
                out.append(path)
    return out
