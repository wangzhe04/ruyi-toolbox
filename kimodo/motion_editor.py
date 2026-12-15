"""Local editor grants and guarded HyperLink project delivery. No CLI paths come from MCP."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

BASE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
import motion_hyperlink as rlink

GRANTS = BASE / "editor-projects"  # Outside the MCP studio.
ALIASES = re.compile("[a-z][a-z0-9_-]{0,31}")
SOURCE = re.compile(r"jobs/([0-9a-f]{32})/motion\.npz")
TYPES = {"ue": ".uasset", "godot": ".tscn", "blender": ".blend"}
MESH = re.compile(r"/Game/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), "utf8")


def direct(path):
    """Forbid redirects including Windows directory junctions and broken symlinks."""
    if path.resolve() != path or os.path.lexists(path) and not path.exists():
        raise ValueError("Redirected editor path")
    return path


def grant_file(alias):
    if not ALIASES.fullmatch(alias):
        raise ValueError("Invalid project alias")
    return direct(GRANTS / ("project-" + alias + ".json"))


def validate(grant):
    marker = direct(Path(grant["marker"]))
    engine = grant["engine"]
    if (not marker.is_absolute() or not marker.is_file() or
            not (engine == "godot" and marker.name == "project.godot"
                 or engine == "ue" and marker.suffix.lower() == ".uproject"
                 or engine == "blender" and marker.suffix.lower() == ".blend")):
        raise ValueError("Please grant a project.godot, .uproject or .blend file")
    if engine != "blender" and grant["write"]:
        binary = direct(Path(grant["binary"]))
        if (not binary.is_absolute() or not binary.is_file() or
                (engine == "ue" and binary.name.lower() != "unrealeditor-cmd.exe") or
                (engine == "godot" and not re.fullmatch(r"godot[\w.-]*\.exe", binary.name, re.I)) or
                rlink.sha256(binary) != grant["binarySha"]):
            raise ValueError("Invalid or changed editor binary. Regrant locally.")
    directory = marker.parent
    if engine == "ue":
        if not MESH.fullmatch(grant["mesh"]):
            raise ValueError("Please grant a /Game/.../SKM_Manny mesh path without extension")
        directory /= "Content"
        mesh = direct(directory / (grant["mesh"][6:] + ".uasset"))
        if not mesh.is_file():
            raise ValueError("Granted mesh unavailable")
    return direct(directory / "RuyiMotion")


def bind(alias, engine, marker, *, binary=None, mesh=None, writable=False):
    """Only invoked by the owner's local CLI, never routed from MCP."""
    grant = dict(marker=str(marker.resolve(strict=True)), engine=engine, write=writable, nonce=uuid.uuid4().hex)
    if engine == "ue":
        grant["mesh"] = mesh or "/Game/Characters/Mannequins/Meshes/SKM_Manny"
    if engine != "blender" and writable:
        if not binary:
            raise ValueError("Use --editor with a trusted local editor executable")
        exe = binary.resolve(strict=True)
        grant.update(binary=str(exe), binarySha=rlink.sha256(exe))
    validate(grant)
    path = grant_file(alias)
    path.parent.mkdir(exist_ok=True)
    with path.open("x", encoding="utf8") as stream:
        json.dump(grant, stream)


def project_state(alias, grant, ignore=None):
    folder = validate(grant)
    marker = Path(grant["marker"])
    stamp = dict(grant=grant, marker=rlink.sha256(marker))
    engine = grant["engine"]
    if engine == "ue":
        stamp["mesh"] = rlink.sha256(marker.parent / "Content" / (grant["mesh"][6:] + ".uasset"))
    pattern = re.compile(r"Ruyi_[0-9a-f]{32}" + re.escape(TYPES[engine]))
    files = []
    if folder.exists():
        for path in folder.iterdir():
            if pattern.fullmatch(path.name) and path != ignore and direct(path).is_file():
                stat = path.stat()
                files.append((stat.st_mtime_ns, path.name, stat.st_size))
    stamp["outputs"] = sorted(files, reverse=True)
    return dict(project=alias, engine=engine, writable=grant["write"], revision=rlink.delivery_digest(stamp),
                target=grant.get("mesh", TYPES[engine]), count=len(files),
                recent=[dict(asset=Path(name).stem, bytes=size) for _, name, size in stamp["outputs"][:16]])


