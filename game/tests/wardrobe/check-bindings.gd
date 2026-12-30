## Exercise real menu signals, runner replacement and campus streaming.
## Supply three clothed local cards or prebuilt packages, never project fixtures.
extends "res://game/tests/wardrobe/check-wardrobe-runner.gd"

const Bindings := preload("res://game/wardrobe/bindings.gd")
const Picker := preload("res://game/wardrobe/cast-menu.gd")
const Population := preload("res://game/campus/campus-residents.gd")
const Roster := preload("res://game/ui/character-roster.gd")
var pop: Population
var menu: Picker
var root_path := Room._option("--kk-root")
var evidence := OS.get_environment("KK_EVIDENCE")
var live := "--live-convert" in OS.get_cmdline_user_args()
var expected: Array[String] = []
var character := ""
var guest := ""
var override_key := ""


func _ticks(count: int) -> void:
	for i in count:
		await physics_frame


func _manager() -> Picker:
	return player.get_node_or_null("LocalCast/CardBindings") as Picker


func _hash(who: Runner) -> String:
	if not is_instance_valid(who) or not who._kk_actor:
		return ""
	return who._kk_actor.slots.data.card.sha256


func _find(path: String) -> Population.Resident:
	for resident in pop.residents:
		if resident.path == path:
			return resident
	return null


func _pick(index: int, alter := false, cancel := false) -> bool:
	var current := Bindings.lookup(menu._chosen)
	var before := _hash(player)
	menu._pick.pressed.emit()
	await process_frame
	var room := _room()
	if not room or menu.visible or not paused:
		push_error("Assignment picker did not take focus")
		return false
	if room.panel:
		room.panel.choose_source.emit()
		await process_frame
	if live:
		var limit := Room._option("--kk-timeout")
		if not limit.is_empty() and (not limit.is_valid_int() or limit.to_int() <= 0):
			push_error("--kk-timeout must be positive seconds")
			return false
		var seconds := 900 if limit.is_empty() else limit.to_int()
		_check(room._has_tool(),"Cannot find portable converter")
		room._picker.dir_selected.emit(root_path)
		room._card_dialog.file_selected.emit(Room._option("--card"+str(index)))
		room._start.pressed.emit()
		var until := Time.get_ticks_msec()+seconds*1000
		while room._pid>0 and Time.get_ticks_msec()<until:
			await process_frame
		if room._pid>0:
			push_error("Conversion timed out after %d s / %s" % [seconds,room._status.text])
			return false
	else:
		room._open_package(Room._option("--package"+str(index)))
	if not room.panel:
		push_error("Cannot preview card " + str(index) + " / " + room._status.text)
		return false
	_check(_hash(player)==before and Bindings.lookup(menu._chosen)==current,"Preview leaked")
	if alter:
		room.panel._toggle(6)
	if not cancel:
		var panel := room.panel
		var prior: Dictionary = panel._fit.state.duplicate(true)
		panel._source_button.pressed.emit()
		await process_frame
		var report := panel._report.get_parsed_text()
		_check(report.contains("已加载的 MOD  ·  %d 个" % panel.actor.packages.size()),"MOD count")
		if panel.actor.packages.is_empty():
			_check(report.contains("没有使用外部 zipmod"),"Base resources not described")
		for guid: String in panel.actor.packages:
			var pack: Dictionary = panel.actor.packages[guid]
			var label := str(pack.get("label",guid))
			var version := str(pack.version).strip_edges()
			var entry := label + "    " + ("未标注版本" if version.is_empty() else version) + "\n"
			if label!=guid:
				entry += guid + "\n"
			_check(report.contains(entry),"Missing MOD / version for " + guid)
		await _shot("sources-"+str(index))
		_key(KEY_ESCAPE)
		await process_frame
		_check(_room()==room and panel._outfits.visible and not panel._sources.visible and panel._fit.state==prior,"Resource view changed preview")
	if index == 0 and not cancel:
		await _shot("card-preview")
	if cancel:
		room.panel._cancel.pressed.emit()
	else:
		room.panel._apply.pressed.emit()
	await process_frame
	await process_frame
	if not menu.visible or not paused or _room():
		push_error("Assignment picker did not return / "+menu._status.text)
		return false
	var after := Bindings.lookup(menu._chosen)
	if cancel:
		_check(after==current and _hash(player)==before,"Cancellation changed assignment")
		return true
	_check(after.get("sha")==expected[index],"Saved the wrong card")
	if live:
		_check(FileAccess.get_sha256(after.source.card)==expected[index],"Missing source card link")
	return not after.is_empty()


