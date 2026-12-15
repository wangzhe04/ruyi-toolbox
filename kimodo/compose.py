"""Ruyi Motion Engine. Edit rotations at source resolution, never on a review proxy."""
from functools import lru_cache
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
from scipy.spatial.transform import Rotation
import torch

from kimodo.exports.motion_io import complete_motion_dict, save_kimodo_npz
from kimodo.skeleton.registry import build_skeleton

from engine import arrays
from plugin import read, save, source

FPS = 30
MAX_FRAMES = 3600
SMPL_NAMES = ("Hips LeftLeg RightLeg Spine1 LeftShin RightShin Spine2 LeftFoot RightFoot Chest "
              "LeftToeBase RightToeBase Neck1 LeftShoulder RightShoulder Head LeftArm RightArm "
              "LeftForeArm RightForeArm LeftHand RightHand").split()


@lru_cache(maxsize=4)
def skeleton(n):
    if n not in (22, 30, 34, 77):
        raise ValueError("Expected SMPL-X 22, SOMA 30/77, or G1 34")
    return build_skeleton(n)


def mix(a, b, weight, *, continuous=False):
    """Interpolate rotations. Across a seam keep the relative quaternion branch continuous."""
    relative = a.swapaxes(-1, -2) @ b
    delta = Rotation.from_matrix(relative.reshape(-1, 3, 3))
    axis = delta.as_rotvec().reshape(*a.shape[:-2], 3)
    if continuous:
        # Pick the equivalent rotation vector nearest to the previous sample, even
        # through pi and full turns. At identity the previous axis supplies the limit.
        for j in range(1, len(axis)):
            current, prev = axis[j], axis[j-1]
            direction = np.where(np.linalg.norm(current, axis=1, keepdims=True) > 1e-7, current, prev)
            direction = direction / np.maximum(np.linalg.norm(direction, axis=1, keepdims=True), 1e-12)
            turns = np.rint(np.sum((prev-current)*direction, axis=1, keepdims=True)/(2*np.pi))
            current += direction * (2*np.pi*turns)
    return a @ Rotation.from_rotvec((axis * weight).reshape(-1, 3)).as_matrix().reshape(a.shape)


def resample(r, p, rate):
    if rate == FPS:
        return r, p
    count = round(len(p) * FPS / rate)
    if not 3 <= count <= MAX_FRAMES:
        raise ValueError("Clip outside 3..3600 frames after resampling")
    t = np.minimum(np.arange(count) * rate / FPS, len(p) - 1)
    i = t.astype(int)
    j = np.minimum(i + 1, len(p) - 1)
    w = (t - i)[:, None]
    return mix(r[i], r[j], w[:, None]), p[i] + (p[j] - p[i]) * w


def normalized(v):
    norms = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.min(norms) < 1e-7:
        raise ValueError("Degenerate body direction")
    return v / norms


def basis(left, up):
    x = normalized(left)
    z = normalized(np.cross(x, up))
    return np.stack((x, np.cross(z, x), z), axis=-1)


