import os
from unittest.mock import patch

from ruyi_audio_notes.jobs import Studio


def test_only_job_outputs_are_removed(tmp_path):
    studio = Studio(tmp_path)
    jid = "a" * 32
    folder = studio.folder(jid) / "notes"
    folder.mkdir(parents=True)
    photo = folder / "photo.jpg"
    photo.write_bytes(b"private")
    with patch("time.sleep"):
        assert not studio._erase(jid, ["notes"])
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
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(folder))
    else:
        folder.symlink_to(target, target_is_directory=True)
    try:
        with patch("time.sleep"):
            assert not studio._erase(jid, ["log.jsonl"])
        assert photo.exists()
    finally:
        os.rmdir(folder) if os.name == "nt" else folder.unlink()


def test_whole_toolbox_moved(tmp_path):
    root = tmp_path / "moved"
    root.mkdir()
    (root / "ruyi-toolbox.json").write_text('{"schema":1,"app":"ruyi-manager"}')
    link = tmp_path / "toolbox"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(root), str(link))
    else:
        link.symlink_to(root, target_is_directory=True)
    try:
        studio = Studio(link / "work" / "audio-notes")
        jid = "c" * 32
        log = studio.folder(jid) / "log.jsonl"
        log.parent.mkdir(parents=True)
        log.write_bytes(b"words")
        with patch("time.sleep"):
            assert studio.forget(jid, {"state": "failed"}) == "gone"
        assert not log.exists()
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_cleanup_preserves_a_file_with_an_output_directory_name(tmp_path):
    studio = Studio(tmp_path)
    jid = "d" * 32
    other = studio.folder(jid) / "notes"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"personal")
    with patch("time.sleep"):
        assert studio.forget(jid, {"state": "failed"}) == "stays"
    assert other.read_bytes() == b"personal"
