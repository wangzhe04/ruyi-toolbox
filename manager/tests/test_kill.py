"""在每一步把管理器杀掉，再看剩下什么。

先不杀地跑一遍，记下经过了哪些断点；然后对每一个断点：从同样的起点再跑一遍、死在那里（TerminateProcess，不跑任何收尾），
检查如意看到的登记仍然能用，再打开一次管理器，检查它收拾干净、重做一遍能成功。
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from .helpers import MANAGER, MODEL, Profile
from ruyi_manager import doctor
from ruyi_manager.engine import Engine
from ruyi_manager.home import Home

# 一个子进程里做一件事。体检照样真的启动组件，但只在不杀的那一遍做，省下几分钟。
DRIVER = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
from ruyi_manager import doctor
from ruyi_manager.engine import Engine
from ruyi_manager.home import Home
if os.environ.get("FAST"):
    doctor.own_doctor = doctor.start_service = lambda *a: doctor.row("start", "passed", "ok", "")
from pathlib import Path
def recycle(folder):
    os.rename(folder, Path(os.environ["BIN"]) / "work")
engine = Engine(Home(), recycle=recycle)
what, *rest = sys.argv[2:]
if what == "recover":
    with engine.locked():
        engine.recover()
else:
    getattr(engine, what)(*rest)
'''


class KillEverywhere(Profile):
    REAL_START = ()

    def setUp(self):
        super().setUp()
        self.driver = self.base / "driver.py"
        self.driver.write_text(DRIVER, encoding="utf-8")
        self.start = self.base / "用户 目录"
        self.start.mkdir(exist_ok=True)
        self.bin = self.base / "bin"

    def recycle(self, folder):
        os.rename(folder, self.bin / "work")

    def act(self, *args, **env):
        return subprocess.run([sys.executable, "-S", "-E", "-B", str(self.driver), str(MANAGER), *map(str, args)], env={**self.env, "FAST": "1", "BIN": str(self.bin), **env},
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)

    def ok(self, what, *rest, **env):
        """不杀的那几遍。只有要记断点或换环境时才另起进程，其余就在这里做，快得多。"""
        if env:
            r = self.act(what, *rest, **env)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        elif what == "recover":
            with self.engine.locked():
                self.engine.recover()
        else:
            getattr(self.engine, what)(*rest)

    def usable(self, cid="fake"):
        """如意此刻看到的：没有登记，或者一份指着完整程序的登记。回 (怎样, 哪一版)。"""
        how, now = self.home.current(cid)
        self.assertNotEqual(how, "broken")
        if how == "managed":
            self.assertTrue(self.home.ready(cid, now), now)
            self.assertEqual(doctor.folder_problems(self.home, cid, now, deep=True), [])
            for model in self.home.manifest(cid, now)["models"]:
                self.assertEqual((self.home.component(cid) / now / "models" / model["id"] / "model.bin").read_bytes(), MODEL)
            self.assertTrue(Path(self.record(cid)["run"]["args"][0]).is_file())
        elif how == "external":
            self.assertEqual(self.record(cid)["version"], "0.0.9")
            now = "external"
        return how, now

    def tidy(self):
        """收拾之后不该剩下半成品。"""
        self.assertEqual(list(self.home.staging.iterdir()) if self.home.staging.exists() else [], [])
        for cid in self.home.components():
            self.assertTrue(all(self.home.ready(cid, f) for f in self.home.folders(cid)))
            state = self.home.state(cid)
            self.assertFalse(state.get("next") or state.get("removing"), state)
        left = [p for p in self.start.rglob("*.ruyi-manager.tmp")]
        self.assertEqual([p for p in left if p.parent == self.records], [])

    def everywhere(self, before, allowed, final, *action):
        """before 准备起点；allowed 是被杀后允许看到的状态；final 是重做之后必须到的状态。"""
        before()
        shutil.copytree(self.start, self.base / "saved")
        trace = self.base / "trace.txt"
        self.ok(*action, RUYI_MANAGER_TEST_TRACE=str(trace))
        names = trace.read_text(encoding="utf-8").split()
        self.assertGreater(len(names), 5)
        self.assertEqual(self.usable(), final)
        seen = set()
        for number, name in enumerate(names, 1):
            if names[:number].count(name) == 3 and name in ("unpack:file", "python:file", "model:file"):
                continue   # 同一种断点看头两次就够
            with self.subTest(step="%d %s" % (number, name)):
                shutil.rmtree(self.start)
                shutil.rmtree(self.bin, ignore_errors=True)
                shutil.copytree(self.base / "saved", self.start)
                self.bin.mkdir()
                r = self.act(*action, RUYI_MANAGER_TEST_KILL=str(number))
                self.assertEqual(r.returncode, 137, "it was not killed: " + r.stderr[-500:])
                state = self.usable()
                self.assertIn(state, allowed)
                seen.add(state)
                self.ok("recover")
                self.tidy()
                self.assertIn(self.usable(), allowed)
                if action[0] == "uninstall":
                    if self.home.current("fake")[0] != "none":
                        self.ok(*action)
                elif self.usable() != final:
                    self.ok(*action)
                self.assertEqual(self.usable(), final)
                self.tidy()
                self.extra_check()
        self.assertEqual(seen, set(allowed), "every allowed state should really occur")
        return names

    def extra_check(self):
        pass

    def test_first_install(self):
        path = self.package("1.0.0")
        names = self.everywhere(lambda: None, [("none", None), ("managed", "1.0.0")], ("managed", "1.0.0"), "install", path)
        for part in ("stage", "model:file", "unpack:file", "placed:version", "after:doctor", "replaced:ready.json", "replaced:state.next", "written:registration", "replaced:registration"):
            self.assertIn(part, names)

    def test_update_that_also_removes_the_oldest_version(self):
        old, new = self.package("1.1.0"), self.package("1.2.0")

        def before():
            self.ok("install", self.package("1.0.0"))
            self.ok("install", old)
        self.extra_check = lambda: self.assertEqual((self.home.folders("fake"), self.home.previous("fake")), (["1.1.0", "1.2.0"], "1.1.0"))
        names = self.everywhere(before, [("managed", "1.1.0"), ("managed", "1.2.0")], ("managed", "1.2.0"), "install", new)
        self.assertIn("discard:moved", names)

    def test_repair(self):
        """正在用的那份坏了（大小没变），重装来修。任何时候都不能把坏的那份当成可以回退的上一版。"""
        path = self.package("1.1.0")

        def before():
            self.ok("install", self.package("1.0.0"))
            self.ok("install", path)
            spoiled = self.home.component("fake") / "1.1.0" / "app/fake/数据.txt"
            spoiled.write_bytes(b"x" * spoiled.stat().st_size)
        usable = self.usable

        def look(cid="fake"):   # 起点本来就是坏的
            how, now = self.home.current(cid)
            return (how, now) if now == "1.1.0" else usable(cid)
        self.usable = look

        def back():
            self.assertEqual((self.home.folders("fake"), self.home.previous("fake")), (["1.0.0", "1.1.0~2"], "1.0.0"))
        self.extra_check = back
        middle = self.ok

        def ok(what, *rest, **env):
            middle(what, *rest, **env)
            if what == "recover":
                self.assertIn(self.home.previous("fake"), ("1.0.0",))
        self.ok = ok
        self.everywhere(before, [("managed", "1.1.0"), ("managed", "1.1.0~2")], ("managed", "1.1.0~2"), "install", path)

    def test_taking_over_an_older_installation(self):
        path = self.package("1.0.0", models=False)

        def before():
            value = self.external()
            old = self.start / "旧 安装"
            shutil.copytree(self.base / "旧 安装", old)
            value["run"].update(cwd=str(old), env={"MODELS": str(old / "models")})
            self.home.record("fake").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        self.extra_check = lambda: self.assertEqual(self.home.ways_back("fake"), ["external"])
        self.everywhere(before, [("external", "external"), ("managed", "1.0.0")], ("managed", "1.0.0"), "install", path)

    def test_rollback(self):
        def before():
            self.ok("install", self.package("1.0.0"))
            self.ok("install", self.package("1.1.0"))
        self.extra_check = lambda: self.assertEqual(self.home.folders("fake"), ["1.0.0", "1.1.0"])
        self.everywhere(before, [("managed", "1.1.0"), ("managed", "1.0.0")], ("managed", "1.0.0"), "rollback", "fake")

    def removal(self, level):
        def before():
            self.ok("install", self.package("1.0.0"))
            self.ok("install", self.package("1.1.0"))
            self.home.work("fake").mkdir(parents=True)
            (self.home.work("fake") / "mine.txt").write_text("my work")
            self.bin.mkdir()

        def work():
            places = [p for p in (self.home.work("fake"), self.bin / "work") if (p / "mine.txt").exists()]
            self.assertEqual(len(places), 1, "the user's file is never lost and never doubled")
            self.assertEqual((places[0] / "mine.txt").read_text(), "my work")
            if level != "all":   # 连作品一起删时被打断：接着做的那一次不再碰作品，所以两处都可能
                self.assertEqual(places[0], self.home.work("fake"))
            self.assertEqual(self.home.component("fake").exists(), level == "registration")
            if level == "registration":
                self.assertEqual(self.home.ways_back("fake"), ["1.1.0"], "it can be switched on again, with the version that was in use")
                self.ok("rollback", "fake")
                self.both()
        self.extra_check = work
        self.everywhere(before, [("managed", "1.1.0"), ("none", None)], ("none", None), "uninstall", "fake", level)

    def both(self):
        self.ok("recover")
        self.assertEqual((self.home.current("fake"), self.home.previous("fake"), self.home.folders("fake")), (("managed", "1.1.0"), "1.0.0", ["1.0.0", "1.1.0"]))

    def test_switch_on_again(self):
        def before():
            self.ok("install", self.package("1.0.0"))
            self.ok("install", self.package("1.1.0"))
            self.ok("uninstall", "fake", "registration")
        self.extra_check = self.both
        self.everywhere(before, [("none", None), ("managed", "1.1.0")], ("managed", "1.1.0"), "rollback", "fake")

    def test_switch_off(self):
        self.removal("registration")

    def test_remove_the_program(self):
        self.removal("program")

    def test_remove_the_program_and_the_work(self):
        self.removal("all")

    def test_the_managers_own_copy_is_never_half_there(self):
        """真的那条路：管理器把自己和自带的 Python 留在安装位置。这里用三个小文件冒充 Python。"""
        import hashlib
        from ruyi_manager import __version__
        source, program = self.base / "bundled", self.base / "解压" / "program"
        source.mkdir()
        files = {}
        for name in ("python.exe", "python312.dll", "python312.zip"):
            (source / name).write_bytes(name.encode() * 100)
            files[name] = [len(name) * 100, hashlib.sha256(name.encode() * 100).hexdigest()]
        (source / "python.json").write_text(json.dumps({"version": "3.12.10", "files": files}))
        shutil.copytree(MANAGER / "ruyi_manager", program / "app" / "ruyi_manager", ignore=shutil.ignore_patterns("__pycache__"))
        (program / "start.py").write_text("import sys; sys.path.insert(0, sys.path[0] + '/app'); from ruyi_manager.__main__ import main; sys.exit(main())")
        env = {**self.env, "RUYI_MANAGER_PYTHON_SOURCE": str(source), "PYTHONPATH": ""}

        def menu(**more):
            return subprocess.run([sys.executable, "-B", str(program / "start.py")], input="0\n", env={**env, **more}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        trace = self.base / "trace.txt"
        self.assertEqual(menu(RUYI_MANAGER_TEST_TRACE=str(trace)).returncode, 0)
        names = trace.read_text(encoding="utf-8").split()
        self.assertIn("placed:manager", names)
        launcher, target = self.root / "组件管理器.cmd", self.root / "manager" / __version__
        for number in range(1, len(names) + 1):
            with self.subTest(step="%d %s" % (number, names[number - 1])):
                shutil.rmtree(self.root)
                self.assertEqual(menu(RUYI_MANAGER_TEST_KILL=str(number)).returncode, 137)
                if launcher.exists():
                    self.assertTrue((target / "python/python.exe").is_file() and (target / "start.py").is_file())
                self.assertEqual(menu().returncode, 0)
                self.assertTrue(launcher.exists() and (target / "python/python312.dll").is_file())
        (target / "python/python312.dll").write_bytes(b"cut")
        menu()
        self.assertEqual((target / "python/python312.dll").read_bytes(), (source / "python312.dll").read_bytes(), "a damaged one is replaced")
        path = self.package("1.0.0")
        self.engine.install(path)
        self.engine.uninstall("fake", "program")
        with self.engine.locked():
            self.engine.clean()
        self.assertTrue((target / "python/python.exe").is_file(), "removing components never removes the manager's own Python")


class KillAtAnyMoment(Profile):
    def test_random_moments_with_a_real_start_check(self):
        """不靠断点：在随机时刻从外面结束进程，这回体检是真的。"""
        import random
        import time
        dice = random.Random(int(os.environ.get("RUYI_TEST_SEED") or 20261223))
        versions = [self.package("1.%d.0" % n) for n in range(4)]
        for turn in range(12):
            child = subprocess.Popen([sys.executable, "-m", "ruyi_manager", "install", "--older", str(dice.choice(versions))], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(dice.uniform(.1, 2.5))
            child.kill()
            child.wait()
            how, now = self.home.current("fake")
            self.assertIn(how, ("none", "managed"), "turn %d" % turn)
            if how == "managed":
                self.assertTrue(self.home.ready("fake", now))
        r = self.run_manager("install", "--older", versions[3])
        self.assertEqual(r.returncode, 0, r.stderr)
        report = doctor.report(Home(self.root, self.records), deep=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.record()["version"], "1.3.0")
        with Engine(self.home).locked():
            pass   # 被杀的进程没有留下锁


if __name__ == "__main__":
    unittest.main()
