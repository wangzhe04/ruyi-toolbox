"""Offline HyperLink contract tests. Run using the Motion Engine runtime."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import engine
import motion_hyperlink as rlink
import plugin


class HyperLinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for sub in ("jobs", "inbox", "motions"):
            (self.root / sub).mkdir()
        for module in (plugin, engine):
            self.enterContext(patch.object(module, "HOME", self.root))
        self.clip = self.root / "inbox/a.npz"
        np.savez(self.clip, local_rot_mats=np.tile(np.eye(3), (16, 77, 1, 1)),
                 root_positions=np.tile([0., 1., 0.], (16, 1)))
        self.options = dict(idempotencyKey="e"*32, clips=[dict(source="inbox/a.npz")]*2,
                            expectedSources={"inbox/a.npz": rlink.sha256(self.clip)},
                            blender=False, blendFrames=4, expectedFrames=28)
        self.key = hashlib.sha256(("ruyi.hyperlink.v1/motion/" + "e"*32).encode()).hexdigest()[:32]
        self.job = self.root / "jobs" / self.key

    def submit(self):
        with patch.object(plugin.subprocess, "Popen", return_value=SimpleNamespace(pid=os.getpid())):
            return plugin.call("motion_compose", self.options)

    def test_submit_race_and_conflict(self):
        with patch.object(plugin.subprocess, "Popen", return_value=SimpleNamespace(pid=os.getpid())) as spawn:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: plugin.call("motion_compose", self.options), range(4)))
            self.assertEqual({item["id"] for item in results}, {self.key})
            self.assertEqual(spawn.call_count, 1)
            with self.assertRaisesRegex(ValueError, "conflict"):
                plugin.call("motion_compose", dict(self.options, expectedFrames=29))
            with self.assertRaisesRegex(ValueError, "conflict"):
                plugin.call("kimodo_review", dict(idempotencyKey="e"*32, source="inbox/a.npz"))
            self.assertEqual(spawn.call_count, 1)

    def test_admission_failures(self):
        with patch.object(plugin.subprocess, "Popen", side_effect=OSError("cannot launch")) as spawn:
            with self.assertRaisesRegex(OSError, "launch"):
                plugin.call("motion_compose", self.options)
            self.assertEqual(plugin.call("motion_compose", self.options)["state"], "failed")
            self.assertEqual(spawn.call_count, 1)
            (self.job / "status.json").unlink()
            with self.assertRaisesRegex(ValueError, "unknown"):
                plugin.call("motion_compose", self.options)
            self.assertEqual(spawn.call_count, 1)

    def test_bind_only_referenced_inputs(self):
        for path, error in (("inbox/a.npz", "version"), ("inbox/b.npz", "undeclared")):
            with self.assertRaisesRegex(ValueError, error):
                plugin.call("motion_compose", dict(self.options, expectedSources={path: "a"*64}))
        self.assertFalse(self.job.exists())

    def test_input_replaced_in_queue(self):
        self.submit()
        self.clip.write_bytes(b"changed")
        with redirect_stderr(io.StringIO()):
            engine.work(self.job)
        status = plugin.call("kimodo_status", dict(id=self.key))
        self.assertEqual(status["state"], "failed")
        self.assertIn("version changed", status["error"])
        self.assertEqual(rlink.snapshots, {})
        self.assertFalse((self.job / "motion.npz").exists())

    def test_snapshot_is_immutable(self):
        self.submit()
        original = self.clip.read_bytes()
        with rlink.capture_inputs(self.job, self.options, self.options["expectedSources"], plugin.source):
            self.clip.write_bytes(b"other")
            local = plugin.source("inbox/a.npz", {".npz"})
            self.assertEqual(local.read_bytes(), original)
        self.assertFalse(local.exists())

    def test_duration_guard(self):
        self.options["expectedFrames"] = 27
        self.submit()
        with redirect_stderr(io.StringIO()):
            engine.work(self.job)
        status = plugin.call("kimodo_status", dict(id=self.key))
        self.assertIn("Expected 27 frames", status["error"])
        self.assertFalse((self.job / "motion.npz").exists())

    def test_interrupted_admission_is_not_perpetually_running(self):
        self.submit()
        (self.job / "process.json").unlink()
        for stage in ("queued", "loading", "publishing"):
            path = self.job / "status.json"
            plugin.save(path, dict(id=self.key, state="running", stage=stage))
            os.utime(path, (1000, 1000))
            with self.assertRaisesRegex(ValueError, "unknown"):
                plugin.call("kimodo_status", dict(id=self.key))

    def test_delivery_metadata_changes_are_detected(self):
        self.submit()
        engine.work(self.job)
        path = self.job / "status.json"
        original = path.read_bytes()
        for mutate in (lambda s: s["rlink"]["artifacts"][0].update(frames=999, joints=34),
                       lambda s: s.update(files=[], rlink={**s["rlink"], "artifacts": []}),
                       lambda s: s.pop("rlink"),
                       lambda s: s["result"].update(frames=999)):
            changed = json.loads(original)
            mutate(changed)
            plugin.save(path, changed)
            self.assertEqual(self.submit()["code"], "motion.artifact_changed")
        path.write_bytes(original)
        (self.job / "delivery.json").unlink()
        self.assertEqual(self.submit()["code"], "motion.artifact_changed")

    def test_result_and_external_change(self):
        self.submit()
        engine.work(self.job)
        status = plugin.call("kimodo_status", dict(id=self.key))
        self.assertEqual(status["state"], "done", status.get("error"))
        manifest = status["rlink"]
        self.assertEqual(manifest["sourceHashes"], self.options["expectedSources"])
        self.assertEqual([x["path"] for x in manifest["artifacts"]], status["files"])
        primary = next(x for x in manifest["artifacts"] if x["role"] == "master")
        self.assertEqual((primary["joints"], primary["frames"], primary["fps"]), (77, 28, 30))
        seam = manifest["seams"][0]
        self.assertEqual((seam["startFrame"], seam["endExclusive"]), (12, 16))
        spans = manifest["timeline"]["ranges"]
        self.assertEqual([(x["startFrame"], x["endExclusive"]) for x in spans], [(0, 16), (12, 28)])
        self.assertEqual(seam["maxRootStepMetres"], 0.)
        self.assertEqual({x["name"]: x["status"] for x in manifest["checks"]},
                         dict(artifact_integrity="passed", seam_sliding="inconclusive",
                              ue_asset_reload="not_verified"))
        self.assertEqual(self.submit(), status)
        stale = self.root / primary["path"]
        stale.write_bytes(b"x" * primary["bytes"])
        self.assertEqual(self.submit()["code"], "motion.artifact_changed")
        stale.unlink()
        self.assertEqual(self.submit()["code"], "motion.artifact_changed")

    def test_inherit_estimated_lineage_only_for_matching_bytes(self):
        parent = self.root / "jobs" / ("b"*32)
        parent.mkdir()
        clip = parent / "motion.npz"
        clip.write_bytes(self.clip.read_bytes())
        name = clip.relative_to(self.root).as_posix()
        item = dict(path=name, sha256=rlink.sha256(clip), fidelity="contains_estimated_pose")
        result = dict(state="done", id=parent.name, rlink=dict(schema=rlink.SCHEMA, artifacts=[item]))
        plugin.save(parent / "status.json", result)
        plugin.save(parent / "delivery.json", dict(sha256=rlink.delivery_digest(result)))
        self.assertEqual(rlink.source_fidelity(self.root, name, "c"*64), "untracked")
        self.options["clips"] = [dict(source=name), dict(source="inbox/a.npz")]
        self.submit()
        engine.work(self.job)
        status = plugin.call("kimodo_status", dict(id=self.key))
        primary = next(x for x in status["rlink"]["artifacts"] if x["role"] == "master")
        self.assertEqual(primary["fidelity"], "contains_estimated_pose")

    def test_proxy_and_amass_are_not_masters(self):
        self.assertEqual(rlink.kind("motion.json", {}), ("motion.proxy", "proxy"))
        self.assertEqual(rlink.kind("motion.npz", dict(to="amass")), ("motion.export", "export"))
        self.assertEqual(rlink.kind("motion_amass.npz", {}), ("motion.export", "export"))
        self.assertEqual(rlink.kind("animation.blend", {})[1], "proxy")

    def test_legacy_job(self):
        self.job.mkdir()
        old = dict(id=self.key, state="done", files=["jobs/old/motion.npz"])
        plugin.save(self.job / "status.json", old)
        self.assertEqual(plugin.call("kimodo_status", dict(id=self.key)), old)

    def test_protocol_negotiation(self):
        for version in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
            requests = [dict(id=1, method="initialize", params=dict(protocolVersion=version)),
                        dict(id=2, method="tools/call", params=dict(name="kimodo_info"))]
            messages = b"".join(json.dumps(x).encode() + b"\n" for x in requests)
            with patch.object(plugin.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(messages))), \
                    redirect_stdout(io.StringIO()) as out:
                plugin.serve()
            result = json.loads(out.getvalue().splitlines()[1])["result"]
            text = json.loads(result["content"][0]["text"])
            self.assertEqual(text["rlink"]["schema"], "ruyi.hyperlink.v1")
            if version >= "2025-06-18":
                self.assertEqual(result["structuredContent"], text)
            else:
                self.assertNotIn("structuredContent", result)


if __name__ == "__main__":
    unittest.main()
