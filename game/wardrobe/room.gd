## Standalone fitting room or modal overlay. No scene changes or map imports.
extends ColorRect

const Actor := preload("res://game/wardrobe/actor.gd")
const UI := preload("res://game/wardrobe/widgets.gd")
const FittingPanel := preload("res://game/wardrobe/slots/panel.gd")
const Library := preload("res://game/wardrobe/slots/library.gd")
const TARGET := "UserData/chara/female/LOCAL_Koikatu_F_20261219141207208_UMA 1003_09_h00.png"
const SETTINGS := "user://kk-wardrobe-source.json"

var actor: Actor
var apply_to_runner: Callable
var panel: FittingPanel
var _form := CenterContainer.new()
var _folder := LineEdit.new()
var _extra := CheckBox.new()
var _image := TextureRect.new()
var _status := Label.new()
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
var _poll := 0.
var _started := 0
var _previous_mouse: Input.MouseMode
var _previous_pause := false
var _previous_focus: Control
var _overlay := false
var _closed := false

static func show_over(parent: Node, active: Actor, apply: Callable) -> void:
	var layer := CanvasLayer.new()
	layer.name = "LocalWardrobe"
	layer.layer = 60
	layer.process_mode = Node.PROCESS_MODE_ALWAYS
	parent.add_child(layer)
	var room := new()
	room.name = "Wardrobe"
	room.apply_to_runner = apply
	room.actor = active
	layer.add_child(room)


static func _option(name: String, fallback := "") -> String:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with(name + "="):
			return arg.substr(name.length() + 1)
	return fallback


func _ready() -> void:
	_overlay = apply_to_runner.is_valid()
	if _overlay:
		_previous_pause = get_tree().paused
		_previous_mouse = Input.mouse_mode
		_previous_focus = get_viewport().gui_get_focus_owner()
		get_tree().paused = true
	else:
		get_window().title = "1003  ·  KK 试衣间"
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	theme = UI.Base.make()
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	color = UI.Base.SCRIM if _overlay else Color("e3f2dd")
	var config := Library._read(SETTINGS)
	var data := OS.get_environment("KK_WARDROBE_DATA")
	if data.is_empty():
		data = ProjectSettings.globalize_path("res://../LocalData").simplify_path()
	_cache_dir = data.path_join("KKCard1003")
	var root := _option("--kk-root", str(config.get("root", OS.get_environment("KK_ROOT"))))
	var offline := _option("--kk-package")
	_folder.text = root
	_extra.button_pressed = config.get("extra", true) and "--card-only" not in OS.get_cmdline_user_args()
	_package_path = offline if not offline.is_empty() else str(config.get("package", ""))
	_build_form()
	if actor:
		_present(actor)
	elif "--kk-select" in OS.get_cmdline_user_args():
		_thumbnail()
	elif not offline.is_empty():
		_open_package(offline)
	elif not _folder.text.is_empty():
		_import()
	elif not _offline.disabled:
		_open_package(_package_path)


func _build_form() -> void:
	add_child(_form)
	_form.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var sheet := UI.card(_form, UI.WHITE, 25, false, 17)
	sheet.custom_minimum_size.x = 798
	var title := UI.row(sheet, 10)
	UI.text(title, "1003   读取角色卡", 24, UI.INK, true)
	UI.stretch(title)
	UI.text(title, "本机转换    /    7 套原卡搭配", 15, UI.GREY, true)
	var sides := UI.row(sheet, 22)
	var picture := UI.card(sides, Color("eff7fd"), 6, false, 0)
	_image.custom_minimum_size = Vector2(164, 229)
	_image.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_image.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	picture.add_child(_image)
	var form := UI.Base.column(10)
	UI.expand(form)
	sides.add_child(form)
	UI.text(form, "恋活安装目录", 17, UI.INK)
	var line := UI.row(form, 8)
	_folder.placeholder_text = "选择包含 abdata、mods 和 UserData 的目录"
	_folder.text_submitted.connect(func(_text: String): _import())
	_folder.text_changed.connect(func(_text: String): _image.texture = null)
	_folder.focus_exited.connect(_thumbnail)
	UI.expand(_folder)
	line.add_child(_folder)
	_browse = UI.button(line, "浏览…", _choose, UI.Tone.SOFT)
	_browse.custom_minimum_size.x = 96
	var file := UI.text(form, TARGET.get_file(), 14, UI.GREY)
	file.clip_text = true
	file.tooltip_text = TARGET
	_extra.text = "合并本机已转换的额外衣物"
	for state in ["font_color", "font_pressed_color", "font_hover_color", "font_hover_pressed_color"]:
		_extra.add_theme_color_override(state, UI.INK)
	form.add_child(_extra)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(480, 50)
	_status.text = "选好目录后读取角色卡。首次转换需要本机的转换环境，后续优先使用缓存。"
	form.add_child(_status)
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
	_picker.title = "选择恋活安装目录"
	_picker.dir_selected.connect(func(path: String):
		_folder.text = path
		_thumbnail())
	add_child(_picker)
	_busy(false)


