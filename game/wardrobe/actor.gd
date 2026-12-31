## Validate the selected card and its own package before replacing a preview. The preview and the player use separate rigs.
extends RefCounted

const Library := preload("res://game/wardrobe/slots/library.gd")
const Fitting := preload("res://game/wardrobe/slots/fitting.gd")
const Paint := preload("res://game/wardrobe/paint.gd")
const MOUNT := "cf_s_head"

var folder: String
var body_path: String
var slots := Library.new()
var _card_head := ""
var _head_asset := ""
var packages: Dictionary = {}
# Captured from the file picker or the local binding, never from the imported package.
var source: Dictionary = {}


func open_package(path: String, result: Dictionary = {}) -> bool:
	folder = path.simplify_path()
	var receipt_path := folder.path_join("receipt.json")
	if result.has("receipt") and (str(result.receipt).length()!=64 or FileAccess.get_sha256(receipt_path)!=result.receipt):
		return false
	var receipt := Library._read(receipt_path)
	var assets: Dictionary = receipt.get("assets", {})
	if receipt.get("schema") != 1 or not assets.has("head") or not assets.has("revision"):
		return false
	var expected := {"revision": assets.revision, "head": assets.head.get("sha256"),
			"card": receipt.get("info", {}).get("card_sha256")}
	if not expected.card is String or expected.card.length() != 64 or not expected.card.is_valid_hex_number(false):
		return false
	for k: String in expected:
		if not result.is_empty() and expected[k] != result.get(k):
			return false
	if not slots.load_catalog(folder.path_join("slots")) or not _accept_card(expected, receipt.get("info", {})):
		return false
	if int(slots.data.card.get("portable",0)) >= 4 and not _verify_inventory(receipt):
		return false
	var sources: Variant = receipt.info.get("mods",{})
	if not sources is Dictionary or int(slots.data.card.get("mods",sources.size()))!=sources.size():
		return false
	for guid: String in sources:
		if not sources[guid] is Dictionary:
			return false
	packages = sources
	body_path = slots.folder.path_join(slots.data.body.file)
	return true


func extends_outfits(previous: RefCounted) -> bool:
	var current := slots.data
	var prior: Dictionary = previous.slots.data
	if current.card.get("portable")!=5 or prior.card.get("portable")!=5 or current.presets.size()!=prior.presets.size():
		return false
	for name: String in ["sha256","head_sha256","body_sha256","body_guid","selected","sliders"]:
		if current.card.get(name)!=prior.card.get(name):
			return false
	for field: String in ["items","accessories"]:
		for key: String in prior[field]:
			if current[field].get(key,{}).get("sha256")!=prior[field][key].sha256:
				return false
	for i in range(1,prior.presets.size()):
		if current.presets[i].get("block")!=prior.presets[i].get("block"):
			return false
		if not prior.presets[i].get("deferred",false) and current.presets[i]!=prior.presets[i]:
			return false
	return true


func _verify_inventory(receipt: Dictionary) -> bool:
	var files: Variant = receipt.get("files")
	var assets: Dictionary = receipt.assets
	if not files is Dictionary or files.size() < 5 or files.size() > 4096:
		return false
	if assets.get("body") != slots.data.body or int(assets.get("bones",0)) != int(slots.data.bones):
		return false
	if int(assets.get("items",-1)) != slots.data.items.size() or int(assets.get("accessories",0)) != slots.data.accessories.size():
		return false
	var prefix := "slots/" + str(assets.revision) + "/"
	for file: String in [_head_asset,"head.json","slots/active.json",prefix+"catalog.json",prefix+"body.glb"]:
		if not files.has(file):
			return false
	for key: String in files:
		if not (key in [_head_asset,"head.json","slots/active.json"] or (key.begins_with(prefix) and key==prefix+key.get_file())):
			return false
		if not key.get_file().is_valid_filename() or not files[key] is String or files[key].length()!=64:
			return false
		# Both were already hashed during this same open, against their
		# catalogue entries. Match the receipt to those exact digests.
		if key==_head_asset:
			if files[key]!=slots.data.card.head_sha256:
				return false
			continue
		if key==prefix+str(slots.data.body.file):
			if files[key]!=slots.data.body.sha256:
				return false
			continue
		var path := folder.path_join(key)
		if not FileAccess.file_exists(path) or FileAccess.get_sha256(path)!=files[key]:
			return false
	for section: Dictionary in [slots.data.items,slots.data.accessories]:
		for key: String in section:
			var part: Dictionary = section[key]
			if files.get(prefix+str(part.file)) != part.get("sha256"):
				return false
			for layer in ["body_mask","inner_mask"]:
				if part.has(layer) and files.get(prefix+str(part[layer].file)) != part[layer].get("sha256"):
					return false
	return true


