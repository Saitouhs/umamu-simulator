## Separate preview rig. Only the explicit Apply button changes a live runner.
extends ColorRect

signal accepted(draft: Dictionary)
signal cancelled
signal choose_source
signal outfit_requested(index: int)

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
var _verifying := false
var _change_card: Button
var _keep: Button
var _recall: Button
var _preset: OptionButton
var _picks: Array[OptionButton] = []
var _toggles: Array[Button] = []
var _shoes: Array[Button] = []
var _poses: Array[Button] = []
var _note: Label
var _counts: Label
var binding_label := ""
var _apply: Button
var _cancel: Button
var _restore: Button
var _outfits: Control
var _sources: Control
var _source_button: Button
var _report: RichTextLabel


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
	var heading := UI.text(title, str(_lib.data.card.get("label",_lib.data.actor)) + "   试衣间", 23, UI.INK, true)
	heading.clip_text = true
	heading.custom_minimum_size.x = 324
	heading.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	heading.tooltip_text = heading.text
	_counts = UI.text(title,_summary(),15,UI.GREY,true)
	_counts.tooltip_text = str(_lib.data.card.get("head_guid","")) + "  " + str(_lib.data.card.get("head_version",""))
	UI.stretch(title)
	_source_button = UI.button(title,"资源来源",_toggle_sources,UI.Tone.BLUE)
	_source_button.tooltip_text = "查看此转换包使用的 MOD、版本及转入 Godot 时的处理记录"
	_change_card = UI.button(title, "更换卡片", choose_source.emit, UI.Tone.SOFT)
	_change_card.custom_minimum_size.x = 110
	_change_card.tooltip_text = "选择 KK 安装目录或更换角色卡"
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
	if not binding_label.is_empty():
		_apply.text = "确认绑定"
		_apply.tooltip_text = "应用到 "+binding_label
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


func _title(index: int) -> String:
	var title := str(_lib.data.presets[index].label)
	return title + "  ·  按需" if _lib.pending_coordinate(index)>=0 else title


func _fill_slot(slot: int, pick: OptionButton) -> void:
	pick.clear()
	for key: String in _lib.choices(slot):
		var item: Dictionary = _lib.data.items[key]
		pick.add_item(("MOD  ·  " if item.source.guid != "stock" else "") + str(item.label))
		var i := pick.item_count-1
		pick.set_item_metadata(i,key)
		pick.get_popup().set_item_tooltip(i,_source(key))


func adopt(next: Actor, draft: Dictionary) -> bool:
	# Keep the live view, pose, body and named Skin when no joints were added.
	if not _fit.adopt(next.slots,draft):
		return false
	actor = next
	_lib = next.slots
	for i in _lib.data.presets.size():
		_preset.set_item_text(i,_title(i))
	for slot in Library.N:
		_fill_slot(slot,_picks[slot])
	_counts.text = _summary()
	_recall.disabled = _lib.saved_look().is_empty()
	if _report:
		_report.clear()
		_write_sources()
	_refresh()
	return true


func _summary() -> String:
	var card: Dictionary = _lib.data.card
	var origin := "原版" if card.get("head_guid") == "stock" else str(card.head_version).strip_edges()
	if origin.is_empty():
		origin = "MOD 未标注版本"
	var text := "身高值 %d   ·   头部 %s   ·   衣柜 %d 件" % [
			roundi(float(card.sliders[0]) * 100.), origin.left(10), _lib.data.items.size()]
	if card.get("mods") != null:
		text += "   ·   %d 个 MOD" % int(card.mods)
	return text


func _controls(parent: Control) -> void:
	var form := UI.card(parent,UI.WHITE,11,true,5)
	_outfits = form.get_parent()
	var row := UI.row(form,8)
	_name(row,"预设")
	var titles: Array[String] = []
	for i in _lib.data.presets.size():
		titles.append(_title(i))
	titles.append("自选搭配")
	_preset = UI.pick(row,titles,0,_choose_preset)
	_preset.set_item_disabled(titles.size()-1,true)
	_preset.custom_minimum_size.y = 40
	UI.paint_button(_preset,UI.Tone.SOFT)
	for slot in Library.N:
		var line := UI.row(form,8)
		_name(line,_lib.data.slots[slot])
		var pick := UI.pick(line,[""],0,_choose_item.bind(slot))
		pick.custom_minimum_size.y = 38
		pick.add_theme_font_size_override("font_size",16)
		_fill_slot(slot,pick)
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


