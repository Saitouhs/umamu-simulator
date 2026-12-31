## Standalone fitting room or modal overlay. No scene changes or map imports.
extends ColorRect

const Actor := preload("res://game/wardrobe/actor.gd")
const UI := preload("res://game/wardrobe/widgets.gd")
const FittingPanel := preload("res://game/wardrobe/slots/panel.gd")
const Library := preload("res://game/wardrobe/slots/library.gd")
const SETTINGS := "user://kk-wardrobe-source.json"

var actor: Actor
var apply_to_runner: Callable
var panel: FittingPanel
var _form := CenterContainer.new()
var _folder := LineEdit.new()
var _card := LineEdit.new()
var _card_dialog := FileDialog.new()
var _card_button: Button
var _tool_dialog := FileDialog.new()
var _tool_button: Button
var _tool_home := ""
var _binding: Dictionary = {}
var _source_location: Dictionary = {}
var _image := TextureRect.new()
var _status := Label.new()
var _details := TextEdit.new()
var _exit_seen := -1
var _indexing := false
var _queue_card := false
var _progress := ProgressBar.new()
var _picker := FileDialog.new()
var _start: Button
var _back: Button
var _browse: Button
var _offline: Button
var _cache_dir: String
var _package_path: String
var _pending_draft: Dictionary
var _ticket := ""
var _pid := -1
var _watch_request := ""
var _preview_tried := false
var _preview: Dictionary = {}
var _before_preview: Actor
var _outfit := -1
var _coordinate := -1
var _quick := false
var _waiting: ColorRect
var _wait_title: Label
var _wait_text: Label
var _wait_bar: ProgressBar
var _wait_back: Button
var _poll := 0.
var _started := 0
var _previous_mouse: Input.MouseMode
var _previous_pause := false
var _previous_focus: Control
var _overlay := false
var _closed := false

static func show_over(parent: Node, active: Actor, apply: Callable, context := {}) -> ColorRect:
	var layer := CanvasLayer.new()
	layer.name = "LocalWardrobe"
	layer.layer = 60
	layer.process_mode = Node.PROCESS_MODE_ALWAYS
	parent.add_child(layer)
	var room := new()
	room.name = "Wardrobe"
	room.apply_to_runner = apply
	room.actor = active
	room._binding = context
	layer.add_child(room)
	return room


func source_descriptor() -> Dictionary:
	return _source_location.duplicate(true)


static func _option(name: String, fallback := "") -> String:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with(name + "="):
			return arg.substr(name.length() + 1)
	return fallback


func _settings_path() -> String:
	var directory := OS.get_environment("KK_EVIDENCE")
	if "--wardrobe-test" in OS.get_cmdline_user_args() and not directory.is_empty():
		return directory.path_join("test-preferences.json")
	return SETTINGS


func _ready() -> void:
	_overlay = apply_to_runner.is_valid()
	if _overlay:
		_previous_pause = get_tree().paused
		_previous_mouse = Input.mouse_mode
		_previous_focus = get_viewport().gui_get_focus_owner()
		get_tree().paused = true
	else:
		get_window().title = "KK 衣柜  ·  本地试衣间"
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	theme = UI.Base.make()
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	color = UI.Base.SCRIM if _overlay else Color("e3f2dd")
	var config := Library._read(_settings_path())
	var bundled := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	var home := _option("--kk-tool", OS.get_environment("KK_WARDROBE_HOME"))
	if home.is_empty():
		home = bundled if FileAccess.file_exists(bundled.path_join("Runtime/pythonw.exe")) else str(config.get("tool",bundled))
	_tool_home = home.simplify_path()
	_cache_dir = _tool_home.path_join("Data")
	var root := _option("--kk-root", str(config.get("root", OS.get_environment("KK_ROOT"))))
	var offline := _option("--kk-package")
	_folder.text = root
	_card.text = _option("--kk-card", str(config.get("card","")))
	_package_path = offline if not offline.is_empty() else str(config.get("package", ""))
	if _binding.has("target"):
		_source_location = _binding.get("source",{})
		_folder.text = str(_source_location.get("root",""))
		if _folder.text.is_empty():
			_folder.text = root
		_card.text = str(_source_location.get("card",""))
		if not str(_binding.get("package","")).is_empty():
			_package_path = _binding.package
	if actor and not actor.source.is_empty():
		_source_location = actor.source.duplicate(true)
		_folder.text = str(actor.source.get("root",""))
		_card.text = str(actor.source.get("card",""))
		_package_path = actor.folder
	_build_form()
	if actor and _overlay and _binding.has("quick_preset"):
		_quick = true
		_form.hide()
		_request_outfit(int(_binding.quick_preset))
	elif actor:
		_present(actor)
	elif not _binding.is_empty() or "--kk-select" in OS.get_cmdline_user_args():
		_thumbnail()
	elif not _overlay and not _option("--kk-watch").is_empty():
		_watch_conversion()
	elif not offline.is_empty():
		_open_package(offline)
	elif not _folder.text.is_empty() and not _card.text.is_empty():
		_import()
	elif not _offline.disabled:
		_open_package(_package_path)


