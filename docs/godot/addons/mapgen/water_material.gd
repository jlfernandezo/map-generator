@tool
extends RefCounted

# El GLB conserva su material estándar para otros motores.
const Waves = preload("res://addons/mapgen/water_waves.gd")
const WATER_SHADER = preload("res://addons/mapgen/water.gdshader")
const WATER_TYPES := {
	"WaterSea": Vector3(0.009, 0.004, 0.95),
	"WaterCoast": Vector3(0.013, 0.006, 0.82),
	"WaterPort": Vector3(0.008, 0.003, 0.56),
	"WaterLake": Vector3(0.005, 0.002, 0.42),
	"WaterRiver": Vector3(0.036, 0.001, 0.78),
	"WaterCanal": Vector3(0.018, 0.001, 0.48),
}


static func apply_water(node: MeshInstance3D, strength := 1.0, automatic_clock := true) -> void:
	if not node.mesh or not String(node.name).begins_with("Water"):
		return
	if node.has_node("MapgenWaterClock"):
		return
	var applied := false
	for i in node.mesh.get_surface_count():
		var base := node.mesh.surface_get_material(i) as StandardMaterial3D
		if not base or not base.normal_texture or not WATER_TYPES.has(base.resource_name.trim_suffix("Blend")):
			continue
		var blended := base.resource_name.ends_with("Blend")
		var motion: Vector3 = Vector3(0.009, 0.004, 0.7) if blended else WATER_TYPES[base.resource_name]
		var water := ShaderMaterial.new()
		water.shader = WATER_SHADER
		water.render_priority = 0  # suelo blando en -1
		water.set_shader_parameter("waves", base.normal_texture)
		water.set_shader_parameter("tint", base.albedo_color)
		water.set_shader_parameter("roughness", base.roughness)
		water.set_shader_parameter("drift", Vector2(motion.x, motion.y))
		water.set_shader_parameter("chop", motion.z)
		water.set_shader_parameter("depth_scale", 2.0 if not blended and base.resource_name == "WaterPort" else 0.8)
		if node.mesh is ArrayMesh and node.mesh.surface_get_format(i) & Mesh.ARRAY_FORMAT_TEX_UV2:
			Waves.configure(water, base.resource_name, strength)
			node.extra_cull_margin = maxf(node.extra_cull_margin, 1.0)
		node.set_surface_override_material(i, water)
		applied = true
	if applied and automatic_clock:
		var clock := preload("res://addons/mapgen/water_clock.gd").new()
		clock.name = "MapgenWaterClock"
		node.add_child(clock)
		clock.owner = node.owner if node.owner else node