def fit_reference(clip):
    """Estimate a body pose from the legacy 15 points. Unobserved detail stays at rest."""
    from ruyi_motion_reference.reference import NAMES
    xyz = np.asarray(clip["positions"], dtype=float)
    if (clip.get("schema") != "ruyi.motion.v1" or clip["joints"] != NAMES
            or xyz.ndim != 3 or xyz.shape[1:] != (15, 3) or not 3 <= len(xyz) <= MAX_FRAMES
            or not np.isfinite(xyz).all() or np.max(abs(xyz)) > 100):
        raise ValueError("Invalid motion.json")
    xyz = xyz[..., [0, 2, 1]]
    xyz[..., 2] *= -1
    sk = skeleton(77)
    rest = sk.neutral_joints.numpy()
    r = np.tile(sk.relaxed_hands_rest_pose.numpy(), (len(xyz), 1, 1, 1)).astype(float)
    up = xyz[:, 1] - xyz[:, 0]
    pelvis = basis(xyz[:, 9] - xyz[:, 12], up)
    chest = basis(xyz[:, 3] - xyz[:, 6], up)
    r[:, 0] = pelvis
    delta = Rotation.from_matrix(pelvis.transpose(0, 2, 1) @ chest)
    r[:, 1:4] = Rotation.from_rotvec(delta.as_rotvec() / 3).as_matrix()[:, None]
    # Minimum swing in the moving parent's frame. A single video cannot determine axial roll.
    def aim(j, child, direction, parent):
        a = normalized(rest[child] - rest[j])
        b = normalized((parent.transpose(0, 2, 1) @ direction[..., None])[..., 0])
        cross = np.cross(a, b)
        angle = np.arccos(np.clip(b @ a, -1, 1))
        axis = np.cross(a, np.eye(3)[np.argmin(abs(a))])
        cross[np.linalg.norm(cross, axis=1) < 1e-7] = axis
        r[:, j] = Rotation.from_rotvec(normalized(cross) * angle[:, None]).as_matrix()
        return parent @ r[:, j]
    aim(4, 6, xyz[:, 2] - xyz[:, 1], chest)
    for bone, point, parent in [(12, 3, chest), (40, 6, chest), (67, 9, pelvis), (72, 12, pelvis)]:
        upper = aim(bone, bone + 1, xyz[:, point + 1] - xyz[:, point], parent)
        lower = aim(bone + 1, bone + 2, xyz[:, point + 2] - xyz[:, point + 1], upper)
        if point >= 9:
            r[:, bone + 2] = lower.transpose(0, 2, 1) @ pelvis
    height = np.median(np.linalg.norm(xyz[:, 9] - xyz[:, 10], axis=1)
                       + np.linalg.norm(xyz[:, 10] - xyz[:, 11], axis=1))
    p = xyz[:, 0] * (.85 / max(height, .1))
    p[:, 1] += .075
    return r, p


def load_clip(spec):
    path = source(spec["source"], {".npz", ".json"})
    if path.suffix.lower() == ".json":
        clip = read(path)
        r, p = fit_reference(clip)
        rate = float(clip["fps"])
        kind = "estimated-15"
    else:
        data = arrays(path)
        if not {"local_rot_mats", "root_positions"} <= data.keys():
            raise ValueError("Convert to Kimodo NPZ with kimodo_convert first")
        r, p = data["local_rot_mats"], data["root_positions"]
        if (r.ndim != 4 or r.shape[2:] != (3, 3) or r.shape[1] not in (22, 30, 34, 77)
                or p.shape != (len(r), 3) or r.dtype.kind != "f" or p.dtype.kind != "f"):
            raise ValueError("Invalid rotation or root shape")
        rate = spec.get("sourceFps", FPS)
        kind = skeleton(r.shape[1]).name
    start, end = spec.get("startFrame", 0), spec.get("endFrame", len(p))
    if not 0 <= start < end <= len(p) or not 3 <= end-start <= MAX_FRAMES or not 1 <= rate <= 240:
        raise ValueError("Invalid frame range or fps. endFrame is exclusive.")
    r, p = r[start:end].astype(float), p[start:end].astype(float)
    if not np.isfinite(r).all() or not np.isfinite(p).all() or np.max(abs(p)) > 1e4 or np.max(abs(r)) > 1.01:
        raise ValueError("Invalid motion values")
    if np.max(abs(r.swapaxes(-1, -2) @ r - np.eye(3))) > .002 or np.min(np.linalg.det(r)) < .998:
        raise ValueError("Expected proper joint rotations")
    r, p = resample(r, p, rate)
    return r, p, dict(source=spec["source"], input=kind, sourceFps=rate, startFrame=start,
                      endFrame=end, frames=len(p))


