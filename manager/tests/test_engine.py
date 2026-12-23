"""安装、更新、回退、卸载的正常路径和拒绝路径。"""
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from .helpers import MODEL, Profile, manifest, row
from ruyi_manager import doctor
from ruyi_manager.fsops import ManagerError
from ruyi_manager.package import Package


class Lifecycle(Profile):
    REAL_START = ("test_install_update_rollback_uninstall", "test_a_version_that_does_not_start_changes_nothing", "test_mcp_component_and_its_work_folder")

    def refused(self, code, call, *args, **more):
        with self.assertRaises(ManagerError) as caught:
            call(*args, **more)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return str(caught.exception)

    def test_install_update_rollback_uninstall(self):
        self.engine.install(self.package("1.0.0"))
        r = self.record()
        self.assertEqual((r["version"], r["managedBy"], r["storesText"], r["needs"]["workbench"]), ("1.0.0", "ruyi-manager", False, "3.0.0"))
        self.assertTrue(Path(r["run"]["args"][0]).is_file())
        self.assertEqual(Path(r["run"]["env"]["FAKE_MODEL"], "model.bin").read_bytes(), MODEL)
        self.assertIsNone(self.home.previous("fake"))
        self.engine.install(self.package("1.1.0"))
        self.assertEqual((self.record()["version"], self.home.previous("fake")), ("1.1.0", "1.0.0"))
        self.engine.install(self.package("1.2.0"))
        self.assertEqual(self.home.folders("fake"), ["1.1.0", "1.2.0"], "only the current and the previous version stay")
        self.engine.rollback("fake")
        self.assertEqual((self.record()["version"], self.home.previous("fake")), ("1.1.0", "1.2.0"))
        self.assertEqual(self.engine.install(self.package("1.2.0"))["folder"], "1.2.0", "forward again without unpacking")
        self.home.work("fake").mkdir(parents=True)
        (self.home.work("fake") / "note.txt").write_text("mine")
        result = self.engine.uninstall("fake", "program")
        self.assertIsNone(self.record())
        self.assertEqual((result["workKeptBytes"], (self.home.work("fake") / "note.txt").read_text()), (4, "mine"))
        self.assertFalse(self.home.component("fake").exists() or (self.home.models / "tiny-model").exists())
        self.assertEqual(self.recycled, [])

    def test_three_kinds_of_removal(self):
        for level in ("registration", "program", "all"):
            with self.subTest(level):
                self.engine.install(self.package("1.0.0"))
                self.home.work("fake").mkdir(parents=True, exist_ok=True)
                (self.home.work("fake") / "a.txt").write_text("x")
                self.engine.uninstall("fake", level)
                self.assertIsNone(self.record())
                self.assertEqual(self.home.component("fake").exists(), level == "registration")
                self.assertEqual(self.home.work("fake").exists(), level != "all")
                if level == "registration":
                    self.assertEqual(self.home.previous("fake"), "1.0.0")
                    self.engine.rollback("fake")
                    self.assertEqual(self.record()["version"], "1.0.0", "switched off can be switched on again")
        self.assertEqual(len(self.recycled), 1)

    def test_a_failed_recycle_bin_keeps_the_work_and_is_finished_later(self):
        self.engine.install(self.package("1.0.0"))
        self.home.work("fake").mkdir(parents=True)

        def full(_folder):
            raise ManagerError("recycle_failed", "no room")
        self.engine.recycle = full
        self.refused("recycle_failed", self.engine.uninstall, "fake", "all")
        self.assertTrue(self.home.work("fake").exists())
        self.engine.recycle = self.recycle
        with self.engine.locked():
            self.engine.recover()
        self.assertEqual((len(self.recycled), self.home.component("fake").exists()), (1, False))

    def test_a_version_that_does_not_start_changes_nothing(self):
        self.engine.install(self.package("1.0.0"))
        before = self.home.record("fake").read_bytes()
        message = self.refused("doctor_failed", self.engine.install, self.package("1.1.0", broken=True))
        self.assertIn("missing part", message)
        self.assertEqual((self.home.record("fake").read_bytes(), self.home.folders("fake")), (before, ["1.0.0"]))
        self.assertEqual(list(self.home.staging.iterdir()), [])

    def test_damaged_package_model_and_archive(self):
        self.assertIn("小模型", self.refused("model_missing", self.engine.install, self.package("1.0.0", models=False)))
        self.refused("file_damaged", self.engine.install, self.package("1.0.0", files={"app/fake/数据.txt": b"other"}))
        self.refused("package_not_found", self.engine.install, self.base / "none.ruyi.zip")
        cut = self.package("1.0.0", name="cut.ruyi.zip")
        cut.write_bytes(cut.read_bytes()[:-200])
        self.refused("package_invalid", self.engine.install, cut)
        self.assertIsNone(self.record())
        self.assertEqual(self.home.folders("fake"), [])

    def test_a_flipped_bit_anywhere_never_installs_silently(self):
        good = self.package("1.0.0").read_bytes()
        broken = self.base / "bit.ruyi.zip"
        for spot in range(40, len(good), max(1, len(good) // 25)):
            data = bytearray(good)
            data[spot] ^= 0x10
            broken.write_bytes(data)
            try:
                self.engine.install(broken)
            except ManagerError:
                self.assertIsNone(self.record())
                continue
            folder = self.home.component("fake") / "1.0.0"   # the bit was in a place nobody reads, such as a time stamp
            self.assertEqual((folder / "app/fake/数据.txt").read_text(encoding="utf-8"), "v1.0.0")
            self.engine.uninstall("fake", "program")

    def test_same_version_repairs_and_an_older_one_is_refused(self):
        self.engine.install(self.package("1.1.0"))
        self.assertFalse(self.engine.install(self.package("1.1.0"))["changed"])
        (self.home.component("fake") / "1.1.0" / "app/fake/__main__.py").write_text("broken")
        self.assertFalse(doctor.report(self.home)["ok"])
        self.assertEqual(self.engine.install(self.package("1.1.0"))["folder"], "1.1.0~2")
        self.assertTrue(doctor.report(self.home)["ok"])
        self.assertEqual((self.home.folders("fake"), self.home.previous("fake")), (["1.1.0~2"], None), "the damaged copy is not offered as the previous version")
        self.refused("older_version", self.engine.install, self.package("1.0.0"))
        self.engine.install(self.package("1.0.0"), older=True)
        self.assertEqual(self.record()["version"], "1.0.0")

    def test_an_installation_from_before_the_manager(self):
        old = self.external()
        self.engine.install(self.package("1.0.0", models=False))   # the model comes from the old folder
        self.assertEqual((self.record()["version"], self.home.previous("fake")), ("1.0.0", "external"))
        self.engine.install(self.package("1.1.0", models=False))
        self.assertEqual(self.home.previous("fake"), "1.0.0")
        self.engine.rollback("fake")
        self.engine.uninstall("fake", "program")
        self.assertTrue((self.base / "旧 安装/models/tiny/model.bin").is_file(), "the old folder belongs to the user")
        self.external()
        self.engine.install(self.package("1.0.0"))
        self.engine.rollback("fake")
        self.assertEqual(self.record(), old)
        self.engine.uninstall("fake", "program")
        self.assertIsNone(self.record())

    def test_shared_models_stay_while_somebody_uses_them(self):
        self.engine.install(self.package("1.0.0"))
        self.engine.install(self.package("1.0.0", cid="other"))
        self.engine.uninstall("fake", "program")
        self.assertTrue((self.home.models / "tiny-model").is_dir())
        self.assertTrue(doctor.report(self.home, "other")["ok"])
        self.engine.uninstall("other", "program")
        self.assertFalse((self.home.models / "tiny-model").exists())

    def test_mcp_component_and_its_work_folder(self):
        self.engine.install(self.package("1.0.0", kind="mcp"))
        r = self.record()
        self.assertEqual((r["hyperlink"]["studio"], r["storesText"]), (str(self.home.work("fake")), True))
        self.assertTrue(self.home.work("fake").is_dir())
        entry = doctor.report(self.home)["components"][0]
        self.assertTrue(entry["ok"] and entry["offlineReady"])
        tools = {"fake_make": {"role": "submit"}, "fake_gone": {"role": "status"}}
        broken = manifest("1.1.0", kind="mcp")["register"]
        broken["hyperlink"]["tools"] = tools
        self.assertIn("fake_gone", self.refused("doctor_failed", self.engine.install, self.package("1.1.0", kind="mcp", register=broken)))

    def test_optional_model_and_what_depends_on_it(self):
        m = manifest("1.0.0")
        m["models"].append({"id": "extra", "name": "可选", "optional": True, "files": {"e.bin": row(MODEL)}, "urls": []})
        m["licences"].append({"part": "weights", "name": "extra", "licence": "MIT", "source": "https://example.com/e", "model": "extra"})
        m["register"]["env"]["EXTRA"] = "{model:extra}"
        m["register"]["provides"].append({"type": "asr", "model": "second", "when": "extra"})
        self.engine.install(self.package(m=m, models=["tiny-model"]))
        r = self.record()
        self.assertNotIn("EXTRA", r["run"]["env"])
        self.assertEqual([p["model"] for p in r["provides"]], ["m"])
        self.engine.install(self.package(m=m))
        r = self.record()
        self.assertEqual([p["model"] for p in r["provides"]], ["m", "second"], "the same version, now with the optional model")
        self.assertEqual((r["provides"][1], Path(r["run"]["env"]["EXTRA"]).name), ({"type": "asr", "model": "second"}, "extra"))

    def test_files_in_use_are_kept_for_later(self):
        self.engine.install(self.package("1.0.0"))
        held = self.home.component("fake") / "1.0.0" / "app/fake/数据.txt"
        if os.name != "nt":
            self.skipTest("only Windows refuses to move files that are open")
        with open(held, "rb"):
            self.refused("in_use", self.engine.uninstall, "fake", "program")
            self.assertIsNone(self.record(), "the workbench no longer starts it")
        with self.engine.locked():
            self.assertTrue(self.engine.recover())
        self.assertFalse(self.home.component("fake").exists())

    def test_only_one_manager_at_a_time(self):
        with self.engine.locked():
            r = self.run_manager("install", self.package("1.0.0"))
        self.assertEqual((r.returncode, "busy" in r.stderr), (1, True), r.stderr)

    def test_contract_disk_and_path_limits(self):
        needs = {"workbench": "9.0.0", "contract": [2, 3]}
        self.assertIn("先更新", self.refused("contract", self.engine.install, self.package("1.0.0", needs=needs)))
        with patch("ruyi_manager.engine.free_bytes", return_value=1000):
            self.refused("disk_full", self.engine.install, self.package("1.0.0"))
        if os.name == "nt":
            deep = self.package("1.0.0", extra={"app/fake/" + "n" * 200 + ".txt": b"x"})
            self.assertIn("更短的位置", self.refused("path_too_long", self.engine.install, deep))
        self.assertIsNone(self.record())

    def test_a_folder_that_only_one_app_can_see_is_refused(self):
        with patch("ruyi_manager.engine.private_copy", return_value="C:\\Packages\\x\\LocalCache\\Local"):
            self.refused("private_folder", self.engine.install, self.package("1.0.0"))
        self.assertIsNone(self.record())


class TakeOver(Profile):
    """显卡版的运行库不在包里，从用户原来的安装里沿用。"""
    REAL_START = ()

    def setUp(self):
        super().setUp()
        import base64
        import hashlib
        self.old = self.base / "旧 环境"
        self.site = self.old / ".venv" / "Lib" / "site-packages"
        (self.old / ".venv" / "Scripts").mkdir(parents=True)
        (self.old / ".venv" / "Scripts" / "python.exe").write_bytes(b"exe")
        (self.old / ".venv" / "Scripts" / "tool.exe").write_bytes(b"old path inside")
        (self.old / ".venv" / "pyvenv.cfg").write_text("home = C:\\Python312\nversion_info = 3.12.10\n")

        def dist(name, version, files, **meta):
            info = self.site / ("%s-%s.dist-info" % (name, version))
            info.mkdir(parents=True)
            (info / "METADATA").write_text("Name: %s\nVersion: %s\nLicense-Expression: MIT\n\ntext" % (name, version))
            for extra, value in meta.items():
                (info / (extra + ".json")).write_text(value)
            lines = []
            for rel, data in files.items():
                path = self.site / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                sha = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
                lines.append("%s,sha256=%s,%d" % (rel, sha, len(data)))
            lines += ["%s/METADATA,," % info.name, "%s/RECORD,," % info.name, "%s/__pycache__/x.pyc,," % name, "../../Scripts/tool.exe,sha256=x,3"]
            (info / "RECORD").write_text("\n".join(lines) + "\n", encoding="utf-8")
        dist("torch", "2.9.1+rocm7", {"torch/__init__.py": b"t", "torch/lib/深/big.dll": b"d" * 5000})
        dist("helper", "1.0", {"helper.py": b"h"})
        dist("fake", "0.0.9", {"__editable__.fake.pth": b"C:/checkout"}, direct_url='{"url": "file:///C:/checkout", "dir_info": {"editable": true}}')
        dist("pip", "25.0", {"pip/__init__.py": b"p"})
        self.records.mkdir(parents=True)
        self.home.record("fake").write_text(json.dumps({"schema": 1, "id": "fake", "version": "0.0.9", "run": {"command": str(self.old / ".venv/Scripts/python.exe"), "cwd": str(self.old), "env": {}}}))

    def pack(self, version="1.0.0", **needs):
        return self.package(version, adopt={"needs": needs or {"torch": "2.5"}})

    def lib(self, folder="1.0.0"):
        base = self.home.component("fake") / folder / "lib"
        return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())

    def test_takes_the_libraries_and_no_way_back_to_the_old_folder(self):
        self.engine.install(self.pack())
        self.assertEqual(self.lib(), ["helper-1.0.dist-info/METADATA", "helper-1.0.dist-info/RECORD", "helper.py", "torch-2.9.1+rocm7.dist-info/METADATA", "torch-2.9.1+rocm7.dist-info/RECORD",
                                      "torch/__init__.py", "torch/lib/深/big.dll"])
        self.assertTrue(os.path.samefile(self.home.component("fake") / "1.0.0/lib/helper.py", self.site / "helper.py"), "no second copy on the same disk")
        import shutil
        shutil.rmtree(self.old)
        self.assertTrue(doctor.report(self.home, deep=True)["ok"], "the old folder may go")
        self.engine.install(self.pack("1.1.0"))
        self.assertEqual(self.lib("1.1.0"), self.lib("1.0.0"), "an update takes them from the version before")
        self.engine.uninstall("fake", "program")
        self.assertFalse(self.home.component("fake").exists())

    def test_what_cannot_be_taken_over(self):
        def refused(code, path):
            before = self.home.record("fake").read_bytes()
            with self.assertRaises(ManagerError) as caught:
                self.engine.install(path)
            self.assertEqual(caught.exception.code, code, str(caught.exception))
            self.assertEqual((self.home.record("fake").read_bytes(), self.home.folders("fake")), (before, []))
        refused("runtime_incomplete", self.pack(torch="2.10"))
        refused("runtime_incomplete", self.pack(transformers="5.0"))
        (self.site / "torch/lib/深/big.dll").write_bytes(b"e" * 5000)
        refused("file_damaged", self.pack())
        (self.site / "torch/lib/深/big.dll").unlink()
        refused("runtime_incomplete", self.pack())
        (self.old / ".venv" / "pyvenv.cfg").write_text("version_info = 3.11.9\n")
        refused("runtime_mismatch", self.pack())
        self.home.record("fake").unlink()
        with self.assertRaises(ManagerError) as caught:
            self.engine.install(self.pack())
        self.assertEqual(caught.exception.code, "runtime_missing")


class Download(Profile):
    REAL_START = ()

    def serve(self, data, *, ranges=True, cut=0):
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("Range"))
                start = int(self.headers["Range"][6:-1]) if ranges and self.headers.get("Range") else 0
                self.send_response(206 if start else 200)
                body = data[start:]
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[:cut] if cut and len(seen) == 1 else body)

            def log_message(self, *a):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        m = manifest("1.0.0")
        m["models"][0]["urls"] = ["http://127.0.0.1:%d/{file}" % server.server_port]
        return seen, self.package(m=m, models=False)

    def test_only_when_asked_and_resumes(self):
        seen, path = self.serve(MODEL, cut=100)
        with self.assertRaises(ManagerError):
            self.engine.install(path)
        self.assertEqual(seen, [], "no network unless the user asked for it")
        self.engine.install(path, network=True)
        self.assertEqual(seen, [None, "bytes=100-"])
        self.assertEqual(list(self.home.downloads.iterdir()), [])

    def test_server_without_resume_and_wrong_content(self):
        seen, path = self.serve(MODEL, ranges=False, cut=50)
        self.engine.install(path, network=True)
        self.assertEqual(len(seen), 2)
        self.engine.uninstall("fake", "program")
        _seen, path = self.serve(b"x" * len(MODEL))
        with self.assertRaises(ManagerError) as caught:
            self.engine.install(path, network=True)
        self.assertEqual(caught.exception.code, "download_failed")
        self.assertIsNone(self.record())