def inspect_project(alias, asset=None):
    try:
        if alias is None:
            if asset is not None:
                raise ValueError("Supply the project alias for this asset")
            rows = []
            for path in sorted(GRANTS.glob("project-*.json"))[:128]:
                name = path.stem[8:]
                if ALIASES.fullmatch(name):
                    grant = read(grant_file(name))
                    rows.append(dict(project=name, engine=grant["engine"], writable=grant["write"]))
            return {"projects": rows}
        state = project_state(alias, read(grant_file(alias)))
        if asset is not None:
            from plugin import HOME
            if not re.fullmatch("Ruyi_[a-f0-9]{32}", asset):
                raise ValueError("Invalid asset")
            job = direct(HOME / "jobs" / asset[5:])
            status = read(direct(job / "status.json"))
            if (status.get("id") != job.name or status.get("rlink", {}).get("editor", {}).get("project") != alias
                    or rlink.checked_status(job, status).get("state") != "done"):
                raise ValueError("No current verified delivery for this project and asset")
            state["verifiedAsset"] = status["rlink"]["editor"]
        return state
    except (OSError, KeyError) as e:
        raise ValueError("Unknown or unavailable editor project") from e


def authorize(args, expected, home):
    data = inspect_project(args["project"])
    if not data["writable"] or data["revision"] != args["expectedRevision"]:
        raise ValueError("Project read-only or changed. Inspect the authorized project before editing.")
    path = args["source"]
    match = SOURCE.fullmatch(path)
    if not match or set(expected) != {path}:
        raise ValueError("Pin exactly one jobs/<id>/motion.npz in expectedSources")
    directory = direct(home / "jobs" / match[1])
    try:
        status = rlink.checked_status(directory, read(direct(directory / "status.json")))
        link = status.get("rlink", {})
        if (status["id"] != directory.name or status["state"] != "done" or
                link.get("operation") != "motion_compose" or not any(
                    x["path"] == path and x["sha256"] == expected[path] and x["type"] == "motion.clip"
                    for x in link["artifacts"])):
            raise ValueError("Expected an intact motion_compose job matching the pinned SHA-256.")
        return {x["path"]: x["sha256"] for x in link["artifacts"]}
    except (OSError, KeyError) as e:
        raise ValueError("Invalid source job") from e


def check_asset(editor, ident):
    if not re.fullmatch("[0-9a-f]{32}", ident) or editor["asset"] != "Ruyi_" + ident:
        raise ValueError("Invalid editor asset")
    grant = read(grant_file(editor["project"]))
    if grant["engine"] != editor["engine"] or not grant["write"]:
        raise ValueError("Editor grant changed")
    path = direct(validate(grant) / (editor["asset"] + TYPES[grant["engine"]]))
    if (not editor["reloaded"] or path.stat().st_size != editor["bytes"] or
            rlink.sha256(path) != editor["sha256"]):
        raise ValueError("Editor asset changed")


