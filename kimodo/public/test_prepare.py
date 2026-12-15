"""Regression tests for the public release. No network or real weights needed."""
import hashlib
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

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
                    patch("huggingface_hub.get_token", return_value=None),
                    patch("huggingface_hub.hf_hub_download", side_effect=AssertionError("network access")),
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

    def test_server_declines_resume(self):
        dest = self.root / "download.bin"
        part = self.root / "download.bin.part"
        for status, body in [(33, b"200"), (22, b"416")]:
            part.write_bytes(self.data[:3])

            def transfer(command, **kwargs):
                if "-C" in command:
                    return subprocess.CompletedProcess(command, status, stdout=body)
                self.assertFalse(part.exists())
                part.write_bytes(self.data)
                return subprocess.CompletedProcess(command, 0)

            with patch("stage_models.subprocess.run", side_effect=transfer) as run:
                stage((dest, self.spec, ("https://example.invalid", dest.name)), False)
                self.assertEqual(run.call_count, 2)
            self.assertEqual(dest.read_bytes(), self.data)
            dest.unlink()

    def test_signed_in_and_reuse(self):
        def download(**kwargs):
            self.assertIs(kwargs["token"], True)
            self.assertEqual(kwargs["endpoint"], "https://huggingface.co")
            self.assertEqual(kwargs["revision"], "v1")
            self.assertEqual(kwargs["repo_id"], self.model)
            dest = kwargs["local_dir"]
            dest.mkdir(parents=True)
            (dest / kwargs["filename"]).write_bytes(self.data)
            (dest / "token").write_text("never copy")

        with patch("huggingface_hub.get_token", return_value="fake"), \
                patch("huggingface_hub.hf_hub_download", side_effect=download) as hub:
            self.assertEqual(prepare.select_models(), self.lock)
            self.assertEqual(prepare.select_models(), self.lock)
            hub.assert_called_once()
        self.assertFalse(list(Path("models").rglob("token")))

    def test_denied_and_transient_errors(self):
        from huggingface_hub.errors import GatedRepoError
        denied = httpx.Response(403, request=httpx.Request("GET", "https://huggingface.co"))
        with patch("huggingface_hub.get_token", return_value="fake"), \
                patch("huggingface_hub.hf_hub_download", side_effect=GatedRepoError("denied", response=denied)) as hub:
            self.assertEqual(prepare.select_models(), {})
            hub.side_effect = TimeoutError("sensitive URL")
            with self.assertRaises(RuntimeError) as error:
                prepare.select_models()
            self.assertNotIn("sensitive", str(error.exception))

    def test_signed_redirect_and_resume(self):
        url = "https://huggingface.co/example"

        def handler(req):
            if str(req.url) == url:
                self.assertEqual(req.headers["Authorization"], "Bearer fake")
                return httpx.Response(302, headers={"Location": "https://cdn.example/download"})
            self.assertNotIn("Authorization", req.headers)
            self.assertEqual(req.headers["Range"], "bytes=0-6")
            return httpx.Response(206, headers={"Content-Range": "bytes 0-6/7"}, content=self.data)

        dest = self.root / "weight.safetensors"
        with patch("httpx.Client", return_value=httpx.Client(transport=httpx.MockTransport(handler))):
            prepare.fetch_weight(url, "fake", dest, *self.spec)
        self.assertEqual(dest.read_bytes(), self.data)
        (self.root / self.spec[1] / "0.part").write_bytes(self.data)
        with patch("httpx.Client") as client:
            prepare.fetch_weight(url, "fake", dest, *self.spec)
            client.return_value.__enter__.return_value.stream.assert_not_called()
        self.assertEqual(dest.read_bytes(), self.data)
        with self.assertRaises(ValueError):
            prepare.fetch_weight("https://example.invalid", "fake", dest, *self.spec)

    def test_denied_weight_or_missing_ranges(self):
        for status, error in [(403, prepare.HubAccessDenied), (200, prepare.RangeUnsupported)]:
            transport = httpx.MockTransport(lambda req: httpx.Response(status))
            with patch("httpx.Client", return_value=httpx.Client(transport=transport)):
                with self.assertRaises(error):
                    prepare.fetch_weight("https://huggingface.co/example", "fake", self.root / "file", *self.spec)


if __name__ == "__main__":
    unittest.main()
