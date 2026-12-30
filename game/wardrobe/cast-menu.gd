## Local role bindings. Opening the picker, previewing, and cancelling are read-only.
extends ColorRect

const Registry := preload("res://game/wardrobe/bindings.gd")
const Lineup := preload("res://game/race/race-lineup.gd")
const Roster := preload("res://game/ui/character-roster.gd")
const Wardrobe := preload("res://game/wardrobe/room.gd")
const UI := preload("res://game/wardrobe/widgets.gd")
const Session := preload("res://game/app/game-session.gd")

var player: Node
var _paused := false
var _mouse := Input.MOUSE_MODE_VISIBLE
var _closed := false
var _list := ItemList.new()
var _search := LineEdit.new()
var _mode := OptionButton.new()
var _name := LineEdit.new()
var _target: Label
var _status: Label
var _card: Label
var _picture := TextureRect.new()
var _notes: Label
var _pick: Button
var _clear: Button
var _play: Button
var _chosen := ""
var _adding := false
var _confirm := false
var _room: WeakRef


static func open(runner: Node) -> void:
	if runner.get_node_or_null("LocalCast") != null:
		return
	var layer := CanvasLayer.new()
	layer.name = "LocalCast"
	layer.layer = 59
	layer.process_mode = Node.PROCESS_MODE_ALWAYS
	runner.add_child(layer)
	var menu := new()
	menu.name = "CardBindings"
	menu.player = runner
	layer.add_child(menu)


func _ready() -> void:
	_paused = get_tree().paused
	_mouse = Input.mouse_mode
	get_tree().paused = true
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	theme = UI.Base.make()
	color = UI.Base.SCRIM
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var center := CenterContainer.new()
	add_child(center)
	center.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	var sheet := UI.card(center,UI.WHITE,22,false,14)
	sheet.custom_minimum_size = Vector2(910,538)
	var header := UI.row(sheet,12)
	UI.text(header,"角色与 NPC",27,UI.INK,true)
	UI.text(header,"本地角色卡绑定",17,UI.GREY,true)
	UI.stretch(header)
	UI.button(header,"新增角色",_new.bind(false),UI.Tone.SOFT)
	UI.button(header,"新增 NPC",_new.bind(true),UI.Tone.SOFT)
	var body := UI.row(sheet,16)
	UI.expand(body,true)
	var left := UI.Base.column(10)
	body.add_child(left)
	left.custom_minimum_size.x = 388
	var filters := UI.row(left,8)
	for label in ["全部","可选角色","校园 NPC","比赛对手","已绑定"]:
		_mode.add_item(label)
	_mode.item_selected.connect(func(_index: int): _refresh())
	filters.add_child(_mode)
	_search.placeholder_text = "按角色名或卡名查找"
	_search.text_changed.connect(func(_value: String): _refresh())
	UI.expand(_search)
	filters.add_child(_search)
	_list.custom_minimum_size.y = 318
	_list.add_theme_font_size_override("font_size",17)
	_list.add_theme_constant_override("v_separation",9)
	_list.item_selected.connect(_select)
	_list.item_activated.connect(func(index: int): _select(index); _choose_card())
	UI.expand(_list,true)
	left.add_child(_list)
	var right := UI.card(body,Color("eff7fd"),18,true,13)
	_target = UI.text(right,"",23,UI.INK)
	_target.clip_text = true
	_name.placeholder_text = "角色名，可留空沿用卡名"
	_name.max_length = 48
	right.add_child(_name)
	_card = UI.text(right,"",18)
	_card.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var details := UI.row(right,12)
	UI.expand(details,true)
	_picture.custom_minimum_size = Vector2(108,144)
	_picture.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_picture.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	details.add_child(_picture)
	_notes = UI.text(details,"",16,UI.GREY)
	_notes.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	UI.expand(_notes,true)
	_pick = UI.button(right,"选择 KK 角色卡",_choose_card,UI.Tone.ACTION,true)
	_pick.custom_minimum_size.y = 44
	var ops := UI.row(right,9)
	_play = UI.button(ops,"切换操控",_switch,UI.Tone.SOFT,true)
	_clear = UI.button(ops,"解除绑定",_remove,UI.Tone.LIGHT,true)
	var foot := UI.row(sheet,14)
	_status = UI.text(foot,"选择对象后读卡，在试衣间确认应用。Esc 返回游戏。",15,UI.GREY,true)
	_status.clip_text = true
	UI.expand(_status)
	UI.button(foot,"返回游戏",_close,UI.Tone.BLUE)
	_refresh(Registry.identity(player.roster_path()))
	if not Registry.error().is_empty():
		_status.text = Registry.error()


