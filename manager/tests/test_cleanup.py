import errno
import os
import shutil
from unittest.mock import MagicMock, patch

from .helpers import Profile
from ruyi_manager import fsops, store


class Cleanup(Profile):
    REAL_START = ()

    def junction(self, path):
        target = self.base / "family"
        target.mkdir()
        (target / "photos").write_bytes(b"mine")
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(path))
            self.addCleanup(os.rmdir, path)
        else:
            path.symlink_to(target, target_is_directory=True)
            self.addCleanup(path.unlink)
        return target / "photos"

    def test_redirected_staging(self):
        self.home.claim()
        photo = self.junction(self.home.staging)
        self.engine.recover()
        self.assertTrue(photo.exists())

    def test_redirected_work_never_reaches_shell(self):
        self.engine.install(self.package())
        self.junction(self.home.work("fake"))
        with patch.object(self.engine, "recycle") as shell:
            result = self.engine.uninstall("fake", "all")
            shell.assert_not_called()
        self.assertTrue(result["workProblem"])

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

    def test_legacy_inventory(self):
        self.engine.install(self.package("1.0.0"))
        version = self.home.component("fake") / "1.0.0"
        (version / ".ruyi-files.json").unlink()
        self.engine.install(self.package("1.1.0"))
        self.engine.rollback("fake")
        self.assertEqual(self.record()["version"], "1.0.0")
        self.engine.uninstall("fake", "program")
        self.assertFalse(version.exists())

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
