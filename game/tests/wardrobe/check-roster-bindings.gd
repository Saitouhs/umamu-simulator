## Mount three different local cards on each real role and check the resulting
## runner rigs, gameplay identities, individual appearance and original stats.
extends "res://game/tests/wardrobe/check-bindings.gd"

const Profile := preload("res://game/race/race-profile.gd")
const Instance := preload("res://game/runner/runner.tscn")


func _spawn_role(path: String, who := "", rival := "") -> Runner:
	var runner := Instance.instantiate() as Runner
	runner.character_path = path
	runner.computer_controlled = not who.is_empty() or not rival.is_empty()
	runner.kk_resident_id = who
	runner.kk_rival_key = rival
	runner.movement_locked = true
	root.add_child(runner)
	runner.set_physics_process(false)
	return runner


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or evidence.is_empty() or FileAccess.file_exists(Bindings._filename()):
		push_error("Use a new isolated test profile")
		quit(1)
		return
	var actors: Array[Bindings.Actor] = []
	for i in 3:
		var actor := Bindings.Actor.new()
		if not actor.open_package(Room._option("--package"+str(i))) or actor.slots.data.card.sha256 in expected:
			push_error("Provide three distinct converted KK packages")
			quit(1)
			return
		actors.append(actor)
		expected.append(actor.slots.data.card.sha256)
	var population := Population.new()
	var roles := Roster.bindable()
	var total := 0
	var ids := {}
	for slug: String in Profile.CARDS:
		var path := Roster.MODEL_FOLDER.path_join(slug+".glb")
		var id := population._identity(path)
		ids[id] = true
		var keys := [path, Bindings.NPC+id, Bindings.rival(path)]
		_check(path in roles, "Role absent from picker "+slug)
		var label := Roster.display_name(path)
		for i in 3:
			_check(Bindings.assign(keys[i],actors[i],actors[i].slots.current,label),"Cannot bind "+keys[i])
		Bindings.reload()
		_check(path in Roster.paths() and path in Roster.race_paths(),"Unlisted "+slug)
		var runners := [_spawn_role(path),_spawn_role(path,id),_spawn_role(path,"",keys[2])]
		for i in 3:
			var runner: Runner = runners[i]
			_check(_hash(runner)==expected[i] and runner.kk_binding==keys[i],"Wrong card for "+keys[i])
			_check(runner.roster_path()==path and runner.motion!=null and not runner.model_proxy.visible,"Unbound model "+keys[i])
			var profile := Profile.new(runner.roster_path(),label)
			var actual := [profile.speed,profile.stamina,profile.power,profile.guts,profile.wit,profile.styles,profile.surfaces,profile.sprint]
			_check(Roster.display_name(path)==label,"Role changed "+keys[i])
			# Profile fields are floats and the source table stores integer ratings.
			for field in actual.size():
				_check(actual[field]==Profile.CARDS[slug][field],"Changed stat %d for %s" % [field,keys[i]])
			runner.queue_free()
		await process_frame
		for key: String in keys:
			_check(Bindings.erase(key),"Cannot clear "+key)
		total += 1
		if failed:
			break
	population.free()
	await process_frame
	_check(total==Profile.CARDS.size() and Bindings.snapshot().is_empty(),"Incomplete roster")
	print("KK_ROSTER_RESULT ",JSON.stringify({"checks":checks,"failed":failed,"profiles":total,"npc_ids":ids.size(),"models":total*3}))
	quit(1 if failed else 0)
