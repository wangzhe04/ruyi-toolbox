"""Run inside an isolated UE 5.5 test project with the mannequin content installed.
Set RUYI_UE_TEST_PACKET to a trusted motion.ue.json from a walking clip, then
run the PythonScript commandlet twice (second pass with RUYI_UE_RELOAD=1).
"""
import json
import math
import os
from pathlib import Path
import runpy


def verify():
    import unreal as ue
    packet = Path(os.environ["RUYI_UE_TEST_PACKET"])
    data = json.loads(packet.read_text("utf8"))
    n = len(data["pelvisCm"])
    metadata = Path(ue.Paths.project_saved_dir()) / "ruyi-test-assets.json"
    importer = runpy.run_path(str(packet.with_name("Import_Ruyi.py")))
    reload_only = os.environ.get("RUYI_UE_RELOAD") == "1"
    assets = json.loads(metadata.read_text("utf8")) if reload_only else {}
    for model in ("Manny", "Quinn"):
        mesh = ue.load_asset("/Game/Characters/Mannequins/Meshes/SKM_" + model)
        if reload_only:
            asset = ue.load_asset(assets[model])
        else:
            asset = importer["import_motion"](mesh, packet)
            assets[model] = asset.get_path_name()
        assert asset.get_skeleton() == mesh.get_editor_property("skeleton")
        assert asset.get_editor_property("enable_root_motion") == (data["rootMotion"] == "travel")
        assert abs(asset.get_play_length() - (n-1)/data["fps"]) < 1e-4
        max_error = 0.
        roots = []
        for i in range(n):
            pose = asset.get_anim_pose_at_frame(i, ue.AnimPoseEvaluationOptions())
            def position(bone):
                t = ue.AnimPoseExtensions.get_bone_pose(pose, bone, ue.AnimPoseSpaces.WORLD)
                return t.translation.to_tuple()
            roots.append(position("root"))
            for name in ("foot_l", "hand_l", "foot_r", "hand_r"):
                max_error = max(max_error, math.dist(position(name), position("ik_"+name)))
        assert max_error < .1, max_error
        travel = math.dist(roots[0], roots[-1])
        assert (travel > 1 if data["rootMotion"] == "travel" else travel < .01), travel
        ue.log(f"UE_TEST {model} {n} keys, max IK error {max_error:.6f} cm, travel {travel:.2f} cm")
    if not reload_only:
        metadata.write_text(json.dumps(assets), "utf8")


if __name__ == "__main__":
    verify()
