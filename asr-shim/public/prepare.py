"""Online staging of the relocatable ASR runtime. The target needs no uv, HF login or network."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent / "RuyiASR"
RUNTIME = ROOT / "runtime"
PYTHON = RUNTIME / "python.exe"
TORCH = "torch-2.9.1+cu128-cp311-cp311-win_amd64.whl"
TORCH_HASH = "633005a3700e81b5be0df2a7d3c1d48aced23ed927653797a3bd2b144a3aeeb6"
VC_HASH = "cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT))
from install import assets
from stage_models import stage


def fetch(path, url, size, digest):
    stage((path, (size, digest), (url, path.name)), False)


def runtime():
    if sys.version_info[:3] != (3, 11, 15) or sys.maxsize < 2**32:
        raise RuntimeError("Run Prepare.cmd for Windows x64")
    if not RUNTIME.exists():
        src = Path(sys.base_prefix).resolve()
        if not src.is_relative_to((TOOLS / "python").resolve()):
            raise RuntimeError("Use the managed Python bundled by Prepare.cmd")
        temp = ROOT / "runtime.partial"
        shutil.copytree(src, temp, dirs_exist_ok=True, ignore=shutil.ignore_patterns(
            "__pycache__", "Scripts", "site-packages", "*.pyc"))
        (temp / "Lib/site-packages").mkdir(exist_ok=True)
        temp.rename(RUNTIME)
    uv = TOOLS / "uv.exe"
    args = [uv, "pip", "install", "--no-config", "--python", PYTHON,
            "--no-deps", "--only-binary=:all:", "--link-mode", "copy", "--break-system-packages"]
    subprocess.run([*args, "--require-hashes", "-r", ROOT / "requirements-win.txt"], check=True)
    wheel = TOOLS / "cache" / TORCH
    # An existing Motion wheel may be reused, but trust only its pinned digest.
    cache = os.getenv("RUYI_TORCH_WHEEL", "")
    if cache and Path(cache).is_file() and Path(cache).name == TORCH:
        candidate = Path(cache).resolve()
        stage((candidate, (2862053760, TORCH_HASH), (None, TORCH)), True)
        wheel = candidate
    else:
        fetch(wheel, "https://download-r2.pytorch.org/whl/cu128/" + TORCH.replace("+", "%2B"),
              2862053760, TORCH_HASH)
    subprocess.run([*args, wheel], check=True)
    subprocess.run([uv, "pip", "check", "--no-config", "--python", PYTHON], check=True)
    # No absolute launcher paths, installer caches or the origin of a user's local wheel.
    for folder in (RUNTIME / "Lib/site-packages").glob("*.dist-info"):
        for name in ("direct_url.json", "uv_cache.json", "uv_build.json"):
            (folder / name).unlink(missing_ok=True)
    for launcher in (RUNTIME / "Scripts").glob("*.exe"):
        launcher.unlink()
    # Isolate all component invocations including the existing -m registry entry.
    (RUNTIME / "python311._pth").write_text(".\nDLLs\nLib\nLib/site-packages\n..\n", "ascii")
    fetch(ROOT / "VC_redist.x64.exe", "https://download.visualstudio.microsoft.com/download/pr/"
          "ced55bd0-7b56-4221-832d-ba87f2f40e8c/" + VC_HASH.upper() + "/VC_redist.x64.exe",
          25635768, VC_HASH)


if __name__ == "__main__":
    print("[1/3] Installing the Windows x64 runtime and CUDA libraries...")
    runtime()
    print("[2/3] Preparing the public Qwen3-ASR-0.6B model...")
    for path, url, size, sha in assets():
        fetch(path, url, size, sha)
    print("[3/3] Verifying model and runtime without network...")
    subprocess.run([PYTHON, "-I", "-B", "-X", "utf8", ROOT / "install.py", "check"], check=True)
    print("READY. Copy the complete RuyiASR folder and run Register.cmd on the offline computer.")
