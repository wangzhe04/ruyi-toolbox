"""Offline pose extraction and rendered-frame diagnostics. Runs only in the opted-in Python environment."""
import json
import os
from pathlib import Path
import sys
import zipfile

import cv2
import numpy as np

SIDE = 384
NAMES = "hips chest head shoulder.L elbow.L wrist.L shoulder.R elbow.R wrist.R hip.L knee.L ankle.L hip.R knee.R ankle.R".split()
PARENTS = [-1, 0, 1, 1, 3, 4, 1, 6, 7, 0, 9, 10, 0, 12, 13]
# Source skeleton orders documented by the Kimodo skeleton registry. Preserve body motion only.
KIMODO = {
    77: [0, 3, 6, 12, 13, 14, 40, 41, 42, 67, 68, 69, 72, 73, 74],
    30: [0, 3, 6, 11, 12, 13, 17, 18, 19, 22, 23, 24, 26, 27, 28],
    22: [0, 9, 15, 16, 18, 20, 17, 19, 21, 1, 4, 7, 2, 5, 8],
    34: [0, 17, 17, 20, 21, 24, 28, 29, 32, 3, 4, 6, 10, 11, 13],
}


def require(condition, code):
    if not condition:
        raise ValueError(code)


def save_json(file, value):
    Path(file).write_text(json.dumps(value, allow_nan=False, ensure_ascii=False), encoding="utf-8")


def load_kimodo(path):
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("posed_joints.npy")
        require(info.file_size <= 16 * 1024**2, "npz_limit")
        with z.open(info) as stream:
            fmt = np.lib.format
            require(fmt.read_magic(stream) == (1, 0), "npz_header")
            shape, order, dtype = fmt.read_array_header_1_0(stream)
            require(len(shape) == 3 and 2 <= shape[0] <= 3600 and shape[1] in KIMODO
                    and shape[2] == 3 and dtype.kind == "f" and dtype.itemsize in (4, 8), "npz_skeleton")
            data = np.frombuffer(stream.read(), dtype=dtype).reshape(shape, order="F" if order else "C")
    xyz = data[:, KIMODO[shape[1]], :][:, :, [0, 2, 1]].astype(float)
    xyz[:, :, 1] *= -1
    if shape[1] == 34:  # G1 has no separate head joint
        xyz[:, 2] = xyz[:, 1] + (xyz[:, 1] - xyz[:, 0]) * .4
    return xyz


def stabilize_video(poses, confidence, facing="auto"):
    # Detector front/back flips exchange all bilateral labels in one frame. Prefer continuity
    # only for a large, simultaneous discontinuity. A gradual turn keeps its original sides.
    swap = [0, 1, 2, 6, 7, 8, 3, 4, 5, 12, 13, 14, 9, 10, 11]
    previous = None
    corrections = 0
    for i, points in enumerate(poses):
        if not np.isfinite(points).all() or confidence[i, 0] < .35:
            continue
        relative = (points - points[0])[:, [0, 2]]
        if previous is not None:
            direct = np.linalg.norm(relative - previous, axis=1)
            flipped = np.linalg.norm(relative[swap] - previous, axis=1)
            if np.median(flipped[3:]) < np.median(direct[3:]) * .45 and (flipped < direct).sum() >= 8:
                poses[i] = points[swap]
                confidence[i] = confidence[i, swap]
                relative = relative[swap]
                corrections += 1
        previous = relative
    if facing in ("front", "back"):
        first = np.flatnonzero(confidence[:, 0] > .45)[0]
        if (poses[first, 3, 0] > poses[first, 6, 0]) != (facing == "front"):
            poses[:] = poses[:, swap]
            confidence[:] = confidence[:, swap]
    return corrections


def flag_collapsed_tracks(xyz, confidence, fps):
    # If both hips and shoulders suddenly collapse in screen space, then recover on the
    # same side, the tracker probably lost the body. Keep sustained side views and turns.
    def width(a, b):
        return np.linalg.norm((xyz[:, a] - xyz[:, b])[:, [0, 2]], axis=1)
    hips, shoulders = width(9, 12), width(3, 6)
    lost = (hips < .45 * np.nanmedian(hips)) & (shoulders < .84 * np.nanmedian(shoulders))
    edges = np.flatnonzero(np.diff(np.r_[False, lost, False]))
    for start, end in edges.reshape(-1, 2):
        if start == 0 or end == len(xyz) or end - start > round(.2 * fps):
            continue
        left, right = xyz[start - 1], xyz[end]
        if np.dot((left[3] - left[6])[[0, 2]], (right[3] - right[6])[[0, 2]]) > 0:
            confidence[start:end, 3:] = np.minimum(confidence[start:end, 3:], .3)


