"""安装、更新、回退、卸载的正常路径和拒绝路径。"""
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import unittest
import zipfile
from unittest.mock import patch

from .helpers import MODEL, Profile, manifest, row
from ruyi_manager import doctor, store
from ruyi_manager.engine import Engine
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
        self.assertFalse(self.home.component("fake").exists())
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

    def test_work_that_cannot_be_recycled_stays_for_good(self):
        self.engine.install(self.package("1.0.0"))
        self.home.work("fake").mkdir(parents=True)
        (self.home.work("fake") / "empty.txt").write_text("")   # 空文件也是用户的文件

        def full(_folder):
            raise ManagerError("recycle_failed", "no room")
        self.engine.recycle = full
        result = self.engine.uninstall("fake", "all")
        self.assertEqual((result["workProblem"], result["work"], self.home.component("fake").exists()), ("no room", str(self.home.work("fake")), False))
        self.engine.recycle = self.recycle
        (self.home.work("fake") / "later.txt").write_text("new")
        with self.engine.locked():
            self.engine.recover()
        self.engine.install(self.package("1.0.0"))
        self.assertEqual((self.recycled, len(list(self.home.work("fake").iterdir()))), ([], 2), "a wish that could not be met is not carried out later")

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
        self.assertEqual((self.record()["version"], self.home.ways_back("fake")), ("1.0.0", ["external"]))
        self.engine.install(self.package("1.1.0", models=False))
        self.assertEqual(self.home.ways_back("fake"), ["1.0.0", "external"], "the old installation stays reachable after an update")
        self.engine.rollback("fake", "external")
        self.assertEqual(self.record(), old)
        self.assertEqual(self.home.ways_back("fake"), ["1.1.0"])
        with self.engine.locked():
            self.engine.recover()
        self.assertEqual(self.home.folders("fake"), ["1.0.0", "1.1.0"], "nothing is thrown away while the old one is in use")
        self.engine.rollback("fake")
        self.assertEqual(self.record()["version"], "1.1.0")
        result = self.engine.uninstall("fake", "program")
        self.assertEqual(result["old"], str(self.base / "旧 安装"))
        self.assertTrue((self.base / "旧 安装/models/tiny/model.bin").is_file(), "the old folder belongs to the user")
        self.assertEqual(self.engine.list()[0]["back"], ["external"], "and can still be switched on")
        self.engine.install(self.package("1.1.0", models=False))   # 模型仍然从旧文件夹里找到
        self.engine.uninstall("fake", "program")
        self.engine.rollback("fake", "external")
        self.assertEqual(self.record(), old)
        self.engine.uninstall("fake", "program")
        self.assertIsNone(self.record())
        self.assertTrue((self.base / "旧 安装/models/tiny/model.bin").is_file())

    def open_again(self):
        """用户再打开一次管理器：先收拾，再看还能不能回退。回 (正在用的, 能换回去的, 文件夹)。"""
        with self.engine.locked():
            self.assertEqual(self.engine.recover(), [])
        return self.home.current("fake")[1], self.home.previous("fake"), self.home.folders("fake")

    def test_off_and_on_again_keeps_the_version_before(self):
        old = self.external()
        for version in ("1.0.0", "1.1.0"):
            self.engine.install(self.package(version))
        both = ["1.0.0", "1.1.0"]
        for _twice in range(2):
            self.engine.uninstall("fake", "registration")
            self.assertEqual(self.open_again(), (None, "1.1.0", both), "the version that was in use comes back first")
            self.engine.rollback("fake")
            self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))
            self.engine.rollback("fake", "external")
            self.assertEqual((self.record(), self.open_again()[1:]), (old, ("1.1.0", both)))
            self.engine.rollback("fake")
            self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))
        self.engine.rollback("fake", "external")
        self.engine.uninstall("fake", "registration")   # 换回旧安装以后又停用
        self.assertEqual(self.open_again(), (None, "1.1.0", both))
        self.engine.rollback("fake")
        self.engine.rollback("fake")
        self.assertEqual(self.open_again(), ("1.0.0", "1.1.0", both), "and the way back still works")

    def test_a_new_version_after_switching_off(self):
        for version in ("1.0.0", "1.1.0"):
            self.engine.install(self.package(version))
        self.engine.uninstall("fake", "registration")
        self.engine.install(self.package("1.2.0"))
        self.assertEqual(self.open_again(), ("1.2.0", "1.1.0", ["1.1.0", "1.2.0"]), "the version that was in use last is the one before")
        self.engine.uninstall("fake", "registration")
        self.engine.install(self.package("1.1.0"), older=True)
        self.assertEqual(self.open_again(), ("1.1.0", "1.2.0", ["1.1.0", "1.2.0"]))

    def test_notes_of_a_switch_off_that_do_not_help(self):
        """刚要停用就断了电、接着又重装；记录坏了；记录里写的就是停用的那一版。都不能把上一版弄丢。"""
        both = ["1.0.0", "1.1.0"]
        for version in both:
            self.engine.install(self.package(version))
        state = self.home.component("fake") / "state.json"

        def stop(name):
            if name == "before:unregister":
                raise KeyboardInterrupt
        with patch("ruyi_manager.home.step", stop), self.assertRaises(KeyboardInterrupt):
            self.engine.uninstall("fake", "registration")
        self.assertEqual(self.home.current("fake"), ("managed", "1.1.0"))
        self.engine.install(self.package("1.1.0"))
        self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))
        for data in (b"{", b'{"schema": 1, "previous": "1.1.0"}'):
            self.engine.uninstall("fake", "registration")
            state.write_bytes(data)
            self.engine.rollback("fake")
            self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))

    def test_notes_that_name_the_version_in_use(self):
        """更早的管理器会把正在用的这一版写成上一版，切换到一半断电留下的也一样。"""
        both = ["1.0.0", "1.1.0"]
        for version in both:
            self.engine.install(self.package(version))
        state = self.home.component("fake") / "state.json"
        state.write_text('{"schema": 1, "previous": "1.1.0"}')
        self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))
        state.write_text('{"schema": 1, "previous": "1.1.0", "next": {"to": "1.1.0", "previous": "1.1.0"}}')
        with self.engine.locked():
            self.engine.recover()
        self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))
        self.engine.rollback("fake")
        self.assertEqual(self.open_again(), ("1.0.0", "1.1.0", both))

    def test_a_package_from_before_the_statement(self):
        """0.1.0 时期的包没有 sendsOut：照样能装，不替它说；更新以后再回到它，也不出错。"""
        old = manifest("1.0.0")
        del old["sendsOut"]
        self.engine.install(self.package("1.0.0", m=old))
        self.assertNotIn("sendsOut", self.record())
        self.engine.install(self.package("1.1.0"))
        self.assertIs(self.record()["sendsOut"], False)
        self.engine.rollback("fake")
        self.assertEqual((self.record()["version"], "sendsOut" in self.record()), ("1.0.0", False))
        self.assertTrue(doctor.report(self.home)["ok"])

    def test_a_damaged_version_that_is_switched_off_is_not_the_way_back(self):
        for version in ("1.0.0", "1.1.0"):
            self.engine.install(self.package(version))
        self.engine.uninstall("fake", "registration")
        (self.home.component("fake") / "1.1.0/app/fake/数据.txt").unlink()
        self.engine.install(self.package("1.2.0"))
        self.assertEqual(self.open_again(), ("1.2.0", "1.0.0", ["1.0.0", "1.2.0"]))
        self.engine.rollback("fake")

    def test_damaged_notes_while_the_old_installation_comes_and_goes(self):
        old, both = self.external(), ["1.0.0", "1.1.0"]
        for version in both:
            self.engine.install(self.package(version))
        state = self.home.component("fake") / "state.json"
        self.engine.uninstall("fake", "registration")
        state.write_bytes(b"{")
        self.engine.rollback("fake", "external")
        self.assertEqual((self.record(), self.home.ways_back("fake")), (old, ["1.1.0"]))
        state.write_bytes(b"{")
        self.engine.uninstall("fake", "registration")
        self.assertEqual(self.home.ways_back("fake"), ["1.1.0", "external"])
        state.write_bytes(b"{")
        self.engine.uninstall("fake", "registration")   # 已经停用了，又停用一次
        self.assertEqual(self.home.ways_back("fake"), ["1.1.0", "external"])
        self.engine.rollback("fake")
        self.assertEqual(self.open_again(), ("1.1.0", "1.0.0", both))

    def test_the_newest_is_found_by_number(self):
        for name in ("1.9.0", "1.10.0", "1.10.0~2", "1.10.0~10"):
            (self.home.component("fake") / name).mkdir(parents=True)
            (self.home.component("fake") / name / "ready.json").write_text("{}")
        (self.home.component("fake") / "2.0.0").mkdir()   # 没装完
        self.assertEqual(self.home.spare("fake", "1.10.0~10"), ["1.10.0~2", "1.10.0", "1.9.0"])
        self.assertEqual(self.home.spare("fake", None, {"1.10.0~10", "1.10.0"}), ["1.10.0~2", "1.9.0"])

    def test_the_same_model_is_stored_once_and_belongs_to_everybody(self):
        self.engine.install(self.package("1.0.0"))
        self.engine.install(self.package("1.0.0", cid="other", models=False))
        mine, theirs = (self.home.component(c) / "1.0.0/models/tiny-model/model.bin" for c in ("fake", "other"))
        self.assertTrue(os.path.samefile(mine, theirs), "one content on the disk")
        self.engine.uninstall("fake", "program")
        self.assertEqual(theirs.read_bytes(), MODEL)
        self.assertTrue(doctor.report(self.home, "other", deep=True)["ok"])

    def test_a_new_model_under_the_same_name_does_not_touch_the_version_in_use(self):
        self.engine.install(self.package("1.0.0"))
        self.engine.install(self.package("1.0.0", cid="other"))
        for other in (MODEL[::-1], MODEL + b"more"):   # 同样大小；不同大小
            m = manifest("1.1.0")
            m["models"][0]["files"]["model.bin"] = row(other)
            path = self.package(m=m, models=False)
            import zipfile
            with zipfile.ZipFile(path, "a") as z:
                z.writestr("models/tiny-model/model.bin", other)
            with patch.object(doctor, "start_service", lambda *_a: doctor.row("start", "failed", "exited", "no")):
                self.refused("doctor_failed", self.engine.install, path)
            self.assertEqual(self.record()["version"], "1.0.0")
            self.assertTrue(doctor.report(self.home, deep=True)["ok"], "both components still have their own model")
            self.engine.install(path)
            self.assertEqual((self.home.component("fake") / self.home.current("fake")[1] / "models/tiny-model/model.bin").read_bytes(), other, "never the old model for the new version")
            self.assertTrue(doctor.report(self.home, deep=True)["ok"])
            self.engine.rollback("fake")
            self.assertTrue(doctor.report(self.home, deep=True)["ok"])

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
        self.assertFalse(self.engine.install(self.package(m=m))["changed"])

    def test_an_optional_model_that_only_changes_the_offer(self):
        """asr-shim 的 1.7B 就是这样：启动参数不变，只是多一个可选项。"""
        m = manifest("1.0.0")
        m["models"].append({"id": "extra", "name": "可选", "optional": True, "files": {"e.bin": row(MODEL)}, "urls": []})
        m["licences"].append({"part": "weights", "name": "extra", "licence": "MIT", "source": "https://example.com/e", "model": "extra"})
        m["register"]["provides"].append({"type": "asr", "model": "second", "when": "extra"})
        path = self.package(m=m, models=["tiny-model"])
        self.assertEqual([(x["id"], x["optional"]) for x in self.engine.missing_models(path)], [("extra", True)])
        self.engine.install(path)
        self.assertTrue(self.engine.install(self.package(m=m))["changed"])
        self.assertEqual([p["model"] for p in self.record()["provides"]], ["m", "second"])

        self.engine.rollback("fake")
        inactive = self.home.component("fake") / self.home.previous("fake")
        (inactive / "models/extra/e.bin").write_bytes(b"x" * len(MODEL))
        before = self.record()
        with self.assertRaises(ManagerError) as caught:
            self.engine.rollback("fake")
        self.assertEqual(caught.exception.code, "doctor_failed")
        self.assertEqual(self.record(), before)
        self.engine.install(self.package(m=m))
        active = Path(self.record()["run"]["cwd"])
        self.assertEqual((active / "models/extra/e.bin").read_bytes(), MODEL)

    def test_adding_an_optional_model_does_not_copy_the_program_again(self):
        m = manifest("1.0.0")
        m["models"].append({"id": "extra", "name": "可选", "optional": True, "files": {"e.bin": row(MODEL)}, "urls": []})
        m["licences"].append({"part": "weights", "name": "extra", "licence": "MIT", "source": "https://example.com/e", "model": "extra"})
        m["register"]["provides"].append({"type": "asr", "model": "second", "when": "extra"})
        big = b"x" * (2 << 20)
        self.engine.install(self.package(m=m, models=["tiny-model"], extra={"app/fake/big.bin": big}))
        with patch("ruyi_manager.engine.free_bytes", return_value=100 * 1048576 + 4096):
            self.engine.install(self.package(m=m, extra={"app/fake/big.bin": big}))
        old, new = (self.home.component("fake") / name for name in ("1.0.0", "1.0.0~2"))
        self.assertTrue(os.path.samestat((old / "app/fake/big.bin").stat(), (new / "app/fake/big.bin").stat()), "the files already on disk are shared, not copied")
        self.assertEqual([p["model"] for p in self.record()["provides"]], ["m", "second"])
        self.assertEqual((new / "models/extra/e.bin").read_bytes(), MODEL)

    def test_files_in_use_are_kept_for_later(self):
        self.engine.install(self.package("1.0.0"))
        held = self.home.component("fake") / "1.0.0" / "app/fake/数据.txt"
        if os.name != "nt":
            self.skipTest("only Windows refuses to move files that are open")
        with open(held, "rb"):
            self.refused("in_use", self.engine.uninstall, "fake", "program")
            self.assertIsNone(self.record(), "the workbench no longer starts it")
            self.engine.install(self.package("1.0.0", cid="other"))   # 别的组件照样能装
            self.assertEqual(self.record("other")["version"], "1.0.0")
            self.engine.install(self.package("1.0.0"))
            self.assertEqual((self.record()["version"], self.home.state("fake").get("removing")), ("1.0.0", None), "installing it again wins over the unfinished removal")
            self.refused("in_use", self.engine.uninstall, "fake", "program")
        with self.engine.locked():
            self.assertTrue(self.engine.recover())
        self.assertFalse(self.home.component("fake").exists())

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to move files that are open")
    def test_an_unfinished_removal_touches_nothing_that_came_later(self):
        first = self.external()
        self.engine.install(self.package("1.0.0", models=False))
        self.home.work("fake").mkdir(parents=True)
        (self.home.work("fake") / "a.txt").write_text("mine")
        for level in ("program", "all"):
            with self.subTest(level):
                self.engine.recycle = self.recycle
                with open(self.home.component("fake") / "1.0.0" / "app/fake/数据.txt", "rb"):
                    self.refused("in_use", self.engine.uninstall, "fake", level)
                self.assertEqual(len(self.recycled), level == "all")
                self.home.work("fake").mkdir(parents=True, exist_ok=True)
                (self.home.work("fake") / "b.txt").write_text("came later")
                again = {**first, "registeredAt": "later"}   # 用户用旧安装自己的脚本又登记了一次
                self.home.record("fake").write_text(json.dumps(again), encoding="utf-8")
                with self.engine.locked():
                    self.assertIn("继续完成", self.engine.recover()[0])
                self.assertEqual((self.record(), self.home.component("fake").exists()), (again, False))
                self.assertEqual((self.home.work("fake") / "b.txt").read_text(), "came later")
                self.engine.install(self.package("1.0.0", models=False))

    def test_only_one_manager_at_a_time(self):
        with self.engine.locked():
            r = self.run_manager("install", self.package("1.0.0"))
        self.assertEqual((r.returncode, "busy" in r.stderr), (1, True), r.stderr)

    def test_contract_disk_and_path_limits(self):
        needs = {"workbench": "9.0.0", "contract": [2, 3]}
        self.assertIn("先更新", self.refused("contract", self.engine.install, self.package("1.0.0", needs=needs)))
        with patch("ruyi_manager.engine.free_bytes", return_value=1000):
            self.refused("disk_full", self.engine.install, self.package("1.0.0"))
        m = manifest("1.0.0")
        m["models"].append({"id": "huge", "name": "很大", "optional": True, "files": {"e.bin": [10 ** 15, "0" * 64]}, "urls": ["https://example.com/{file}"]})
        m["licences"].append({"part": "weights", "name": "huge", "licence": "MIT", "source": "https://example.com/e", "model": "huge"})
        self.engine.install(self.package(m=m, models=["tiny-model"]))   # 不会装的可选模型不算进去
        self.engine.uninstall("fake", "program")
        if os.name == "nt":
            deep = self.package("1.0.0", extra={"app/fake/" + "n" * 200 + ".txt": b"x"})
            self.assertIn("更短的位置", self.refused("path_too_long", self.engine.install, deep))
        self.assertIsNone(self.record())

    def test_a_folder_that_only_one_app_can_see_is_refused(self):
        asked = []

        def hidden(folder):
            asked.append(Path(folder))
            self.assertTrue(Path(folder).is_dir())
            return "C:\\Packages\\x\\LocalCache\\Local"
        self.engine.install(self.package("1.0.0", cid="other"))   # 根目录早就真的存在，也要看新建的文件夹
        with patch("ruyi_manager.home.private_copy", hidden):
            self.refused("private_folder", self.engine.install, self.package("1.0.0"))
        self.assertEqual(asked[0].parent, self.home.staging)
        self.assertFalse(asked[0].exists())
        self.assertIsNone(self.record())