# A card preserves the original reference. A validated Sideloader migration may
# point its resource at a different package on this machine.
static func _head_provider(info: Dictionary) -> String:
	var refs: Variant = info.get("references",{})
	if not refs is Dictionary:
		return ""
	var provider := "stock"
	if refs.has("face"):
		var face: Variant = refs.face
		if not face is Dictionary or not face.get("guid") is String or face.guid.is_empty():
			return ""
		var resolved: Variant = face.get("migration",face)
		if not resolved is Dictionary or not resolved.get("guid") is String:
			return ""
		provider = resolved.guid
	else:
		# Old cards can omit a stable head's GUID. Accept only the single
		# category-100 lookup recorded by the local converter for this card.
		var recovered: Variant = info.get("inferred",{})
		if not recovered is Dictionary:
			return ""
		for key: String in recovered:
			if key.begins_with("100/"):
				if provider!="stock" or not key.substr(4).is_valid_int() or not recovered[key] is String:
					return ""
				provider = recovered[key]
	return provider if info.get("head_guid",provider)==provider else ""


func _accept_card(result: Dictionary, info: Dictionary) -> bool:
	if not slots or not slots.data.get("card") is Dictionary:
		return false
	var meta: Dictionary = slots.data.card
	var actor_id := str(slots.data.actor)
	var portable: bool = Library.is_portable(meta)
	var count := 7
	if portable:
		count = info.get("coordinates",[]).size()
		if count < 1 or count > 32 or slots.data.presets.size() != count + 1:
			return false
		if info.get("actor") != actor_id or info.get("body_guid") != meta.get("body_guid"):
			return false
		if info.get("body_sha256") != meta.get("body_sha256") or info.get("sliders") != meta.get("sliders"):
			return false
		var face_id := _head_provider(info)
		if face_id.is_empty() or face_id!=meta.get("head_guid") or info.get("selected") != meta.get("selected"):
			return false
		if int(meta.get("portable",0)) >= 4:
			for field: String in ["head","body"]:
				var guid := face_id if field=="head" else str(info.get("references",{}).get("body",{}).get("guid",""))
				var version: Variant = "base" if guid=="stock" else info.get("mods",{}).get(guid,{}).get("version")
				if version == null or version != meta.get(field+"_version"):
					return false
			if meta.get("sex")!=info.get("sex") or meta.get("label")!=info.get("label"):
				return false
	var body: Dictionary = slots.data.body
	if int(body.get("vertices",0)) < 1 or int(body.get("referenced",0)) < 1 or int(body.get("triangles",0)) < 1:
		return false
	if int(body.referenced)>int(body.vertices) or not int(slots.data.get("bones",0)) in range(1,4097):
		return false
	_head_asset = "heads/" + actor_id + ".glb"
	var head := folder.path_join(_head_asset)
	if slots.folder.get_file()!=result.get("revision") or meta.get("sha256")!=result.get("card") \
			or meta.get("sliders",[]).size()!=44 or not Library._embedded(head) \
			or meta.get("head_sha256")!=result.get("head") or FileAccess.get_sha256(head)!=meta.get("head_sha256"):
		return false
	for slider: Variant in meta.sliders:
		if not (slider is int or slider is float) or not is_finite(slider) or slider < -3. or slider > 4.:
			return false
	var seen := {}
	var partial: bool = meta.get("portable")==5
	var loaded: Variant = info.get("loaded",[])
	var checked := {}
	if partial:
		if not loaded is Array or loaded.is_empty() or loaded[0]!=meta.get("selected"):
			return false
		for coordinate_id: Variant in loaded:
			if not (coordinate_id is float or coordinate_id is int) or coordinate_id!=int(coordinate_id):
				return false
			var number := int(coordinate_id)
			if number < 0 or number >= count or checked.has(number):
				return false
			checked[number] = true
	for i in slots.data.presets.size():
		var row: Dictionary = slots.data.presets[i]
		if not row.has("coordinate"):
			continue
		var index := int(row.coordinate)
		if index<0 or index>=count or seen.has(index) or row.get("ids",[]).size()!=9:
			return false
		if portable:
			var coordinate: Dictionary = info.coordinates[index]
			if coordinate.get("ids")!=row.ids or coordinate.get("sha256")!=row.get("block") or coordinate.get("index")!=index:
				return false
		seen[index] = i
		if partial:
			var deferred: bool = row.get("deferred",false)
			if index!=i-1 or deferred==checked.has(index):
				return false
			if deferred:
				continue
		var visible := int(slots.resolve(slots.preset(i)).visible)
		if visible!=int(row.get("native_visible",-1)):
			return false
		for j in 9:
			if visible & (1<<j):
				var part: Dictionary = slots.data.items[row.items[j]]
				if int(part.native)!=int(row.ids[j]) or not index in part.get("from_card",[]):
					return false
	if seen.size()!=count or not seen.has(int(meta.selected)):
		return false
	var first := slots.preset(seen[int(meta.selected)])
	slots.current = first
	_card_head = meta.head_sha256
	return true


