"""组件装在哪、现在用的是哪一版。唯一的事实是如意读的那份登记文件；state.json 只记上一版和没做完的事。

    <根>/python/<版本>/                 各组件共用的 Python，按版本并存
    <根>/models/<编号>/                 模型，几个组件可以共用一份
    <根>/components/<组件>/<版本>/      程序。同一版本重装时文件夹叫 <版本>~2
    <根>/components/<组件>/state.json   上一版、没做完的切换或卸载
    <根>/components/<组件>/external.json 管理器来之前的登记原文，回退用
    <根>/work/<组件>/                   用户自己的作品，卸载时默认不动
    <根>/downloads/                     没下完的文件，下次接着下
    <根>/t/<数字>/                      正在解压或正要删除的东西，名字故意很短（路径长度有限）
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time

from .fsops import ManagerError, inside, long, read_json, step, write_atomic, write_json
from .package import ID

FOLDER = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}(~\d{1,3})?")
HOLE = re.compile(r"\{(root|home|work|models|model:[A-Za-z0-9._-]+)\}")


def default_records() -> Path:
    """如意读登记的地方。RUYI_TOOLBOX_HOME 与工作台认的是同一个变量。"""
    return Path(os.environ.get("RUYI_TOOLBOX_HOME") or Path.home() / ".ruyi-toolbox") / "components"


def default_root(records: Path) -> Path:
    if custom := os.environ.get("RUYI_TOOLBOX_ROOT"):
        return Path(custom)
    try:
        chosen = (read_json(records.parent / "manager.json") or {}).get("root")
    except (ValueError, AttributeError):
        chosen = None
    if isinstance(chosen, str) and os.path.isabs(chosen):
        return Path(chosen)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "RuyiToolbox"


class Home:
    def __init__(self, root=None, records=None):
        self.records = Path(os.path.abspath(records or default_records()))
        self.root = Path(os.path.abspath(root or default_root(self.records)))

    def remember_root(self) -> None:
        """用户选了别的位置时记下来，下次双击还找得到。"""
        write_json(self.records.parent / "manager.json", {"schema": 1, "root": str(self.root)}, "manager.json")

    # ── 位置 ──
    lock = property(lambda self: self.root / "manager.lock")
    models = property(lambda self: self.root / "models")
    pythons = property(lambda self: self.root / "python")
    downloads = property(lambda self: self.root / "downloads")
    staging = property(lambda self: self.root / "t")

    def component(self, cid: str) -> Path:
        if not ID.fullmatch(cid or ""):
            raise ManagerError("unknown_component", "没有这个组件：%s" % cid)
        return self.root / "components" / cid

    def work(self, cid: str) -> Path:
        return self.root / "work" / cid

    def record(self, cid: str) -> Path:
        return self.records / (cid + ".json")

    def scratch(self) -> Path:
        """一个新的空位子，在同一个磁盘上，改名就能搬过去。"""
        os.makedirs(long(self.staging), exist_ok=True)
        number = 1
        while os.path.lexists(long(self.staging / str(number))):
            number += 1
        return self.staging / str(number)

    # ── 装了什么 ──
    def components(self) -> list[str]:
        """管理器装过的，加上两个识别组件（可能是旧办法装的）。"""
        found = set()
        folder = self.root / "components"
        if folder.is_dir():
            found |= {p.name for p in folder.iterdir() if ID.fullmatch(p.name) and p.is_dir()}
        found |= {c for c in ("asr-shim", "asr-stream") if self.record(c).is_file()}
        return sorted(found)

    def folders(self, cid: str) -> list[str]:
        folder = self.component(cid)
        return sorted(p.name for p in folder.iterdir() if FOLDER.fullmatch(p.name)) if folder.is_dir() else []

    def ready(self, cid: str, folder: str) -> bool:
        return os.path.isfile(long(self.component(cid) / folder / "ready.json"))

    def manifest(self, cid: str, folder: str) -> dict:
        try:
            value = read_json(self.component(cid) / folder / "component.json")
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise ManagerError("damaged", "%s 的清单丢了或损坏" % folder)
        return value

    def current(self, cid: str):
        """(怎样登记的, 版本文件夹或登记内容)。managed、external、broken 或 none。"""
        try:
            row = read_json(self.record(cid))
        except (ValueError, OSError):
            return "broken", None
        if row is None:
            return "none", None
        cwd = str(((row.get("run") if isinstance(row, dict) else None) or {}).get("cwd") or "")
        if not cwd:
            return "broken", None
        if inside(self.component(cid), cwd):
            name = Path(cwd).name
            return ("managed", name) if FOLDER.fullmatch(name) else ("broken", None)
        return "external", row

    # ── 上一版与没做完的事 ──
    def state(self, cid: str) -> dict:
        try:
            value = read_json(self.component(cid) / "state.json")
        except ValueError:
            value = None
        return value if isinstance(value, dict) else {"schema": 1}

    def save_state(self, cid: str, value: dict, name: str) -> None:
        write_json(self.component(cid) / "state.json", {"schema": 1, **{k: v for k, v in value.items() if v is not None}}, name)

    def previous(self, cid: str):
        """能回退到的那一版：版本文件夹名、"external" 或 None。"""
        value, (how, now) = self.state(cid).get("previous"), self.current(cid)
        if value == "external":
            return value if how != "external" and (self.component(cid) / "external.json").is_file() else None
        if isinstance(value, str) and FOLDER.fullmatch(value) and self.ready(cid, value) and (how, now) != ("managed", value):
            return value
        return None

    # ── 登记 ──
    def python(self, version: str) -> Path:
        if test := os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
            return Path(test)
        return self.pythons / version / ("python.exe" if os.name == "nt" else "bin/python3")

    def registration(self, manifest: dict, folder: str) -> dict:
        """按清单写出登记。没装的可选模型，连同提到它的环境变量和能力一起略去。"""
        cid, reg = manifest["id"], manifest["register"]
        home = self.component(cid) / folder
        have = {m["id"] for m in manifest.get("models", []) if (self.models / m["id"]).is_dir()}

        def fill(value):
            if isinstance(value, str):
                def put(match):
                    key = match.group(1)
                    if key.startswith("model:"):
                        return str(self.models / key[6:])
                    return str({"root": self.root, "home": home, "work": self.work(cid), "models": self.models}[key])
                return HOLE.sub(put, value)
            if isinstance(value, list):
                return [fill(v) for v in value if not missing(v)]
            if isinstance(value, dict):
                return {k: fill(v) for k, v in value.items() if k != "when" and not missing(v)}
            return value

        def missing(value) -> bool:
            if isinstance(value, dict) and "when" in value:
                return value["when"] not in have
            return isinstance(value, str) and any(k.startswith("model:") and k[6:] not in have for k in HOLE.findall(value))
        row = {
            "schema": 1, "id": cid, "kind": manifest["kind"], "name": manifest["name"], "nameEn": manifest["nameEn"], "version": manifest["version"],
            "run": {"command": str(self.python(manifest["python"])), "args": [str(home / "start.py"), *fill(reg.get("args", []))], "cwd": str(home),
                    "env": fill(reg.get("env", {}))},
        }
        for key in ("service", "provides", "mcp", "hyperlink"):
            if key in reg:
                row[key] = fill(reg[key])
        row.update({key: manifest[key] for key in ("needs", "hardware", "sizeMiB", "storesText")})
        row["licences"] = [{k: r[k] for k in ("part", "name", "licence")} for r in manifest["licences"]]
        row["managedBy"] = "ruyi-manager"
        row["registeredAt"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        if len(json.dumps(row, ensure_ascii=False).encode()) > 30 * 1024:
            raise ManagerError("package_invalid", "组件包不能用：登记内容超过 32 KB，如意不会读它")
        return row

    # ── 切换：全程只有一次改名起作用 ──
    def switch(self, cid: str, target: str) -> None:
        """target 是版本文件夹名，或 "external"（放回管理器来之前的登记）。"""
        how, now = self.current(cid)
        state = self.state(cid)
        old = state.get("previous")
        if how == "external":
            write_atomic(self.component(cid) / "external.json", self.record(cid).read_bytes(), "external.json")
            old = "external"
        elif how == "managed" and now != target:
            old = now
        if target == "external":
            data = (self.component(cid) / "external.json").read_bytes()
        else:
            data = (json.dumps(self.registration(self.manifest(cid, target), target), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        self.save_state(cid, {**state, "next": {"to": target, "previous": old}}, "state.next")
        write_atomic(self.record(cid), data, "registration")
        self.save_state(cid, {**state, "previous": old, "next": None}, "state.done")

    def finish_switch(self, cid: str) -> None:
        """上次切换到一半没了电：登记已经是新的就记上，还是旧的就当没发生。"""
        state = self.state(cid)
        pending = state.get("next")
        if not isinstance(pending, dict):
            return
        how, now = self.current(cid)
        done = how == "external" if pending.get("to") == "external" else (how, now) == ("managed", pending.get("to"))
        self.save_state(cid, {**state, "previous": pending.get("previous") if done else state.get("previous"), "next": None}, "state.recovered")

    def forget(self, cid: str) -> None:
        """撤登记。文件本来就不在也算成功。"""
        step("before:unregister")
        try:
            os.unlink(self.record(cid))
        except FileNotFoundError:
            pass
        step("unregistered")