func _build_form() -> void:
	add_child(_form)
	_form.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var sheet := UI.card(_form, UI.WHITE, 25, false, 17)
	sheet.custom_minimum_size.x = 798
	var title := UI.row(sheet, 10)
	var heading := "分配给  ·  "+str(_binding.target) if _binding.has("target") else "选择 KK 角色卡"
	var title_label := UI.text(title, heading, 24, UI.INK, true)
	title_label.clip_text = true
	title_label.custom_minimum_size.x = 410
	UI.stretch(title)
	UI.text(title, "本机转换    /    自动识别原卡搭配", 15, UI.GREY, true)
	var sides := UI.row(sheet, 22)
	var picture := UI.card(sides, Color("eff7fd"), 6, false, 0)
	_image.custom_minimum_size = Vector2(164, 229)
	_image.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_image.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	picture.add_child(_image)
	var form := UI.Base.column(10)
	UI.expand(form)
	sides.add_child(form)
	UI.text(form, "KK 安装目录  ·  含 abdata 和 mods", 17, UI.INK)
	var line := UI.row(form, 8)
	_folder.placeholder_text = "选择 Koikatu 安装根目录"
	_folder.text_submitted.connect(func(_text: String): _import(_card.text.is_empty()))
	_folder.text_changed.connect(func(_text: String):
		_progress.value = 0
		_details.hide()
		_status.show())
	_folder.focus_exited.connect(_thumbnail)
	UI.expand(_folder)
	line.add_child(_folder)
	_browse = UI.button(line, "浏览…", _choose, UI.Tone.SOFT)
	_browse.custom_minimum_size.x = 96
	UI.text(form, "原始角色卡  ·  PNG", 17, UI.INK)
	var where := UI.row(form, 8)
	_card.placeholder_text = "选择本地 KK 角色卡文件"
	_card.text_submitted.connect(func(_text: String): _import())
	_card.text_changed.connect(func(_text: String): _image.texture = null)
	_card.focus_exited.connect(_thumbnail)
	UI.expand(_card)
	where.add_child(_card)
	_card_button = UI.button(where, "选卡…", _choose_card, UI.Tone.SOFT)
	_card_button.custom_minimum_size.x = 96
	_tool_button = UI.button(form, "定位已解压的便携转换器…", _choose_tool, UI.Tone.SOFT)
	_tool_button.visible = not _has_tool()
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(480, 50)
	_status.text = "选择安装目录后会自动建立本机原版库。每次读卡都会检查这套 KK 的 MOD。"
	form.add_child(_status)
	_details.custom_minimum_size = Vector2(480, 210)
	_details.editable = false
	_details.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_details.add_theme_font_size_override("font_size", 14)
	_details.add_theme_color_override("font_readonly_color", Color("9e2444"))
	_details.add_theme_stylebox_override("read_only", UI.Base.box(Color("fff6f7"), Color("edc6d0"), 7))
	_details.hide()
	form.add_child(_details)
	_progress.show_percentage = false
	_progress.custom_minimum_size.y = 9
	_progress.add_theme_stylebox_override("background", UI.Base.box(UI.Base.LAVENDER, UI.Base.EDGE, 0))
	_progress.add_theme_stylebox_override("fill", UI.Base.box(UI.Base.ACCENT, UI.Base.ACCENT, 0))
	form.add_child(_progress)
	var footer := UI.row(sheet, 10)
	_back = UI.button(footer, "返回" if _overlay or actor else "退出", _back_from_form)
	_back.custom_minimum_size.x = 98
	UI.stretch(footer)
	_offline = UI.button(footer, "打开上次缓存", func(): _open_package(_package_path), UI.Tone.SOFT)
	_start = UI.button(footer, "读取并试穿", _import, UI.Tone.ACTION)
	_offline.custom_minimum_size.x = 158
	_start.custom_minimum_size.x = 166
	_picker.file_mode = FileDialog.FILE_MODE_OPEN_DIR
	_picker.access = FileDialog.ACCESS_FILESYSTEM
	_picker.use_native_dialog = true
	_picker.title = "选择 Koikatu 安装根目录"
	_picker.dir_selected.connect(func(path: String):
		_folder.text = path
		if _has_tool():
			_import(true)
		_thumbnail())
	add_child(_picker)
	_card_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_card_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_card_dialog.use_native_dialog = true
	_card_dialog.title = "选择 KK 角色卡"
	_card_dialog.filters = PackedStringArray(["*.png ; KK 角色卡"])
	_card_dialog.file_selected.connect(func(path: String):
		_card.text = path
		_thumbnail())
	add_child(_card_dialog)
	_tool_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
	_tool_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_tool_dialog.use_native_dialog = true
	_tool_dialog.title = "选择包含 Runtime 的便携转换器目录"
	_tool_dialog.dir_selected.connect(func(path: String):
		_tool_home = path
		if not _has_tool():
			_error("找不到新版便携转换器。请选中含有 Runtime 的工具目录。")
			return
		_cache_dir = _tool_home.path_join("Data")
		_tool_button.hide()
		_status.text = "便携转换器已就绪。")
	add_child(_tool_dialog)
	_busy(false)


