"""Download fixed public assets, import the user's authorized snapshot, verify all files."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

LLAMA = "meta-llama/Meta-Llama-3-8B-Instruct"
MIRROR = "NousResearch/Meta-Llama-3-8B-Instruct"
LOCK = Path(__file__).with_name("models.json")


def digest(path, size, expected):
    if len(expected) == 40:
        return hashlib.sha1(f"blob {size}\0".encode() + path.read_bytes()).hexdigest()
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def manifest(entries=None):
    if entries is None:
        entries = json.loads(LOCK.read_text("utf8"))
    for repo, info in entries.items():
        if repo == LLAMA:
            continue
        target = LLAMA if repo == MIRROR else repo
        root = Path("models/hub") / ("models--" + target.replace("/", "--"))
        rev = info["rev"]
        ref = root / "refs" / info.get("tag", "main")
        yield ref, None, rev
        for name, spec in info["files"].items():
            if repo == MIRROR and name != "README.md" and spec != entries[LLAMA]["files"][name]:
                raise ValueError("Non-identical Meta asset " + name)
            url = None if info.get("restricted") else f"https://huggingface.co/{repo}/resolve/{rev}/{name}"
            yield root / "snapshots" / rev / name, spec, (url, name)


def stage(entry, verify_only, gated=Path("gated")):
    path, spec, where = entry
    if not verify_only:
        path.parent.mkdir(parents=True, exist_ok=True)
    if spec is None:
        if not verify_only:
            path.write_text(where, encoding="ascii")
        if path.read_text("ascii") != where:
            raise ValueError(str(path))
        return
    size, expected = spec
    if path.is_file() and path.stat().st_size == size and digest(path, size, expected) == expected:
        return
    if verify_only:
        raise ValueError(f"Missing or corrupt: {path}")
    part = path.with_suffix(path.suffix + ".part")
    url, name = where
    if url is None:
        shutil.copyfile(gated / name, part)
    else:
        if part.exists() and part.stat().st_size >= size:
            if part.stat().st_size == size and digest(part, size, expected) == expected:
                part.replace(path)
                return
            part.unlink()
        print(f"Downloading {name} ({size:,} bytes)", flush=True)
        cmd = ["curl.exe", "-fsSL", "--proto", "=https", "--retry", "5", "--connect-timeout", "20",
               "--speed-limit", "1000", "--speed-time", "60"]
        output = ["-o", str(part), url]
        if part.exists() and part.stat().st_size:
            response = subprocess.run([*cmd, "-C", "-", "-w", "%{http_code}", *output], stdout=subprocess.PIPE)
            if response.returncode == 33 or response.stdout.strip() == b"416":
                print("Server declined resume. Restarting", name, flush=True)
                part.unlink(missing_ok=True)
                subprocess.run([*cmd, *output], check=True)
            else:
                response.check_returncode()
        else:
            subprocess.run([*cmd, *output], check=True)
    if part.stat().st_size != size or digest(part, size, expected) != expected:
        part.unlink()
        raise ValueError(f"Checksum failed: {path}")
    part.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda entry: stage(entry, args.verify), manifest()))
    print("All pinned model files verified.")
