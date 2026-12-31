## Start with --rebuild, a fresh KK_EVIDENCE profile and a card with 2+ coordinates.
## No bundled fixtures, campus scene, or writes to normal player preferences.
extends SceneTree

const Room := preload("res://game/wardrobe/room.gd")
const Actor := preload("res://game/wardrobe/actor.gd")
const Bindings := preload("res://game/wardrobe/bindings.gd")
const Runner := preload("res://game/runner/runner.gd")
const Player := preload("res://game/runner/runner.tscn")

var failures := 0
var checks := 0
var evidence := OS.get_environment("KK_EVIDENCE")


func _initialize() -> void:
	call_deferred("_run")


func _check(ok: bool, detail: String) -> bool:
	checks += 1
	if not ok:
		failures += 1
		push_error(detail)
	return ok


func _finish() -> void:
	# Let the trial and runner coroutines release their last GLB references
	# before shutting down the rendering device.
	call_deferred("_finish_after_cleanup")


func _finish_after_cleanup() -> void:
	for child in root.get_children():
		if child is Room:
			child.queue_free()
	for i in 3:
		await process_frame
	if DisplayServer.get_name()!="headless":
		await RenderingServer.frame_post_draw
	print("ON_DEMAND_RESULT ok=",failures==0," checks=",checks)
	quit(0 if failures==0 else 1)


func _settle(room: Room) -> bool:
	var until := Time.get_ticks_msec()+900000
	while is_instance_valid(room) and room._pid>0 and Time.get_ticks_msec()<until:
		await process_frame
	if not is_instance_valid(room):
		return true
	return _check(room._pid<=0,"Timed out "+room._status.text)


