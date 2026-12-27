"""打包：少一项许可就不出包；同样的输入得到同样的包；做出来的管理器真的能双击启动。"""
import hashlib
import json
from pathlib import Path
import sys
import unittest
import zipfile

from .helpers import MANAGER, Profile
import build
import pack
from ruyi_manager import __version__
from ruyi_manager.fsops import ManagerError
from ruyi_manager.package import Package
from ruyi_manager.settle import LAUNCHER as KEPT_LAUNCHER

ROOT = MANAGER.parent


def wheel(folder: Path, name: str, files: dict) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    with zipfile.ZipFile(path, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Packing(Profile):
    def setUp(self):
        super().setUp()
        self.folder, self.cache, self.out = self.base / "tool", self.base / "wheels", self.base / "dist"
        (self.folder / "ruyi_tool" / "__pycache__").mkdir(parents=True)
        (self.folder / "ruyi_tool" / "__main__.py").write_text("print('hi')")
        (self.folder / "ruyi_tool" / "__pycache__" / "x.pyc").write_bytes(b"1")
        sha = wheel(self.cache, "dep-1.0-py3-none-any.whl", {"dep/__init__.py": "", "dep/native.dll": "MZ", "dep/test/t.py": "", "dep-1.0.dist-info/licenses/LICENSE": "MIT text",
                                                               "dep-1.0.data/data/Scripts/native.dll": "MZ", "dep-1.0.data/purelib/dep/extra.py": ""})
        (self.folder / "requirements-win.txt").write_text("# note\ndep==1.0 --hash=sha256:%s\n" % sha)
        self.spec = {"id": "tool", "version": "1.0.0", "kind": "mcp", "name": "工具", "nameEn": "Tool", "python": "3.12.10", "needs": {"workbench": "3.1.0", "contract": [1, 1]},
                     "hardware": {"gpu": "none", "memoryMiB": 1}, "storesText": False, "sendsOut": False, "app": ["ruyi_tool"], "drop": ["lib/dep/test/**"], "register": {"module": "ruyi_tool", "mcp": {"transport": "stdio"}},
                     "licences": [{"part": "code", "name": "tool", "licence": "Apache-2.0", "source": "https://example.com", "text": "LICENSE", "files": ["start.py", "app/**"]},
                                  {"part": "library", "name": "dep", "licence": "MIT", "source": "https://example.com", "text": "lib/dep-1.0.dist-info/licenses/LICENSE", "files": ["lib/dep/**", "lib/dep-1.0.dist-info/**"]},
                                  {"part": "embedded", "name": "native", "licence": "Zlib", "source": "https://example.com", "text": "LICENSE", "files": ["lib/dep/native*.dll"]}]}

    def build(self, **change):
        (self.folder / "package.json").write_text(json.dumps({**self.spec, **change}), encoding="utf-8")
        return pack.build(self.folder, self.cache, self.out)

    def refused(self, code, **change):
        with self.assertRaises(ManagerError) as caught:
            self.build(**change)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        self.assertEqual(list(self.out.glob("*.zip")) if self.out.exists() else [], [])
        return str(caught.exception)

    def test_a_new_package_says_whether_anything_leaves_the_computer(self):
        for said in (None, "no", 0):
            with self.subTest(said):
                self.assertIn("sendsOut", self.refused("package_invalid", sendsOut=said))
        del self.spec["sendsOut"]   # 只有打包时查这一种：没有这一项的旧包还要装得上
        self.assertIn("sendsOut", self.refused("package_invalid"))
        with Package(self.build(sendsOut=True)) as p:
            self.assertIs(p.manifest["sendsOut"], True)

    def test_content_and_same_bytes_every_time(self):
        first = self.build()
        data = first.read_bytes()
        self.assertEqual(self.build().read_bytes(), data)
        with Package(first) as p:
            self.assertEqual(sorted(p.files), ["app/ruyi_tool/__main__.py", "lib/dep-1.0.dist-info/licenses/LICENSE", "lib/dep/__init__.py", "lib/dep/extra.py", "lib/dep/native.dll",
                                               "licences/dep.txt", "licences/native.txt", "licences/tool.txt", "start.py"])
            self.assertEqual(p.manifest["licences"][1]["text"], "licences/dep.txt")
            self.assertNotIn("drop", p.manifest)

    def test_every_gap_in_the_licences_stops_it(self):
        code, dep, native = self.spec["licences"]
        self.assertIn("native.dll", self.refused("licence_missing", licences=[code, dep]))
        self.assertIn("native.dll", self.refused("licence_missing", licences=[code, dep, {**native, "files": ["lib/**/*.dll"]}]))
        self.assertIn("native.dll", self.refused("licence_missing", licences=[code, dep, {**native, "files": ["lib/dep/*.d*"]}]))
        self.assertIn("lib/dep/__init__.py", self.refused("licence_missing", licences=[code, {**dep, "files": ["lib/dep-1.0.dist-info/**"]}, native]))
        self.refused("licence_missing", licences=[code, {k: v for k, v in dep.items() if k != "text"}, native])
        self.refused("licence_missing", licences=[code, {**dep, "text": "lib/dep/none"}, native])
        self.refused("licence_missing", licences=[code, dep, {**native, "files": ["lib/dep/native.dll", "lib/gone.dll"]}])
        for bad in ("GPL-3.0", "AGPL-3.0", "GNU General Public License v3", "GNU Affero General Public License", "Proprietary", "CC-BY-NC-4.0", "unknown", "", "GPL-2.0 WITH GCC-exception-3.1"):
            with self.subTest(bad):
                self.refused("licence_refused", licences=[code, {**dep, "licence": bad}, native])
        for fine in ("LGPL-2.1-or-later", "GNU Lesser General Public License v2.1", "BSD-3-Clause AND GPL-3.0-or-later WITH GCC-exception-3.1", "MPL-2.0"):
            with self.subTest(fine):
                self.build(licences=[code, {**dep, "licence": fine}, native]).unlink()

    def test_a_wheel_with_another_hash_is_refused(self):
        (self.folder / "requirements-win.txt").write_text("dep==1.0\n")
        self.assertIn("--hash", self.refused("package_invalid"))

    def test_the_real_components_have_complete_descriptions(self):
        """仓库里的每份 package.json：许可、模型、登记都合格（不下载依赖）。"""
        names = sorted(p.parent.name for p in ROOT.glob("*/package.json"))
        self.assertIn("asr-stream", names)
        for name in names:
            with self.subTest(name):
                spec = json.loads((ROOT / name / "package.json").read_text(encoding="utf-8"))
                m = {"schema": pack.SCHEMA, **{k: v for k, v in spec.items() if k not in pack.OWN_SPEC}, "sizeMiB": {"program": 1, "models": 1}}
                pack.check_manifest(m)
                self.assertIsInstance(spec["sendsOut"], bool)
                text = (ROOT / name / spec["app"][0] / "__init__.py").read_text(encoding="utf-8")
                self.assertIn('__version__ = "%s"' % spec["version"], text)
                for row in spec["licences"]:
                    if row.get("text", "").startswith("lib/") or row["part"] == "weights":
                        continue
                    self.assertTrue((ROOT / row["text"]).is_file(), row["text"])


@unittest.skipUnless(sys.platform == "win32", "the archive is for Windows")
class Launcher(Profile):
    """「组件管理器.cmd」这几行字。管理器本身用一条会说话、会带着退出码结束的命令冒充。"""

    def launchers(self, code):
        for name, text in (("the archive", build.LAUNCHER), ("the copy that stays", KEPT_LAUNCHER % (__version__, __version__))):
            lines = text.split("\r\n")
            self.assertIn("start.py", lines[1])
            lines[1] = '@cmd /d /c "echo {"ok": 1}& exit %d"' % code
            path = self.base / "launcher.cmd"
            path.write_bytes("\r\n".join(lines).encode("ascii"))
            with self.subTest(launcher=name, code=code):
                yield str(path)

    def test_a_program_gets_only_the_output_and_the_exit_code(self):
        """别的程序读 doctor --json：标准输出里只有 JSON，退出码传得出来，也不会停在「请按任意键继续」。

        不用 call 启动：直接写路径才是平常的办法，那时退出码最容易丢。标准输入是一根一直开着的管道，和 Node 的缺省一样。"""
        import subprocess
        for code in (0, 2):
            for path in self.launchers(code):
                for how in (["cmd", "/d", "/c", path, "doctor", "--json"], ["powershell", "-NoProfile", "-Command", "& '%s' doctor --json; exit $LASTEXITCODE" % path]):
                    child = subprocess.Popen(how, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    try:
                        child.wait(30)
                    except subprocess.TimeoutExpired:
                        subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True)
                        self.fail("it waits for a key: %s" % how[0])
                    finally:
                        child.stdin.close()
                    self.assertEqual((child.stdout.read().strip(), child.stderr.read().strip(), child.returncode), (b'{"ok": 1}', b"", code), how[0])
                    child.stdout.close()
                    child.stderr.close()

    def test_the_window_of_a_double_click_stays_open_after_a_problem(self):
        import subprocess
        for code in (0, 1):
            for path in self.launchers(code):
                r = subprocess.run(["cmd", "/d", "/c", path], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                self.assertEqual((r.stdout.strip(), bool(r.stderr.strip()), r.returncode), (b'{"ok": 1}', code != 0, code))


@unittest.skipUnless(sys.platform == "win32", "the archive is for Windows")
class Settling(Profile):
    def test_manager_keeps_a_copy_of_itself_that_starts(self):
        """压缩包解出来的文件夹删掉以后，安装位置里的那一份还能用。这里拿测试用的 Python 冒充自带的那份。"""
        import subprocess
        program = self.base / "解压" / "program"
        (program / "app" / "ruyi_manager").mkdir(parents=True)
        for path in (MANAGER / "ruyi_manager").glob("*.py"):
            (program / "app" / "ruyi_manager" / path.name).write_bytes(path.read_bytes())
        (program / "start.py").write_text(pack.START % "ruyi_manager", encoding="utf-8")
        source = self.base / "bundled"
        source.mkdir()
        (source / "python.exe").write_bytes(b"exe")
        (source / "python.json").write_text(json.dumps({"version": "3.12.10", "files": {"python.exe": [3, hashlib.sha256(b"exe").hexdigest()]}}))
        env = {**self.env, "RUYI_MANAGER_PYTHON_SOURCE": str(source)}
        r = subprocess.run([sys.executable, str(program / "start.py")], input="0\n", env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        kept = self.root / "manager" / __version__ / "start.py"
        launcher = (self.root / "组件管理器.cmd").read_bytes()
        self.assertIn(('"%~dp0manager\\{0}\\python\\python.exe" "%~dp0manager\\{0}\\start.py" %*'.format(__version__)).encode(), launcher)
        r = subprocess.run([sys.executable, str(kept), "list"], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertIn("还没有装", r.stdout, r.stderr)


if __name__ == "__main__":
    unittest.main()
