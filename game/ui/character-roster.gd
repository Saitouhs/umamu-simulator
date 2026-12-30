extends RefCounted

# 统一扫描 art/characters/*.glb，提供角色路径列表与中英文显示名映射。
const RunnerClip := preload("res://game/runner/pose/runner-clip.gd")
const Bindings := preload("res://game/wardrobe/bindings.gd")
const Profile := preload("res://game/race/race-profile.gd")
const MODEL_FOLDER := RunnerClip.CHARACTERS_DIR
const DISPLAY_NAMES := {
	"mayano-top-gun-halloween": "Mayano Top Gun (Halloween)",
	"meisho-doto-halloween": "Meisho Doto (Halloween)",
	"mejiro-mcqueen": "Mejiro McQueen",
	"super-creek-mummy": "Super Creek (Mummy)",
	"tm-opera-o": "T.M. Opera O",
}


static func paths() -> Array[String]:
	var installed: Array[String] = []
	var files := ResourceLoader.list_directory(MODEL_FOLDER)
	files.sort()
	for file in files:
		if file.ends_with(".glb"):
			var path := MODEL_FOLDER.path_join(file)
			if ResourceLoader.exists(path, "PackedScene"):
				installed.append(path)
	# A bound role keeps its gameplay identity and stats even on installations
	# that have never imported the optional art/characters GLB.
	for path in Bindings.keys(MODEL_FOLDER+"/"):
		if path.get_base_dir()==MODEL_FOLDER and path.get_file().is_valid_filename() and path.ends_with(".glb") and path not in installed:
			installed.append(path)
	installed.append_array(Bindings.keys(Bindings.PREFIX))
	return installed


static func bindable() -> Array[String]:
	var roles := paths()
	for slug: String in Profile.CARDS:
		var path := MODEL_FOLDER.path_join(slug+".glb")
		if path not in roles:
			roles.append(path)
	return roles


static func race_paths() -> Array[String]:
	var rivals := paths()
	for path in bindable():
		if path not in rivals and not Bindings.lookup(Bindings.rival(path)).is_empty():
			rivals.append(path)
	return rivals


static func display_name(path: String) -> String:
	if Bindings.local_path(path):
		return str(Bindings.lookup(path).get("label","KK"))
	if path.is_empty():
		return str(Bindings.lookup(Bindings.PROXY).get("label",TranslationServer.translate("Runner proxy")))
	var slug := path.get_file().get_basename()
	return TranslationServer.translate(DISPLAY_NAMES.get(slug, slug.capitalize()))
