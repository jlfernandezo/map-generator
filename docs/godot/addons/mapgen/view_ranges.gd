@tool
extends EditorScenePostImportPlugin
## Al terminar de importar un mapa: aplica la distancia de dibujo y la sombra que mapgen anota en los ``extras``
## de cada nodo (Godot los guarda como metadato ``extras``). Va aquí, sobre la escena ya terminada, porque al
## convertir las mallas importadas Godot no conserva la distancia de dibujo.

const Instancing := preload("res://addons/mapgen/gpu_instancing.gd")


func _post_process(scene: Node) -> void:
	for node in scene.find_children("*", "GeometryInstance3D", true, false):
		if node is MeshInstance3D:
			apply_water(node)
		if node.has_meta("extras") and node.get_meta("extras") is Dictionary:
			Instancing.apply_view_range(node, node.get_meta("extras"))
	Instancing.align_baked_props(scene)


# El GLB conserva su material estándar para otros motores.
const WATER_SHADER = preload("res://addons/mapgen/water.gdshader")
const WATER_TYPES := {
	"WaterSea": Vector3(0.009, 0.004, 0.95),
	"WaterCoast": Vector3(0.013, 0.006, 0.82),
	"WaterPort": Vector3(0.008, 0.003, 0.56),
	"WaterLake": Vector3(0.005, 0.002, 0.42),
	"WaterRiver": Vector3(0.036, 0.001, 0.78),
	"WaterCanal": Vector3(0.018, 0.001, 0.48),
}


static func apply_water(node: MeshInstance3D) -> void:
	if not node.mesh or not String(node.name).begins_with("Water"):
		return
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
		node.set_surface_override_material(i, water)
