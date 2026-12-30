## Local assignments keep the game's roster path separate from the visible rig.
## Card names are presentation only. A slot ID survives renames and re-conversion.
extends RefCounted

const Actor := preload("res://game/wardrobe/actor.gd")
const PREFIX := "local://wardrobe/cast/"
const RESIDENT := "local://wardrobe/guest/"
const NPC := "npc:"
const RIVAL := "rival:"
const PROXY := "local://wardrobe/player"
const FILE := "user://kk-cast-v1.json"
const MAX_BINDINGS := 512

static var _path := ""
static var _rows: Dictionary = {}
static var _broken := false
static var _fingerprint := ""


static func _filename() -> String:
	if "--wardrobe-test" in OS.get_cmdline_user_args():
		var folder := OS.get_environment("KK_EVIDENCE")
		return "" if folder.is_empty() else folder.path_join("test-kk-cast.json")
	return ProjectSettings.globalize_path(FILE)


static func reload() -> void:
	_rows.clear()
	_broken = false
	_fingerprint = ""
	_path = _filename()
	if _path.is_empty() or not FileAccess.file_exists(_path):
		return
	var file := FileAccess.open(_path,FileAccess.READ)
	if not file or file.get_length() > 8*1024*1024:
		_broken = true
		return
	var raw := file.get_as_text()
	file.close()
	_fingerprint = raw.sha256_text()
	var parser := JSON.new()
	if parser.parse(raw)!=OK:
		_broken = true
		return
	var data: Variant = parser.data
	if not data is Dictionary or data.get("schema") != 1 or not data.get("rows") is Dictionary or data.rows.size() > MAX_BINDINGS:
		_broken = true
		return
	for key: String in data.rows:
		var row: Variant = data.rows[key]
		if not row is Dictionary or not row.get("package") is String or not row.get("look") is Dictionary \
				or not row.get("sha") is String or not row.get("label") is String \
				or not row.get("source",{}) is Dictionary or not row.get("card_name","") is String:
			_broken = true
			return
		var source: Dictionary = row.get("source",{})
		if key.is_empty() or row.sha.length()!=64 or not row.sha.is_valid_hex_number(false) \
				or not _local_folder(row.package) or not source.get("root","") is String \
				or not source.get("card","") is String:
			_broken = true
			return
	_rows = data.rows


static func _local_folder(path: String) -> bool:
	return path.is_absolute_path() and not path.replace("\\","/").begins_with("//") and "://" not in path


static func _read() -> Dictionary:
	if _path != _filename():
		reload()
	return _rows


static func error() -> String:
	_read()
	if _broken:
		return "本地角色绑定文件损坏，已保留原件。请检查 " + _path
	return ""


static func lookup(key: String) -> Dictionary:
	return _read().get(key,{}).duplicate(true)


static func keys(prefix: String) -> Array[String]:
	var result: Array[String] = []
	for k: String in _read():
		if k.begins_with(prefix):
			result.append(k)
	result.sort()
	return result


static func identity(path: String) -> String:
	return PROXY if path.is_empty() else path


static func target(path: String, npc_id := "") -> String:
	if not npc_id.is_empty() and _read().has(NPC+npc_id):
		return NPC+npc_id
	return identity(path)


static func local_path(path: String) -> bool:
	return path.begins_with(PREFIX) or path.begins_with(RESIDENT)


static func rival(path: String, academy_number := 0) -> String:
	return RIVAL + (path if not path.is_empty() else "@"+str(academy_number))


static func create_key(resident: bool) -> String:
	return (RESIDENT if resident else PREFIX) + Crypto.new().generate_random_bytes(10).hex_encode()


static func _write(key: String, row: Dictionary) -> bool:
	var next := _read().duplicate(true)
	if _broken or _path.is_empty() or key.is_empty():
		return false
	if row.is_empty():
		next.erase(key)
		if key.begins_with(PREFIX):
			next.erase(NPC + key.get_file())
			next.erase(rival(key))
	else:
		next[key] = row
	return _store(next)


static func snapshot() -> Dictionary:
	return _read().duplicate(true)


static func _store(next: Dictionary) -> bool:
	if next.size()>MAX_BINDINGS or _broken or _path.is_empty():
		return false
	# Refuse to overwrite a file changed by another running game session.
	var last := FileAccess.get_sha256(_path) if FileAccess.file_exists(_path) else ""
	if last!=_fingerprint:
		return false
	var payload := JSON.stringify({"schema":1,"rows":next},"\t")
	if payload.to_utf8_buffer().size()>8*1024*1024:
		return false
	var tmp := _path + "." + str(OS.get_process_id()) + ".new"
	var out := FileAccess.open(tmp,FileAccess.WRITE)
	if not out:
		return false
	out.store_string(payload)
	out.flush()
	var ok := out.get_error() == OK
	out.close()
	if not ok or DirAccess.rename_absolute(tmp,_path) != OK:
		return false
	_rows = next
	_fingerprint = payload.sha256_text()
	return true


static func assign(key: String, actor: Actor, state: Dictionary, title: String, source := {}) -> bool:
	if not actor or actor.body_path.is_empty() or not actor.slots.valid(state):
		return false
	var meta: Dictionary = actor.slots.data.card
	var label := title.strip_edges().left(48)
	if label.is_empty():
		label = str(meta.get("label",actor.slots.data.actor))
	return _write(key,{"label":label,"card_name":meta.get("label",actor.slots.data.actor),
			"package":actor.folder,"sha":meta.sha256,"look":state.duplicate(true),
			"source":{"root":str(source.get("root","")),"card":str(source.get("card",""))}})


static func erase(key: String) -> bool:
	return _write(key,{})


static func restore(key: String) -> Actor:
	var row := lookup(key)
	if row.is_empty():
		return null
	var package: String = row.package
	if not _local_folder(package):
		return null
	var actor := Actor.new()
	if not actor.open_package(package) or actor.slots.data.card.sha256!=row.sha:
		return null
	var state: Dictionary = row.look
	for field in ["shoe","preset","hidden"]:
		if not (state.get(field) is int or state.get(field) is float):
			return null
		if not is_finite(float(state[field])) or float(state[field])!=floorf(float(state[field])):
			return null
		state[field] = int(state[field])
	if state.preset < -1 or state.preset >= actor.slots.data.presets.size() or not actor.slots.valid(state):
		return null
	actor.slots.current = state
	actor.source = row.get("source",{}).duplicate(true)
	return actor


static func rollback(prior: Dictionary) -> bool:
	return _store(prior)
