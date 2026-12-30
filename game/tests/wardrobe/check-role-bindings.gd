## Keep player, campus and race roles independent even without optional GLBs.
extends "res://game/tests/wardrobe/check-bindings.gd"

const Profile := preload("res://game/race/race-profile.gd")
const Lineup := preload("res://game/race/race-lineup.gd")
const Race := preload("res://game/race/running-race.gd")


func _apply_to(key: String, number: int) -> bool:
	menu._refresh(key)
	if menu._chosen!=key:
		push_error("Missing target "+key)
		return false
	return await _pick(number)


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or evidence.is_empty() or FileAccess.file_exists(Bindings._filename()):
		push_error("Use a new isolated test profile")
		quit(1)
		return
	for i in 3:
		expected.append(FileAccess.get_sha256(Room._option("--card"+str(i))))
		if expected[i].is_empty() or expected.find(expected[i])!=i:
			quit(1)
			return
	var campus := Campus.instantiate()
	player = campus.get_node("Player") as Runner
	player.character_path = ""
	pop = campus.get_node("Residents")
	root.add_child(campus)
	await _ticks(24)
	var race := campus.get_node("RunningRace") as Race
	var paths := Roster.bindable()
	for key: String in Profile.CARDS:
		var entry := Roster.MODEL_FOLDER.path_join(key+".glb")
		_check(entry in paths,"Lost built-in role "+key)
		if (entry==Runner.DEFAULT_CHARACTER or character.is_empty()) and pop._identity(entry)==key:
			character = entry
	var before := player.global_position
	var slug := pop._identity(character)
	override_key = Bindings.NPC+slug
	var rival_key := Bindings.rival(character)
	var guest_rival := Bindings.rival("",1)
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	if not menu or not await _apply_to(override_key,1):
		quit(1)
		return
	menu._close()
	await process_frame
	await _ticks(12)
	var npc := _find(character)
	if not npc or not npc.actor:
		push_error("No independent assigned resident")
		quit(1)
		return
	_check(_hash(npc.actor)==expected[1] and _hash(player).is_empty(),"NPC assignment changed player")
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	if not await _apply_to(character,0) or not await _apply_to(rival_key,2) or not await _apply_to(guest_rival,0):
		quit(1)
		return
	_check(_hash(npc.actor)==expected[1],"Inherited player binding destroyed explicit NPC binding")
	_check(character in Roster.paths() and character in Roster.race_paths(),"Role not available")
	menu._mode.select(4)
	menu._refresh(override_key)
	_check(menu._list.item_count==4,"Bound filter failed")
	await _shot("profile-roles")
	menu._refresh(character)
	menu._switch()
	await process_frame
	await _ticks(5)
	_check(_hash(player)==expected[0] and player.active_character_path==character and not npc.actor,"Controlling selected profile")
	_check(player.global_position.distance_to(before)<.2,"Actor replacement moved the player")
	race._start(false,Lineup.available(character).slice(0,Lineup.RIVALS))
	await _ticks(4)
	_check(race._entrants.size()==9 and race.player.race_pace.profile.speed==Profile.CARDS[slug][0],"Appearance changed runner statistics")
	_check(_hash(player)==expected[0],"Race removed player's model")
	_key(KEY_K,true)
	await process_frame
	_check(_manager()==null and not paused,"Assignment menu must not capture race input")
	race._leave(false)
	# A Ctrl+J preview uses a temporary model path. Race statistics, titles and
	# results must continue to use the selected role's real identity.
	var temp := Bindings.restore(override_key)
	_check(temp!=null and player._equip_kk(temp,temp.slots.current),"Cannot apply temporary appearance")
	_check(player.roster_path()==character and _hash(player)==expected[1],"Lost original role")
	race._start(false,Lineup.available(character).slice(0,Lineup.RIVALS))
	await _ticks(3)
	_check(race._player.title==Roster.display_name(character),"Temporary outfit replaced race title")
	_check(race.player.race_pace.profile.speed==Profile.CARDS[slug][0],"Temporary outfit replaced race stats")
	race._leave(false)
	_check(player.change_character("",true) and not player._kk_actor,"Default player should be unbound")
	var field: Array[Lineup.Rival] = [Lineup.Rival.new(character,Roster.display_name(character))]
	for i in range(1,Lineup.RIVALS):
		field.append(Lineup.Rival.new("","Academy runner %d"%i,i))
	race._start(false,field)
	await _ticks(6)
	var rival := race._entrants[1].runner
	var academy := race._entrants[2].runner
	_check(_hash(rival)==expected[2] and rival.active_character_path==character,"Named opponent selection")
	_check(rival.race_pace.profile.speed==Profile.CARDS[slug][0],"Opponent profile changed")
	_check(_hash(academy)==expected[0] and academy.active_character_path.is_empty(),"Academy rival skin")
	_check(not race._entrants[3].runner._kk_actor,"Other opponents should be untouched")
	race._leave(false)
	player._recover_at(before)
	await _ticks(16)
	_check(_hash(npc.actor)==expected[1],"Campus role lost on race exit")
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	for k in [guest_rival,rival_key,override_key]:
		menu._refresh(k)
		menu._remove()
		menu._remove()
	_check(_hash(npc.actor)==expected[0],"Cleared NPC did not inherit the playable outfit")
	menu._refresh(character)
	menu._switch()
	await process_frame
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	menu._refresh(character)
	menu._remove()
	menu._remove()
	menu._close()
	await _ticks(3)
	_check(Bindings.keys("").is_empty(),"A removed assignment survived")
	_check(player.model_proxy.visible or (player.active_character_path==character and not player._kk_actor),"Missing model after unbinding")
	print("KK_ROLE_RESULT ",JSON.stringify({"checks":checks,"failed":failed,"roles":Profile.CARDS.size(),"live":live}))
	campus.queue_free()
	await process_frame
	await process_frame
	quit(1 if failed else 0)
