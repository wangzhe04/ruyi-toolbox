# Godot 4: a native editable rig and an AnimationPlayer, independent of importer plug-ins.
extends SceneTree

var directory := OS.get_environment("RUYI_EDITOR_REQUEST").get_base_dir()
var request: Dictionary
var data: Dictionary


func read_json(name: String) -> Dictionary:
	return JSON.parse_string(FileAccess.get_file_as_string(directory.path_join(name)))


func vector(v: Array) -> Vector3:
	return Vector3(v[0], v[1], v[2])


func add_motion() -> Node3D:
	var rig := Node3D.new()
	rig.name = request.asset
	var bones := Skeleton3D.new()
	bones.name = "Skeleton3D"
	rig.add_child(bones)
	bones.owner = rig
	var player := AnimationPlayer.new()
	player.name = "AnimationPlayer"
	rig.add_child(player)
	player.owner = rig
	var animation := Animation.new()
	animation.length = (request.frames - 1) / 30.0
	animation.step = 1.0 / 30.0
	for i in data.names.size():
		var bone: String = data.names[i]
		var parent := int(data.parents[i])
		bones.add_bone(bone)
		var offset := Vector3.ZERO
		if parent >= 0:
			bones.set_bone_parent(i, parent)
			offset = vector(data.rest[i]) - vector(data.rest[parent])
		bones.set_bone_rest(i, Transform3D(Basis.IDENTITY, offset))
		var track := animation.add_track(Animation.TYPE_ROTATION_3D)
		animation.track_set_path(track, NodePath("Skeleton3D:" + bone))
		for t in int(request.frames):
			var q: Array = data.rotations[t][i]
			animation.rotation_track_insert_key(track, t / 30.0, Quaternion(q[0], q[1], q[2], q[3]).normalized())
	bones.reset_bone_poses()
	var root_track := animation.add_track(Animation.TYPE_POSITION_3D)
	animation.track_set_path(root_track, NodePath("Skeleton3D:" + data.names[0]))
	for t in int(request.frames):
		animation.position_track_insert_key(root_track, t / 30.0, vector(data.origin[t]))
	var library := AnimationLibrary.new()
	library.add_animation("RuyiMotion", animation)
	player.add_animation_library("", library)
	return rig


func verify(rig: Node3D) -> bool:
	var player: AnimationPlayer = rig.get_node("AnimationPlayer")
	var bones: Skeleton3D = rig.get_node("Skeleton3D")
	var animation := player.get_animation("RuyiMotion")
	if animation.get_track_count() != request.joints + 1 or bones.get_bone_count() != request.joints:
		return false
	if abs(animation.length * 30.0 - request.frames + 1) > 0.01:
		return false
	for track in animation.get_track_count():
		if animation.track_get_key_count(track) != request.frames:
			return false
	player.play("RuyiMotion")
	for k in request.samples.size():
		player.seek(request.samples[k] / 30.0, true)
		bones.force_update_all_bone_transforms()
		for j in bones.get_bone_count():
			var head := bones.get_bone_global_pose(j).origin
			if not head.is_finite() or head.distance_to(vector(request.expected[k][j])) > 0.001:
				push_error("Joint mismatch at sample %d, joint %d: %s vs %s" % [k, j, head, request.expected[k][j]])
				return false
	return true


func run() -> bool:
	request = read_json("input.json")
	var output: String = "res://RuyiMotion/" + request.asset + ".tscn"
	var rig: Node3D
	if request.phase == "create":
		data = read_json("skeleton.json")
		rig = add_motion()
		var scene := PackedScene.new()
		if FileAccess.file_exists(output) or scene.pack(rig) != OK or ResourceSaver.save(scene, output) != OK:
			return false
	else:
		var scene := ResourceLoader.load(output, "PackedScene", ResourceLoader.CACHE_MODE_IGNORE) as PackedScene
		if not scene:
			return false
		rig = scene.instantiate()
	root.add_child(rig)
	if not verify(rig):
		return false
	var result := {"phase": request.phase, "frames": request.frames, "tracks": request.joints + 1, "posesVerified": true}
	var report := FileAccess.open(directory.path_join(request.phase + ".json"), FileAccess.WRITE)
	report.store_string(JSON.stringify(result))
	report.close()
	return true


func _initialize() -> void:
	# AnimationPlayer needs a ready SceneTree before it can apply seek().
	execute.call_deferred()


func execute() -> void:
	# Leave a non-success exit scheduled if a script runtime error interrupts validation.
	quit(1)
	if run():
		quit(0)
