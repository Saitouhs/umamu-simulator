## Validate the selected card and its own package before replacing a preview. The preview and the player use separate rigs.
extends RefCounted

const Library := preload("res://game/wardrobe/slots/library.gd")
const Fitting := preload("res://game/wardrobe/slots/fitting.gd")
const Paint := preload("res://game/wardrobe/paint.gd")
const VERSIONS := {
	"1003_09_h00": ["0.48.0","saitou.umapair.collection.1003.28bd5b95513e.native0_48_0"],
	"1019_09_h00": ["0.50.0","saitou.umapair.collection.1019.c82161760353.native0_50_0"],
}
const BODIES := {
	"saitou.v028neck.32_df4267729a.body": [9161,9071,15410],
	"saitou_uma_generic_neck_tongue_v028": [8431,8431,14208],
}
const MOUNT := "cf_s_head"
const CARD_SHA := "f7910edf73603b151c686ca04043ba46704bf615aab7f94e7922049424318da2"

var folder: String
var body_path: String
var slots := Library.new()
var _card_head := ""
var _head_asset := ""


func open_package(path: String, result: Dictionary = {}) -> bool:
	folder = path.simplify_path()
	var receipt := Library._read(folder.path_join("receipt.json"))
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
	body_path = slots.folder.path_join(slots.data.body.file)
	return true


func _accept_card(result: Dictionary, info: Dictionary) -> bool:
	if not slots or not slots.data.get("card") is Dictionary:
		return false
	var meta: Dictionary = slots.data.card
	var actor_id := str(slots.data.actor)
	var body_id := str(meta.get("body_guid", ""))
	if not VERSIONS.has(actor_id) or not BODIES.has(body_id):
		return false
	var identity: Array = VERSIONS[actor_id]
	var topology: Array = BODIES[body_id]
	var portable: bool = meta.get("portable",0) == 2
	if portable:
		if info.get("actor") != actor_id or info.get("body_guid") != body_id or meta.get("head_guid") != identity[1]:
			return false
		if info.get("body_sha256") != meta.get("body_sha256") or info.get("sliders") != meta.get("sliders"):
			return false
		if info.get("references", {}).get("face", {}).get("guid") != identity[1]:
			return false
		if info.get("coordinates", []).size()!=7 or info.get("selected") != meta.get("selected"):
			return false
		if int(slots.data.body.get("referenced",0))!=topology[1] or int(slots.data.body.get("triangles",0))!=topology[2]:
			return false
		var body_version := "1.0.0" if topology[0]==9161 else str(identity[0])
		if meta.get("body_version")!=body_version:
			return false
	else:
		if result.card!=CARD_SHA or actor_id!="1003_09_h00" or topology[0]!=9161 or meta.get("body_version")!="1.0.0":
			return false
		if meta.get("school_version")!="1.0" or not is_equal_approx(float(meta.sliders[0]),.30):
			return false
	_head_asset = "heads/" + actor_id + ".glb"
	var head := folder.path_join(_head_asset)
	if slots.folder.get_file()!=result.get("revision") or meta.get("sha256")!=result.get("card") \
			or meta.get("head_version")!=identity[0] or int(slots.data.body.get("vertices",-1))!=topology[0] \
			or meta.get("sliders",[]).size()!=44 or not Library._embedded(head) \
			or meta.get("head_sha256")!=result.get("head") or FileAccess.get_sha256(head)!=meta.get("head_sha256"):
		return false
	for slider: Variant in meta.sliders:
		if not (slider is int or slider is float) or not is_finite(slider) or slider<0. or slider>1.:
			return false
	var seen := {}
	for i in slots.data.presets.size():
		var row: Dictionary = slots.data.presets[i]
		if not row.has("coordinate"):
			continue
		var index := int(row.coordinate)
		if index<0 or index>6 or seen.has(index) or row.get("ids",[]).size()!=9:
			return false
		if portable:
			var coordinate: Dictionary = info.coordinates[index]
			if coordinate.get("ids")!=row.ids or coordinate.get("sha256")!=row.get("block") or coordinate.get("index")!=index:
				return false
		var visible := int(slots.resolve(slots.preset(i)).visible)
		if visible!=int(row.get("native_visible",-1)):
			return false
		for j in 9:
			if visible & (1<<j):
				var part: Dictionary = slots.data.items[row.items[j]]
				if int(part.native)!=int(row.ids[j]) or not index in part.get("from_card",[]):
					return false
		seen[index] = i
	if seen.size()!=7 or not seen.has(int(meta.selected)):
		return false
	var first := slots.preset(seen[int(meta.selected)])
	if not portable and (first.items[0]!="school01" or int(slots.data.items.school01.native)!=77302102):
		return false
	if slots.data.items.has("school01") and (meta.get("school_version")!="1.0" or int(slots.data.items.school01.native)!=77302102):
		return false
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
