"""Background Blender worker. No user scripts, drivers, startup file or arbitrary .blend input."""
import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

clip = json.loads(Path("motion.json").read_text(encoding="utf-8"))
opts = json.loads(Path("request.json").read_text(encoding="utf-8"))
xyz = np.asarray(clip["positions"])
confidence = np.asarray(clip["confidence"])
parents = clip["parents"]
names = clip["joints"]
cx, cz, span = clip["view"]
fps, count = clip["fps"], len(xyz)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = fps
scene.frame_start, scene.frame_end = 1, count
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.cycles.max_bounces = 1
scene.cycles.use_denoising = False
scene.render.threads_mode = "FIXED"
scene.render.threads = 4
scene.render.resolution_percentage = 100
scene.render.resolution_x = scene.render.resolution_y = 384
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.use_persistent_data = True
scene.world = bpy.data.worlds.new("Softbox")
scene.world.color = (.46, .5, .58)
bpy.ops.object.camera_add(location=(cx, -25, cz + .06), rotation=(math.pi/2, 0, 0))
camera = scene.camera = bpy.context.object
camera.data.type = "ORTHO"
camera.data.ortho_scale = span
for loc, power in [((-3, -4, 4), 520), ((2, 2, 3), 430)]:
    bpy.ops.object.light_add(type="AREA", location=loc)
    light = bpy.context.object
    light.data.energy = power
    light.data.size = 3
    light.rotation_euler = (Vector((cx, 0, cz)) - light.location).to_track_quat("-Z", "Y").to_euler()


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = .35
    return mat


ivory = material("Ceramic", (.83, .86, .79))
navy = material("Flexible joints", (.021, .05, .08))
accent = material("Signal orange", (.96, .19, .038))
teal = material("Teal", (.025, .46, .48))
armature = bpy.data.armatures.new("Ruyi Humanoid")
rig = bpy.data.objects.new("Reference Rig", armature)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
rig.show_in_front = True
armature.display_type = "STICK"
# Symmetric rest proportions, measured in the performer's normalized space.
deltas = xyz[:, 1:] - xyz[:, np.array(parents[1:])]
lengths = np.r_[0, np.median(np.linalg.norm(deltas, axis=2), axis=0)]
for a, b in [(3, 6), (4, 7), (5, 8), (9, 12), (10, 13), (11, 14)]:
    lengths[a] = lengths[b] = (lengths[a] + lengths[b]) / 2
limits = [(0, 0), (.4, .62), (.12, .32)] + [(.11, .29), (.18, .42), (.17, .4)]*2 + [(.055, .19), (.25, .63), (.25, .6)]*2
lengths = np.clip(lengths, *zip(*limits))
if opts["rig"] == "hero":
    lengths[[3, 6, 10, 11, 13, 14]] *= 1.14
elif opts["rig"] == "compact":
    lengths[2] *= 1.23
    lengths[[4, 5, 7, 8, 10, 11, 13, 14]] *= .79
directions = [(0, 0, 0), (0, 0, 1), (0, 0, 1)] + [(1, 0, 0)]*3 + [(-1, 0, 0)]*3
directions += [(1, 0, 0), (0, 0, -1), (0, 0, -1), (-1, 0, 0), (0, 0, -1), (0, 0, -1)]
rest = [Vector((0, 0, lengths[10] + lengths[11] + .06))]
bpy.ops.object.mode_set(mode="EDIT")
root = armature.edit_bones.new(names[0])
root.head, root.tail = rest[0] - Vector((0, 0, .08)), rest[0]
for i in range(1, 15):
    parent = parents[i]
    bone = armature.edit_bones.new(names[i])
    head = rest[parent]
    rest.append(head + Vector(directions[i]) * float(lengths[i]))
    bone.head, bone.tail = head, rest[-1]
    bone.parent = armature.edit_bones[names[parent]]
    bone.use_connect = True
bpy.ops.object.mode_set(mode="OBJECT")
pieces = []


def part(label, bone_index, location, radii, mat, axes):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, location=location)
    ob = bpy.context.object
    ob.name = label
    ob.scale = radii
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.use_smooth = True
    # Bind one rigid shell per segment, leaving the joints and keyframes editable.
    group = ob.vertex_groups.new(name=names[bone_index])
    group.add(list(range(len(ob.data.vertices))), 1, "REPLACE")
    modifier = ob.modifiers.new("Rig", "ARMATURE")
    modifier.object = rig
    pieces.append((ob, Vector(radii), axes))


for i in range(1, 15):
    p = parents[i]
    r = [.07, .11, .043, .059, .056, .048, .059, .056, .048, .067, .082, .063, .067, .082, .063][i]
    axis = 0 if abs(directions[i][0]) else 2
    radii = [r, r, r]
    radii[axis] = float(lengths[i]) * .54
    if i == 1:
        radii = [.165, .116, lengths[i] * .56]
    center = rest[p].lerp(rest[i], .5)
    part(names[i] + " shell", i, center, radii, teal if i in [1, 10, 13] else ivory, {0, 1, 2} - {axis})
    part(names[i] + " joint", i, rest[i], (r, r, r), accent if i in [3, 6, 5, 8] else navy, {0, 1, 2})
part("Pelvis", 0, rest[0], (.155, .097, .10), navy, {0, 1})
part("Helmet", 2, rest[2], (.109, .115, .145), ivory, {0, 1, 2})
part("Visor", 2, rest[2] + Vector((0, -.066, 0)), (.101, .067, .063), navy, {0, 1, 2})
for j in [11, 14]:
    part("Sole", j, rest[j] + Vector((0, -.045, 0)), (.067, .128, .057), accent, {0, 1})

