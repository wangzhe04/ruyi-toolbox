"""Offline ASR check and registration; paths always refer to this copy."""
import hashlib
import json
import os
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
MODEL = BASE / "models/Qwen3-ASR-0.6B-hf"


def assets():
    info = json.loads((BASE / "model.json").read_text("utf8"))
    url = f"https://huggingface.co/{info['repo']}/resolve/{info['revision']}/"
    for name, (size, sha) in info["files"].items():
        if not name or Path(name).name != name or ":" in name or name in (".", ".."):
            raise ValueError("Invalid asset name")
        yield MODEL / name, url + name, size, sha


def check():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    for path, _, size, sha in assets():
        with path.open("rb") as stream:
            if path.stat().st_size != size or hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                raise ValueError("Damaged model file. Run Prepare.cmd again: " + path.name)
    import torch
    import soundfile
    import soxr
    from transformers import AutoProcessor
    from ruyi_asr_shim.qwen_backend import _load_model_class
    if torch.__version__ != "2.9.1+cu128":
        raise RuntimeError("Unexpected PyTorch build")
    _load_model_class()
    AutoProcessor.from_pretrained(str(MODEL), local_files_only=True)
    print("Qwen3-ASR-0.6B model and runtime verified (offline).")


def main(action):
    from ruyi_asr_shim import registry
    if action == "unregister":
        record = registry.registration_path()
        if record.exists() and Path(json.loads(record.read_text("utf8"))["run"]["cwd"]).resolve() != BASE:
            raise RuntimeError("Another ASR installation is registered. Skipping removal.")
        return registry.unregister()
    check()
    if action == "register":
        from ruyi_asr_shim.server import DEFAULT_PORT
        return registry.register(cwd=str(BASE), model_dir="", model_name="auto",
                                 models_root=str(MODEL.parent), port=DEFAULT_PORT)
    if action != "check":
        raise ValueError("Expected check, register or unregister")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
