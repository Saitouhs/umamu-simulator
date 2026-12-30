## Integration test in the original game. The offline fitting test needs no game scene.
extends SceneTree

const Campus := preload("res://game/campus/campus-walk.tscn")
const Runner := preload("res://game/runner/runner.gd")
const Room := preload("res://game/wardrobe/room.gd")
var failed := false
var checks := 0
var player: Runner


func _initialize() -> void:
	call_deferred("_run")


func _check(value: bool, message: String) -> void:
	checks += 1
	if not value:
		failed = true
		push_error(message)


func _key(code: Key, ctrl := false, backwards := false) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.ctrl_pressed = ctrl
	event.shift_pressed = backwards
	event.pressed = true
	root.push_input(event)


func _room() -> Room:
	return player.get_node_or_null("LocalWardrobe/Wardrobe") as Room


func _shot(name: String) -> void:
	if DisplayServer.get_name() == "headless" or "--screenshots" not in OS.get_cmdline_user_args():
		return
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var path := OS.get_environment("KK_EVIDENCE").path_join(name + ".png")
	_check(image.save_png(path) == OK, "Screenshot " + name)


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args():
		quit(1)
		return
	var campus := Campus.instantiate()
	root.add_child(campus)
	player = campus.get_node("Player") as Runner
	for i in 24:
		await physics_frame
	var before := player.active_character_path
	var spawn := player.global_position
	_key(KEY_J, true)
	await process_frame
	var room := _room()
	var expiry := Time.get_ticks_msec() + 300000
	while room and room._pid > 0 and Time.get_ticks_msec() < expiry:
		await process_frame
	if not room or not paused or not room.panel:
		push_error("Ctrl+J did not open the fitting room in the paused player.")
		quit(1)
		return
	_check(player.active_character_path == before, "Opening changed player")
	_check(player.global_position == spawn, "Moving while paused")
	room.panel._apply.pressed.emit()
	await process_frame
	_check(not paused and not _room(), "Apply should close the overlay")
	_check(player.active_character_path == Runner.KK_CHARACTER and player.motion != null, "Runner pose")
	if not player._kk_actor:
		push_error("No actor after applying")
		quit(1)
		return
	var model := player._character_model
	var fit: RefCounted = model.get_meta(&"kk_slots")
	var body: MeshInstance3D = fit._body
	var rig: Skeleton3D = fit._rig
	_check(not player.model_proxy.visible and fit.state.preset == 1, "Card outfit")
	_check(player.global_position.distance_to(spawn) < .04, "Application moved the player")
	for i in 8:
		await physics_frame
	await _shot("06-player")
	if DisplayServer.get_name() != "headless":
		var front := Camera3D.new()
		campus.add_child(front)
		front.fov = 39.
		var center := player.global_position + Vector3.UP * .8
		front.global_position = center + player.facing.global_basis.z.normalized() * 2.75
		front.look_at(center)
		front.current = true
		await _shot("07-uniform")
		front.clear_current()
		front.queue_free()
	var start := player.global_position
	Input.action_press("move_forward")
	for i in 44:
		await physics_frame
	Input.action_release("move_forward")
	var travel := player.global_position.distance_to(start)
	_check(travel > .3, "Wardrobe player could not move")
	_key(KEY_J)
	_check(fit.state.preset == 2, "Next")
	_key(KEY_J, false, true)
	_check(fit.state.preset == 1, "Previous")
	_key(KEY_0)
	_check(fit.state.preset == 0, "Default")
	_key(KEY_F5)
	_check(model.get_node(model.get_meta(&"kk_mount")).get_child_count() == 1, "Head reload")
	_key(KEY_J, true)
	room = _room()
	if not room or not room.panel:
		push_error("Could not reopen the overlay")
		quit(1)
		return
	_check(room.panel._fit.state == fit.state, "Reopen did not preserve runner choices")
	room.panel._preset.item_selected.emit(1)
	_check(fit.state.preset == 0, "Preview leaked")
	_key(KEY_ESCAPE)
	await process_frame
	_check(not paused and not _room() and fit.state.preset == 0, "Cancel mutated player")
	_key(KEY_J, true)
	room = _room()
	room.panel._preset.item_selected.emit(1)
	room.panel._toggles[6].pressed.emit()
	var draft: Dictionary = room.panel._fit.state.duplicate(true)
	room.panel._apply.pressed.emit()
	await process_frame
	_check(not paused and fit.state == draft, "Apply one slot")
	_check(model == player._character_model and body == fit._body and rig == fit._rig, "Rebuilt body")
	player.movement_locked = true
	_key(KEY_J, true)
	_check(not _room(), "Opened over locked movement")
	player.movement_locked = false
	player.competition = true
	_key(KEY_J, true)
	_check(not _room(), "Opened during race")
	player.competition = false
	_key(KEY_TAB)
	var menu := campus.get_node("Controls/CharacterMenu") as Control
	_check(menu.visible and paused, "Native menu")
	var choices := menu.get_node("%Choices") as ItemList
	var target := -1
	for i in choices.item_count:
		var path: String = choices.get_item_metadata(i)
		_check(path != Runner.KK_CHARACTER, "Virtual model path leaked into roster")
		if path == before:
			target = i
	_check(target >= 0, "Initial character missing")
	if target >= 0:
		choices.select(target)
		choices.item_selected.emit(target)
		menu.get_node("%Switch").pressed.emit()
	await process_frame
	_check(not paused and player.active_character_path == before and not player._kk_actor, "Native switch back")
	_check(player.model_proxy.visible == before.is_empty(), "Native proxy visibility")
	print("WARDROBE_RUNNER ok=", not failed, " checks=", checks, " travel_m=", snappedf(travel, .001))
	campus.queue_free()
	await process_frame
	quit(1 if failed else 0)
