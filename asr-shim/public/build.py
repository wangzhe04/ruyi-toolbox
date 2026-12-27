"""Build the public Windows ASR downloader using a strict allowlist (no model, token or venv)."""
import hashlib
from importlib.metadata import distribution
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOURCES = ("__init__", "__main__", "audio", "autopick", "card", "devices", "engine",
           "hyperlink", "multipart", "qwen_backend", "registry", "ruyi_compute", "server", "watchdog")


def build(out):
    uv = distribution("uv")
    if uv.version != "0.12.2":
        raise RuntimeError("Build with uv 0.12.2")
    out.mkdir(parents=True, exist_ok=True)
    package = out / "RuyiASR-0.2.6-Windows-x64.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        z.writestr("Prepare.cmd", (HERE / "Prepare.cmd").read_text("ascii").replace("\n", "\r\n"))
        z.writestr("Install.cmd", '@echo off\r\ncd /d "%~dp0" || exit /b 1\r\nPrepare.cmd register\r\n')
        z.write(HERE / "README.md", "README.md")
        z.write(HERE / "README.md", "RuyiASR/README.md")
        z.write(HERE / "prepare.py", "tools/prepare.py")
        z.write(HERE / "stage_models.py", "tools/stage_models.py")
        z.write(REPO / "LICENSE", "RuyiASR/LICENSE")
        for file in ("install.py", "model.json", "requirements-win.txt"):
            z.write(HERE / file, "RuyiASR/" + file)
        for name in SOURCES:
            path = "ruyi_asr_shim/" + name + ".py"
            z.write(HERE.parent / path, "RuyiASR/" + path)
        for file in uv.files:
            if file.name == "uv.exe":
                z.write(file.locate(), "tools/uv.exe")
            elif file.name in ("LICENSE-APACHE", "LICENSE-MIT"):
                z.write(file.locate(), "tools/notices/uv/" + file.name)
        if not {"tools/uv.exe", "tools/notices/uv/LICENSE-APACHE", "tools/notices/uv/LICENSE-MIT"} <= set(z.namelist()):
            raise RuntimeError("Expected uv and its licenses")
        for action in ("Check", "Register", "Unregister"):
            z.writestr("RuyiASR/" + action + ".cmd",
                       '@echo off\r\nsetlocal\r\ncd /d "%~dp0" || exit /b 1\r\n'
                       'runtime\\python.exe -I -B -X utf8 install.py ' + action.lower() +
                       '\r\nset "RC=%errorlevel%"\r\nif /I not "%~1"=="unattended" pause\r\nexit /b %RC%\r\n')
    with package.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    print(digest, package)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