class Commands(Profile):
    def test_command_line_and_report_without_private_paths(self):
        self.package("1.0.0")
        self.package("1.1.0")
        r = self.run_manager("install", self.base / "packages/fake-1.0.0.ruyi.zip")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_manager("update")
        self.assertIn("1.0.0 → 1.1.0", r.stdout)
        r = self.run_manager("doctor", "--json", "--deep")
        self.assertEqual(r.returncode, 0, r.stdout)
        report = json.loads(r.stdout)
        self.assertEqual((report["schema"], report["components"][0]["version"]), ("ruyi.toolbox.doctor.v1", "1.1.0"))
        self.assertNotIn(str(self.base).lower(), r.stdout.lower().replace("\\\\", "\\"))
        self.assertEqual(self.run_manager("uninstall", "fake", "--level", "all").returncode, 1, "needs --yes")
        self.assertEqual(self.run_manager("uninstall", "fake", "--level", "program").returncode, 0)
        self.assertIn("还没有装", self.run_manager("list").stdout)

    def test_menu_with_the_keyboard(self):
        self.package("1.0.0")
        keys = "1\n1\ny\n2\n4\n1\n2\ny\n0\n"
        r = subprocess.run([sys.executable, "-m", "ruyi_manager"], input=keys, env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        for text in ("假组件 1.0.0", "许可", "完成。重新打开如意后生效", "能启动", "已卸载"):
            self.assertIn(text, r.stdout)
        self.assertIsNone(self.record())


class PackageRules(Profile):
    def test_a_package_without_a_licence_or_with_bad_fields_is_refused(self):
        good = manifest()
        cases = {
            "licence_missing": [{"licences": []}, {"licences": good["licences"][:1]}, {"licences": good["licences"][1:]}, {"licences": [{**good["licences"][0], "licence": " "}, good["licences"][1]]},
                                {"licences": [{**good["licences"][0], "source": "somewhere"}, good["licences"][1]]}],
            "package_invalid": [{"cid": "../x"}, {"version": "1.0"}, {"kind": "worker"}, {"storesText": None}, {"needs": {"workbench": "3"}}, {"needs": {"workbench": "3.1.0", "contract": 1}},
                                {"hardware": {"gpu": "maybe", "memoryMiB": 1}}, {"python": "3.12"}, {"register": {"module": "a b"}}, {"models": [{**good["models"][0], "urls": ["http://example.com/{file}"]}]},
                                {"models": [{**good["models"][0], "files": {"../up": row(b"")}}]}],
            "manager_too_old": [{"brandNew": 1}],
        }
        for code, rows in cases.items():
            for change in rows:
                with self.subTest(change=change):
                    version = change.pop("version", "1.0.0")
                    with self.assertRaises(ManagerError) as caught:
                        Package(self.package(name="x.ruyi.zip", m=manifest(version, **change))).close()
                    self.assertEqual(caught.exception.code, code, str(caught.exception))

    def test_unsafe_names(self):
        for name in ("../a", "/a", "C:/a", "a\\b", "a/../b", "con", "a/NUL.txt", "a ", "a.", "a?b", "models/x/y", "ready.json", "START.PY"):
            with self.subTest(name), self.assertRaises(ManagerError):
                Package(self.package("1.0.0", name="y.ruyi.zip", extra={name: b"1"})).close()


if __name__ == "__main__":
    unittest.main()
