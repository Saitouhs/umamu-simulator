## Run with --wardrobe-test and either --kk-package=<folder> or --kk-root=<folder>.
## No campus scene, KK installation or Unity runtime is needed with a cached package.
extends SceneTree

const Room := preload("res://game/wardrobe/room.gd")
const Library := preload("res://game/wardrobe/slots/library.gd")
const MASKS := [333, 335, 335, 4, 335, 269, 9]
var failed := false
var checks := 0
var evidence := OS.get_environment("KK_EVIDENCE")


func _initialize() -> void:
	call_deferred("_run")


func _check(ok: bool, reason: String) -> void:
	checks += 1
	if not ok:
		failed = true
		push_error(reason)


func _shot(name: String) -> void:
	if DisplayServer.get_name() == "headless" or "--screenshots" not in OS.get_cmdline_user_args():
		return
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	_check(image.save_png(evidence.path_join(name + ".png")) == OK, "Screenshot " + name)


func _key(code: Key, backwards := false) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = true
	event.shift_pressed = backwards
	root.push_input(event)


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or not DirAccess.dir_exists_absolute(evidence):
		push_error("Set KK_EVIDENCE and pass --wardrobe-test to isolate the test bookmark.")
		quit(1)
		return
	var room := Room.new()
	root.add_child(room)
	var deadline := Time.get_ticks_msec() + 300000
	while room._pid > 0 and Time.get_ticks_msec() < deadline:
		await process_frame
	var panel := room.panel
	if not panel or not panel._fit:
		push_error("Missing fitting room: " + room._status.text)
		quit(1)
		return
	var fit := panel._fit
	var lib := fit.library
	var body := fit._body
	var rig := fit._rig
	var head := fit._model.get_node(fit._model.get_meta(&"kk_mount")).get_child(0)
	_check(lib.data.card.sliders.size() == 44, "Body controls")
	var expected := Room._option("--expect-actor", "1003")
	var digital := expected == "1019"
	_check(str(lib.data.actor) == expected+"_09_h00", "Selected card identity")
	_check(fit.state.preset == 1 and fit.state.items[0] == ("jacket" if digital else "school01"), "Card indoor uniform")
	_check(int(lib.data.presets[1].ids[0]) == (2 if digital else 77302102), "KK school item")
	_check(int(lib.data.presets[1].ids[1]) == (4 if digital else 0), "KK lower item")
	_check(lib.data.card.head_version == ("0.50.0" if digital else "0.48.0"), "KK head release")
	_check(head.get_parent().get_meta(&"asset")=="heads/"+expected+"_09_h00.glb", "Head identity")
	_check(lib.data.slots.size() == Library.N and panel._picks.size() == Library.N, "Nine slots")
	_check(rig.get_bone_count() == int(lib.data.bones), "Skeleton")
	_check(body.mesh.surface_get_array_len(0) == (8431 if digital else 9071), "V028 body")
	for i in 6:
		await physics_frame
	await _shot("01-school")
	for control: Control in [panel._apply, panel._cancel, panel._restore, panel._image, panel._toggles.back()]:
		_check(root.get_visible_rect().encloses(control.get_global_rect()), "Clipped control " + control.name)
	panel._poses[1].pressed.emit()
	var joint := rig.find_bone("Knee_L")
	var initial := rig.get_bone_pose_rotation(joint)
	for i in 22:
		await physics_frame
	_check(not initial.is_equal_approx(rig.get_bone_pose_rotation(joint)), "Walk preview did not advance")
	panel._view.rotate_model(-70.)
	await _shot("02-walk")
	panel._poses[2].pressed.emit()
	initial = rig.get_bone_pose_rotation(joint)
	for i in 20:
		await physics_frame
	_check(not initial.is_equal_approx(rig.get_bone_pose_rotation(joint)), "Run preview did not advance")
	await _shot("03-run")
	panel._view.zoom(true, .25)
	_check(panel._view.span < panel._view.FULL, "Zoom")
	panel._view.reset()
	panel._poses[0].pressed.emit()
	_key(KEY_J)
	_check(fit.state.preset == 2, "J")
	_key(KEY_J, true)
	_check(fit.state.preset == 1, "Shift+J")
	_key(KEY_0)
	_check(fit.state.preset == 0, "0")
	for i in 24:
		await physics_frame
	await _shot("04-default")
	var native := 0
	for i in lib.data.presets.size():
		panel._preset.item_selected.emit(i)
		_check(fit.state == lib.preset(i), "Preset " + str(i))
		var row: Dictionary = lib.data.presets[i]
		if row.has("coordinate"):
			_check(int(fit.shown.visible) == (335 if digital and int(row.coordinate)==0 else MASKS[int(row.coordinate)]), "Native mask " + str(i))
			native += 1
	_check(native == 7, "All card coordinates")
	var seen := {}
	for slot in Library.N:
		var picker := panel._picks[slot]
		for i in picker.item_count:
			var key: String = picker.get_item_metadata(i)
			_check(not lib.meshes(key, rig).is_empty(), "Skin binding " + key)
			panel._picks[slot].item_selected.emit(i)
			_check(fit.state.items[slot] == key, "Select " + key)
			seen[key] = true
		var before: int = fit.state.hidden
		panel._toggles[slot].pressed.emit()
		_check(int(fit.state.hidden) == (before ^ (1 << slot)), "Only toggle " + str(slot))
		panel._toggles[slot].pressed.emit()
		_check(int(fit.state.hidden) == before, "Toggle again " + str(slot))
	_check(seen.size() == lib.data.items.size(), "Items not reachable in UI")
	panel._preset.item_selected.emit(1)
	panel._shoes[1].pressed.emit()
	_check(fit.state.shoe == 8 and not (int(fit.shown.visible) & 128), "Outdoor shoes")
	panel._shoes[0].pressed.emit()
	_check(fit.state.shoe == 7 and not (int(fit.shown.visible) & 256), "Indoor shoes")
	panel._toggles[6].pressed.emit()
	var look := fit.state.duplicate(true)
	panel._apply.pressed.emit()
	_check(not panel._recall.disabled and lib.saved_look() == look, "Saved outfit")
	panel._restore.pressed.emit()
	_check(fit.state == lib.current, "Restore")
	panel._recall.pressed.emit()
	_check(fit.state == look, "Recall")
	var wrong := look.duplicate(true)
	wrong.items[0] = "unavailable"
	_check(not fit.apply(wrong) and fit.state == look, "Rollback after bad item")
	_check(fit._rig == rig and fit._body == body and head.get_parent() != null, "Body, skeleton and head identity")
	_check(room.actor.reload_head(fit._model), "Head mount")
	panel._restore.pressed.emit()
	panel._toggles[6].pressed.emit()
	var pending := fit.state.duplicate(true)
	panel.choose_source.emit()
	await process_frame
	_check(room._form.visible and not room._offline.disabled, "Reader and package shortcut")
	await _shot("05-source")
	room._back.pressed.emit()
	await process_frame
	_check(room.panel != null and room.panel._fit.state == pending, "Return to wardrobe and restore draft")
	print("WARDROBE_RESULT ok=", not failed, " checks=", checks, " items=", seen.size(),
			" presets=", lib.data.presets.size(), " card=", native, " bones=", rig.get_bone_count() if is_instance_valid(rig) else int(lib.data.bones))
	room.queue_free()
	await process_frame
	quit(1 if failed else 0)