def promote(r):
    if r.shape[1] == 77:
        return r
    sk = skeleton(77)
    dst = np.tile(sk.relaxed_hands_rest_pose.numpy(), (len(r), 1, 1, 1)).astype(float)
    names = SMPL_NAMES if r.shape[1] == 22 else skeleton(30).bone_order_names
    dst[:, [sk.bone_order_names.index(n) for n in names]] = r
    if r.shape[1] == 22:
        # Match limb directions in component space despite different bind poses.
        src = skeleton(22)
        src_rest, dst_rest = src.neutral_joints.numpy(), sk.neutral_joints.numpy()
        global_rot = src.fk(torch.tensor(r, dtype=torch.float32), torch.zeros(len(r), 3))[0].numpy()
        for side in ("Left", "Right"):
            for chain in (("Leg", "Shin", "Foot", "ToeBase"), ("Arm", "ForeArm", "Hand")):
                parent = global_rot[:, int(src.joint_parents[names.index(side+chain[0])])]
                for name, child in zip(chain, chain[1:]):
                    i, k = names.index(side+name), sk.bone_order_names.index(side+name)
                    a = normalized(dst_rest[sk.bone_order_names.index(side+child)] - dst_rest[k])
                    b = normalized(src_rest[names.index(side+child)] - src_rest[i])
                    correction = Rotation.from_quat([*np.cross(a, b), 1+np.dot(a, b)]).as_matrix()
                    target = global_rot[:, i] @ correction
                    dst[:, k] = parent.swapaxes(-1, -2) @ target
                    parent = target
    return dst


def fk(r, p):
    s = skeleton(r.shape[1])
    # Apply the world translation in double precision so far-away origins don't
    # change the hip direction used for alignment.
    return s.fk(torch.as_tensor(r, dtype=torch.float32), torch.zeros(len(r), 3))[1].numpy() + p[:, None, :]


def stitch(a, b, overlap, align=True, stabilize=True):
    r, p = a
    v, q = b
    if not 3 <= overlap < min(len(p), len(q)):
        raise ValueError("blendFrames must be >=3 and shorter than either clip")
    s = skeleton(r.shape[1])
    x = fk(r[-overlap:], p[-overlap:])
    y = fk(v[:overlap], q[:overlap])
    mid = overlap // 2
    def heading(j):
        right, left = s.hip_joint_idx
        d = j[mid, right] - j[mid, left]
        return np.arctan2(d[2], -d[0])
    angle = heading(x) - heading(y) if align else 0.
    rot = Rotation.from_rotvec([0., angle, 0.]).as_matrix()
    v = v.copy()
    v[:, 0] = rot @ v[:, 0]
    q = q @ rot.T
    # Match the middle of both overlapping trajectories without flattening jumps.
    q[:, [0, 2]] += (p[mid-overlap] - q[mid])[[0, 2]]
    t = np.linspace(0, 1, overlap)
    w = (t*t*(3-2*t))[:, None]
    blended = mix(r[-overlap:], v[:overlap], w[:, None], continuous=True)
    root = p[-overlap:] * (1-w) + q[:overlap] * w
    feet = [s.bone_order_names.index(n) for n in s.foot_joint_names]
    pos = fk(blended, root)[:, feet]
    y = fk(v[:overlap], q[:overlap])[:, feet]
    x = x[:, feet]
    # Fit a bounded horizontal correction to planted contacts. Preserve endpoint velocities.
    def planted(f):
        speed = np.linalg.norm(np.gradient(f, axis=0), axis=-1) * FPS
        return np.clip(1-speed/.25, 0, 1) * np.clip((.16-f[..., 1])/.08, 0, 1)
    ca, cb = planted(x)*(1-w), planted(y)*w
    displacement = ((x-pos)*ca[..., None] + (y-pos)*cb[..., None]).sum(1)
    correction = displacement / np.maximum((ca+cb).sum(1, keepdims=True), 1.)
    correction[:, 1] = 0
    correction *= np.minimum(1., .08 / np.maximum(np.linalg.norm(correction, axis=1, keepdims=True), 1e-7))
    correction = (np.pad(correction, ((1, 1), (0, 0)))[:-2] + 2*correction
                  + np.pad(correction, ((1, 1), (0, 0)))[2:]) * (w*(1-w))
    if stabilize:
        root += correction
    seam = dict(startFrame=len(r)-overlap, frames=overlap, headingDeltaDegrees=round(float(
        np.degrees(np.arctan2(np.sin(angle), np.cos(angle)))), 3),
        maxRootStepMetres=float(np.linalg.norm(np.diff(root, axis=0), axis=1).max()),
        contactCorrectionMetres=float(np.linalg.norm(correction, axis=1).max()) if stabilize else 0.)
    return (np.concatenate((r[:-overlap], blended, v[overlap:])),
            np.concatenate((p[:-overlap], root, q[overlap:]))), seam


