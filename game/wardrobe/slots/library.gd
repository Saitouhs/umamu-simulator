## One local catalogue shared by the player and the fitting room.
## Imported garment scenes are temporary. Cache only the meshes and named skin.
extends RefCounted

const N := 9
var folder := ""
var data: Dictionary
var current: Dictionary
var _assets := {}
var _masks := {}
var _verified := {}


static func is_portable(card: Dictionary) -> bool:
	# Godot parses a JSON number as float. Array.has uses strict types.
	var version: Variant = card.get("portable", 0)
	return version == 2 or version == 3 or version == 4 or version == 5


static func _read(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var file := FileAccess.open(path,FileAccess.READ)
	if not file or file.get_length()>8*1024*1024:
		return {}
	var raw := file.get_as_text()
	file.close()
	# A Windows status file may be atomically replaced between polls.
	# Treat an interrupted read as unavailable. Invalid packages never load.
	var doc := JSON.new()
	if raw.is_empty() or doc.parse(raw)!=OK or not doc.data is Dictionary:
		return {}
	return doc.data


# Match cache.request_id for a normal --current import. A non-standard path,
# separate MOD root, or unknown runtime falls back to the worker's own offer.
static func request_id(root: String, card: String) -> String:
	return (root.to_lower()+"\n"+card.to_lower()+"\n\n0").sha256_text()


static func local_preview(tool: String, root: String, card: String) -> Dictionary:
	var request := request_id(root,card)
	var home := DirAccess.open(tool)
	if not home or home.is_link("Data"):
		return {}
	var data := tool.path_join("Data")
	var base := DirAccess.open(data)
	if not base or base.is_link("Index") or base.is_link("Packages"):
		return {}
	var index := DirAccess.open(data.path_join("Index"))
	var name := "preview-"+request+".json"
	if not index or not index.file_exists(name) or index.is_link(name):
		return {}
	var link := _read(index.get_current_dir().path_join(name))
	var id := str(link.get("id",""))
	var family := str(link.get("family",""))
	if link.get("request")!=request or id.length()!=16 or not id.is_valid_hex_number(false) \
			or family.length()!=64 or not family.is_valid_hex_number(false):
		return {}
	var snapshot := "snapshot-"+id+".json"
	var latest := "outfits-"+family+".json"
	if index.is_link(snapshot) or index.is_link(latest):
		return {}
	var record := _read(index.get_current_dir().path_join(snapshot))
	if record.get("family")!=family or record.get("receipt")!=link.get("receipt") \
			or _read(index.get_current_dir().path_join(latest)).get("id")!=id:
		return {}
	# Do not offer a package left by a different version of the converter.
	var scripts := DirAccess.open(tool.path_join("Runtime/Lib/portable"))
	if not scripts:
		return {}
	var code := {}
	for file in scripts.get_files():
		if file.ends_with(".py"):
			var text := FileAccess.get_file_as_string(scripts.get_current_dir().path_join(file))
			code[file] = text.replace("\r\n","\n").sha256_text()
	if code.is_empty() or JSON.stringify(code).sha256_text()!=link.get("code"):
		return {}
	var packages := DirAccess.open(data.path_join("Packages"))
	if not packages or packages.is_link(id):
		return {}
	var folder := packages.get_current_dir().path_join(id)
	var tree := DirAccess.open(folder)
	if not tree or tree.is_link("receipt.json"):
		return {}
	var receipt := _read(folder.path_join("receipt.json"))
	if not receipt.get("files") is Dictionary or receipt.get("key")!=record.get("key"):
		return {}
	# Actor.open_package validates the receipt digest and each listed file.
	# Also reject unexpected entries or redirected subdirectories up front.
	if not _local_tree(tree, "", receipt.files, str(link.get("revision",""))):
		return {}
	return link


static func _local_tree(dir: DirAccess, prefix: String, files: Dictionary, revision: String) -> bool:
	dir.include_hidden = true
	for file in dir.get_files():
		if dir.is_link(file) or (prefix+file!="receipt.json" and not files.has(prefix+file)):
			return false
	for child in dir.get_directories():
		var relative := prefix+child
		if dir.is_link(child) or relative not in ["heads","slots","slots/"+revision]:
			return false
		var sub := DirAccess.open(dir.get_current_dir().path_join(child))
		if not sub or not _local_tree(sub,relative+"/",files,revision):
			return false
	return true


func _verified_file(desc: Dictionary, suffix: String) -> String:
	var file := str(desc.get("file", ""))
	if not file.is_valid_filename() or file != file.get_file() or not file.ends_with(suffix):
		return ""
	var path := folder.path_join(file)
	if not desc.get("sha256") is String or desc.sha256.length()!=64:
		return ""
	if _verified.get(file, "") != desc.sha256:
		if not FileAccess.file_exists(path):
			return ""
		if FileAccess.get_sha256(path) != desc.sha256:
			return ""
		_verified[file] = desc.sha256
	return path


func load_catalog(root: String) -> bool:
	_verified.clear()
	var active := _read(root.path_join("active.json"))
	var id := str(active.get("revision",""))
	if active.get("schema") != 1 or id.length() != 16 or not id.is_valid_hex_number(false):
		return false
	folder = root.path_join(id)
	var catalog := folder.path_join("catalog.json")
	if not FileAccess.file_exists(catalog) or FileAccess.get_sha256(catalog).left(16) != id:
		return false
	data = _read(catalog)
	var label := str(data.get("actor",""))
	if data.get("schema") != 1 or not data.get("items") is Dictionary or data.items.size() > 512:
		return false
	if label.is_empty() or label.length()>96 or not label.is_valid_filename() or label.get_file()!=label:
		return false
	if not data.has("accessories"):
		data.accessories = {}
	if not data.accessories is Dictionary or data.accessories.size()>512:
		return false
	for key: String in data.accessories:
		var extra: Dictionary = data.accessories[key]
		if not key.is_valid_filename() or key in data.items or extra.get("file") != key+".glb" or not extra.get("meshes") is Array:
			return false
	if not data.get("presets") is Array or data.presets.size()>33:
		return false
	if not data.get("presets") is Array or data.presets.is_empty() or data.get("slots",[]).size() != N:
		return false
	if not data.get("body") is Dictionary or _verified_file(data.body, ".glb").is_empty():
		return false
	if not _embedded(folder.path_join(data.body.file)):
		return false
	for k: String in data.items:
		var item: Dictionary = data.items[k]
		if not item.get("options") is Array or not item.get("meshes") is Array or item.meshes.is_empty():
			return false
		if item.get("file") != k + ".glb" or not k.is_valid_filename() or "o_body_a" in item.meshes:
			return false
		for index in item.options.size():
			item.options[index] = int(item.options[index])
		if item.has("from_card"):
			if not item.from_card is Array:
				return false
			for index in item.from_card.size():
				var coordinate: int = int(item.from_card[index])
				if coordinate<0 or coordinate>=data.presets.size()-1 or coordinate!=item.from_card[index]:
					return false
				item.from_card[index] = coordinate
	for i in data.presets.size():
		var row: Variant = data.presets[i]
		if not row is Dictionary or not row.get("label") is String or not row.get("deferred",false) is bool:
			return false
		if row.get("deferred",false):
			if i == 0 or data.get("card",{}).get("portable")!=5 or row.get("coordinate")!=i-1:
				return false
			if row.has("items") or row.has("extras") or i-1==data.card.get("selected"):
				return false
			continue
		if not row.get("items") is Array or not row.get("extras",[]) is Array or not valid(preset(i)):
			return false
	current = preset(0)
	return true


func pending_coordinate(index: int) -> int:
	if index < 0 or index >= data.presets.size():
		return -1
	var row: Dictionary = data.presets[index]
	if row.get("deferred",false):
		return index-1
	if index==0 and row.has("pending_hair") and data.get("card",{}).get("portable")==5:
		var hair := int(row.pending_hair)
		if hair>=0 and hair+1<data.presets.size() and data.presets[hair+1].get("deferred",false):
			return hair
	return -1


func preset(index: int) -> Dictionary:
	if index<0 or index>=data.presets.size() or data.presets[index].get("deferred",false):
		return {}
	var row: Dictionary = data.presets[index]
	return {"items": row.items.duplicate(), "hidden": int(row.hidden), "shoe": int(row.shoe), "preset": index, "extras": row.get("extras",[]).duplicate(), "hide_hair":row.get("hide_hair",false)}


func choices(slot: int) -> Array[String]:
	var result: Array[String] = []
	for key: String in data.items:
		if slot in data.items[key].options:
			result.append(key)
	return result


func valid(state: Dictionary) -> bool:
	var index := int(state.get("preset",-1))
	if index < -1 or index>=data.presets.size() or (index>=0 and data.presets[index].get("deferred",false)):
		return false
	if not state.get("items") is Array or state.items.size() != N or not state.get("shoe") in [7, 8]:
		return false
	if not state.get("hidden") is int or state.hidden < 0 or state.hidden >= (1 << N):
		return false
	if not state.get("hide_hair",false) is bool:
		return false
	if not state.get("extras",[]) is Array or state.get("extras",[]).size()>256:
		return false
	for extra: Variant in state.get("extras",[]):
		if not extra is String or not data.accessories.has(extra):
			return false
	for i in N:
		if not state.items[i] is String:
			return false
		var k: String = state.items[i]
		if not data.items.has(k) or i not in data.items[k].options:
			return false
	return true


func title(state: Dictionary) -> String:
	var idx: int = int(state.get("preset", -1))
	return data.presets[idx].label if idx >= 0 and idx < data.presets.size() else "自选搭配"


func resolve(state: Dictionary) -> Dictionary:
	var visible := (511 & ~int(state.hidden)) & ~(1 << (15 - int(state.shoe)))
	var top: Dictionary = data.items[state.items[0]]
	var bot: Dictionary = data.items[state.items[1]]
	var inside: Dictionary = data.items[state.items[2]]
	var blocked := {}
	if visible & 1:
		if top.get("whole",false):
			blocked[1] = "连衣装"
		if top.get("no_inner",false):
			blocked[2] = "随上衣"
	if visible & 2 and not blocked.has(1) and bot.get("covers_shorts",false):
		blocked[3] = "随下装"
	if visible & 4 and not blocked.has(2) and inside.get("no_shorts",false):
		blocked[3] = "随内搭"
	for slot: int in blocked:
		visible &= ~(1 << slot)
	var hem := ""
	if visible & 2:
		hem = str(bot.fit)
	elif visible & 1:
		hem = str(top.fit)
	return {"visible":visible,"blocked":blocked,"fit":hem}


func reuse_loaded(previous: RefCounted) -> void:
	# The new receipt has already been validated. Share only unchanged
	# render resources on the identical skeleton, never selection state.
	for key: String in previous._assets:
		var part: Dictionary = data.items.get(key,data.accessories.get(key,{}))
		if part.get("sha256") == previous._verified.get(str(part.get("file","")),"missing"):
			_assets[key] = previous._assets[key]
			_verified[part.file] = part.sha256
	for item: Dictionary in data.items.values():
		for field: String in ["body_mask","inner_mask"]:
			if item.has(field):
				var mask_info: Dictionary = item[field]
				if previous._masks.has(mask_info.file) and previous._verified.get(mask_info.file)==mask_info.sha256:
					_masks[mask_info.file] = previous._masks[mask_info.file]
					_verified[mask_info.file] = mask_info.sha256


func mask(row: Dictionary, key: String) -> Texture2D:
	if not row.has(key):
		return null
	var desc: Dictionary = row[key]
	if not _masks.has(desc.file):
		var path := _verified_file(desc,".png")
		if path.is_empty():
			return null
		var image := Image.load_from_file(path)
		if not image or image.is_empty():
			return null
		_masks[desc.file] = ImageTexture.create_from_image(image)
	return _masks[desc.file]


func meshes(key: String, rig: Skeleton3D) -> Array:
	if _assets.has(key):
		return _assets[key]
	var row: Dictionary = data.items.get(key,data.accessories.get(key,{}))
	var path := _verified_file(row,".glb")
	if path.is_empty() or not _embedded(path):
		return []
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	state.handle_binary_image = GLTFState.HANDLE_BINARY_IMAGE_MODE_EMBED_AS_UNCOMPRESSED
	if doc.append_from_file(path,state) != OK:
		return []
	var temp := doc.generate_scene(state) as Node3D
	if not temp:
		return []
	var parts := _bind_parts(temp,rig,row)
	temp.free()
	if not parts.is_empty():
		_assets[key] = parts
	return parts


static func _embedded(path: String) -> bool:
	var file := FileAccess.open(path,FileAccess.READ)
	if not file or file.get_32() != 0x46546c67 or file.get_32() != 2 or file.get_32() != file.get_length():
		return false
	var length := file.get_32()
	if file.get_32() != 0x4e4f534a or length > file.get_length()-20:
		return false
	var doc: Variant = JSON.parse_string(file.get_buffer(length).get_string_from_utf8())
	if not doc is Dictionary or doc.has("animations") or doc.has("cameras") or doc.has("extensionsRequired"):
		return false
	for group in ["images","buffers"]:
		for element: Dictionary in doc.get(group,[]):
			if element.has("uri"):
				return false
	return true


static func _bind_parts(temp: Node3D, rig: Skeleton3D, row: Dictionary) -> Array:
	var sources := temp.find_children("*","Skeleton3D",true,false)
	if sources.size() != 1:
		return []
	var source := sources[0] as Skeleton3D
	var bindings := {}
	var parts := []
	for piece: MeshInstance3D in temp.find_children("*","MeshInstance3D",true,false):
		var original := piece.skin
		if not piece.mesh or not original or piece.name == &"o_body_a":
			return []
		if not bindings.has(original):
			var skin := Skin.new()
			for i in original.get_bind_count():
				var name := original.get_bind_name(i)
				if name == &"" and original.get_bind_bone(i) >= 0:
					name = source.get_bone_name(original.get_bind_bone(i))
				var joint := rig.find_bone(name)
				if joint < 0 or not rig.get_bone_global_rest(joint).is_equal_approx(source.get_bone_global_rest(source.find_bone(name))):
					return []
				skin.add_named_bind(name,original.get_bind_pose(i))
			bindings[original] = skin
		parts.append({"mesh":piece.mesh,"skin":bindings[original],"name":str(piece.name)})
	return parts if parts.size() == row.meshes.size() else []


# A single explicit, local bookmark. No changes to the game's general wardrobe
# preferences. Reject stale IDs after a library rollback before showing it.
func _bookmark() -> String:
	var key := "kk-wardrobe-look.json"
	if is_portable(data.get("card",{})):
		key = "kk-look-" + str(data.card.sha256).left(20) + ".json"
	if "--wardrobe-test" in OS.get_cmdline_user_args():
		var folder := OS.get_environment("KK_EVIDENCE")
		if folder.is_empty():
			return ""
		return folder.path_join("test-" + key)
	return "user://" + key


func save_look(value: Dictionary) -> bool:
	var path := _bookmark()
	if path.is_empty() or not valid(value):
		return false
	var file := FileAccess.open(path+".new",FileAccess.WRITE)
	if not file:
		return false
	file.store_string(JSON.stringify({"schema":1,"actor":data.actor,"items":value.items,"shoe":value.shoe,"hidden":value.hidden,"extras":value.get("extras",[]),"hide_hair":value.get("hide_hair",false)}))
	file.flush()
	var ok := file.get_error() == OK
	file.close()
	return ok and DirAccess.rename_absolute(path+".new",path) == OK


func saved_look() -> Dictionary:
	var path := _bookmark()
	var look := _read(path) if not path.is_empty() else {}
	if look.get("schema") != 1 or look.get("actor") != data.actor or (look.get("shoe") != 7 and look.get("shoe") != 8):
		return {}
	if not (look.get("hidden") is int or look.get("hidden") is float):
		return {}
	var state := {"items":look.get("items"),"shoe":int(look.shoe),"hidden":int(look.hidden),"preset":-1,"extras":look.get("extras",[]),"hide_hair":look.get("hide_hair",false)}
	return state if valid(state) else {}
