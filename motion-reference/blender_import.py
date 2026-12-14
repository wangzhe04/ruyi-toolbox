"""Install as a Blender legacy add-on or run once from Blender's Text Editor."""
bl_info = {"name": "Ruyi Motion", "author": "Ruyi Toolbox", "version": (0, 1, 0),
           "blender": (4, 5, 0), "location": "File > Import", "category": "Import-Export"}

import json
import math
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Vector

JOINTS = "hips chest head shoulder.L elbow.L wrist.L shoulder.R elbow.R wrist.R hip.L knee.L ankle.L hip.R knee.R ankle.R".split()
PARENTS = [-1, 0, 1, 1, 3, 4, 1, 6, 7, 0, 9, 10, 0, 12, 13]
# End joint -> typical FK bone name. Prefixes such as mixamorig: are ignored.
ALIASES = "Hips Spine Neck LeftShoulder LeftArm LeftForeArm RightShoulder RightArm RightForeArm - LeftUpLeg LeftLeg - RightUpLeg RightLeg".split()


def transfer(rig, file, scene):
    if not rig or rig.type != "ARMATURE" or rig.mode != "OBJECT":
        raise ValueError("Select a local FK armature in Object Mode")
    if rig.library or rig.data.library or (rig.animation_data and (rig.animation_data.action or
            rig.animation_data.nla_tracks or rig.animation_data.drivers)):
        raise ValueError("Use a local duplicate with no Action, NLA or drivers")
    if file.stat().st_size > 4194304:
        raise ValueError("Motion file too large")
    clip = json.loads(file.read_text(encoding="utf-8"))
    if (clip["schema"] != "ruyi.motion.v1" or clip["joints"] != JOINTS or clip["parents"] != PARENTS
            or clip["fps"] not in (24, 25, 30, 60) or not 2 <= len(clip["positions"]) <= 240):
        raise ValueError("Unsupported motion")
    frames = clip["positions"]
    for frame in frames:
        if len(frame) != 15 or not all(len(p) == 3 and all(math.isfinite(x) and abs(x) <= 100 for x in p) for p in frame):
            raise ValueError("Invalid coordinate")
    names = {b.name.split(":")[-1].lower(): b for b in rig.pose.bones}
    mapping = {}
    for i, name in enumerate(JOINTS):
        bone = names.get(name.lower()) or names.get(ALIASES[i].lower())
        if bone:
            mapping[i] = bone
    if any(i not in mapping for i in [0, 1, 4, 5, 7, 8, 10, 11, 13, 14]):
        raise ValueError("Expected Ruyi or Mixamo FK bone names")
    if any(b.constraints or not b.bone.use_inherit_rotation or b.bone.inherit_scale != "FULL" for b in rig.pose.bones):
        raise ValueError("Constraints or nonstandard inheritance require a separate control rig")
    if any(not b.matrix_basis.is_identity for b in rig.pose.bones):
        raise ValueError("Clear the duplicate pose before importing")
    def head(i):
        return mapping[i].bone.head_local
    up = ((head(4) + head(7)) - (head(10) + head(13))).normalized()
    side = (head(4) - head(7)).normalized()
    depth = up.cross(side).normalized()
    if depth.length < .99:
        raise ValueError("Cannot determine the character's rest orientation")
    orient = Matrix((depth.cross(up), depth, up)).transposed()
    length = sum(mapping[i].bone.length for i in (10, 11, 13, 14)) / 2
    sample = [Vector(v) for v in frames[0]]
    source_length = sum((sample[i] - sample[PARENTS[i]]).length for i in (10, 11, 13, 14)) / 2
    if source_length < .01:
        raise ValueError("Degenerate legs")
    scale = length / source_length
    order = sorted(mapping, key=lambda i: len(mapping[i].parent_recursive))
    root = mapping[0]
    previous = {}
    for frame, data in enumerate(frames, 1):
        v = [Vector(x) for x in data]
        delta = orient @ (v[0] - sample[0]) * scale
        root.location = root.bone.matrix_local.to_3x3().inverted() @ delta
        root.keyframe_insert("location", frame=frame, group=root.name)
        rotations = {}
        for i in order:
            if i == 0:
                continue
            b = mapping[i]
            axis = orient @ (v[i] - v[PARENTS[i]])
            parent = next((p for p in b.parent_recursive if p.name in rotations), None)
            base = b.bone.matrix_local.to_quaternion()
            if parent:
                base = rotations[parent.name] @ parent.bone.matrix_local.to_quaternion().inverted() @ base
            q = (base @ Vector((0, 1, 0))).rotation_difference(axis) @ base if axis.length > 1e-6 else base
            rotations[b.name] = q
            local = base.inverted() @ q
            if i in previous and local.dot(previous[i]) < 0:
                local.negate()
            previous[i] = local
            b.rotation_mode = "QUATERNION"
            b.rotation_quaternion = local
            b.keyframe_insert("rotation_quaternion", frame=frame, group=b.name)
    rig.animation_data.action.name = "Ruyi - " + file.parent.name
    scene.render.fps, scene.render.fps_base = clip["fps"], 1
    scene.frame_start, scene.frame_end = 1, len(frames)
    scene.frame_set(1)


class RUYI_OT_import_motion(bpy.types.Operator, ImportHelper):
    bl_idname = "import_anim.ruyi_motion"
    bl_label = "Import Ruyi Motion"
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        try:
            transfer(context.active_object, Path(self.filepath), context.scene)
        except (ValueError, OSError, TypeError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def menu(self, context):
    self.layout.operator(RUYI_OT_import_motion.bl_idname, text="Ruyi Motion (.json)")


def register():
    bpy.utils.register_class(RUYI_OT_import_motion)
    bpy.types.TOPBAR_MT_file_import.append(menu)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu)
    bpy.utils.unregister_class(RUYI_OT_import_motion)


if __name__ == "__main__":
    register()
