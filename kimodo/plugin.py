"""Ruyi Motion Engine. stdio stays light. Each heavy operation runs in a private directory."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

BASE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
import motion_hyperlink as rlink
import ruyi_compute as compute

HOME = BASE / "studio"
HUB = BASE / "models/hub"
LOCK = json.loads((BASE / "models.json").read_text("utf8"))
MODELS = [k.split("/")[1] for k in LOCK if k.startswith("nvidia/Kimodo-")]
DEFAULT = "Kimodo-SOMA-RP-v1.2"
VERSION = "1.2.0"
TOOLS = {}


def offline():
    for name in ("HF_TOKEN", "HF_TOKEN_PATH", "HUGGING_FACE_HUB_TOKEN", "CHECKPOINT_DIR", "HF_MODE",
                 "TRANSFORMERS_CACHE", "HF_ENDPOINT", "TEXT_ENCODER_URL", "TEXT_ENCODERS_DIR",
                 "HUGGINGFACE_CACHE_DIR", "HUGGINGFACE_HUB_CACHE"):
        os.environ.pop(name, None)
    os.environ.update(HF_HOME=str(HUB.parent), HF_HUB_CACHE=str(HUB), LOCAL_CACHE="true",
                      HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", GRADIO_ANALYTICS_ENABLED="False",
                      TEXT_ENCODER_MODE="local", TEXT_ENCODER="llm2vec", SERVER_NAME="127.0.0.1",
                      SERVER_PORT="7860", GRADIO_SERVER_NAME="127.0.0.1",
                      TOKENIZERS_PARALLELISM="false", kimodo_EMBED_CACHE_DIR=str(HOME / "embeddings"),
                      TEXT_ENCODER_DEVICE=os.getenv("RUYI_KIMODO_ENCODER", "cpu"))


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2), "utf8")
    # Windows readers can briefly hold the target without FILE_SHARE_DELETE.
    for attempt in range(50):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(.02)


def read(path):
    return json.loads(path.read_text("utf8"))


def source(name, extensions, limit=64):
    if (not isinstance(name, str) or not name.startswith(("inbox/", "jobs/", "motions/"))
            or "\\" in name or ":" in name or ".." in name.split("/")):
        raise ValueError("Use a relative inbox/file or jobs/<id>/... path")
    root = HOME.resolve()
    if name in rlink.snapshots:
        path = rlink.snapshots[name]
    else:
        path = (root / name).resolve(strict=True)
    if (not path.is_relative_to(root) or path.relative_to(root).parts[0] not in ("inbox", "jobs", "motions")
            or not path.is_file() or path.suffix.lower() not in extensions
            or not 0 < path.stat().st_size <= limit * 1024**2):
        raise ValueError("Invalid input type, location or size")
    return path


def ready_models():
    return [m for m in MODELS if any((HUB / ("models--nvidia--" + m)).glob("snapshots/*/model.safetensors"))]


def tool(name, description, props, required=()):
    if name in rlink.SUBMIT:
        props.update(
            idempotencyKey=dict(ID, description="Optional unique request key. Reuse ONLY for identical retries."),
            expectedSources=dict(type="object", maxProperties=65, propertyNames=dict(maxLength=512),
                                 additionalProperties=dict(type="string", pattern="^[a-f0-9]{64}$"),
                                 description="Bind any declared source path to its expected SHA-256."))
    TOOLS[name] = dict(name=name, description=description, inputSchema={
        "type": "object", "properties": props, "required": list(required), "additionalProperties": False})


def enum(*values):
    return dict(type="string", enum=list(values))


def number(low, high, kind="integer"):
    return dict(type=kind, minimum=low, maximum=high)


def array(item, count):
    return dict(type="array", items=item, minItems=1, maxItems=count)


def string(description):
    return dict(type="string", description=description, minLength=1, maxLength=512)


BOOL = {"type": "boolean"}
FILE = string("Relative path from kimodo_info, e.g. inbox/a.npz or jobs/<id>/01/motion.npz")
ID = {"type": "string", "pattern": "^[a-f0-9]{32}$"}
TYPES = ("root2d", "fullbody", "left-hand", "right-hand", "left-foot", "right-foot", "end-effector")
FORMATS = ("kimodo", "soma-bvh", "g1-csv", "amass")
tool("kimodo_info", "List offline models, inbox, recent jobs, constraints and workflow. Start here.", {})
tool("kimodo_generate", "Create local 3D motion. One English prompt per segment. "
     "Returns a job id. Poll kimodo_status. NPZ + demo examples + skeleton-specific export. "
     "Use pins to preserve key poses or hands/feet from previous NPZ. 30 fps, metres, Y up.", {
         "model": enum(*MODELS),
         "device": enum("auto", "cuda", "cpu"),
         "segments": array(dict(type="object", properties={
             "text": dict(type="string", maxLength=512, description="English. Empty for constraints only."),
             "seconds": number(1, 10, "number")},
             required=["text", "seconds"], additionalProperties=False), 32),
         "samples": number(1, 8), "seed": number(0, 4294967295), "steps": number(1, 1000),
         "transition": number(1, 29), "postprocess": BOOL, "standardTPose": BOOL,
         "heading": number(-6.284, 6.284, "number"), "rootMargin": number(0, 1, "number"),
         "guidance": enum("nocfg", "regular", "separated"),
         "weights": array(number(0, 30, "number"), 2),
         "constraints": array(dict(type="object", description="Kimodo constraints.json item. "
                                   "root2d uses frame_indices and smooth_root_2d [[x,z],...]."), 128),
         "constraintFile": FILE,
         "pins": array(dict(type="object", properties={
             "source": FILE, "type": enum(*TYPES[1:-1]), "frames": array(number(0, 9599), 9600),
             "targetFrames": array(number(0, 9599), 9600)}, required=["source", "type", "frames"],
             additionalProperties=False), 64),
         "quality": dict(type="object", additionalProperties=False,
             description="Optional numerical gate. Retry with consecutive seeds on failure only. Missing contact evidence fails a contact limit.",
             properties={"attempts": number(1, 4), "maxRootStepMetres": number(0, 10, "number"),
                         "peakRotationDegrees": number(0, 180, "number"), "maxContactStepMetres": number(0, 5, "number")},
             anyOf=[dict(required=[key]) for key in ("maxRootStepMetres", "peakRotationDegrees", "maxContactStepMetres")]),
         "replaceRange": dict(type="object", additionalProperties=False,
             description="Regenerate just this span of a matched master, bind expectedSources. Prompt duration must equal the interval at 30 fps, minimum 1s (center trimmed for shorter edits). Pins are relative to the span.",
             properties=dict(source=FILE, startFrame=number(0, 9599), endFrame=number(1, 9600), blendFrames=number(2, 120)),
             required=["source", "startFrame", "endFrame"]),
         "review": BOOL}, ["segments"])
tool("kimodo_convert", "Convert Kimodo NPZ to/from SOMA BVH, G1 MuJoCo CSV or SMPL-X AMASS. Poll status.", {
    "source": FILE, "from": enum(*FORMATS), "to": enum(*FORMATS), "sourceFps": number(1, 240, "number"),
    "zUp": BOOL, "mujocoRestZero": BOOL, "standardTPose": BOOL}, ["source", "to"])
tool("kimodo_review", "Retarget video, motion.json or Kimodo NPZ with Blender. Produces .blend, review.mp4, "
     "motion.json and report.json. At most 240 frames.", {
         "source": FILE, "seconds": number(.1, 10, "number"), "start": number(0, 3600, "number"),
         "fps": {"type": "integer", "enum": [24, 25, 30, 60]}, "sourceFps": number(1, 120, "number"),
         "rig": enum("reference", "hero", "compact"), "facing": enum("auto", "front", "back"),
         "description": string("Label"), "passes": number(0, 3), "step": number(1, 60),
         "focusSeconds": number(0, 10, "number")}, ["source"])
tool("kimodo_score", "Rank SOMA NPZ samples by cosine similarity to an English prompt using local TMR. Poll status.",
     {"text": string("One motion description"), "motions": array(FILE, 32),
      "device": enum("auto", "cuda", "cpu")}, ["text", "motions"])
tool("motion_compose", "Full skeleton export or stitch clips in order. Prefer original Kimodo motion.npz "
     "over 15-point motion.json from kimodo_review (video pose estimate). One clip exports, 2+ crossfade "
     "with quaternion blending. Source frames zero-based, endFrame exclusive. Output motion.npz at 30 fps, "
     "full.blend and source.fbx. UE5 Manny/Quinn: run Import_Ruyi.py beside motion.ue.json on the selected "
     "Skeletal Mesh. G1 only combines with G1, without UE. Poll kimodo_status.", {
         "clips": array(dict(type="object", properties={
             "source": FILE, "startFrame": number(0, 9599), "endFrame": number(3, 9600),
             "sourceFps": number(1, 240, "number"),
             "blendFrames": dict(number(3, 120), description="Override overlap into this clip after resampling.")},
             required=["source"], additionalProperties=False), 24),
         "blendFrames": number(3, 120), "alignHeading": BOOL, "stabilizeFeet": BOOL,
         "expectedFrames": dict(number(3, 3600), description="Reject if the output duration changes (30 fps)."),
         "unreal": BOOL, "blender": BOOL,
         "rootMotion": dict(enum("travel", "inPlace", "pelvis"),
                            description="UE only: moving root (default), stationary, or pelvis travel.")}, ["clips"])
tool("kimodo_status", "Poll a job. Optionally wait up to 15 seconds. Returns relative artifact names.",
     {"id": ID, "wait": number(0, 15)}, ["id"])
tool("kimodo_cancel", "Request cancellation of one running job.", {"id": ID}, ["id"])
PROJECT = {"type": "string", "pattern": "^[a-z][a-z0-9_-]{0,31}$"}
tool("motion_editor_inspect", "List locally granted editors. Supply project alias to read project revision, "
     "target and recent imported assets. Optionally supply asset to recheck a delivered asset's current bytes. "
     "No editor launched.", {"project": PROJECT, "asset": {"type": "string", "pattern": "^Ruyi_[0-9a-f]{32}$"}})
tool("motion_editor_import", "WRITE to a locally authorized Blender/Godot/UE project. Create a NEW native "
     "asset, reload it in a second process and check poses. Source must be jobs/<id>/motion.npz from "
     "motion_compose. Pin its SHA-256 in expectedSources. First call motion_editor_inspect for revision. "
     "Poll kimodo_status. On interruption inspect project before retrying.", {
         "project": PROJECT, "expectedRevision": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
         "source": FILE}, ["source", "expectedSources", "project", "expectedRevision"])


def info():
    return dict(engine="Ruyi Motion Engine", version=VERSION, root=str(HOME), models=ready_models(), default=DEFAULT,
                rlink=rlink.capabilities(), compute=compute.snapshot(),
                editor=str(BASE / "Editor.cmd"), smplxUse="Internal non-commercial research only",
                ruyiLibrary=str(HOME / "motions"),
                inbox=[p.name for p in (HOME / "inbox").iterdir() if p.is_file()][:80],
                recent=[p.name for p in sorted((HOME / "jobs").iterdir(),
                        key=lambda p: p.stat().st_mtime, reverse=True)
                        if p.is_dir() and re.fullmatch(ID["pattern"], p.name)][:15],
                constraints=TYPES, example={"segments": [{"text": "A person walks forward.", "seconds": 3}],
                    "constraints": [{"type": "root2d", "frame_indices": [0, 89],
                                     "smooth_root_2d": [[0, 0], [0, 3]]}], "review": True},
                workflow="Use relative paths under this root. For editing use pins or demo constraints. "
                         "Default exports SOMA BVH, G1 CSV or SMPL-X AMASS. Review covers first 8 s of sample 01. "
                         "For other samples/intervals use kimodo_review. Keep NPZ for reuse. "
                         "For stitching, full-fidelity Blender or UE5 call motion_compose on original NPZ files. "
                         "With studio as Ruyi workspace, use motion_search on motions and motion_build on matches.")


def call(name, args):
    from jsonschema import validate
    validate(args, TOOLS[name]["inputSchema"])
    if name == "kimodo_info":
        return info()
    if name == "motion_editor_inspect":
        from motion_editor import inspect_project
        return inspect_project(args.get("project"), args.get("asset"))
    if name in ("kimodo_status", "kimodo_cancel"):
        job = HOME / "jobs" / args["id"]
        if not re.fullmatch(ID["pattern"], job.name) or job.resolve() != HOME.resolve() / "jobs" / job.name:
            raise ValueError("invalid job")
        end = time.monotonic() + args.get("wait", 0)
        while True:
            status = read(job / "status.json")
            if status.get("id") != job.name:
                raise ValueError("Job identity mismatch")
            if status["state"] != "running":
                return rlink.checked_status(job, status)
            if (job / "process.json").is_file():
                import psutil
                owner = read(job / "process.json")
                try:
                    alive = psutil.Process(owner["pid"]).create_time() == owner["created"]
                except psutil.NoSuchProcess:
                    alive = False
                if not alive:
                    status = read(job / "status.json")
                    if status["state"] == "running":
                        return dict(id=job.name, state="failed", error="Worker stopped. See log.txt")
                    return rlink.checked_status(job, status)
            elif name == "kimodo_status" and time.time() - (job / "status.json").stat().st_mtime > 30:
                raise ValueError("Submission outcome unknown. Inspect the existing job before retrying.")
            if name == "kimodo_cancel":
                (job / "cancel").touch()
                return {"id": job.name, "state": "cancelling"}
            if time.monotonic() >= end:
                return status
            time.sleep(.25)
    args = dict(args)
    key = args.pop("idempotencyKey", None)
    expected = args.pop("expectedSources", {})
    if key is None:
        return submit(name, args, expected, HOME / "jobs" / uuid.uuid4().hex)

    from filelock import FileLock
    if not re.fullmatch(ID["pattern"], key):
        raise ValueError("Invalid idempotencyKey")
    # One short lock per studio covers admission only. A crashed server can never
    # silently resubmit a partially accepted operation with the same key.
    token = hashlib.sha256(("ruyi.hyperlink.v1/motion/" + key).encode()).hexdigest()[:32]
    job = HOME / "jobs" / token
    with FileLock(str(HOME / "submission.lock"), timeout=15):
        if job.exists():
            if job.resolve() != HOME.resolve() / "jobs" / token:
                raise ValueError("Invalid job")
            if not (job / "request.json").exists() or not (job / "status.json").exists():
                raise ValueError("Submission outcome unknown. Inspect the existing job before retrying.")
            requested = dict(name=name, args=args, expectedSources=expected)
            if json.dumps(read(job / "request.json"), sort_keys=True) != json.dumps(requested, sort_keys=True):
                raise ValueError("idempotencyKey conflicts with an existing request")
            return call("kimodo_status", dict(id=token))
        return submit(name, args, expected, job)


def submit(name, args, expected, job):
    if name == "kimodo_generate":
        if args.get("model", DEFAULT) not in ready_models():
            raise ValueError("Missing model in offline package")
        mode = args.get("guidance")
        if len(args.get("weights", [])) != {"regular": 1, "separated": 2}.get(mode, 0):
            raise ValueError("regular needs one weight, separated needs two, otherwise omit weights")
        if "replaceRange" in args:
            span = args["replaceRange"]
            origin = span["source"]
            if origin not in expected or not re.fullmatch(r"jobs/[a-f0-9]{32}/(?:[0-9]{2}/)?motion\.npz", origin):
                raise ValueError("A hash-bound Motion Engine master is required")
            source(origin, {".npz"})
            if rlink.source_fidelity(HOME, origin, expected[origin]) not in ("generated", "native_skeleton", "retargeted"):
                raise ValueError("Patch requires a recorded full skeleton")
            from motion_revise import window, frame_count
            window(span, 9600, sum(frame_count(s["seconds"], 30) for s in args["segments"]))
        if args.get("constraintFile"):
            source(args["constraintFile"], {".json"}, 32)
        for pin in args.get("pins", []):
            source(pin["source"], {".npz"})
    elif name == "motion_editor_import":
        from motion_editor import authorize
        authorize(args, expected, HOME)
    elif name == "kimodo_score":
        for path in args["motions"]:
            source(path, {".npz"})
    elif name == "motion_compose":
        if "blendFrames" in args["clips"][0]:
            raise ValueError("First clip has no incoming transition")
        for clip in args["clips"]:
            path = source(clip["source"], {".npz", ".json"})
            if path.suffix.lower() == ".json" and "sourceFps" in clip:
                raise ValueError("motion.json carries its own frame rate")
    elif name == "kimodo_review":
        source(args["source"], {".json", ".npz", ".mp4", ".webm"}, 128)
        if round(args.get("seconds", 2) * args.get("fps", 30)) > 240:
            raise ValueError("240 frame review limit")
    else:
        source(args["source"], {".npz", ".bvh", ".csv"})
    if job.parent.resolve() != HOME.resolve() / "jobs":
        raise ValueError("Invalid job directory")
    rlink.verify_inputs(args, expected, source)
    job.mkdir()
    save(job / "request.json", dict(name=name, args=args, expectedSources=expected))
    initial = dict(id=job.name, state="running", stage="queued")
    save(job / "status.json", initial)
    try:
        with (job / "log.txt").open("wb") as log:
            proc = subprocess.Popen([sys.executable, "-I", "-X", "utf8", __file__, "worker", job.name],
                                    cwd=job, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        save(job / "status.json", dict(id=job.name, state="failed", error="Worker startup failed"))
        raise
    import psutil
    try:
        save(job / "process.json", dict(pid=proc.pid, created=psutil.Process(proc.pid).create_time()))
    except psutil.NoSuchProcess:
        if read(job / "status.json")["state"] == "running":
            save(job / "status.json", dict(id=job.name, state="failed", error="Worker startup failed"))
            raise RuntimeError("Worker startup failed")
    return initial


def serve():
    structured = False
    for line in sys.stdin.buffer:
        request = {}
        try:
            if len(line) > 8 * 1024**2:
                raise ValueError("Use constraintFile for large inputs")
            request = json.loads(line)
            if not isinstance(request, dict) or "id" not in request:
                continue
            method = request.get("method")
            params = request.get("params", {})
            if method == "initialize":
                version = params.get("protocolVersion")
                result = dict(protocolVersion=version if version in (
                    "2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25") else "2025-06-18",
                    capabilities={"tools": {}}, serverInfo={"name": "ruyi-kimodo", "version": VERSION})
                structured = result["protocolVersion"] in ("2025-06-18", "2025-11-25")
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": list(TOOLS.values())}
            elif method == "tools/call":
                try:
                    payload = call(params["name"], params.get("arguments", {}))
                    result = {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}
                    if structured:
                        result["structuredContent"] = payload
                except Exception as exc:
                    result = {"isError": True, "content": [{"type": "text", "text": str(exc)[:800]}]}
            else:
                raise KeyError(method)
            reply = {"id": request["id"], "result": result}
        except Exception as exc:
            reply = {"id": request.get("id") if isinstance(request, dict) else None,
                     "error": {"code": -32601 if isinstance(exc, KeyError) else -32700, "message": str(exc)[:200]}}
        print(json.dumps({"jsonrpc": "2.0", **reply}), flush=True)


if __name__ == "__main__":
    offline()
    for sub in ("jobs", "inbox", "motions"):
        (HOME / sub).mkdir(exist_ok=True, parents=True)
    if sys.argv[1] == "serve":
        serve()
    elif sys.argv[1] == "worker":
        if not re.fullmatch(ID["pattern"], sys.argv[2]):
            raise ValueError("job id")
        from engine import work
        work(HOME / "jobs" / sys.argv[2])
    elif sys.argv[1] == "demo":
        from editor import launch
        from engine import run_model
        run_model({}, print, lambda device: launch() or {}, role="editor")
    elif sys.argv[1] == "cli":
        # Manual use only. Never accept CLI options or executable names from MCP.
        import runpy
        command = sys.argv[2]
        sys.argv = sys.argv[2:]
        if command in ("generate", "motion_convert", "run_text_encoder_server"):
            runpy.run_module("kimodo.scripts." + command, run_name="__main__")
        elif command in ("create_benchmark", "generate_eval", "embed_folder", "evaluate_folder", "parse_folder"):
            runpy.run_path(str(BASE / "benchmark" / (command + ".py")), run_name="__main__")
        else:
            raise SystemExit("Unknown Kimodo command")