def track_video(path, times):
    import mediapipe as mp
    # The staged inputs are local video files. Forbid nested protocols and external data references.
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "protocol_whitelist;ruyi-local|format_whitelist;mov,matroska,webm|max_pixels;8294400"
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    rate, count = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    require(cap.isOpened() and 1 <= rate <= 120 and count > 1, "video_unreadable")
    require(times[0] < count / rate, "outside_clip")
    poses, visibility, images, masks = [], [], [], []
    last = -1
    with mp.solutions.pose.Pose(model_complexity=1, enable_segmentation=True,
                                min_detection_confidence=.45, min_tracking_confidence=.5) as pose:
        for t in times:
            index = int(round(t * rate))
            if index >= count:
                break
            if last < 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            elif index == last:
                poses.append(poses[-1].copy())
                visibility.append(visibility[-1].copy())
                images.append(images[-1])
                masks.append(masks[-1])
                continue
            else:
                for _ in range(index - last - 1):
                    require(cap.grab(), "decode_gap")
            success, frame = cap.read()
            require(success, "decode_gap")
            last = index
            h, w = frame.shape[:2]
            require(0 < h * w <= 8294400, "video_size")
            if max(w, h) > 960:
                frame = cv2.resize(frame, (round(w * 960 / max(w, h)), round(h * 960 / max(w, h))))
                h, w = frame.shape[:2]
            images.append(frame)
            result = pose.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            if result.pose_landmarks is None:
                poses.append(np.full((15, 3), np.nan))
                visibility.append(np.zeros(15))
                masks.append(np.zeros((h, w), np.uint8))
                continue
            points = np.array([[v.x * w, v.z * w, -v.y * h, v.visibility] for v in result.pose_landmarks.landmark])
            indices = [23, 11, 0, 11, 13, 15, 12, 14, 16, 23, 25, 27, 24, 26, 28]
            body = points[indices].copy()
            body[0] = points[[23, 24]].mean(axis=0)
            body[1] = points[[11, 12]].mean(axis=0)
            body[2] = points[[7, 8, 0]].mean(axis=0)
            body[:, 1] -= body[0, 1]
            poses.append(body[:, :3])
            visibility.append(body[:, 3])
            masks.append((result.segmentation_mask > .5).astype(np.uint8) * 255)
    cap.release()
    xyz, conf = np.asarray(poses), np.asarray(visibility)
    require(len(xyz) >= 2 and (conf[:, 0] > .45).mean() >= .65, "person_not_tracked")
    corrections = stabilize_video(xyz, conf, options.get("facing", "auto"))
    flag_collapsed_tracks(xyz, conf, options["fps"])
    for j in range(15):
        good = (conf[:, j] >= .35) & np.isfinite(xyz[:, j]).all(axis=1)
        gaps = np.diff(np.r_[-1, np.flatnonzero(good), len(good)]) - 1
        require(good.mean() >= .5 and max(gaps) <= max(2, round(.45 * options["fps"])), "occluded_body")
        for dim in range(3):
            xyz[:, j, dim] = np.interp(np.arange(len(xyz)), np.flatnonzero(good), xyz[good, j, dim])
    # Monocular z is relative and can be off by more than a torso on stylized characters.
    # Bound out-of-plane excursions per segment before estimating fixed bone lengths.
    torso = np.median(np.linalg.norm((xyz[:, 1] - xyz[:, 0])[:, [0, 2]], axis=1))
    depth = xyz[:, :, 1].copy()
    for j, parent in enumerate(PARENTS[1:], 1):
        limit = torso * ([0, .42, .12, .31, .58, .56, .31, .58, .56, .19, .8, .8, .19, .8, .8][j])
        delta = (depth[:, j] - depth[:, parent]) * .4
        xyz[:, j, 1] = xyz[:, parent, 1] + np.clip(delta, -limit, limit)
    return xyz, conf, images, masks, corrections


def pixels(xyz, view):
    cx, cz, span = view
    return ((xyz[..., [0, 2]] - [cx, cz]) * [1, -1] / span + .5) * SIDE


