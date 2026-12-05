## Semáforos en funcionamiento para un mapa generado con mapgen.
##
## Uso: agrega un Node a tu escena, ponle este script y arrastra el mapa importado a `map`.
##
## En el modelo cada semáforo es un nodo `TrafficLight_j<cruce>_p<fase>_<número>`. Los de un mismo
## cruce comparten número de cruce; la fase 0 es una calle y la fase 1 la que la cruza, así que
## nunca tienen verde a la vez. Cada cruce parte en un momento distinto del ciclo.
extends Node

@export var map: Node3D
@export var green_time := 18.0
@export var amber_time := 3.0
## Segundos con todo en rojo entre una calle y la otra.
@export var all_red_time := 1.5
@export var glow_energy := 2.5

const COLOURS := {
	"Red": Color(0.95, 0.08, 0.05),
	"Amber": Color(1.0, 0.62, 0.05),
	"Green": Color(0.1, 0.85, 0.25),
}

var _signals: Array[Dictionary] = []
var _on := {}
var _off := {}
var _time := 0.0


func _ready() -> void:
	if map == null:
		map = get_parent() as Node3D  # como hijo del mapa no hace falta asignarlo
	for colour in COLOURS:
		var lit := StandardMaterial3D.new()
		lit.albedo_color = COLOURS[colour]
		lit.emission_enabled = true
		lit.emission = COLOURS[colour]
		lit.emission_energy_multiplier = glow_energy
		_on[colour] = lit
		var dark := StandardMaterial3D.new()
		dark.albedo_color = COLOURS[colour] * 0.16
		dark.albedo_color.a = 1.0
		_off[colour] = dark
	if map == null:
		return
	for found in map.find_children("TrafficLight_j*", "MeshInstance3D", true, false):
		var node: MeshInstance3D = found
		var parts := String(node.name).split("_")  # TrafficLight, j003, p1, 012
		if parts.size() < 4 or node.mesh == null:
			continue
		var surfaces := {}
		for surface in node.mesh.get_surface_count():
			var material: Material = node.mesh.surface_get_material(surface)
			if material == null:
				continue
			for colour in COLOURS:
				if material.resource_name.begins_with("Traffic" + colour):
					surfaces[colour] = surface
		if surfaces.size() == 3:
			_signals.append({
				"node": node,
				"junction": parts[1].substr(1).to_int(),
				"phase": parts[2].substr(1).to_int(),
				"surfaces": surfaces,
				"state": "",
			})


func _process(delta: float) -> void:
	_time += delta
	var half := green_time + amber_time + all_red_time
	for entry in _signals:
		# Cada cruce va desfasado para que la ciudad no cambie toda al mismo tiempo.
		var t: float = fmod(_time + entry["junction"] * 7.3 + entry["phase"] * half, half * 2.0)
		var state := "Red"
		if t < green_time:
			state = "Green"
		elif t < green_time + amber_time:
			state = "Amber"
		if state == entry["state"]:
			continue
		entry["state"] = state
		for colour in COLOURS:
			var material: Material = _on[colour] if colour == state else _off[colour]
			var node: MeshInstance3D = entry["node"]
			node.set_surface_override_material(entry["surfaces"][colour], material)
