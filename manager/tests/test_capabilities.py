import json
from unittest.mock import patch

from ruyi_manager import doctor


def test_require_advertised_offline_recognizer():
    record = {"version": "1", "service": {"portEnv": "PORT", "health": "/health", "component": "ruyi-asr-stream"},
              "provides": [{"type": "asr-stream"}, {"type": "asr", "model": "sensevoice"}]}
    with patch.object(doctor, "free_port", return_value=1234), patch.object(doctor, "Child") as child, patch("http.client.HTTPConnection") as http:
        child.return_value.__enter__.return_value.process.poll.return_value = None
        answer = http.return_value.getresponse.return_value
        answer.status = 200
        for offline, status in [(None, "failed"), ({"model": "other"}, "failed"), ({"model": "sensevoice"}, "passed")]:
            answer.read.return_value = json.dumps({"component": "ruyi-asr-stream", "version": "1", "offline": offline})
            assert doctor.start_service(record)["status"] == status
        record["provides"].pop()
        assert doctor.start_service(record)["status"] == "passed"
