"""看一眼：已登记的识别组件搬出开发目录要搬什么、占多大、有什么要当心。只读，不改任何文件。

为什么要搬：登记文件若指着 git 仓库里的目录，切一次分支就换掉了正在用的组件，`git clean -x` 还会删掉
它的虚拟环境和模型。真正的搬动由组件管理器来做（由用户自己启动），本脚本只出清单。

用法：  python tools/plan_component_move.py            给人看的清单
        python tools/plan_component_move.py --json     给程序用的
        python tools/plan_component_move.py --no-sizes 不统计大小（ROCm 环境有几万个文件，第一次统计可能要一两分钟）
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys

COMPONENTS = ("asr-shim", "asr-stream")
PATH_MAX = 259   # Windows 没有打开长路径支持时，一条路径最多这么多字符
MODEL_KEYS = ("RUYI_ASR_MODELS_ROOT", "RUYI_ASR_MODEL_DIR", "RUYI_ASR_STREAM_MODEL_DIR", "RUYI_ASR_STREAM_OFFLINE_MODEL_DIR")


def checkout_of(folder: Path):
    """folder 在哪个 git 检出里、检出的是哪个分支。不在检出里回 (None, "")。不调用 git，免得动它的索引。"""
    for top in (folder, *folder.parents):
        mark = top / ".git"
        if not mark.exists():
            continue
        try:
            if mark.is_file():   # 工作树：.git 是一行「gitdir: 路径」
                mark = (top / mark.read_text(encoding="utf-8").partition(":")[2].strip()).resolve()
            head = (mark / "HEAD").read_text(encoding="utf-8").strip()
        except OSError:
            head = ""
        return top, head.removeprefix("ref: refs/heads/")
    return None, ""


def tree_size(folder: Path):
    """(文件数, 字节数, 最长的相对路径有几个字符)。不跟随链接。"""
    top = str(folder)
    if os.name == "nt" and not top.startswith("\\\\"):
        top = "\\\\?\\" + os.path.abspath(top)   # 有些环境的路径超过 260 个字符，不加前缀就读不到
    files = size = longest = 0
    stack = [top]
    while stack:
        with os.scandir(stack.pop()) as rows:
            for row in rows:
                info = row.stat(follow_symlinks=False)
                if getattr(info, "st_file_attributes", 0) & 0x400 and row.is_dir():
                    continue   # 目录联接：is_dir(follow_symlinks=False) 拦不住它，可能绕成圈
                if row.is_dir(follow_symlinks=False):
                    stack.append(row.path)
                elif row.is_file(follow_symlinks=False):
                    files += 1
                    size += info.st_size
                    longest = max(longest, len(row.path) - len(top) - 1)
    return files, size, longest


def runtime_of(command: Path):
    """登记的解释器所在的运行环境：基础 Python 在哪、有没有指回源码目录的「可编辑安装」。"""
    root = command.parent.parent
    if not (root / "pyvenv.cfg").is_file():   # 便携包自带的 Python：python.exe 就在运行环境的最上层
        root = command.parent
        return {"path": str(root) if (root / "Lib").is_dir() else "", "portable": True, "basePython": "", "basePythonFound": True,
                "pythonVersion": "", "linksBack": []}
    row = {"path": str(root), "portable": False, "basePython": "", "basePythonFound": False, "pythonVersion": "", "linksBack": []}
    try:
        for line in (root / "pyvenv.cfg").read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "home":
                row["basePython"] = value.strip()
                row["basePythonFound"] = Path(value.strip()).is_dir()
            elif key.strip() in ("version_info", "version"):
                row["pythonVersion"] = value.strip()
    except OSError:
        pass
    site = root / "Lib" / "site-packages"
    if site.is_dir():
        row["linksBack"] = sorted(p.name for p in site.iterdir() if p.name.startswith("__editable__"))
    return row


def model_folders(env):
    """登记里写明的每一份模型。models 根目录按一份一个子目录展开。"""
    for key in MODEL_KEYS:
        value = env.get(key)
        if not value:
            continue
        folder = Path(value)
        if key == "RUYI_ASR_MODELS_ROOT":
            yield from sorted(p for p in folder.iterdir() if (p / "config.json").is_file()) if folder.is_dir() else [folder]
        else:
            yield folder


def inspect(path: Path, sizes=True):
    try:
        record = json.loads(path.read_text(encoding="utf-8-sig"))
        run = record["run"]
        run["command"], run["cwd"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"id": path.stem, "version": "", "registration": str(path), "cwd": "", "checkout": "", "branch": "", "mustMove": False,
                "runtime": {"path": "", "portable": False, "linksBack": []}, "models": [], "problems": ["登记文件读不懂：%s" % (exc or type(exc).__name__)]}
    command, cwd = Path(run.get("command") or ""), Path(run.get("cwd") or "")
    top, branch = checkout_of(cwd)
    if top is None:   # 程序在外面、环境还在仓库里，也得搬
        top, branch = checkout_of(command.parent)
    for folder in model_folders(run.get("env") or {}):   # 只有模型在仓库里也一样：git clean -x 会删掉它们
        if top is None:
            top, branch = checkout_of(folder)
    runtime = runtime_of(command)
    models = []
    for folder in model_folders(run.get("env") or {}):
        files, size = tree_size(folder)[:2] if sizes and folder.is_dir() else (None, None)
        models.append({"path": str(folder), "found": folder.is_dir(), "files": files, "bytes": size})
    if sizes and runtime["path"]:
        runtime["files"], runtime["bytes"], runtime["longestPath"] = tree_size(Path(runtime["path"]))
    problems = [] if runtime["path"] or not command.is_file() else ["认不出这个解释器属于哪个运行环境，大小没有算进去：%s" % command]
    if not command.is_file():
        problems.append("登记的解释器不存在：%s" % command)
    if not cwd.is_dir():
        problems.append("登记的工作目录不存在：%s" % cwd)
    if runtime["path"] and not runtime["basePythonFound"]:
        problems.append("虚拟环境依赖的 Python 找不到：%s" % (runtime["basePython"] or "没有写明"))
    problems += ["模型目录不存在：%s" % m["path"] for m in models if not m["found"]]
    return {"id": path.stem, "version": record.get("version"), "registration": str(path), "cwd": str(cwd),
            "checkout": str(top) if top else "", "branch": branch, "mustMove": top is not None,
            "runtime": runtime, "models": models, "problems": problems}


def plan(records: Path, target: Path, sizes=True):
    rows = [inspect(records / (name + ".json"), sizes) for name in COMPONENTS if (records / (name + ".json")).is_file()]
    for row in rows:
        row["target"] = str(target / row["id"])
        row["targetPathLength"] = len(str(target / row["id"] / "0.0.0" / "runtime")) + 1 + row["runtime"].get("longestPath", 0)
        if row["targetPathLength"] > PATH_MAX:
            row["problems"].append("搬过去以后最长的路径有 %d 个字符，超过 Windows 的 %d 个，要换一个更短的位置" % (row["targetPathLength"], PATH_MAX))
    home = target
    while not home.exists() and home != home.parent:
        home = home.parent
    need = sum((r["runtime"].get("bytes") or 0) + sum(m["bytes"] or 0 for m in r["models"]) for r in rows) if sizes else None
    return {"components": rows, "target": str(target), "needBytes": need, "freeBytes": shutil.disk_usage(home).free}


def text(result):
    gb = lambda n: "没有统计" if n is None else "%.2f GB" % (n / 1024 ** 3)  # noqa: E731
    out = []
    if not result["components"]:
        return "没有找到已登记的识别组件，不需要搬。"
    for r in result["components"]:
        out.append("■ %s %s" % (r["id"], r["version"]))
        if r["mustMove"]:
            out.append("  需要搬：它的程序、环境或模型在 git 仓库里，当前分支是 %s。切换分支或清理仓库会弄坏它。" % (r["branch"] or "（未知）"))
        elif r["cwd"]:
            out.append("  不在 git 仓库里，不急着搬。")
        rt = r["runtime"]
        out.append("  运行环境：%s（%s）" % (rt["path"] or "认不出", gb(rt.get("bytes"))))
        if rt["linksBack"]:
            out.append("  要当心：环境里有 %d 个指回源码目录的链接。只复制文件夹的话，搬完仍会用到旧目录，管理器必须去掉它们。" % len(rt["linksBack"]))
        for m in r["models"]:
            out.append("  模型：%s（%s）" % (m["path"], gb(m["bytes"])))
        out.append("  搬到：%s" % r["target"])
        out += ["  问题：" + p for p in r["problems"]]
        out.append("")
    out.append("全部复制需要 %s，目标磁盘还有 %s。" % (gb(result["needBytes"]), gb(result["freeBytes"])))
    out.append("这只是清单，没有改动任何文件。")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    home = Path(os.environ.get("RUYI_TOOLBOX_HOME", "").strip() or Path.home() / ".ruyi-toolbox")
    ap.add_argument("--records", type=Path, default=Path(os.environ.get("RUYI_TOOLBOX_COMPONENTS_DIR", "").strip() or home / "components"))
    ap.add_argument("--target", type=Path, default=Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "RuyiToolbox" / "components")
    ap.add_argument("--no-sizes", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    result = plan(args.records, args.target, not args.no_sizes)
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else text(result))
    return 1 if any(r["problems"] for r in result["components"]) else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace") if not stream.isatty() else None
    sys.exit(main())
