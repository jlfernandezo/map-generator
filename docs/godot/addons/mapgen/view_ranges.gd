@tool
extends EditorScenePostImportPlugin
## Al terminar de importar un mapa: aplica la distancia de dibujo y la sombra que mapgen anota en los ``extras``
## de cada nodo (Godot los guarda como metadato ``extras``). Va aquí, sobre la escena ya terminada, porque al
## convertir las mallas importadas Godot no conserva la distancia de dibujo.

const Instancing := preload("res://addons/mapgen/gpu_instancing.gd")


func _post_process(scene: Node) -> void:
	for node in scene.find_children("*", "GeometryInstance3D", true, false):
		if node.has_meta("extras") and node.get_meta("extras") is Dictionary:
			Instancing.apply_view_range(node, node.get_meta("extras"))