def draw_skeleton(image, points, color, thickness):
    for j, p in enumerate(PARENTS[1:], 1):
        cv2.line(image, tuple(points[j].astype(int)), tuple(points[p].astype(int)), color, thickness, cv2.LINE_AA)


def extract():
    fps = options["fps"]
    require(fps in (24, 25, 30, 60) and 2 <= round(fps * options["seconds"]) <= 240
            and 0 <= options["start"] <= 86400 and 1 <= options["step"] <= 60
            and options["passes"] in range(4) and options["rig"] in ("reference", "hero", "compact"), "request_bounds")
    path = Path(options["source"])
    require(str(path) in ("input.mp4", "input.webm", "input.npz", "input.json") and path.is_file()
            and path.stat().st_size <= 128 * 1024**2, "input_invalid")
    times = options["start"] + np.arange(round(fps * options["seconds"])) / fps
    images = masks = None
    corrections = 0
    if path.suffix in (".npz", ".json"):
        if path.suffix == ".npz":
            data = load_kimodo(path)
            rate, source = options["sourceFps"], "kimodo"
        else:
            clip = json.loads(path.read_text(encoding="utf-8"))
            require(clip["schema"] == "ruyi.motion.v1" and clip["joints"] == NAMES, "motion_schema")
            data = np.array(clip["positions"], dtype=float)
            rate, source = float(clip["fps"]), "motion"
        require(1 <= rate <= 120 and data.ndim == 3 and data.shape[1:] == (15, 3) and len(data) <= 3600, "motion_shape")
        ids = times * rate
        ids = ids[ids < len(data)]
        require(len(ids) >= 2, "outside_clip")
        i = ids.astype(int)
        xyz = data[i] + (data[np.minimum(i + 1, len(data) - 1)] - data[i]) * (ids - i)[:, None, None]
        conf = np.ones(xyz.shape[:2])
        if source == "motion" and "confidence" in clip:
            prior = np.asarray(clip["confidence"], dtype=float)
            require(prior.shape == data.shape[:2] and np.isfinite(prior).all()
                    and prior.min() >= 0 and prior.max() <= 1, "invalid_confidence")
            conf = prior[i]
    else:
        xyz, conf, images, masks, corrections = track_video(path, times)
        source = "video"
    require(np.isfinite(xyz).all() and abs(xyz).max() < 1e6, "invalid_coordinate")
    torso = np.median(np.linalg.norm(xyz[:, 1] - xyz[:, 0], axis=1))
    require(torso > 1e-5, "degenerate_body")
    origin = np.array([xyz[0, 0, 0], xyz[0, 0, 1], np.percentile(xyz[:, [11, 14], 2], 2)])
    scale = .52 / torso
    xyz = (xyz - origin) * scale
    require(abs(xyz).max() <= 100, "invalid_coordinate")
    lo, hi = xyz.min(axis=(0, 1)), xyz.max(axis=(0, 1))
    view = [(hi[0] + lo[0]) / 2, (hi[2] + lo[2]) / 2, max(hi[0] - lo[0], hi[2] - lo[2], 1.5) * 1.31]
    for i, pts in enumerate(pixels(xyz, view)):
        if images is None:
            mask = np.zeros((SIDE, SIDE), np.uint8)
            draw_skeleton(mask, pts, 255, max(2, round(SIDE * .116 / view[2])))
            frame = np.full((SIDE, SIDE, 3), (54, 45, 33), np.uint8)
            draw_skeleton(frame, pts, (216, 211, 95), 5)
        else:
            a = SIDE * scale / view[2]
            matrix = np.array([[a, 0, SIDE / 2 - a * (origin[0] + view[0] / scale)],
                               [0, a, SIDE / 2 + a * (origin[2] + view[1] / scale)]])
            frame = cv2.warpAffine(images[i], matrix, (SIDE, SIDE))
            mask = cv2.warpAffine(masks[i], matrix, (SIDE, SIDE))
        cv2.imwrite(f"ref-{i}.png", frame)
        cv2.imwrite(f"mask-{i}.png", mask)
    save_json("motion.json", dict(schema="ruyi.motion.v1", source=source, fps=fps, start=options["start"],
              sideCorrections=corrections, joints=NAMES, parents=PARENTS, view=view, positions=xyz.round(6).tolist(),
              confidence=conf.round(3).tolist(), description=options["description"]))