func instantiate(world := false) -> Node3D:
	if body_path.is_empty():
		return null
	var document := GLTFDocument.new()
	var state := GLTFState.new()
	state.handle_binary_image = GLTFState.HANDLE_BINARY_IMAGE_MODE_EMBED_AS_UNCOMPRESSED
	if document.append_from_file(body_path, state) != OK:
		return null
	var model := document.generate_scene(state) as Node3D
	if not model:
		return null
	if not _bind(model):
		model.free()
		return null
	Paint.apply(model, world)
	return model


func _bind(model: Node3D) -> bool:
	var rigs := model.find_children("*", "Skeleton3D", true, false)
	if rigs.size() != 1:
		return false
	var rig := rigs[0] as Skeleton3D
	if rig.find_bone(MOUNT) < 0:
		return false
	var mount := BoneAttachment3D.new()
	mount.name = "KKHeadMount"
	rig.add_child(mount)
	mount.bone_name = MOUNT
	model.set_meta(&"kk_mount", model.get_path_to(mount))
	return Fitting.new().bind(slots, model, rig) and reload_head(model)


func reload_head(model: Node3D) -> bool:
	var path := folder.path_join("head.json")
	if not FileAccess.file_exists(path):
		return false
	var data: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return data is Dictionary and install(model, data)


static func _triple(value: Variant) -> bool:
	if not value is Array or value.size() != 3:
		return false
	for number: Variant in value:
		if not (number is int or number is float) or not is_finite(number):
			return false
	return true


func install(model: Node3D, spec: Dictionary) -> bool:
	if not model or not model.has_meta(&"kk_mount"):
		return false
	var mount := model.get_node_or_null(model.get_meta(&"kk_mount")) as BoneAttachment3D
	var asset := str(spec.get("asset", ""))
	var position: Variant = spec.get("offset_m", [0, 0, 0])
	var angles: Variant = spec.get("rotation_degrees", [0, 0, 0])
	var size: Variant = spec.get("scale", 1.)
	if not mount or asset != "heads/" + asset.get_file() or not asset.get_file().is_valid_filename() \
			or not asset.ends_with(".glb") or not _triple(position) or not _triple(angles) \
			or not (size is int or size is float) or not is_finite(size) or size <= 0.:
		return false
	var path := folder.path_join(asset)
	if not _card_head.is_empty() and (asset!=_head_asset or FileAccess.get_sha256(path)!=_card_head):
		return false
	if not Library._embedded(path):
		return false
	var document := GLTFDocument.new()
	var state := GLTFState.new()
	state.handle_binary_image = GLTFState.HANDLE_BINARY_IMAGE_MODE_EMBED_AS_UNCOMPRESSED
	if document.append_from_file(path, state) != OK:
		return false
	var head := document.generate_scene(state) as Node3D
	if not head:
		return false
	if head.find_children("*", "MeshInstance3D", true, false).is_empty() \
			or not head.find_children("*", "Light3D", true, false).is_empty():
		head.free()
		return false
	var pivot := Node3D.new()
	pivot.name = "HeadSlot"
	pivot.position = Vector3(position[0], position[1], position[2])
	pivot.rotation_degrees = Vector3(angles[0], angles[1], angles[2])
	pivot.scale = Vector3.ONE * float(size)
	pivot.add_child(head)
	# Prepare the complete replacement before retiring the last good head.
	for previous in mount.get_children():
		mount.remove_child(previous)
		previous.free()
	mount.add_child(pivot)
	mount.set_meta(&"asset", asset)
	if model.has_meta(&"kk_world"):
		Paint.apply(model, model.get_meta(&"kk_world", false))
	return true