func _path() -> String:
	return _folder.text.strip_edges().trim_prefix('"').trim_suffix('"').replace("\\", "/").simplify_path()


func _choose() -> void:
	var path := _path()
	if not path.is_empty() and not path.begins_with("//") and DirAccess.dir_exists_absolute(path):
		_picker.current_dir = path
	_picker.popup_centered_ratio(.78)


func _file_path() -> String:
	return _card.text.strip_edges().trim_prefix('"').trim_suffix('"').replace("\\", "/").simplify_path()


func _has_tool() -> bool:
	return FileAccess.file_exists(_tool_home.path_join("Runtime/pythonw.exe")) and FileAccess.file_exists(_tool_home.path_join("Runtime/Lib/portable/library.py"))


func _choose_tool() -> void:
	_tool_dialog.popup_centered_ratio(.78)


func _choose_card() -> void:
	var original := _file_path().get_base_dir()
	var base := _path()
	if base.get_file().to_lower()=="mods":
		base = base.get_base_dir()
	for path: String in [original,base.path_join("UserData/chara/female"),base]:
		if path.is_absolute_path() and not path.begins_with("//") and DirAccess.dir_exists_absolute(path):
			_card_dialog.current_dir = path
			break
	_card_dialog.popup_centered_ratio(.78)


func _thumbnail() -> void:
	for box: LineEdit in [_folder, _card]:
		box.tooltip_text = box.text
		if not box.has_focus():
			box.caret_column = box.text.length()
	_image.texture = thumbnail(_file_path())


static func thumbnail(path: String, expected_sha := "") -> Texture2D:
	path = path.replace("\\","/")
	if not path.is_absolute_path() or path.begins_with("//") or path.get_extension().to_lower()!="png":
		return null
	if FileAccess.file_exists(path):
		var file := FileAccess.open(path,FileAccess.READ)
		if not file or file.get_length()>67108864 or file.get_length()<128:
			return null
		# Limit PNG dimensions before decoding a user-selected thumbnail.
		file.big_endian = true
		file.seek(16)
		if file.get_32()>4096 or file.get_32()>4096:
			return null
		file.seek(0)
		var bytes := file.get_buffer(file.get_length())
		if not expected_sha.is_empty():
			var hash := HashingContext.new()
			if hash.start(HashingContext.HASH_SHA256)!=OK or hash.update(bytes)!=OK or hash.finish().hex_encode()!=expected_sha:
				return null
		var picture := Image.new()
		if picture.load_png_from_buffer(bytes) == OK:
			return ImageTexture.create_from_image(picture)
	return null


