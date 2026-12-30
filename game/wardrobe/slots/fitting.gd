## The same player, body, head and Skeleton3D survive every slot operation.
extends RefCounted

const Library := preload("res://game/wardrobe/slots/library.gd")
const Paint := preload("res://game/wardrobe/paint.gd")
const Hem := preload("res://game/wardrobe/slots/hem.gd")

var library: Library
var state: Dictionary
var shown: Dictionary
var pieces: Dictionary
var accessories: Dictionary
var _model: Node3D
var _rig: Skeleton3D
var _body: MeshInstance3D
var _hem: Hem


func bind(source: Library, model: Node3D, rig: Skeleton3D) -> bool:
	library = source
	_model = model
	_rig = rig
	_body = model.find_child("o_body_a",true,false) as MeshInstance3D
	# Import drops unused vertices. The selected BodyGUID determines the
	# expected referenced count and triangles, independently of the card ID.
	var vertices := int(library.data.body.get("referenced",0))
	var triangles := int(library.data.body.get("triangles",0))
	if not _body or not _body.mesh or not _body.skin or (vertices > 0 and _body.mesh.get_surface_count()==1 and _body.mesh.surface_get_array_len(0) != vertices):
		push_warning("Invalid KK body vertex count. Expected %d. Loaded %d." % [vertices,_body.mesh.surface_get_array_len(0) if _body and _body.mesh else -1])
		return false
	var index_count := 0
	for i in _body.mesh.get_surface_count():
		index_count += _body.mesh.surface_get_array_index_len(i)
	if library.data.has("card") and index_count!=triangles*3:
		push_warning("Incomplete KK body surface")
		return false
	if rig.get_bone_count() != int(source.data.bones):
		push_warning("Unexpected KK skeleton size %d" % rig.get_bone_count())
		return false
	_hem = Hem.new()
	_hem.bind(rig)
	rig.add_child(_hem)
	model.set_meta(&"kk_slots",self)
	return apply(source.current)


func _attach(slot: int, key: String, parts: Array) -> void:
	var nodes: Array[MeshInstance3D] = []
	for part: Dictionary in parts:
		var node := MeshInstance3D.new()
		node.name = part.name
		node.mesh = part.mesh
		node.skin = part.skin
		node.skeleton = NodePath("..")
		node.set_meta(&"kk_slot",slot)
		node.set_meta(&"kk_item",key)
		_rig.add_child(node,true)
		nodes.append(node)
	if slot == Library.N:
		accessories[key] = nodes
	else:
		pieces[slot] = nodes


func apply(next: Dictionary) -> bool:
	if not library.valid(next):
		return false
	var display := library.resolve(next)
	var changed := {}
	for i in Library.N:
		if not (int(display.visible) & (1 << i)):
			continue
		if pieces.has(i) and state.items[i] == next.items[i]:
			continue
		var parts := library.meshes(next.items[i], _rig)
		if parts.is_empty():
			push_warning("Cannot bind KK garment " + str(next.items[i]))
			return false
		changed[i] = parts
	var extra_changes := {}
	for key: String in next.get("extras",[]):
		if not accessories.has(key):
			var parts := library.meshes(key,_rig)
			if parts.is_empty():
				push_warning("Cannot bind KK accessory " + key)
				return false
			extra_changes[key] = parts
	var upper: Dictionary = library.data.items[next.items[0]] if int(display.visible) & 1 else {}
	var body_mask := library.mask(upper,"body_mask")
	var inner_mask := library.mask(upper,"inner_mask")
	if (upper.has("body_mask") and not body_mask) or (upper.has("inner_mask") and not inner_mask):
		return false
	# Validate all replacements before mutating any live renderer.
	for key: String in accessories.keys():
		if key not in next.get("extras",[]):
			for extra: MeshInstance3D in accessories[key]:
				extra.free()
			accessories.erase(key)
	for key: String in extra_changes:
		_attach(Library.N,key,extra_changes[key])
	for i: int in pieces.keys():
		if state.items[i] == next.items[i]:
			continue
		for part: MeshInstance3D in pieces[i]:
			part.get_parent().remove_child(part)
			part.free()
		pieces.erase(i)
	for i: int in changed:
		_attach(i,next.items[i],changed[i])
	for i: int in pieces:
		for part: MeshInstance3D in pieces[i]:
			part.visible = bool(int(display.visible) & (1 << i))
	var floor_source: Dictionary = library.data.items[next.items[next.shoe]] if int(display.visible) & 384 else library.data.body
	_model.position.y = float(floor_source.get("lift",0.))
	state = next.duplicate(true)
	_model.set_meta(&"kk_hide_hair",state.get("hide_hair",false))
	shown = display
	_hem.wide_skirt = display.fit == "kk-school01"
	Paint.apply(_model,_model.get_meta(&"kk_world",false))
	var lining := Vector2(float(not (int(display.visible) & 1)),
			float(not (int(display.visible) & 2) and not upper.get("whole",false)))
	Paint.mask(_body,upper.get("body_mask",{}),body_mask,lining)
	for piece: MeshInstance3D in pieces.get(2,[]):
		Paint.mask(piece,upper.get("inner_mask",{}),inner_mask,Vector2.ZERO)
	for piece: MeshInstance3D in pieces.get(4,[]):
		Paint.glove(piece,upper.get("cuffs",[0.,0.]))
	return true


func adopt(updated: Library, draft: Dictionary) -> bool:
	if updated.data.body.sha256!=library.data.body.sha256:
		return false
	var previous := library
	updated.reuse_loaded(previous)
	library = updated
	if not apply(draft):
		library = previous
		return false
	return true


func commit(next: Dictionary) -> bool:
	if not apply(next):
		return false
	library.current = state.duplicate(true)
	return true


func cycle(direction: int) -> bool:
	var k := 0
	if direction:
		k = wrapi(int(state.preset) + direction, 0, library.data.presets.size())
	return commit(library.preset(k))
