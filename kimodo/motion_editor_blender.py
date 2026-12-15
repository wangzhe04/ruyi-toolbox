"""Isolated bpy worker. Append the baked armature to a copy of the owner's current scene."""
import json
import os
from pathlib import Path

import bpy
import numpy as np


def main():
    directory = Path(os.environ["RUYI_EDITOR_REQUEST"]).parent

    def read(name):
        return json.loads((directory / name).read_text("utf8"))

    request = read("input.json")
    phase, asset = request["phase"], request["asset"]
    output = Path(request["output"])
    path = request["marker"] if phase == "create" else output
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise RuntimeError("Cannot load Blender project")
    scene = bpy.context.scene
    if phase == "create":
        if output.exists() or bpy.data.objects.get(asset):
            raise ValueError("Blender output occupied")
        with bpy.data.libraries.load(str(directory / "full.blend"), link=False) as (available, target):
            if "Armature" not in available.objects:
                raise ValueError("Missing source armature")
            target.objects = ["Armature"]
        rig = target.objects[0]
        rig.name = asset
        scene.collection.objects.link(rig)
        scene.render.fps, scene.render.fps_base = 30, 1
        scene.frame_start, scene.frame_end = 1, request["frames"]
    rig = scene.objects[asset]
    action = rig.animation_data.action
    if (scene.render.fps / scene.render.fps_base != 30 or
            tuple(action.frame_range) != (1., request["frames"]) or len(rig.pose.bones) != request["joints"]):
        raise ValueError("Incorrect Blender animation or timing")
    names = read("skeleton.json")["names"]
    for frame, expected in zip(request["samples"], request["expected"]):
        scene.frame_set(frame + 1)
        heads = np.array([list(rig.pose.bones[name].head) for name in names])
        if not np.allclose(heads, expected, rtol=0, atol=.0002):
            raise ValueError("Incorrect Blender pose")
    if phase == "create":
        scene.frame_set(1)
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(output), relative_remap=True, copy=True):
            raise RuntimeError("Cannot write Blender project")
    result = dict(phase=phase, frames=request["frames"], tracks=len(rig.pose.bones), posesVerified=True)
    (directory / (phase + ".json")).write_text(json.dumps(result), "utf8")


if __name__ == "__main__":
    main()
