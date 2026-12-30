## Separate preview rig. Only the explicit Apply button changes a live runner.
extends ColorRect

signal accepted(draft: Dictionary)
signal cancelled
signal choose_source

const Actor := preload("res://game/wardrobe/actor.gd")
const UI := preload("res://game/wardrobe/widgets.gd")
const DetailView := preload("res://game/wardrobe/slots/detail_view.gd")
const Library := preload("res://game/wardrobe/slots/library.gd")
const Fitting := preload("res://game/wardrobe/slots/fitting.gd")

var actor: Actor
var in_game := false
var _lib: Library
var _fit: Fitting
var _view: DetailView
var _image: TextureRect
var _keep: Button
var _recall: Button
var _preset: OptionButton
var _picks: Array[OptionButton] = []
var _toggles: Array[Button] = []
var _shoes: Array[Button] = []
var _poses: Array[Button] = []
var _note: Label
var _apply: Button
var _cancel: Button
var _restore: Button


func _ready() -> void:
	_lib = actor.slots
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	color = Color.TRANSPARENT
	var center := CenterContainer.new()
	add_child(center)
	center.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var sheet := UI.card(center, UI.WHITE, 16, false, 11)
	sheet.custom_minimum_size = Vector2(980, 600)
	var title := UI.row(sheet, 13)
	UI.text(title, str(_lib.data.actor).get_slice("_",0) + "   试衣间", 25, UI.INK, true)
	var card: Dictionary = _lib.data.card
	UI.text(title, "原卡身高值 %d    ·    头部 %s    ·    衣柜 %d 件" % [
			roundi(float(card.sliders[0]) * 100.), card.head_version, _lib.data.items.size()], 15, UI.GREY, true)
	UI.stretch(title)
	var source := UI.button(title, "更换卡片", choose_source.emit, UI.Tone.SOFT)
	source.custom_minimum_size.x = 110
	source.tooltip_text = "选择 MOD 目录或更换 KK 角色卡"
	var sides := UI.row(sheet, 13)
	UI.expand(sides, true)
	_preview(sides)
	_controls(sides)
	var footer := UI.row(sheet, 10)
	_note = UI.text(footer, "", 15, UI.GREY, true)
	_note.clip_text = true
	UI.expand(_note)
	_restore = UI.button(footer, "还原", _restore_draft)
	_restore.custom_minimum_size.x = 94
	_cancel = UI.button(footer, "取消" if in_game else "退出", cancelled.emit)
	_cancel.custom_minimum_size.x = 94
	_apply = UI.button(footer, "应用到角色" if in_game else "保存搭配", _commit, UI.Tone.ACTION)
	_apply.custom_minimum_size.x = 154
	var candidate := actor.instantiate()
	if not candidate or not _view.show_model(candidate):
		_note.text = "预览加载失败。请检查本地衣柜。"
		_apply.disabled = true
		_restore.disabled = true
		return
	_fit = candidate.get_meta(&"kk_slots")
	_refresh()
	print("KK_SLOT_PANEL choices=", _lib.data.items.size(), " slots=", _picks.size())


func _preview(parent: Control) -> void:
	var stage := UI.card(parent,Color("eff7fd"),9,false,5)
	stage.custom_minimum_size.x = 327
	var image := TextureRect.new()
	image.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	image.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	image.mouse_default_cursor_shape = CURSOR_DRAG
	image.gui_input.connect(_drag)
	_image = image
	UI.expand(image,true)
	stage.add_child(image)
	_view = DetailView.new()
	image.add_child(_view)
	_view.size = Vector2i(640,840)
	image.texture = _view.get_texture()
	UI.centered(stage,"拖动旋转  ·  滚轮缩放  ·  双击复位",14,UI.GREY)
	var poses := UI.row(stage,6)
	for i in 3:
		var title: String = ["站立","步行","跑步"][i]
		var button := UI.button(poses,title,_pose.bind(i),UI.Tone.ACTIVE if i == 0 else UI.Tone.LIGHT,true)
		button.custom_minimum_size.y = 38
		_poses.append(button)


