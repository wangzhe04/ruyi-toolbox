"""做出给用户双击的压缩包（开发者用）。

    python manager/build.py --packages dist --out dist

包里有：组件管理器.cmd、说明.txt、program（管理器和它自带的 Python）、packages（组件包）。目标电脑不需要 Python，也不需要联网。
Python 用 python.org 的官方 Windows 嵌入版，按写死的摘要核对。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack import START, WHEN  # noqa: E402
from ruyi_manager import __version__  # noqa: E402
from ruyi_manager.fsops import digest  # noqa: E402
from ruyi_manager.package import SUFFIX, Package  # noqa: E402

HERE = Path(__file__).resolve().parent
PYTHON = {"version": "3.12.10", "source": "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
          "sha256": "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3", "licence": "PSF-2.0"}
# 退出码要自己带出来：不用 call 启动时，最后一行是什么，别人看到的就是什么。
# 出了错只在双击（没有参数）时停下来等一个键，字走标准错误：读 doctor --json 的程序只该读到 JSON，也不会替人按键。
LAUNCHER = '@echo off\r\n"%~dp0program\\python\\python.exe" "%~dp0program\\start.py" %*\r\n' \
           'setlocal & set "RC=%errorlevel%"\r\nif %RC% neq 0 if "%~1"=="" pause 1>&2\r\nexit /b %RC%\r\n'


def python_zip(cache: Path) -> Path:
    path = cache / PYTHON["source"].rpartition("/")[2]
    if not path.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        draft = path.with_name(path.name + ".part")
        with urllib.request.urlopen(PYTHON["source"], timeout=60) as answer:
            draft.write_bytes(answer.read())
        draft.replace(path)
    if digest(path) != PYTHON["sha256"]:
        raise SystemExit("Python 的压缩包和写死的摘要不一致：%s" % path)
    return path


def python_files(archive: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(archive) as z:
        files = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
    listing = {**PYTHON, "files": {n: [len(d), hashlib.sha256(d).hexdigest()] for n, d in sorted(files.items())}}
    files["python.json"] = (json.dumps(listing, indent=1) + "\n").encode()
    return files


def program_files(cache: Path) -> dict[str, bytes]:
    out = {"start.py": (START % "ruyi_manager").encode()}
    for path in sorted((HERE / "ruyi_manager").glob("*.py")):
        out["app/ruyi_manager/" + path.name] = path.read_bytes()
    out.update({"python/" + n: d for n, d in python_files(python_zip(cache)).items()})
    out["LICENSE.txt"] = (HERE.parent / "LICENSE").read_bytes()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--packages", type=Path, help="要一起带上的组件包所在的文件夹")
    ap.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / "ruyi-python")
    ap.add_argument("--out", type=Path, default=HERE.parent / "dist")
    ap.add_argument("--unpacked", type=Path, help="不压缩，直接摆成文件夹（自己试用）")
    args = ap.parse_args(argv)
    files = {"组件管理器.cmd": LAUNCHER.encode("ascii"), "说明.txt": (HERE / "说明.txt").read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8-sig")}
    files.update({"program/" + n: d for n, d in program_files(args.cache).items()})
    packages = sorted(args.packages.glob("*" + SUFFIX)) if args.packages else []
    for path in packages:
        Package(path).close()
    if args.unpacked:
        for name, data in files.items():
            (args.unpacked / name).parent.mkdir(parents=True, exist_ok=True)
            (args.unpacked / name).write_bytes(data)
        (args.unpacked / "packages").mkdir(exist_ok=True)
        for path in packages:
            (args.unpacked / "packages" / path.name).write_bytes(path.read_bytes())
        print(args.unpacked)
        return 0
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / ("RuyiToolbox-%s-Windows-x64.zip" % __version__)
    draft = target.with_name(target.name + ".part")
    with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, WHEN)
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(info, files[name])
        for path in packages:   # 已经压过，不再压
            info = zipfile.ZipInfo("packages/" + path.name, WHEN)
            info.external_attr = 0o644 << 16
            with open(path, "rb") as src, archive.open(info, "w", force_zip64=True) as dst:
                while block := src.read(1 << 20):
                    dst.write(block)
    draft.replace(target)
    print("%s  %d MB  SHA-256 %s" % (target, target.stat().st_size // 1048576, digest(target)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
