"""Bake the full source skeleton to an editable Blender action. Only read the job's own files."""
import json
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from scipy.spatial.transform import Rotation


def bake():
    sk = json.loads(Path("skeleton.json").read_text("utf8"))
    names, parents = sk["names"], sk["parents"]
    # Kimodo metres Y up -> Blender metres Z up.
    axes = np.array([[1., 0, 0], [0, 0, -1], [0, 1, 0]])
    rest = np.asarray(sk["rest"])
    rest = (rest - rest[0]) @ axes.T
    with np.load("motion.npz", allow_pickle=False) as clip:
        local = axes @ clip["local_rot_mats"] @ axes.T
        root = clip["root_positions"] @ axes.T
        expected = clip["posed_joints"] @ axes.T
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = sk["fps"]
    scene.frame_start, scene.frame_end = 1, len(root)
    armature = bpy.data.armatures.new("Ruyi Full Skeleton")
    rig = bpy.data.objects.new("Armature", armature)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = []
    for i, name in enumerate(names):
        b = armature.edit_bones.new(name)
        parent = parents[i]
        if parent >= 0:
            b.parent = bones[parent]
        b.head = Vector(rest[i])
        children = [j for j, p in enumerate(parents) if p == i and np.linalg.norm(rest[j]-rest[i]) > .001]
        if children:
            b.tail = Vector(rest[children[0]])
        else:
            d = rest[i] - rest[parent]
            b.tail = b.head + (Vector(d).normalized() if np.linalg.norm(d) > .001 else Vector((0, 0, 1))) * .02
        bones.append(b)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.animation_data_create()
    action = bpy.data.actions.new("Ruyi Motion")
    rig.animation_data.action = action
    frames = np.arange(1, len(root)+1)

    def keys(bone, prop, values):
        for index, values_1d in enumerate(values.T):
            curve = action.fcurves.new(bone.path_from_id(prop), index=index, action_group=bone.name)
            curve.keyframe_points.add(len(root))
            curve.keyframe_points.foreach_set("co", np.column_stack((frames, values_1d)).ravel())
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
            curve.update()

    for i, name in enumerate(names):
        bone = rig.pose.bones[name]
        bone.rotation_mode = "QUATERNION"
        bind = np.array(armature.bones[name].matrix_local.to_3x3())
        quat = Rotation.from_matrix(bind.T @ local[:, i] @ bind).as_quat()
        signs = np.sign((quat[1:] * quat[:-1]).sum(axis=1))
        quat[1:] *= np.cumprod(np.where(signs < 0, -1., 1.))[:, None]
        keys(bone, "rotation_quaternion", quat[:, [3, 0, 1, 2]])
        if parents[i] < 0:
            keys(bone, "location", root @ bind)
    if hasattr(action, "slots") and len(action.slots):
        rig.animation_data.action_slot = action.slots[0]
    for index in (0, len(root)//2, len(root)-1):
        scene.frame_set(index+1)
        heads = np.array([list(rig.pose.bones[n].head) for n in names])
        error = np.linalg.norm(heads-expected[index], axis=-1).max()
        if error > .0002:
            raise ValueError(f"Blender skeleton mismatch: {error} m")
    scene.frame_set(1)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(Path("full.blend").resolve())):
        raise RuntimeError("Blender save failed")
    result = bpy.ops.export_scene.fbx(filepath=str(Path("source.fbx").resolve()), object_types={"ARMATURE"},
                                      add_leaf_bones=False, bake_anim_use_all_actions=False,
                                      bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0.,
                                      axis_forward="-Y", axis_up="Z")
    if "FINISHED" not in result:
        raise RuntimeError("FBX export failed")


if __name__ == "__main__":
    bake()
