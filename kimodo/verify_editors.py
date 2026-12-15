"""Opt-in real MCP test using the installed runtime, an intact compose job and locally trusted projects."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


def exercise(server, job, aliases):
    def send(method, **params):
        packet = dict(jsonrpc="2.0", id=1, method=method, params=params)
        server.stdin.write(json.dumps(packet) + "\n")
        server.stdin.flush()
        result = json.loads(server.stdout.readline())["result"]
        if result.get("isError"):
            raise ValueError(result["content"][0]["text"])
        return result

    def tool(name, **args):
        return send("tools/call", name=name, arguments=args)["structuredContent"]

    send("initialize", protocolVersion="2025-11-25")
    status = tool("kimodo_status", id=job)
    check(status["state"] == "done" and status["rlink"]["operation"] == "motion_compose", "Need a compose job")
    source = next(x for x in status["rlink"]["artifacts"] if x["type"] == "motion.clip")
    for alias in aliases:
        project = tool("motion_editor_inspect", project=alias)
        args = dict(project=alias, expectedRevision=project["revision"], source=source["path"],
                    expectedSources={source["path"]: source["sha256"]}, idempotencyKey=uuid.uuid4().hex)
        task = tool("motion_editor_import", **args)
        print(alias, task["id"], flush=True)
        while task["state"] == "running":
            task = tool("kimodo_status", id=task["id"], wait=10)
        check(task["state"] == "done", task.get("error", task["state"]))
        report = task["rlink"]["editor"]
        check(report["reloaded"] and report["frames"] == source["frames"] and
              report["engine"] == project["engine"] and report["project"] == alias, "Invalid reload report")
        after = tool("motion_editor_inspect", project=alias, asset=report["asset"])
        check(after["verifiedAsset"] == report and after["count"] == project["count"] + 1 and
              after["revision"] == report["revision"], "Native project verification failed")
        replay = tool("motion_editor_import", **args)
        check(replay == task, "Duplicate import on identical retry")
        print("PASS", json.dumps(report), flush=True)


def main():
    parser = argparse.ArgumentParser(description="Create one native editor asset per authorized test project.")
    parser.add_argument("job", help="32-character motion_compose job ID")
    parser.add_argument("projects", nargs="+", help="Registered writable aliases")
    options = parser.parse_args()
    check(re.fullmatch("[a-f0-9]{32}", options.job), "Invalid job")
    base = Path(__file__).resolve().parent
    with subprocess.Popen([sys.executable, "-I", "-X", "utf8", base / "plugin.py", "serve"],
                          cwd=base, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf8") as server:
        try:
            exercise(server, options.job, options.projects)
        finally:
            server.stdin.close()


if __name__ == "__main__":
    main()
