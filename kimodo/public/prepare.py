"""Prepare the relocatable runtime from the public Windows release."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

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
from stage_models import digest, manifest, stage


def fetch(file, url, size, sha):
    stage((file, (size, sha), (url, file.name)), False)


class HubAccessDenied(Exception):
    pass


class RangeUnsupported(Exception):
    pass


def fetch_weight(url, token, dest, size, sha):
    """Resume large transfers even on connections that time out on a single 1 GB GET."""
    import httpx

    if not url.startswith("https://huggingface.co/"):
        raise ValueError("Unexpected Hugging Face endpoint")
    step = 12 * 1024**2
    parts = dest.parent / sha
    parts.mkdir(exist_ok=True, parents=True)

    def chunk(start):
        end = min(start + step, size) - 1
        path = parts / f"{start}.part"
        if path.is_file() and path.stat().st_size == end - start + 1:
            return path
        def save(response):
            response.raise_for_status()
            if response.headers.get("content-range") != f"bytes {start}-{end}/{size}":
                raise RangeUnsupported()
            data = response.read()
            if len(data) != end - start + 1:
                raise ValueError("Incomplete range")
            path.write_bytes(data)
            return path

        for attempt in range(4):
            try:
                # Only send credentials to the official Hub. Follow signed redirects without them.
                headers = {"Range": f"bytes={start}-{end}", "Authorization": "Bearer " + token}
                with client.stream("GET", url, headers=headers) as response:
                    if response.status_code in (401, 403):
                        raise HubAccessDenied()
                    if not response.is_redirect:
                        return save(response)
                    target = response.headers["location"]
                if not target.startswith("https://"):
                    raise ValueError("Unexpected redirect")
                with client.stream("GET", target, headers={"Range": headers["Range"]},
                                   follow_redirects=True) as response:
                    return save(response)
            except (httpx.HTTPError, ValueError):
                if attempt == 3:
                    raise
                time.sleep(2**attempt)

    tmp = dest.with_suffix(".partial")
    with httpx.Client(timeout=120) as client:
        chunk(0)
        with ThreadPoolExecutor(12) as pool, tmp.open("wb") as out:
            for path in pool.map(chunk, range(0, size, step)):
                with path.open("rb") as src:
                    shutil.copyfileobj(src, out)
                print(f"SMPL-X {out.tell() * 100 // size}%", flush=True)
    if digest(tmp, size, sha) != sha:
        for part in parts.glob("*.part"):
            part.unlink()
        raise ValueError("SMPL-X checksum failed")
    tmp.replace(dest)
    for part in parts.glob("*.part"):
        part.unlink()


def download_authorized(name, info):
    """Keep the CLI login and Hub download metadata outside the portable tree."""
    from huggingface_hub import get_token, hf_hub_download, hf_hub_url
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError

    cache = TOOLS / "cache" / "smplx"
    try:
        token = get_token()
        if not token:
            print("No HF login. For SMPL-X, run Login-HuggingFace.cmd and retry.")
            return None
        print("Checking Hugging Face access and downloading", name, flush=True)
        for file, (size, sha) in sorted(info["files"].items(), key=lambda pair: -pair[1][0]):
            local = cache / file
            if local.is_file() and local.stat().st_size == size and digest(local, size, sha) == sha:
                continue
            if size > 100 * 1024**2:
                url = hf_hub_url(name, filename=file, revision=info["rev"], endpoint="https://huggingface.co")
                try:
                    fetch_weight(url, token, local, size, sha)
                    continue
                except HubAccessDenied:
                    print("SMPL-X access denied. Check NVIDIA approval and your Hugging Face login.")
                    return None
                except RangeUnsupported:
                    print("Range requests unsupported. Using the Hugging Face downloader.")
            hf_hub_download(repo_id=name, revision=info["rev"], filename=file, local_dir=cache,
                            endpoint="https://huggingface.co", token=True, force_download=local.exists())
    except HfHubHTTPError as exc:
        if isinstance(exc, GatedRepoError) or getattr(exc.response, "status_code", None) in (401, 403):
            print("SMPL-X access denied. Check NVIDIA approval and your Hugging Face login.")
            return None
        raise RuntimeError("Hugging Face download failed. Retry Prepare.cmd.") from None
    except Exception as exc:
        # Do not print signed download URLs or authentication details.
        raise RuntimeError(f"SMPL-X download failed ({type(exc).__name__}). Retry Prepare.cmd.") from None
    return cache


def select_models():
    entries = json.loads((TOOLS / "models.json").read_text("utf8"))
    for name, info in list(entries.items()):
        if not info.get("restricted"):
            continue
        source = GATED
        if not GATED.is_dir():
            try:
                for item in manifest({name: info}):
                    stage(item, True)
                print("Verified existing SMPL-X installation.")
                continue
            except (OSError, ValueError):
                source = download_authorized(name, info)
            if source is None:
                del entries[name]
                continue
        for item in manifest({name: info}):
            stage(item, False, source)
        print("SMPL-X verified and included.")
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
    included = any(info.get("restricted") for info in entries.values())
    count = sum(name.startswith("nvidia/Kimodo-") for name in entries)
    print(f"READY: {count} motion models. SMPL-X " + ("included." if included else "NOT included."))
    print("Copy the entire RuyiMotion directory to the offline PC and run Register.cmd.")


if __name__ == "__main__":
    main()
