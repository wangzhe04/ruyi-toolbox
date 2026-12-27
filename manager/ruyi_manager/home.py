"""组件装在哪、现在用的是哪一版。唯一的事实是如意读的那份登记文件；state.json 只记上一版、停用前那一版和没做完的事。

    <根>/ruyi-toolbox.json               说明这个文件夹归管理器管。没有它又不是空的，就不碰
    <根>/components/<组件>/<版本>/       一个版本的全部东西：程序、依赖、Python、模型。互不借用，删一个不影响别的
    <根>/components/<组件>/state.json    上一版、停用前用的那一版、没做完的切换或卸载
    <根>/before/<组件>.json              管理器来之前的登记原文，随时可以放回去
    <根>/work/<组件>/                    用户自己的作品，卸载时默认不动
    <根>/downloads/                      下载的模型文件，装好就删；没下完的下次接着下
    <根>/t/<数字>/                       正在解压或正要删除的东西，名字故意很短（路径长度有限）
    <根>/manager/<版本>/                 管理器留下的自己

同一个模型被几个版本或几个组件用到时，磁盘上只有一份内容：各处是硬链接。同一版本重装时文件夹叫 <版本>~2。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
import uuid

from .fsops import ManagerError, first_redirect, inside, long, plain, private_copy, read_json, require_plain, step, write_atomic, write_json
from .package import ID, refused_by_ruyi, version_key

FOLDER = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}(~\d{1,3})?")
HOLE = re.compile(r"\{(home|work|models|model:[A-Za-z0-9._-]+)\}")
MARK, LAUNCHER = "ruyi-toolbox.json", "组件管理器.cmd"
# 根目录里我们自己会放的东西。锁，以及刚要写标记就断电留下的草稿，也是自己的
OURS = {"components", "before", "work", "downloads", "t", "manager", "packages", LAUNCHER, "manager.lock", ".%s.ruyi-manager.tmp" % MARK}


def settings_dir() -> Path:
    return Path(os.environ.get("RUYI_TOOLBOX_HOME", "").strip() or Path.home() / ".ruyi-toolbox")


def default_records() -> Path:
    """如意读登记的地方。RUYI_TOOLBOX_HOME 与工作台认的是同一个变量。"""
    if override := os.environ.get("RUYI_TOOLBOX_COMPONENTS_DIR", "").strip():
        return Path(override)
    return settings_dir() / "components"


def toolbox_root(path) -> Path:
    """只认安装根目录的搬迁。锁、容量检查和回收站都要使用实际磁盘。"""
    try:
        return Path(os.path.realpath(path))
    except OSError:
        return Path(os.path.abspath(path))


def under_root(path: Path, root: Path) -> Path:
    """从外往里只替换安装根目录，以及登记/设置文件夹自己搬走时留下的联接；下级联接仍交给 require_plain 检查。"""
    path = Path(os.path.abspath(path))
    try:
        link = first_redirect(path)
        if link and link != link.parent and root not in link.parents:
            target = os.readlink(long(link))
            if os.name == "nt":
                target = target.removeprefix("\\\\?\\")
            if link.parent / target == root:
                return root / path.relative_to(link)
            if link in (path, path.parent):
                return link.parent / target / path.relative_to(link)
    except OSError:
        pass  # 保留原路径，交给 require_plain 拒绝。
    return path


def remembered_root(path: Path, *, require_schema=False) -> Path | None:
    try:
        value = read_json(path)
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict) or value.keys() - {"schema", "root"}:
        return None
    schema, root = value.get("schema", None if require_schema else 1), value.get("root")
    if type(schema) is int and schema == 1 and isinstance(root, str) and Path(root).is_absolute():
        return Path(root)
    return None


def is_ours(root: Path) -> bool:
    """这个文件夹归不归管理器管：有标记；或者标记丢了，但里面只有我们会放的东西，而且确实装过。"""
    if not plain(root / MARK):
        return False
    try:
        if (root / MARK).is_file():   # 锁着的磁盘（BitLocker）在这里就会报错
            return True
        return set(os.listdir(root)) <= OURS and any(any(root.glob(p)) for p in ("components/*/*/ready.json", "manager/*/app/ruyi_manager/home.py"))
    except OSError:
        return False


def default_root(records: Path) -> Path:
    """管理的是哪个位置：留在安装位置里的那份管理器只管自己那里；别的看登记指着哪里，再看上次记下的位置。"""
    if custom := os.environ.get("RUYI_TOOLBOX_ROOT"):
        return Path(custom)
    here = Path(__file__).resolve().parents[2]
    kept = here.parents[1] if here.parent.name == "manager" and is_ours(here.parents[1]) else None
    if kept and any((kept / "components").glob("*/*/component.json")):   # 这里装着东西才算数：后来用 --root 装到别处的，要找到那边去
        return kept
    for path in sorted(records.glob("*.json")) if records.is_dir() else ():
        try:
            row = read_json(path)
            place = Path(row["run"]["cwd"]) if row.get("managedBy") == "ruyi-manager" else None
        except (ValueError, OSError, AttributeError, KeyError, TypeError):
            continue
        if place and place.is_absolute() and len(place.parents) > 2 and place.parents[1].name == "components" and is_ours(toolbox_root(place.parents[2])):
            return place.parents[2]
    preferences = settings_dir() / "manager.json"
    chosen = remembered_root(preferences)
    if chosen and (kept is None or is_ours(toolbox_root(chosen))):   # 记下的那个盘可能已经不在了
        return chosen
    # 自定义登记目录旁的设置只读。没有登记时，仍能找到停用的组件。
    saved = records.parent / "manager.json"
    if saved != preferences and not os.path.lexists(preferences) and plain(saved):
        chosen = remembered_root(saved, require_schema=True)
        if chosen and is_ours(toolbox_root(chosen)):
            return chosen
    if kept:
        return kept
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "RuyiToolbox"


class Home:
    def __init__(self, root=None, records=None):
        self.records = Path(os.path.abspath(records or default_records()))
        usual = default_root(self.records)
        self.usual = toolbox_root(usual)
        self.root = toolbox_root(os.path.abspath(root)) if root else self.usual
        self.records = under_root(self.records, self.root)
        self.preferences = under_root(settings_dir(), self.root) / "manager.json"
        self.source, self.silent = "", set()   # 下载模型先去哪里（用户挑的）；这一次没有回应过的网站

    # ── 这个文件夹归不归我们 ──
    def owned(self) -> bool:
        return is_ours(self.root)

    def claim(self) -> None:
        """第一次使用一个位置。里面有别人的东西就不用它，也不会删里面的任何东西。"""
        require_plain(self.root / MARK)
        moved = os.path.normcase(self.root) != os.path.normcase(self.usual)
        elsewhere = moved and is_ours(self.usual) and any((self.usual / "components").glob("*/*/component.json"))
        if (self.root / MARK).is_file():
            if moved and not elsewhere:
                self._remember()
            return
        if elsewhere:
            raise ManagerError("already_elsewhere", "组件已经装在 %s。要换位置，请先在那里卸载。" % self.usual)
        try:
            rows = set(os.listdir(self.root)) - {"manager.lock", ".%s.ruyi-manager.tmp" % MARK, "packages"}   # 组件包可能先放好了
        except FileNotFoundError:
            rows = set()
        except OSError as exc:
            raise ManagerError("root_unusable", "用不了这个位置：%s（%s）" % (self.root, exc.strerror)) from None
        if rows and not self.owned():
            raise ManagerError("root_not_empty", "这个文件夹里已经有别的东西，不能用来安装：%s\n请选一个新的或空的文件夹，例如 %s" % (self.root, self.root / "RuyiToolbox"))
        try:
            write_json(self.root / MARK, {"schema": 1, "app": "ruyi-manager"}, "mark")
        except OSError as exc:
            raise ManagerError("root_unusable", "用不了这个位置：%s（%s）" % (self.root, exc.strerror)) from None
        if moved:   # 能用，才记下来：下次双击还找得到
            self._remember()

    def _remember(self) -> None:
        path = self.preferences
        require_plain(path)
        if path.exists() and not remembered_root(path):
            raise ManagerError("unknown_preferences", "无法确认管理器设置，已保留 / Unrecognized settings, kept: %s" % path)
        write_json(path, {"schema": 1, "root": str(self.root)}, "manager.json")

    def hidden(self) -> str:
        """在根目录里新建的文件夹会不会被 Windows 悄悄挪走。会的话回真正的位置。"""
        require_plain(self.staging)
        os.makedirs(long(self.staging), exist_ok=True)
        probe = self.staging / uuid.uuid4().hex
        probe.mkdir()
        try:
            return private_copy(probe)
        finally:
            if plain(probe):
                probe.rmdir()

    # ── 位置 ──
    lock = property(lambda self: self.root / "manager.lock")
    downloads = property(lambda self: self.root / "downloads")
    staging = property(lambda self: self.root / "t")

    def component(self, cid: str) -> Path:
        if not isinstance(cid, str) or not ID.fullmatch(cid):
            raise ManagerError("unknown_component", "没有这个组件：%s" % cid)
        return self.root / "components" / cid

    def work(self, cid: str) -> Path:
        return self.root / "work" / cid

    def record(self, cid: str) -> Path:
        return self.records / (cid + ".json")

    def before(self, cid: str) -> Path:
        return self.root / "before" / (cid + ".json")

    def scratch(self) -> Path:
        """一个新的空位子，在同一个磁盘上，改名就能搬过去。"""
        require_plain(self.staging)
        os.makedirs(long(self.staging), exist_ok=True)
        number = 1
        while os.path.lexists(long(self.staging / str(number))):
            number += 1
        return self.staging / str(number)

    # ── 装了什么 ──
    def components(self) -> list[str]:
        """管理器装过的，能放回旧登记的，加上两个识别组件（可能是旧办法装的）。"""
        found = set()
        if self.owned():
            folder = self.root / "components"
            if plain(folder) and folder.is_dir():
                found |= {p.name for p in folder.iterdir() if ID.fullmatch(p.name) and plain(p) and p.is_dir()}
            if plain(self.root / "before") and (self.root / "before").is_dir():
                found |= {p.stem for p in (self.root / "before").glob("*.json") if ID.fullmatch(p.stem)}
        found |= {c for c in ("asr-shim", "asr-stream") if self.record(c).is_file()}
        return sorted(found)

    def folders(self, cid: str) -> list[str]:
        folder = self.component(cid)
        return sorted(p.name for p in folder.iterdir() if FOLDER.fullmatch(p.name) and plain(p) and p.is_dir()) if plain(folder) and folder.is_dir() else []

    def ready(self, cid: str, folder: str) -> bool:
        return os.path.isfile(long(self.component(cid) / folder / "ready.json"))

    def manifest(self, cid: str, folder: str) -> dict:
        try:
            value = read_json(self.component(cid) / folder / "component.json")
        except (ValueError, OSError):
            value = None
        if not isinstance(value, dict) or not all(k in value for k in ("id", "version", "name", "python", "register", "kind")):
            raise ManagerError("damaged", "%s %s 的清单丢了或损坏" % (cid, folder))
        return value

    def current(self, cid: str):
        """(怎样登记的, 版本文件夹或登记内容)。managed、external、broken 或 none。"""
        try:
            row = read_json(self.record(cid))
        except (ValueError, OSError):
            return "broken", None
        if row is None:
            return "none", None
        run = row.get("run") if isinstance(row, dict) else None
        cwd = run.get("cwd") if isinstance(run, dict) else None
        if not isinstance(cwd, str) or not os.path.isabs(cwd):
            return "broken", None
        if inside(self.component(cid), cwd):
            name = Path(cwd).name
            return ("managed", name) if FOLDER.fullmatch(name) else ("broken", None)
        return "external", row

    def old_record(self, cid: str):
        """管理器来之前的登记：还在用的，或者存下来的那份。"""
        how, value = self.current(cid)
        if how == "external":
            return value
        try:
            value = read_json(self.before(cid))
        except (ValueError, OSError):
            return None
        return value if isinstance(value, dict) and isinstance(value.get("run"), dict) else None

    # ── 上一版与没做完的事 ──
    def state(self, cid: str) -> dict:
        try:
            value = read_json(self.component(cid) / "state.json")
        except (ValueError, OSError):
            value = "damaged"
        if value is None:
            return {"schema": 1}
        return value if isinstance(value, dict) else {"schema": 1, "damaged": True}

    def save_state(self, cid: str, value: dict, name: str) -> None:
        write_json(self.component(cid) / "state.json", {"schema": 1, **{k: v for k, v in value.items() if v is not None and k != "damaged"}}, name)

    def previous(self, cid: str):
        """能换回去的那一版的文件夹名，没有就回 None。停用着、或者换回了旧安装的时候，是在那之前用的那一版；平时是上一版。"""
        state, (how, now) = self.state(cid), self.current(cid)
        others = self.spare(cid, now if how == "managed" else None)
        for value in (state.get("off") if how != "managed" else None, state.get("previous")):
            if value in others:
                return value
        lost = state.get("damaged") or how == "managed" and state.get("previous") == now   # 记录坏了，或者写成了正在用的这一版
        return others[0] if others and lost else None   # 文件还在：就认剩下的那一个

    def spare(self, cid: str, without, broken=()) -> list[str]:
        """除了 without 和坏掉的，还有哪几份是装完了的。新的在前。"""
        def age(folder):
            version, _, again = folder.partition("~")
            return version_key(version), int(again or 1)
        return sorted((f for f in self.folders(cid) if f != without and f not in broken and self.ready(cid, f)), key=age, reverse=True)

    def ways_back(self, cid: str) -> list[str]:
        """可以换回去的：上一版，以及管理器来之前的那份安装。"""
        out = [self.previous(cid)]
        old = self.old_record(cid)
        if old and self.current(cid)[0] != "external" and not refused_by_ruyi(old) and os.path.isfile(old["run"]["command"]) and os.path.isdir(old["run"]["cwd"]):
            out.append("external")
        return [x for x in out if x]

    # ── 登记 ──
    def python(self, base: Path) -> Path:
        if test := os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
            return Path(test)
        return base / "python" / "python.exe"

    def registration(self, manifest: dict, folder: str, base: Path | None = None, *, root=None) -> dict:
        """按清单写出登记。没装的可选模型，连同提到它的环境变量和能力一起略去。base：东西现在在哪（还没放到位时）。"""
        cid, reg = manifest["id"], manifest["register"]
        home = self.component(cid) / folder
        if root:
            home = root / home.relative_to(self.root)
        have = {m["id"] for m in manifest.get("models", []) if os.path.isdir(long((base or home) / "models" / m["id"]))}

        def fill(value):
            if isinstance(value, str):
                def put(match):
                    key = match.group(1)
                    if key.startswith("model:"):
                        return str(home / "models" / key[6:])
                    return str({"home": home, "work": (root or self.root) / "work" / cid, "models": home / "models"}[key])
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
            "run": {"command": str(self.python(home)), "args": [str(home / "start.py"), *fill(reg.get("args", []))], "cwd": str(home), "env": fill(reg.get("env", {}))},
        }
        for key in ("service", "provides", "mcp", "hyperlink"):
            if key in reg:
                row[key] = fill(reg[key])
        row.update({key: manifest[key] for key in ("needs", "hardware", "sizeMiB", "storesText")})
        if "sendsOut" in manifest:   # 管理器 0.1.0 时期装的版本没有这一项，不替它说
            row["sendsOut"] = manifest["sendsOut"]
        row["licences"] = [{k: r[k] for k in ("part", "name", "licence")} for r in manifest["licences"]]
        row["managedBy"] = "ruyi-manager"
        if len(json.dumps(row, ensure_ascii=False, indent=2).encode()) > 30 * 1024:
            raise ManagerError("package_invalid", "组件包不能用：登记内容超过 32 KB，如意不会读它")
        if where := refused_by_ruyi(row):
            raise ManagerError("package_invalid", "组件包不能用：如意不会认它的登记（%s）" % where)
        return row

    def as_registered(self, cid: str, folder: str) -> bool:
        """登记文件和这一版应有的内容是否一致（不比登记时间）。"""
        try:
            now = read_json(self.record(cid))
            # 整体搬迁后，登记里的旧路径仍可通过根目录联接使用。
            cwd = Path(now["run"]["cwd"])
            root = cwd.parents[2] if len(cwd.parents) > 2 and toolbox_root(cwd.parents[2]) == self.root else self.root
            want = self.registration(self.manifest(cid, folder), folder, root=root)
        except (ValueError, OSError, ManagerError, KeyError, TypeError):
            return False
        return isinstance(now, dict) and {k: v for k, v in now.items() if k != "registeredAt"} == want

    # ── 切换：全程只有一次改名起作用 ──
    def switch(self, cid: str, target: str, broken=()) -> None:
        """target 是版本文件夹名，或 "external"（放回管理器来之前的登记）。broken：坏掉的那几份，不能当上一版。"""
        require_plain(self.record(cid))   # 写不了的登记就别先记下待恢复的切换。
        how, now = self.current(cid)
        state = self.state(cid)
        last, previous = now if how == "managed" else state.get("off"), state.get("previous")
        if target == "external":   # 换回来的时候，要认得出刚才用的是哪一版，它的上一版又是哪一版
            off = now if how == "managed" else self.previous(cid)
        else:   # 停用以后又启用同一版，上一版还是原来那个，不能丢
            off, spare = None, self.spare(cid, target, broken)
            previous = next((f for f in (last, previous) if f in spare), spare[0] if spare else None)
        if how == "external":
            write_atomic(self.before(cid), self.record(cid).read_bytes(), "before.json")
        if target == "external":
            data = self.before(cid).read_bytes()
        else:
            row = self.registration(self.manifest(cid, target), target)
            row["registeredAt"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
            data = (json.dumps(row, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        self.save_state(cid, {**state, "next": {"to": target, "previous": previous, "off": off}}, "state.next")
        write_atomic(self.record(cid), data, "registration")
        self.save_state(cid, {**state, "previous": previous, "off": off, "next": None}, "state.done")

    def finish_switch(self, cid: str) -> None:
        """上次切换到一半没了电：登记已经是新的就记上，还是旧的就当没发生。"""
        state = self.state(cid)
        pending = state.get("next")
        if not isinstance(pending, dict):
            return
        how, now = self.current(cid)
        done = how == "external" if pending.get("to") == "external" else (how, now) == ("managed", pending.get("to"))
        self.save_state(cid, {**state, **({k: pending.get(k) for k in ("previous", "off")} if done else {}), "next": None}, "state.recovered")

    def forget(self, cid: str) -> None:
        """撤登记。文件本来就不在也算成功。"""
        step("before:unregister")
        path = self.record(cid)
        require_plain(path)
        try:
            os.chmod(path, 0o600)
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise ManagerError("registration_locked", "撤不掉登记文件：%s（%s）。请关掉如意再试。" % (path, exc.strerror)) from None
        step("unregistered")