func _show_outfit_progress(coordinate: int) -> void:
	if panel:
		panel.process_mode = Node.PROCESS_MODE_DISABLED
		panel.release_focus()
	var focus := get_viewport().gui_get_focus_owner()
	if focus:
		focus.release_focus()
	_waiting = ColorRect.new()
	_waiting.color = UI.Base.SCRIM
	add_child(_waiting)
	_waiting.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var center := CenterContainer.new()
	_waiting.add_child(center)
	center.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var sheet := UI.card(center,UI.WHITE,22,false,14)
	sheet.custom_minimum_size.x = 490
	var title := str(actor.slots.data.presets[coordinate+1].label)
	_wait_title = UI.text(sheet,"正在准备  ·  " + title,21,UI.INK)
	_wait_text = UI.text(sheet,"正在检查本机资源，原搭配会保留到转换完成。",16,UI.GREY)
	_wait_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_wait_text.custom_minimum_size = Vector2(490,48)
	_wait_text.max_lines_visible = 12
	_wait_text.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_wait_bar = ProgressBar.new()
	_wait_bar.show_percentage = false
	_wait_bar.custom_minimum_size.y = 10
	sheet.add_child(_wait_bar)
	_wait_back = UI.button(sheet,"返回并保留原搭配",_dismiss_outfit,UI.Tone.SOFT)
	_wait_back.tooltip_text = "已开始的本机转换会在后台完成。"


func _clear_wait() -> void:
	_outfit = -1
	_coordinate = -1
	if _waiting:
		_waiting.hide()
		_waiting.queue_free()
		_waiting = null
	if panel:
		panel.process_mode = Node.PROCESS_MODE_INHERIT


func _dismiss_outfit() -> void:
	# Stop listening to the ticket. The worker publishes only a complete
	# package under a new ID and cannot update a live actor by itself.
	_pid = -1
	_busy(false)
	_clear_wait()
	if _quick:
		_close()
	elif panel:
		panel._refresh()
		panel._preset.grab_focus()


func _request_outfit(index: int) -> void:
	if _pid>0 or _waiting or not actor:
		return
	var needed := actor.slots.pending_coordinate(index)
	if needed<0:
		return
	_outfit = index
	_coordinate = needed
	_show_outfit_progress(needed)
	var saved := actor.source
	if not saved.is_empty():
		_folder.text = str(saved.get("root",""))
		_card.text = str(saved.get("card",""))
	if not _file_path().is_absolute_path() or _file_path().begins_with("//") or not FileAccess.file_exists(_file_path()):
		_error("此搭配还没有转换。请通过「更换卡片」选择原来的 KK 目录和角色卡。")
		return
	if actor.folder.get_base_dir().simplify_path().nocasecmp_to(_cache_dir.path_join("Packages").simplify_path())!=0:
		_error("请通过「更换卡片」使用当前转换器重新读取原卡。已转换的搭配仍可离线使用。")
		return
	_import()


func _upgrade(next: Actor) -> bool:
	if not next.extends_outfits(actor) or next.slots.pending_coordinate(_coordinate+1)>=0:
		_error("缓存中的原卡或部件未能对应，保留原搭配。")
		return false
	var draft := next.slots.preset(_outfit)
	if not next.slots.valid(draft):
		_error("新搭配未通过校验，保留原搭配。")
		return false
	next.source = actor.source.duplicate(true)
	if _quick:
		if not apply_to_runner.call(next,draft):
			_error("角色状态已改变，原搭配保持不变。")
			return false
		actor = next
		return true
	var initial := actor.slots.current.duplicate(true)
	if not next.slots.valid(initial):
		_error("新衣柜无法还原当前搭配，已保留原衣柜。")
		return false
	next.slots.current = initial
	if actor.slots.data.body.sha256==next.slots.data.body.sha256:
		if not panel.adopt(next,draft):
			_error("新部件绑定失败，保留原搭配。")
			return false
		actor = next
	else:
		# A new outfit introduced joints. Build the candidate preview off
		# the old rig and publish it only after its named skins bind.
		var before := panel
		next.slots.current = draft
		if not _present(next):
			return false
		next.slots.current = initial
		panel._view.match_view(before._view)
		panel._pose(before._view._mode)
		before.hide()
		before.queue_free()
	return true