func _key(code: Key, backwards := false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.shift_pressed = backwards
	event.pressed = true
	return event


func _shot(name: String) -> void:
	if "--screenshots" in OS.get_cmdline_user_args() and DisplayServer.get_name()!="headless":
		await RenderingServer.frame_post_draw
		var img := root.get_texture().get_image()
		_check(img!=null and img.save_png(evidence.path_join(name+".png"))==OK,"Screenshot "+name)


func _quick(original: Actor, target: int) -> void:
	# Try the deferred target through the live J/Shift+J shortcut too.
	var player := Player.instantiate() as Runner
	player.character_path = ""
	root.add_child(player)
	player.set_physics_process(false)
	var index := int(original.slots.current.preset)
	var first := index if target==index+1 else 0
	var backwards := target==index-1 and target!=0
	if backwards:
		first = index
	var start := original.slots.preset(first)
	if not _check(player._install_card(original,start,"",Bindings.PROXY),"Install runner"):
		player.queue_free()
		return
	var before := player._character_model
	_check(player._wardrobe_key(_key(KEY_J,backwards)),"J was ignored")
	var prompt := player.get_node_or_null("LocalWardrobe/Wardrobe") as Room
	if not _check(prompt!=null and paused and prompt._pid>0,"No pending runner job"):
		player.queue_free()
		return
	_check(player._character_model==before,"Changed runner before conversion")
	await _settle(prompt)
	if is_instance_valid(prompt) and prompt._waiting:
		_check(false,"Runner conversion failed "+prompt._status.text)
		prompt._dismiss_outfit()
	await process_frame
	_check(not paused and player.kk_binding==Bindings.PROXY and player.roster_path()=="","Changed roster identity")
	_check(player._kk_actor.slots.current.preset==target,"Runner did not switch")
	_check(player._wardrobe_key(_key(KEY_J,not backwards)),"Reverse J was ignored")
	_check(player._kk_actor.slots.current.preset==first,"Reverse J failed")
	_check(player._wardrobe_key(_key(KEY_0)),"Uniform shortcut ignored")
	if player._kk_actor.slots.pending_coordinate(0)<0:
		_check(player._kk_actor.slots.current.preset==0,"Uniform did not apply")
	player.queue_free()
	await process_frame


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or evidence.is_empty() or not DirAccess.dir_exists_absolute(evidence) or FileAccess.file_exists(Bindings._filename()):
		push_error("Use a fresh isolated KK_EVIDENCE directory")
		quit(2)
		return
	var room := Room.new()
	root.add_child(room)
	await _settle(room)
	if not _check(room.panel!=null and room.actor!=null,"First outfit failed "+room._status.text):
		_finish()
		return
	var initial := room.actor
	var lib := initial.slots
	var index := int(lib.data.card.selected)+1
	var draft := room.panel._fit.state.duplicate(true)
	var total: int = lib.data.presets.size()
	var target := 1 if index!=1 else 2
	if not _check(total>2 and int(draft.preset)==index and lib.data.card.portable==5,"Expected original current outfit and 2+ coordinates"):
		_finish()
		return
	for i in range(1,total):
		_check((lib.pending_coordinate(i)<0)==(i==index),"Unexpected prefetch "+str(i))
		_check(lib.preset(i).is_empty()==(i!=index),"Fabricated outfit "+str(i))
	_check(room.panel._preset.get_item_text(target).contains("按需"),"Missing on-demand label")
	var ticket := room._ticket
	room.panel._pose(1)
	room.panel._view.rotate_model(17.)
	var yaw := room.panel._view._yaw
	room.panel._preset.item_selected.emit(target)
	_check(room._pid>0 and room._ticket!=ticket and room._waiting!=null,"Expected on-demand worker")
	_check(room.actor==initial and room.panel._fit.state==draft,"Loading changed trial outfit")
	ticket = room._ticket
	room._request_outfit(index)
	_check(room._ticket==ticket,"Started a second conversion")
	await _shot("waiting")
	await _settle(room)
	var missing := Room._option("--expect-missing")
	if not missing.is_empty():
		_check(room._waiting!=null and room._status.text.contains(missing),"Wrong missing MOD "+room._status.text)
		_check(room.actor==initial and room.panel._fit.state==draft,"Failed request changed the preview")
		await _shot("missing")
		room._dismiss_outfit()
		_check(room.panel._preset.selected==index and room.panel.process_mode!=Node.PROCESS_MODE_DISABLED,"Cannot resume preview")
		room.panel._toggle(6)
		_check(int(room.panel._fit.state.hidden)==(int(draft.hidden)^64),"Blocked controls after failure")
		_finish()
		return
	if not _check(room._waiting==null and room.actor!=initial,"Failed extension "+room._status.text):
		_finish()
		return
	_check(room.actor.extends_outfits(initial),"Changed prior body, card or parts")
	_check(room.panel._fit.state.preset==target and room.panel._preset.selected==target,"Wrong target")
	_check(room.panel._view._mode==1 and is_equal_approx(room.panel._view._yaw,yaw),"Lost pose or camera")
	_check(room.actor.slots.current==draft,"Replaced initial outfit")
	_check(room.actor.slots.data.presets.size()==total,"Lost pending options")
	var saved := room.panel._fit.state.duplicate(true)
	var key := Bindings.create_key(true)
	_check(Bindings.assign(key,room.actor,saved,"QA",room.source_descriptor()),"Cannot save NPC")
	Bindings.reload()
	var npc := Bindings.restore(key)
	if _check(npc!=null,"Cannot restore bound NPC"):
		_check(npc.source==room.source_descriptor() and npc.slots.current==saved,"Lost NPC source or outfit")
		var model := npc.instantiate(true)
		if _check(model!=null,"Cannot instantiate bound NPC"):
			model.free()
		_check(Bindings.erase(key),"Cannot unbind NPC")
	room.panel._save()
	room.panel._restore_draft()
	_check(room.panel._fit.state==draft,"Cannot restore original draft")
	room.panel._recall_draft()
	_check(room.panel._fit.state.items==saved.items,"Lost outfit bookmark")
	for i in [index,target,index]:
		room.panel._choose_preset(i)
		_check(room.panel._fit.state.preset==i and room._pid<=0 and room._ticket==ticket,"Repeat switch created a worker")
	room.queue_free()
	await process_frame
	await _quick(initial,target)
	_finish()
