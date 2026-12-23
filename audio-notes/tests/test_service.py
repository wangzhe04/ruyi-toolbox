"""整条路：真的 MCP 服务、真的工人进程，语音模型是假的。"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import unittest
from unittest.mock import patch

from .helpers import Case, save_wav, tones
from ruyi_audio_notes import sound
from ruyi_audio_notes.jobs import Refused, Studio, keyed
from ruyi_audio_notes.sound import SoundError, check_file, open_sound
from ruyi_audio_notes.work import read_log

SCRIPT = [(0, 1), (440, 1.5), (0, 1), (600, 2), (0, 3), (800, 1), (0, .8), (1000, 1.2), (0, 2)]
FILE = re.compile(r"[\w-](?:[\w-]|\.(?=[\w-])){0,79}")   # 工作台对文件名的要求


class Whole(Case):
    def test_from_recording_to_receipt(self):
        path = self.recording(SCRIPT)
        c = self.client()
        r = c.tool("notes_transcribe", path=str(path), idempotencyKey="0f" * 16)
        self.assertEqual((r["ok"], r["id"]), (True, keyed("0f" * 16)))
        self.assertIn(r["state"], ("queued", "running"))
        r = c.finish(r["id"])
        self.assertEqual((r["state"], r["result"]["sentences"], r["result"]["languages"]), ("done", 4, ["zh"]), r)
        link = r["rlink"]
        self.assertEqual((link["schema"], link["profile"], link["operation"]), ("ruyi.hyperlink.v1", "audio-notes", "notes_transcribe"))
        self.assertEqual(link["sources"][0]["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        for a in link["artifacts"]:
            root, jid, *rest = a["path"].split("/")
            self.assertEqual((root, jid), ("jobs", r["id"]))
            self.assertTrue(all(FILE.fullmatch(p) for p in rest))
            data = (self.studio / a["path"]).read_bytes()
            self.assertEqual((a["bytes"], a["sha256"]), (len(data), hashlib.sha256(data).hexdigest()))
        self.assertEqual([a["type"] for a in link["artifacts"] if a["role"] == "master"], ["text.transcript"])
        spans = link["timeline"]["segments"]
        for got, want in zip(spans, ((1000, 2500), (3500, 5500), (8500, 9500), (10300, 11500))):
            self.assertLess(abs(got["startMs"] - want[0]) + abs(got["endMs"] - want[1]), 80)
        self.assertNotIn("音高", json.dumps(link, ensure_ascii=False), "the receipt never holds the text")
        self.assertNotIn("录音 一", json.dumps(link, ensure_ascii=False))
        self.assertEqual({k["name"]: k["status"] for k in link["checks"]}, {"artifact_integrity": "passed", "recording_read_to_the_end": "passed", "speech_found": "passed",
                                                                            "text_accuracy": "not_checked", "word_alignment": "not_checked", "speaker_labels": "not_checked"})
        text = c.tool("notes_read", id=r["id"])
        self.assertEqual(text["text"].split("\n")[1], "[00:00:03] 音高600。")
        self.assertEqual(c.tool("notes_read", id=r["id"], fromMs=8000, toMs=10000)["text"], "[00:00:08] 音高800。")
        self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / r["id"]).iterdir()), ["end.json", "job.json", "notes"])
        again = c.tool("notes_transcribe", path=str(path), idempotencyKey="0f" * 16)
        self.assertEqual((again["state"], again["rlink"]), ("done", link), "the same key gives the finished job, not a second one")
        self.assertEqual(c.tool("notes_cancel", id=r["id"])["state"], "done")
        self.assertTrue(path.is_file())

    def test_a_changed_result_is_not_called_done(self):
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(self.recording(SCRIPT)))["id"])
        (self.studio / r["files"][2]).write_text("other")
        r = c.tool("notes_status", id=r["id"])
        self.assertEqual((r["state"], r["code"]), ("failed", "notes.artifact_changed"))
        self.assertFalse(c.tool("notes_read", id=r["id"])["ok"] and "text" in c.tool("notes_read", id=r["id"]))

    def test_silence_gives_no_words(self):
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(self.recording([(0, 8)])))["id"])
        self.assertEqual((r["state"], r["result"]["sentences"], r["rlink"]["timeline"]["segments"]), ("done", 0, []))
        self.assertIn("没有听到", [k for k in r["rlink"]["checks"] if k["name"] == "speech_found"][0]["reason"])
        self.assertEqual(c.tool("notes_read", id=r["id"])["text"], "")

    def test_refusals_leave_no_job(self):
        (self.base / "x.m4a").write_text("no sound")
        (self.base / "empty.wav").write_bytes(b"")
        c, good = self.client(), str(self.recording(SCRIPT))
        for args, code in (({"path": "https://example.com/a.mp3"}, "notes.path"), ({"path": "a.wav"}, "notes.path"), ({"path": "\\\\server\\share\\a.wav"}, "notes.path"), ({"path": str(self.base / "no.wav")}, "notes.not_found"),
                           ({"path": str(self.base)}, "notes.not_found"), ({"path": str(self.base / "x.m4a")}, "notes.format"), ({"path": str(self.base / "empty.wav")}, "notes.empty"), ({}, "notes.path"),
                           ({"path": good, "language": "xx"}, "notes.refused"), ({"path": good, "idempotencyKey": "short"}, "notes.refused"), ({"path": good, "speed": 2}, "notes.refused")):
            with self.subTest(args):
                r = c.tool("notes_transcribe", **args)
                self.assertEqual((r["ok"], r["code"], r["executed"]), (False, code, False))
        self.assertEqual(list((self.studio / "jobs").iterdir()) if (self.studio / "jobs").exists() else [], [])
        for tool in ("notes_status", "notes_cancel", "notes_read"):
            self.assertEqual(c.tool(tool, id="../../x")["code"], "notes.unknown_job")
        self.assertIn("error", c.request("tools/call", {"name": "nope", "arguments": {}}))
        self.assertIn("error", c.request("resources/list", {}))

    def test_the_server_starts_without_the_heavy_libraries(self):
        import subprocess
        code = "import sys, ruyi_audio_notes.server; sys.exit(any(m in sys.modules for m in ('numpy', 'sherpa_onnx')))"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], env=self.env).returncode, 0)

    def test_protocol_output_is_clean(self):
        c = self.client()
        c.process.stdin.write(b"not json\n" + b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        names = [t["name"] for t in c.request("tools/list", {})["result"]["tools"]]
        self.assertEqual(names, ["notes_transcribe", "notes_status", "notes_cancel", "notes_read"])
        self.assertEqual(c.hello["result"]["protocolVersion"], "2025-06-18")
        self.assertTrue(all(json.loads(x)["jsonrpc"] == "2.0" for x in c.raw))

    def test_long_text_comes_in_pieces(self):
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(self.recording([(440, .3), (0, .6)] * 30)))["id"])
        with patch("ruyi_audio_notes.server.READ_LIMIT", 60):
            from ruyi_audio_notes.server import Service
            service, at, seen = Service(Studio(self.studio)), 0, []
            while True:
                piece = service.read({"id": r["id"], "next": at})
                seen += piece["text"].split("\n")
                if "next" not in piece:
                    break
                self.assertEqual(piece["left"], 30 - piece["next"])
                at = piece["next"]
        self.assertEqual(len(seen), 30)


class Interrupted(Case):
    LONG = [x for i in range(24) for x in ((400 + 20 * i, .6), (0, .5 + .1 * (i % 5)))]

    def outcome(self, jid):
        folder = self.studio / "jobs" / jid / "notes"
        return {p.name: p.read_bytes() for p in folder.iterdir()}

    def test_killed_again_and_again_the_result_is_the_same(self):
        path = str(self.recording(self.LONG))
        c = self.client()
        whole = self.outcome(c.finish(c.tool("notes_transcribe", path=path)["id"])["id"])
        self.assertEqual(len(json.loads(whole["transcript.json"])["segments"]), 24)
        c.kill()
        jid, log = keyed("aa" * 16), self.studio / "jobs" / keyed("aa" * 16) / "log.jsonl"
        lines = kills = 0
        while True:
            c = self.client(FAKE_SAY_SEC="0.05")
            r = c.tool("notes_transcribe", path=path, idempotencyKey="aa" * 16)
            end = time.monotonic() + 30
            while time.monotonic() < end:
                try:
                    now = log.read_bytes().count(b"\n")
                except OSError:
                    now = 0
                if (self.studio / "jobs" / jid / "end.json").exists() or now >= lines + 4:
                    break
                time.sleep(.01)
            if (self.studio / "jobs" / jid / "end.json").exists():
                break
            try:
                before = log.read_bytes()
            except FileNotFoundError:   # 就在刚才做完了，或者还没开始写
                c.kill()
                continue
            c.kill()   # 服务没了，工人也要跟着停
            time.sleep(.3)
            if (self.studio / "jobs" / jid / "end.json").exists():
                break
            data = log.read_bytes()
            self.assertTrue(data.startswith(before))
            time.sleep(.3)
            self.assertEqual(log.read_bytes(), data, "nobody goes on working in the background")
            log.write_bytes(data + b'{"startMs": 12, "te')   # 写到一半断电
            lines, kills = data.count(b"\n"), kills + 1
        self.assertGreater(kills, 3)
        r = self.client().finish(jid)
        self.assertEqual(r["state"], "done")
        self.assertEqual(self.outcome(jid), whole)

    def test_killed_while_the_files_are_written(self):
        path = str(self.recording(SCRIPT))
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=path, idempotencyKey="cc" * 16)["id"])
        whole, folder = self.outcome(r["id"]), self.studio / "jobs" / r["id"]
        rows = json.loads(whole["transcript.json"])["segments"]
        for left in ("notes.tmp", "notes"):   # 成品写了一半；成品放好了但结局还没写
            (folder / "end.json").unlink()
            shutil.rmtree(folder / "notes.tmp", ignore_errors=True)
            if left == "notes.tmp":
                os.rename(folder / "notes", folder / "notes.tmp")
                (folder / "notes.tmp" / "transcript.srt").write_bytes(b"half")
            sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            info = os.stat(path)
            (folder / "log.jsonl").write_text("".join(json.dumps(x) + "\n" for x in [{"sha256": sha, "bytes": info.st_size, "mtimeNs": info.st_mtime_ns}, *({**row, "until": 13 * 16000} for row in rows)]), encoding="utf-8")
            self.assertEqual(c.finish(r["id"])["state"], "done")
            self.assertEqual(self.outcome(r["id"]), whole)
            self.assertFalse((folder / "notes.tmp").exists())

    def test_cancel(self):
        for mode in ("", "soft", "hard"):
            with self.subTest(mode or "between sentences"):
                c = self.client(FAKE_SAY_SEC="0.3", FAKE_STUCK=mode)
                jid = c.tool("notes_transcribe", path=str(self.recording(self.LONG)))["id"]
                end = time.monotonic() + 30
                while not (self.studio / "jobs" / jid / "log.jsonl").exists() and time.monotonic() < end:
                    time.sleep(.02)
                time.sleep(.8)
                began = time.monotonic()
                r = c.tool("notes_cancel", id=jid)
                self.assertLess(time.monotonic() - began, 5)
                self.assertEqual(r["state"], "cancelled")
                self.assertEqual(sorted(p.name for p in (self.studio / "jobs" / jid).iterdir()), ["cancel", "end.json", "job.json"], "no half text stays")
                self.assertEqual(c.tool("notes_status", id=jid)["state"], "cancelled")
                c.kill()

    def test_cancelling_a_waiting_job_does_not_disturb_the_running_one(self):
        c = self.client(FAKE_SAY_SEC="0.1")
        first = c.tool("notes_transcribe", path=str(self.recording(self.LONG)))["id"]
        waiting = [c.tool("notes_transcribe", path=str(self.recording(SCRIPT, "%d.wav" % i)))["id"] for i in range(2)]
        log = self.studio / "jobs" / first / "log.jsonl"
        while not log.exists() or log.read_bytes().count(b"\n") < 2:
            time.sleep(.02)
        began = time.monotonic()
        self.assertEqual(c.tool("notes_cancel", id=waiting[0])["state"], "cancelled")
        self.assertLess(time.monotonic() - began, 1.5)
        self.assertEqual(c.finish(first)["result"]["sentences"], 24)
        self.assertEqual(c.finish(waiting[1])["state"], "done")
        self.assertEqual(c.tool("notes_status", id=waiting[0])["state"], "cancelled")

    def test_two_programs_share_one_worker(self):
        """两个引擎各起一个服务：作业排队，谁都能停，不会同时做两份。"""
        a, b = self.client(FAKE_SAY_SEC="0.1"), self.client(FAKE_SAY_SEC="0.1")
        first = a.tool("notes_transcribe", path=str(self.recording(self.LONG)))["id"]
        time.sleep(.3)
        second = b.tool("notes_transcribe", path=str(self.recording(SCRIPT, "二.wav")))
        self.assertEqual((second["state"], second["queue"]["ahead"]), ("queued", 1))
        began = time.monotonic()
        self.assertEqual(b.tool("notes_cancel", id=first)["state"], "cancelled")
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(b.finish(second["id"])["state"], "done")

    def test_the_recording_changes_on_the_way(self):
        path = self.recording(self.LONG)
        c = self.client(FAKE_SAY_SEC="0.2")
        jid = c.tool("notes_transcribe", path=str(path))["id"]
        log = self.studio / "jobs" / jid / "log.jsonl"
        while not log.exists() or log.read_bytes().count(b"\n") < 3:
            time.sleep(.02)
        c.kill()
        time.sleep(.5)
        os.utime(path, (1, 1))   # 只是时间变了，内容一样：接着做
        c = self.client()
        self.assertEqual(c.finish(jid)["state"], "done")
        (self.studio / "jobs" / jid / "end.json").unlink()
        log.write_text(json.dumps({"sha256": "0" * 64, "bytes": 1, "mtimeNs": 1}) + "\n")
        r = c.finish(jid)
        self.assertEqual((r["state"], r["code"]), ("failed", "notes.source_changed"))

    def test_a_worker_that_keeps_crashing_ends_the_job(self):
        c = self.client(RUYI_AUDIO_NOTES_EARS="tests.fake_ears:Crash")
        r = c.finish(c.tool("notes_transcribe", path=str(self.recording(SCRIPT)))["id"], timeout=60)
        self.assertEqual((r["state"], r["code"]), ("failed", "notes.worker"))
        self.assertIn("体检", r["error"])

    def test_one_bad_job_does_not_stop_the_next(self):
        c = self.client(FAKE_SAY_SEC="0.2")
        first = c.tool("notes_transcribe", path=str(self.recording(self.LONG)))["id"]
        gone = self.recording(SCRIPT, "gone.wav")
        lost = c.tool("notes_transcribe", path=str(gone))["id"]
        gone.unlink()
        last = c.tool("notes_transcribe", path=str(self.recording(SCRIPT, "last.wav")))["id"]
        c.tool("notes_cancel", id=first)
        self.assertEqual(c.finish(lost)["code"], "notes.not_found")
        self.assertEqual(c.finish(last)["state"], "done")


class Installed(Case):
    def test_started_the_way_the_component_manager_starts_it(self):
        """装好的样子：<版本>/start.py 加 app/，Python 是隔离的，不认 PYTHONPATH，也不认当前文件夹。"""
        import subprocess
        import tests.helpers as helpers
        home = self.base / "0.1.0"
        shutil.copytree(helpers.HERE / "ruyi_audio_notes", home / "app" / "ruyi_audio_notes", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(helpers.HERE / "tests", home / "app" / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        spec = (helpers.HERE.parent / "manager" / "pack.py").read_text(encoding="utf-8")
        start = spec[spec.index("START = '''") + 11:spec.index("'''\n\n\ndef pattern")]
        (home / "start.py").write_text(start % "ruyi_audio_notes", encoding="utf-8")
        env = {k: v for k, v in self.env.items() if k != "PYTHONPATH"}
        real = subprocess.Popen
        with patch.object(helpers.subprocess, "Popen", lambda cmd, **more: real([sys.executable, "-I", "-B", str(home / "start.py")], cwd=self.base, **more)):
            c = helpers.Client(env)
        self.clients.append(c)
        r = c.finish(c.tool("notes_transcribe", path=str(self.recording(SCRIPT)))["id"], timeout=60)
        self.assertEqual((r["state"], r["result"]["sentences"]), ("done", 4), r)


class Pieces(Case):
    def test_same_key_with_another_request_is_refused(self):
        studio = Studio(self.studio)
        jid, new = studio.accept({"path": "a"}, "ab" * 16)
        self.assertEqual((studio.accept({"path": "a"}, "ab" * 16), new), ((jid, False), True))
        with self.assertRaises(Refused):
            studio.accept({"path": "b"}, "ab" * 16)

    def test_log_with_a_torn_end(self):
        path = self.base / "log.jsonl"
        good = b'{"sha256": "x"}\n{"text": "a", "until": 5}\n{"until": 9}\n'
        for tail in (b"", b'{"te', b'{"text": "b", "until": 50}', b"\x00\x00\x00", b"\xe4\xbd"):
            path.write_bytes(good + tail)
            head, rows, until = read_log(path)
            self.assertEqual((head, len(rows), until, path.read_bytes()), ({"sha256": "x"}, 1, 9, good))

    def test_limits_of_length(self):
        path = str(self.recording([(440, 3)]))
        with patch.object(sound, "MAX_MS", 1000), patch("ruyi_audio_notes.server.MAX_MS", 1000):
            from ruyi_audio_notes.server import Service
            with self.assertRaises(SoundError) as caught:
                Service(Studio(self.studio)).transcribe({"path": path})
        self.assertEqual(caught.exception.code, "too_long")


@unittest.skipUnless(sys.platform == "win32", "the decoder is part of Windows")
class WindowsDecoder(Case):
    def read(self, path):
        import numpy as np
        s = open_sound(check_file(str(path)))
        data = np.concatenate(list(s.blocks()))
        s.close()
        return s.duration_ms, data

    def test_wav_shapes(self):
        import numpy as np
        data = tones([(0, .5), (440, 1), (0, .5)])
        length, got = self.read(save_wav(self.base / "a.wav", data))
        self.assertEqual((length, bytes(got)), (2000, bytes(data)), "16 kHz mono comes through unchanged")
        for rate, channels in ((8000, 1), (44100, 2), (48000, 2)):
            _length, got = self.read(save_wav(self.base / "b.wav", tones([(0, .5), (440, 1), (0, .5)], rate), rate, channels))
            self.assertLess(abs(len(got) - 32000), 400)
            loud = np.flatnonzero(np.abs(got) > 2000)
            self.assertLess(abs(loud[0] - 8000) + abs(loud[-1] - 24000), 800)

    def test_m4a_and_mp3_written_by_windows(self):
        import numpy as np
        from .encode import encode
        data = tones([(0, 1), (440, 2), (0, 1), (880, 1), (0, 1)], 44100)
        for name, kind in (("会议 录音.m4a", "aac"), ("b.mp3", "mp3")):
            with self.subTest(name):
                path = self.base / name
                encode(data, 44100, path, kind)
                length, got = self.read(path)
                self.assertLess(abs(len(got) - 6 * 16000), 3000)
                self.assertLess(abs((length or 6000) - 6000), 200)
                loud = np.flatnonzero(np.abs(got) > 3000)
                self.assertLess(abs(loud[0] - 16000), 1600)
                shutil.copy(path, self.base / "wrong name.wav")
                self.assertEqual(len(self.read(self.base / "wrong name.wav")[1]), len(got), "the content counts, not the ending")
        whole = (self.base / "会议 录音.m4a").read_bytes()
        (self.base / "cut.m4a").write_bytes(whole[:len(whole) // 2])
        with self.assertRaises(SoundError) as caught:
            self.read(self.base / "cut.m4a")
        self.assertIn("不完整", str(caught.exception))

    def test_m4a_through_the_whole_service(self):
        from .encode import encode
        encode(tones([(0, 1), (440, 2), (0, 1), (880, 1), (0, 1)], 44100), 44100, self.base / "a.m4a", "aac")
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(self.base / "a.m4a"))["id"])
        self.assertEqual((r["state"], r["result"]["sentences"]), ("done", 2), r)


if __name__ == "__main__":
    unittest.main()