def compose(job, args, progress):
    edits, seams = [], []
    for i, spec in enumerate(args["clips"]):
        progress(f"reading clip {i+1}")
        v, q, meta = load_clip(spec)
        edits.append(meta)
        if i == 0:
            r, p = v, q
            continue
        if r.shape[1] != v.shape[1]:
            if 34 in (r.shape[1], v.shape[1]):
                raise ValueError("G1 cannot be mixed with human skeletons")
            r, v = promote(r), promote(v)
        default = max(3, min(12, len(q)//2, edits[-2]["frames"]//2))
        overlap = spec.get("blendFrames", args.get("blendFrames", default))
        if seams and overlap + seams[-1]["frames"] > edits[-2]["frames"]:
            raise ValueError("Incoming and outgoing blends overlap. Reduce blendFrames.")
        if len(p) + len(q) - overlap > MAX_FRAMES:
            raise ValueError("Maximum length is 3600 output frames")
        (r, p), seam = stitch((r, p), (v, q), overlap, args.get("alignHeading", True),
                              args.get("stabilizeFeet", True))
        seams.append(seam)
    if "expectedFrames" in args and args["expectedFrames"] != len(r):
        raise ValueError(f"Expected {args['expectedFrames']} frames after blending, got {len(r)}")
    sk = skeleton(r.shape[1])
    unreal = args.get("unreal", r.shape[1] != 34)
    if unreal and r.shape[1] == 34:
        raise ValueError("G1 is not a UE humanoid. Use unreal=false.")
    progress("rebuilding joint and contact tracks")
    # Kimodo's smoothing matrix is singular with fewer than five samples.
    frames = len(r)
    if frames < 5:
        r = np.concatenate((r, np.repeat(r[-1:], 5-frames, axis=0)))
        p = np.concatenate((p, np.repeat(p[-1:], 5-frames, axis=0)))
    motion = complete_motion_dict(torch.tensor(r, dtype=torch.float32), torch.tensor(p, dtype=torch.float32), sk, FPS)
    motion = {key: value[:frames] for key, value in motion.items()}
    if not all(torch.isfinite(x).all() for x in motion.values()):
        raise ValueError("Invalid derived channels")
    save_kimodo_npz(str(job / "motion.npz"), motion)
    report = dict(skeleton=sk.name, joints=r.shape[1], fps=FPS, frames=frames, clips=edits, seams=seams,
                  rootMotion=args.get("rootMotion", "travel"), unreal=unreal)
    save(job / "edit.json", report)
    if unreal:
        progress("preparing UE animation")
        packet(job, motion, sk, report)
    if args.get("blender", True):
        progress("baking full skeleton in Blender")
        save(job / "skeleton.json", dict(names=sk.bone_order_names, parents=sk.joint_parents.tolist(),
                                         rest=sk.neutral_joints.tolist(), fps=FPS))
        subprocess.run([sys.executable, "-I", "-X", "utf8", Path(__file__).with_name("bake.py")],
                       cwd=job, check=True, timeout=600)
    return report


def packet(job, motion, sk, report):
    # Source +X left, +Y up, +Z forward -> UE mannequin +X left, +Y forward, +Z up (cm).
    axes = [0, 2, 1]
    g = motion["global_rot_mats"].numpy()[..., axes, :][..., axes]
    quat = Rotation.from_matrix(g.reshape(-1, 3, 3)).as_quat().reshape(*g.shape[:2], 4)
    rest = sk.neutral_joints.numpy()[:, axes]
    root = motion["root_positions"].numpy()[:, axes]
    root[:, :2] -= root[:1, :2].copy()
    data = dict(schema="ruyi.ue.motion.v1", fps=FPS, rootMotion=report["rootMotion"],
                names=SMPL_NAMES if len(rest) == 22 else sk.bone_order_names,
                referenceCm=((rest-rest[0])*100).tolist(), pelvisCm=(root*100).tolist(),
                rotations=quat.round(8).tolist())
    (job / "motion.ue.json").write_text(json.dumps(data, allow_nan=False, separators=(",", ":")), "utf8")
    shutil.copyfile(Path(__file__).with_name("unreal_import.py"), job / "Import_Ruyi.py")
