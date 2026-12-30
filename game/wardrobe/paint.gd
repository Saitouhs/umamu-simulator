## Only the locally mounted KK actor uses these materials. A cached skin or a
## texture may be shared. The overrides and visibility masks are per instance.
extends RefCounted

const SURFACE := preload("res://game/wardrobe/surface.gdshader")
const INK := preload("res://game/wardrobe/ink.gdshader")


static func _family(name: String) -> int:
	if name == "o_body_a":
		return 1
	if name == "cf_O_face" or name == "cf_O_mayuge":
		return 2
	if name.begins_with("cf_hair"):
		return 8
	if name.begins_with("cf_O_eyeline"):
		return 9
	if name.begins_with("cf_O_noseline"):
		return 10
	if name.begins_with("o_glasses_"):
		return 11
	if name.begins_with("M_Hair"):
		return 3
	if name.begins_with("cf_Ohitomi"):
		return 4
	if name.begins_with("uma_school_s_top"):
		return 5
	if "socks" in name:
		return 6
	if "shoes" in name:
		return 7
	return 0


static func apply(model: Node3D, world: bool) -> void:
	# Keep each override alive through removal of the old MeshInstance3D.
	# The rendering server resolves the next pass while retiring its surfaces.
	var painted: Array[ShaderMaterial] = []
	for part: MeshInstance3D in model.find_children("*","MeshInstance3D",true,false):
		# A replacement wig can itself use a cf_hair or M_Hair mesh name.
		if not part.has_meta(&"kk_slot") and _family(str(part.name)) in [3,8]:
			part.visible = not model.get_meta(&"kk_hide_hair",false)
		if not part.mesh:
			continue
		for index in part.mesh.get_surface_count():
			var active := part.get_active_material(index)
			var mat := active as ShaderMaterial
			if not mat or mat.shader != SURFACE:
				var source := active as StandardMaterial3D
				if not source or not source.albedo_texture:
					continue
				if source.transparency in [BaseMaterial3D.TRANSPARENCY_ALPHA,BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS] or source.albedo_color.a < .999:
					# Lens opacity is a card property. Do not turn glass into an
					# opaque inked surface, or change a shared material in place.
					var glass := source.duplicate() as StandardMaterial3D
					glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					glass.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
					glass.cull_mode = BaseMaterial3D.CULL_BACK
					part.set_surface_override_material(index,glass)
					continue
				mat = ShaderMaterial.new()
				mat.shader = SURFACE
				mat.render_priority = source.render_priority
				mat.set_shader_parameter("atlas",source.albedo_texture)
				mat.set_shader_parameter("tint",source.albedo_color)
				if source.emission_enabled and source.emission_texture:
					mat.set_shader_parameter("gloss",source.emission_texture)
				mat.set_shader_parameter("family",_family(str(part.name)))
				if source.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:
					mat.set_shader_parameter("cutoff",source.alpha_scissor_threshold)
				if _family(str(part.name)) not in [4,9,10] and part.name != &"cf_O_mayuge":
					var ink := ShaderMaterial.new()
					ink.shader = INK
					for parameter in ["atlas","cutoff","family"]:
						ink.set_shader_parameter(parameter,mat.get_shader_parameter(parameter))
					mat.next_pass = ink
				part.set_surface_override_material(index,mat)
			mat.set_shader_parameter("game_view", world)
			painted.append(mat)
	model.set_meta(&"kk_overrides", painted)
	model.set_meta(&"kk_world", world)


static func mask(part: MeshInstance3D, desc: Dictionary, atlas: Texture2D, lining: Vector2) -> void:
	var flags := Vector2(float(desc.get("red",false)),float(desc.get("green",false)))
	for i in part.mesh.get_surface_count():
		var mat := part.get_active_material(i) as ShaderMaterial
		if mat and mat.shader == SURFACE:
			mat.set_shader_parameter("coverage",atlas)
			mat.set_shader_parameter("channels",flags)
			mat.set_shader_parameter("sports_layer",lining)
			if mat.next_pass is ShaderMaterial:
				mat.next_pass.set_shader_parameter("coverage",atlas)
				mat.next_pass.set_shader_parameter("channels",flags)


static func glove(part: MeshInstance3D, ends: Array) -> void:
	var cuffs := Vector2(ends[0],ends[1])
	for i in part.mesh.get_surface_count():
		var mat := part.get_active_material(i) as ShaderMaterial
		if mat and mat.shader == SURFACE:
			mat.set_shader_parameter("cuffs",cuffs)
			if mat.next_pass is ShaderMaterial:
				mat.next_pass.set_shader_parameter("cuffs",cuffs)