func _verify_live() -> bool:
	var custom := _find(character)
	var extra := _find(guest)
	if not custom or not extra or not custom.actor or not extra.actor:
		push_error("Campus did not instantiate assigned residents")
		for item in pop.residents:
			print("RESIDENT ",item.path," at ",item.location," player ",player.position," unavailable=",item.unavailable)
		return false
	_check(_hash(player)==expected[0] and player.roster_path().is_empty(),"Wrong default player")
	_check(_hash(custom.actor)==expected[2] and custom.actor.kk_binding==override_key,"NPC override")
	_check(_hash(extra.actor)==expected[0] and extra.actor.kk_binding==guest,"Unexpected guest")
	_check(extra.actor._kk_actor!=player._kk_actor and extra.actor.motion.rig!=player.motion.rig,"Shared live rig")
	_check((int(extra.actor._kk_actor.slots.current.hidden) ^ int(player._kk_actor.slots.current.hidden))==64,"Shared clothing state")
	_check(guest not in Roster.paths() and character in Roster.paths(),"NPC in playable list")
	var original_pos := extra.actor.position
	extra.idle_left = 0.0
	await _ticks(46)
	_check(is_instance_valid(extra.actor) and original_pos.distance_to(extra.actor.position)>0.02,"Bound NPC did not walk")
	var save := player.position
	player._recover_at(save+Vector3(0.0,0.0,90.0))
	await _ticks(4)
	_check(not custom.actor and not extra.actor,"Out of range actors were retained")
	player._recover_at(save)
	await _ticks(10)
	_check(_hash(custom.actor)==expected[2] and _hash(extra.actor)==expected[0],"Streaming lost NPC assignments")
	return true


