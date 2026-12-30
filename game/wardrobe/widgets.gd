## Small wardrobe-specific wrappers around the menu theme.
extends RefCounted

const Base := preload("res://game/ui/meet-theme.gd")
const WHITE := Base.WHITE
const INK := Base.INK
const GREY := Color("775c49")
enum Tone { LIGHT, SOFT, ACTIVE, BLUE, ACTION }


static func expand(item: Control, both := false) -> void:
	item.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	if both:
		item.size_flags_vertical = Control.SIZE_EXPAND_FILL


static func stretch(parent: Control) -> void:
	var gap := Control.new()
	expand(gap)
	parent.add_child(gap)


static func row(parent: Control, gap: int) -> HBoxContainer:
	var line := Base.row(gap)
	parent.add_child(line)
	return line


static func card(parent: Control, fill: Color, padding: int, wide: bool, gap: int) -> VBoxContainer:
	var sheet := PanelContainer.new()
	var style := Base.box(fill, Base.EDGE, padding, 13)
	if parent is CenterContainer:
		style.shadow_color = Color("68473434")
		style.shadow_size = 14
		style.shadow_offset = Vector2(0, 5)
	sheet.add_theme_stylebox_override("panel", style)
	if wide:
		expand(sheet)
	parent.add_child(sheet)
	var inside := Base.column(gap)
	sheet.add_child(inside)
	return inside


static func text(parent: Control, value: String, size: int, color := INK, middle := false) -> Label:
	var label := Base.label(value, size, color)
	if middle:
		label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	parent.add_child(label)
	return label


static func centered(parent: Control, value: String, size: int, color: Color) -> void:
	var label := text(parent, value, size, color)
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER


static func button(parent: Control, title: String, callback: Callable, tone := Tone.LIGHT,
		wide := false) -> Button:
	var item := Base.button(title, callback)
	if wide:
		expand(item)
	paint_button(item, tone)
	parent.add_child(item)
	return item


static func paint_button(item: Button, tone: Tone) -> void:
	var fill: Color = [WHITE, Base.GOLD_SOFT, Base.MINT, Base.SKY_SOFT, Color("378822")][tone]
	var edge: Color = [Base.EDGE, Color("e7c979"), Color("b7ddb0"), Color("badaef"), Color("34741d")][tone]
	var ink: Color = [INK, Color("754512"), Color("28621d"), Color("215a86"), WHITE][tone]
	var over := Color("327a1d") if tone == Tone.ACTION else fill.lerp(Color("c0e795"), .26)
	item.add_theme_stylebox_override("normal", Base.box(fill, edge, 6, 8))
	item.add_theme_stylebox_override("hover", Base.box(over, Base.ACCENT, 6, 8))
	item.add_theme_stylebox_override("pressed", Base.box(over.darkened(.05), Base.ACCENT, 6, 8))
	item.add_theme_stylebox_override("disabled", Base.box(Color("f4f0e9"), Base.EDGE, 6, 8))
	item.add_theme_stylebox_override("focus", Base.box(Color.TRANSPARENT, Color("559b2d"), 6, 8))
	for state in ["font_color", "font_hover_color", "font_pressed_color", "font_focus_color",
			"font_hover_pressed_color"]:
		item.add_theme_color_override(state, ink)
	item.add_theme_color_override("font_disabled_color", Color("847365"))
	item.custom_minimum_size.y = 38


static func pick(parent: Control, titles: Array[String], index: int, callback: Callable) -> OptionButton:
	var item := OptionButton.new()
	item.fit_to_longest_item = false
	item.clip_text = true
	item.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	item.alignment = HORIZONTAL_ALIGNMENT_LEFT
	item.custom_minimum_size.x = 155
	expand(item)
	paint_button(item, Tone.LIGHT)
	item.add_theme_constant_override("arrow_margin", 7)
	item.add_theme_color_override("icon_normal_color", Base.ACCENT)
	item.add_theme_color_override("icon_hover_color", Base.ACCENT)
	item.add_theme_color_override("icon_pressed_color", Base.ACCENT)
	for title in titles:
		item.add_item(title)
	item.select(index)
	item.item_selected.connect(callback)
	parent.add_child(item)
	var menu := item.get_popup()
	menu.add_theme_stylebox_override("panel", Base.box(WHITE, Base.EDGE, 6))
	menu.add_theme_stylebox_override("hover", Base.box(Base.LAVENDER, Base.EDGE, 3))
	menu.add_theme_color_override("font_color", INK)
	menu.add_theme_color_override("font_hover_color", Color("2a6924"))
	menu.add_theme_constant_override("v_separation", 9)
	return item
