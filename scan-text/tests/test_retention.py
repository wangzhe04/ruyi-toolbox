from unittest.mock import Mock, patch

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
    with patch("ruyi_scan_text.server.read", return_value={"files": [{"number": 1, "name": "test.pdf"}]}):
        response = Service.read(service, {"id": "id"})
    assert response["text"] and response["note"]
    assert response["deletionPending"]
