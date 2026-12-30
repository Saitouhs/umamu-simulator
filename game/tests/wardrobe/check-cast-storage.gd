## Test stale edits, malformed profiles and identity checks in a new test folder.
extends "res://game/tests/wardrobe/check-bindings.gd"


func _replace_file(text: String) -> bool:
	var file := FileAccess.open(Bindings._filename(),FileAccess.WRITE)
	if not file:
		return false
	file.store_string(text)
	file.close()
	return true


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or evidence.is_empty() or FileAccess.file_exists(Bindings._filename()):
		push_error("Use a new isolated test profile")
		quit(1)
		return
	var actor := Bindings.Actor.new()
	if not actor.open_package(Room._option("--package0")):
		push_error("Need one converted KK card")
		quit(1)
		return
	var migrated := {"references":{"face":{"guid":"old","migration":{"guid":"replacement","id":12}}},"head_guid":"replacement"}
	_check(Bindings.Actor._head_provider(migrated)=="replacement","Rejected a migrated head")
	migrated.head_guid = "old"
	_check(Bindings.Actor._head_provider(migrated).is_empty(),"Migration provider mismatch")
	_check(Bindings.Actor._head_provider({})=="stock","Base head")
	var legacy := {"head_guid":"single","inferred":{"100/12":"single","101/90":"hair"}}
	_check(Bindings.Actor._head_provider(legacy)=="single","Legacy head")
	legacy.inferred.erase("100/12")
	_check(Bindings.Actor._head_provider(legacy).is_empty(),"Accepted undeclared provider")
	legacy.inferred.merge({"100/12":"single","100/13":"other"})
	_check(Bindings.Actor._head_provider(legacy).is_empty(),"Accepted ambiguous head")
	var key := Bindings.create_key(false)
	var state := actor.slots.current
	_check(Bindings.assign(key,actor,state,"One"),"Cannot save")
	var first := Bindings.snapshot()
	var stored := FileAccess.get_file_as_string(Bindings._filename())
	_check(Bindings.assign(key,actor,state,"Two"),"Cannot overwrite")
	_check(Bindings.rollback(first) and Bindings.lookup(key).label=="One","Rollback failed")
	var copy := Bindings.lookup(key)
	copy.look.hidden = -1
	_check(Bindings.restore(key)!=null,"Reading a slot changed stored data")
	var concurrent := stored + "\n"
	_check(_replace_file(concurrent),"Cannot simulate another session")
	_check(not Bindings.erase(key),"Overwrote another running game")
	_check(FileAccess.get_file_as_string(Bindings._filename())==concurrent,"Stale writer damaged data")
	Bindings.reload()
	_check(Bindings.restore(key)!=null,"Cannot reload external edits")
	for damaged: String in ["{", "[]", "{\"schema\":2,\"rows\":{}}", "{\"schema\":1,\"rows\":{\"key\":1}}"]:
		_check(_replace_file(damaged),"Cannot prepare malformed profile")
		Bindings.reload()
		_check(not Bindings.error().is_empty() and Bindings.keys("").is_empty(),"Malformed file accepted")
		_check(not Bindings.assign(key,actor,state,"Two") and FileAccess.get_file_as_string(Bindings._filename())==damaged,"Damaged file lost")
	for field: String in ["sha","hidden","items","preset","shoe","extras","package"]:
		var row: Dictionary = first[key].duplicate(true)
		match field:
			"sha": row.sha = "0".repeat(64)
			"hidden": row.look.hidden = 2.5
			"items": row.look.items = []
			"preset": row.look.preset = 999
			"shoe": row.look.shoe = "7"
			"extras": row.look.extras = ["unknown"]
			"package": row.package = "https://invalid.example/remote"
		_check(_replace_file(JSON.stringify({"schema":1,"rows":{key:row}})),"Cannot prepare invalid assignment")
		Bindings.reload()
		_check(Bindings.restore(key)==null,"Invalid binding accepted "+field)
	_check(_replace_file(stored),"Cannot restore test data")
	Bindings.reload()
	_check(Bindings.restore(key)!=null and Bindings.error().is_empty(),"Profile did not recover")
	var campus_key := Bindings.NPC+key.get_file()
	var race_key := Bindings.rival(key)
	_check(Bindings.assign(campus_key,actor,state,"Two") and Bindings.assign(race_key,actor,state,"Three"),"Overrides rejected")
	_check(Bindings.erase(key) and Bindings.keys("").is_empty(),"Orphaned overrides")
	Bindings.reload()
	_check(Bindings.keys("").is_empty(),"Removed bindings reappeared")
	print("KK_STORAGE_RESULT ",JSON.stringify({"checks":checks,"failed":failed}))
	quit(1 if failed else 0)
