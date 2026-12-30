## Exercise the portable picker inside free exploration, with one live player.
## Run with a fresh KK_EVIDENCE and an extracted local converter.
extends "res://game/tests/wardrobe/check-wardrobe-runner.gd"

var tool := ""
var cards := PackedStringArray()
var roots := PackedStringArray()
var ids := ["1003", "1019"]
var evidence := OS.get_environment("KK_EVIDENCE")


func _pick(index: int, mods_index: int, apply: bool) -> bool:
	var before := player._kk_actor
	var position := player.global_position
	var model := player._character_model
	_key(KEY_J, true)
	await process_frame
	var room := _room()
	if not room or not paused:
		push_error("No in-game wardrobe")
		return false
	if room.panel:
		room.panel.choose_source.emit()
		await process_frame
	if not room._has_tool():
		_check(room._tool_button.visible, "Missing tool must have a picker")
		room._tool_dialog.dir_selected.emit(tool)
	_check(room._has_tool(), "Portable tool could not be selected")
	room._picker.dir_selected.emit(roots[index] if mods_index == index else Room._option("--kk-missing"))
	room._card_dialog.file_selected.emit(cards[index])
	_check(room._form.visible and not room._start.disabled, "Input form not ready")
	room._start.pressed.emit()
	var limit := Time.get_ticks_msec() + 60000
	while room._pid > 0 and Time.get_ticks_msec() < limit:
		await process_frame
	_check(player.global_position == position and player._kk_actor == before, "Preview changed player")
	_check(player._character_model == model and paused, "Uncommitted model leaked into game")
	if mods_index != index:
		_check(not room.panel and room._status.text.contains("zipmod"), "Expected missing MOD")
		room._back.pressed.emit()
		_check(room.panel and room.actor == before, "Lost current wardrobe after error")
		if not room.panel:
			return false
		room.panel._cancel.pressed.emit()
	else:
		if not room.panel:
			push_error("Cannot preview " + ids[index] + " / " + room._status.text)
			return false
		_check(str(room.actor.slots.data.actor) == ids[index] + "_09_h00", "Wrong preview")
		var digest := FileAccess.get_sha256(cards[index])
		_check(room.actor.slots.data.card.sha256 == digest, "Wrong preview card data")
		if apply:
			room.panel._apply.pressed.emit()
		else:
			room.panel._cancel.pressed.emit()
	await process_frame
	_check(not paused and not _room(), "Overlay did not close")
	_check(player.global_position.distance_to(position) < .04, "Replacing the character moved player")
	if not apply:
		_check(player._kk_actor == before and player._character_model == model, "Cancel changed player")
		return not failed
	if not player._kk_actor or not player.motion:
		push_error("Missing live actor")
		return false
	var fit: RefCounted = player._character_model.get_meta(&"kk_slots")
	_check(player.active_character_path == Runner.KK_CHARACTER and not player.model_proxy.visible, "Wrong player")
	_check(player._kk_actor.slots.data.card.sha256 == FileAccess.get_sha256(cards[index]), "Wrong live card")
	_check(fit.state.items[0] == ("school01" if index == 0 else "jacket"), "Wrong live outfit")
	_check(fit._rig.get_bone_count() == (300 if index == 0 else 273), "Wrong live skeleton")
	_check(fit._body.mesh.surface_get_array_len(0) == (9071 if index == 0 else 8431), "Wrong live body")
	_check(player.motion.rig == fit._rig, "Motion still bound to earlier actor")
	var start := player.global_position
	Input.action_press("move_forward")
	for i in 30:
		await physics_frame
	Input.action_release("move_forward")
	var travel := player.global_position.distance_to(start)
	_check(travel > .3, "Live actor cannot move")
	print("ACTIVE_KK ", ids[index], " travel_m=", snappedf(travel, .001))
	for i in 16:
		await physics_frame
	return not failed


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	tool = Room._option("--portable-dir")
	cards = PackedStringArray([Room._option("--input-a"), Room._option("--input-b")])
	roots = PackedStringArray([Room._option("--kk-a"), Room._option("--kk-b")])
	if "--wardrobe-test" not in args or "--kk-select" not in args or tool.is_empty() \
			or evidence.is_empty() or not DirAccess.dir_exists_absolute(evidence):
		quit(1)
		return
	var campus := Campus.instantiate()
	root.add_child(campus)
	player = campus.get_node("Player") as Runner
	for i in 24:
		await physics_frame
	# Apply the first card. Fail the second with wrong files, cancel it with
	# correct files, then apply it and switch back to the first card.
	for job in [[0,0,true], [1,0,false], [1,1,false], [1,1,true], [0,0,true]]:
		if not await _pick(job[0], job[1], job[2]):
			failed = true
			break
	print("LIVE_SWAP_RESULT ok=", not failed, " checks=", checks)
	campus.queue_free()
	await process_frame
	quit(1 if failed else 0)
