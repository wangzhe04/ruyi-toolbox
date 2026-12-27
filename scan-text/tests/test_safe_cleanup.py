from contextlib import contextmanager
import os
from unittest.mock import patch

from ruyi_scan_text.cleanup import remove_tree
from ruyi_scan_text.jobs import Studio
from ruyi_scan_text.server import Service


@contextmanager
def redirect(link, target):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    try:
        yield
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_only_job_outputs_are_removed(tmp_path):
    studio = Studio(tmp_path)
    jid = "a" * 32
    folder = studio.folder(jid) / "text"
    folder.mkdir(parents=True)
    photo = folder / "photo.jpg"
    photo.write_bytes(b"private")
    with patch("time.sleep"):
        assert not studio._erase(jid, ["text"])
    assert photo.exists()


def test_redirected_job(tmp_path):
    studio = Studio(tmp_path)
    jid = "b" * 32
    folder = studio.folder(jid)
    folder.parent.mkdir()
    target = tmp_path / "family"
    target.mkdir()
    photo = target / "log.jsonl"
    photo.write_bytes(b"private")
    with redirect(folder, target):
        (target / "job.json").write_text('{"created": 0, "request": {}}')
        other, _ = studio.accept({}, "")
        service = Service(studio)
        with patch.object(service, "wake") as wake:
            assert studio.waiting() == [other]
            result = service.status({"id": jid})
            assert not result["ok"] and result["code"] == "scan.unsafe_path"
            wake.assert_not_called()
        with patch("time.sleep"):
            assert not studio._erase(jid, ["log.jsonl"])
        assert photo.exists()


