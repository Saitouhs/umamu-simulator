## Use a --current package with at least one deferred outfit and an isolated
## KK_EVIDENCE directory. Simulate delayed success, source changes and failures
## without rewriting the original card, its package or player preferences.
extends SceneTree

const Room := preload("res://game/wardrobe/room.gd")
const Actor := preload("res://game/wardrobe/actor.gd")
const Library := preload("res://game/wardrobe/slots/library.gd")

var evidence := OS.get_environment("KK_EVIDENCE")
var failures := 0
var checks := 0
var applied := 0
var last_draft: Dictionary


func _initialize() -> void:
	call_deferred("_run")


func _check(ok: bool, label: String) -> bool:
	checks += 1
	if not ok:
		failures += 1
		push_error(label)
	return ok


func _finish() -> void:
	print("CACHE_PREVIEW_RESULT ok=",failures==0," checks=",checks)
	quit(0 if failures==0 else 1)


func _accept(_actor: Actor, draft: Dictionary) -> bool:
	applied += 1
	last_draft = draft.duplicate(true)
	return true


func _room(original: Actor, path: String) -> Room:
	var room := Room.show_over(root,original,_accept,{"target":"Test NPC"}) as Room
	room._cache_dir = path.get_base_dir().get_base_dir()
	room._ticket = Crypto.new().generate_random_bytes(8).hex_encode()
	room._pid = OS.get_process_id()
	return room


func _run() -> void:
	var path := Room._option("--kk-package").replace("\\","/").simplify_path()
	if not "--wardrobe-test" in OS.get_cmdline_user_args() or evidence.is_empty() or path.is_empty():
		quit(2)
		return
	var original := Actor.new()
	if not _check(original.open_package(path),"Expected a verified package"):
		_finish()
		return
	var pending := -1
	for i in original.slots.data.presets.size():
		if original.slots.pending_coordinate(i)>=0:
			pending = i
			break
	if not _check(pending>=0,"Expected a partially converted package"):
		_finish()
		return
	var receipt := path.path_join("receipt.json")
	var doc := Library._read(receipt)
	var offer := {"id":path.get_file(),"receipt":FileAccess.get_sha256(receipt),
			"revision":doc.assets.revision,"head":doc.assets.head.sha256,"card":doc.info.card_sha256}
	var previous := original.slots.current.duplicate(true)
	var room := _room(null,path)
	var invalid := offer.duplicate()
	invalid.receipt = "0".repeat(64)
	room._offer_preview(invalid)
	_check(not room.panel and not room.actor, "Bad receipt was offered")
	room._preview_tried = false
	room._offer_preview(offer)
	if not _check(room.panel!=null and room.panel._fit!=null,"No working preview"):
		room._close()
		_finish()
		return
	var panel := room.panel
	var rig := panel._fit._rig
	var bookmark := panel._lib._bookmark()
	var saved := FileAccess.get_sha256(bookmark) if FileAccess.file_exists(bookmark) else ""
	_check(panel._apply.disabled and panel._keep.disabled and panel._change_card.disabled,"Preview actions enabled")
	panel._choose_preset(pending)
	_check(not room._waiting and room._outfit<0,"Started extension before validation")
	panel._toggle(4)
	var draft := panel._fit.state.duplicate(true)
	_check(draft!=previous,"Could not edit preview")
	panel._save()
	panel._commit()
	room._accept(draft)
	_check(applied==0 and original.slots.current==previous,"Unverified NPC change")
	_check((FileAccess.get_sha256(bookmark) if FileAccess.file_exists(bookmark) else "")==saved,"Unverified bookmark")
	if "--screenshots" in OS.get_cmdline_user_args() and DisplayServer.get_name()!="headless":
		await process_frame
		await RenderingServer.frame_post_draw
		_check(root.get_texture().get_image().save_png(evidence.path_join("checking.png"))==OK,"Screenshot")
	room._pid = -1
	_check(room._confirm_preview(offer),"Could not promote verified offer")
	_check(room.panel==panel and panel._fit._rig==rig and panel._fit.state==draft,"Verification reset draft or rig")
	_check(not panel._apply.disabled and not panel._keep.disabled,"Actions stayed locked")
	panel._commit()
	_check(applied==1 and last_draft==draft and not paused,"Explicit NPC confirmation failed")
	await process_frame

	room = _room(original,path)
	room._pid = -1
	room.panel._toggle(6)
	var before := room.panel._fit.state.duplicate(true)
	room._source()
	room._pid = OS.get_process_id()
	room._offer_preview(offer)
	_check(room.actor!=original,"Test should have a provisional actor")
	room._error("missing dependency")
	_check(room.actor==original and not room.panel and room._form.visible,"Source error lost the original")
	room._back_from_form()
	_check(room.panel._fit.state==before and applied==1,"Original draft lost on failure")
	room._close()
	await process_frame

	room = _room(null,path)
	room._offer_preview(offer)
	var changed := offer.duplicate()
	changed.card = "0".repeat(64)
	room._pid = -1
	_check(not room._confirm_preview(changed) and not room.panel and not room.actor,"Changed source promoted stale actor")
	room._close()
	await process_frame

	room = _room(null,path)
	room._offer_preview(offer)
	room._close()
	await process_frame
	_check(not paused and applied==1 and original.slots.current==previous,"Cancel modified active actor")
	_finish()
