## Semáforos en funcionamiento para un mapa generado con mapgen.
##
## Uso: agrega un Node a tu escena, ponle este script y arrastra el mapa importado a `map`.
##
## En el modelo cada semáforo es un nodo `TrafficLight_j<cruce>_p<fase>_<número>`. Los de un mismo
## cruce comparten número de cruce; la fase 0 es una calle y la fase 1 la que la cruza, así que
## nunca tienen verde a la vez. Cada cruce parte en un momento distinto del ciclo.
extends Node

const Flow := preload("road_flow.gd")
@export_file("*.json") var metadata_path := ""
var flow: Flow
var _bindings := []

@export var map: Node3D
@export var green_time := 18.0
@export var amber_time := 3.0
## Segundos con todo en rojo entre una calle y la otra.
@export var all_red_time := 1.5
@export var glow_energy := 2.5

const COLOURS := {
	"WalkRed": Color(0.95, 0.08, 0.05),
	"WalkGreen": Color(0.1, 0.85, 0.25),
	"Arrow": Color(0.1, 0.85, 0.25),
	"Red": Color(0.95, 0.08, 0.05),
	"Amber": Color(1.0, 0.62, 0.05),
	"Green": Color(0.1, 0.85, 0.25),
}

var _signals: Array[Dictionary] = []
var _on := {}
var _off := {}
var _time := 0.0
## Optional shared simulation clock, in seconds, for streamed maps.
var clock_seconds: Callable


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
		if surfaces.has_all(["Red", "Amber", "Green"]):
			_signals.append({
				"node": node,
				"junction": parts[1].substr(1).to_int(),
				"phase": parts[2].substr(1).to_int(),
				"surfaces": surfaces,
				"state": "",
			})

	if not metadata_path.is_empty():
		_bind_cars()
	_process(0.0)


func state_at(junction: int, phase: int) -> String:
	var half := maxf(0.01, green_time + amber_time + all_red_time)
	var t := fposmod(_time + junction * 7.3 + phase * half, half * 2.0)
	if t < green_time:
		return "Green"
	return "Amber" if t < green_time + amber_time else "Red"


func _bind_cars() -> void:
	var data := Flow.Data.new()
	if not data.load_file(metadata_path) or not data.has_graph():
		return
	flow = Flow.new(data, state_at)
	flow.walkers.bind(map, data.meta)
	# Spatial groups can reorder the rows. Match their originals in map coordinates.
	var index := {}
	for row in data.meta.get("furniture", {}).get("traffic", []):
		var p: Array = row.position
		var key := Vector2i(roundi(p[0]), roundi(p[2]))
		if not index.has(key):
			index[key] = []
		index[key].append(row)
	for copies in map.find_children("*", "MultiMeshInstance3D", true, false):
		var label := str(copies.name)
		var shadow := label == "ContactShadows_Objects_Traffic" or label.begins_with("ContactShadows_Objects_Traffic_")
		if not shadow and not label.begins_with("Traffic_"):
			continue
		var mm: MultiMesh = copies.multimesh
		if mm == null:
			continue
		# Keep the shared mesh, never modify another scene's instance buffer.
		var source := mm
		var poses: Array = copies.get_meta("mapgen_poses", [])
		mm = MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = source.mesh
		mm.instance_count = source.instance_count
		copies.multimesh = mm
		var local: Transform3D = map.global_transform.affine_inverse() * copies.global_transform
		for i in mm.instance_count:
			var pose: Transform3D = poses[i] if i < poses.size() else source.get_instance_transform(i)
			mm.set_instance_transform(i, pose)
			var original := local * pose
			var p := original.origin
			var row := _nearest(index, p, label, shadow)
			if row.is_empty():
				continue
			if not row.has("_car"):
				row["_car"] = flow.spawn(row)
			var car: Dictionary = row["_car"]
			if car.is_empty():
				continue
			var correction := flow.pose(car).affine_inverse() * original
			# Keep vertical seating, mesh scale and contact shadow clearance.
			correction.origin.x = 0.0
			correction.origin.z = 0.0
			if not flow.ground.cm.is_empty():
				# The initial slope is local to the spawn point. Retain only the
				# mesh scale and the shadow's relative clearance as the road tilts.
				correction.basis = Basis.from_scale(original.basis.get_scale())
				correction.origin.y = original.origin.y - float(row.position[1])
			_bindings.append([mm, i, car, local.affine_inverse(), correction])

	# Group once at import so all LODs and the shadow can reuse the same pose.
	_bindings.sort_custom(func(a, b): return a[2].id < b[2].id)


func _nearest(index: Dictionary, p: Vector3, label: String, shadow: bool) -> Dictionary:
	var best := {}
	var error := INF
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			for row in index.get(Vector2i(roundi(p.x) + dx, roundi(p.z) + dz), []):
				if not shadow and not label.begins_with("Traffic_" + str(row.model)):
					continue
				var a: Array = row.position
				var dist := Vector2(p.x - a[0], p.z - a[2]).length_squared()
				if dist < 0.01 and dist + absf(p.y - a[1]) < error:
					best = row
					error = dist + absf(p.y - a[1])
	return best


func _process(delta: float) -> void:
	_time = clock_seconds.call() if clock_seconds.is_valid() else _time + delta
	if flow != null:
		flow.advance(delta)
		_update_instances()
	for entry in _signals:
		var state := state_at(entry.junction, entry.phase)
		var walk := state_at(entry.junction, 1 - int(entry.phase)) == "Green"
		if state == entry.state and walk == entry.get("walk"):
			continue
		entry.state = state
		entry.walk = walk
		for colour in entry.surfaces:
			var lit: bool = colour == state
			match colour:
				"WalkRed": lit = not walk
				"WalkGreen": lit = walk
				"Arrow": lit = state == "Green"
			entry.node.set_surface_override_material(entry.surfaces[colour], _on[colour] if lit else _off[colour])


func _update_instances() -> void:
	var last_id := -1
	var pose := Transform3D.IDENTITY
	for binding in _bindings:
		var car: Dictionary = binding[2]
		if last_id != car.id:
			last_id = car.id
			pose = flow.pose(car)
			if car.exited:
				pose.basis = Basis.IDENTITY.scaled(Vector3.ZERO)
		binding[0].set_instance_transform(binding[1], binding[3] * pose * binding[4])