func _toggle_sources() -> void:
	if not _sources:
		# Build details lazily. The loaded receipt belongs to this exact cache
		# entry and remains valid when the original PNG has moved.
		var view := UI.card(_outfits.get_parent(),UI.WHITE,16,true,10)
		_sources = view.get_parent()
		_sources.custom_minimum_size.y = _outfits.size.y
		UI.text(view,"本次转换使用的资源",20,UI.INK)
		_report = RichTextLabel.new()
		_report.selection_enabled = true
		_report.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_report.add_theme_color_override("default_color",UI.GREY)
		_report.add_theme_font_size_override("normal_font_size",16)
		_report.add_theme_constant_override("line_separation",5)
		UI.expand(_report,true)
		view.add_child(_report)
		_write_sources()
	_outfits.visible = not _outfits.visible
	_sources.visible = not _outfits.visible
	_source_button.text = "资源来源" if _outfits.visible else "返回换装"
	if _fit:
		_refresh()


func _section(text: String) -> void:
	_report.push_color(UI.INK)
	_report.add_text(text + "\n")
	_report.pop()


func _write_sources() -> void:
	var card: Dictionary = _lib.data.card
	var notes: Array = card.get("notes",[])
	var guids := actor.packages.keys()
	guids.sort()
	var head := str(card.get("head_guid",""))
	var body := str(card.get("body_guid",""))
	_section("头部与身体")
	_report.add_text("头部  ·  " + ("KK 原版" if head=="stock" else head) + "\n")
	_report.add_text("身体  ·  " + ("KK 原版" if body in ["stock-f","stock-m"] else body) + "\n\n")
	_section("转换提示  ·  %d 项" % notes.size())
	if notes.is_empty():
		_report.add_text("没有额外提示。光照、表情和动态效果仍会与 KK 有差异。\n")
	for line: Variant in notes:
		_report.add_text("•  " + str(line) + "\n")
	_section("\n已加载的 MOD  ·  %d 个" % guids.size())
	if guids.is_empty():
		_report.add_text("本次转换没有使用外部 zipmod。")
	for guid: String in guids:
		var pack: Dictionary = actor.packages[guid]
		var label := str(pack.get("label",guid))
		# add_text treats manifest strings literally, including brackets.
		var version := str(pack.get("version","")).strip_edges()
		_section(label + "    " + ("未标注版本" if version.is_empty() else version))
		if label!=guid:
			_report.add_text(guid + "\n")
		_report.newline()


func _name(row: Control, title: String) -> void:
	var label := UI.text(row,title,16,UI.INK,true)
	label.custom_minimum_size.x = 86


func _source(key: String) -> String:
	var item: Dictionary = _lib.data.items[key]
	var src: Dictionary = item.source
	return "%s\n%s  ·  %d / %d" % [item.label,src.guid,src.category,src.id]


func set_verifying(value: bool) -> void:
	_verifying = value
	_apply.disabled = value
	_keep.disabled = value
	_change_card.disabled = value
	_refresh()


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
	var notes: Variant = _lib.data.card.get("notes",[])
	_note.tooltip_text = ""
	if notes is Array and not notes.is_empty():
		_note.tooltip_text = "\n".join(notes)
		_note.text = "转换提示  ·  " + str(notes[0])
		if notes.size()>1:
			_note.text += "  （共 %d 项，悬停查看）" % notes.size()
	if _sources and _sources.visible:
		_note.text = "选中文字可复制   ·   Esc 返回换装"
		_note.tooltip_text = ""
	if _verifying:
		_note.text = "缓存预览  ·  正在核对原卡和 MOD，可先试穿"
		_note.tooltip_text = "核对通过后可以保存或绑定。源文件有变化时会重新加载。"
	if failed:
		_note.text = "部件校验失败，保留原搭配。"
	_note.add_theme_color_override("font_color",Color("ae3855") if failed else UI.GREY)


func _change(draft: Dictionary) -> void:
	if _fit:
		_refresh(not _fit.apply(draft))


func _choose_preset(index: int) -> void:
	if index >= 0 and index < _lib.data.presets.size():
		if _lib.pending_coordinate(index) >= 0:
			_refresh()
			if _verifying:
				_note.text = "此搭配需要转换，请等原卡和 MOD 核对完成。"
				return
			outfit_requested.emit(index)
		else:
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
	if _verifying or not _fit:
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
	if _verifying or not _fit or not _lib.valid(_fit.state):
		return
	if in_game:
		accepted.emit(_fit.state.duplicate(true))
	else:
		_save()


func _unhandled_key_input(event: InputEvent) -> void:
	if not is_visible_in_tree() or not event is InputEventKey or event.echo or not event.pressed:
		return
	if _sources and _sources.visible and event.physical_keycode in [KEY_ESCAPE,KEY_0,KEY_J]:
		_toggle_sources()
		if event.physical_keycode == KEY_ESCAPE:
			get_viewport().set_input_as_handled()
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
