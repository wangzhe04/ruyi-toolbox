"""Attach the completed comparison to the same animation clock, using a portable relative path."""
from pathlib import Path

import bpy

blend = str(Path("animation.blend").absolute())
bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False, use_scripts=False)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
editor = scene.sequence_editor_create()
strip = editor.strips.new_movie("Reference vs render", str(Path("review.mp4").absolute()), channel=1, frame_start=1)
if strip.frame_duration != scene.frame_end:
    raise ValueError("timeline_mismatch")
strip.filepath = "//review.mp4"
scene.render.use_sequencer = False
scene.frame_set(scene.frame_current)
bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
