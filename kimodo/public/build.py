"""Build the public installer with a fixed allowlist. Never package a runtime or a model cache."""
from hashlib import file_digest
from importlib.metadata import distribution
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
WHEELS = (
    "kimodo-1.0.0-cp311-cp311-win_amd64.whl", "py_soma_x-0.3.6-py3-none-any.whl",
    "ruyi_motion_reference-0.1.0-py3-none-any.whl", "viser-1.0.16-py3-none-any.whl",
)


def client_licenses(client):
    lock = json.loads((client / "package-lock.json").read_text("utf8"))
    for folder, info in lock["packages"].items():
        if not folder or not (client / folder).is_dir():
            continue
        yield f"{folder} {info['version']} {info.get('license', '')}\n"
        for path in sorted((client / folder).iterdir()):
            if path.name.lower().startswith(("license", "notice", "copying")) and path.is_file():
                yield path.read_text("utf8", errors="replace") + "\n"


def cmd(z, name, script):
    z.writestr(name + ".cmd", script.strip().replace("\n", "\r\n") + "\r\n")


def build(out):
    uv = distribution("uv")
    if uv.version != "0.12.2":
        raise RuntimeError("Use uv 0.12.2 from PyPI")
    out.mkdir(exist_ok=True, parents=True)
    package = out / "RuyiMotionEngine-1.2.0-Windows-x64.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        prefix = "RuyiMotion/"
        cmd(z, "Prepare", (HERE / "Prepare.cmd").read_text("ascii"))
        cmd(z, "Install", '@echo off\ncd /d "%~dp0" || exit /b 1\nPrepare.cmd register')
        cmd(z, "Login-HuggingFace", '@echo off\ncd /d "%~dp0" || exit /b 1\nPrepare.cmd login')
        z.write(HERE / "README.md", "README.md")
        z.write(HERE / "prepare.py", "tools/prepare.py")
        for file in ("stage_models.py", "models.json"):
            z.write(SRC / file, "tools/" + file)
        for file in uv.files:
            if file.name == "uv.exe":
                z.write(file.locate(), "tools/uv.exe")
            if file.name in ("LICENSE-APACHE", "LICENSE-MIT"):
                z.write(file.locate(), prefix + "notices/uv/" + file.name)
        if "tools/uv.exe" not in z.namelist():
            raise ValueError("Missing uv")
        for name in WHEELS:
            wheel = out / "wheels" / name
            with zipfile.ZipFile(wheel) as w:
                for file in w.namelist():
                    if file.lower().endswith((".safetensors", ".pt", ".ckpt", ".bin", "smplx_neutral.npz",
                                              ".env", ".log", "direct_url.json")):
                        raise ValueError(file)
            z.write(wheel, "tools/wheels/" + name, compress_type=zipfile.ZIP_STORED)
        for name in ("ruyi_compute.py", "plugin.py", "engine.py", "motion_revise.py", "motion_hyperlink.py", "compose.py", "bake.py", "unreal_import.py",
                     "motion_editor.py", "motion_editor_blender.py", "motion_editor_ue.py",
                     "motion_editor_godot.gd", "EDITORS.md", "verify_editors.py",
                     "editor.py", "install.py", "test_offline.py",
                     "prepare_runtime.py", "requirements-win.txt", "NOTICE.md"):
            z.write(SRC / name, prefix + name)
        z.write(SRC.parent / "motion-reference/blender_import.py", prefix + "blender_import.py")
        z.write(SRC.parent / "LICENSE", prefix + "LICENSE")
        guide = (SRC / "README.md").read_text("utf8")
        guide = guide[:guide.index("## Windows")] + "## 安装\n\n运行 Register.cmd 登记。\n\n" + guide[guide.index("3. 重启"):]
        z.writestr(prefix + "README.md", guide.replace("3. 重启", "1. 重启").replace("4. 可以", "2. 可以"))
        for path in ("upstream/LICENSE", "upstream/ATTRIBUTIONS.MD", "soma/LICENSE", "soma/ATTRIBUTIONS.MD",
                     "viser/LICENSE", "viser/LICENSE_NV", "upstream/README.md", "upstream/CHANGELOG.md",
                     "pybind/LICENSE", "eigen/COPYING.MPL2", "eigen/COPYING.BSD", "eigen/COPYING.README"):
            z.write(path, prefix + "notices/" + path)
        z.writestr(prefix + "notices/viser/client.txt", "\n".join(client_licenses(Path("viser/src/viser/client"))))
        for folder in ("upstream/benchmark", "upstream/docs/source"):
            for path in sorted(Path(folder).rglob("*")):
                if path.suffix in (".py", ".md"):
                    z.write(path, prefix + path.relative_to("upstream").as_posix())
        for command, args in (("Register", "install.py register"), ("Unregister", "install.py unregister"),
                              ("Check", "install.py check"), ("Editor", "plugin.py demo")):
            cmd(z, prefix + command, '@echo off\ncd /d "%~dp0" || exit /b 1\n'
                'runtime\\python.exe -I -X utf8 ' + args + '\nset "RC=%errorlevel%"\npause\nexit /b %RC%')
    with package.open("rb") as f:
        digest = file_digest(f, "sha256").hexdigest()
    (out / "SHA256SUMS.txt").write_text(f"{digest}  {package.name}\n", "ascii")
    print(package, digest)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
