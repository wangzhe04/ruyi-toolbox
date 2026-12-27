"""Keep the deletion allowlist with a staged tree, including across a crash or rename."""
import json
import os
from pathlib import Path

from .fsops import contents, long, plain, read_json, remove_tree

MARKER = ".ruyi-files.json"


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
    with open(long(folder / MARKER), "x", encoding="utf-8") as stream:
        json.dump({"manager": 1, "files": list(names)}, stream)
        stream.flush()
        os.fsync(stream.fileno())


def checked(folder: Path, *, legacy=False):
    """Older installations have separate package, runtime and model lists."""
    try:
        if not plain(folder / MARKER):
            return None
        saved = read_json(folder / MARKER)
        if isinstance(saved, dict) and saved.get("manager") == 1 and isinstance(saved.get("files"), list):
            names = saved["files"] + [MARKER]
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
        if any(not isinstance(n, str) or Path(n).anchor or ".." in Path(n).parts for n in names):
            return None
        allowed = set(names)
        dirs = {d.as_posix() for n in names for d in Path(n).parents}
        base = Path(long(folder))
        if any(Path(p).relative_to(base).as_posix() not in (dirs if directory else allowed) for p, directory, _ in contents(folder)):
            return None
        return names
    except (ValueError, TypeError, AttributeError, OSError, KeyError):
        return None


def discard_stage(folder):
    names = checked(folder)
    return names is not None and remove_tree(folder, names)


def finish_stage(folder):
    marker = folder / MARKER
    if plain(marker):
        marker.unlink()
