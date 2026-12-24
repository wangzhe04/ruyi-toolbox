"""沿用旧安装里的运行库。

显卡版的 PyTorch 有好几 GB，重下一遍没有意义。旧虚拟环境里每个包都有 RECORD，写着每个文件的 SHA-256，
照它复制就能逐个核对；指回源码目录的「可编辑安装」和写死旧路径的启动小程序不在其中，自然不会带过来。
"""
from __future__ import annotations

import base64
import csv
import json
import os
from pathlib import Path
import re

from .fsops import ManagerError, digest, long

SKIP = {"pip", "uv"}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def numbers(version: str):
    return tuple(int(x) for x in re.findall(r"\d+", version.partition("+")[0])[:4])


def site_of(record: dict) -> Path | None:
    """旧登记用的那个解释器的包目录。虚拟环境和便携运行环境都认。"""
    command = Path(str((record.get("run") or {}).get("command") or ""))
    for root in (command.parent.parent, command.parent):
        site = root / "Lib" / "site-packages"
        if site.is_dir() and (root != command.parent.parent or (root / "pyvenv.cfg").is_file()):
            return site
    return None


def python_of(record: dict) -> str:
    command = Path(str((record.get("run") or {}).get("command") or ""))
    try:
        for line in (command.parent.parent / "pyvenv.cfg").read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() in ("version_info", "version"):
                return ".".join(value.strip().split(".")[:2])
    except OSError:
        pass
    found = [p.name for p in command.parent.glob("python3*.dll") if re.fullmatch(r"python3\d+\.dll", p.name)]
    return "3." + found[0][7:-4] if found else ""


def metadata(info: Path) -> dict:
    """METADATA 的头部。只要名字、版本和许可。"""
    out = {}
    with open(long(info / "METADATA"), encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                break
            key, _, value = line.partition(":")
            if key in ("Name", "Version", "License-Expression", "License"):
                out.setdefault(key, value.strip()[:120])
            elif key == "Classifier" and value.strip().startswith("License ::"):
                out.setdefault("Classifier", value.strip().rpartition("::")[2].strip())
    return out


def survey(site: Path, needs: dict, python: str, has_python: str):
    """(文件表 {相对名: [字节数, SHA-256 或 None]}, 包清单)。少了要用的库、版本太旧或 Python 不同就报错。"""
    if has_python != ".".join(python.split(".")[:2]):
        raise ManagerError("runtime_mismatch", "旧安装用的是 Python %s，这个组件要 %s，管理器接管不了它。它照旧能用。如果是便携版，更新它要用它自己的办法：下载最新的便携版，运行里面的 Register.cmd。" % (has_python or "（未知）", python))
    files, packages, have = {}, [], {}
    for info in sorted(p for p in site.iterdir() if p.name.endswith(".dist-info")):
        meta = metadata(info)
        name = meta.get("Name")
        if not name or norm(name) in SKIP or not (info / "RECORD").is_file():
            continue
        try:
            origin = json.loads((info / "direct_url.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            origin = {}
        if "dir_info" in origin:   # 组件自己，指着源码目录
            continue
        have[norm(name)] = meta.get("Version", "")
        packages.append({"name": name, "version": meta.get("Version", ""),
                         "licence": meta.get("License-Expression") or meta.get("Classifier") or meta.get("License") or "未写明"})
        with open(long(info / "RECORD"), encoding="utf-8", errors="replace", newline="") as fh:
            for row in csv.reader(fh):
                if len(row) != 3:
                    continue
                rel = row[0].replace("\\", "/")
                parts = rel.split("/")
                if ".." in parts or os.path.isabs(rel) or "__pycache__" in parts or rel.endswith((".pyc", "/direct_url.json")):
                    continue
                sha = None
                if row[1].startswith("sha256="):
                    sha = base64.urlsafe_b64decode(row[1][7:] + "=" * (-len(row[1][7:]) % 4)).hex()
                files[rel] = [int(row[2]) if row[2].isdigit() else None, sha]
    for name, least in needs.items():
        got = have.get(norm(name))
        if got is None:
            raise ManagerError("runtime_incomplete", "旧安装里没有 %s，运行库不能沿用。" % name)
        if numbers(got) < numbers(least):
            raise ManagerError("runtime_incomplete", "旧安装里的 %s 是 %s，至少要 %s，运行库不能沿用。" % (name, got, least))
    table = {}
    for rel, (size, sha) in files.items():
        path = site / rel
        try:
            real = os.stat(long(path)).st_size
        except OSError:
            raise ManagerError("runtime_incomplete", "旧安装缺少文件 %s，运行库不能沿用。" % rel) from None
        if size is not None and size != real and sha:
            raise ManagerError("runtime_incomplete", "旧安装里的 %s 和原来的不一样，运行库不能沿用。" % rel)
        table[rel] = [real, sha or digest(path)]
    return table, packages