func _busy(value: bool) -> void:
	var lock_card := value and (not _indexing or _queue_card)
	_start.disabled = lock_card
	_browse.disabled = value
	_card_button.disabled = lock_card
	_tool_button.disabled = value
	_card.editable = not lock_card
	_back.disabled = value
	_folder.editable = not value
	_offline.disabled = value or _package_path.is_empty() or not FileAccess.file_exists(
			_package_path.path_join("receipt.json"))


func _error(message: String) -> void:
	_discard_preview()
	_pid = -1
	_status.add_theme_color_override("font_color", Color("a7294e"))
	_indexing = false
	_queue_card = false
	_status.text = message
	_status.visible = not message.contains("\n")
	_details.visible = not _status.visible
	_details.text = message
	_details.scroll_vertical = 0
	_progress.value = 0
	_busy(false)
	if _waiting:
		_wait_title.text = "暂时无法换上这套服装"
		_wait_text.text = message
		_wait_text.tooltip_text = message
		_wait_bar.hide()
		_wait_back.tooltip_text = ""
		_wait_back.grab_focus()


func _import(index_only := false) -> void:
	if _pid > 0:
		if _indexing and not index_only and not _file_path().is_empty():
			_queue_card = true
			_busy(true)
		return
	_details.hide()
	_status.show()
	_preview_tried = false
	_watch_request = ""
	# The picker has already drawn its thumbnail. Never reopen the PNG or
	# probe a sleeping game drive on the UI thread before consulting the cache.
	if not index_only and (not _file_path().is_absolute_path() or _file_path().begins_with("//") \
			or _file_path().get_extension().to_lower()!="png"):
		_error("请选择本机的 KK 角色卡 PNG 原文件。")
		return
	if not _path().is_absolute_path() or _path().begins_with("//"):
		_error("请选择本机 Koikatu 安装根目录。")
		return
	_ticket = Crypto.new().generate_random_bytes(8).hex_encode()
	var python := _tool_home.path_join("Runtime/pythonw.exe")
	var flags := PackedStringArray(["-I","-B","-X","utf8","-m","portable","--ticket",_ticket,
			"--kk-root",_path(),"--data",_cache_dir])
	_indexing = index_only
	if _indexing:
		flags.append("--index-only")
	else:
		flags.append_array(PackedStringArray(["--current","--card",_file_path()]))
		if _outfit>=0:
			flags.append_array(PackedStringArray(["--extend",actor.folder.get_file(),"--coordinate",str(_coordinate)]))
	if not _has_tool():
		_tool_button.show()
		_error("请定位便携转换器目录，或打开上次生成的缓存。")
		return
	for flag in ["--rebuild", "--reindex"]:
		if _outfit < 0 and flag in OS.get_cmdline_user_args():
			flags.append(flag)
	_started = Time.get_ticks_msec()
	_exit_seen = -1
	_pid = OS.create_process(python, flags, false)
	if _pid <= 0:
		_error("无法启动本机读卡工具。")
		return
	_busy(true)
	_progress.value = 1
	_status.add_theme_color_override("font_color", UI.GREY)
	_status.text = "正在检查本机 KK 原版库…"
	if not index_only and _outfit<0 and not flags.has("--rebuild") and not flags.has("--reindex"):
		# Start assembling the immutable local snapshot while Python starts.
		# The worker alone can promote it to a usable binding.
		var offer := Library.local_preview(_tool_home,_path(),_file_path())
		if not offer.is_empty():
			_offer_preview(offer)
			if not _preview.is_empty():
				print("KK_WARDROBE_LOCAL_PREVIEW id=",offer.id)


