"""Fixed operations for isolated Motion Studio workers."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile

import motion_hyperlink as rlink
from plugin import DEFAULT, HOME, TYPES, read, save, source

EXT = {"kimodo": ".npz", "amass": ".npz", "g1-csv": ".csv", "soma-bvh": ".bvh"}


def arrays(path):
    import numpy as np
    with zipfile.ZipFile(path) as archive:
        items = archive.infolist()
        if len(items) > 64 or sum(x.file_size for x in items) > 128 * 1024**2:
            raise ValueError("NPZ exceeds 128 MiB unpacked")
        for item in items:
            with archive.open(item) as src:
                fmt = np.lib.format
                version = fmt.read_magic(src)
                shape, _, dtype = (fmt.read_array_header_1_0 if version == (1, 0)
                                   else fmt.read_array_header_2_0)(src)
                if dtype.hasobject or math.prod(shape) * dtype.itemsize > item.file_size:
                    raise ValueError("Unsafe NPZ header")
    with np.load(path, allow_pickle=False) as data:
        return {key: data[key] for key in data.files}


def constraints(args, length):
    import numpy as np
    from scipy.spatial.transform import Rotation
    tracks = list(args.get("constraints", []))
    if args.get("constraintFile"):
        tracks.extend(read(source(args["constraintFile"], {".json"}, 32)))
    for pin in args.get("pins", []):
        data = arrays(source(pin["source"], {".npz"}))
        frames = pin["frames"]
        mat = data["local_rot_mats"][frames]
        rot = Rotation.from_matrix(mat.reshape(-1, 3, 3)).as_rotvec().reshape(*mat.shape[:2], 3)
        tracks.append(dict(type=pin["type"], frame_indices=pin.get("targetFrames", frames),
                           local_joints_rot=rot.tolist(), root_positions=data["root_positions"][frames].tolist()))
    for track in tracks:
        ids = track["frame_indices"]
        if (track["type"] not in TYPES or not ids or any(type(i) is not int or not 0 <= i < length for i in ids)
                or ids != sorted(set(ids))):
            raise ValueError("Expected sorted, unique frame indices in [0, total frames)")
        required = ("smooth_root_2d",) if track["type"] == "root2d" else ("local_joints_rot", "root_positions")
        for key in set(required).union(track.keys() & {"smooth_root_2d", "global_root_heading"}):
            a = np.asarray(track[key], dtype=np.float32)
            if a.shape[0] != len(ids) or not np.isfinite(a).all():
                raise ValueError("Invalid track or frame count: " + key)
            if key == "local_joints_rot":
                if a.ndim != 3 or a.shape[1] not in (22, 30, 34, 77) or a.shape[2] != 3:
                    raise ValueError("Expected per-joint axis angles")
            elif a.shape != (len(ids), 3 if key == "root_positions" else 2):
                raise ValueError("Expected coordinates per frame: " + key)
            track[key] = a.tolist()
    return tracks


def convert(path, target, args):
    from kimodo.exports.motion_convert_lib import convert_motion_files
    convert_motion_files(str(path), str(target), from_fmt=args.get("from"), to_fmt=args["to"],
                         source_fps=args.get("sourceFps"), z_up=args.get("zUp", True),
                         mujoco_rest_zero=args.get("mujocoRestZero", False),
                         bvh_standard_tpose=args.get("standardTPose", False))


def generate(job, args, progress):
    import numpy as np
    import torch
    from kimodo import load_model
    from kimodo.tools import seed_everything
    from kimodo.constraints import load_constraints_lst
    from kimodo.exports.motion_io import save_kimodo_npz
    model_name = args.get("model", DEFAULT)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    progress("loading " + model_name + " / " + device)
    model = load_model(model_name, device=device)
    texts = [s["text"] for s in args["segments"]]
    frames = [int(s["seconds"] * model.fps) for s in args["segments"]]
    tracks = constraints(args, sum(frames))
    conditions = load_constraints_lst(tracks, model.skeleton)
    samples, steps = args.get("samples", 1), args.get("steps", 100)
    seed = args.get("seed", 42)
    seed_everything(seed)
    mode = args.get("guidance")
    cfg = {"cfg_type": mode} if mode else {}
    if "weights" in args:
        cfg["cfg_weight"] = args["weights"][0] if mode == "regular" else args["weights"]
    progress("text encoding and diffusion")
    def report(sequence, **_):
        for index, item in enumerate(sequence):
            if index % 5 == 0:
                progress(f"diffusion {index + 1}/{steps}")
            yield item
    output = model(texts, frames, num_denoising_steps=steps, constraint_lst=conditions, num_samples=samples,
                   multi_prompt=True, num_transition_frames=args.get("transition", 5),
                   post_processing=args.get("postprocess", True) and "-G1-" not in model_name,
                   root_margin=args.get("rootMargin", .04), first_heading_angle=float(args.get("heading", 0)),
                   progress_bar=report, return_numpy=True, **cfg)
    progress("exporting")
    fmt = "g1-csv" if "-G1-" in model_name else "amass" if "-SMPLX-" in model_name else "soma-bvh"
    meta = dict(texts=texts, durations=[f / model.fps for f in frames], diffusion_steps=steps,
                num_samples=samples, seed=seed, model=model_name)
    if mode:
        w = args.get("weights", [0])
        meta["cfg"] = dict(enabled=mode != "nocfg", text_weight=w[0], constraint_weight=w[-1])
    for i in range(samples):
        folder = job / f"{i+1:02d}"
        folder.mkdir()
        single = {k: v[i] if isinstance(v, np.ndarray) and v.ndim and len(v) == samples else v
                  for k, v in output.items()}
        if len(single["posed_joints"]) != sum(frames) or not np.isfinite(single["posed_joints"]).all():
            raise ValueError("Invalid generated motion")
        save_kimodo_npz(str(folder / "motion.npz"), single)
        save(folder / "meta.json", meta)
        save(folder / "constraints.json", tracks)
        convert(folder / "motion.npz", folder / ("motion_" + fmt + EXT[fmt]),
                {"to": fmt, "standardTPose": args.get("standardTPose", False)})
    result = dict(frames=sum(frames), fps=model.fps, samples=samples, model=model_name, device=device, seed=seed)
    if args.get("review"):
        progress("Blender")
        result["review"] = review(job, job / "01/motion.npz", {"description": " ".join(texts)[:240]})
    return result


def review(job, path, args):
    with tempfile.TemporaryDirectory(prefix="ruyi-motion-", dir=job) as tmp:
        folder = Path(tmp)
        local = "input" + path.suffix.lower()
        shutil.copyfile(path, folder / local)
        fps = args.get("fps", 30)
        options = dict(fps=fps, seconds=min(8, 240 / fps), start=0, sourceFps=30, step=6, passes=2,
                       facing="auto", rig="reference", description="")
        options.update(args, source=local)
        save(folder / "request.json", options)
        proc = subprocess.run([sys.executable, "-I", "-m", "ruyi_motion_reference", "run"],
                              input=json.dumps({"directory": tmp}).encode(), stdout=subprocess.PIPE,
                              timeout=600)
        if proc.returncode:
            raise RuntimeError(proc.stdout.decode(errors="replace")[:200] or "Blender worker failed")
        target = HOME / "motions" / job.name
        if not target.resolve().is_relative_to(HOME.resolve()):
            raise ValueError("Invalid motion library")
        # Publish all four files together into the Workbench's default motion_search library.
        staging = folder / "publish"
        staging.mkdir()
        for name in ("motion.json", "animation.blend", "review.mp4", "report.json"):
            (folder / name).replace(staging / name)
        if (job / "cancel").exists():
            raise InterruptedError()
        target.parent.mkdir(exist_ok=True)
        staging.rename(target)
        return read(target / "report.json")["summary"]


def score(args):
    import torch
    from kimodo import load_model
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = load_model("tmr-soma-rp", device=device, default_family="TMR")
    with torch.inference_mode():
        text = model.encode_raw_text([args["text"]], unit_vector=True)
        items = []
        for name in args["motions"]:
            joints = arrays(source(name, {".npz"}))["posed_joints"]
            motion = model.encode_motion(torch.from_numpy(joints).float().to(device), unit_vector=True)
            items.append({"source": name, "cosine": float((motion * text).sum().item())})
    return {"ranking": sorted(items, key=lambda x: -x["cosine"])}


def execute(job, operation, args, progress):
    if operation == "kimodo_generate":
        result = generate(job, args, progress)
    elif operation == "kimodo_review":
        result = review(job, source(args["source"], {".npz", ".mp4", ".webm", ".json"}, 128), args)
    elif operation == "kimodo_score":
        result = score(args)
    elif operation == "motion_compose":
        from compose import compose
        result = compose(job, args, progress)
    elif operation == "kimodo_convert":
        path = source(args["source"], {".npz", ".bvh", ".csv"})
        if "from" in args and path.suffix.lower() != EXT[args["from"]]:
            raise ValueError("Input extension does not match source format")
        with tempfile.TemporaryDirectory(dir=job) as tmp:
            local = Path(tmp) / ("input" + path.suffix.lower())
            shutil.copyfile(path, local)
            if local.suffix == ".npz":
                arrays(local)
            convert(local, job / ("motion" + EXT[args["to"]]), args)
        result = {"format": args["to"]}
    else:
        raise ValueError("Unknown operation")
    return result


def work(job):
    from filelock import FileLock, Timeout
    status = job / "status.json"
    def progress(stage):
        if (job / "cancel").exists():
            raise InterruptedError()
        save(status, dict(id=job.name, state="running", stage=stage))
    lock = FileLock(str(HOME / "worker.lock"))
    try:
        while True:
            try:
                lock.acquire(timeout=.5)
                break
            except Timeout:
                progress("queued")
        progress("loading")
        req = read(job / "request.json")
        args = req["args"]
        with rlink.capture_inputs(job, args, req.get("expectedSources", {}), source) as hashes:
            result = execute(job, req["name"], args, progress)
        progress("finalizing")
        manifest = rlink.describe(job, req["name"], args, result, hashes)
        files = [item["path"] for item in manifest["artifacts"]]
        progress("publishing")
        done = dict(id=job.name, state="done", result=result, files=files, rlink=manifest)
        save(job / "delivery.json", dict(sha256=rlink.delivery_digest(done)))
        save(status, done)
    except InterruptedError:
        save(status, dict(id=job.name, state="cancelled"))
    except Exception as exc:
        traceback.print_exc()
        save(status, dict(id=job.name, state="failed", error=str(exc)[:800], log=f"jobs/{job.name}/log.txt"))
    finally:
        lock.release()