func _controls(parent: Control) -> void:
	var form := UI.card(parent,UI.WHITE,11,true,5)
	var row := UI.row(form,8)
	_name(row,"预设")
	var titles: Array[String] = []
	for preset: Dictionary in _lib.data.presets:
		titles.append(preset.label)
	titles.append("自选搭配")
	_preset = UI.pick(row,titles,0,_choose_preset)
	_preset.set_item_disabled(titles.size()-1,true)
	_preset.custom_minimum_size.y = 40
	UI.paint_button(_preset,UI.Tone.SOFT)
	for slot in Library.N:
		var line := UI.row(form,8)
		_name(line,_lib.data.slots[slot])
		var keys := _lib.choices(slot)
		var names: Array[String] = []
		for k: String in keys:
			var item: Dictionary = _lib.data.items[k]
			names.append(("MOD  ·  " if item.source.guid != "stock" else "") + str(item.label))
		var pick := UI.pick(line,names,0,_choose_item.bind(slot))
		pick.custom_minimum_size.y = 38
		pick.add_theme_font_size_override("font_size",16)
		for i in keys.size():
			pick.set_item_metadata(i,keys[i])
			pick.get_popup().set_item_tooltip(i,_source(keys[i]))
		_picks.append(pick)
		if slot >= 7:
			var shoe := UI.button(line,"切换",_shoe.bind(slot),UI.Tone.LIGHT)
			shoe.custom_minimum_size = Vector2(80,38)
			_shoes.append(shoe)
		var toggle := UI.button(line,"显示",_toggle.bind(slot),UI.Tone.ACTIVE)
		toggle.custom_minimum_size = Vector2(96,38)
		_toggles.append(toggle)
	var saved := UI.row(form,8)
	_name(saved,"我的搭配")
	UI.stretch(saved)
	_keep = UI.button(saved,"保存当前搭配",_save,UI.Tone.SOFT)
	_recall = UI.button(saved,"试穿已保存",_recall_draft,UI.Tone.LIGHT)
	_keep.visible = in_game
	_keep.custom_minimum_size = Vector2(151,36)
	_recall.custom_minimum_size = Vector2(143,36)
	_recall.disabled = _lib.saved_look().is_empty()
	_keep.tooltip_text = "每张原卡单独保存一套搭配。"


func _name(row: Control, title: String) -> void:
	var label := UI.text(row,title,16,UI.INK,true)
	label.custom_minimum_size.x = 86


func _source(key: String) -> String:
	var item: Dictionary = _lib.data.items[key]
	var src: Dictionary = item.source
	return "%s\n%s  ·  %d / %d" % [item.label,src.guid,src.category,src.id]


func _refresh(failed := false) -> void:
	var draft := _fit.state
	var display := _fit.shown
	_preset.select(int(draft.preset) if draft.preset >= 0 else _lib.data.presets.size())
	for slot in Library.N:
		var pick := _picks[slot]
		for index in pick.item_count:
			if pick.get_item_metadata(index) == draft.items[slot]:
				pick.select(index)
				break
		pick.tooltip_text = _source(draft.items[slot])
		var button := _toggles[slot]
		var hidden := bool(int(draft.hidden) & (1<<slot))
		var blocked: String = display.blocked.get(slot,"")
		button.text = "已隐藏" if hidden else (blocked if not blocked.is_empty() else "显示中")
		button.tooltip_text = "点按显示该槽位" if hidden else "点按隐藏该槽位，保留已选部件"
		if not blocked.is_empty():
			button.tooltip_text += "\n当前被其他衣物覆盖"
		if slot >= 7:
			var active: bool = draft.shoe == slot
			var shoe := _shoes[slot-7]
			shoe.text = "使用中" if active else "切换"
			UI.paint_button(shoe,UI.Tone.BLUE if active else UI.Tone.LIGHT)
			if not active and not hidden:
				button.text = "待用"
		UI.paint_button(button,UI.Tone.ACTIVE if int(display.visible) & (1<<slot) else UI.Tone.LIGHT)
		button.add_theme_font_size_override("font_size",15)
		button.accessibility_name = _lib.data.slots[slot] + " " + button.text
	_note.text = "J 切换预设   ·   0 默认校服   ·   Esc 取消" if in_game else "J 切换预设   ·   0 默认校服   ·   Esc 退出"
	if display.blocked.has(1):
		_note.text = "这件上衣自带裙装。换回分体上衣后恢复下装。"
	if int(draft.hidden) & 1 or (int(draft.hidden) & 2 and not display.blocked.has(1)):
		_note.text = "隐藏外衣时保留运动打底。"
	if failed:
		_note.text = "部件校验失败，保留原搭配。"
	_note.add_theme_color_override("font_color",Color("ae3855") if failed else UI.GREY)