func _watch_conversion() -> void:
	# The standalone launcher already owns this conversion. Observe its ticket
	# instead of starting a second scan, even if it finished during Godot startup.
	var ticket := _option("--kk-watch")
	var pid := _option("--kk-worker")
	if ticket.length()!=16 or not ticket.is_valid_hex_number(false) or not pid.is_valid_int() or int(pid)<=0:
		_error("读卡任务编号无效，请重新读取原卡。")
		return
	_started = Time.get_ticks_msec()
	_ticket = ticket
	_watch_request = Library.request_id(_path(),_file_path())
	_exit_seen = -1
	_pid = int(pid)
	_busy(true)


func _offer_preview(offer: Dictionary) -> void:
	if _preview_tried or _indexing or _outfit>=0 or panel or _closed:
		return
	_preview_tried = true
	var id := str(offer.get("id",""))
	var hash := str(offer.get("receipt",""))
	if id.length()!=16 or not id.is_valid_hex_number(false) or hash.length()!=64 or not hash.is_valid_hex_number(false):
		return
	var candidate := Actor.new()
	if not candidate.open_package(_cache_dir.path_join("Packages").path_join(id),offer):
		return
	var original := actor
	if not _present(candidate,true):
		return
	_before_preview = original
	_preview = offer.duplicate(true)
	panel.set_verifying(true)
	print("KK_WARDROBE_PREVIEW id=",id," pending=true panel_ms=",Time.get_ticks_msec()-_started)


func _discard_preview() -> void:
	if _preview.is_empty():
		return
	panel.hide()
	panel.queue_free()
	panel = null
	actor = _before_preview
	_before_preview = null
	_preview = {}
	_form.show()


func _confirm_preview(status: Dictionary) -> bool:
	if _preview.is_empty():
		return false
	for key: String in ["id","receipt","card","head","revision"]:
		if status.get(key)!=_preview.get(key):
			_discard_preview()
			return false
	_preview = {}
	_before_preview = null
	panel.set_verifying(false)
	# Keep the same rig, pose, in-progress slot changes and camera.
	_record_package(actor,actor.folder,status)
	return true


func _process(delta: float) -> void:
	if _pid <= 0:
		return
	_poll -= delta
	if _poll > 0.:
		return
	_poll = .04 if not _preview_tried and Time.get_ticks_msec()-_started<700 else .12
	var status := Library._read(_cache_dir.path_join("Status").path_join(_ticket + ".json"))
	if status.get("ticket") == _ticket:
		if not _watch_request.is_empty() and status.get("request")!=_watch_request:
			_error("原卡和读卡任务不匹配，请重新读取原卡。")
			return
		_progress.value = float(status.get("percent", 0))
		_status.text = "%s  ·  %.1f 秒" % [status.get("message", ""), (Time.get_ticks_msec() - _started) * .001]
		if _waiting:
			_wait_bar.value = _progress.value
			_wait_text.text = _status.text
		if status.get("state") == "working":
			if status.get("superseded",false):
				_discard_preview()
			elif status.get("preview") is Dictionary:
				_offer_preview(status.preview)
		if status.get("state") == "error":
			_error(status.message)
			return
		if status.get("state") == "ready":
			if _indexing:
				_pid = -1
				_indexing = false
				_busy(false)
				_status.text = "本机原版库已就绪，选好角色卡后即可试穿。"
				if _queue_card:
					_queue_card = false
					_import()
				return
			var id := str(status.get("id", ""))
			if id.length() != 16 or not id.is_valid_hex_number(false):
				_error("缓存编号无效。")
				return
			_pid = -1
			if not _confirm_preview(status):
				_open_package(_cache_dir.path_join("Packages").path_join(id), status)
			return
	# Windows only tracks processes created by this Godot instance. The
	# standalone launcher owns the worker, which holds this file until exit.
	var running: bool
	if not _watch_request.is_empty() and OS.get_name()=="Windows":
		var live := _ticket + "." + str(_pid) + ".running"
		running = FileAccess.file_exists(_cache_dir.path_join("Status").path_join(live))
	else:
		running = OS.is_process_running(_pid)
	if running:
		_exit_seen = -1
	else:
		if _exit_seen < 0:
			_exit_seen = Time.get_ticks_msec()
		elif Time.get_ticks_msec() - _exit_seen > 900:
			_error("读卡工具已退出。请检查便携包是否解压完整、Data 目录是否可写。")