def test_whole_toolbox_moved(tmp_path):
    root = tmp_path / "moved"
    root.mkdir()
    (root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
    link = tmp_path / "toolbox"
    with redirect(link, root):
        studio = Studio(link / "work" / "scan-text")
        jid = "c" * 32
        log = studio.folder(jid) / "log.jsonl"
        log.parent.mkdir(parents=True)
        log.write_bytes(b"words")
        with patch("time.sleep"):
            assert studio.forget(jid, {"state": "failed"}) == "gone"
        assert not log.exists()


def test_work_folder_moved_to_another_place(tmp_path):
    root = tmp_path / "moved"
    root.mkdir()
    (root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
    target = tmp_path / "别的盘" / "work"
    target.mkdir(parents=True)
    profile = target / "scan-text"
    profile.mkdir()
    with redirect(root / "work", target):
        studio = Studio(root / "work" / "scan-text")
        assert studio.root == profile.resolve()
        jid, _new = studio.accept({}, "")
        folder = studio.folder(jid)
        assert folder.parent == profile.resolve() / "jobs" and folder.is_dir()
        assert studio.job(jid)["id"] == jid
        (folder / "text").mkdir()
        (folder / "text" / "text.txt").write_bytes(b"words")
        with patch("time.sleep"):
            assert studio.forget(jid, {"state": "failed"}) == "gone"
        assert not (folder / "text").exists()


def test_component_work_folder_moved_to_another_place(tmp_path):
    root = tmp_path / "moved"
    (root / "work").mkdir(parents=True)
    (root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
    target = tmp_path / "别的盘" / "scan-text"
    target.mkdir(parents=True)
    with redirect(root / "work" / "scan-text", target):
        studio = Studio(root / "work" / "scan-text")
        assert studio.root == target.resolve()
        jid, _new = studio.accept({}, "")
        folder = studio.folder(jid)
        assert folder.parent == target.resolve() / "jobs" and folder.is_dir()
        assert studio.job(jid)["id"] == jid


def test_cleanup_preserves_a_file_with_an_output_directory_name(tmp_path):
    studio = Studio(tmp_path)
    jid = "d" * 32
    other = studio.folder(jid) / "text"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"personal")
    with patch("time.sleep"):
        assert studio.forget(jid, {"state": "failed"}) == "stays"
    assert other.read_bytes() == b"personal"


def test_cancel_reports_unrelated_file_and_stops_retrying(tmp_path):
    studio = Studio(tmp_path)
    service = Service(studio)
    jid, _ = studio.accept({}, "")
    folder = studio.folder(jid)
    (folder / "cancel").touch()
    extra = folder / "text.tmp" / "personal.txt"
    extra.parent.mkdir()
    extra.write_bytes(b"mine")
    with patch("time.sleep") as sleep, patch.object(service, "wake"):
        assert not studio.drop(jid)
        assert jid not in studio.waiting()
        sleep.assert_not_called()
        for action in (service.status, service.cancel):
            result = action({"id": jid})
            assert not result["ok"] and result["code"] == "scan.cleanup_blocked"
            assert "text.tmp" in result["error"]
        assert extra.read_bytes() == b"mine"
        extra.rename(tmp_path / extra.name)
        assert service.cancel({"id": jid})["state"] == "cancelled"
        assert service.status({"id": jid})["state"] == "cancelled"


def test_cancel_reports_directory_in_log_position(tmp_path):
    studio = Studio(tmp_path)
    jid, _ = studio.accept({}, "")
    folder = studio.folder(jid)
    (folder / "cancel").touch()
    log = folder / "log.jsonl"
    log.mkdir()
    extra = log / "personal.txt"
    extra.write_bytes(b"mine")
    with patch("time.sleep") as sleep:
        assert not studio.drop(jid)
        assert jid not in studio.waiting()
        sleep.assert_not_called()
    assert studio.end(jid)["code"] == "cleanup_blocked"
    assert "log.jsonl" in studio.end(jid)["error"]
    assert extra.read_bytes() == b"mine"


def test_cancel_preserves_a_redirected_output(tmp_path):
    studio = Studio(tmp_path)
    jid, _ = studio.accept({}, "")
    folder = studio.folder(jid)
    (folder / "cancel").touch()
    target = tmp_path / "other"
    target.mkdir()
    output = target / "text.txt"
    output.write_bytes(b"mine")
    link = folder / "text.tmp"
    with redirect(link, target):
        with patch("time.sleep") as sleep:
            assert not studio.drop(jid)
            assert not studio.waiting()
            sleep.assert_not_called()
        assert studio.end(jid)["code"] == "cleanup_blocked"
        assert output.read_bytes() == b"mine"


def test_cancel_retries_a_locked_output(tmp_path):
    studio = Studio(tmp_path)
    jid, _ = studio.accept({}, "")
    folder = studio.folder(jid)
    (folder / "cancel").touch()
    output = folder / "text.tmp" / "text.txt"
    output.parent.mkdir()
    output.write_bytes(b"words")
    with patch("time.sleep"), patch.object(type(output), "unlink", side_effect=PermissionError):
        assert not studio.drop(jid)
        assert studio.waiting() == [jid]
    assert studio.drop(jid)
    assert not output.exists()


def test_a_job_with_table_drafts_is_removed_completely(tmp_path):
    studio, jid = Studio(tmp_path), "e" * 32
    folder = studio.folder(jid)
    for place, name in ((folder / "text", "tables-draft-2.xlsx"), (folder / "files" / "2" / "text", "tables-draft.xlsx"), (folder / "copy.tmp", "tables-draft.xlsx"),
                        (folder / "files" / "2", "making-tables-draft"), (folder, "making-searchable"), (folder, "making-tables-draft"), (folder, "spent")):
        place.mkdir(parents=True, exist_ok=True)
        (place / name).write_bytes(b"" if name == "spent" else b"x")
    (folder / "job.json").write_text("{}")
    with patch("time.sleep"):
        assert studio._erase(jid, ("log.jsonl", "text", "text.tmp", "copy.tmp", "files")) and studio._erase(jid, ("job.json",))
    assert remove_tree(folder) and not folder.exists()


def test_a_workbook_of_a_person_keeps_its_folder(tmp_path):
    folder = Studio(tmp_path).folder("f" * 32) / "text"
    folder.mkdir(parents=True)
    own = folder / "tables-draft-final.xlsx"
    own.write_bytes(b"private")
    assert not remove_tree(folder)
    assert own.exists()
