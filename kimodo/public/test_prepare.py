"""Regression tests for the public release. No network or real weights needed."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(SRC / "public"))
import prepare
from stage_models import manifest, stage


class PreparationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.root = Path(tmp.name)
        self.gated = self.root / "gated"
        patchers = [patch.object(prepare, "TOOLS", self.root), patch.object(prepare, "GATED", self.gated),
                    patch("stage_models.subprocess.run", side_effect=AssertionError("network access"))]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.data = b"fixture"
        self.spec = [len(self.data), hashlib.sha256(self.data).hexdigest()]
        self.model = "nvidia/Kimodo-SMPLX-RP-v1"
        self.lock = {self.model: dict(rev="v1", restricted=True, files={"model.safetensors": self.spec})}
        Path("models.json").write_text(json.dumps(self.lock), "utf8")

    def test_optional_import(self):
        self.assertEqual(prepare.select_models(), {})
        self.gated.mkdir()
        (self.gated / "token").write_text("ignored")
        file = self.gated / "model.safetensors"
        file.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            prepare.select_models()
        file.write_bytes(self.data)
        self.assertEqual(prepare.select_models(), self.lock)
        self.assertFalse(list(Path("models").rglob("token")))
        self.gated.rename("removed")
        self.assertEqual(prepare.select_models(), self.lock)

    def test_public_model_list(self):
        with patch.object(prepare, "TOOLS", SRC):
            entries = prepare.select_models()
        self.assertEqual(sum(name.startswith("nvidia/Kimodo-") for name in entries), 8)
        self.assertNotIn(self.model, entries)
        for _, spec, where in manifest(entries):
            if spec:
                self.assertTrue(where[0].startswith("https://"))

    def test_resume_verified_download(self):
        dest = self.root / "download.bin"
        dest.with_suffix(".bin.part").write_bytes(self.data)
        stage((dest, self.spec, ("https://example.invalid", dest.name)), False)
        self.assertEqual(dest.read_bytes(), self.data)


if __name__ == "__main__":
    unittest.main()