func _open_package(path: String, status: Dictionary = {}) -> void:
	var next := Actor.new()
	if not next.open_package(path, status):
		_error("缓存未通过校验，原搭配未更改。请重新读取角色卡。")
		return
	if _outfit>=0:
		if not _upgrade(next):
			return
		_clear_wait()
	elif not _present(next):
		return
	_record_package(next,path,status)


func _record_package(next: Actor, path: String, status: Dictionary) -> void:
	_package_path = path
	var original := _file_path()
	if status.is_empty():
		# An offline package need not belong to the file shown on the form.
		# Preserve the installation for the next import, never a stale portrait.
		if not original.is_absolute_path() or original.begins_with("//") or not FileAccess.file_exists(original) \
				or FileAccess.get_sha256(original)!=str(next.slots.data.card.get("sha256","")):
			original = ""
	_source_location = {"root":_path(),"card":original}
	next.source = _source_location.duplicate(true)
	if not _overlay:
		get_window().title = str(next.slots.data.card.get("label",next.slots.data.actor)) + "  ·  KK 试衣间"
	_busy(false)
	if not status.is_empty():
		var file := FileAccess.open(_settings_path(), FileAccess.WRITE)
		if file:
			file.store_string(JSON.stringify({"root":_path(), "tool":_tool_home, "card":_file_path(), "package":path}))
			file.close()
	if _quick:
		_close()
	print("KK_WARDROBE_READY cache=", status.get("cache", "offline"), " count=", actor.slots.data.items.size(), " actor=", actor.slots.data.actor, " pid=", OS.get_process_id(),
			" verified_ms=",Time.get_ticks_msec()-_started if not status.is_empty() else -1)


func _present(next: Actor, provisional := false) -> bool:
	var preview := FittingPanel.new()
	preview.name = "FittingRoom"
	preview.actor = next
	preview.in_game = _overlay
	preview.binding_label = str(_binding.get("target",""))
	preview.accepted.connect(_accept)
	preview.cancelled.connect(_close)
	preview.choose_source.connect(_source)
	preview.outfit_requested.connect(_request_outfit)
	add_child(preview)
	if not preview._fit:
		preview.queue_free()
		if not provisional:
			_error("模型没有完成绑定。请重新读取原卡。")
		return false
	actor = next
	panel = preview
	_form.hide()
	return true


func _accept(draft: Dictionary) -> void:
	if not _preview.is_empty() or _pid>0:
		return
	if not apply_to_runner.is_valid() or not apply_to_runner.call(actor, draft):
		panel._refresh(true)
		return
	_close()


func _source() -> void:
	if not _preview.is_empty():
		return
	_pending_draft = panel._fit.state.duplicate(true)
	panel.queue_free()
	panel = null
	_back.text = "返回试衣间"
	_details.hide()
	_status.show()
	_status.text = "重新读取角色卡会重置试穿草稿。可以直接打开上次缓存。"
	_progress.value = 0
	_form.show()
	_thumbnail()


func _back_from_form() -> void:
	if _pid > 0:
		return
	if actor:
		if _present(actor) and not _pending_draft.is_empty():
			panel._change(_pending_draft)
		_pending_draft = {}
	else:
		_close()


func _unhandled_key_input(event: InputEvent) -> void:
	if _waiting and event.is_action_pressed("ui_cancel"):
		get_viewport().set_input_as_handled()
		_dismiss_outfit()
		return
	if _form.visible and event.is_action_pressed("ui_cancel"):
		get_viewport().set_input_as_handled()
		_back_from_form()


func _close() -> void:
	if _closed:
		return
	if _overlay:
		_resume()
		get_parent().queue_free()
	else:
		get_tree().quit()


func _exit_tree() -> void:
	if _overlay and not _closed:
		_resume()


func _resume() -> void:
	_closed = true
	get_tree().paused = _previous_pause
	Input.mouse_mode = _previous_mouse
	if is_instance_valid(_previous_focus) and _previous_focus.is_inside_tree():
		_previous_focus.grab_focus()