func _path() -> String:
	return _folder.text.strip_edges().trim_prefix('"').trim_suffix('"').replace("\\", "/").simplify_path()


func _choose() -> void:
	var path := _path()
	if not path.is_empty() and not path.begins_with("//") and DirAccess.dir_exists_absolute(path):
		_picker.current_dir = path
	_picker.popup_centered_ratio(.78)


func _thumbnail() -> void:
	_image.texture = null
	var root := _path()
	if not root.is_absolute_path() or root.begins_with("//"):
		return
	var path := root.path_join(TARGET)
	if FileAccess.file_exists(path) and FileAccess.get_sha256(path) == Actor.CARD_SHA:
		var picture := Image.new()
		if picture.load_png_from_buffer(FileAccess.get_file_as_bytes(path)) == OK:
			_image.texture = ImageTexture.create_from_image(picture)


func _busy(value: bool) -> void:
	_start.disabled = value
	_browse.disabled = value
	_extra.disabled = value
	_back.disabled = value
	_folder.editable = not value
	_offline.disabled = value or _package_path.is_empty() or not FileAccess.file_exists(
			_package_path.path_join("receipt.json"))


func _error(message: String) -> void:
	_pid = -1
	_status.add_theme_color_override("font_color", Color("a7294e"))
	_status.text = message
	_progress.value = 0
	_busy(false)


func _import() -> void:
	if _pid > 0:
		return
	_thumbnail()
	if not _image.texture:
		_error("此目录下没有找到指定的 1003 原卡，或卡片内容已变化。")
		return
	var python := OS.get_environment("KK_PYTHON")
	if python.is_empty():
		python = "C:/Program Files/Python313/pythonw.exe"
	var script := ProjectSettings.globalize_path("res://tools/kk_wardrobe/read_card.py")
	if not FileAccess.file_exists(python) or not FileAccess.file_exists(script):
		_error("找不到读卡工具。请配置 KK_PYTHON，或直接打开上次缓存。")
		return
	_ticket = Crypto.new().generate_random_bytes(8).hex_encode()
	var flags := PackedStringArray(["-B", "-X", "utf8", script, "--ticket", _ticket, "--kk-root", _path()])
	if not _extra.button_pressed:
		flags.append("--card-only")
	for flag in ["--rebuild", "--reindex"]:
		if flag in OS.get_cmdline_user_args():
			flags.append(flag)
	_started = Time.get_ticks_msec()
	_pid = OS.create_process(python, flags, false)
	if _pid <= 0:
		_error("无法启动本机读卡工具。")
		return
	_busy(true)
	_progress.value = 1
	_status.add_theme_color_override("font_color", UI.GREY)
	_status.text = "正在读取原卡…"


func _process(delta: float) -> void:
	if _pid <= 0:
		return
	_poll -= delta
	if _poll > 0.:
		return
	_poll = .12
	var status := Library._read(_cache_dir.path_join("Status").path_join(_ticket + ".json"))
	if status.get("ticket") == _ticket:
		_progress.value = float(status.get("percent", 0))
		_status.text = "%s  ·  %.1f 秒" % [status.get("message", ""), (Time.get_ticks_msec() - _started) * .001]
		if status.get("state") == "error":
			_error(status.message)
			return
		if status.get("state") == "ready":
			var id := str(status.get("id", ""))
			if id.length() != 16 or not id.is_valid_hex_number(false):
				_error("缓存编号无效。")
				return
			_pid = -1
			_open_package(_cache_dir.path_join("Packages").path_join(id), status)
			return
	if not OS.is_process_running(_pid) and Time.get_ticks_msec() - _started > 1500:
		_error("读卡进程已退出。请检查本机 Python 环境或打开缓存。")


func _open_package(path: String, status: Dictionary = {}) -> void:
	var next := Actor.new()
	if not next.open_package(path, status):
		_error("缓存未通过校验，原搭配未更改。请重新读取角色卡。")
		return
	if not _present(next):
		return
	_package_path = path
	_busy(false)
	if not status.is_empty():
		var file := FileAccess.open(SETTINGS, FileAccess.WRITE)
		if file:
			file.store_string(JSON.stringify({"root": _path(), "extra": _extra.button_pressed, "package": path}))
			file.close()
	print("KK_WARDROBE_READY cache=", status.get("cache", "offline"), " count=", actor.slots.data.items.size())


func _present(next: Actor) -> bool:
	var preview := FittingPanel.new()
	preview.name = "FittingRoom"
	preview.actor = next
	preview.in_game = _overlay
	preview.accepted.connect(_accept)
	preview.cancelled.connect(_close)
	preview.choose_source.connect(_source)
	add_child(preview)
	if not preview._fit:
		preview.queue_free()
		_error("模型没有完成绑定。请重新读取原卡。")
		return false
	actor = next
	panel = preview
	_form.hide()
	return true


func _accept(draft: Dictionary) -> void:
	if not apply_to_runner.is_valid() or not apply_to_runner.call(actor, draft):
		panel._refresh(true)
		return
	_close()


func _source() -> void:
	_pending_draft = panel._fit.state.duplicate(true)
	panel.queue_free()
	panel = null
	_back.text = "返回试衣间"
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
