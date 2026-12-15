"""In-place Windows installer. Offline and relocatable. Run via the included Python."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from plugin import BASE, HOME, HUB, LOCK, MODELS, VERSION, offline, ready_models

REGISTRY = Path(os.environ.get("RUYI_TOOLBOX_HOME") or Path.home() / ".ruyi-toolbox") / "components"


def selfcheck():
    offline()
    if Path(sys.executable).resolve() != BASE / "runtime/python.exe":
        raise RuntimeError("Run using the bundled runtime")
    if ready_models() != MODELS:
        raise RuntimeError("Incomplete Kimodo weights")
    if os.name == "nt":
        import ctypes
        try:
            for name in ("msvcp140.dll", "msvcp140_2.dll"):
                ctypes.WinDLL(name)
        except OSError:
            raise RuntimeError("Install VC_redist.x64.exe from RuyiMotion, then retry on this PC.") from None
    print("Checking local model hashes. This can take a few minutes...", flush=True)
    for repo, item in LOCK.items():
        if repo.startswith("meta-llama/"):
            continue
        name = repo.replace("NousResearch/", "meta-llama/")
        model = HUB / ("models--" + name.replace("/", "--"))
        rev = (model / "refs" / item.get("tag", "main")).read_text("utf8").strip()
        if rev != item["rev"]:
            raise ValueError(f"{repo}: wrong revision")
        for file, (size, expected) in item["files"].items():
            path = model / "snapshots" / rev / file
            if path.stat().st_size != size:
                raise ValueError(f"Incomplete file: {path}")
            with path.open("rb") as stream:
                digest = (hashlib.file_digest(stream, "sha256") if len(expected) == 64 else
                          hashlib.sha1(f"blob {size}\0".encode() + stream.read()))
            if digest.hexdigest() != expected:
                raise ValueError(f"Corrupt file: {path}")
    import torch
    import jsonschema
    import motion_correction  # noqa: F401 - native module smoke test
    import viser
    import compose  # noqa: F401
    for script in ("bake.py", "unreal_import.py"):
        compile((BASE / script).read_bytes(), script, "exec")
    from kimodo.demo import Demo  # noqa: F401 - check the frontend dependencies
    from kimodo.model.llm2vec.models.bidirectional_llama import LlamaBiModel  # noqa: F401
    from huggingface_hub import snapshot_download
    from plugin import TOOLS
    for tool in TOOLS.values():
        jsonschema.Draft202012Validator.check_schema(tool["inputSchema"])
    for model in MODELS:
        snapshot_download("nvidia/" + model, local_files_only=True)
    if not (Path(viser.__file__).parent / "client/build/index.html").exists():
        raise FileNotFoundError("Viser frontend")
    if torch.cuda.is_available():
        print("CUDA", torch.cuda.get_device_name(), torch.ones(1, device="cuda").item())
    else:
        print("CUDA unavailable. CPU inference will be slower.")
    subprocess.run([sys.executable, "-I", "-m", "ruyi_motion_reference", "selfcheck"], check=True)
    for sub in ("jobs", "inbox", "motions"):
        (HOME / sub).mkdir(parents=True, exist_ok=True)
    print("Ruyi Motion Engine offline runtime OK:", len(MODELS), "models.")


def entries():
    for mcp in (True, False):
        name = "kimodo" if mcp else "motion-reference"
        args = ["-I", "-X", "utf8"] + ([str(BASE / "plugin.py"), "serve"] if mcp else
                                       ["-m", "ruyi_motion_reference", "run"])
        item = dict(schema=1, id=name, kind="mcp" if mcp else "worker",
                    name="如意动作引擎 · Ruyi Motion Engine" if mcp else "参考动作 · Blender",
                    version=VERSION if mcp else "0.1.0",
                    run=dict(command=sys.executable, args=args, cwd=str(BASE), env={}),
                    registeredAt=datetime.now(timezone.utc).isoformat())
        if mcp:
            item["mcp"] = {"transport": "stdio"}
        else:
            item["protocol"] = "ruyi.motion.v1"
        yield REGISTRY / (name + ".json"), item


def register(remove=False):
    if not remove:
        selfcheck()
        REGISTRY.mkdir(exist_ok=True, parents=True)
    planned = []
    for path, item in entries():
        if path.exists():
            try:
                old = json.loads(path.read_text(encoding="utf-8-sig"))
                command = Path(old["run"]["command"])
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"Invalid existing registration: {path}") from exc
            if command != Path(sys.executable) and (remove or command.exists()):
                if item["id"] == "kimodo" and not remove:
                    raise RuntimeError(f"Existing Kimodo registration: {path}. Unregister that copy first.")
                print("Keeping existing registration", path)
                continue
        if path.exists() or not remove:
            planned.append((path, item))
    for path, item in planned:
        if remove:
            path.unlink()
            print("Removed", path)
        else:
            with tempfile.NamedTemporaryFile("w", dir=REGISTRY, delete=False, encoding="utf8", newline="\n") as f:
                json.dump(item, f, ensure_ascii=False, indent=2)
            os.replace(f.name, path)
            print("Registered", path)


if __name__ == "__main__":
    {"register": register, "unregister": lambda: register(True), "check": selfcheck}[sys.argv[1]]()
