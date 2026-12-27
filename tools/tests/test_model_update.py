import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("model_update", ROOT / "tools/model_update.py")
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)
sys.path.insert(0, str(ROOT / "asr-shim"))


class ModelUpdateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.install = self.base / "原安装"
        self.install.mkdir()
        shutil.copytree(ROOT / "asr-shim/ruyi_asr_shim", self.install / "ruyi_asr_shim", ignore=shutil.ignore_patterns("__pycache__"))
        # The self check really imports these with the registered Python, from the install folder.
        for name in ("torch", "transformers"):
            (self.install / (name + ".py")).write_text("")
        self.models = self.base / "独立模型目录"
        old = self.models / "Qwen3-ASR-0.6B-hf"
        old.mkdir(parents=True)
        for name in ("config.json", "tokenizer.json", "tokenizer_config.json", "processor_config.json"):
            (old / name).write_text("{}")
        (old / "model.safetensors").write_bytes(b"old")
        self.record_path = self.base / "登记/components/asr-shim.json"
        self.record_path.parent.mkdir(parents=True)
        self.record = {
            "id": "asr-shim", "schema": 1,
            "run": {"command": sys.executable, "cwd": str(self.install),
                    "args": ["-m", "ruyi_asr_shim"], "env": {"RUYI_ASR_MODELS_ROOT": str(self.models), "RUYI_ASR_MODEL": "auto", "CUSTOM": "keep"}},
            "service": {"port": 9876},
            "provides": [{"type": "asr", "model": "qwen3-asr-auto", "basePath": "/v1"}],
        }
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")
        self.bundle = self.base / "补充包"
        self.model_name = "Qwen3-ASR-1.7B-hf"
        source = self.bundle / "asr-shim/models" / self.model_name
        source.mkdir(parents=True)
        for name in ("config.json", "tokenizer.json", "tokenizer_config.json", "processor_config.json"):
            (source / name).write_text("{}")
        (source / "model.safetensors").write_bytes(b"new")
        self.source = source
        self.manifest = {"mode": "model-update", "components": [{"id": "asr-shim", "modelFiles": {
            self.model_name: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
        }}]}
        (self.bundle / "bundle-manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def test_registration_inside_moved_toolbox(self):
        box = self.base / "box"
        box.mkdir()
        self.install = self.install.rename(box / self.install.name)
        self.record["run"]["cwd"] = str(self.install)
        self.record_path = box / "registry/components/asr-shim.json"
        self.record_path.parent.mkdir(parents=True)
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")

        def redirect(link, target):
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
                self.addCleanup(os.rmdir, link)
            else:
                link.symlink_to(target, target_is_directory=True)
                self.addCleanup(link.unlink)

        old = self.base / "old"
        redirect(old, box)
        redirect(box / "nested", self.record_path.parent)
        with patch("ruyi_asr_shim.registry.self_check") as check:
            with self.assertRaises(ValueError):
                update.apply(self.bundle, old / "nested/asr-shim.json")
            check.assert_not_called()
            update.apply(self.bundle, old / "registry/components/asr-shim.json")
        saved = json.loads(self.record_path.read_bytes())
        self.assertEqual(len(saved["provides"][0]["models"]), 3)

    def redirect(self, link, target):
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
            self.addCleanup(os.rmdir, link)
        else:
            link.symlink_to(target, target_is_directory=True)
            self.addCleanup(link.unlink)

    def test_manager_installed_shim_inside_moved_toolbox(self):
        box = self.base / "RuyiToolbox"
        version = box / "components/asr-shim/0.2.0"
        version.mkdir(parents=True)
        shutil.copytree(ROOT / "asr-shim/ruyi_asr_shim", version / "ruyi_asr_shim", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("torch", "transformers"):
            (version / (name + ".py")).write_text("")
        shutil.copytree(self.models, version / "models")
        self.record["run"]["cwd"] = str(version)
        self.record["run"]["env"]["RUYI_ASR_MODELS_ROOT"] = str(version / "models")
        self.record_path = box / "registry/components/asr-shim.json"
        self.record_path.parent.mkdir(parents=True)
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")
        old = self.base / "old"
        self.redirect(old, box)
        with patch("ruyi_asr_shim.registry.self_check"):
            update.apply(self.bundle, old / "registry/components/asr-shim.json")
        saved = json.loads(self.record_path.read_bytes())
        self.assertEqual(len(saved["provides"][0]["models"]), 3)
        self.assertTrue((version / "models" / self.model_name / "model.safetensors").is_file())

    def test_registration_in_a_moved_folder(self):
        store = self.base / "outside"
        (store / "components").mkdir(parents=True)
        home = self.base / "user" / ".ruyi-toolbox"
        home.parent.mkdir(parents=True)
        self.record_path = store / "components/asr-shim.json"
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")
        self.redirect(home, store)
        update.apply(self.bundle, home / "components/asr-shim.json")
        saved = json.loads(self.record_path.read_bytes())
        self.assertEqual(len(saved["provides"][0]["models"]), 3)
        self.assertTrue((self.models / self.model_name / "model.safetensors").is_file())

    def test_update_and_repeat_preserve_old_install_and_settings(self):
        update.apply(self.bundle, self.record_path)
        update.apply(self.bundle, self.record_path)
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["run"], self.record["run"])
        self.assertEqual(record["service"], {"port": 9876})
        self.assertEqual([m["id"] for m in record["provides"][0]["models"]],
                         ["qwen3-asr-auto", "qwen3-asr-0.6b", "qwen3-asr-1.7b"])
        self.assertEqual((self.models / "Qwen3-ASR-0.6B-hf/model.safetensors").read_bytes(), b"old")

    def test_corrupt_bundle_does_not_change_registration(self):
        before = self.record_path.read_bytes()
        (self.source / "model.safetensors").write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "校验失败"):
            update.apply(self.bundle, self.record_path)
        self.assertEqual(self.record_path.read_bytes(), before)
        self.assertFalse((self.models / self.model_name).exists())

    def test_old_single_model_registration_is_upgraded(self):
        env = self.record["run"]["env"]
        env.pop("RUYI_ASR_MODELS_ROOT")
        env["RUYI_ASR_MODEL_DIR"] = str(self.models / "Qwen3-ASR-0.6B-hf")
        env["RUYI_ASR_MODEL"] = "qwen3-asr-0.6b"
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")
        update.apply(self.bundle, self.record_path)
        saved = json.loads(self.record_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["run"]["env"]["RUYI_ASR_MODEL"], "auto")
        self.assertNotIn("RUYI_ASR_MODEL_DIR", saved["run"]["env"])
        self.assertEqual(len(saved["provides"][0]["models"]), 3)

    def test_missing_old_models_does_not_create_new_install(self):
        shutil.rmtree(self.models)
        with self.assertRaisesRegex(ValueError, "原安装自检失败"):
            update.apply(self.bundle, self.record_path)
        self.assertFalse(self.models.exists())

    def test_broken_old_environment_is_reported_before_anything_is_copied(self):
        (self.install / "torch.py").write_text("raise ImportError('broken torch')")
        before = self.record_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "broken torch"):
            update.apply(self.bundle, self.record_path)
        self.assertEqual(self.record_path.read_bytes(), before)
        self.assertFalse((self.models / self.model_name).exists())

    def test_failed_copy_does_not_leave_partial_model(self):
        with patch.object(update.shutil, "copytree", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                update.apply(self.bundle, self.record_path)
        self.assertFalse((self.models / self.model_name).exists())
        self.assertFalse(list(self.models.glob(".ruyi-model-*")))

    def test_conflicting_existing_model_is_not_overwritten(self):
        dest = self.models / self.model_name
        shutil.copytree(self.source, dest)
        (dest / "model.safetensors").write_bytes(b"different")
        with self.assertRaises(ValueError):
            update.apply(self.bundle, self.record_path)
        self.assertEqual((dest / "model.safetensors").read_bytes(), b"different")

    def test_registration_changed_while_copying(self):
        from types import SimpleNamespace
        replacement = json.dumps({**self.record, "service": {"port": 8765}}).encode()
        def check(*_):
            if (self.models / self.model_name).exists():
                self.record_path.write_bytes(replacement)
            return SimpleNamespace(ok=True)
        with patch("ruyi_asr_shim.registry.self_check", side_effect=check):
            with self.assertRaisesRegex(ValueError, "Registration changed"):
                update.apply(self.bundle, self.record_path)
        self.assertEqual(self.record_path.read_bytes(), replacement)
        self.assertTrue((self.models / self.model_name / "model.safetensors").exists())

    def test_registration_failure_rolls_back_new_model(self):
        before = self.record_path.read_bytes()
        with patch("ruyi_asr_shim.registry.write_record", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                update.apply(self.bundle, self.record_path)
        self.assertFalse((self.models / self.model_name).exists())
        self.assertEqual(self.record_path.read_bytes(), before)

    @unittest.skipUnless(shutil.which("powershell"), "Windows PowerShell required")
    def test_pack_extract_and_run_with_registered_python(self):
        repo = self.base / "repo"
        component = repo / "asr-shim"
        shutil.copytree(self.bundle / "asr-shim/models", component / "models")
        (component / "scripts").mkdir()
        (component / "scripts/install.ps1").write_text("throw 'must not install'")
        (component / "ruyi_asr_shim").mkdir()
        (component / "ruyi_asr_shim/__main__.py").write_text("")
        (component / "pyproject.toml").write_text('[project]\ndependencies = []\n')
        out = self.base / "out"
        result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(ROOT / "tools/package-bundle.ps1"), "-Root", str(repo), "-Components", "asr-shim",
            "-Models", "asr-shim=qwen3-asr-1.7b", "-ModelUpdate", "-OutputDir", str(out), "-ZipName", "update"], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        extracted = self.base / "解压"
        with zipfile.ZipFile(out / "update.zip") as archive:
            self.assertNotIn("asr-shim/scripts/install.ps1", archive.namelist())
            archive.extractall(extracted)
        env = dict(os.environ, RUYI_TOOLBOX_COMPONENTS_DIR=str(self.record_path.parent))
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(extracted / "setup.ps1")]
        for settings in (env, dict(env, RUYI_TOOLBOX_HOME=str(self.record_path.parent.parent), RUYI_TOOLBOX_COMPONENTS_DIR="")):
            result = subprocess.run(command, env=settings, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.models / self.model_name / "model.safetensors").exists())
        self.record_path.unlink()
        result = subprocess.run(command, env=env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((extracted / "asr-shim/.venv").exists())


if __name__ == "__main__":
    unittest.main()