func _change(draft: Dictionary) -> void:
	if _fit:
		_refresh(not _fit.apply(draft))


func _choose_preset(index: int) -> void:
	if index >= 0 and index < _lib.data.presets.size():
		_change(_lib.preset(index))


func _choose_item(index: int, slot: int) -> void:
	if not _fit:
		return
	var draft := _fit.state.duplicate(true)
	draft.preset = -1
	draft.items[slot] = _picks[slot].get_item_metadata(index)
	draft.hidden = int(draft.hidden) & ~(1<<slot)
	if slot >= 7:
		draft.shoe = slot
	_change(draft)


func _toggle(slot: int) -> void:
	if not _fit:
		return
	var draft := _fit.state.duplicate(true)
	draft.preset = -1
	draft.hidden = int(draft.hidden) ^ (1<<slot)
	_change(draft)


func _shoe(slot: int) -> void:
	if not _fit:
		return
	var draft := _fit.state.duplicate(true)
	draft.preset = -1
	draft.shoe = slot
	_change(draft)


func _pose(index: int) -> void:
	_view.motion(index)
	for j in _poses.size():
		UI.paint_button(_poses[j],UI.Tone.ACTIVE if j == index else UI.Tone.LIGHT)


func _drag(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed:
		if event.double_click and event.button_index == MOUSE_BUTTON_LEFT:
			_view.reset()
		elif event.button_index in [MOUSE_BUTTON_WHEEL_UP,MOUSE_BUTTON_WHEEL_DOWN]:
			_view.zoom(event.button_index == MOUSE_BUTTON_WHEEL_UP,event.position.y/_image.size.y)
			_image.accept_event()
	if event is InputEventMouseMotion and event.button_mask & MOUSE_BUTTON_MASK_LEFT:
		_view.rotate_model(event.relative.x)


func _save() -> void:
	if not _fit:
		return
	if _lib.save_look(_fit.state):
		_recall.disabled = false
		_note.text = "已存到本机，点击「试穿已保存」可重新穿上。"
	else:
		_note.text = "保存失败。当前搭配仍然可用。"


func _recall_draft() -> void:
	var saved := _lib.saved_look()
	if not saved.is_empty():
		_change(saved)
	else:
		_note.text = "这份搭配中的部件已不在衣柜中。"


func _restore_draft() -> void:
	_change(_lib.current)


func _commit() -> void:
	if not _fit or not _lib.valid(_fit.state):
		return
	if in_game:
		accepted.emit(_fit.state.duplicate(true))
	else:
		_save()


func _unhandled_key_input(event: InputEvent) -> void:
	if not is_visible_in_tree() or not event is InputEventKey or event.echo or not event.pressed:
		return
	match event.physical_keycode:
		KEY_ESCAPE:
			cancelled.emit()
		KEY_0:
			_choose_preset(0)
		KEY_J:
			if _fit and not event.ctrl_pressed:
				_choose_preset(wrapi(int(_fit.state.preset) + (-1 if event.shift_pressed else 1), 0, _lib.data.presets.size()))
		_:
			return
	get_viewport().set_input_as_handled()
