"""Trusted UE Python commandlet. Never import scripts from the source motion job."""
import json
import math
import os
from pathlib import Path
import runpy

import unreal as ue


def execute():
    tmp = Path(os.environ["RUYI_EDITOR_REQUEST"]).parent
    request = json.loads((tmp / "input.json").read_text("utf8"))
    phase, name = request["phase"], request["asset"]
    mesh = ue.load_asset(request["mesh"])
    if not isinstance(mesh, ue.SkeletalMesh):
        raise ValueError("Granted UE mesh was not found")
    if phase == "create":
        if Path(request["output"]).exists():
            raise ValueError("UE output occupied")
        trusted = runpy.run_path(str(Path(__file__).with_name("unreal_import.py")))
        sequence = trusted["import_motion"](mesh, tmp / "motion.ue.json", asset_name=name)
    else:
        sequence = ue.load_asset("/Game/RuyiMotion/" + name)
    if (not isinstance(sequence, ue.AnimSequence) or sequence.get_name() != name
            or sequence.get_editor_property("skeleton") != mesh.get_editor_property("skeleton")):
        raise ValueError("Invalid UE skeleton or animation")
    tracks = {str(b) for b in ue.AnimationLibrary.get_animation_track_names(sequence)}
    anchors = ["root", "pelvis", "head", "hand_l", "hand_r", "foot_l", "foot_r"]
    frames = ue.AnimationLibrary.get_num_frames(sequence) + 1
    if (not tracks.issuperset(anchors) or frames != request["frames"]
            or abs(sequence.get_play_length() - (frames - 1) / 30.) > 1e-4):
        raise ValueError("Incomplete UE animation")
    points = []
    for frame in request["samples"]:
        pose = sequence.get_anim_pose_at_frame(frame, ue.AnimPoseEvaluationOptions())
        for bone in anchors:
            transform = ue.AnimPoseExtensions.get_bone_pose(pose, bone, ue.AnimPoseSpaces.WORLD)
            points.extend(transform.translation.to_tuple())
    if not all(math.isfinite(p) for p in points) or max(abs(v) for v in points) < 1:
        raise ValueError("Invalid UE pose")
    if phase == "reload":
        original = json.loads((tmp / "create.json").read_text("utf8"))["points"]
        if len(points) != len(original) or any(abs(x - y) > .1 for x, y in zip(points, original)):
            raise ValueError("UE pose changed on reload")
    result = dict(phase=phase, frames=frames, tracks=len(tracks), posesVerified=True, points=points)
    (tmp / (phase + ".json")).write_text(json.dumps(result), "utf8")


execute()
