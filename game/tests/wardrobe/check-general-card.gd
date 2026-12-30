## Run from a fresh converted package. No expected character IDs or art dependencies.
extends SceneTree

const Room := preload("res://game/wardrobe/room.gd")
const Actor := preload("res://game/wardrobe/actor.gd")

var failures := 0
var count := 0


func _initialize() -> void:
	call_deferred("_run")


func _check(value: bool, reason: String) -> void:
	count += 1
	if not value:
		failures += 1
		push_error(reason)


func _run() -> void:
	var evidence := OS.get_environment("KK_EVIDENCE")
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or not DirAccess.dir_exists_absolute(evidence):
		quit(1)
		return
	var room := Room.new()
	root.add_child(room)
	var fit = room.panel._fit if room.panel else null
	if not fit:
		push_error("No fitting room " + room._status.text)
		quit(1)
		return
	var lib = fit.library
	var card: String = Room._option("--expected-card")
	_check(not card.is_empty() and FileAccess.get_sha256(card)==lib.data.card.sha256,"Wrong card")
	var rig: Skeleton3D = fit._rig
	var body: MeshInstance3D = fit._body
	var live = fit.state.duplicate(true)
	_check(rig.get_bone_count()==int(lib.data.bones) and rig.find_bone("cf_s_head")>=0,"Rig")
	_check(room.actor.reload_head(fit._model),"Reload head")
	if "--screenshots" in OS.get_cmdline_user_args():
		for frame in 15:
			await process_frame
		await RenderingServer.frame_post_draw
		var image := root.get_texture().get_image()
		_check(image.save_png(evidence.path_join("preview.png")) == OK,"Screenshot")
		var view = room.panel._view
		var mount := rig.get_bone_global_pose(rig.find_bone("cf_s_head")).origin
		view.span = .51
		view.center = mount.y + .07 + fit._model.position.y
		for frame in 4:
			await process_frame
		await RenderingServer.frame_post_draw
		_check(view.get_texture().get_image().save_png(evidence.path_join("portrait.png")) == OK,"Portrait")
		view.reset()
	for i in lib.data.presets.size():
		var state: Dictionary = lib.preset(i)
		_check(fit.apply(state),"Wear coordinate " + str(i))
		_check(fit._rig == rig and fit._body == body,"Unexpected replacement")
		_check(fit.accessories.size()==state.get("extras",[]).size(),"Accessory mismatch " + str(i))
		if i==0:
			var hair := Room._option("--expect-hair-parts")
			if not hair.is_empty():
				_check(hair.is_valid_int() and fit.accessories.size()==hair.to_int(),"Wrong uniform hair count")
			for key: String in state.get("extras",[]):
				var origin := int(lib.data.presets[0].get("hair_coordinate",-1))+1
				_check(origin>0 and origin<lib.data.presets.size() and key in lib.preset(origin).extras,"Hair source")
				var meshes: Array = fit.accessories.get(key,[])
				_check(not meshes.is_empty(),"Missing uniform hair mesh")
				for node: MeshInstance3D in meshes:
					_check(node.is_visible_in_tree() and node.mesh.get_surface_count()>0,"Invisible uniform hair")
		var expected := int(lib.resolve(state).visible)
		if i>0:
			_check(expected==int(lib.data.presets[i].native_visible),"Card visibility")
		for slot in 9:
			if expected & (1<<slot):
				_check(fit.pieces.has(slot) and fit.pieces[slot][0].visible,"Visible piece missing")
			elif fit.pieces.has(slot):
				_check(not fit.pieces[slot][0].visible,"Hidden piece visible")
	for slot in 9:
		var state: Dictionary = lib.preset(0)
		if slot>=7:
			state.shoe = slot
		for key in lib.choices(slot):
			state.items[slot] = key
			state.hidden = 0
			_check(fit.apply(state),"Failed choice " + str(key))
			_check(fit.pieces.has(slot) and fit.pieces[slot][0].get_meta(&"kk_item")==key,"Wrong choice")
			state.hidden = 1 << slot
			_check(fit.apply(state),"Failed hide")
			_check(not fit.pieces.has(slot) or not fit.pieces[slot][0].visible,"Hide failed")
	_check(fit.apply(live) and fit._body==body,"Restore original")
	_check(lib.save_look(live) and lib.saved_look().items==live.items,"Bookmark")
	_check(lib.saved_look().extras==live.extras,"Accessory bookmark")
	print("GENERAL_RESULT ok=",failures==0," checks=",count," actor=",lib.data.actor,
			" items=",lib.data.items.size()," extras=",lib.data.accessories.size(),
			" presets=",lib.data.presets.size()," bones=",rig.get_bone_count())
	room.queue_free()
	await process_frame
	quit(0 if failures == 0 else 1)
