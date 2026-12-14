"""Reopen a real project, then transfer the original clip to a differently proportioned FK rig."""
from pathlib import Path
import runpy

import bpy

bpy.ops.wm.open_mainfile(filepath=str(Path("animation.blend").absolute()), use_scripts=False)
scene = bpy.context.scene
strip = scene.sequence_editor.strips[0]
assert strip.filepath == "//review.mp4"
assert strip.frame_duration == scene.frame_end == 30
assert scene.frame_current == 16 and len(scene.timeline_markers) >= 2
assert scene.render.fps == 30 and not scene.render.use_sequencer
plugin = runpy.run_path(str(Path(__file__).parents[1] / "blender_import.py"))
plugin["register"]()
rig = bpy.data.objects["Reference Rig"]
try:
    plugin["transfer"](rig, Path("input.json"), scene)
    raise AssertionError("should reject an existing animation")
except ValueError as e:
    assert "duplicate" in str(e)
rig.animation_data_clear()
for bone in rig.pose.bones:
    bone.matrix_basis.identity()
for i, name in enumerate(plugin["ALIASES"]):
    if name != "-":
        rig.pose.bones[plugin["JOINTS"][i]].name = "mixamorig:" + name
plugin["transfer"](rig, Path("input.json"), scene)
assert rig.animation_data.action and scene.frame_end == 24 and scene.render.fps == 24
wrist = rig.pose.bones["mixamorig:LeftForeArm"]
before = wrist.tail.copy()
scene.frame_set(13)
assert (before - wrist.tail).length > .05
plugin["unregister"]()
