"""Keep the deletion allowlist with a staged tree, including across a crash or rename."""
import json
import os
import stat
from pathlib import Path

from .fsops import WINDOWS, long, patient, plain, read_json, removable, remove_tree, require_plain, step

MARKER = ".ruyi-files.json"
DRAFT = ".ruyi-files.json.ruyi-manager.tmp"


def inventory(files, models=(), libs=(), python=None):
    names = list(files)
    names.extend("models/%s/%s" % (m["id"], name) for m in models for name in m["files"])
    names.extend("lib/" + name for name in libs)
    if python:
        names.extend("python/" + name for name in python["files"])
        names.append("python/python.json")
    return names


def stage(home, names):
    folder = home.scratch()
    folder.mkdir()
    mark(folder, names)
    return folder


def mark(folder, names):
    target, draft = Path(folder) / MARKER, Path(folder) / DRAFT
    require_plain(target)
    require_plain(draft)
    data = json.dumps({"manager": 1, "files": list(names)}).encode("utf-8")
    try:
        info = os.lstat(long(target))
    except FileNotFoundError:
        info = None
    if info is not None and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise OSError("标记被共用或不是普通文件，已保留 / Marker is shared or not a regular file")
    try:
        info = os.lstat(long(draft))
    except FileNotFoundError:
        info = None
    if info is not None:
        if not stat.S_ISREG(info.st_mode):
            raise OSError("草稿不是普通文件，已保留 / Draft is not a regular file")
        if WINDOWS and info.st_nlink == 1 and not os.access(long(draft), os.W_OK):
            os.chmod(long(draft), stat.S_IWRITE | stat.S_IREAD)
        os.unlink(long(draft))   # 只去掉草稿这一项；硬链接另一头的数据和属性不动
    with open(long(draft), "xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    step("written:" + MARKER)
    if WINDOWS and target.exists() and not os.access(long(target), os.W_OK):
        os.chmod(long(target), stat.S_IWRITE | stat.S_IREAD)   # 只读的坏标记也换得掉
    patient(os.replace, long(draft), long(target))
    step("replaced:" + MARKER)


def checked(folder: Path, *, legacy=False, manager=False):
    """Older installations have separate package, runtime and model lists."""
    try:
        if not plain(folder / MARKER):
            return None
        try:
            saved = read_json(folder / MARKER)
        except ValueError:
            saved = None   # 半截或坏掉的标记照没有标记处理，下面仍要核对旧清单
        if isinstance(saved, dict) and saved.get("manager") == 1 and isinstance(saved.get("files"), list):
            names = saved["files"] + [MARKER]
        elif manager and saved is None:
            if not plain(folder / "python/python.json") or not plain(folder / "app/ruyi_manager/home.py"):
                return None
            python = read_json(folder / "python/python.json")
            if not python or "python.exe" not in python["files"] or not (folder / "app/ruyi_manager/home.py").is_file():
                return None
            modules = ["app/ruyi_manager/" + file.name for file in Path(__file__).parent.glob("*.py")]
            names = inventory(["start.py", *modules], python=python)
        elif legacy and saved is None:
            if not all(plain(folder / name) for name in ("component.json", "files.json", "lib.json", "python/python.json")):
                return None
            manifest = read_json(folder / "component.json")
            files = read_json(folder / "files.json")
            if (manifest["id"] != folder.parent.name or manifest["version"] != folder.name.split("~")[0]
                    or not isinstance(files, dict) or "start.py" not in files):
                return None
            libs = (read_json(folder / "lib.json") or {}).get("files", {})
            names = inventory(files, manifest.get("models", []), libs, read_json(folder / "python/python.json"))
            names += ["component.json", "files.json", "ready.json", "lib.json"]
        else:
            return None
        if DRAFT not in names:
            names.append(DRAFT)
        if any(not isinstance(n, str) or Path(n).anchor or ".." in Path(n).parts for n in names):
            return None
        removable(folder, names if MARKER in names else [*names, MARKER])
        return names
    except (ValueError, TypeError, AttributeError, OSError, KeyError):
        return None


def discard_stage(folder):
    names = checked(folder)
    return names is not None and remove_tree(folder, names)
