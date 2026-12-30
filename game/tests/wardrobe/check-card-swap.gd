## Simulate both file selection signals in a single running fitting room.
## Uses an isolated preferences path and never opens a real OS file dialog.
extends SceneTree

const Room := preload("res://game/wardrobe/room.gd")
var evidence := OS.get_environment("KK_EVIDENCE")
var room: Room
var failed := false
var checks := 0


func _initialize() -> void:
	call_deferred("_run")


func _check(ok: bool, message: String) -> void:
	checks += 1
	if not ok:
		failed = true
		push_error(message)


func _shot(name: String) -> void:
	if DisplayServer.get_name()=="headless" or "--screenshots" not in OS.get_cmdline_user_args():
		return
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	_check(root.get_texture().get_image().save_png(evidence.path_join(name+".png"))==OK,"Screenshot "+name)


func _select(installation: String, card: String, expect: String, order: int) -> bool:
	if room.panel:
		room.panel.choose_source.emit()
		await process_frame
	room._picker.dir_selected.emit(installation)
	room._card_dialog.file_selected.emit(card)
	_check(room._image.texture!=null,"Decoded original card thumbnail")
	_check(room._form.visible and not room._start.disabled,"Picker is ready")
	if order==0:
		await _shot("00-picker")
	room._start.pressed.emit()
	var until := Time.get_ticks_msec()+60000
	while room._pid>0 and Time.get_ticks_msec()<until:
		await process_frame
	if expect.is_empty():
		_check(room._details.visible and room._details.text.contains("zipmod"),"Missing files are visible")
		for name in ["0.48.0", "saitou.v028neck.", "uma_school_s_modpack_kai"]:
			_check(room._details.text.contains(name),"Missing identifier "+name)
		await _shot("missing-mods")
		_check(room._pid<=0 and room._form.visible and not room.panel and not room._start.disabled,"Failed conversion leaves picker available")
		return not failed
	if not room.panel or not room.panel._fit:
		push_error("Failed to load "+expect+" / "+room._status.text)
		return false
	var fit := room.panel._fit
	_check(fit.library.data.actor==expect+"_09_h00","Wrong head profile")
	_check(fit.library.data.card.sha256==FileAccess.get_sha256(card),"Wrong card digest")
	_check(int(fit.library.data.body.vertices)==(9161 if expect=="1003" else 8431),"Wrong body")
	_check(int(fit.shown.visible)==(333 if expect=="1003" else 335),"Wrong visible garments")
	_check(fit.state.items[0]==("school01" if expect=="1003" else "jacket"),"Wrong preset")
	_check(fit.state.preset==1 and fit.state.shoe==8,"Card defaults")
	_check(room.actor.folder==room._package_path,"Wrong cache assigned")
	for i in 4:
		await physics_frame
	await _shot("%02d-" % [order+1]+expect)
	return not failed


func _run() -> void:
	if "--wardrobe-test" not in OS.get_cmdline_user_args() or "--kk-select" not in OS.get_cmdline_user_args() or evidence.is_empty():
		quit(1)
		return
	var a := Room._option("--input-a")
	var b := Room._option("--input-b")
	var one := Room._option("--kk-a")
	var two := Room._option("--kk-b")
	room = Room.new()
	root.add_child(room)
	await process_frame
	if not await _select(one,a,"1003",0):
		quit(1)
		return
	var old := room.actor
	var old_body := room.panel._fit._body.get_instance_id()
	var path := room._package_path
	room.panel._toggles[6].pressed.emit()
	var saved := room.panel._fit.state.duplicate(true)
	room.panel._apply.pressed.emit()
	_check(old.slots.saved_look()==saved,"First saved look")
	if not await _select(two,b,"1019",1):
		quit(1)
		return
	_check(room.actor!=old and room._package_path!=path,"Card cache isolation")
	_check(room.panel._fit._body.get_instance_id()!=old_body,"Stale body")
	_check(room.actor.slots.saved_look().is_empty(),"Stale bookmark")
	room.panel._shoes[0].pressed.emit()
	var second := room.panel._fit.state.duplicate(true)
	room.panel._apply.pressed.emit()
	var recent := room.actor
	_check(recent.slots.saved_look()==second,"Second saved look")
	_check(old.slots.saved_look()==saved,"Kept first bookmark")
	if not await _select(Room._option("--kk-missing"),a,"",2):
		quit(1)
		return
	_check(room.actor==recent and room._status.text.contains("zipmod"),"Missing MOD keeps previous actor")
	room._back.pressed.emit()
	_check(room.panel and room.panel._fit.state==second,"Restore draft after failed card")
	if not await _select(one,a,"1003",3):
		quit(1)
		return
	_check(room._package_path==path,"Warm cache after swap")
	_check(room.actor.slots.saved_look()==saved and recent.slots.saved_look()==second,"Independent bookmarks")
	print("SWAP_RESULT ok=",not failed," checks=",checks," actors=1003,1019,1003")
	room.queue_free()
	await process_frame
	quit(1 if failed else 0)
