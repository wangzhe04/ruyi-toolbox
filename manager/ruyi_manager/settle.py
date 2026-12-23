"""管理器在安装位置留一份自己，并写一个可以双击的「组件管理器.cmd」。

压缩包解出来的文件夹用完可能就删了，以后体检、回退、卸载还要用到管理器。
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

from . import __version__
from .fsops import long, read_json, remove_tree, step, write_atomic
from .store import ensure_python, place

LAUNCHER = '@echo off\r\n"%%~dp0python\\%s\\python.exe" "%%~dp0manager\\%s\\start.py" %%*\r\nif errorlevel 1 pause\r\n'


def settle(engine) -> bool:
    """调用方已拿着锁。只在从自带 Python 启动时做；已经是留下的那一份就不动。"""
    home, here = engine.home, Path(__file__).resolve().parents[2]
    listing = read_json(Path(os.environ.get("RUYI_MANAGER_PYTHON_SOURCE") or Path(sys.executable).parent) / "python.json")
    target = home.root / "manager" / __version__
    if not listing or here == target.resolve() or not (here / "start.py").is_file():
        return False
    ensure_python(home, listing["version"], engine.report)
    if not (target / "start.py").is_file():
        stage = home.scratch()
        for path in [here / "start.py", *sorted((here / "app").rglob("*"))]:
            if path.is_file() and "__pycache__" not in path.parts:
                copy = stage / path.relative_to(here)
                os.makedirs(long(copy.parent), exist_ok=True)
                with open(long(copy), "wb") as fh:
                    fh.write(path.read_bytes())
                    fh.flush()
                    os.fsync(fh.fileno())
        step("settle:copied")
        if target.exists():
            remove_tree(target)
        place(stage, target, "manager")
    write_atomic(home.root / "组件管理器.cmd", (LAUNCHER % (listing["version"], __version__)).encode("ascii"), "launcher")
    return True
