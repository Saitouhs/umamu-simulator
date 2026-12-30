## Restore a real, imported GLB after removing an independent local assignment.
## Run in a new KK_EVIDENCE folder. No files in art/characters are edited.
extends "res://game/tests/wardrobe/check-bindings.gd"

const Session := preload("res://game/app/game-session.gd")
const Instance := preload("res://game/runner/runner.tscn")


func _run() -> void:
	var target := Room._option("--role")
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or evidence.is_empty() or FileAccess.file_exists(Bindings._filename()) \
			or target not in Roster.paths() or not ResourceLoader.exists(target,"PackedScene"):
		push_error("Supply a real imported --role=res://art/characters/…glb and use a new test folder")
		quit(1)
		return
	var source := FileAccess.get_sha256(target)
	_check(not source.is_empty(),"Missing original GLB")
	expected.append(FileAccess.get_sha256(Room._option("--card0")))
	Session.character_selected = true
	Session.character_path = target
	var campus := Campus.instantiate()
	player = campus.get_node("Player") as Runner
	pop = campus.get_node("Residents")
	root.add_child(campus)
	await _ticks(10)
	var label := Roster.display_name(target)
	_check(player.roster_path()==target and not player._kk_actor and player.motion!=null,"Original GLB did not load")
	_key(KEY_K,true)
	await process_frame
	menu = _manager()
	if not menu or menu._chosen!=target or not await _pick(0):
		quit(1)
		return
	_check(_hash(player)==expected[0] and player.kk_binding==target,"Cannot cover original GLB")
	_check(Roster.display_name(target)==label and player.roster_path()==target,"Changed original identity")
	var npc := Instance.instantiate() as Runner
	npc.character_path = target
	npc.computer_controlled = true
	npc.kk_resident_id = pop._identity(target)
	campus.add_child(npc)
	_check(_hash(npc)==expected[0] and npc.motion.rig!=player.motion.rig,"NPC did not inherit the installed role's card")
	npc.queue_free()
	menu._refresh(target)
	menu._remove()
	menu._remove()
	_check(player.motion!=null and not player._kk_actor and player.roster_path()==target,"Did not restore original rig")
	_check(not player.model_proxy.visible and player._character_model.scene_file_path==target,"Original scene missing")
	_check(Bindings.snapshot().is_empty() and target in Roster.paths(),"Original role removed")
	_check(FileAccess.get_sha256(target)==source,"Original GLB changed")
	menu._close()
	campus.queue_free()
	await process_frame
	await process_frame
	print("KK_INSTALLED_RESULT ",JSON.stringify({"role":target,"checks":checks,"failed":failed}))
	quit(1 if failed else 0)