def prepare(tmp, request, hashes, master, job):
    import numpy as np
    from engine import arrays

    def snapshot(name):
        src = direct(job.parent / request["sourceJob"] / name)
        expected = hashes.get("jobs/" + request["sourceJob"] + "/" + name)
        if not expected:
            raise ValueError("Re-export via motion_compose with " +
                             ("unreal=true" if name.endswith(".ue.json") else "blender=true"))
        shutil.copyfile(src, tmp / name)
        if rlink.sha256(tmp / name) != expected:
            raise ValueError("Companion artifact changed")

    data = arrays(master)
    frames, joints = data["local_rot_mats"].shape[:2]
    if not 3 <= frames <= 3600 or joints not in rlink.SKELETONS:
        raise ValueError("Invalid master dimensions")
    request.update(frames=frames, joints=joints, samples=[0, frames // 2, frames - 1])
    if request["engine"] == "ue":
        snapshot("motion.ue.json")
        return
    snapshot("skeleton.json")
    sk = read(tmp / "skeleton.json")
    posed = data["posed_joints"][request["samples"]]
    if request["engine"] == "blender":
        snapshot("full.blend")
        posed = posed[..., [0, 2, 1]] * [1, -1, 1]
    else:
        from scipy.spatial.transform import Rotation
        q = Rotation.from_matrix(data["local_rot_mats"].reshape(-1, 3, 3)).as_quat()
        sk.update(rotations=q.reshape(frames, joints, 4).tolist(), origin=data["root_positions"].tolist())
        write(tmp / "skeleton.json", sk)
    request["expected"] = posed.tolist()


def invoke(tmp, request, grant, mode):
    request = dict(request, phase=mode)
    write(tmp / "input.json", request)
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PYTHON", "HF_", "HUGGINGFACE", "UE_PYTHON"))
           and not re.search("KEY|AUTH|PASSWORD|TOKEN|SECRET|CREDENTIAL", k.upper())}
    env["RUYI_EDITOR_REQUEST"] = str(tmp / "input.json")
    if grant["engine"] == "blender":
        command = [sys.executable, "-I", "-X", "utf8", BASE / "motion_editor_blender.py"]
    elif grant["engine"] == "godot":
        command = [grant["binary"], "--headless", "--path", Path(grant["marker"]).parent,
                   "--script", BASE / "motion_editor_godot.gd"]
    else:
        command = [grant["binary"], grant["marker"], "-run=pythonscript",
                   "-script=" + str(BASE / "motion_editor_ue.py"), "-stdout", "-nullrhi",
                   "-unattended", "-nosplash", "-nop4", "-NoSound", "-nosourcecontrol"]
    try:
        subprocess.run(command, cwd=tmp, stdin=subprocess.DEVNULL, env=env, check=True, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = read(tmp / (mode + ".json"))
        if (result["phase"] != mode or not 1 <= result["tracks"] <= 4096 or
                int(result["tracks"]) != result["tracks"] or result["frames"] != request["frames"]):
            raise ValueError("Invalid editor response")
        return result
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as e:
        raise RuntimeError(f"Editor {mode} failed. Inspect project before retrying. See the local job log.") from e


def deliver(job, args, progress):
    from plugin import source

    alias, path = args["project"], args["source"]
    home = job.parent.parent
    master = source(path, {".npz"}, 128)
    expected = {path: rlink.sha256(master)}
    grant = read(grant_file(alias))
    hashes = authorize(args, expected, home)
    engine, asset = grant["engine"], "Ruyi_" + job.name
    folder = validate(grant)
    output = direct(folder / (asset + TYPES[engine]))
    if output.exists():
        raise ValueError("Destination is occupied")
    request = dict(sourceJob=SOURCE.fullmatch(path)[1], marker=grant["marker"], mesh=grant.get("mesh"),
                   engine=engine, asset=asset, output=str(output))
    with tempfile.TemporaryDirectory(dir=job) as work:
        tmp = Path(work)
        prepare(tmp, request, hashes, master, job)
        progress("creating editor asset")
        if (read(grant_file(alias)) != grant or
                project_state(alias, grant)["revision"] != args["expectedRevision"]):
            raise ValueError("Project changed while queued")
        folder.mkdir(exist_ok=True)
        if direct(output).exists():
            raise ValueError("Destination is occupied")
        created = invoke(tmp, request, grant, "create")
        progress("reloading editor asset")
        if (read(grant_file(alias)) != grant or
                project_state(alias, grant, ignore=output)["revision"] != args["expectedRevision"]):
            raise ValueError("Editor grant or target changed")
        digest = rlink.sha256(direct(output))
        reloaded = invoke(tmp, request, grant, "reload")
        if created["tracks"] != reloaded["tracks"] or reloaded.get("posesVerified") is not True:
            raise ValueError("Editor did not verify native animation")
    if (read(grant_file(alias)) != grant or
            project_state(alias, grant, ignore=output)["revision"] != args["expectedRevision"]):
        raise ValueError("Editor grant revoked or target changed")
    editor = dict(project=alias, engine=engine, asset=asset, sha256=digest, bytes=output.stat().st_size,
                  frames=request["frames"], fps=30, tracks=int(reloaded["tracks"]), reloaded=True,
                  revision=project_state(alias, grant)["revision"], sampledFrames=request["samples"])
    check_asset(editor, job.name)
    write(job / "editor.json", editor)
    return editor


def main():
    parser = argparse.ArgumentParser(description="Authorize only trusted, closed editor projects. "
                                     "Editor startup may execute their plugins and scripts.")
    sub = parser.add_subparsers(dest="action", required=True)
    grant = sub.add_parser("grant")
    grant.add_argument("alias")
    grant.add_argument("engine", choices=tuple(TYPES))
    grant.add_argument("marker", type=Path)
    grant.add_argument("--editor", type=Path)
    grant.add_argument("--mesh")
    grant.add_argument("--trust-and-write", action="store_true", help="Allow local editor execution and new assets")
    sub.add_parser("revoke").add_argument("alias")
    sub.add_parser("list")
    args = parser.parse_args()
    if args.action == "grant":
        bind(args.alias, args.engine, args.marker, binary=args.editor, mesh=args.mesh, writable=args.trust_and_write)
    elif args.action == "revoke":
        grant_file(args.alias).unlink()
    print(json.dumps(inspect_project(None), indent=2))


if __name__ == "__main__":
    main()