func _add(key: String, title: String, kind: int, selected: String) -> void:
	var record := Registry.lookup(key)
	var text := str(["","角色  /  ","校园  /  ","比赛  /  "][kind]) + title
	var match_text := text + " " + str(record.get("card_name",""))
	var query := _search.text.strip_edges()
	if not query.is_empty() and not (match_text+" "+key).containsn(query):
		return
	if (_mode.selected in [1,2,3] and _mode.selected!=kind) or (_mode.selected==4 and record.is_empty()):
		return
	if not record.is_empty():
		text += "    ·  已绑定"
	var index := _list.add_item(text)
	_list.set_item_metadata(index,{"key":key,"name":title})
	_list.set_item_tooltip(index,match_text)
	if key == selected:
		_list.select(index)


func _refresh(key := "") -> void:
	_list.clear()
	_add(Registry.PROXY,"默认玩家",1,key)
	var roles := Roster.bindable()
	for path in roles:
		_add(path,Roster.display_name(path),1,key)
	var seen := {}
	for group in get_tree().get_nodes_in_group(&"kk_populations"):
		for resident in group.residents:
			var local: bool = resident.path.begins_with(Registry.RESIDENT)
			_add(resident.path if local else Registry.NPC + resident.identity,resident.title,2,key)
			seen[resident.identity] = true
		for path in roles:
			var id: String = group._identity(path)
			if not seen.has(id):
				_add(Registry.NPC+id,Roster.display_name(path),2,key)
				seen[id] = true
	for path in roles:
		_add(Registry.rival(path),Roster.display_name(path),3,key)
	for i in Lineup.RIVALS:
		_add(Registry.rival("",i+1),"学院选手 %d" % (i+1),3,key)
	if not _list.item_count:
		_chosen = ""
		_target.text = "没有匹配的对象"
		_notes.text = "可以清空筛选或新增角色。"
		_card.text = ""
		_picture.hide()
		_clear.disabled = true
		_play.disabled = true
		_pick.disabled = true
		_name.hide()
		return
	if not _list.is_anything_selected():
		_list.select(0)
	_select(_list.get_selected_items()[0])
	_list.ensure_current_is_visible()


func _select(index: int) -> void:
	var row: Dictionary = _list.get_item_metadata(index)
	_chosen = row.key
	_adding = false
	_target.text = row.name
	_name.text = row.name
	_describe()


func _new(npc: bool) -> void:
	_list.deselect_all()
	_adding = true
	_chosen = Registry.create_key(npc)
	_target.text = "新增校园 NPC" if npc else "新增可选角色"
	_name.text = ""
	_describe()
	_name.grab_focus()


func _describe() -> void:
	_confirm = false
	var record := Registry.lookup(_chosen)
	var npc := _chosen.begins_with(Registry.NPC) or _chosen.begins_with(Registry.RESIDENT)
	var rival := _chosen.begins_with(Registry.RIVAL)
	var original := _chosen.begins_with(Roster.MODEL_FOLDER+"/") and ResourceLoader.exists(_chosen,"PackedScene")
	var source: Dictionary = record.get("source",{})
	var previous := str(source.get("card",""))
	_picture.texture = Wardrobe.thumbnail(previous,str(record.get("sha",""))) if not previous.is_empty() else null
	_picture.visible = _picture.texture!=null
	_picture.tooltip_text = previous
	_name.visible = Registry.local_path(_chosen)
	_card.text = "尚未单独指定角色卡" if record.is_empty() else "当前卡片  ·  "+str(record.get("card_name",""))
	_notes.text = "可从 Tab 角色列表选择。没有单独绑定的同名校园 NPC 会使用该角色的外观。"
	if rival:
		_notes.text = "仅在这名选手作为比赛对手时使用。沿用原来的能力、跑法和参赛名。"
	elif npc:
		_notes.text = "仅用于此校园 NPC。即使当前不在附近，下次进入加载范围也会换上指定外观。"
	elif _chosen == Registry.PROXY:
		_notes.text = "用于选择默认玩家时的外观。Ctrl + J 可临时试穿，绑定保存在本机。"
	elif record.is_empty() and not original and not _adding:
		_notes.text = "本机没有该角色的原始模型。绑定后即可在 Tab 列表中选择，原角色的能力和身份不变。"
	if not previous.is_empty() and not _picture.texture:
		_notes.text = "原卡已变更、移动或无法读取，当前仍使用上次绑定的缓存。可重新选卡更新。"
	if not record.is_empty() and not FileAccess.file_exists(str(record.package).path_join("receipt.json")):
		_notes.text = "本地缓存已移动或删除。请重新读取原卡，确认后再更新绑定。"
	_pick.text = "选择 KK 角色卡" if record.is_empty() else "试穿或更换角色卡"
	_pick.disabled = not Registry.error().is_empty()
	_clear.disabled = record.is_empty()
	_clear.text = "移除本地角色" if Registry.local_path(_chosen) else "解除绑定"
	_play.disabled = npc or rival or _adding or (_chosen!=Registry.PROXY and not original and record.is_empty())


