"""Build Setup.exe and its verified, self-contained ZIP64 payload in a clean staging directory."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from stage_models import manifest

SRC = Path(__file__).resolve().parent
RELEASE = Path(sys.argv[1]).resolve()
RELEASE.mkdir(exist_ok=True, parents=True)
ARCHIVE = RELEASE / "Motion.zip"


def include(z, path, name):
    z.write(path, name, compress_type=zipfile.ZIP_STORED if path.stat().st_size >= 8 * 1024**2
            else zipfile.ZIP_DEFLATED, compresslevel=1)


def bundle():
    subprocess.run([sys.executable, SRC / "stage_models.py", "--verify"], check=True)
    subprocess.run(["runtime/python.exe", "-I", "-X", "utf8", "install.py", "check"], check=True)
    with zipfile.ZipFile(ARCHIVE.with_suffix(".tmp"), "w", allowZip64=True) as z:
        for path, _, _ in manifest():
            include(z, path, path.as_posix())
        for path in Path("runtime").rglob("*"):
            if (not path.is_file() or "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo")
                    or path.name in ("direct_url.json", "uv_cache.json", "uv_build.json", "SMPLX_NEUTRAL.npz")
                    or path.parts[1] in ("Scripts", "include", "libs")
                    or path.parts[1:5] == ("Lib", "site-packages", "viser", "client") and path.parts[5] != "build"):
                continue
            include(z, path, path.as_posix())
        for name in ("ruyi_compute.py", "plugin.py", "engine.py", "motion_revise.py", "motion_hyperlink.py", "compose.py", "bake.py", "unreal_import.py",
                     "motion_editor.py", "motion_editor_blender.py", "motion_editor_ue.py",
                     "motion_editor_godot.gd", "EDITORS.md", "verify_editors.py",
                     "editor.py", "install.py", "models.json", "test_offline.py",
                     "prepare_runtime.py", "README.md", "requirements-win.txt", "NOTICE.md"):
            include(z, SRC / name, name)
        include(z, SRC.parent / "motion-reference/blender_import.py", "blender_import.py")
        include(z, SRC.parent / "LICENSE", "LICENSE")
        for path in ("upstream/LICENSE", "upstream/ATTRIBUTIONS.MD", "soma/LICENSE", "soma/ATTRIBUTIONS.MD",
                     "viser/LICENSE", "viser/LICENSE_NV", "upstream/README.md", "upstream/CHANGELOG.md"):
            include(z, Path(path), "notices/" + path)
        for folder in ("upstream/benchmark", "upstream/docs/source"):
            for path in Path(folder).rglob("*"):
                if path.suffix in (".py", ".md"):
                    include(z, path, path.relative_to("upstream").as_posix())
        for command, args in (("Register", "install.py register"), ("Unregister", "install.py unregister"),
                              ("Check", "install.py check"), ("Editor", "plugin.py demo")):
            z.writestr(command + ".cmd", '@echo off\r\ncd /d "%~dp0"\r\n'
                       'runtime\\python.exe -I -X utf8 ' + args + '\r\npause\r\n')
    ARCHIVE.with_suffix(".tmp").replace(ARCHIVE)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def compile_setup():
    setup = RELEASE / "Setup.exe"
    code = Path("Setup.generated.cs")
    sha = digest(ARCHIVE)
    code.write_text((SRC / "Setup.cs").read_text("utf8").replace("ARCHIVE_SHA256", sha), encoding="utf-8-sig")
    subprocess.run([Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe",
                    "/nologo", "/platform:x64", "/optimize+", "/r:System.IO.Compression.dll",
                    "/r:System.IO.Compression.FileSystem.dll", "/out:" + str(setup), code], check=True)
    (RELEASE / "SHA256SUMS.txt").write_text(f"{sha}  Motion.zip\n{digest(setup)}  Setup.exe\n", "ascii")
    for doc in ("NOTICE.md", "README.md"):
        shutil.copyfile(SRC / doc, RELEASE / doc)
    print("Release:", RELEASE)


if __name__ == "__main__":
    bundle()
    compile_setup()
