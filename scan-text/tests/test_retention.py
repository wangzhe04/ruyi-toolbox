from unittest.mock import Mock, patch

import pytest

from ruyi_scan_text.server import Service


def test_batch_retention():
    service = Mock()
    service.studio.job.return_value = {"request": {}}
    service.studio.forget.return_value = "stays"
    service.ended.return_value = {"ok": True, "state": "done"}
    response = Service._clear(service, "id", {"state": "done"})
    assert not response["ok"] and response["code"] == "scan.text_kept"


def test_temporary_retention(tmp_path):
    service = Mock()
    service.studio.folder.return_value = tmp_path
    service.studio.job.return_value = {"request": {"temporary": True}}
    service.studio.vanish.return_value = False
    service.status.return_value = {"ok": True, "state": "done"}
    with patch("ruyi_scan_text.server.read", return_value={"pages": [{"page": 1}]}), patch("ruyi_scan_text.server.body", return_value="正文"):
        response = Service.read(service, {"id": "id"})
    assert "正文" in response["text"] and response["note"]
    assert response["deletionPending"]


@pytest.mark.parametrize("marker,output", [
    ("directory", "text/text.txt"), ("directory", None), ("nonempty", None),
    ("empty", "text/text.txt"), ("empty", "copy.tmp/text.txt"), ("empty", "log.jsonl"),
])
def test_missing_request_preserves_finished_scan(tmp_path, marker, output):
    from ruyi_scan_text.jobs import Studio

    studio = Studio(tmp_path)
    folder = studio.folder("a" * 32)
    folder.mkdir(parents=True)
    if output:
        result = folder / output
        result.parent.mkdir(exist_ok=True)
        result.write_bytes(b"finished")
    end = folder / "end.json"
    end.write_bytes(b'{"state":"done"}')
    spent = folder / "spent"
    if marker == "directory":
        spent.mkdir()
    else:
        spent.write_bytes(b"mine" if marker == "nonempty" else b"")
    studio.tidy()
    if output:
        assert result.read_bytes() == b"finished"
    assert end.read_bytes() == b'{"state":"done"}'
    assert spent.exists()


def test_invalid_marker_keeps_temporary_request_for_retry(tmp_path):
    from ruyi_scan_text.jobs import Studio

    studio = Studio(tmp_path)
    jid, _ = studio.accept({"temporary": True}, "")
    marker = studio.folder(jid) / "spent"
    marker.write_bytes(b"mine")
    assert not studio.vanish(jid)
    assert marker.read_bytes() == b"mine"
    assert studio.job(jid)["request"]["temporary"]


def test_retry_after_text_and_request_are_gone(tmp_path):
    from pathlib import Path
    from ruyi_scan_text.jobs import Studio

    studio = Studio(tmp_path)
    jid, _ = studio.accept({"temporary": True}, "")
    studio.finish(jid, {"state": "cancelled"})
    unlink = Path.unlink

    def locked(path, *args, **kwargs):
        if path.name == "end.json":
            raise PermissionError
        return unlink(path, *args, **kwargs)

    with patch.object(Path, "unlink", locked), patch("time.sleep"):
        assert not studio.vanish(jid)
    assert not studio.waiting()
    studio.tidy()
    assert not studio.folder(jid).exists()


def test_mixed_batch_keeps_finished_text_and_retries(tmp_path):
    from ruyi_scan_text.jobs import Studio

    studio = Studio(tmp_path)
    jid, _ = studio.accept({}, "")
    folder = studio.folder(jid)
    final = folder / "text" / "text.txt"
    partial = folder / "files" / "2" / "log.jsonl"
    for path in (final, partial):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"words")
    service = Mock(studio=studio)
    service.ended.return_value = {"ok": True, "state": "done"}
    with patch("ruyi_scan_text.jobs.remove_tree", return_value=False), patch("time.sleep"):
        assert Service._clear(service, jid, {"state": "done"})["code"] == "scan.text_kept"
    assert partial.is_file()
    assert Service._clear(service, jid, {"state": "done"})["ok"]
    assert not partial.exists()
    assert final.read_bytes() == b"words"