func _switch() -> void:
	if _play.disabled:
		return
	var path := "" if _chosen == Registry.PROXY else _chosen
	if not player.change_character(path,true):
		_status.text = "无法加载该角色，请重新读卡。"
		return
	Session.character_path = path
	Session.character_selected = true
	_close()


func _choose_card() -> void:
	if _chosen.is_empty() or _pick.disabled:
		return
	var active := Registry.restore(_chosen)
	var previous := Registry.lookup(_chosen)
	var context := {"target":_target.text,"source":previous.get("source",{}),"package":previous.get("package","")}
	var picker := Wardrobe.show_over(player,active,_accept,context)
	_room = weakref(picker)
	hide()
	picker.tree_exited.connect(_back,CONNECT_ONE_SHOT)


func _back() -> void:
	_room = null
	if not _closed:
		show()


func _accept(actor: RefCounted, draft: Dictionary) -> bool:
	var before := Registry.snapshot()
	var picker: Variant = _room.get_ref() if _room else null
	var source: Dictionary = picker.source_descriptor() if picker else {}
	if not Registry.assign(_chosen,actor,draft,_name.text,source):
		_status.text = "保存失败，请检查本机绑定文件是否可写。"
		return false
	if not _notify_change(false):
		_status.text = "新模型无法绑定，已保留上次选择。" if Registry.rollback(before) else "新模型无法绑定，请检查本机绑定文件。"
		return false
	_status.text = "已绑定  ·  " + Registry.lookup(_chosen).label + "    /    " + str(actor.slots.data.card.get("label",actor.slots.data.actor))
	_reset_filters()
	return true


func _reset_filters() -> void:
	_mode.select(0)
	_search.text = ""
	_refresh(_chosen)


func _notify_change(removing: bool) -> bool:
	var path := "" if _chosen==Registry.PROXY else _chosen
	if player.roster_path() == path:
		var fallback := removing and not path.is_empty() and (Registry.local_path(path) or not ResourceLoader.exists(path,"PackedScene"))
		if not player.change_character("" if fallback else path,true):
			return false
		if fallback:
			Session.character_path = ""
			Session.character_selected = true
	for group in get_tree().get_nodes_in_group(&"kk_populations"):
		group.sync_cast(_chosen)
	var portraits := get_tree().root.get_node_or_null("CharacterPortraits")
	if portraits and portraits.has_method("refresh_card"):
		portraits.refresh_card(path)
	return true


func _remove() -> void:
	if _clear.disabled:
		return
	if not _confirm:
		_confirm = true
		_clear.text = "确认移除"
		_status.text = "只移除此项本地绑定。原卡、MOD 和已转换资源包都会保留。"
		if _chosen.begins_with(Registry.PREFIX):
			_status.text = "移除此本地角色及其校园和比赛绑定。原卡、MOD 和资源包都会保留。"
		return
	var before := Registry.snapshot()
	if not Registry.erase(_chosen):
		_status.text = "写入失败，请检查绑定文件是否可写或已被另一个窗口修改。"
		return
	if not _notify_change(true):
		_status.text = "无法还原原模型，已保留绑定。" if Registry.rollback(before) else "还原失败，请检查本机绑定文件。"
		return
	_status.text = "已移除这项绑定。"
	_reset_filters()


func _unhandled_key_input(event: InputEvent) -> void:
	if visible and event.is_action_pressed(&"ui_cancel"):
		get_viewport().set_input_as_handled()
		_close()


func _close() -> void:
	if _closed:
		return
	_closed = true
	get_tree().paused = _paused
	Input.mouse_mode = _mouse
	get_parent().queue_free()


func _exit_tree() -> void:
	if not _closed and is_inside_tree():
		get_tree().paused = _paused
		Input.mouse_mode = _mouse
