"""tools/plan_component_move.py：只读清单。在临时目录里造假的登记、环境和模型，绝不看真的用户主目录。"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plan_component_move as move  # noqa: E402


class PlanTest(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name)
        self.repo = self.base / "开发 目录"
        self.cwd = self.repo / "asr-shim"
        self.venv = self.cwd / ".venv-rocm"
        site = self.venv / "Lib" / "site-packages"
        site.mkdir(parents=True)
        (self.venv / "Scripts").mkdir()
        self.python = self.venv / "Scripts" / "python.exe"
        self.python.write_bytes(b"12345")
        (self.venv / "pyvenv.cfg").write_text("home = %s\nversion_info = 3.12.10\n" % self.base, encoding="utf-8")
        (site / "__editable__.ruyi_asr_shim-0.1.0.pth").write_text("x")
        for name in ("Qwen3-ASR-0.6B-hf", "Qwen3-ASR-1.7B-hf"):
            (self.cwd / "models" / name).mkdir(parents=True)
            (self.cwd / "models" / name / "config.json").write_text("{}")
        (self.cwd / "models" / "half").mkdir()
        (self.repo / ".git").mkdir()
        (self.repo / ".git" / "HEAD").write_text("ref: refs/heads/codex/test\n")
        self.records = self.base / "components"
        self.records.mkdir()
        self.write({"RUYI_ASR_MODELS_ROOT": str(self.cwd / "models")})

    def write(self, env):
        (self.records / "asr-shim.json").write_text(json.dumps({"id": "asr-shim", "version": "0.1.0", "run": {
            "command": str(self.python), "cwd": str(self.cwd), "env": env}}), encoding="utf-8")

    def snapshot(self):
        return {p.relative_to(self.base): (p.stat().st_mtime_ns, p.read_bytes()) for p in self.base.rglob("*") if p.is_file()}

    def run_main(self, *more):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = move.main(["--records", str(self.records), "--target", str(self.base / "new" / "components"), *more])
        return code, out.getvalue()

    def test_finds_everything_and_changes_nothing(self):
        before = self.snapshot()
        code, out = self.run_main("--json")
        self.assertEqual((code, self.snapshot()), (0, before))
        self.assertFalse((self.base / "new").exists())
        result = json.loads(out)
        row = result["components"][0]
        self.assertTrue(row["mustMove"])
        self.assertEqual((row["branch"], row["checkout"]), ("codex/test", str(self.repo)))
        self.assertEqual(row["runtime"]["linksBack"], ["__editable__.ruyi_asr_shim-0.1.0.pth"])
        self.assertEqual([Path(m["path"]).name for m in row["models"]], ["Qwen3-ASR-0.6B-hf", "Qwen3-ASR-1.7B-hf"])
        self.assertEqual(result["needBytes"], row["runtime"]["bytes"] + 4)
        self.assertIn("切换分支会换掉它", self.run_main()[1])

    def test_worktree_and_folder_outside_a_repository(self):
        real = self.base / "gitdir"
        real.mkdir()
        (real / "HEAD").write_text("ref: refs/heads/main\n")
        tree = self.base / "tree" / "sub"
        tree.mkdir(parents=True)
        self.assertEqual(move.checkout_of(tree), (None, ""))
        (tree.parent / ".git").write_text("gitdir: %s\n" % real, encoding="utf-8")
        self.assertEqual(move.checkout_of(tree), (tree.parent, "main"))

    def test_missing_parts_are_named(self):
        self.python.unlink()
        self.write({"RUYI_ASR_MODEL_DIR": str(self.cwd / "gone")})
        code, out = self.run_main("--no-sizes")
        self.assertEqual(code, 1)
        self.assertIn("登记的解释器不存在", out)
        self.assertIn("模型目录不存在", out)

    def test_nothing_registered(self):
        (self.records / "asr-shim.json").unlink()
        self.assertEqual(self.run_main()[0], 0)


if __name__ == "__main__":
    unittest.main()
