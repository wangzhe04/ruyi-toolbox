"""管理器在安装位置留一份自己（连同它的 Python），并写一个可以双击的「组件管理器.cmd」。

压缩包解出来的文件夹用完可能就删了，以后体检、回退、卸载还要用到管理器。
"""
from __future__ import annotations

import os
from pathlib import Path
import re

from . import __version__, cleanup
from .fsops import long, patient, require_plain, step, write_atomic
from .home import LAUNCHER as NAME
from .package import version_key
from .store import bundled_python, compare, put_python, python_listing

# 后三行和 build.py 的那一份一样，为什么这样写见那里
LAUNCHER = '@echo off\r\n"%%~dp0manager\\%s\\python\\python.exe" "%%~dp0manager\\%s\\start.py" %%*\r\n' \
           'setlocal & set "RC=%%errorlevel%%"\r\nif %%RC%% neq 0 if "%%~1"=="" pause 1>&2\r\nexit /b %%RC%%\r\n'


def settle(engine) -> bool:
    """调用方已拿着锁。只在从自带 Python 启动时做；已经是留下的那一份就不动。"""
    home, here = engine.home, Path(__file__).resolve().parents[2]
    listing = python_listing(bundled_python())
    shelf = home.root / "manager"
    target = shelf / __version__
    require_plain(target)
    os.makedirs(long(home.root / "packages"), exist_ok=True)
    if not listing or here == target.resolve() or not (here / "start.py").is_file():
        return False
    newer = [p.name for p in (shelf.iterdir() if shelf.is_dir() else ()) if re.fullmatch(r"\d+\.\d+\.\d+", p.name) and version_key(p.name) > version_key(__version__)
             and (p / "start.py").is_file() and (p / "python" / "python.exe").is_file()]
    if newer:
        engine.report.say("你打开的是旧的管理器 %s。安装位置里有更新的 %s，请改用：%s" % (__version__, newer[0], home.root / NAME))
        return False
    mine = {p.relative_to(here).as_posix(): p.read_bytes() for p in [here / "start.py", *sorted((here / "app").rglob("*.py"))]}
    kept = python_listing(target / "python")
    same = kept == listing and not compare(target / "python", listing["files"], False, "") and all(
        (target / n).is_file() and (target / n).read_bytes() == d for n, d in mine.items())
    if not same:
        stage = cleanup.stage(home, cleanup.inventory(mine, python=listing) + ["python/.python.json.ruyi-manager.tmp"])
        for name, data in mine.items():
            os.makedirs(long((stage / name).parent), exist_ok=True)
            with open(long(stage / name), "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
        put_python(home, listing["version"], stage / "python", engine.report)
        step("settle:copied")
        if target.exists():
            if not engine._discard(target) and target.exists():
                cleanup.discard_stage(stage)
                engine.report.say("旧管理器已保留 / Existing manager kept: %s" % target)
                return False
        os.makedirs(long(shelf), exist_ok=True)
        patient(os.rename, long(stage), long(target))
        step("placed:manager")
    write_atomic(home.root / NAME, (LAUNCHER % (__version__, __version__)).encode("ascii"), "launcher")
    for old in shelf.iterdir():   # 旧版管理器用不上了；正在运行的那份删不掉，下次再说
        if old.name != __version__ and re.fullmatch(r"\d+\.\d+\.\d+", old.name):
            if not engine._discard(old):
                engine.report.say("旧管理器已保留 / Existing manager kept: %s" % old)
    return True
