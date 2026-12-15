"""Ruyi HyperLink v1 motion metadata. Only workers import numerical packages."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

SCHEMA = "ruyi.hyperlink.v1"
SUBMIT = ("kimodo_generate", "kimodo_review", "kimodo_convert", "kimodo_score", "motion_compose",
          "motion_editor_import")
SKELETONS = {22: "smplx22", 30: "somaskel30", 34: "g1skel34", 77: "somaskel77"}

# Each worker owns exactly one job and one private copy of its named inputs.
snapshots = {}


def capabilities():
    return dict(schema=SCHEMA, profile="motion", operations=list(SUBMIT),
                capabilities=dict(idempotencyKey=True, expectedSources=True, artifactHashes="sha256",
                                  seamEvidence=True, preserveDuration=True, localRegeneration=True, qualityAttempts=4,
                                  verifyUnrealAsset=False, editorReload=["ue", "godot", "blender"],
                                  editorGrants="local", cancel="cooperative"),
                limits=dict(composeFrames=3600, reviewFrames=240, samples=8, clips=24),
                timeline=dict(fps=30, frameBase=0, endExclusive=True))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sources(args):
    names = [args[key] for key in ("source", "constraintFile") if key in args]
    names.extend(args.get("motions", []))
    if "replaceRange" in args:
        names.append(args["replaceRange"]["source"])
    for group in ("clips", "pins"):
        names.extend(item["source"] for item in args.get(group, []))
    return list(dict.fromkeys(names))


def verify_inputs(args, expected, source):
    if expected.keys() - set(sources(args)):
        raise ValueError("expectedSources contains an undeclared source")
    for name, digest in expected.items():
        path = source(name, {".json", ".npz", ".bvh", ".csv", ".webm", ".mp4"}, 128)
        if sha256(path) != digest:
            raise ValueError("Source version changed. Refresh the artifact before editing.")


@contextmanager
def capture_inputs(job, args, expected, source):
    """Check the exact bytes used after queueing, even if an inbox file is replaced."""
    hashes = {}
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        try:
            for index, name in enumerate(sources(args)):
                path = source(name, {".json", ".npz", ".bvh", ".csv", ".webm", ".mp4"}, 128)
                local = Path(tmp) / (str(index) + path.suffix.lower())
                shutil.copyfile(path, local)
                snapshots[name] = local
            verify_inputs(args, expected, source)
            for name, local in snapshots.items():
                hashes[name] = expected.get(name) or sha256(local)
            yield hashes
        finally:
            snapshots.clear()


def fingerprint(job, relative):
    root = job.parent.parent.resolve()
    name = Path(relative)
    path = root / name
    if (name.is_absolute() or name.drive or len(name.parts) < 3 or ".." in name.parts
            or name.parts[0] not in ("jobs", "motions") or name.parts[1] != job.name
            or name.as_posix() != relative or ":" in relative or path.resolve(strict=True) != path
            or not path.is_file() or path.stat().st_size <= 0):
        raise ValueError("Invalid artifact")
    return dict(bytes=path.stat().st_size, sha256=sha256(path))


def delivery_digest(status):
    # Independent checksum for accidental edits to status, roles and timeline.
    # This is not a signature or a trust boundary against a local writer.
    payload = json.dumps(status, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


def checked_status(job, status):
    """A delivered file may have been edited outside the engine. Never attest stale bytes."""
    if status["state"] != "done":
        return status
    try:
        stamp = job / "delivery.json"
        if not stamp.exists() and "rlink" not in status:
            request = job / "request.json"
            if not request.exists() or "expectedSources" not in json.loads(request.read_text("utf8")):
                # Completed by a pre-HyperLink engine. Do not invent a receipt.
                return status
        if json.loads(stamp.read_text("utf8")) != {"sha256": delivery_digest(status)}:
            raise ValueError("Delivery receipt changed")
        manifest = status["rlink"]
        items = manifest["artifacts"]
        if (manifest["schema"] != SCHEMA or manifest["profile"] != "motion"
                or not items and manifest["operation"] != "kimodo_score"
                or [item["path"] for item in items] != status["files"]):
            raise ValueError("Artifact list changed")
        for item in items:
            if fingerprint(job, item["path"]) != dict(bytes=item["bytes"], sha256=item["sha256"]):
                raise ValueError("Artifact changed")
        if manifest["operation"] == "motion_editor_import":
            from motion_editor import check_asset
            check_asset(manifest["editor"], job.name)
    except (OSError, KeyError, TypeError, ValueError):
        return dict(id=job.name, state="failed", code="motion.artifact_changed",
                    error="An artifact is missing or changed. Inspect the original job before reuse.")
    return status


def seam_evidence(data, sk, seams):
    import numpy as np
    # Match the four Kimodo contact channels (SOMA77 also has toe end joints).
    indices = sk.left_foot_joint_idx[:2] + sk.right_foot_joint_idx[:2]
    result = []
    for seam in seams:
        start = seam["startFrame"]
        end = start + seam["frames"]
        step = np.linalg.norm(np.diff(data["root_positions"][start:end], axis=0), axis=-1)
        peak = int(step.argmax()) + start
        foot = data["posed_joints"][start:end, indices].astype(float)
        contact = data["foot_contacts"][start:end] > .5
        both = contact[1:] & contact[:-1]
        drift = np.linalg.norm(np.diff(foot[..., [0, 2]], axis=0), axis=-1)[both]
        rot = data["local_rot_mats"][start:end].astype(float)
        # trace(A @ B.T) for neighboring local rotation matrices
        trace = np.sum(rot[:-1] * rot[1:], axis=(-2, -1))
        angles = np.degrees(np.arccos(np.clip((trace - 1) / 2, -1, 1)))
        result.append(dict(
            startFrame=start, endExclusive=end, maxRootStepMetres=float(step.max()),
            peakPair=[peak, peak+1], contactCorrectionMetres=seam["contactCorrectionMetres"],
            contactPairs=int(both.any(axis=1).sum()),
            maxContactStepMetres=float(drift.max()) if drift.size else None,
            minFootHeightMetres=float(foot[..., 1].min()), peakRotationDegrees=float(angles.max())))
    return result


def outputs(operation, args, result):
    """Publish only declared outputs. No lock files, logs, scratch files or commands."""
    if operation == "kimodo_generate":
        model = result["model"]
        suffix = "g1-csv.csv" if "-G1-" in model else "amass.npz" if "-SMPLX-" in model else "soma-bvh.bvh"
        for index in range(result["samples"]):
            for name in ("motion.npz", "meta.json", "constraints.json", "motion_" + suffix):
                yield f"{index+1:02d}/{name}"
    elif operation == "motion_compose":
        yield from ("motion.npz", "edit.json")
        if result["unreal"]:
            yield from ("motion.ue.json", "Import_Ruyi.py")
        if args.get("blender", True):
            yield from ("skeleton.json", "source.fbx", "full.blend")
    elif operation == "motion_editor_import":
        yield "editor.json"
    elif operation == "kimodo_convert":
        from engine import EXT
        yield "motion" + EXT[result["format"]]


def kind(name, args):
    if name == "editor.json":
        return "editor.report", "metadata"
    if name == "motion.npz" and args.get("to", "kimodo") == "kimodo":
        return "motion.clip", "master"
    if name == "full.blend":
        return "blender", "export"
    if name == "animation.blend":
        return "blender", "proxy"
    if name == "motion.ue.json":
        return "unreal.bundle", "export"
    if name == "Import_Ruyi.py":
        return "unreal.script", "export"
    if name == "motion.json":
        return "motion.proxy", "proxy"
    if name == "review.mp4":
        return "video", "preview"
    if name in ("report.json", "edit.json"):
        return "report", "metadata"
    if name.endswith(".json"):
        return "metadata", "metadata"
    return "motion.export", "export"


def source_fidelity(home, name, digest):
    """Only inherit known fidelity from a matching parent output, never a path alone."""
    relative = Path(name)
    if relative.suffix.lower() == ".json":
        return "contains_estimated_pose"
    if len(relative.parts) < 3 or relative.parts[0] != "jobs":
        return "untracked"
    status_path = home / "jobs" / relative.parts[1] / "status.json"
    try:
        if status_path.resolve(strict=True) != status_path or status_path.stat().st_size > 4 * 1024**2:
            return "untracked"
        status = json.loads(status_path.read_text("utf8"))
        stamp = status_path.with_name("delivery.json")
        if stamp.resolve(strict=True) != stamp or json.loads(stamp.read_text("utf8")) != {"sha256": delivery_digest(status)}:
            return "untracked"
        if status["state"] == "done" and status["id"] == relative.parts[1] and status["rlink"]["schema"] == SCHEMA:
            for item in status["rlink"]["artifacts"]:
                if item["path"] == name and item["sha256"] == digest:
                    value = item.get("fidelity")
                    if value in ("contains_estimated_pose", "retargeted", "generated", "native_skeleton"):
                        return value
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return "untracked"


def timeline(result):
    """Keep both source mappings in overlap regions. Frame ends are exclusive."""
    ranges = []
    for i, clip in enumerate(result["clips"]):
        start = result["seams"][i-1]["startFrame"] if i else 0
        ranges.append(dict(source=clip["source"], sourceStart=clip["startFrame"], sourceEnd=clip["endFrame"],
                           sourceFps=clip["sourceFps"], startFrame=start, endExclusive=start+clip["frames"]))
    return dict(fps=result["fps"], frameBase=0, endExclusive=True, blend="smoothstep", ranges=ranges)

def describe(job, operation, args, result, hashes):
    home = job.parent.parent
    paths = [job / rel for rel in outputs(operation, args, result)]
    review = result if operation == "kimodo_review" else result.get("review")
    if review:
        paths.extend(home / "motions" / job.name / filename for filename in
                     ("animation.blend", "review.mp4", "motion.json", "report.json"))
    checks = []
    items, seams = [], []
    inherited = {source_fidelity(home, path, digest) for path, digest in hashes.items()}
    for path in sorted(paths, key=lambda p: p.as_posix()):
        relative = path.relative_to(home).as_posix()
        typ, role = kind(path.name, args)
        item = dict(path=relative, type=typ, role=role, **fingerprint(job, relative))
        if typ in ("motion.clip", "motion.export"):
            if operation == "kimodo_generate":
                item["fidelity"] = "generated"
            elif "contains_estimated_pose" in inherited:
                item["fidelity"] = "contains_estimated_pose"
            elif "retargeted" in inherited or len({c["input"] for c in result.get("clips", [])}) > 1:
                item["fidelity"] = "retargeted"
            elif "untracked" in inherited or operation == "kimodo_convert":
                item["fidelity"] = "untracked"
            else:
                item["fidelity"] = "native_skeleton"
        if typ == "motion.clip":
            import numpy as np
            from engine import arrays
            data = arrays(path)
            rotations = data["local_rot_mats"]
            frames, joints = rotations.shape[:2]
            if (not frames or rotations.shape != (frames, joints, 3, 3)
                    or data["root_positions"].shape != (frames, 3)
                    or frames != result.get("frames", frames) or joints != result.get("joints", joints)
                    or not np.isfinite(rotations).all() or not np.isfinite(data["root_positions"]).all()):
                raise ValueError("Invalid motion artifact")
            item.update(skeleton=SKELETONS[joints], joints=joints, frames=frames, fps=result.get("fps", 30),
                        unit="m", up="Y", representation="local_rotation_matrices")
            if operation == "kimodo_generate":
                item["candidate"] = int(path.parent.name)
            if operation == "motion_compose":
                from compose import skeleton
                seams = seam_evidence(data, skeleton(joints), result["seams"])
        elif review and role in ("proxy", "preview"):
            item.update(frames=review["frameCount"], fps=review["fps"],
                        skeleton="ruyi.motion.v1", joints=15, fidelity="proxy")
            if operation == "kimodo_generate":
                item["candidate"] = 1
        items.append(item)
    if items:
        checks.append(dict(name="artifact_integrity", status="passed"))
    if seams:
        checks.append(dict(name="seam_sliding", status="inconclusive",
                           reason="Contact labels depend on velocity. Verify the target rig and ground."))
    if result.get("unreal"):
        checks.append(dict(name="ue_asset_reload", status="not_verified"))
    manifest = dict(schema=SCHEMA, profile="motion", operation=operation, sources=list(hashes), sourceHashes=hashes,
                    artifacts=items, checks=checks, seams=seams)
    if operation == "motion_compose":
        manifest["timeline"] = timeline(result)
    if operation == "motion_editor_import":
        manifest["editor"] = result
        checks.append(dict(name="editor_asset_reload", status="passed"))
    if operation == "kimodo_generate" and "quality" in result:
        manifest["quality"] = result["quality"]
        checks.append(dict(name="numerical_quality", status="passed"))
    if operation == "kimodo_generate" and "replaceRange" in result:
        manifest["replaceRange"] = result["replaceRange"]
        checks.append(dict(name="outside_unchanged", status="passed"))
    if operation == "motion_compose":
        manifest["settings"] = {k: args[k] for k in ("alignHeading","stabilizeFeet","rootMotion","blender") if k in args}
        manifest["settings"]["unreal"] = result["unreal"]
    return manifest
