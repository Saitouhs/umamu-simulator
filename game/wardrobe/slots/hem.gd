## Transfer the motion of the ten skirt panels to the extra garment joints.
## A modifier runs after the pose solver and leaves each rest pivot intact.
extends SkeletonModifier3D

var wide_skirt := false
var _arms := PackedInt32Array()
var _palms := PackedInt32Array()
var _hip := -1
var _sources := PackedInt32Array()
var _targets := PackedInt32Array()
var _drapes := PackedInt32Array()
var _rest: Array[Quaternion] = []


func bind(rig: Skeleton3D) -> void:
	_hip = rig.find_bone("Hip")
	for side in ["L", "R"]:
		_arms.append(rig.find_bone("Arm_" + side))
		_palms.append(rig.find_bone("Hand_Attach_" + side))
	for i in rig.get_bone_count():
		var joint := String(rig.get_bone_name(i))
		if joint.begins_with("KKDrape_"):
			_drapes.append(i)
		if not joint.begins_with("Sp_Slot_MSkirt0_"):
			continue
		var source := rig.find_bone(joint.get_slice("_KKVariant",0).replace("Sp_Slot_", "Sp_Hi_"))
		if source < 0:
			continue
		_sources.append(source)
		_targets.append(i)
		_rest.append(rig.get_bone_rest(i).basis.get_rotation_quaternion()
				* rig.get_bone_rest(source).basis.get_rotation_quaternion().inverse())


func _process_modification() -> void:
	var rig := get_skeleton()
	if wide_skirt:
		_clear_cuffs(rig)
	for index in _drapes:
		# The anchor follows the posed arm. A loose sleeve hangs under
		# gravity instead of copying the rotation of the entire forearm.
		var driver := rig.get_bone_parent(index)
		var pivot := rig.get_bone_global_pose(driver).origin
		rig.set_bone_global_pose(index,Transform3D(Basis.IDENTITY,pivot))
	if not wide_skirt:
		return
	for i in _sources.size():
		rig.set_bone_pose_rotation(_targets[i], _rest[i] * rig.get_bone_pose_rotation(_sources[i]))

# The one-piece skirt extends beyond the normal idle hand targets. Clear the
# side panels only while a lowered hand is close to the hip, fading into swing.
func _clear_cuffs(rig: Skeleton3D) -> void:
	var center := rig.get_bone_global_pose(_hip).origin
	for index in 2:
		var joint := _arms[index]
		var sign_x := 1. if index == 0 else -1.
		var hand := rig.get_bone_global_pose(_palms[index]).origin
		var relative := hand - center
		var weight := (1. - smoothstep(.07, .23, absf(relative.z))) * (1. - smoothstep(.005, .17, relative.y))
		var out := clampf(.255 - relative.x * sign_x, 0., .13)
		if out * weight < .0001:
			continue
		var length := maxf(.2, rig.get_bone_global_pose(joint).origin.y - hand.y)
		var parent := rig.get_bone_global_pose(rig.get_bone_parent(joint)).basis.orthonormalized()
		var turn := Quaternion(parent.inverse() * Vector3.BACK, sign_x * atan2(out, length) * weight)
		rig.set_bone_pose_rotation(joint, turn * rig.get_bone_pose_rotation(joint))
