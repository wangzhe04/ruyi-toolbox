"""Bounded local regeneration. No I/O, prompts, model loads or implicit retries here."""
import numpy as np


class QualityRejected(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__("Motion did not meet the numerical thresholds within the requested budget.")


def frame_count(seconds, fps):
    # Avoid truncating exact frame times such as 4.1 * 30 = 122.99999999999999.
    return int(seconds * fps + 1e-8)


def validate(data):
    r, p = data["local_rot_mats"], data["root_positions"]
    if (r.ndim != 4 or len(r) < 2 or r.shape[1] not in (22, 30, 34, 77)
            or r.shape[2:] != (3, 3) or p.shape != (len(r), 3)
            or any(not np.isfinite(a).all() for a in data.values())):
        raise ValueError("Invalid generated motion channels")
    if np.max(np.abs(r.swapaxes(-1,-2) @ r - np.eye(3))) > .002 or np.min(np.linalg.det(r)) < .998:
        raise ValueError("Invalid generated rotation matrix")


def window(spec, count, frames):
    start, end = spec["startFrame"], spec["endFrame"]
    blend = spec.get("blendFrames", 6)
    if not (0 <= start < end <= count and 2 <= blend <= (end-start)//2 and max(30,end-start) == frames):
        raise ValueError("Patch duration must match the generated frames with room for both fades")
    return start, end, blend


def patch(old, new, spec):
    """Align the regenerated root path at both ends. Only recompute the edited window and a halo."""
    import torch
    from compose import mix, skeleton, FPS
    from kimodo.exports.motion_io import complete_motion_dict
    validate(old)
    validate(new)
    p, r = old["root_positions"], old["local_rot_mats"]
    n, joints = r.shape[:2]
    q, v = new["root_positions"].astype(float), new["local_rot_mats"].astype(float)
    start, end, blend = window(spec, n, len(q))
    # Diffusion has a one second floor. Center-trim its context for shorter edits.
    trim = (len(q)-(end-start))//2
    q, v = q[trim:trim+end-start], v[trim:trim+end-start]
    if r.shape != (n, joints, 3, 3) or v.shape != (end-start, joints, 3, 3) or p.shape != (n, 3):
        raise ValueError("Patch requires the same skeleton")
    if any(a.dtype.kind not in "fiub" or not a.ndim or len(a) != n or not np.isfinite(a).all() for a in old.values()):
        raise ValueError("Unsupported or non-finite source channels")
    # Keep start/end positions and headings continuous. Preserve all original bytes outside the slice.
    offset = np.linspace(p[start] - q[0], p[end-1] - q[-1], len(q))
    k = np.arange(len(q))
    t = np.minimum(1., np.minimum(k, len(q)-1-k) / (blend-1))
    w = t*t*(3-2*t)
    a, b = max(0, start-3), min(n, end+3)
    sl = slice(start-a, end-a)
    if b-a < 5:
        raise ValueError("Source must have at least five frames")
    root = p[a:b].copy()
    rot = r[a:b].copy()
    root[sl] += (q+offset-root[sl]) * w[:, None]
    # Unwrap each fade from its untouched boundary. A rotation crossing pi
    # cannot switch quaternion branch half-way through that fade.
    out_rot = rot[sl]
    indices = np.arange(blend)
    for idx in (indices, len(v)-1-indices):
        out_rot[idx] = mix(out_rot[idx].astype(float), v[idx], w[idx,None,None], continuous=True)
    out_rot[blend:len(v)-blend] = v[blend:len(v)-blend]
    sk = skeleton(joints)
    rotations, positions = torch.Tensor(rot), torch.Tensor(root)
    data = complete_motion_dict(rotations, positions, sk, FPS)
    if "smooth_root_pos" in old:
        # Keep the original filter context at the edges. Apply only the change
        # measured between equally windowed trajectories, tapering that delta.
        from kimodo.exports.motion_io import get_smooth_root_pos
        prior = get_smooth_root_pos(torch.Tensor(p[a:b]).unsqueeze(0)).squeeze(0)
        delta = (data["smooth_root_pos"] - prior)[sl]
        data["smooth_root_pos"][sl] = torch.Tensor(old["smooth_root_pos"][start:end]) + delta * torch.Tensor(w[:,None])
    if "posed_joints_norootpos" in old:
        count = old["posed_joints_norootpos"].shape[1]
        sub = skeleton(count)
        indices = [sk.bone_order_names.index(name) for name in sub.bone_order_names]
        data["posed_joints_norootpos"] = sub.fk(rotations[:, indices], positions)[2]
    out = {}
    for key, original in old.items():
        if key not in data:
            raise ValueError("Unrecognized channel cannot be safely patched")
        segment = data[key][sl].detach().cpu().numpy()
        if key == "foot_contacts" and original.shape[-1] == 6 and segment.shape[-1] == 4:
            segment = segment[:, [0, 1, 1, 2, 3, 3]]
        if segment.shape != original[start:end].shape or not np.isfinite(segment).all():
            raise ValueError("Incompatible patch channel: " + key)
        out[key] = original.copy()
        out[key][start:end] = segment
    return out


def measure(data, edit=None):
    """Numerical evidence only. Contact channels are predictions, not ground truth."""
    validate(data)
    sl = slice(max(0, edit["startFrame"]-1), edit["endFrame"]+1) if edit else slice(None)
    p = data["root_positions"][sl].astype(float)
    r = data["local_rot_mats"][sl].astype(float)
    if len(p) < 2 or not (np.isfinite(r).all() and np.isfinite(p).all()):
        raise ValueError("Invalid generated rotations or positions")
    trace = (r[:-1] * r[1:]).sum(axis=(-2, -1))
    report = dict(maxRootStepMetres=float(np.linalg.norm(np.diff(p, axis=0), axis=-1).max()),
                  peakRotationDegrees=float(np.degrees(np.arccos(np.clip((trace-1)/2, -1, 1))).max()),
                  maxContactStepMetres=None, contactPairs=0)
    if "foot_contacts" in data and "posed_joints" in data:
        from compose import skeleton
        sk = skeleton(r.shape[1])
        ids = sk.left_foot_joint_idx[:2] + sk.right_foot_joint_idx[:2]
        feet = data["posed_joints"][sl][:, ids].astype(float)
        contact = data["foot_contacts"][sl] > .5
        if contact.shape[1] == 6:
            contact = contact[:, [0, 1, 3, 4]]
        mask = contact[1:] & contact[:-1]
        drift = np.linalg.norm(np.diff(feet[..., [0, 2]], axis=0), axis=-1)[mask]
        if drift.size:
            report.update(maxContactStepMetres=float(drift.max()), contactPairs=int(mask.sum()))
    return report


def search(render, policy, seed, edit=None):
    """Retry a batch only if an explicit metric fails. Require every returned sample to pass."""
    if policy is None:
        return render(seed), seed, None
    limits = {k: v for k, v in policy.items() if k != "attempts"}
    attempts = policy.get("attempts", 1)
    if not limits or not 1 <= attempts <= 4 or any(not np.isfinite(v) for v in limits.values()):
        raise ValueError("An explicit finite quality threshold and a budget of 1–4 attempts are required")
    report = dict(limits=limits, attempts=[], passed=False)
    for i in range(attempts):
        current = (seed + i) % 2**32
        samples = render(current)
        if not samples:
            raise ValueError("No motion candidates")
        metrics = [measure(data, edit) for data in samples]
        passed = all(row[key] is not None and row[key] <= bound for key, bound in limits.items() for row in metrics)
        report["attempts"].append(dict(seed=current, metrics=metrics, passed=passed))
        if passed:
            report["passed"] = True
            return samples, current, report
        del samples
    raise QualityRejected(report)
