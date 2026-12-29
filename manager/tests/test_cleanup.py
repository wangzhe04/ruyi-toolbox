import errno
import os
from pathlib import Path
import shutil
import stat
from unittest.mock import MagicMock, patch

from .helpers import Profile
from ruyi_manager import cleanup, fsops, store
from ruyi_manager.engine import Engine
from ruyi_manager.home import Home


class Cleanup(Profile):
    REAL_START = ()

    def redirect(self, path, target):
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(path))
            self.addCleanup(os.rmdir, path)
        else:
            path.symlink_to(target, target_is_directory=True)
            self.addCleanup(path.unlink)

    def junction(self, path):
        target = self.base / "family"
        target.mkdir()
        (target / "photos").write_bytes(b"mine")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.redirect(path, target)
        return target / "photos"

    def test_whole_toolbox_moved(self):
        self.engine.install(self.package())
        relocated = self.base / "移动后"
        self.root.rename(relocated)
        self.redirect(self.root, relocated)
        with patch.dict(os.environ):
            os.environ.pop("RUYI_TOOLBOX_ROOT")
            moved = Home(records=self.records)
        self.assertEqual(moved.current("fake"), ("managed", "1.0.0"))
        self.assertTrue(moved.as_registered("fake", "1.0.0"))
        engine = Engine(moved, recycle=self.recycle)
        with engine.locked(), self.assertRaisesRegex(fsops.ManagerError, "另一个"):
            with Engine(Home(relocated, self.records)).locked():
                self.fail("both windows acquired the same lock")
        engine.install(self.package("1.1.0"))
        engine.rollback("fake")
        self.assertEqual(self.record()["version"], "1.0.0")
        work = moved.work("fake")
        work.mkdir(parents=True)
        (work / "file").write_bytes(b"test")
        self.assertFalse(engine.uninstall("fake", "all")["workProblem"])
        self.assertFalse((relocated / "components/fake").exists())
        self.assertEqual(len(self.recycled), 1)

    def test_work_folder_moved_through_a_junction(self):
        self.home.claim()
        target = self.base / "另一个盘" / "work"
        target.mkdir(parents=True)
        self.redirect(self.root / "work", target)
        self.engine.install(self.package("1.0.0", kind="mcp"))
        self.assertTrue((target / "fake").is_dir())
        self.assertEqual(self.record()["hyperlink"]["studio"], str(self.home.work("fake")))
        self.engine.install(self.package("1.1.0", kind="mcp"))
        self.assertEqual(self.record()["version"], "1.1.0")
        self.assertTrue((target / "fake").is_dir())

    def test_settings_folder_moved_through_a_junction(self):
        real = self.base / "另一个盘" / ".ruyi-toolbox"
        real.mkdir(parents=True)
        old = self.base / "用户目录" / ".ruyi-toolbox"
        old.parent.mkdir(parents=True)
        self.redirect(old, real)
        with patch.dict(os.environ, RUYI_TOOLBOX_HOME=str(old), RUYI_TOOLBOX_COMPONENTS_DIR="", RUYI_TOOLBOX_ROOT=str(self.root)):
            home = Home()
            self.assertEqual(home.records, real / "components")
            engine = Engine(home, recycle=self.recycle)
            record = real / "components/fake.json"
            engine.install(self.package("1.0.0"))
            self.assertEqual(fsops.read_json(record)["version"], "1.0.0")
            engine.install(self.package("1.1.0"))
            self.assertEqual(fsops.read_json(record)["version"], "1.1.0")
            engine.rollback("fake")
            self.assertEqual(fsops.read_json(record)["version"], "1.0.0")
            engine.uninstall("fake", "program")
            self.assertFalse(record.exists())

    def test_registrations_folder_moved_through_a_junction(self):
        real = self.base / "另一个盘" / "registrations"
        real.mkdir(parents=True)
        old = self.base / "用户目录" / "components"
        old.parent.mkdir(parents=True)
        self.redirect(old, real)
        with patch.dict(os.environ, RUYI_TOOLBOX_HOME=str(old.parent), RUYI_TOOLBOX_COMPONENTS_DIR=str(old), RUYI_TOOLBOX_ROOT=str(self.root)):
            home = Home()
            self.assertEqual(home.records, real)
            engine = Engine(home, recycle=self.recycle)
            engine.install(self.package("1.0.0"))
            self.assertTrue((real / "fake.json").is_file())
            engine.uninstall("fake", "program")
            self.assertFalse((real / "fake.json").exists())

    def test_unrelated_junction_before_toolbox_is_kept(self):
        shared = self.base / "shared"
        shared.mkdir()
        self.root.mkdir(parents=True)
        (self.root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
        record = self.root / "asr-shim.json"
        record.write_bytes(b"mine")
        self.redirect(self.base / "prefs", shared)
        self.redirect(shared / "components", self.root)
        home = Home(self.root, self.base / "prefs/components")
        with self.assertRaises(fsops.ManagerError) as caught:
            Engine(home).uninstall("asr-shim", "registration")
        self.assertEqual(caught.exception.code, "unsafe_path")
        self.assertEqual(record.read_bytes(), b"mine")
        self.assertNotIn("removing", home.state("asr-shim"))

    def test_registration_inside_moved_toolbox(self):
        self.check_moved_registration(installed=False)

    def test_installed_manager_with_moved_registration(self):
        self.check_moved_registration(installed=True)

    def check_moved_registration(self, installed):
        with patch.dict(os.environ, RUYI_TOOLBOX_HOME=str(self.root / "registry"), RUYI_TOOLBOX_COMPONENTS_DIR=""):
            Engine(Home()).install(self.package())
            os.environ.pop("RUYI_TOOLBOX_ROOT")
            relocated = self.base / "moved"
            self.root.rename(relocated)
            self.redirect(self.root, relocated)
            if installed:
                launcher = self.root / "manager/1.0.0/app/ruyi_manager/home.py"
                launcher.parent.mkdir(parents=True)
                launcher.touch()
                mocked = patch("ruyi_manager.home.__file__", str(launcher))
                mocked.start()
                self.addCleanup(mocked.stop)
            Engine(Home()).install(self.package("1.1.0"))
            record = relocated / "registry/components/fake.json"
            self.assertEqual(fsops.read_json(record)["run"]["cwd"], str(relocated / "components/fake/1.1.0"))
            Engine(Home()).uninstall("fake", "program")
            self.assertFalse(record.exists())

            photo = self.junction(relocated / "registry/other")
            nested = Home(relocated, self.root / "registry/other")
            with self.assertRaises(fsops.ManagerError) as caught:
                nested.forget("fake")
            self.assertEqual(caught.exception.code, "unsafe_path")
            self.assertTrue(photo.is_file())

    def test_generated_bytecode_does_not_prevent_removal(self):
        self.engine.install(self.package())
        cache = self.home.component("fake") / "1.0.0/app/fake/__pycache__"
        cache.mkdir()
        (cache / "__init__.cpython-312.pyc").write_bytes(b"cache")
        self.engine.uninstall("fake", "program")
        self.assertFalse(cache.exists())

    def test_link_inside_owned_tree_is_not_followed(self):
        self.engine.install(self.package())
        version = self.home.component("fake") / "1.0.0"
        photo = self.junction(version / "app/linked")
        self.assertFalse(self.engine._discard(version))
        self.assertTrue(photo.exists())
        self.assertTrue((version / "start.py").exists())

    def test_redirected_staging(self):
        self.home.claim()
        photo = self.junction(self.home.staging)
        self.engine.recover()
        self.assertTrue(photo.exists())

    def test_clean_reports_retained_staging_without_downloads(self):
        from ruyi_manager.__main__ import main

        self.home.claim()
        self.home.staging.mkdir()
        extra = self.home.staging / "personal.txt"
        extra.touch()
        with patch("ruyi_manager.__main__.Home", return_value=self.home), patch("sys.stdout"), patch("sys.stderr"):
            self.assertEqual(main(["clean"]), 1)
            self.assertTrue(extra.is_file())
            extra.unlink()
            self.assertEqual(main(["clean"]), 0)

    def test_redirected_work_never_reaches_shell(self):
        self.engine.install(self.package())
        self.junction(self.home.work("fake"))
        with patch.object(self.engine, "recycle") as shell:
            result = self.engine.uninstall("fake", "all")
            shell.assert_not_called()
        self.assertTrue(result["workProblem"])

    def test_failed_offline_upgrade_leaves_streaming_intact(self):
        from .helpers import MODEL, manifest, row

        m = manifest()
        m["models"].append({"id": "offline", "name": "整句", "optional": True, "files": {"model.bin": row(MODEL)}, "urls": []})
        m["licences"].append({"part": "weights", "name": "offline", "licence": "MIT", "source": "https://example.com/o", "model": "offline"})
        m["register"]["provides"] = [{"type": "asr-stream", "model": "zipformer"},
                                     {"type": "asr", "model": "sensevoice", "when": "offline"}]
        self.engine.install(self.package(m=m, models=["tiny-model"]))
        before = self.record()
        with patch.object(self.engine, "_check", side_effect=fsops.ManagerError("doctor_failed", "offline")):
            with self.assertRaises(fsops.ManagerError):
                self.engine.install(self.package(m=m))
        self.assertEqual(self.record(), before)
        self.assertTrue(self.home.as_registered("fake", "1.0.0"))
        self.engine.install(self.package(m=m))
        self.assertEqual(len(self.record()["provides"]), 2)
        self.engine.rollback("fake")
        self.assertEqual(self.record()["provides"], before["provides"])

    def test_foreign_files_survive(self):
        self.engine.install(self.package())
        files = [self.home.staging / "1" / "photos", self.home.staging / "backup.zip",
                 self.home.downloads / "mine.part", self.home.component("fake") / "personal",
                 self.home.component("fake") / "2.0.0" / "photos", self.home.component("fake") / "1.0.0" / "extra"]
        for file in files:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"mine")
        self.engine.recover()
        self.engine.clean()
        try:
            self.engine.uninstall("fake", "program")
        except fsops.ManagerError:
            pass
        self.assertEqual([p for p in files if not p.exists()], [])

    def test_mounted_descendant(self):
        folder = self.base / "owned"
        folder.mkdir()
        photo = folder / "mounted" / "photo"
        photo.parent.mkdir()
        photo.write_bytes(b"mine")
        with patch("os.path.ismount", side_effect=lambda p: str(p).endswith("mounted")):
            self.assertFalse(fsops.remove_tree(folder))
        self.assertTrue(photo.exists())

    def test_discard_pending(self):
        self.engine.install(self.package())
        with patch("ruyi_manager.engine.remove_tree", return_value=False), patch("ruyi_manager.engine.step") as event:
            self.assertFalse(self.engine._discard(self.home.component("fake") / "1.0.0"))
            self.assertNotIn(("discard:gone",), [c.args for c in event.call_args_list])

    def test_locked_download(self):
        self.home.claim()
        self.home.downloads.mkdir()
        file = self.home.downloads / ("a" * 64 + ".part")
        (file.parent / ("." + "a" * 64 + ".ruyi-download")).touch()
        file.write_bytes(b"mine")
        with patch.object(shutil, "rmtree"), patch.object(os, "unlink", side_effect=PermissionError):
            self.assertEqual(self.engine.clean(), 0)
        self.assertTrue(file.exists())
        self.assertTrue(self.engine.pending)
        self.assertEqual(self.engine.clean(), 4)

    def test_disk_full_is_not_retried(self):
        self.home.claim()
        self.home.downloads.mkdir()
        model = {"files": {"m": [4, "b" * 64]}, "urls": ["https://example.invalid/{file}"]}
        answer = MagicMock()
        answer.headers = {"Content-Length": "4"}
        answer.read1.return_value = b"data"
        original = open

        def full(path, *args, **kw):
            if str(path).endswith(".part"):
                raise OSError(errno.ENOSPC, "full")
            return original(path, *args, **kw)

        with patch.object(store, "fetch") as fetch, patch("builtins.open", full):
            fetch.return_value.__enter__.return_value = answer
            with self.assertRaises(fsops.ManagerError) as error:
                store.download(self.home, model, "m", store.Report())
        self.assertEqual((fetch.call_count, error.exception.code), (1, "disk_full"))
        self.assertIn(str(self.home.downloads), str(error.exception))

    def test_reused_python_is_in_the_inventory(self):
        from .helpers import row
        self.home.claim()
        runtime = self.home.root / "manager" / "1.0.0" / "python"
        runtime.mkdir(parents=True)
        (runtime / "python.exe").write_bytes(b"exe")
        fsops.write_json(runtime / "python.json", {"version": "3.12.10", "files": {"python.exe": row(b"exe")}}, "listing")
        with patch.dict(os.environ, RUYI_MANAGER_PYTHON_SOURCE=str(self.base / "empty")):
            os.environ.pop("RUYI_MANAGER_TEST_PYTHON")
            self.engine.install(self.package())
            self.engine.uninstall("fake", "program")
        self.assertFalse(self.home.component("fake").exists())
        self.assertTrue((runtime / "python.exe").exists())

    def test_legacy_inventory(self):
        self.engine.install(self.package("1.0.0"))
        version = self.home.component("fake") / "1.0.0"
        (version / ".ruyi-files.json").unlink()
        self.engine.install(self.package("1.1.0"))
        self.engine.rollback("fake")
        self.assertEqual(self.record()["version"], "1.0.0")
        self.engine.uninstall("fake", "program")
        self.assertFalse(version.exists())

    def test_cancelled_and_interrupted_jobs_can_be_recycled(self):
        for cid in ("scan-text", "audio-notes"):
            work = self.home.work(cid)
            job = work / "jobs" / ("a" * 32)
            job.mkdir(parents=True)
            for name in ("job.json", "cancel", "end.json", ".progress.json.32.tmp"):
                (job / name).touch()
            if cid == "scan-text":
                part = job / "files" / "1"
                (part / "copy.tmp").mkdir(parents=True)
                (part / "copy.tmp/searchable.layer").touch()
                (part / "copying").touch()
                (part / "skip").touch()
            self.assertTrue(fsops._known_work(work))
            (job / "personal.pdf").touch()
            self.assertFalse(fsops._known_work(work))

    def test_unrelated_work_is_not_recycled(self):
        work = self.home.work("audio-notes")
        work.mkdir(parents=True)
        (work / "photos.zip").write_bytes(b"mine")
        self.assertTrue(fsops.recycle_problem(work))

    def test_pending_after_partial_clean(self):
        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        for sha in ("a" * 64, "b" * 64):
            (folder / ("." + sha + ".ruyi-download")).touch()
            (folder / (sha + ".part")).write_bytes(b"part")
        original = os.unlink

        def locked(path):
            if str(path).endswith("b.part"):
                raise PermissionError
            original(path)

        with patch.object(os, "unlink", locked):
            self.assertEqual(self.engine.clean(), 4)
        self.assertTrue(self.engine.pending)

    def test_legacy_partial_does_not_block_an_update(self):
        from .helpers import row
        self.home.claim()
        self.home.downloads.mkdir()
        data = b"sample"
        size, sha = row(data)
        legacy = self.home.downloads / (sha + ".part")
        legacy.write_bytes(b"unknown")
        model = {"files": {"m": (size, sha)}, "urls": ["https://example.invalid/{file}"]}
        with patch.object(store, "fetch") as fetch:
            answer = fetch.return_value.__enter__.return_value
            answer.headers = {"Content-Length": str(size)}
            answer.read1.return_value = data
            got = store.download(self.home, model, "m", store.Report())
        self.assertEqual(got.read_bytes(), data)
        store.forget_downloads(self.home, model)
        self.assertFalse(got.exists())
        self.assertEqual(legacy.read_bytes(), b"unknown")

    def test_resume_from_a_partial_without_a_marker(self):
        from .helpers import row
        self.home.claim()
        self.home.downloads.mkdir()
        data = b"sample"
        size, sha = row(data)
        partial = self.home.downloads / (sha + ".part")
        partial.write_bytes(data[:2])
        model = {"files": {"m": (size, sha)}, "urls": ["https://example.invalid/{file}"]}
        with patch.object(store, "fetch") as fetch:
            answer = fetch.return_value.__enter__.return_value
            answer.status = 206
            answer.headers = {"Content-Length": "4"}
            answer.read1.side_effect = [b"m", TimeoutError(), b"ple"]
            second = MagicMock()
            second.__enter__.return_value = answer
            def respond(request):
                answer.headers = {"Content-Length": str(size - int(request.get_header("Range")[6:-1]))}
                return second
            fetch.side_effect = respond
            got = store.download(self.home, model, "m", store.Report())
        self.assertEqual([r.args[0].get_header("Range") for r in fetch.call_args_list], ["bytes=2-", "bytes=3-"])
        self.assertEqual(got.read_bytes(), data)
        store.forget_downloads(self.home, model)
        self.assertEqual(partial.read_bytes(), data[:2])

    def test_resumed_download_cannot_replace_partial_after_disk_failure(self):
        from .helpers import row
        self.home.claim()
        self.home.downloads.mkdir()
        data = b"sample"
        size, sha = row(data)
        partial = self.home.downloads / (sha + ".part")
        partial.write_bytes(b"sa")
        (self.home.downloads / ("." + sha + ".ruyi-download")).touch()
        model = {"files": {"m": (size, sha)}, "urls": ["https://example.invalid/{file}"]}
        with patch.object(store, "fetch") as fetch, patch.object(os, "fsync", side_effect=OSError(errno.ENOSPC, "full")):
            answer = fetch.return_value.__enter__.return_value
            answer.status = 200
            answer.headers = {"Content-Length": str(size)}
            answer.read1.return_value = data
            with self.assertRaises(fsops.ManagerError) as error:
                store.download(self.home, model, "m", store.Report())
        self.assertEqual(error.exception.code, "disk_full")
        self.assertEqual(partial.read_bytes(), b"sa")

    def test_marker_interrupted_mid_write_leaves_none_or_whole(self):
        from ruyi_manager.__main__ import main

        self.home.claim()
        real_open = open

        class Cut(BaseException):
            pass

        class HalfStream:
            def __init__(self, stream):
                self.stream = stream

            def write(self, data):
                self.stream.write(data[:max(1, len(data) // 2)])
                raise Cut()

            def __getattr__(self, name):
                return getattr(self.stream, name)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.stream.close()

        def half_open(file, mode="r", *args, **kw):
            stream = real_open(file, mode, *args, **kw)
            if mode[:1] in ("w", "x") and str(file).endswith((".ruyi-files.json", ".ruyi-files.json.ruyi-manager.tmp")):
                return HalfStream(stream)
            return stream

        with patch("builtins.open", half_open), self.assertRaises(Cut):
            cleanup.stage(self.home, ["start.py"])
        left = list(self.home.staging.iterdir())
        self.assertEqual(len(left), 1)
        marker = left[0] / ".ruyi-files.json"
        if marker.exists():
            saved = fsops.read_json(marker)
            self.assertIsInstance(saved, dict)
            self.assertIsInstance(saved.get("files"), list)
        (self.home.staging / "8").mkdir()   # mkdir 之后、写标记之前就断了电
        with patch("ruyi_manager.__main__.Home", return_value=self.home), patch("sys.stdout"), patch("sys.stderr"):
            self.assertEqual(main(["clean"]), 0)
        self.assertEqual(list(self.home.staging.iterdir()), [])

    def test_corrupt_marker_in_version_folder_does_not_block_uninstall(self):
        self.engine.install(self.package("1.0.0"))
        version = self.home.component("fake") / "1.0.0"
        (version / ".ruyi-files.json").write_bytes(b'{"manager": 1, "files": ["sta')
        self.engine.uninstall("fake", "program")
        self.assertIsNone(self.record())
        self.assertFalse(self.home.component("fake").exists())
        self.assertEqual(list(self.home.staging.iterdir()) if self.home.staging.exists() else [], [])

        self.engine.install(self.package("1.0.0"))
        (version / ".ruyi-files.json").write_bytes(b'{"manager": 1, "files": [')
        self.home.forget("fake")
        self.home.save_state("fake", {"removing": "program", "unregistered": True}, "state.removing")
        with self.engine.locked():
            self.engine.recover()
        self.assertFalse(self.home.component("fake").exists())
        self.assertFalse(self.engine.pending)

    def test_clean_removes_legacy_015_downloads(self):
        from ruyi_manager.__main__ import main

        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        sha_a, sha_b, sha_c = "a" * 64, "b" * 64, "c" * 64
        files = {sha_a + ".part": b"12345", sha_a + ".whole": b"123", sha_b: b"123456",
                 sha_c + ".ruyi.part": b"12", sha_c + ".ruyi.whole": b"x"}
        for name, data in files.items():
            (folder / name).write_bytes(data)
        with patch("ruyi_manager.__main__.Home", return_value=self.home), patch("sys.stdout"), patch("sys.stderr"):
            self.assertEqual(main(["clean"]), 0)
        self.assertFalse(folder.exists())

    def test_clean_keeps_other_names_and_links(self):
        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        sha_keep, sha_link, sha_old = "d" * 64, "1" * 64, "2" * 64
        keep = [folder / "mine.part", folder / (sha_keep.upper() + ".part"), folder / ("e" * 63 + ".part"),
                folder / (sha_keep + ".part.bak"), folder / (sha_keep + ".ruyi.part.tmp")]
        for path in keep:
            path.write_bytes(b"mine")
        photo = self.junction(folder / (sha_link + ".part"))
        (folder / (sha_old + ".part")).write_bytes(b"123456")
        with self.engine.locked():
            self.assertEqual(self.engine.clean(), 6)
        self.assertTrue(self.engine.pending)
        self.assertTrue(all(p.read_bytes() == b"mine" for p in keep))
        self.assertTrue((folder / (sha_link + ".part")).is_dir())
        self.assertTrue(photo.exists() and photo.read_bytes() == b"mine")

    def test_rebuilt_marker_never_truncates_hard_linked_draft(self):
        self.engine.install(self.package("1.0.0"))
        version = self.home.component("fake") / "1.0.0"
        (version / cleanup.MARKER).write_bytes(b'{"manager": 1, "files": [')
        victim = self.base / "important.txt"
        victim.write_bytes(b"precious user bytes")
        os.link(victim, version / cleanup.DRAFT)

        real_rename = os.rename
        norm = lambda p: os.path.normpath(str(p).removeprefix("\\\\?\\"))

        def refuse_folder_rename(src, dst, *args, **kwargs):
            if norm(src) == norm(version):
                raise PermissionError(13, "folder busy")
            return real_rename(src, dst, *args, **kwargs)

        with patch("os.rename", side_effect=refuse_folder_rename):
            self.assertFalse(self.engine._discard(version))
        self.assertEqual(victim.read_bytes(), b"precious user bytes")

        self.assertTrue(self.engine._discard(version))
        self.assertFalse(version.exists())
        self.assertEqual(victim.read_bytes(), b"precious user bytes")

    def test_rebuilt_marker_rejects_multiply_linked_target_before_chmod(self):
        folder = self.base / "shared-marker"
        folder.mkdir()
        victim = self.base / "victim.txt"
        victim.write_bytes(b"keep my mode and bytes")
        os.chmod(victim, stat.S_IREAD)
        self.addCleanup(os.chmod, victim, stat.S_IWRITE | stat.S_IREAD)
        os.link(victim, folder / cleanup.MARKER)

        with self.assertRaises(OSError):
            cleanup.mark(folder, ["start.py"])
        self.assertEqual(victim.read_bytes(), b"keep my mode and bytes")
        self.assertEqual(victim.stat().st_mode & stat.S_IWUSR, 0)

    def test_legacy_cleanup_deletes_only_enumerated_valid_entries(self):
        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        upper_part = folder / ("A" * 64 + ".part")
        lower_whole = folder / ("a" * 64 + ".whole")
        upper_part.write_bytes(b"0123456789")
        lower_whole.write_bytes(b"123456")

        with patch.object(store, "clear_download", wraps=store.clear_download) as clear:
            self.assertEqual(store.clear_legacy_downloads(self.home), 6)
        clear.assert_not_called()
        self.assertTrue(upper_part.exists())
        self.assertEqual(upper_part.read_bytes(), b"0123456789")
        self.assertFalse(lower_whole.exists())

    def test_marked_cleanup_leaves_a_file_whose_name_differs_only_in_case(self):
        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        sha = "a" * 64
        (folder / ("." + sha + ".ruyi-download")).touch()
        (folder / (sha + ".part")).mkdir()
        other = folder / (sha.upper() + ".whole")
        other.write_bytes(b"mine")
        self.assertEqual(store.clear_download(self.home, sha), 0)
        self.assertEqual(other.read_bytes(), b"mine")

    def test_a_file_that_lives_on_under_another_name_frees_nothing(self):
        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        sha = "b" * 64
        (folder / ("." + sha + ".ruyi-download")).touch()
        (folder / (sha + ".part")).write_bytes(b"12345678")
        os.link(folder / (sha + ".part"), self.base / "second-name.bin")
        self.assertEqual(store.clear_download(self.home, sha), 0)
        self.assertEqual((self.base / "second-name.bin").read_bytes(), b"12345678")

    def test_download_cleanup_ignores_linked_locked_and_shared_siblings(self):
        self.home.claim()
        folder = self.home.downloads
        folder.mkdir()
        junction_part = folder / ("1" * 64 + ".part")
        photo = self.junction(junction_part)
        whole1 = folder / ("1" * 64 + ".whole")
        whole1.write_bytes(b"1234")

        shared_part = folder / ("2" * 64 + ".part")
        shared_part.write_bytes(b"123456")
        other_link = self.base / "other-link.bin"
        os.link(shared_part, other_link)

        locked_part = folder / ("3" * 64 + ".part")
        locked_part.write_bytes(b"xx")
        whole3 = folder / ("3" * 64 + ".whole")
        whole3.write_bytes(b"123")

        marked = "4" * 64
        (folder / ("." + marked + ".ruyi-download")).touch()
        m_part = folder / (marked + ".part")
        target_dir = self.base / "linked-dir"
        target_dir.mkdir()
        (target_dir / "photo").write_bytes(b"mine")
        self.redirect(m_part, target_dir)
        m_whole = folder / (marked + ".whole")
        m_whole.write_bytes(b"ab")

        real_unlink = os.unlink

        def unlink_with_lock(path, *args, **kwargs):
            if str(path).endswith("3" * 64 + ".part"):
                raise PermissionError(13, "locked")
            return real_unlink(path, *args, **kwargs)

        with patch.object(os, "unlink", side_effect=unlink_with_lock), self.engine.locked():
            self.assertEqual(self.engine.clean(), 9)
        self.assertTrue(self.engine.pending)

        self.assertTrue(junction_part.is_dir())
        self.assertTrue(photo.exists() and photo.read_bytes() == b"mine")
        self.assertFalse(whole1.exists())

        self.assertTrue(shared_part.exists())
        self.assertEqual(other_link.read_bytes(), b"123456")

        self.assertTrue(locked_part.exists())
        self.assertFalse(whole3.exists())

        self.assertTrue(m_part.is_dir())
        self.assertEqual((target_dir / "photo").read_bytes(), b"mine")
        self.assertFalse(m_whole.exists())

    def test_unreadable_staging_folder_does_not_block_later_folders(self):
        self.home.claim()
        staging = self.home.staging
        one = staging / "1"
        one.mkdir(parents=True)
        (one / cleanup.DRAFT).write_bytes(b"half")
        two = staging / "2"
        two.mkdir()
        (two / cleanup.MARKER).write_bytes(b'{"manager": 1, "files": []')
        three = cleanup.stage(self.home, ["start.py"])
        self.assertEqual(three.name, "3")
        (three / "start.py").write_bytes(b"code")

        real_iterdir = Path.iterdir

        def maybe_denied(path):
            if os.path.normpath(str(path)) == os.path.normpath(str(one)):
                raise PermissionError(13, "cannot list")
            return real_iterdir(path)

        with patch.object(Path, "iterdir", maybe_denied):
            for _ in range(2):
                with self.engine.locked():
                    self.engine.recover()
        self.assertTrue(one.exists())
        self.assertFalse(two.exists())
        self.assertFalse(three.exists())
        self.assertEqual(self.engine._staging_pending, str(staging))

    def test_menu_and_readmes_disclose_cached_model_removal(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from ruyi_manager.__main__ import menu

        self.home.claim()
        out = StringIO()
        with patch("ruyi_manager.__main__.ask", side_effect=["5", "0"]), redirect_stdout(out):
            self.assertEqual(menu(self.engine), 0)
        text = out.getvalue()
        self.assertNotIn("5 清理没下完的文件", text)
        self.assertIn("清理下载缓存", text)
        self.assertIn("已经下好", text)
        self.assertIn("重新下载", text)

        root = Path(__file__).resolve().parents[1]
        zh = (root / "README.md").read_text(encoding="utf-8")
        en = (root / "README_EN.md").read_text(encoding="utf-8")
        self.assertIn("已经下好", zh)
        self.assertIn("重新下载", zh)
        self.assertIn("completed model files", en)
        self.assertIn("download the models again", en)
