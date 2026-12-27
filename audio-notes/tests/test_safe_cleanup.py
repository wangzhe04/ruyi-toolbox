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
