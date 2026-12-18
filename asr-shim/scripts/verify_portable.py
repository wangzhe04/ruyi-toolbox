"""Offline end-to-end check of the relocated bundle; use a synthetic test WAV only.

python scripts/verify_portable.py <copied RuyiASR folder> <test.wav> [cpu|cuda]
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


def verify(base, audio, device="cpu"):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = dict(os.environ, RUYI_TOOLBOX_COMPONENTS_DIR=str(root / "registry"),
                   RUYI_COMPUTE_HOME=str(root / "compute"), HF_HOME=str(root / "hf"),
                   TRANSFORMERS_OFFLINE="1", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                   RUYI_ASR_DEVICE=device, OMP_NUM_THREADS="6")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        def action(name):
            subprocess.run([base / "runtime/python.exe", "-I", "-B", "-X", "utf8", "install.py", name],
                           cwd=base, env=env, check=True, timeout=180, creationflags=flags)
        action("register")
        record = root / "registry/asr-shim.json"
        run = json.loads(record.read_text("utf8"))["run"]
        assert Path(run["command"]).resolve().is_relative_to(base)
        assert Path(run["cwd"]).resolve() == base
        assert Path(run["env"]["RUYI_ASR_MODELS_ROOT"]).resolve().is_relative_to(base)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env.update(run["env"], RUYI_ASR_PORT=str(port))
        def request(method="GET", path="/health", data=None, headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
            try:
                conn.request(method, path, body=data, headers=headers or {})
                res = conn.getresponse()
                assert res.status == 200, res.status
                return json.loads(res.read())
            finally:
                conn.close()
        proc = subprocess.Popen([run["command"], *run["args"]], cwd=run["cwd"], env=env,
                                stdin=subprocess.DEVNULL, creationflags=flags)
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    raise RuntimeError("The registered command failed")
                try:
                    health = request()
                    break
                except ConnectionRefusedError:
                    time.sleep(.2)
            else:
                raise TimeoutError("ASR did not start")
            assert health["component"] == "ruyi-asr-shim" and not health["loaded"]
            payload = (b'--ASR_TEST\r\nContent-Disposition: form-data; name="file"; filename="sample.wav"'
                       b'\r\nContent-Type: audio/wav\r\n\r\n' + audio + b'\r\n--ASR_TEST--\r\n')
            headers = {"Content-Type": "multipart/form-data; boundary=ASR_TEST", "X-Ruyi-HyperLink": "1"}
            body = request("POST", "/v1/audio/transcriptions", payload, headers)
            receipt = body["rlink"]
            assert body["text"] and receipt["schema"] == "ruyi.hyperlink.v1"
            assert receipt["sources"][0]["sha256"] == hashlib.sha256(audio).hexdigest()
            status = request()
            assert status["loaded"] and status["device"].startswith(device), status["device"]
            assert request("POST", "/v1/unload")["unloaded"] and not request()["loaded"]
            print("PASS", status["device"], len(body["text"].encode()), "bytes",
                  len(receipt["timeline"]["segments"]), "windows")
        finally:
            proc.terminate()
            proc.wait(timeout=20)
            action("unregister")
            assert not record.exists()


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).read_bytes(), *sys.argv[3:])