func _group_view() -> bool:
	if DisplayServer.get_name()=="headless" or "--screenshots" not in OS.get_cmdline_user_args():
		return true
	# First prove independent use of one card, then bind a third look through
	# the real menu. This staging and camera exist in the capture test only.
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	menu._refresh(guest)
	if not await _pick(1):
		return false
	menu._mode.select(4)
	menu._refresh(guest)
	await _shot("bound-only")
	_check(DirAccess.copy_absolute(Bindings._filename(),evidence.path_join("gallery-cast.json"))==OK,"Sample profile")
	menu._close()
	await _ticks(3)
	var custom := _find(character)
	var extra := _find(guest)
	if not custom or not extra or not custom.actor or not extra.actor or _hash(extra.actor)!=expected[1]:
		return false
	var viewport := player.get_viewport()
	var previous := viewport.get_camera_3d()
	var subjects: Array[Runner] = [extra.actor,player,custom.actor]
	var positions: Array[Vector3] = []
	var angles: Array[Vector3] = []
	var origin := player.global_position
	paused = true
	var camera := Camera3D.new()
	player.get_parent().add_child(camera)
	camera.global_position = origin+Vector3(0.,1.12,3.42)
	camera.look_at(origin+Vector3.UP*.91)
	camera.fov = 36.5
	camera.make_current()
	var labels: Array[Label3D] = []
	for i in subjects.size():
		var actor := subjects[i]
		positions.append(actor.global_position)
		angles.append(actor.facing.rotation)
		for label: Label3D in actor.find_children("*","Label3D",true,false):
			if label.visible:
				label.hide()
				labels.append(label)
		actor.global_position = origin+Vector3((i-1)*1.05,0.,0.)
		actor.facing.rotation = Vector3(0.,(1-i)*.16,0.)
		actor.reset_physics_interpolation()
	await process_frame
	await _shot("group")
	for i in subjects.size():
		subjects[i].global_position = positions[i]
		subjects[i].facing.rotation = angles[i]
		subjects[i].reset_physics_interpolation()
	for label in labels:
		label.show()
	if previous:
		previous.make_current()
	camera.queue_free()
	paused = false
	await _ticks(3)
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	menu._refresh(guest)
	if not await _pick(0,true):
		return false
	menu._close()
	await _ticks(3)
	_check(_hash(extra.actor)==expected[0],"Could not restore guest after capture")
	return true


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or evidence.is_empty():
		quit(1)
		return
	for index in 3:
		var sha := FileAccess.get_sha256(Room._option("--card"+str(index)))
		if sha.is_empty() or sha in expected:
			push_error("Need three distinct original KK cards")
			quit(1)
			return
		expected.append(sha)
	var path := Room._option("--card0")
	_check(Room.thumbnail(path,expected[0])!=null,"Missing card thumbnail")
	_check(Room.thumbnail(path,expected[1])==null,"Displayed an unrelated thumbnail")
	var resume := "--resume-test" in OS.get_cmdline_user_args()
	Bindings.reload()
	if not resume and FileAccess.file_exists(Bindings._filename()):
		push_error("Use a fresh KK_EVIDENCE directory")
		quit(1)
		return
	seed(1809)
	var campus := Campus.instantiate()
	player = campus.get_node("Player") as Runner
	player.character_path = ""
	pop = campus.get_node("Residents")
	pop._random.seed = 1809
	root.add_child(campus)
	await _ticks(20)
	if resume:
		character = Bindings.keys(Bindings.PREFIX)[0]
		guest = Bindings.keys(Bindings.RESIDENT)[0]
		override_key = Bindings.NPC+pop._identity(character)
		if not await _verify_live():
			quit(1)
			return
	else:
		_key(KEY_K,true)
		await process_frame
		menu = _manager()
		if not menu or not paused or menu._chosen!=Bindings.PROXY or not await _pick(0):
			push_error("Cannot assign default player / menu=%s target=%s paused=%s locked=%s active=%s" % [menu,menu._chosen if menu else null,paused,player.movement_locked,player.active_character_path])
			quit(1)
			return
		_check(_hash(player)==expected[0],"Live player did not change")
		menu._new(false)
		character = menu._chosen
		menu._name.text = "测试角色"
		if not await _pick(1):
			quit(1)
			return
		menu._new(true)
		guest = menu._chosen
		menu._name.text = "校园访客"
		if not await _pick(0,true):
			quit(1)
			return
		override_key = Bindings.NPC+pop._identity(character)
		menu._refresh(override_key)
		_check(menu._chosen==override_key and menu._play.disabled,"No independent NPC target")
		if not await _pick(2) or not await _pick(1,false,true):
			quit(1)
			return
		await _shot("bindings")
		menu._close()
		await process_frame
		await _ticks(12)
		Bindings.reload()
		if not await _verify_live():
			quit(1)
			return
	await _shot("campus")
	if not resume and not await _group_view():
		push_error("Failed to stage the three assigned looks")
		quit(1)
		return
	var selector := campus.get_node("Controls/CharacterMenu")
	_key(KEY_TAB)
	await process_frame
	_check(selector.visible,"Tab selector did not open")
	if "--screenshots" in OS.get_cmdline_user_args() and DisplayServer.get_name()!="headless":
		var portraits := root.get_node("CharacterPortraits")
		var until := Time.get_ticks_msec()+20000
		while portraits._building and Time.get_ticks_msec()<until:
			await process_frame
		_check(not portraits._building,"Portrait generation timed out")
		await _shot("tab-list")
	var found := -1
	for index in selector._choices.item_count:
		if selector._choices.get_item_metadata(index)==character:
			found = index
	_check(found>=0,"Playable assignment missing from Tab selector")
	if found>=0:
		selector._choices.item_activated.emit(found)
	await _ticks(6)
	_check(_hash(player)==expected[1] and player.roster_path()==character,"Cannot control bound player")
	_check(_find(character).actor==null and _find(guest).actor!=null,"Population duplicated current player")
	_key(KEY_J,true)
	await process_frame
	if not _room() or not _room().panel:
		push_error("Cannot edit existing assignment temporarily")
		quit(1)
		return
	_room().panel._cancel.pressed.emit()
	await process_frame
	_key(KEY_TAB)
	await process_frame
	var manage := selector.find_child("CardBindings",true,false) as Button
	if not manage:
		push_error("Missing local card button")
		quit(1)
		return
	manage.pressed.emit()
	await process_frame
	menu = _manager()
	_check(menu and menu._chosen==character,"No active selection when opening from Tab")
	if resume:
		menu._refresh(override_key)
		menu._remove()
		menu._remove()
		_check(Bindings.lookup(override_key).is_empty() and Bindings.lookup(character).sha==expected[1],"Clearing NPC erased player")
	menu._refresh(Bindings.PROXY)
	menu._switch()
	await process_frame
	await _ticks(12)
	_check(_hash(player)==expected[0],"Switch via manager failed")
	_check(_hash(_find(character).actor)==expected[1 if resume else 2],"NPC assignment after player switch")
	if resume:
		_key(KEY_K,true)
		await process_frame
		menu = _manager()
		for key in [guest,character,Bindings.PROXY]:
			menu._refresh(key)
			menu._remove()
			menu._remove()
			_check(Bindings.lookup(key).is_empty(),"Failed to remove "+key)
		menu._close()
		await _ticks(3)
		_check(not player._kk_actor and player.model_proxy.visible and not _find(guest) and not _find(character),"Did not restore original cast")
	_check(not paused,"Left the game paused")
	print("KK_BINDINGS_RESULT ", JSON.stringify({"checks":checks,"live":live,"resume":resume,"failed":failed}))
	campus.queue_free()
	await process_frame
	await process_frame
	quit(1 if failed else 0)
