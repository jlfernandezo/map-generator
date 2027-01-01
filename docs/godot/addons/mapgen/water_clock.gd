extends Node
## One clock advance per frame across all streamed water nodes. Pause freezes
## both geometry and normal-map drift. No autoload or project settings needed.
const Waves = preload("res://addons/mapgen/water_waves.gd")
static var seconds := 0.0
static var last_frame := -1
var materials: Array[ShaderMaterial] = []


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_PAUSABLE
	process_priority = -100
	var mesh := get_parent() as MeshInstance3D
	for i in mesh.mesh.get_surface_count():
		var mat := mesh.get_surface_override_material(i) as ShaderMaterial
		if mat and mat.shader == preload("res://addons/mapgen/water.gdshader"):
			materials.append(mat)
			Waves.set_time(mat, seconds)


func _process(delta: float) -> void:
	var frame := Engine.get_process_frames()
	if frame != last_frame:
		seconds = fposmod(seconds + delta, Waves.PERIOD)
		last_frame = frame
	for mat in materials:
		Waves.set_time(mat, seconds)
