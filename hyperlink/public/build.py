"""Build the HyperLink Windows distribution from three verified public archives.

Python 3.11+. Never point this at a prepared or installed tree.
"""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import shutil
import stat
import zipfile

HERE = Path(__file__).resolve().parent
VERSION = "1.0.0"


def copy_zip(out, source, prefix, required, names):
    with zipfile.ZipFile(source) as archive:
        if not set(required) <= set(archive.namelist()):
            raise ValueError(f"{source.name} missing required payload")
        for entry in archive.infolist():
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (not parts or name.startswith("/") or "\\" in name or ":" in name or ".." in parts or
                    stat.S_ISLNK(entry.external_attr >> 16) or any(p.endswith((".", " ")) for p in parts)):
                raise ValueError(f"Unsafe archive path: {name}")
            if entry.is_dir():
                continue
            target = prefix + "/" + name
            if target.lower() in names:
                raise ValueError(f"Duplicate path: {target}")
            names.add(target.lower())
            if any(p.lower() in {".env", ".git", "gated", "studio", "token", "stored_tokens", ".ruyi-toolbox"} for p in parts):
                raise ValueError(f"Local data: {target}")
            if prefix.startswith("Online/") and (any(p.lower() in {"cache", "runtime"} for p in parts)
                    or name.lower().endswith((".safetensors", ".ckpt", ".pt", ".npz", ".log"))):
                raise ValueError(f"Non-public payload: {target}")
            with archive.open(entry) as src, out.open(target, "w") as dst:
                shutil.copyfileobj(src, dst, 2**20)


def build(out, workbench, motion, asr, host_source):
    out.mkdir(exist_ok=True, parents=True)
    name = f"RLink-{VERSION}-x64.zip"
    temp = out / (name+".partial")
    names = set()
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for folder, local in [("", "Prepare.cmd"), ("Offline/", "Install.cmd"), ("Online/", "Prepare.ps1")]:
            z.writestr(folder + local, (HERE / local).read_text("ascii").replace("\n", "\r\n"))
        z.write(HERE / "README.md", "README.md")
        z.write(HERE / "README.md", "Offline/HyperLink.md")
        z.writestr("Login-HuggingFace.cmd", '@echo off\r\nsetlocal\r\ncd /d "%~dp0Online\\Motion" || exit /b 1\r\ncall Login-HuggingFace.cmd\r\nexit /b %errorlevel%\r\n')
        for doc in ("10-ruyi-hyperlink.md", "ruyi-hyperlink-v1.schema.json", "11-ruyi-compute.md"):
            z.write(HERE.parents[1] / "docs" / doc, "Offline/docs/" + doc)
        for doc in ("ruyi-hyperlink.md","ruyi-hyperlink-video.md"):
            z.write(host_source / "docs" / "architecture" / doc, "Offline/docs/" + doc)
        copy_zip(z, motion, "Online/Motion", ["Prepare.cmd","RuyiMotion/motion_revise.py",
                 "RuyiMotion/motion_editor.py","RuyiMotion/ruyi_compute.py","RuyiMotion/EDITORS.md"], names)
        copy_zip(z, asr, "Online/ASR", ["Prepare.cmd","RuyiASR/Register.cmd",
                 "RuyiASR/ruyi_asr_shim/ruyi_compute.py"], names)
        copy_zip(z, workbench, "Offline/Workbench", ["app/server.js","Start-Workbench.cmd",
                 "resources/native-video-read.py","RuyiDesktop.exe","mcp/ai-computer-control/install.py"], names)
    with zipfile.ZipFile(temp) as archive:
        failure = archive.testzip()
        if failure:
            raise ValueError(f"Failed CRC check: {failure}")
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate entries")
    temp.replace(out / name)
    with (out / name).open("rb") as stream:
        print(hashlib.file_digest(stream, "sha256").hexdigest(), name, len(names))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("out", "workbench", "motion", "asr", "host_source"):
        cli.add_argument(key, type=Path)
    build(**vars(cli.parse_args()))
