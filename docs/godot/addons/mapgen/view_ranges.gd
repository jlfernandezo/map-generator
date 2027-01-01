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


static func apply_water(node: MeshInstance3D, strength := 1.0, automatic_clock := true) -> void:
	preload("water_material.gd").apply_water(node, strength, automatic_clock)