class Advice(Profile):
    def test_what_a_component_wants_to_say_is_shown(self):
        """它能用，但在这台电脑上不合适。修前体检通过，它说的话谁也看不到。"""
        run = {"run": {"command": sys.executable, "cwd": str(self.base), "args": [], "env": {}}}
        for said, code, message in (("print('内部的话'); print('注意：没有显卡，会很慢。'); print('x' * 200000)", "advice", "注意：没有显卡，会很慢。"), ("print('都好')", "ok", "依赖都能用")):
            row = doctor.own_doctor(run, ["-c", said])
            self.assertEqual((row["status"], row["code"], row["message"]), ("passed", code, message))
        told = []
        self.engine.report = type("Told", (store.Report,), {"say": lambda _s, text: told.append(text)})()
        rows = [doctor.row("component", "passed", "advice", "注意：没有显卡，会很慢。"), doctor.row("start", "passed", "ok", "能启动")]
        with patch.object(doctor, "examine", lambda *_a, **_k: rows):
            self.engine.install(self.package("1.0.0"))
        self.assertIn("注意：没有显卡，会很慢。", told)


class Foreign(Profile):
    """用户选的文件夹里有别的东西。"""
    REAL_START = ()

    def fill(self, root):
        files = ["models/my-sd-model/a.bin", "t/notes/thesis.docx", "t/list.txt", "python/3.11/python.exe", "components/button/1.0.0/index.js", "downloads/film.mkv"]
        for name in files:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("mine")
        return files

    def test_a_folder_with_other_things_is_never_used_and_never_cleaned(self):
        root = self.base / "D 盘" / "AI"
        files = self.fill(root)
        path = self.package("1.0.0")
        env = {"RUYI_TOOLBOX_ROOT": str(root)}
        self.assertIn("已经有别的东西", self.run_manager("install", path, **env).stderr)
        for args in (("clean",), ("list",), ("doctor",), ("uninstall", "fake", "--level", "program")):
            self.run_manager(*args, **env)
        r = subprocess.run([sys.executable, "-m", "ruyi_manager"], input="5\n0\n", env={**self.env, **env}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertIn("已经有别的东西", r.stderr)
        self.assertEqual(sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name != "manager.lock"), sorted(files))
        self.assertIsNone(self.record())

    def test_another_place_is_remembered_only_when_it_works(self):
        env = {k: v for k, v in self.env.items() if k != "RUYI_TOOLBOX_ROOT"}
        env["LOCALAPPDATA"] = str(self.base / "Local2")

        def run(*args):
            return subprocess.run([sys.executable, "-m", "ruyi_manager", *map(str, args)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        path, note = self.package("1.0.0"), self.records.parent / "manager.json"
        blocked = self.base / "file"
        blocked.write_text("x")
        self.assertEqual(run("--root", blocked / "sub", "install", path).returncode, 1)
        self.assertFalse(note.exists())
        self.assertEqual(run("--root", self.base / "短", "install", path).returncode, 0)
        self.assertIn("1.0.0", run("list").stdout, "found again without the option")
        self.assertIn("已经装在", run("--root", self.base / "别处", "install", path).stderr, "two places at once would lose the first")
        self.assertTrue(str(self.base / "短") in self.record()["run"]["cwd"])


    def test_a_lost_mark_and_packages_that_were_there_first(self):
        (self.root / "packages").mkdir(parents=True)
        path = self.package("1.0.0")
        self.engine.install(path)
        (self.root / "ruyi-toolbox.json").unlink()
        self.assertIn("1.0.0", self.run_manager("list").stdout)
        self.assertEqual(self.run_manager("doctor").returncode, 0)
        self.engine.install(path)
        self.assertTrue((self.root / "ruyi-toolbox.json").is_file())
        (self.root / "ruyi-toolbox.json").unlink()
        (self.root / "thesis.docx").write_text("mine")
        with self.assertRaises(ManagerError):
            self.engine.install(path)

    def test_the_right_place_is_found_without_notes(self):
        """manager.json 丢了，或者记着别处：登记指着哪里就是哪里。"""
        from ruyi_manager.home import Home
        self.engine.install(self.package("1.0.0"))
        env = {k: v for k, v in os.environ.items() if k != "RUYI_TOOLBOX_ROOT"}
        env["LOCALAPPDATA"] = str(self.base / "Local2")
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(Home(None, self.records).root, self.root)
            (self.records.parent / "manager.json").write_text(json.dumps({"root": str(self.base / "B")}))
            self.assertEqual(Home(None, self.records).root, self.root)
            self.engine.uninstall("fake", "program")
            self.assertEqual(Home(None, self.records).root, self.base / "B")
            Home(self.root, self.records).claim()
            self.assertEqual(Home(None, self.records).root, self.root, "the place that was named last is remembered, also when it was ours before")
        if os.name == "nt":
            self.engine.install(self.package("1.0.0"))
            self.assertTrue(Home(str(self.root).upper(), self.records).as_registered("fake", "1.0.0"), "the spelling of the folder does not matter")

    def test_the_kept_copy_finds_what_was_installed_elsewhere_later(self):
        """先在缺省位置打开过一次，再用 --root 装到 D 盘。修前，README 说的那个快捷方式打开来是空的。"""
        from ruyi_manager import home as places
        first, second = self.base / "Local" / "RuyiToolbox", self.base / "D 盘" / "RuyiToolbox"
        kept = first / "manager" / "0.1.2" / "app" / "ruyi_manager" / "home.py"
        kept.parent.mkdir(parents=True)
        kept.write_text("")
        (first / "ruyi-toolbox.json").write_text("{}")
        env = {k: v for k, v in os.environ.items() if k != "RUYI_TOOLBOX_ROOT"}
        with patch.dict(os.environ, env, clear=True), patch.object(places, "__file__", str(kept)):
            self.assertEqual(places.default_root(self.records), first, "nothing installed anywhere: here")
            self.records.parent.mkdir(parents=True, exist_ok=True)
            (self.records.parent / "manager.json").write_text(json.dumps({"root": str(self.base / "拔掉的盘" / "RuyiToolbox")}))
            self.assertEqual(places.default_root(self.records), first, "the place in the notes is gone")
            Engine(places.Home(second, self.records), recycle=self.recycle).install(self.package("1.0.0"))
            self.assertEqual(places.default_root(self.records), second)
            (first / "components" / "other" / "1.0.0").mkdir(parents=True)
            (first / "components" / "other" / "1.0.0" / "component.json").write_text("{}")
            self.assertEqual(places.default_root(self.records), first, "a copy that has components looks after its own")

    def test_where_packages_are_looked_for(self):
        from ruyi_manager import __main__ as main
        with patch.dict(os.environ):
            os.environ.pop("RUYI_MANAGER_PACKAGES", None)
            with patch.object(main, "__file__", str(Path(self.base.anchor) / "program" / "app" / "ruyi_manager" / "__main__.py")):
                self.assertEqual(main.package_folders(self.home), [Path(self.base.anchor) / "packages", self.root / "packages"], "unpacked right onto a drive")

    def test_clean_and_rollback_leave_no_trace_in_a_foreign_folder(self):
        root = self.base / "D 盘" / "AI"
        files = self.fill(root)
        for args in (("clean",), ("rollback", "fake"), ("rollback", "asr-shim")):
            self.run_manager(*args, RUYI_TOOLBOX_ROOT=str(root))
        self.assertEqual(sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()), sorted(files))


class Damage(Profile):
    """小文件坏了，管理器还得能用，还得能修。"""
    REAL_START = ()

    def setUp(self):
        super().setUp()
        self.engine.install(self.package("1.0.0"))
        self.engine.install(self.package("1.1.0"))
        self.now = self.home.component("fake") / "1.1.0"

    def survives(self):
        for args in (("list",), ("doctor",), ("update",), ("clean",)):
            r = self.run_manager(*args)
            self.assertNotIn("Traceback", r.stderr, args)
        r = subprocess.run([sys.executable, "-m", "ruyi_manager"], input="2\n0\n", env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual((r.returncode, "Traceback" in r.stderr), (0, False), r.stderr[-800:])

    def repaired(self):
        self.engine.install(self.package("1.1.0"))
        report = doctor.report(self.home, deep=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.record()["version"], "1.1.0")

    def test_damaged_manifest_marker_and_registration(self):
        def write(path, data):
            path.write_bytes(data)
        cases = {
            "component.json": lambda: write(self.now / "component.json", b""), "files.json": lambda: write(self.now / "files.json", b"[]"), "ready.json": lambda: (self.now / "ready.json").unlink(),
            "ready.json cut": lambda: write(self.now / "ready.json", b"{"), "registration text": lambda: write(self.home.record("fake"), b"not json"),
            "registration run": lambda: write(self.home.record("fake"), b'{"schema": 1, "run": "x"}'), "registration list": lambda: write(self.home.record("fake"), b"[1]"),
        }
        for name, spoil in cases.items():
            with self.subTest(name):
                spoil()
                self.assertFalse(doctor.report(self.home)["ok"] and name.startswith(("component", "files", "registration")))
                self.survives()
                self.repaired()
                self.now = self.home.component("fake") / self.home.current("fake")[1]

    def test_the_registered_version_is_never_cleaned_away(self):
        (self.now / "ready.json").unlink()
        with self.engine.locked():
            self.engine.recover()
        self.assertTrue(Path(self.record()["run"]["args"][0]).is_file())

    def test_a_registration_that_ruyi_would_refuse_is_noticed(self):
        for change in ({"schema": None}, {"service": None}, {"run": {**self.record()["run"], "command": "C:\\gone.exe"}}, {"provides": []}):
            with self.subTest(change):
                value = {k: v for k, v in {**self.record(), **change}.items() if v is not None}
                self.home.record("fake").write_text(json.dumps(value), encoding="utf-8")
                self.assertIn("registration_changed", [c["code"] for c in doctor.report(self.home)["components"][0]["checks"]])
                self.assertTrue(self.engine.install(self.package("1.1.0"))["changed"])
                self.assertTrue(doctor.report(self.home)["ok"])

    def test_lost_notes_do_not_cost_the_previous_version(self):
        for data in (b"", b"[]", b"{"):
            (self.home.component("fake") / "state.json").write_bytes(data)
            with self.engine.locked():
                self.engine.recover()
            self.assertEqual(self.home.ways_back("fake"), ["1.0.0"])
        self.engine.rollback("fake")
        self.assertEqual((self.record()["version"], self.home.previous("fake")), ("1.0.0", "1.1.0"))

    def test_damage_of_the_same_size_is_found_and_repaired(self):
        for name in ("app/fake/数据.txt", "models/tiny-model/model.bin"):
            with self.subTest(name):
                path = self.home.component("fake") / self.home.current("fake")[1] / name
                data = path.read_bytes()
                path.unlink()
                path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
                self.assertFalse(doctor.report(self.home, deep=True)["ok"])
                self.repaired()

    def test_an_unfinished_removal_blocks_nobody(self):
        self.home.work("fake").mkdir(parents=True)
        (self.home.work("fake") / "a.txt").write_text("mine")

        def full(_folder):
            raise ManagerError("recycle_unavailable", "too big")
        self.engine.recycle = full
        self.home.save_state("fake", {**self.home.state("fake"), "removing": "all"}, "test")   # 刚写下「要卸载」就断了电
        self.engine.install(self.package("1.0.0", cid="other"))
        self.assertEqual((self.record(), self.home.component("fake").exists()), (None, False))
        self.engine.uninstall("other", "program")
        self.engine.install(self.package("1.1.0"))
        self.assertTrue(self.engine.uninstall("fake", "all")["workProblem"])
        self.assertEqual((self.home.work("fake") / "a.txt").read_text(), "mine")
        self.assertFalse(self.home.component("fake").exists())

    @unittest.skipUnless(os.name == "nt", "read-only works differently elsewhere")
    def test_read_only_files(self):
        import stat
        os.chmod(self.home.record("fake"), stat.S_IREAD)
        self.engine.install(self.package("1.2.0"))
        os.chmod(self.home.record("fake"), stat.S_IREAD)
        self.engine.uninstall("fake", "program")
        self.assertIsNone(self.record())
        old = self.base / "旧 安装/models/tiny/model.bin"
        self.external()
        os.chmod(old, stat.S_IREAD)
        self.engine.install(self.package("1.0.0", models=False))
        self.engine.uninstall("fake", "program")
        self.assertEqual(old.stat().st_mode & stat.S_IWRITE, 0, "the user's own file keeps its attribute")
        os.chmod(old, stat.S_IWRITE)

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_a_virus_scanner_holds_a_file_for_a_moment(self):
        import time
        from ruyi_manager import engine as module
        real, held = module.patient, []

        def slow(action, *args):   # 刚要改名时，别的程序正开着里面的一个文件
            if action is os.rename and not held:
                handle = open(os.path.join(args[0], "start.py"), "rb")
                held.append(handle)
                threading.Timer(1, handle.close).start()
            return real(action, *args)
        with patch.object(module, "patient", slow):
            began = time.monotonic()
            self.engine.install(self.package("1.2.0"))
        self.assertGreater(time.monotonic() - began, .9)
        self.assertEqual(self.record()["version"], "1.2.0")


    def test_the_menu_offers_to_fetch_a_damaged_model(self):
        path = self.home.component("fake") / "1.1.0" / "models/tiny-model/model.bin"
        for p in self.home.component("fake").glob("*/models/tiny-model/model.bin"):
            p.unlink()
            p.write_bytes(b"x" * len(MODEL))
        bare = self.package("1.1.0", models=False)
        self.assertEqual([x["id"] for x in self.engine.missing_models(bare)], ["tiny-model"], path)

    def test_a_damaged_old_installation_is_not_offered(self):
        import shutil
        self.engine.uninstall("fake", "program")
        self.external()
        self.engine.install(self.package("1.0.0"))
        self.assertEqual(self.home.ways_back("fake"), ["external"])
        note = self.home.before("fake")
        good = note.read_text(encoding="utf-8")
        note.write_text(json.dumps({**json.loads(good), "service": None}), encoding="utf-8")
        self.assertEqual(self.home.ways_back("fake"), [])
        note.write_text(good, encoding="utf-8")
        shutil.rmtree(self.base / "旧 安装")   # 解释器还在别处，程序的文件夹没了
        self.assertEqual(self.home.ways_back("fake"), [])

    def test_a_work_folder_that_may_not_be_read(self):
        from ruyi_manager import fsops
        locked = self.home.work("fake") / "private"
        locked.mkdir(parents=True)
        real = os.scandir

        def scandir(path):
            if str(path).endswith("private"):
                raise PermissionError(13, "no")
            return real(path)
        with patch.object(fsops.os, "scandir", scandir):
            self.assertEqual(self.engine.list()[0]["workBytes"], 0)
            self.assertTrue(fsops.holds_files(self.home.work("fake")), "what cannot be seen counts as the user's")
            if os.name == "nt":
                self.assertIn("不许打开", fsops.recycle_problem(self.home.work("fake")))
            self.engine.uninstall("fake", "program")
        self.assertTrue(locked.is_dir())

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_a_registration_that_is_held_for_a_moment(self):
        import ctypes
        from ruyi_manager import fsops
        handle = ctypes.windll.kernel32.CreateFileW(str(self.home.record("fake")), 0x80000000, 0, None, 3, 0, None)
        threading.Timer(.7, ctypes.windll.kernel32.CloseHandle, (handle,)).start()
        fsops._given_up.clear()
        self.assertEqual(self.home.current("fake"), ("managed", "1.1.0"))

    def test_a_read_only_lock(self):
        import stat
        with self.engine.locked():
            pass
        os.chmod(self.home.lock, stat.S_IREAD)
        with self.engine.locked():
            pass


class RecycleBin(Profile):
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_places_without_a_recycle_bin_are_refused_before_anything_is_deleted(self):
        from ruyi_manager import fsops
        folder = self.base / "work"
        folder.mkdir()
        (folder / "a.txt").write_text("mine")
        drive = str(folder)[0]
        share = Path("\\\\localhost\\%s$" % drive + str(folder)[2:])
        self.assertIn("硬盘", fsops.recycle_problem(share))
        with self.assertRaises(ManagerError):
            fsops.to_recycle_bin(share)
        with patch.object(fsops, "tree_bytes", return_value=10 ** 15):
            self.assertIn("容量", fsops.recycle_problem(folder))
            with self.assertRaises(ManagerError):
                fsops.to_recycle_bin(folder)
        self.assertEqual((folder / "a.txt").read_text(), "mine")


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
        (self.home.component("fake") / "1.1.0/lib/helper.py").unlink()   # 杀毒软件删掉了一个文件
        self.assertFalse(doctor.report(self.home)["ok"])
        self.engine.install(self.pack("1.1.0"))
        self.assertTrue(doctor.report(self.home, deep=True)["ok"], "taken from the other version")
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

    def serve(self, data, *, ranges=True, cut=0, page=None):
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
        H.do_GET = page or H.do_GET
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        m = manifest("1.0.0")
        self.last = "http://127.0.0.1:%d/{file}" % server.server_port
        m["models"][0]["urls"] = [self.last]
        return seen, self.package(m=m, models=False)

    def test_only_when_asked_and_resumes(self):
        seen, path = self.serve(MODEL, cut=100)
        with self.assertRaises(ManagerError):
            self.engine.install(path)
        self.assertEqual(seen, [], "no network unless the user asked for it")
        self.engine.install(path, network=True)
        self.assertEqual(seen, [None, "bytes=100-"])
        self.assertEqual(list(self.home.downloads.iterdir()), [])

    def test_an_error_page_and_a_broken_answer(self):
        def login(handler):   # 需要登录的网络：什么都回同一个网页
            body = b"<html>please log in</html>"
            handler.send_response(200)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        def garbage(handler):
            handler.wfile.write(b"nonsense\r\n\r\n")
        for page in (login, garbage):
            _seen, path = self.serve(MODEL, page=page)
            with self.assertRaises(ManagerError) as caught:
                self.engine.install(path, network=True)
            self.assertEqual(caught.exception.code, "download_failed")
            self.assertEqual([p.stat().st_size for p in self.home.downloads.glob("*.part")], [], "no byte of it is kept")

    def test_a_site_that_does_not_answer_costs_one_wait_and_not_one_for_every_file(self):
        """huggingface.co 在有的网络里连得上却没有回音。修前每个文件都等它三次，屏幕上什么也没有。"""
        silent = socket.create_server(("127.0.0.1", 0))      # 接电话，不说话
        self.addCleanup(silent.close)
        silent.settimeout(.05)
        _seen, path = self.serve(MODEL)
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("component.json"))
        one = m["models"][0]
        one["files"] = {"model.bin": row(MODEL), "b.bin": row(MODEL + b"b"), "c.bin": row(MODEL + b"c")}
        answers = {"model.bin": MODEL, "b.bin": MODEL + b"b", "c.bin": MODEL + b"c"}

        def right(handler):
            body = answers[handler.path[1:]]
            handler.send_response(200)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)
        self.serve(MODEL, page=right)
        good = self.last
        one["urls"] = ["http://127.0.0.1:%d/{file}" % silent.getsockname()[1], good]
        told = []
        self.engine.report = type("Told", (store.Report,), {"say": lambda _s, text: told.append(text), "connecting": lambda _s, where: told.append("→ " + where)})()
        began = time.monotonic()
        with patch.object(store, "WAIT", .5):
            self.engine.install(self.package(m=m, models=False), network=True)
        self.assertLess(time.monotonic() - began, 8)
        calls, a, b = 0, store.host(one["urls"][0]), store.host(good)
        try:
            while True:
                silent.accept()[0].close()
                calls += 1
        except TimeoutError:
            pass
        self.assertEqual(calls, 1)
        self.assertEqual([t for t in told if t.startswith("→") or "没有回应" in t], ["→ " + a, "%s 没有回应，改从 %s 下载。" % (a, b), "→ " + b, "→ " + b, "→ " + b])

    def test_a_site_that_keeps_breaking_off_is_left_and_only_comes_back_when_nothing_else_works(self):
        data = os.urandom(400_000)

        def pages(seen, cut):
            def page(handler):
                start = int((handler.headers.get("Range") or "bytes=0-")[6:-1])
                seen.append(start)
                handler.send_response(206 if start else 200)
                handler.send_header("Content-Length", str(len(data) - start))
                handler.end_headers()
                handler.wfile.write(data[start:start + cut] if cut else data[start:])
            return page
        silent = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(silent.close)
        for second_works in (True, False):
            one, two = [], []
            _seen, path = self.serve(data, page=pages(one, 40_000))
            first = self.last
            self.serve(data, page=pages(two, 0))
            with zipfile.ZipFile(path) as z:
                m = json.loads(z.read("component.json"))
            m["models"][0].update(files={"model.bin": row(data)}, urls=[first, self.last if second_works else "http://127.0.0.1:%d/{file}" % silent.getsockname()[1]])
            m["version"] = "1.0.%d" % second_works
            self.home.silent = set()
            with patch.object(store, "WAIT", .4):
                target = self.base / ("got-%d" % second_works)
                with patch.object(type(self.home), "downloads", target):
                    got = store.download(self.home, m["models"][0], "model.bin", store.Report())
            self.assertEqual(got.read_bytes(), data)
            self.assertEqual((one, two), ([n * 40_000 for n in range(5)], [200_000]) if second_works else ([n * 40_000 for n in range(10)], []))

    def test_a_slow_but_steady_site_is_never_given_up_for_a_bad_one(self):
        """第二个网站先给一点再说「太多次了」、不会接着下、或者回一个没写长度的网页：第一个下好的那一截都还在，也还回得去。"""
        data = os.urandom(600_000)

        def site(cut, stop=0, ranges=True, page=b""):
            seen = []

            def answer(handler):
                start = int((handler.headers.get("Range") or "bytes=0-")[6:-1]) if ranges else 0
                seen.append(start)
                if stop and len(seen) > stop:
                    handler.send_response(429)
                    handler.end_headers()
                    return
                handler.send_response(206 if start else 200)
                if not page:
                    handler.send_header("Content-Length", str(len(data) - start))
                handler.end_headers()
                handler.wfile.write(page or data[start:start + cut])
            self.serve(data, page=answer)
            return self.last, seen
        for name, more in (("then too many requests", {"cut": 20_000, "stop": 5}), ("cannot go on", {"cut": 60_000, "ranges": False}), ("a page", {"cut": 0, "page": b"<html>login</html>"})):
            (first, one), (second, _two) = site(40_000), site(**more)
            target = self.base / name
            with patch.object(type(self.home), "downloads", target):
                got = store.download(self.home, {"name": "x", "files": {"m": row(data)}, "urls": [first, second]}, "m", store.Report())
            self.assertEqual(got.read_bytes(), data, name)
            self.assertEqual(one, sorted(one), "nothing is fetched twice")
            self.assertEqual([p.name for p in target.iterdir() if not p.name.endswith(".ruyi-download")], [got.name], name)

    def test_sites_that_break_off_and_give_something_else_come_to_an_end(self):
        data, seen = os.urandom(200_000), []

        def wrong(handler):
            start = int((handler.headers.get("Range") or "bytes=0-")[6:-1])
            seen.append(start)
            handler.send_response(206 if start else 200)
            handler.send_header("Content-Length", str(len(data) - start))
            handler.end_headers()
            handler.wfile.write(bytes(min(50_000, len(data) - start)))
        self.serve(data, page=wrong)
        first = self.last
        self.serve(data, page=wrong)
        model = {"id": "tiny", "name": "x", "files": {"model.bin": row(data)}, "urls": [first, self.last]}
        with self.assertRaises(ManagerError):
            store.download(self.home, model, "model.bin", store.Report())
        self.assertLess(len(seen), 40)

    def test_what_can_only_be_taken_over_is_said_before_any_question(self):
        """修前先问要不要下载 1.5 GB、从哪里下，答完了才说这台电脑上装不了。"""
        m = manifest("1.0.0", adopt={"needs": {"torch": "2.5"}})
        m["models"][0]["urls"] = ["http://127.0.0.1:9/{file}"]
        self.package(m=m, models=False)
        r = subprocess.run([sys.executable, "-m", "ruyi_manager"], input="1\n1\n0\n", env={**self.env, "RUYI_MANAGER_PACKAGES": str(self.base / "packages")}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertIn("没有做成：「", r.stdout)
        self.assertIn("要用显卡运行库", r.stdout)
        for question in ("安装它吗", "要不要联网", "从哪里下载"):
            self.assertNotIn(question, r.stdout)

    def test_when_no_site_answers_it_says_so(self):
        for silent, said in ((True, True), (False, False)):
            def page(handler):
                handler.send_response(404)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
            self.serve(MODEL, page=page)
            closed = socket.create_server(("127.0.0.1", 0))
            nobody = "http://127.0.0.1:%d/{file}" % closed.getsockname()[1]
            closed.close()
            model = {"name": "x", "files": {"m": row(MODEL)}, "urls": [nobody, nobody.replace("127.0.0.1", "localhost") if silent else self.last]}
            self.home.silent = set()
            with self.assertRaises(ManagerError) as caught, patch.object(store, "WAIT", 1):
                store.download(self.home, model, "m", store.Report())
            self.assertEqual("能不能上网" in str(caught.exception), said, str(caught.exception))
            self.assertNotIn("。。", str(caught.exception))

    def test_a_site_with_several_addresses_is_waited_for_once(self):
        """huggingface.co 有好几个地址。每个都等满 20 秒的话，说好的 20 秒就成了一分多钟。"""
        waits, tried = [], []

        class Sock:
            def __init__(self, *_a): ...
            def settimeout(self, value): waits.append(value)
            def close(self): ...

            def connect(self, place):
                tried.append(place)
                if place != "good":
                    time.sleep(waits[-1])
                    raise TimeoutError("timed out")
        for places, right in ((["a", "b", "c", "d"], False), (["a", "b", "c", "good"], True)):
            waits.clear(), tried.clear()
            began = time.monotonic()
            with patch.object(store.socket, "getaddrinfo", lambda *_a: [(2, 1, 6, "", p) for p in places]), patch.object(store.socket, "socket", Sock):
                if right:
                    self.assertIsInstance(store.connect(("x", 443), .8), Sock)
                    self.assertEqual(waits[-1], .8, "once connected, a slow answer has the whole time again")
                else:
                    with self.assertRaises(TimeoutError):
                        store.connect(("x", 443), .8)
            self.assertEqual(tried, places)
            self.assertLess(time.monotonic() - began, 1.2)

    def test_a_break_in_the_middle_is_tried_again_at_the_same_place(self):
        seen, path = self.serve(MODEL, cut=100)
        self.engine.install(path, network=True)
        self.assertEqual((seen, self.home.silent), ([None, "bytes=100-"], set()))

    def test_a_site_that_goes_on_with_status_200(self):
        """魔搭的小文件接着给的时候，状态是 200，只有 Content-Range 说得出从哪里接。"""
        data, seen = os.urandom(90_000), []

        def page(handler):
            start = int((handler.headers.get("Range") or "bytes=0-")[6:-1])
            seen.append(start)
            handler.send_response(200)
            if start:
                handler.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(data) - 1, len(data)))
            handler.send_header("Content-Length", str(len(data) - start))
            handler.end_headers()
            handler.wfile.write(data[start:start + 40_000])
        self.serve(data, page=page)
        with patch.object(type(self.home), "downloads", self.base / "got"):
            got = store.download(self.home, {"name": "x", "files": {"m": row(data)}, "urls": [self.last]}, "m", store.Report())
        self.assertEqual((got.read_bytes() == data, seen), (True, [0, 40_000, 80_000]))

    def test_the_mirror_that_the_user_chose_comes_first(self):
        urls = ["https://huggingface.co/a/b/resolve/1/{file}", "https://hf-mirror.com/a/b/resolve/1/{file}"]

        def order(source="", env="", silent=()):
            self.home.source, self.home.silent = source, set(silent)
            with patch.dict(os.environ, {"HF_ENDPOINT": env}):
                return [store.host(u) for u in store.addresses(self.home, urls)]
        self.assertEqual(order(), ["huggingface.co", "hf-mirror.com"])
        for wish in ("hf-mirror.com", "https://hf-mirror.com", "https://hf-mirror.com/"):
            self.assertEqual(order(wish), ["hf-mirror.com", "huggingface.co"], wish)
        self.assertEqual(order(env="https://mirror.example.org"), ["mirror.example.org", "huggingface.co", "hf-mirror.com"])
        self.home.source = "https://mirror.example.org/hf"
        self.assertEqual(store.addresses(self.home, urls)[0], "https://mirror.example.org/hf/a/b/resolve/1/{file}")
        self.assertEqual(order("hf-mirror.com", silent=["hf-mirror.com"]), ["huggingface.co", "hf-mirror.com"], "what does not answer waits")
        for odd in ("http://plain.example.org", "https://[bad", "nonsense", "https://"):
            self.assertEqual(order(env=odd), ["huggingface.co", "hf-mirror.com"], "a variable of another program that we cannot use")
        for odd in ("hf-mirror", "mirror.example.org", "http://lan:80", "https://[bad", "https://me:secret@mirror.example.org"):
            r = self.run_manager("install", "x.zip", "--from", odd)
            self.assertEqual(r.returncode, 1, odd)
            self.assertIn("看不懂这个下载网站", r.stderr)
            self.assertNotIn("secret", r.stderr + r.stdout)
        self.assertEqual(store.host("https://me:secret@mirror.example.org:8443/x"), "mirror.example.org:8443")

    def test_a_line_that_stalls_again_and_again_still_gets_there(self):
        """每次来一截就没了动静。来过东西的不算失败，接着上次的地方要。"""
        data, seen = os.urandom(200_000), []

        def stalls(handler):
            start = int((handler.headers.get("Range") or "bytes=0-")[6:-1])
            seen.append(start)
            handler.send_response(206 if start else 200)
            handler.send_header("Content-Length", str(len(data) - start))
            handler.end_headers()
            handler.wfile.write(data[start:start + 40_000])
            handler.wfile.flush()
            time.sleep(.6 if start + 40_000 < len(data) else 0)
        _seen, path = self.serve(data, page=stalls)
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("component.json"))
        m["models"][0]["files"] = {"model.bin": row(data)}
        ticks = []
        self.engine.report = type("Told", (store.Report,), {"tick": lambda _s, count: ticks.append(count)})()
        with patch.object(store, "WAIT", .3):
            self.engine.install(self.package(m=m, models=False), network=True)
        self.assertEqual(seen, [0, 40_000, 80_000, 120_000, 160_000])
        self.assertIn(len(data), [sum(ticks[:n + 1]) for n in range(len(ticks))], "what is there already is not counted again")

    def test_only_the_wanted_models_are_fetched(self):
        seen, path = self.serve(MODEL)
        import zipfile
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("component.json"))
        extra = {"id": "extra", "name": "可选", "optional": True, "files": {"e.bin": row(MODEL + b"e")}, "urls": ["http://127.0.0.1:9/{file}"]}
        m["models"].append(extra)
        m["licences"].append({"part": "weights", "name": "extra", "licence": "MIT", "source": "https://example.com/e", "model": "extra"})
        path = self.package(m=m, models=False)
        self.assertEqual([x["id"] for x in self.engine.missing_models(path)], ["tiny-model", "extra"])
        self.engine.install(path, network=True)   # 可选的没有要，也就不去下
        self.assertEqual(len(seen), 1)
        with self.assertRaises(ManagerError):
            self.engine.install(path, optional=["extra"])
        self.assertEqual(self.record()["version"], "1.0.0", "still in use")
        sha = "c" * 64
        (self.home.downloads / ("." + sha + ".ruyi-download")).touch()
        (self.home.downloads / (sha + ".part")).write_bytes(b"123")
        with self.engine.locked():
            self.assertGreater(self.engine.clean(), 0)
        self.assertFalse(self.home.downloads.exists())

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

    def test_what_the_user_reads_before_installing(self):
        from ruyi_manager.__main__ import describe
        for said, words in ((False, "不离开这台电脑"), (True, "可能会离开这台电脑"), (None, "没有写明")):
            m = manifest(sendsOut=said)
            if said is None:
                del m["sendsOut"]
            line = next(x for x in describe(m).splitlines() if "交给它的内容" in x)
            self.assertIn(words, line)

    def test_the_menu_names_every_model_before_it_downloads(self):
        """两个必需的模型：一次问完，说清一共多大。"""
        import contextlib
        import io
        from ruyi_manager import __main__ as screen
        path = self.package("1.0.0")
        rows = [{"id": "a", "name": "甲", "bytes": 10 << 20, "optional": False}, {"id": "o", "name": "丙", "bytes": 5 << 20, "optional": True}, {"id": "b", "name": "乙", "bytes": 21 << 20, "optional": False}]
        asked, out = [], io.StringIO()

        def yes(question):
            asked.append(question)
            return "安装它吗" in question
        with patch.object(type(self.engine), "missing_models", lambda *_a: rows), patch.object(screen, "yes", yes), patch.object(screen, "ask", lambda _q: str(path)), \
                patch.object(screen, "install", lambda *_a: self.fail("nobody agreed to a download")), contextlib.redirect_stdout(out):
            screen.menu_install(self.engine)
        self.assertEqual(len(asked), 2, asked)
        for word in ("「甲」「乙」", "31 MB"):
            self.assertIn(word, asked[1])
        self.assertIn("没有安装", out.getvalue())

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
            "package_invalid": [{"cid": "../x"}, {"version": "1.0"}, {"kind": "worker"}, {"storesText": None}, {"sendsOut": None}, {"sendsOut": "no"}, {"needs": {"workbench": "3"}}, {"needs": {"workbench": "3.1.0", "contract": 1}},
                                {"hardware": {"gpu": "maybe", "memoryMiB": 1}}, {"python": "3.12"}, {"register": {"module": "a b"}}, {"cid": "nul"}, {"models": [{**good["models"][0], "urls": ["http://example.com/{file}"]}]},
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
        for name in ("../a", "/a", "C:/a", "a\\b", "a/../b", "con", "a/NUL.txt", "a ", "a.", "a?b", "models/x/y", "ready.json", "Ready.json", "Python/x", "START.PY"):
            with self.subTest(name), self.assertRaises(ManagerError):
                Package(self.package("1.0.0", name="y.ruyi.zip", extra={name: b"1"})).close()

    def test_what_ruyi_would_not_register_is_not_installed(self):
        """和工作台 sanitizeToolboxComponent 同一套规则。"""
        def change(**service):
            register = manifest()["register"]
            register["service"].update(service)
            return {"register": register}
        bad = [change(port=80), change(health="/health?x=1"), change(portEnv="A-B"), change(portEnv=True), change(component=""), {"register": {**manifest()["register"], "args": ["x"] * 33}},
               {"register": {**manifest()["register"], "env": {"A B": "1"}}}, {"register": {**manifest()["register"], "provides": []}}]
        for more in bad:
            with self.subTest(more):
                with self.assertRaises(ManagerError) as caught:
                    self.engine.install(self.package(m=manifest("1.0.0", **more)))
                self.assertEqual(caught.exception.code, "package_invalid")
                self.assertEqual((self.record(), self.home.folders("fake")), (None, []))
        self.assertEqual(list(self.home.staging.iterdir()), [])

    def test_a_manifest_that_is_nested_too_deep(self):
        import zipfile
        path = self.package("1.0.0", name="deep.ruyi.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("component.json", "[" * 100000)
        with self.assertRaises(ManagerError):
            Package(path)
        self.assertEqual(self.run_manager("update").returncode, 0, "a bad package in the folder hinders nobody")


if __name__ == "__main__":
    unittest.main()