# Transfer world directions onto fixed-length chains. Convert into parent-relative rotations.
poses = xyz.copy()
poses[:, :, 2] += .06
smooth = poses.copy()
smooth[1:-1] = .2 * poses[:-2] + .6 * poses[1:-1] + .2 * poses[2:]
bones = [rig.pose.bones[name] for name in names]
for b in bones:
    b.rotation_mode = "QUATERNION"


def bake(target, keys):
    rig.animation_data_clear()
    prior = [None] * len(names)
    for f in sorted(keys):
        frame = f + 1
        point = target[f]
        bones[0].location = bones[0].bone.matrix_local.to_3x3().inverted() @ (Vector(point[0]) - rest[0])
        bones[0].keyframe_insert("location", frame=frame, group=names[0])
        global_q = [bones[0].bone.matrix_local.to_quaternion()]
        for j in range(1, 15):
            p = parents[j]
            direction = Vector(point[j] - point[p])
            rel = bones[p].bone.matrix_local.inverted() @ bones[j].bone.matrix_local
            base = global_q[p] @ rel.to_quaternion()
            # Minimal rotation preserves inherited twist when a video supplies no twist information.
            axis = base @ Vector((0, 1, 0))
            q = axis.rotation_difference(direction) @ base if direction.length > 1e-6 else base
            global_q.append(q)
            local = base.inverted() @ q
            if prior[j] is not None and local.dot(prior[j]) < 0:
                local.negate()
            prior[j] = local
            bones[j].rotation_quaternion = local
            bones[j].keyframe_insert("rotation_quaternion", frame=frame, group=names[j])
    action = rig.animation_data.action
    action.name = "Reference body"
    for curve in action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"


def evaluate():
    evaluated = []
    for f in range(1, count + 1):
        scene.frame_set(f)
        evaluated.append([tuple(b.tail) for b in bones])
    result = np.asarray(evaluated)
    result[:, :, 2] -= .06
    errors = np.linalg.norm((result - xyz)[:, :, [0, 2]], axis=2) * 384 / span
    return result, (errors * confidence).sum(axis=1) / np.maximum(confidence.sum(axis=1), .001)


keys = set(range(0, count, opts["step"])) | {count - 1}
focus = min(count - 1, max(0, round((opts.get("focusSeconds", clip["start"]) - clip["start"]) * fps)))
keys.add(focus)
bake(smooth, keys)
actual, error = evaluate()
before = float(error.mean())
initial = len(keys)
best = smooth
for _ in range(opts["passes"]):
    if max(error) < 1:
        break
    # Add keys at the largest residuals and use measured screen coordinates at confident joints.
    candidates = [int(k) for k in np.argsort(-error) if k not in keys and error[k] > 1]
    proposal = keys.union(candidates[:max(1, count // 5)])
    corrected = best + np.clip(confidence[..., None], 0, 1) * (poses - best)
    bake(corrected, proposal)
    trial, residual = evaluate()
    if residual.mean() + .001 >= error.mean():
        bake(best, keys)
        break
    actual, error, keys, best = trial, residual, proposal, corrected
# Compare actual Cycles alpha with the observed silhouette before accepting a volume adjustment.
def set_width(scale):
    for ob, radii, axes in pieces:
        ob.scale = [r * (scale if k in axes else 1) for k, r in enumerate(radii)]


def render(i, name):
    scene.frame_set(i + 1)
    scene.render.filepath = str(Path(name).resolve())
    bpy.ops.render.render(write_still=True)


def alpha(path, channel):
    image = bpy.data.images.load(str(Path(path).resolve()), check_existing=False)
    pixels = np.empty(384 * 384 * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels[channel::4] > .5


def fit_score(scale, samples):
    set_width(scale)
    scores = []
    for f in samples:
        truth = alpha(f"mask-{f}.png", 0)
        if not truth.any():
            continue
        render(f, "probe.png")
        mask = alpha("probe.png", 3)
        scores.append(float((mask & truth).sum() / max(1, (mask | truth).sum())))
    return float(np.mean(scores)) if scores else 0


width, trials = 1., []
if opts["passes"] and clip["source"] == "video":
    samples = sorted(set([count // 4, count // 2, 3 * count // 4]))
    for scale in [1., .86, 1.15]:
        trials.append([scale, round(fit_score(scale, samples), 5)])
    width = max(trials, key=lambda item: item[1])[0]
set_width(width)
for i in range(count):
    render(i, f"render-{i}.png")
for i in sorted(keys):
    scene.timeline_markers.new(f"{clip['start'] + i/fps:.3f}s", frame=i + 1)
scene.frame_set(focus + 1)
scene.render.filepath = "//render/"
scene.render.use_persistent_data = False
scene["reference_start_seconds"] = clip["start"]
scene["reference_fps"] = fps
scene["reference_source"] = clip["source"]
scene["reference_width_scale"] = width
scene["reference_error_px"] = float(error.mean())
for ob in bpy.context.selected_objects:
    ob.select_set(False)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_perspective = "ORTHO"
            space.region_3d.view_rotation = camera.rotation_euler.to_quaternion()
            space.region_3d.view_location = (cx, 0, cz + .06)
            space.region_3d.view_distance = span * 1.25
            space.shading.color_type = "MATERIAL"
            space.overlay.show_extras = False
bpy.ops.wm.save_as_mainfile(filepath=str(Path("animation.blend").resolve()), compress=True)
Path("solve.json").write_text(json.dumps(dict(positions=actual.round(6).tolist(), rig=opts["rig"],
    focusFrame=focus + 1, initialKeys=initial, finalKeys=len(keys), beforePx=round(before, 4), afterPx=round(float(error.mean()), 4),
    width=width, silhouetteTrials=trials), allow_nan=False))
