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

from .helpers import Case, held, save_wav, tones
from ruyi_audio_notes import sound
from ruyi_audio_notes.jobs import Refused, Studio, Unreadable, keyed, only_one, read_log
from ruyi_audio_notes.sound import SoundError, check_file, open_sound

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
        part = service.read({"id": r["id"], "fromMs": 18000})
        self.assertEqual(part["text"].split("\n")[0], seen[20], "a piece from the middle")
        self.assertEqual(service.read({"id": r["id"], "next": 25})["text"].split("\n")[0], seen[25])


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
            c = self.client(FAKE_SAY_SEC="0.15")   # 电脑很忙的时候，太快就做完了，杀不到四次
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
            (folder / "log.jsonl").write_text("".join(json.dumps(x) + "\n" for x in [{"sha256": sha, "bytes": info.st_size, "mtimeNs": info.st_mtime_ns}, *({"said": [row], "until": 13 * 16000} for row in rows)]), encoding="utf-8")
            self.assertEqual(c.finish(r["id"])["state"], "done")
            self.assertEqual(self.outcome(r["id"]), whole)
            self.assertFalse((folder / "notes.tmp").exists())
            self.assertFalse((folder / "log.jsonl").exists())

    def test_killed_when_everything_is_written_but_the_last_note(self):
        """这时候录音就算不在了，也要把做好的交出去。"""
        path = self.recording(SCRIPT)
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(path))["id"])
        whole, folder = self.outcome(r["id"]), self.studio / "jobs" / r["id"]
        end = json.loads((folder / "end.json").read_text(encoding="utf-8"))
        path.unlink()
        for place in ("notes", "notes.tmp"):
            with self.subTest(place):
                (folder / "end.json").unlink()
                (folder / "log.jsonl").write_text(json.dumps({"sha256": "x"}) + "\n" + json.dumps({"end": end}) + "\n", encoding="utf-8")
                if place == "notes.tmp":
                    os.rename(folder / "notes", folder / "notes.tmp")
                self.assertEqual(c.finish(r["id"])["rlink"], r["rlink"])
                self.assertEqual((self.outcome(r["id"]), sorted(p.name for p in folder.iterdir())), (whole, ["end.json", "job.json", "notes"]))

    def begun(self, c, path, lines=3, **more):
        jid = c.tool("notes_transcribe", path=str(path), **more)["id"]
        log = self.studio / "jobs" / jid / "log.jsonl"
        end = time.monotonic() + 60
        while (not log.exists() or log.read_bytes().count(b"\n") < lines) and time.monotonic() < end:
            time.sleep(.02)
        return jid, log

    def test_the_recording_is_moved_away_on_the_way(self):
        c, path = self.client(FAKE_SAY_SEC="0.1"), self.recording(self.LONG)
        jid, _log = self.begun(c, path)
        os.rename(path, self.base / "整理好了.wav")
        r = c.finish(jid)
        self.assertEqual((r["state"], r["result"]["sentences"]), ("done", 24), r)
        jid, _log = self.begun(c, self.base / "整理好了.wav")
        os.rename(self.base / "整理好了.wav", self.base / "旧的.wav")
        self.recording(SCRIPT, "整理好了.wav")   # 原来的名字下换成了另一个录音
        r = c.finish(jid)
        self.assertEqual((r["state"], r["result"]["sentences"], r["rlink"]["sources"][0]["bytes"]), ("done", 24, (self.base / "旧的.wav").stat().st_size), r)

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_text_that_cannot_be_deleted_yet(self):
        """停止的时候文字正被别的程序占着：没删掉就不说停止了，放开以后自己删掉。"""
        import ctypes
        c = self.client(FAKE_SAY_SEC="0.2")
        jid, log = self.begun(c, self.recording(self.LONG))
        handle = ctypes.windll.kernel32.CreateFileW(str(log), 0x80000000, 3, None, 3, 0, None)
        try:
            self.assertEqual(c.tool("notes_cancel", id=jid)["state"], "cancelling")
            other = c.tool("notes_transcribe", path=str(self.recording(SCRIPT, "b.wav")))["id"]
            self.assertEqual(c.finish(other)["state"], "done", "others do not wait for it")
            self.assertEqual(c.tool("notes_status", id=jid)["state"], "cancelling")
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
        self.assertEqual(c.finish(jid)["state"], "cancelled")
        self.assertFalse(log.exists())

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_a_scanner_looks_at_the_finished_files(self):
        import threading
        from ruyi_audio_notes import work
        real, handles = work.rename, []

        def slow(old, new):
            handles.append(open(old / "transcript.txt", "rb"))
            threading.Timer(1, handles[0].close).start()
            real(old, new)
        with patch.object(work, "rename", slow):
            studio, jid = self.in_this_process(self.recording(SCRIPT), open_sound)
        self.assertEqual((len(handles), studio.end(jid)["state"]), (1, "done"))

    def test_taking_over_is_cut_off_by_a_kill(self):
        """接手的那一行写好了、旧的还没删就断了电：做完以后两边都不留半截文字，也不会重复。"""
        path = self.recording(self.LONG)
        studio = Studio(self.studio)
        head = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "by": "0.1.0", "bytes": 1, "mtimeNs": 1}
        rows = [{"startMs": 0, "endMs": 608, "text": "音高400。", "language": "zh"}]
        for i in range(2):
            old, _new = studio.accept({"path": "x", "language": "auto"}, "")
            (studio.folder(old) / "log.jsonl").write_text(json.dumps(head) + "\n" + json.dumps({"said": rows, "until": 16896 + i}) + "\n", encoding="utf-8")
            studio.finish(old, {"state": "failed", "code": "disk", "error": "x"})
        self.assertIn("1 句先留着", self.client().tool("notes_status", id=old)["error"])
        jid, _new = studio.accept({"path": str(path), "language": "auto"}, "")
        info = path.stat()
        (studio.folder(jid) / "log.jsonl").write_text(json.dumps({**head, "bytes": info.st_size, "mtimeNs": info.st_mtime_ns, "said": rows, "until": 16896}) + "\n", encoding="utf-8")
        r = self.client().finish(jid)
        self.assertEqual((r["state"], r["result"]["sentences"], list(self.studio.rglob("log.jsonl"))), ("done", 24, []))
        self.assertNotIn("先留着", self.client().tool("notes_status", id=old)["error"])

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_another_program_holds_the_progress_file(self):
        import ctypes
        c = self.client(FAKE_SAY_SEC="0.15")
        jid, log = self.begun(c, self.recording(self.LONG))
        handle = ctypes.windll.kernel32.CreateFileW(str(log.with_name("progress.json")), 0x80000000, 1, None, 3, 0, None)
        self.assertNotEqual(handle, -1)
        try:
            self.assertEqual(c.finish(jid)["state"], "done")
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)

    def test_a_worker_that_falls_down_but_gets_on_is_started_again(self):
        c = self.client(RUYI_AUDIO_NOTES_EARS="tests.fake_ears:Tired")
        r = c.finish(c.tool("notes_transcribe", path=str(self.recording(self.LONG)))["id"], timeout=120)
        self.assertEqual((r["state"], r["result"]["sentences"]), ("done", 24), r)

    def test_a_failed_job_keeps_its_text_until_it_is_continued_or_cancelled(self):
        path = self.recording(self.LONG, "张三 离职谈话.wav")
        c = self.client(FAKE_SAY_SEC="0.1")
        whole = self.outcome(c.finish(c.tool("notes_transcribe", path=str(path))["id"])["id"])
        for wish in ("again", "cancel"):
            with self.subTest(wish):
                jid, log = self.begun(c, path, 6)
                c.kill()
                time.sleep(.5)
                moved = self.base / "别处.wav"
                os.rename(path, moved)
                c = self.client(FAKE_SAY_SEC="0.1")
                r = c.finish(jid)
                said = read_log(log)["rows"]
                self.assertEqual((r["state"], r["code"]), ("failed", "notes.not_found"))
                self.assertIn("已经转好的 %d 句" % len(said), r["error"])
                self.assertNotIn("张三", (log.parent / "end.json").read_text(encoding="utf-8"), "the workbench stores this message")
                if wish == "again":
                    began = time.monotonic()
                    jid2 = c.tool("notes_transcribe", path=str(moved))["id"]
                    self.assertEqual(c.finish(jid2)["state"], "done")
                    self.assertLess(time.monotonic() - began, 30)
                    self.assertEqual(self.outcome(jid2), whole)
                else:
                    self.assertIn("删掉", c.tool("notes_cancel", id=jid)["note"])
                self.assertFalse(log.exists())
                os.rename(moved, path)

    # ── 停止一个已经结束的作业 ──
    def finished(self, c, **more):
        jid = c.finish(c.tool("notes_transcribe", path=str(self.recording(SCRIPT)), **more)["id"])["id"]
        folder = self.studio / "jobs" / jid
        return jid, folder, {p.name: p.read_bytes() for p in (folder / "notes").iterdir()}

    def assertKept(self, folder, before):
        self.assertEqual({p.name: p.read_bytes() for p in (folder / "notes").iterdir()}, before, "a finished transcript is never touched")
        self.assertEqual(json.loads((folder / "end.json").read_text(encoding="utf-8"))["state"], "done")

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_cancel_while_the_end_of_a_finished_job_cannot_be_read(self):
        """读不出结局不等于没有结局：不许停止，不许删，说清楚；放开以后一切照旧。"""
        import threading
        c = self.client()
        jid, folder, before = self.finished(c, idempotencyKey="ab" * 16)
        with held(folder / "end.json"):
            for tool in ("notes_cancel", "notes_status", "notes_read"):
                r = c.tool(tool, id=jid)
                self.assertEqual((r["ok"], r["code"], "state" in r), (False, "notes.busy", False), (tool, r))
            self.assertIn("什么都没有删", r["error"])
            with only_one(self.studio / "worker.lock") as mine:
                self.assertTrue(mine)
                self.assertFalse(Studio(self.studio).drop(jid), "it has ended, so there is nothing to drop")
            self.assertFalse(Studio(self.studio).withdraw(jid))
        self.assertKept(folder, before)
        for seconds in (.05, .5, 1.2):
            with self.subTest(seconds), held(folder / "end.json") as let_go:
                threading.Timer(seconds, let_go).start()
                r = c.tool("notes_cancel", id=jid)
                self.assertEqual((r["ok"], r["state"]), (True, "done"), r)
                self.assertIn("文字都留着", r["note"])
            self.assertKept(folder, before)
        with held(folder / "job.json"):
            for tool, args in (("notes_cancel", {"id": jid}), ("notes_transcribe", {"path": str(self.base / "录音 一.wav"), "idempotencyKey": "ab" * 16})):
                self.assertEqual(c.tool(tool, **args)["code"], "notes.busy", "neither an unknown job nor another request")
        self.assertKept(folder, before)
        self.assertEqual(c.tool("notes_status", id=jid)["state"], "done")

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_a_finished_file_that_is_held_has_not_changed(self):
        c = self.client()
        jid, folder, before = self.finished(c)
        with held(folder / "notes" / "transcript.txt"):
            self.assertEqual(c.tool("notes_status", id=jid)["code"], "notes.busy", "the workbench would take back the delivery otherwise")
        self.assertEqual(c.tool("notes_status", id=jid)["state"], "done")
        self.assertKept(folder, before)

    def test_a_damaged_end_is_not_a_missing_one(self):
        c = self.client()
        jid, folder, before = self.finished(c)
        whole = (folder / "end.json").read_bytes()
        for data in (b"", whole[:40], b"[]"):
            (folder / "end.json").write_bytes(data)
            self.assertEqual(c.tool("notes_cancel", id=jid)["code"], "notes.busy")
        (folder / "end.json").write_bytes(whole)
        self.assertKept(folder, before)

    def test_it_finishes_at_the_moment_it_is_stopped(self):
        """看的时候还没有结局，动手的时候有了；或者工人写完结局、还没删掉记录就被结束了。"""
        from ruyi_audio_notes.server import Service
        c = self.client()
        jid, folder, before = self.finished(c)
        c.kill()
        time.sleep(.3)
        said = json.dumps({"sha256": "0" * 64, "said": [], "until": 0}) + "\n"
        for left in (False, True):
            for others in (False, True):
                with self.subTest(left=left, others=others):
                    service = Service(Studio(self.studio))
                    if others:
                        service.studio.accept({"path": str(self.base / "还在排队.wav"), "language": "auto"}, "")
                    if left:
                        (folder / "log.jsonl").write_text(said, encoding="utf-8")
                    real, asked = service.studio.end, []

                    def end(which):
                        asked.append(which)
                        return None if len(asked) == 1 else real(which)
                    with patch.object(service.studio, "end", end), patch.object(service, "wake"):
                        r = service.cancel({"id": jid})
                    self.assertGreater(len(asked), 1)
                    self.assertEqual((r["state"], (folder / "log.jsonl").exists()), ("done", False), r)
                    self.assertKept(folder, before)

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_stopping_a_failed_job_has_three_answers(self):
        c, path = self.client(FAKE_SAY_SEC="0.1"), self.recording(self.LONG)
        jid, log = self.begun(c, path, 6)
        c.kill()
        time.sleep(.5)
        path.unlink()
        c = self.client()
        self.assertEqual(c.finish(jid)["code"], "notes.not_found")
        with held(log, 3):
            r = c.tool("notes_cancel", id=jid)
            self.assertEqual((r["ok"], r["code"], "state" in r), (False, "notes.text_kept", False), r)
            self.assertIn("还没能删掉", r["error"])
            self.assertIn("先留着", c.tool("notes_status", id=jid)["error"])
        self.assertTrue(log.exists())
        r = c.tool("notes_cancel", id=jid)
        self.assertEqual((r["ok"], r["state"], log.exists()), (True, "failed", False))
        self.assertIn("已经删掉", r["note"])
        self.assertNotIn("先留着", r["error"], "one answer does not say both")
        self.assertIn("没有需要停止的", c.tool("notes_cancel", id=jid)["note"])

    def test_the_new_ending_is_grabbed_at_once(self):
        """停下了，刚写好的结局马上被别的程序占住：答案不能反过来说什么都没删，排在后面的作业也要接着做。"""
        from ruyi_audio_notes.server import Service

        def grabbed(real):
            def end(jid):
                if real(jid) is not None:
                    raise Unreadable
            return end
        for case in ("running", "queued", "somebody else's worker"):
            with self.subTest(case):
                service = Service(Studio(self.base / case))
                ids = [service.studio.accept({"path": "x%d" % i, "language": "auto"}, "")[0] for i in range(2)]
                ids = service.studio.waiting()
                jid = ids[case == "queued"]
                if case != "queued":
                    (service.studio.folder(jid) / "log.jsonl").write_text("{}\n", encoding="utf-8")
                with patch.object(service.studio, "end", grabbed(service.studio.end)), patch.object(service, "wake") as wake:
                    if case.startswith("somebody"):
                        with only_one(service.studio.lock) as mine:
                            self.assertTrue(mine)
                            (service.studio.folder(jid) / "end.json").write_text('{"state": "cancelled"}', encoding="utf-8")
                            real, asked = service.studio.end, []

                            def later(which):   # 头一次看时还没有结局
                                asked.append(which)
                                return None if len(asked) == 1 else real(which)
                            with patch.object(service.studio, "end", later):
                                r = service.cancel({"id": jid})
                    else:
                        r = service.cancel({"id": jid})
                        self.assertFalse((service.studio.folder(jid) / "log.jsonl").exists())
                    wake.assert_called()
                self.assertEqual((r["ok"], r["state"]), (True, "cancelling" if case.startswith("somebody") else "cancelled"))
                self.assertEqual(service.studio.waiting(), [i for i in ids if i != jid])

    def test_a_transcript_that_the_user_deleted_is_not_called_kept(self):
        c = self.client()
        jid, folder, _before = self.finished(c)
        (folder / "notes" / "transcript.txt").unlink()
        r = c.tool("notes_cancel", id=jid)
        self.assertEqual((r["code"], "note" in r), ("notes.artifact_changed", False), r)

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_a_backup_reads_the_text_of_a_paused_job(self):
        import threading
        path = self.recording(self.LONG)
        for share in (0, 1):
            with self.subTest(share=share):
                c = self.client(FAKE_SAY_SEC="0.05")
                jid, log = self.begun(c, path, 6)
                c.kill()
                time.sleep(.5)
                with held(log, share) as let_go:
                    threading.Timer(3, let_go).start()
                    r = self.client().finish(jid)
                self.assertEqual((r["state"], r.get("result", {}).get("sentences")), ("done", 24), r)

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_text_that_cannot_be_counted_is_kept(self):
        from ruyi_audio_notes.server import Service
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": "x", "language": "auto"}, "")
        log = studio.folder(jid) / "log.jsonl"
        log.write_text(json.dumps({"said": [{"text": "x"}], "until": 1}) + "\n", encoding="utf-8")
        with held(log):
            studio.finish(jid, {"state": "failed", "code": "disk", "error": "x。"})
        self.assertTrue(log.exists())
        self.assertIn("已经转好的部分先留着", Service(studio).status({"id": jid})["error"])

    def test_nothing_of_a_failed_job_stays(self):
        """成品已经放到位、结局却记成了失败：不要了，就连那一份也删掉。"""
        c = self.client()
        jid, folder, _before = self.finished(c)
        (folder / "end.json").write_text(json.dumps({"state": "failed", "code": "worker", "error": "x"}), encoding="utf-8")
        self.assertIn("已经删掉", c.tool("notes_cancel", id=jid)["note"])
        self.assertFalse((folder / "notes").exists())

    @unittest.skipUnless(os.name == "nt", "only Windows locks open files")
    def test_somebody_elses_locked_text_does_not_fail_a_new_job(self):
        path = self.recording(SCRIPT)
        studio = Studio(self.studio)
        old, _new = studio.accept({"path": "x", "language": "auto"}, "")
        log = studio.folder(old) / "log.jsonl"
        log.write_text(json.dumps({"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "by": "0.1.0"}) + "\n" + json.dumps({"said": [{"text": "x"}], "until": 1}) + "\n", encoding="utf-8")
        studio.finish(old, {"state": "failed", "code": "disk", "error": "x"})
        c = self.client()
        for name in ("log.jsonl", "end.json"):
            with self.subTest(name), held(studio.folder(old) / name):
                self.assertEqual(c.finish(c.tool("notes_transcribe", path=str(path))["id"])["state"], "done")

    def test_only_one_ending(self):
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": "x", "language": "auto"}, "")
        self.assertEqual((studio.withdraw(jid), studio.withdraw(jid), studio.end(jid)), (True, False, {"state": "cancelled"}))
        self.assertEqual(sorted(p.name for p in studio.folder(jid).iterdir()), ["end.json", "job.json"])
        (studio.folder(jid) / "job.json").write_text("{", encoding="utf-8")
        with self.assertRaises(Unreadable):
            studio.job(jid)

    def test_a_known_key_needs_no_recording(self):
        path, c = self.recording(SCRIPT), self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(path), idempotencyKey="ee" * 16)["id"])
        path.unlink()
        self.assertEqual(c.tool("notes_transcribe", path=str(path), idempotencyKey="ee" * 16)["rlink"], r["rlink"])
        self.assertEqual(c.tool("notes_transcribe", path=str(self.base / "x.wav"), idempotencyKey="ee" * 16)["code"], "notes.refused")

    def test_cancel_does_not_wait_behind_others(self):
        c = self.client(FAKE_SAY_SEC="0.3")
        jid, _log = self.begun(c, self.recording(self.LONG))
        for _ in range(12):
            c.send("tools/call", {"name": "notes_status", "arguments": {"id": jid, "waitSeconds": 20}})
        began = time.monotonic()
        self.assertEqual(c.tool("notes_cancel", id=jid)["state"], "cancelled")
        self.assertLess(time.monotonic() - began, 5)

    def in_this_process(self, path, source):
        """工人在这个进程里跑，声音的来源换成 source。"""
        from ruyi_audio_notes import work
        studio = Studio(self.studio)
        jid, _new = studio.accept({"path": str(path), "language": "auto"}, "")
        with patch.dict(os.environ, {"RUYI_AUDIO_NOTES_EARS": "tests.fake_ears:Ears"}), patch.object(work, "open_sound", source):
            work.Worker(studio).run()
        return studio, jid

    def test_a_file_that_is_damaged_half_way(self):
        path = self.recording(self.LONG)

        class Half:
            hole, duration_ms, stated_ms, close = False, 40000, 40000, lambda self: None

            def blocks(self):
                yield tones(Interrupted.LONG)[:10 * 16000]
                raise SoundError("damaged", "x")
        from ruyi_audio_notes.server import Service
        studio, jid = self.in_this_process(path, lambda _p: Half())
        r = Service(studio).status({"id": jid})
        check = next(k for k in r["rlink"]["checks"] if k["name"] == "recording_read_to_the_end")
        self.assertEqual((r["state"], check["status"], "00:00:10" in check["reason"], r["result"]["sentences"] > 5), ("done", "failed", True, True))

        class Unplugged(Half):
            def blocks(self):
                yield tones(Interrupted.LONG)[:10 * 16000]
                path.unlink()
                raise SoundError("damaged", "x")
        studio, jid = self.in_this_process(path, lambda _p: Unplugged())
        self.assertEqual((studio.end(jid)["code"], studio.end(jid)["kept"] > 5), ("not_found", True))

    def test_a_job_that_comes_while_the_worker_is_leaving_is_not_forgotten(self):
        c = self.client()
        for i in range(6):
            jid = c.tool("notes_transcribe", path=str(self.recording([(440 + 40 * i, .5), (0, .6)], "%d.wav" % i)))["id"]
            end = time.monotonic() + 30
            while not (self.studio / "jobs" / jid / "end.json").exists():   # 只看磁盘，不问状态：问了就会叫醒它
                self.assertLess(time.monotonic(), end, "nobody works on job %d" % i)
                time.sleep(.01)

    def test_another_server_goes_on_when_the_first_one_dies(self):
        a, b = self.client(FAKE_SAY_SEC="0.1"), self.client(FAKE_SAY_SEC="0.1")
        jid, log = self.begun(a, self.recording(self.LONG))
        self.assertEqual(b.tool("notes_status", id=jid)["state"], "running")
        a.kill()   # b 只问过那一次，之后没有人再问
        end = time.monotonic() + 60
        while not (log.parent / "end.json").exists():
            self.assertLess(time.monotonic(), end, "nobody goes on with it")
            time.sleep(.05)
        self.assertEqual(b.tool("notes_status", id=jid)["result"]["sentences"], 24)

    def test_no_worker_is_started_for_nothing(self):
        from ruyi_audio_notes import server
        studio = Studio(self.studio)
        studio.accept({"path": str(self.recording(SCRIPT)), "language": "auto"}, "")
        with only_one(studio.lock) as mine, patch.object(server.subprocess, "Popen") as started:
            self.assertTrue(mine)
            for _ in range(5):
                server.Service(studio).wake()
        started.assert_not_called()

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
        good = b'{"sha256": "x"}\n{"said": [{"text": "a"}, {"text": "b"}], "until": 5}\n{"until": 9}\n'
        for tail in (b"", b'{"sa', b'{"said": [{"text": "b"}], "until": 50}', b"\x00\x00\x00", b"\xe4\xbd"):
            path.write_bytes(good + tail)
            log = read_log(path)
            self.assertEqual((log["head"], len(log["rows"]), log["until"], path.read_bytes()), ({"sha256": "x"}, 2, 9, good))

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

    def test_an_mp3_that_changes_its_rate(self):
        """没有总表的 mp3：Windows 按开头的码率估长度，能差几倍。所以自己数。"""
        from .encode import encode
        from ruyi_audio_notes.server import Service
        song = tones([(440, .5), (0, .7)] * 15, 48000)
        for name, average in (("low", 6000), ("high", 16000)):
            encode(song, 48000, self.base / (name + ".mp3"), "mp3", average)
        path = self.base / "mix.mp3"
        low, high = ((self.base / (n + ".mp3")).read_bytes() for n in ("low", "high"))
        path.write_bytes(low + high * 3 + b"TAG" + bytes(125))
        s = open_sound(check_file(str(path)))
        real = sum(len(b) for b in s.blocks()) / 16
        self.assertLess(abs(real - 72000) + abs(s.duration_ms - real), 1200, (real, s.duration_ms))
        self.assertFalse(s.hole)
        s.close()
        for limit, fine in ((80000, True), (60000, False)):
            with patch("ruyi_audio_notes.server.MAX_MS", limit), patch.object(Service, "wake"):
                try:
                    self.assertTrue(Service(Studio(self.studio)).transcribe({"path": str(path)})["ok"] and fine)
                except SoundError as exc:
                    self.assertEqual((exc.code, fine), ("too_long", False), "refused at once, not after two hours of work")
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(path))["id"])
        self.assertEqual((r["state"], r["result"]["sentences"], r["rlink"]["checks"][1]["status"]), ("done", 60, "not_checked"), r)
        path.write_bytes(low + high + bytes(100000) + high)
        r = c.finish(c.tool("notes_transcribe", path=str(path))["id"])
        self.assertEqual((r["state"], r["rlink"]["checks"][1]["status"]), ("done", "failed"), r)
        self.assertIn("坏了一截", r["rlink"]["checks"][1]["reason"])

    def test_counting_frames_of_every_kind(self):
        """按格式的定义造帧：每种版本、层、码率、采样率。"""
        def mp3(version, layer, rate, kbps, pad):
            head = bytes([0xFF, 0xE0 | version << 3 | layer << 1 | 1, kbps << 4 | rate << 2 | pad << 1, 0xC0])
            size, seconds = sound._frame(head + bytes(8), 0)
            return head + bytes(size - 4), seconds
        cases = {(3, 1, 0, 9, 0): (417, 1152 / 44100), (3, 1, 1, 14, 0): (960, .024), (2, 1, 1, 8, 1): (193, .024), (0, 1, 2, 3, 0): (216, .072), (3, 2, 2, 10, 0): (864, .036), (3, 3, 0, 9, 1): (316, 384 / 44100)}
        path = self.base / "x.mp3"
        for key, (size, seconds) in cases.items():
            with self.subTest(key):
                frame, got = mp3(*key)
                self.assertEqual((len(frame), round(got, 9)), (size, round(seconds, 9)))
                path.write_bytes(b"ID3\x04\x00\x00\x00\x00\x02\x00" + bytes(256) + frame * 500)
                self.assertEqual(sound.count(path), (round(seconds * 500 * 1000), False))
        aac = bytes([0xFF, 0xF1, 0x50, 0x80, 200 >> 3, (200 & 7) << 5, 0xFC]) + bytes(193)
        path.write_bytes(aac * 441)
        self.assertEqual(sound.count(path), (10240, False))
        self.assertEqual(sound.sniff(path), "mp3")

    def test_a_half_copied_recording_is_not_called_complete(self):
        """从录音笔拷到一半拔了线。修前按剩下的内容算总长，回执上写着「读到了结尾」。"""
        def said(path):
            c = self.client()
            r = c.finish(c.tool("notes_transcribe", path=str(path))["id"])
            c.kill()
            check = next(k for k in r["rlink"]["checks"] if k["name"] == "recording_read_to_the_end")
            return r["state"], check["status"], check.get("reason", "")
        whole = self.recording([(0, 1), (440, 2), (0, 1), (880, 2), (0, 14)])   # 20 秒
        self.assertEqual(said(whole)[:2], ("done", "passed"))
        data = whole.read_bytes()
        cut = self.base / "一半.wav"
        cut.write_bytes(data[:44 + 8 * 32000])
        state, status, reason = said(cut)
        self.assertEqual((state, status), ("done", "failed"))
        self.assertIn("00:00:20，只读到 00:00:08", reason)
        for name, size in (("边录边写.wav", 0xFFFFFFFF), ("管道.wav", 0x7FFFF024)):   # 没写总长度：不说完整，也不说缺了
            (self.base / name).write_bytes(data[:40] + size.to_bytes(4, "little") + data[44:])
            self.assertEqual(said(self.base / name)[:2], ("done", "not_checked"), name)

    def test_what_a_file_states_about_its_length(self):
        path = self.base / "x"

        def stated(data):
            path.write_bytes(data)
            return sound.stated(path)
        wav = self.recording([(440, 3)]).read_bytes()
        self.assertEqual(stated(wav), 3000)
        self.assertEqual(stated(wav[:36] + b"LIST" + (5).to_bytes(4, "little") + b"notes\0" + wav[36:]), 3000, "other parts may stand before the sound")
        self.assertEqual(stated(wav[:40] + bytes(4) + wav[44:]), None)
        self.assertEqual(stated(wav[:28] + (16000).to_bytes(4, "little") + wav[32:]), 3000, "a wrong number of bytes per second, as some programs write it")
        self.assertEqual(stated(wav + b"LIST" + (4).to_bytes(4, "little") + b"note"), 3000, "a note behind the sound")
        self.assertEqual(stated(wav + wav), None, "two files in one: only the first is played")
        noted = wav + b"LIST" + (4).to_bytes(4, "little") + b"note"
        noted = noted[:4] + (len(noted) - 8).to_bytes(4, "little") + noted[8:]
        self.assertEqual((stated(noted), stated(noted + wav)), (3000, None), "the same with a note between them")
        large = b"RF64" + b"\xff" * 4 + b"WAVEds64" + (28).to_bytes(4, "little") + (0).to_bytes(8, "little") + (5 * 32000).to_bytes(8, "little") + bytes(12) + wav[12:40] + b"\xff" * 4 + wav[44:]
        self.assertEqual(stated(large), 5000, "files over 4 GB keep the size elsewhere")
        frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)      # 128 kbps，44.1 kHz，立体声
        for name, at in ((b"Info", 36), (b"Xing", 36), (b"VBRI", 36)):
            table = bytearray(frame)
            table[at:at + 4] = name
            if name == b"VBRI":
                table[at + 14:at + 18] = (1000).to_bytes(4, "big")
            else:
                table[at + 7], table[at + 8:at + 12] = 1, (1000).to_bytes(4, "big")
            self.assertEqual(stated(b"ID3\x04\x00\x00\x00\x00\x02\x00" + bytes(256) + bytes(table) + frame * 300), round(1000 * 1152 / 44.1), name)
        self.assertEqual(stated(b"ID3\x04\x00\x00\x01\x00\x00\x00" + bytes(1 << 21) + bytes(table) + frame * 300), round(1000 * 1152 / 44.1), "a large picture on the cover")
        self.assertEqual(stated(frame * 300), None)
        self.assertEqual(stated(b"\0\0\0\x18ftypM4A " + bytes(64)), False, "here the decoder reads what the file states")

    def test_a_recorder_that_lost_its_power(self):
        path = self.recording(SCRIPT)
        data = bytearray(path.read_bytes())
        data[4:8] = data[40:44] = bytes(4)
        path.write_bytes(data)
        r = self.client().tool("notes_transcribe", path=str(path))
        self.assertEqual((r["ok"], r["code"]), (False, "notes.empty"))
        self.assertIn("断了电", r["error"])

    def test_m4a_through_the_whole_service(self):
        from .encode import encode
        encode(tones([(0, 1), (440, 2), (0, 1), (880, 1), (0, 1)], 44100), 44100, self.base / "a.m4a", "aac")
        c = self.client()
        r = c.finish(c.tool("notes_transcribe", path=str(self.base / "a.m4a"))["id"])
        self.assertEqual((r["state"], r["result"]["sentences"]), ("done", 2), r)


if __name__ == "__main__":
    unittest.main()
