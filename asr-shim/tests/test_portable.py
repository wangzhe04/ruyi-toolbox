"""Verify public lock files and reject damaged downloads before any model import."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"


def module(name):
    spec = importlib.util.spec_from_file_location(name, PUBLIC / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PortableASR(unittest.TestCase):
    def test_bundle_includes_complete_runtime_sources_only(self):
        names = module("build").SOURCES
        self.assertEqual(set(names), {p.stem for p in (ROOT / "ruyi_asr_shim").glob("*.py")})
        for line in (PUBLIC / "requirements-win.txt").read_text("ascii").splitlines():
            self.assertRegex(line, r"^[\w-]+==[\d.]+( --hash=sha256:[a-f0-9]{64})+$")

    def test_pinned_public_revision_and_weight(self):
        mod = module("install")
        for path, url, size, sha in mod.assets():
            self.assertRegex(url, r"^https://huggingface.co/Qwen/Qwen3-ASR-0\.6B-hf/resolve/[a-f0-9]{40}/")
            self.assertEqual(path.parent, mod.MODEL)
            self.assertGreater(size, 0)
            self.assertRegex(sha, r"^[a-f0-9]{64}$")
        self.assertIn("model.safetensors", [p.name for p, *_ in mod.assets()])

    def test_reject_corrupt_artifact_before_registration(self):
        mod = module("install")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(mod.os.environ), patch.object(mod, "BASE", Path(tmp)):
            path = Path(tmp) / "model.safetensors"
            path.write_bytes(b"edited")
            with patch.object(mod, "assets", return_value=[(path, "", 6, "f"*64)]):
                with self.assertRaisesRegex(ValueError, "Damaged"):
                    mod.check()
            invalid = {"repo": "model", "revision": "1", "files": {"../outside": [1, "0"*64]}}
            (Path(tmp) / "model.json").write_text(json.dumps(invalid), "utf8")
            with self.assertRaisesRegex(ValueError, "Invalid"):
                list(mod.assets())
