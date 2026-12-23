"""几个组件共用的东西：Python 和模型。都是先备齐、核对，再改名放到位。"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .fsops import ManagerError, copy_checked, digest, link_or_copy, long, read_json, remove_tree, step, write_json
from .home import Home
from .package import Package, file_table


class Report:
    """进度。界面换一个子类；测试用这个安静的。"""

    def say(self, text: str) -> None: ...

    def begin(self, label: str, total: int) -> None: ...

    def tick(self, count: int) -> None: ...

    def end(self) -> None: ...


def place(stage: Path, target: Path, name: str) -> None:
    step("before:" + name)
    os.makedirs(long(target.parent), exist_ok=True)
    os.rename(long(stage), long(target))
    step("placed:" + name)


# ── Python ──────────────────────────────────────────────────────────────

def bundled_python() -> Path:
    """管理器自带的那份：它现在就在用的解释器，旁边有 python.json 写着每个文件的摘要。"""
    return Path(os.environ.get("RUYI_MANAGER_PYTHON_SOURCE") or Path(sys.executable).parent)


def ensure_python(home: Home, version: str, report: Report) -> Path:
    exe = home.python(version)
    if os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
        return exe
    target = home.pythons / version
    if python_problems(home, version, deep=False) == []:
        return exe
    source = bundled_python()
    try:
        listing = read_json(source / "python.json")
        files = file_table((listing or {}).get("files"), "python.json")
    except (ValueError, AttributeError):
        listing = None
    if not listing:
        raise ManagerError("manager_incomplete", "组件管理器的文件不全，找不到自带的 Python。请重新解压整个压缩包，再双击里面的「组件管理器.cmd」。")
    if listing.get("version") != version:
        raise ManagerError("python_version", "这个组件要 Python %s，管理器带的是 %s。请换一个匹配的组件管理器。" % (version, listing.get("version")))
    stage = home.scratch()
    os.makedirs(long(stage))
    step("python:stage")
    report.begin("准备 Python %s" % version, sum(v[0] for v in files.values()))
    for name, (size, sha) in files.items():
        try:
            with open(long(source / name), "rb") as fh:
                copy_checked(fh, stage / name, size, sha, report.tick, name)
        except FileNotFoundError:
            raise ManagerError("manager_incomplete", "组件管理器自带的 Python 缺少 %s。请重新解压整个压缩包。" % name) from None
        step("python:file")
    write_json(stage / "python.json", listing, "python.json")
    report.end()
    if target.exists():   # 有，但不完整
        os.rename(long(target), long(home.scratch()))
        step("python:replaced")
    place(stage, target, "python")
    return exe


def python_problems(home: Home, version: str, deep: bool) -> list[str]:
    if os.environ.get("RUYI_MANAGER_TEST_PYTHON"):
        return []
    folder = home.pythons / version
    try:
        listing = read_json(folder / "python.json")
        files = listing["files"]
    except (ValueError, TypeError, KeyError):
        return ["共用的 Python %s 没有装好" % version]
    return compare(folder, files, deep, "Python %s" % version)


def compare(folder: Path, files: dict, deep: bool, what: str) -> list[str]:
    """和清单比。快查只看在不在、大小对不对；细查重算摘要。最多说五条。"""
    out = []
    for name, (size, sha) in files.items():
        try:
            if os.stat(long(folder / name)).st_size != size or deep and digest(folder / name) != sha:
                out.append("%s 的文件不对：%s" % (what, name))
        except OSError:
            out.append("%s 缺少文件：%s" % (what, name))
        if len(out) == 5:
            break
    return out


# ── 模型 ─────────────────────────────────────────────────────────────────

def model_problems(home: Home, model: dict, deep: bool) -> list[str]:
    folder = home.models / model["id"]
    if not folder.is_dir():
        return ["模型 %s 没有装" % model["id"]]
    return compare(folder, model["files"], deep, "模型 " + model["id"])


def _found(model: dict, name: str, places) -> Path | None:
    """本机别处已经有的同一个文件。先比大小，再算摘要。"""
    size, sha = model["files"][name]
    for folder in places:
        path = Path(folder) / name
        try:
            if os.stat(long(path)).st_size == size and digest(path) == sha:
                return path
        except OSError:
            continue
    return None


def ensure_model(home: Home, package: Package | None, model: dict, places, network: bool, report: Report) -> bool:
    """备好一份模型。回 False 表示它是可选的、这次没有拿到。"""
    target = home.models / model["id"]
    if not model_problems(home, model, deep=False):
        return True
    stage = home.scratch()
    os.makedirs(long(stage))
    step("model:stage")
    report.begin("准备模型 " + model["name"], sum(v[0] for v in model["files"].values()))
    try:
        for name, (size, sha) in model["files"].items():
            packed = "models/%s/%s" % (model["id"], name)
            if package is not None and package.has(packed):
                with package.open(packed) as fh:
                    copy_checked(fh, stage / name, size, sha, report.tick, name)
            elif near := _found(model, name, places):
                link_or_copy(near, stage / name, size, sha, report.tick)
            elif network and model["urls"]:
                link_or_copy(download(home, model, name, report), stage / name, size, sha)
            elif model.get("optional"):
                report.end()
                remove_tree(stage)
                return False
            else:
                raise ManagerError("model_missing", "缺少模型「%s」（约 %d MB）。这个包里没有带，本机也没找到。联网后重试，或换带模型的离线包。"
                                   % (model["name"], sum(v[0] for v in model["files"].values()) // 1048576))
            step("model:file")
    except ManagerError:
        remove_tree(stage)
        raise
    report.end()
    if target.exists():
        os.rename(long(target), long(home.scratch()))
        step("model:replaced")
    place(stage, target, "model")
    for name, (_size, sha) in model["files"].items():
        remove_file(home.downloads / sha)
    return True


def remove_file(path) -> None:
    try:
        os.unlink(long(path))
    except OSError:
        pass


def download(home: Home, model: dict, name: str, report: Report) -> Path:
    """从模型的原站下载，断了接着下。放在 downloads/<摘要>，核对过才算数。"""
    size, sha = model["files"][name]
    done = home.downloads / sha
    if done.is_file() and done.stat().st_size == size and digest(done) == sha:
        report.tick(size)
        return done
    os.makedirs(long(home.downloads), exist_ok=True)
    part, last = home.downloads / (sha + ".part"), ""
    for address in model["urls"]:
        url = address.replace("{file}", urllib.parse.quote(name))
        for _attempt in range(3):
            have = part.stat().st_size if part.is_file() else 0
            if have > size:
                remove_file(part)
                have = 0
            try:
                if have < size:
                    request = urllib.request.Request(url, headers={"User-Agent": "ruyi-manager/" + __version__, **({"Range": "bytes=%d-" % have} if have else {})})
                    with urllib.request.urlopen(request, timeout=60) as answer:
                        if have and answer.status != 206:   # 对方不支持续传，从头来
                            have = 0
                        if have:
                            report.tick(have)
                        with open(long(part), "ab" if have else "wb") as out:
                            while have < size and (block := answer.read(min(1 << 18, size - have))):
                                out.write(block)
                                have += len(block)
                                report.tick(len(block))
                            out.flush()
                            os.fsync(out.fileno())
                step("download:part")
                if have < size:
                    raise OSError("连接中断")
                if digest(part) == sha:
                    os.replace(long(part), long(done))
                    step("download:done")
                    return done
                remove_file(part)
                last = "下载到的文件和清单不一致"
            except (OSError, urllib.error.URLError, ValueError) as exc:
                last = str(getattr(exc, "reason", exc))[:200]
                if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403, 404, 410):
                    break
    raise ManagerError("download_failed", "模型文件 %s 下载失败：%s。已下好的部分会留着，重试时接着下。" % (name, last))
