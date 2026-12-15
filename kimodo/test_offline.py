"""Black-box test against installed Ruyi stdio registrations; no user prompt or network required."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time


def test(entry, full):
    run = json.loads(entry.read_text("utf8"))["run"]
    server = subprocess.Popen([run["command"], *run["args"]], cwd=run["cwd"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, encoding="utf8")

    def rpc(method, **params):
        msg = dict(jsonrpc="2.0", id=1, method=method, params=params)
        server.stdin.write(json.dumps(msg) + "\n")
        server.stdin.flush()
        result = json.loads(server.stdout.readline())["result"]
        if method != "tools/call":
            return result
        if result.get("isError"):
            raise ValueError(result)
        return json.loads(result["content"][0]["text"])

    def tool(name, **args):
        return rpc("tools/call", name="motion_compose" if name == "compose" else "kimodo_" + name, arguments=args)

    def complete(name, **args):
        job = tool(name, **args)
        print(job, flush=True)
        end = time.time() + 900
        while job["state"] == "running" and time.time() < end:
            job = tool("status", id=job["id"], wait=10)
        if job["state"] != "done":
            raise RuntimeError(job)
        for file in job["files"]:
            assert (root / file).stat().st_size
        if info.get("rlink", {}).get("schema") == "ruyi.hyperlink.v1":
            link = job["rlink"]
            assert link["profile"] == "motion" and link["schema"] == info["rlink"]["schema"]
            assert [a["path"] for a in link["artifacts"]] == job["files"]
            for item in link["artifacts"]:
                path = root / item["path"]
                assert item["bytes"] == path.stat().st_size
                with path.open("rb") as stream:
                    assert hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"]
        print(job["state"], job["result"].get("model", name), job["files"][:3], flush=True)
        return job

    try:
        rpc("initialize", protocolVersion="2025-03-26", capabilities={}, clientInfo={"name": "Ruyi", "version": "1"})
        print([t["name"] for t in rpc("tools/list")["tools"]], flush=True)
        info = tool("info")
        root = Path(info["root"])
        for bad in ["../models.json", "jobs/../../models.json", "C:/windows/a.npz", "inbox/a.npz:foo"]:
            try:
                tool("convert", source=bad, to="amass")
            except ValueError:
                continue
            raise AssertionError("Invalid source accepted")
        prompts = [{"text": "A person walks forward.", "seconds": 2}]
        sample = complete("generate", segments=prompts, steps=32, samples=2, seed=76, review=True,
                          constraints=[dict(type="root2d", frame_indices=[0, 59], smooth_root_2d=[[0, 0], [0, 2]])])
        assert sample["result"]["review"]["frameCount"] == 60
        motions = [p for p in sample["files"] if p.endswith("/motion.npz")]
        assert len(motions) == 2
        joined = complete("compose", clips=[dict(source=p) for p in motions], blendFrames=12)
        assert joined["result"]["frames"] == 108 and joined["result"]["joints"] == 77
        if "rlink" in joined:
            items = sample["rlink"]["artifacts"]
            assert [a["candidate"] for a in items if a["role"] == "master"] == [1, 2]
            assert any(a["role"] == "proxy" and a["joints"] == 15 for a in items)
            link = joined["rlink"]
            assert link["sources"] == motions
            assert link["timeline"]["ranges"][1]["startFrame"] == 48
            assert link["seams"][0]["endExclusive"] == 60
            assert {x["name"]: x["status"] for x in link["checks"]}["ue_asset_reload"] == "not_verified"
        assert {"motion.npz", "full.blend", "source.fbx", "motion.ue.json", "Import_Ruyi.py"} <= {
            Path(p).name for p in joined["files"]}
        complete("convert", source=next(p for p in sample["files"] if p.endswith(".bvh")), to="kimodo")
        if not full:
            return
        print(complete("score", text=prompts[0]["text"], motions=motions)["result"], flush=True)
        complete("generate", segments=prompts + [{"text": "The person waves.", "seconds": 2}], steps=15,
                 guidance="separated", weights=[2, 2], pins=[
                     dict(type="fullbody", source=motions[0], frames=[0, 59], targetFrames=[0, 119]),
                     dict(type="left-hand", source=motions[0], frames=[30])])
        for model in info["models"][1:]:
            job = complete("generate", model=model, segments=prompts, steps=10)
            suffix = ".csv" if "-G1-" in model else "_amass.npz" if "SMPLX" in model else None
            if suffix:
                complete("convert", source=next(p for p in job["files"] if p.endswith(suffix)), to="kimodo")
    finally:
        server.stdin.close()
        server.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("entry", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    test(args.entry, args.full)
