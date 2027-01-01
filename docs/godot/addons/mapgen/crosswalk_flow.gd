## Crossings in map coordinates. Queueing figures remain in their original MultiMesh.
extends RefCounted

var crossings := {}
var _waiting := {}
var _bindings := []
var _clock: Callable


func _init(graph: Dictionary, clock: Callable) -> void:
	_clock = clock
	for row in graph.get("crosswalks", []):
		var node := int(row.node)
		if node < 0 or row.ends.size() != 2:
			continue
		var a := Vector3(row.ends[0][0], row.ends[0][1], row.ends[0][2])
		var b := Vector3(row.ends[1][0], row.ends[1][1], row.ends[1][2])
		if a.distance_to(b) < 0.5:
			continue
		if not crossings.has(node):
			crossings[node] = []
		crossings[node].append({"row":row, "a":a, "b":b, "people":[], "occupied":false})


func add(start: Vector3) -> Dictionary:
	var nearest := {}
	var best := 2.6
	var delta := Vector3.ZERO
	for group in crossings.values():
		for walk in group:
			for signum in [1, -1]:
				var end: Vector3 = walk.a if signum == 1 else walk.b
				var d := start.distance_to(end)
				if d < best:
					nearest = walk
					best = d
					delta = (walk.b - walk.a) * signum
	if nearest.is_empty():
		return {}
	var axis := delta.normalized()
	var margin := maxf(0.5, (nearest.a - start if axis.dot(nearest.b - nearest.a) > 0 else nearest.b - start).dot(axis))
	var person := {"start":start, "end":start + delta + axis * (margin + 0.7),
		"progress":0.0, "delay":1.0 + nearest.people.size() * 0.7, "active":false}
	nearest.people.append(person)
	_waiting[Vector2i(roundi(start.x * 10), roundi(start.z * 10))] = person
	return person


func _green(row: Dictionary) -> bool:
	if row.signal < 0 or row.phase < 0:
		return not row.signalised
	return _clock.call(int(row.signal), 1 - int(row.phase)) == "Green"


func _safe(walk: Dictionary, nearby: Array) -> bool:
	for lane in nearby:
		for car in lane.queue:
			var ahead: float = lane.length - car.d if lane.dest == int(walk.row.node) else car.d
			var space: float = ahead - car.half - walk.row.depth * 0.5
			if space < 0.1 or (lane.dest == int(walk.row.node) and space < car.v * car.v / 6.0 + car.v * 0.1):
				return false
	return true


func advance(dt: float, lanes: Dictionary) -> void:
	if _waiting.is_empty():
		return
	var nearby := {}
	for lane in lanes.values():
		if lane.queue.is_empty():
			continue
		for node in [lane.dest, lane.source]:
			if crossings.has(node):
				if not nearby.has(node):
					nearby[node] = []
				nearby[node].append(lane)
	for node in crossings:
		for walk in crossings[node]:
			walk.occupied = false
			for p in walk.people:
				if not p.active:
					p.delay -= dt
					if p.delay > 0 or not _green(walk.row) or not _safe(walk, nearby.get(node, [])):
						continue
					p.active = true
				p.progress = minf(1.0, p.progress + dt * 1.35 / p.start.distance_to(p.end))
				if p.progress >= 1.0:
					var old: Vector3 = p.start
					p.start = p.end
					p.end = old
					p.progress = 0.0
					p.active = false
					p.delay = 15.0
				else:
					walk.occupied = true


func gap(lane: Dictionary, car: Dictionary) -> float:
	var limit := INF
	for walk in crossings.get(lane.dest, []):
		if walk.occupied:
			limit = minf(limit, lane.length - car.d - car.half - walk.row.depth * 0.5 - 1.0)
	return limit


func bind(map: Node3D, meta: Dictionary) -> void:
	if crossings.is_empty():
		return
	var pending := {}
	for row in meta.get("furniture", {}).get("pedestrians", []):
		if row.size() > 5 and row[5] == "crossing":
			pending[Vector2i(roundi(row[0] * 10), roundi(row[2] * 10))] = Vector3(row[0], row[1], row[2])
	for copies in map.find_children("*Pedestrians*", "MultiMeshInstance3D", true, false):
		var source: MultiMesh = copies.multimesh
		if source == null:
			continue
		var poses: Array = copies.get_meta("mapgen_poses", [])
		var local: Transform3D = map.global_transform.affine_inverse() * copies.global_transform
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = source.mesh
		mm.instance_count = source.instance_count
		for i in mm.instance_count:
			var pose: Transform3D = poses[i] if i < poses.size() else source.get_instance_transform(i)
			mm.set_instance_transform(i, pose)
			var original := local * pose
			var a := original.origin
			var key := Vector2i(roundi(a.x * 10), roundi(a.z * 10))
			if pending.has(key):
				add(pending[key])
				pending.erase(key)
			if _waiting.has(key):
				var p: Dictionary = _waiting[key]
				_bindings.append([mm, i, p, local.affine_inverse(), original.basis.get_scale(), a.y - p.start.y])
		copies.multimesh = mm


func render() -> void:
	for b in _bindings:
		var p: Dictionary = b[2]
		var x: Vector3 = p.start.direction_to(p.end)
		var z := x.cross(Vector3.UP).normalized()
		var basis := Basis(x, z.cross(x), z) * Basis.from_scale(b[4])
		var origin: Vector3 = p.start.lerp(p.end, p.progress) + Vector3.UP * b[5]
		b[0].set_instance_transform(b[1], b[3] * Transform3D(basis, origin))
