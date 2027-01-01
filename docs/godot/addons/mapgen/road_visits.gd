## Choose occasional curb-side turns using actual directed connections.
## Only the first eligible vehicle gets each approach. No arbitrary endpoints.
extends RefCounted

var claimed := {}
var data
var parked := []


func _init(source) -> void:
	data = source
	for spot in data.meta.get("furniture", {}).get("parked_cars", []):
		parked.append(Vector3(spot[0], spot[1], spot[2]))


func _direction(key: Vector3i, start: bool) -> Vector3:
	var p: PackedVector3Array = data.edge_points(key.x)
	if key.y:
		return p[0].direction_to(p[1]) if start else p[-2].direction_to(p[-1])
	return p[-1].direction_to(p[-2]) if start else p[1].direction_to(p[0])


func _curb_turn(a: Vector3i, b: Vector3i) -> bool:
	var incoming := _direction(a, false)
	var outgoing := _direction(b, true)
	var left: bool = data.edges[a.x].get("driving_side", data.driving_side()) == "left"
	return incoming.cross(Vector3.UP).dot(outgoing) * (-1 if left else 1) > 0.52 and incoming.dot(outgoing) > -0.45


func _choices(key: Vector3i) -> Array:
	var e: Dictionary = data.edges[key.x]
	var result := []
	for out in data.edges_from(int(e.to if key.y else e.from)):
		var g: Dictionary = data.edges[out.edge]
		var count := int(g.lanes_backward if out.reversed else g.lanes_forward)
		if count > 0 and out.edge != key.x and g.in_model and not g.get("roundabout", false):
			result.append(Vector3i(out.edge, int(not out.reversed), count - 1))
	return result


func _blocked(key: Vector3i) -> bool:
	var points: PackedVector3Array = data.edge_points(key.x)
	for i in range(1, points.size()):
		for spot in parked:
			var foot := Geometry3D.get_closest_point_to_segment(spot, points[i-1], points[i])
			if foot.distance_squared_to(spot) < 12.25:
				return true
	return false


func _access(first: Vector3i) -> Array:
	# Bounded breadth-first search. A driveway without a legal through exit
	# is not a route. Never reverse a vehicle or teleport it into a stall.
	var pending := [[first]]
	var seen := {}
	while not pending.is_empty() and seen.size() < 24:
		var path: Array = pending.pop_front()
		var key: Vector3i = path.back()
		if seen.has(key.x) or path.size() > 8 or claimed.has(key.x):
			continue
		seen[key.x] = true
		var e: Dictionary = data.edges[key.x]
		if e.get("subtype","") in ["driveway","drive-through","emergency_access"] or _blocked(key):
			continue
		for candidate in _choices(key):
			var g: Dictionary = data.edges[candidate.x]
			if g.highway == "service":
				if not seen.has(candidate.x):
					pending.append(path + [candidate])
			elif path.size() >= 2 and _curb_turn(key, candidate):
				return path + [candidate]
	return []


func plan(row: Dictionary, start: Vector3i) -> Dictionary:
	if not row.get("kind","") in ["sedan","hatch","suv","taxi","van","pickup"]:
		return {}
	var e: Dictionary = data.edges[start.x]
	if not e.has("osm_id") or start.z < 1 or e.highway in ["service","motorway"] or (e.highway == "trunk" and e.maxspeed > 50) or e.get("roundabout",false):
		return {}
	if start.z + 1 != int(e.lanes_forward if start.y else e.lanes_backward):
		return {}
	var route := {}
	var current := start
	# Include short crosswalk splits on the same road before a turn.
	for i in 4:
		if claimed.has(current.x):
			return {}
		var straight: Variant = null
		var branch: Variant = null
		for key in _choices(current):
			var g: Dictionary = data.edges[key.x]
			if _direction(current,false).dot(_direction(key,true)) > 0.93 and g.highway != "service":
				straight = key
			elif _curb_turn(current,key):
				branch = key
		if straight == null:
			return {}
		if branch != null:
			var path := [branch]
			if data.edges[branch.x].highway == "service":
				path = _access(branch)
			if not path.is_empty() and not _blocked(branch):
				claimed[current.x] = true
				for key in path:
					route[current] = key
					if data.edges[key.x].highway == "service":
						claimed[key.x] = true
					current = key
				return route
		if data.edges[straight.x].length > 32.0:
			return {}
		route[current] = straight
		current = straight
	return {}
