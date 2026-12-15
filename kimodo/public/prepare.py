"""Prepare the relocatable runtime from the public Windows release."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
BASE = TOOLS.parent / "RuyiMotion"
RUNTIME = BASE / "runtime"
PYTHON = RUNTIME / "python.exe"
SITE = RUNTIME / "Lib/site-packages"
UV = TOOLS / "uv.exe"
GATED = TOOLS.parent / "gated"
TORCH = "torch-2.9.1+cu128-cp311-cp311-win_amd64.whl"
TORCH_HASH = "633005a3700e81b5be0df2a7d3c1d48aced23ed927653797a3bd2b144a3aeeb6"
VC_HASH = "cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b"
sys.path.insert(0, str(TOOLS))
from stage_models import manifest, stage


def fetch(file, url, size, sha):
    stage((file, (size, sha), (url, file.name)), False)


def select_models():
    entries = json.loads((TOOLS / "models.json").read_text("utf8"))
    for name, info in list(entries.items()):
        if not info.get("restricted"):
            continue
        if GATED.is_dir():
            print("Checking authorized local snapshot:", name)
            for item in manifest({name: info}):
                stage(item, False, GATED)
        else:
            try:
                for item in manifest({name: info}):
                    stage(item, True)
            except (OSError, ValueError):
                print("Skipping optional model without a local snapshot:", name)
                del entries[name]
    return entries


def dependencies(public):
    if not RUNTIME.exists():
        temp = BASE / "runtime.partial"
        shutil.copytree(sys.base_prefix, temp, dirs_exist_ok=True)
        temp.rename(RUNTIME)
    opt = [UV, "pip", "install", "--no-config", "--python", PYTHON, "--break-system-packages",
           "--no-deps", "--link-mode", "copy"]
    subprocess.run([*opt, "-r", BASE / "requirements-win.txt"], check=True)
    wheel = TOOLS / "cache" / TORCH
    fetch(wheel, "https://download-r2.pytorch.org/whl/cu128/" + TORCH.replace("+", "%2B"),
          2862053760, TORCH_HASH)
    subprocess.run([*opt, wheel], check=True)
    subprocess.run([*opt, "--reinstall", *sorted((TOOLS / "wheels").glob("*.whl"))], check=True)
    # The Viser dev sources trigger a node/npm rebuild even with the compiled client.
    client = SITE / "viser/client"
    if not (client / "build/index.html").is_file():
        raise FileNotFoundError("Prebuilt Viser client missing")
    if (client / "src").exists():
        shutil.rmtree(client / "src")
    subprocess.run([PYTHON, "-I", "-X", "utf8", "prepare_runtime.py"], check=True)
    if public:
        # Keep the upstream editor's model selector in sync with the installed set.
        registry = SITE / "kimodo/model/registry.py"
        line = '    "nvidia/Kimodo-SMPLX-RP-v1",\n'
        text = registry.read_text("utf8")
        if text.count(line) != 1:
            raise ValueError("Unexpected Kimodo registry")
        registry.write_text("# Modified for Ruyi Windows build: omit uninstalled SMPL-X.\n"
                            + text.replace(line, ""), "utf8")
    fetch(BASE / "VC_redist.x64.exe", "https://download.visualstudio.microsoft.com/download/pr/"
          "ced55bd0-7b56-4221-832d-ba87f2f40e8c/" + VC_HASH.upper() + "/VC_redist.x64.exe",
          25635768, VC_HASH)


def main():
    os.chdir(BASE)
    entries = select_models()
    print("[1/3] Installing Python packages and CUDA runtime...", flush=True)
    dependencies(not any(info.get("restricted") for info in entries.values()))
    print("[2/3] Preparing and verifying model files...", flush=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda item: stage(item, False, GATED), manifest(entries)))
    pending = BASE / "models.json.tmp"
    pending.write_text(json.dumps(entries, indent=2), "utf8")
    pending.replace(BASE / "models.json")
    print("[3/3] Checking offline installation...", flush=True)
    subprocess.run([PYTHON, "-I", "-X", "utf8", "install.py", "check"], check=True)
    print("READY. Copy the entire RuyiMotion directory to the offline PC and run Register.cmd.")


if __name__ == "__main__":
    main()