def motion_tags(clip):
    """Describe measurable features for text retrieval, even without an artist's caption."""
    pos = np.asarray(clip["positions"])
    tags = []
    if np.ptp(pos[:, 0, 0]) > .36:
        tags.append("横向移动 lateral travel")
    if np.ptp(pos[:, 0, 2]) > .24:
        tags.append("重心起伏 vertical hip motion")
    for side, wrist, shoulder in [("L", 5, 3), ("R", 8, 6)]:
        if (pos[:, wrist, 2] > pos[:, shoulder, 2]).mean() >= .15:
            tags.append("抬手 raised hand " + side)
        relative = pos[:, wrist, [0, 2]] - pos[:, shoulder, [0, 2]]
        if np.linalg.norm(np.ptp(relative, axis=0)) > .45:
            tags.append("摆臂 arm swing " + side)
    if np.ptp(pos[:, 11, 2] - pos[:, 14, 2]) > .25:
        tags.append("抬脚 foot lift")
    return tags


def compare():
    import imageio_ffmpeg
    clip = json.loads(Path("motion.json").read_text(encoding="utf-8"))
    solve = json.loads(Path("solve.json").read_text())
    target = pixels(np.array(clip["positions"]), clip["view"])
    actual = pixels(np.array(solve["positions"]), clip["view"])
    confidence = np.array(clip["confidence"])
    frames = []
    writer = imageio_ffmpeg.write_frames("review.mp4", (SIDE * 2, SIDE), fps=clip["fps"], codec="libx264", quality=8)
    writer.send(None)
    try:
        for i, pts in enumerate(actual):
            render = cv2.imread(f"render-{i}.png", cv2.IMREAD_UNCHANGED)
            ref = cv2.imread(f"ref-{i}.png")
            mask = cv2.imread(f"mask-{i}.png", 0) > 127
            alpha = render[:, :, 3:4].astype(float) / 255
            foreground = alpha[:, :, 0] > .5
            require(foreground.any(), "empty_render")
            iou = float((foreground & mask).sum() / max(1, (foreground | mask).sum())) if mask.any() else None
            error = np.linalg.norm(pts - target[i], axis=1)
            valid = confidence[i] >= .35
            worst = int(np.argmax(error * valid))
            frames.append(dict(frame=i + 1, seconds=round(clip["start"] + i / clip["fps"], 4),
                               silhouetteIoU=round(iou, 4) if iou is not None else None,
                               poseErrorPx=round(float(error[valid].mean()), 3) if valid.any() else None,
                               worstJoint=NAMES[worst] if valid.any() else None,
                               deltaToTargetPx=(target[i, worst] - pts[worst]).round(2).tolist() if valid.any() else None,
                               lowConfidenceJoints=[NAMES[j] for j in np.flatnonzero(~valid)]))
            rgb = render[:, :, :3] * alpha + (1 - alpha) * [57, 45, 34]
            pair = np.hstack((ref, rgb.astype(np.uint8)))
            for x, label in [(12, f"REF  {frames[-1]['seconds']:.3f}s"), (SIDE+12, f"BLENDER  F{i+1:03}")]:
                cv2.putText(pair, label, (x, 25), cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1, cv2.LINE_AA)
            writer.send(cv2.cvtColor(pair, cv2.COLOR_BGR2RGB))
    finally:
        writer.close()
    scores = [f["silhouetteIoU"] for f in frames if f["silhouetteIoU"] is not None]
    summary = dict(tags=motion_tags(clip), sideCorrections=clip["sideCorrections"], start=clip["start"], frameCount=len(frames), fps=clip["fps"], source=clip["source"], description=clip["description"],
                   silhouetteTarget="segmentation" if clip["source"] == "video" else "skeleton proxy",
                   silhouetteIoU=round(float(np.mean(scores)), 4) if scores else None,
                   lowConfidenceFraction=round(float((confidence < .35).mean()), 4),
                   worstFrames=sorted(frames, key=lambda f: f["poseErrorPx"] or 0, reverse=True)[:5],
                   **{k: v for k, v in solve.items() if k != "positions"})
    save_json("report.json", dict(schema="ruyi.motion.report.v1", summary=summary, frames=frames))


if __name__ == "__main__":
    options = json.loads(Path("request.json").read_text(encoding="utf-8"))
    try:
        {"extract": extract, "compare": compare}[sys.argv[1]]()
    except (ValueError, KeyError, zipfile.BadZipFile, ModuleNotFoundError) as error:
        print("MOTION_ERROR", str(error)[:64], file=sys.stderr)
        sys.exit(2)
