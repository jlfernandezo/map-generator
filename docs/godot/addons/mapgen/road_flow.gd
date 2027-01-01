## Simulation in map space. One queue per directed lane, one reservation per junction.
## No physics bodies, per-car nodes or game singletons.
extends RefCounted

const Data := preload("mapgen_data.gd")
const GAP := 2.0
const BRAKE := 3.0
var walkers: RefCounted
var data: Data
const Ground := preload("traffic_ground.gd")
var ground: Ground
const Visits := preload("road_visits.gd")
var visits: Visits
var cars: Array[Dictionary] = []
var lanes := {}
var reserved := {}
var clock: Callable
var _routes := {}
## Occupied graph node IDs supplied by the pedestrian controller.
var occupied_crossings := {}
var _priority := {}
var _incoming := {}
var _check_priority := false
var _corner_speed := {}
var _merges := {}


func _init(source: Data, light_state: Callable) -> void:
	data = source
	clock = light_state
	walkers = preload("crosswalk_flow.gd").new(data.graph, clock)
	visits = Visits.new(data)
	ground = Ground.new(data.graph.get("traffic_ground", {}))

	# Both approaches need the same protected zone, even if one has
	# no traffic yet. Only inspect directed one-way confluences once.
	var incoming := {}
	for e in data.edges:
		if e.get("oneway",false) and e.in_model and e.get("car",false) and data.nodes[e.to].get("junction",false):
			if not incoming.has(int(e.to)):
				incoming[int(e.to)] = []
			incoming[int(e.to)].append(e)
	for node in incoming:
		var feeders: Array = incoming[node]
		var exits := data.edges_from(node)
		if feeders.size() != 2 or exits.size() != 1:
			continue
		var out: Dictionary = data.edges[exits[0].edge]
		if not out.oneway or out.lanes < feeders[0].lanes + feeders[1].lanes:
			continue
		var a := data.edge_points(feeders[0].id)
		var b := data.edge_points(feeders[1].id)
		var u := a[-2].direction_to(a[-1])
		var v := b[-2].direction_to(b[-1])
		var sine := u.cross(v).length()
		if u.dot(v) > 0 and sine > 0.25:
			_merges[node] = (out.width * 0.5 + 0.5) / sine


func _lane(edge: int, forward: bool, number: int) -> Dictionary:
	var key := Vector3i(edge, int(forward), number)
	if lanes.has(key):
		return lanes[key]
	var e: Dictionary = data.edges[edge]
	var points := data.edge_points(edge).duplicate()
	if not forward:
		points.reverse()
	var cum := PackedFloat64Array([0.0])
	for i in range(1, points.size()):
		cum.append(cum[i-1] + points[i].distance_to(points[i-1]))
	var length := cum[-1]
	var dest := int(e.to if forward else e.from)
	var bars := []
	for c in e.get("controls", []):
		if bool(c.forward) == forward:
			if c.kind in ["stop", "give_way"]:
				_check_priority = true
			bars.append({"d": float(c.s) if forward else length - float(c.s), "rule": c})
	# Older graphs may have only the phase on the end node.
	var signal_id := int(data.nodes[dest].get("signal", -1))
	var phase := data.signal_phase(edge, dest)
	if signal_id >= 0 and phase >= 0 and not bars.any(func(b): return b.rule.kind == "traffic_signals"):
		bars.append({"d": maxf(0.0, length - 5.0), "rule": {"kind":"traffic_signals", "signal":signal_id, "phase":phase}})
	bars.sort_custom(func(a, b): return a.d < b.d)
	var total := maxi(1, int(e.lanes))
	var width := clampf(float(e.width) / total, 2.5, 3.6)
	var side := -1.0 if e.get("driving_side", data.driving_side()) == "left" else 1.0
	var offset := (number + 0.5) * width
	if e.oneway:
		offset = (number - (total - 1) * 0.5) * width
	elif total == 1:
		offset = minf(float(e.width) / 4.0, 1.4)
	var limit := float(e.get("maxspeed_forward" if forward else "maxspeed_backward", e.maxspeed))
	var service: bool = e.get("highway") == "service"
	if service:
		limit = minf(limit, 10.0 if e.get("subtype") == "parking_aisle" else 15.0)
		_check_priority = true
		if total == 1:
			offset = 0.0
	var setback := minf(4.0, length * 0.3)
	if data.nodes[dest].get("junction", false):
		for link in data.edges_from(dest):
			var cross: Dictionary = data.edges[link.edge]
			if cross.get("osm_id") != e.get("osm_id") and cross.in_model:
				setback = maxf(setback, minf(length * 0.75, float(cross.width) * 0.5 + 0.5))
		if _merges.has(dest):
			setback = maxf(setback, minf(length * 0.75, _merges[dest]))
	var lane := {"setback":setback, "service":service, "key":key, "dest":dest, "points":points, "cum":cum, "length":length,
		"offset":side * offset, "bars":bars, "limit":maxf(1.0, limit / 3.6), "queue":[]}
	lane["start"] = int(e.from if forward else e.to)
	lane["source"] = lane["start"]
	if not _incoming.has(dest):
		_incoming[dest] = []
	_incoming[dest].append(key)
	lanes[key] = lane
	return lane


func spawn(row: Dictionary) -> Dictionary:
	var edge := int(row.edge)
	var bus: bool = row.get("kind") == "bus" or str(row.get("model", "")).begins_with("bus_")
	if edge < 0 or edge >= data.edges.size() or not data.edge_allows(edge, "bus" if bus else "car", not row.forward):
		return {}
	var lane := _lane(edge, row.forward, int(row.lane))
	var d := float(row.s) if row.forward else float(lane.length) - float(row.s)
	var car := {"id":cars.size(), "lane":lane.key, "d":d, "v":clampf(row.speed, 0, lane.limit),
		"trim":Vector2.ZERO, "past_trim":Vector2.ZERO, "route":visits.plan(row,lane.key), "bend":INF, "prior_bend":INF,
		"bus":bus, "shift":0.0, "source":null, "start_offset":0.0,
		"offset":float(row.offset), "half":float(row.get("length", 4.6)) * 0.5,
		"tail":{}, "previous":null, "prior_offset":0.0, "passed":-1, "wait":0.0, "next":null, "origin_lane":lane.key, "exited":false}
	car.reentry = _reentry(lane, d, car.half)
	if not car.route.is_empty():
		car.v = minf(car.v, _planned_speed(car, lane))
	for i in lane.bars.size():
		if lane.bars[i].d < d - 0.1:
			car.passed = i
	cars.append(car)
	lane.queue.append(car)
	return car


func _route_key(key: Vector3i, bus: bool) -> Vector4i:
	return Vector4i(key.x, key.y, key.z, int(bus))


func _exit_lane(f: Dictionary, bus := false) -> Variant:
	var route := _route_key(f.key, bus)
	if _routes.has(route):
		return _routes[route]
	var best := -2.0
	var choice: Variant = null
	var incoming: Vector3 = (f.points[-1] - f.points[-2]).normalized()
	for out in data.edges_from(f.dest, "bus" if bus else "car"):
		var e: Dictionary = data.edges[out.edge]
		if out.edge == f.key.x or not e.in_model:
			continue
		var count := int(e.lanes_backward if out.reversed else e.lanes_forward)
		if count < 1:
			continue
		var index := mini(count - 1, f.key.z)
		var origin: Dictionary = data.edges[f.key.x]
		if _merges.has(f.dest) and count > origin.lanes:
			var points := data.edge_points(out.edge)
			var axis := points[0].direction_to(points[1]) if not out.reversed else points[-1].direction_to(points[-2])
			var side := -1 if origin.get("driving_side", data.driving_side()) == "left" else 1
			if incoming.dot(axis) > 0 and incoming.cross(Vector3.UP).dot(axis) * side > 0.25:
				index += count - int(origin.lanes)
		var g := _lane(out.edge, not out.reversed, index)
		var score := incoming.dot((g.points[1] - g.points[0]).normalized())
		if score > best:
			best = score
			choice = g.key
	if choice != null:
		# Approach a bend at a lateral acceleration of about 2.5 m/s².
		var turn := acos(clampf(best, -0.9999, 1.0))
		if turn > 0.1:
			var span := minf(_reach(f), _reach(lanes[choice]))
			_corner_speed[route] = sqrt(2.5 * maxf(2.0, span / tan(turn * 0.5)))
	_routes[route] = choice
	return choice


func _next(f: Dictionary, car: Dictionary) -> Variant:
	if not car.route.has(f.key):
		return _exit_lane(f, car.bus)
	var key: Vector3i = car.route[f.key]
	return _lane(key.x, bool(key.y), key.z).key


# A turn can follow immediately after a short split at a crossing.
# Scan only the bounded, preselected path, never search the network per frame.
func _planned_speed(car: Dictionary, f: Dictionary) -> float:
	var hops := 0
	var distance: float = f.length - car.d
	var limit: float = f.limit
	while car.route.has(f.key) and hops < 12:
		hops += 1
		var key: Vector3i = car.route[f.key]
		var g := _lane(key.x, bool(key.y), key.z)
		var a: Vector3 = f.points[-2].direction_to(f.points[-1])
		var b: Vector3 = g.points[0].direction_to(g.points[1])
		var cap: float = minf(3.0, g.limit) if a.dot(b) < 0.85 else g.limit
		limit = minf(limit, sqrt(cap * cap + 2 * BRAKE * maxf(0, distance - _reach(f))))
		distance += g.length
		f = g
	return limit


func _choose(f: Dictionary, car: Dictionary) -> void:
	car.next = _next(f, car)
	car.bend = _corner_speed.get(_route_key(f.key, car.bus), INF)
	if car.route.has(f.key):
		var g: Dictionary = lanes[car.next]
		var a: Vector3 = f.points[-2].direction_to(f.points[-1])
		var b: Vector3 = g.points[0].direction_to(g.points[1])
		var angle := a.angle_to(b)
		# A driveway starts on the road centreline in OSM. Intersect the
		# actual lane tangents so a curb turn never doubles back to that axis.
		if angle > 0.45 and angle < 2.1:
			var delta := _straight(f, f.length, f.offset).origin - _straight(g, 0, g.offset).origin
			var dot := a.dot(b)
			var shorten := delta.dot(a - b * dot) / (1.0 - dot * dot)
			var skip := delta.dot(b - a * dot) / (1.0 - dot * dot)
			car.trim = Vector2(
				clampf(shorten, 0, f.length * 0.75) if f.bars.is_empty() else 0.0,
				clampf(skip, 0, g.length * 0.8) if g.bars.is_empty() else 0.0)

		car.bend = INF if angle < 0.1 else sqrt(2.5 * maxf(2, minf(_reach(f), _reach(g)) / tan(angle * 0.5)))


func _space(g: Dictionary, car: Dictionary) -> bool:
	for other in g.queue:
		if other.d - other.half < car.half + GAP:
			return false
	return true


# A ramp may share its first metres with the carriageway it leaves.
# Never create a stopped car on the painted nose of an acute fork.
# Stay upstream of the original spawn and any control line.
func _reentry(g: Dictionary, initial: float, half: float) -> float:
	var e: Dictionary = data.edges[g.key.x]
	if not str(e.get("highway","")).ends_with("_link") or not g.bars.is_empty():
		return 0.0
	var direction: Vector3 = g.points[0].direction_to(g.points[1])
	var distance := 0.0
	for out in data.edges_from(g.start):
		var main: Dictionary = data.edges[out.edge]
		if main.width <= e.width or not main.in_model:
			continue
		var points := data.edge_points(out.edge)
		var axis := points[0].direction_to(points[1]) if not out.reversed else points[-1].direction_to(points[-2])
		if direction.dot(axis) > 0.7:
			var sine := maxf(0.1, direction.cross(axis).length())
			distance = maxf(distance, (main.width + e.width) * 0.5 / sine + half)
	return minf(initial, distance)


func _can_recycle(g: Dictionary, car: Dictionary) -> bool:
	# A map can recycle at an interior edge. A vehicle already crossing
	# into this lane has priority over an invisible returning one.
	if car.reentry > 0:
		for other in g.queue:
			var space: float = absf(other.d - car.reentry) - other.half - car.half
			if space < GAP + (other.v * 1.5 if other.d < car.reentry else 0.0):
				return false
	if reserved.has(g.start) or not _space(g, car):
		return false
	for key in _incoming.get(g.start, []):
		var f: Dictionary = lanes[key]
		for front in f.queue:
			if (front.next == g.key or front.lane.z == g.key.z) and f.length - front.d < car.half + front.half + GAP + front.v * 1.5:
				return false
	return true


func _clear(f: Dictionary, car: Dictionary) -> bool:
	if occupied_crossings.has(f.dest) and reserved.get(f.dest, -1) != car.id:
		return false
	if reserved.has(f.dest) and reserved[f.dest] != car.id:
		return false
	if car.next == null:
		return true
	var g: Dictionary = lanes[car.next]
	if f.service and not g.service and _priority.has(f.dest) and reserved.get(f.dest) != car.id:
		return false
	if car.trim.y > 0:
		for other in g.queue:
			if other.d - other.half < car.trim.y + car.half + GAP:
				return false
	if not _space(g, car):
		return false
	# A short link cannot store a complete vehicle. Check the next node and
	# queue before entering it, without locking the whole route.
	if g.length - car.trim.y < 2.0 * car.half + GAP:
		if occupied_crossings.has(g.dest) or reserved.get(g.dest, car.id) != car.id:
			return false
		var beyond: Variant = _next(g, car)
		if beyond != null and not _space(lanes[beyond], car):
			return false
	return true


func _hold(car: Dictionary, f: Dictionary, bar: Dictionary, gap: float, dt: float) -> bool:
	var rule: Dictionary = bar.rule
	if rule.kind == "bus_stop":
		if car.bus and car.wait + 0.000001 < float(rule.get("dwell", 8.0)):
			if gap <= 0.01 and car.v == 0.0:
				car.wait += dt
			return true
		car.passed += 1
		car.wait = 0.0
		return false
	if rule.kind in ["give_way", "stop"] and _priority.has(f.dest):
		return true
	if rule.kind == "traffic_signals":
		var state: String = clock.call(int(rule.signal), int(rule.phase))
		if state == "Red" or (state == "Amber" and car.v * car.v <= 2.0 * BRAKE * gap):
			return true
	elif rule.kind == "stop" and car.wait < 0.8:
		if gap <= 0.25 and car.v < 0.1:
			car.wait += dt
		return true
	if not _clear(f, car):
		return true
	if gap <= 0.3 + car.v * dt:
		reserved[f.dest] = car.id
		car.passed += 1
		car.wait = 0.0
	return false


## Reserve both lanes until the lateral motion finishes. Call between advances.
func request_lane(car: Dictionary, number: int) -> bool:
	if car.exited or car.source != null or abs(number - car.lane.z) != 1:
		return false
	var f: Dictionary = lanes[car.lane]
	var edge: Dictionary = data.edges[f.key.x]
	var count := int(edge.lanes_forward if f.key.y else edge.lanes_backward)
	if number < 0 or number >= count or car.d < _reach(f) + car.half:
		return false
	var room: float = car.half + _reach(f) + 3.0 * f.limit
	if f.length - car.d < room or not car.tail.is_empty() or reserved.get(f.dest) == car.id:
		return false
	if car.passed + 1 < f.bars.size() and f.bars[car.passed + 1].d - car.d < room:
		return false
	var g := _lane(f.key.x, bool(f.key.y), number)
	for other in g.queue:
		var follower: Dictionary = car if other.d > car.d else other
		var leader: Dictionary = other if other.d > car.d else car
		var closing := maxf(0, follower.v * follower.v - leader.v * leader.v)
		if leader.d - follower.d < car.half + other.half + GAP + follower.v * 1.5 + closing / (2 * BRAKE):
			return false
	car.route.clear()
	car.trim = Vector2.ZERO
	car.source = f.key
	car.start_offset = car.offset
	car.lane = g.key
	car.next = null
	g.queue.append(car)
	return true


func advance(delta: float) -> void:
	var left := delta
	while left > 0.000001:
		var dt := minf(left, 0.05)
		_step(dt)
		left -= dt
	walkers.render()


func _step(dt: float) -> void:
	walkers.advance(dt, lanes)
	# Process free approaches before yield/stop approaches, then commit transfers together.
	var moving := []
	var active := []
	var completed := []
	_priority.clear()
	for f in lanes.values():
		if f.queue.is_empty():
			continue
		f.queue.sort_custom(func(a, b): return a.d > b.d)
		active.append(f)
		if _check_priority and not f.service and f.bars.is_empty():
			var front: Dictionary = f.queue[0]
			if front.v > 0.5 and f.length - front.d - front.half <= front.v * 3.0:
				_priority[f.dest] = true
	active.sort_custom(func(a, b): return a.bars.is_empty() and not b.bars.is_empty())
	for f in active:
		var rear := INF
		for car in f.queue:
			if car.exited:
				continue
			if car.lane != f.key:
				rear = car.d - car.half
				continue
			if car.source != null:
				car.shift = minf(3.0, car.shift + dt)
				if car.shift > 2.999999:
					car.shift = 3.0
				car.offset = lerpf(car.start_offset, f.offset, smoothstep(0, 3, car.shift))
				if car.shift >= 3:
					completed.append(car)
			var remaining: float = f.length - car.d
			var gap := minf(rear - car.d - car.half - GAP, walkers.gap(f, car))
			if car.source != null:
				# Keep following the old leader while still straddling the line.
				for old in lanes[car.source].queue:
					if old.d > car.d:
						gap = minf(gap, old.d - old.half - car.d - car.half - GAP)
			var following := 1.5 + maxf(0.0, gap) / (1.6 if car.bus else 1.2)
			var lookahead: float = 15.0 + car.v * car.v / (2.0 * BRAKE) + car.half
			var pending: bool = car.passed + 1 < f.bars.size()
			if remaining < lookahead or (pending and f.bars[car.passed + 1].d - car.d < lookahead):
				if car.next == null:
					_choose(f, car)
				remaining -= car.trim.x
				var approach: float = remaining - car.half - f.setback
				if pending and car.next != null:
					# A stopped leader can project its rear across the stop line.
					# Keep a following gap even while the signal owns the stop.
					var link: Dictionary = lanes[car.next]
					for leader in link.queue:
						gap = minf(gap, remaining + leader.d - leader.half - car.half - GAP)
					# A short crossing split may be empty while the leader
					# on its far side still occupies the entire link.
					if link.length < 2.0 * car.half + GAP and link.queue.is_empty():
						var beyond: Variant = _next(link, car)
						if beyond != null:
							for leader in lanes[beyond].queue:
								gap = minf(gap, remaining + link.length + leader.d - leader.half - car.half - GAP)
				if pending:
					var bar: Dictionary = f.bars[car.passed + 1]
					var distance: float = bar.d - car.d - car.half
					if distance <= gap and _hold(car, f, bar, distance, dt):
						gap = minf(gap, distance)
				elif not _clear(f, car):
					gap = minf(gap, approach)
				elif approach <= car.v * dt + 0.5 and car.next != null:
					reserved[f.dest] = car.id
			var target := minf(minf(f.limit, following), sqrt(2.0 * BRAKE * maxf(gap, 0.0)))
			if car.next != null:
				var limit: float = lanes[car.next].limit
				var speed := minf(limit, car.bend)
				target = minf(target, sqrt(speed * speed + 2.0 * BRAKE * maxf(0, remaining - _reach(f))))
			if car.route.has(f.key):
				target = minf(target, _planned_speed(car, f))
			if car.previous != null and car.d - car.past_trim.y < _reach(f, car.past_trim.y):
				target = minf(target, car.prior_bend)
			car.v = move_toward(car.v, target, dt * ((1.1 if car.bus else 2.0) if target > car.v else BRAKE))
			var step := minf(maxf(0.0, gap), car.v * dt)
			car.d += step
			# Keep the junction until the rear clears, even across short edges.
			if not car.tail.is_empty():
				for node in car.tail.keys():
					car.tail[node] -= step
					if car.tail[node] <= 0:
						car.tail.erase(node)
						if reserved.get(node, -1) == car.id:
							reserved.erase(node)
			if gap <= 0.01:
				car.v = 0.0
			rear = car.d - car.half
			if car.d >= f.length - car.trim.x:
				moving.append(car)
	for car in completed:
		lanes[car.source].queue.erase(car)
		car.source = null
		car.shift = 0.0
	for car in moving:
		var f: Dictionary = lanes[car.lane]
		f.queue.erase(car)
		car.exited = car.next == null
		car.previous = null if car.exited else f.key
		car.prior_offset = car.offset
		car.prior_bend = car.bend
		car.past_trim = car.trim
		car.trim = Vector2.ZERO
		var overflow: float = car.d - f.length + car.past_trim.x
		if car.exited:
			for node in car.tail.keys() + [f.dest]:
				if reserved.get(node, -1) == car.id:
					reserved.erase(node)
			car.tail.clear()
		elif reserved.get(f.dest, -1) == car.id:
			car.tail[f.dest] = car.half + maxf(GAP, f.setback - 2.0) - overflow
		car.lane = car.origin_lane if car.exited else car.next
		car.d = 0.0 if car.exited else overflow + car.past_trim.y
		car.next = null
		car.passed = -1
		car.wait = 0.0
		if not car.exited:
			car.offset = lanes[car.lane].offset
			car.v = minf(car.v, lanes[car.lane].limit)
			lanes[car.lane].queue.append(car)
	for car in cars:
		if car.exited and _can_recycle(lanes[car.lane], car):
			car.exited = false
			car.d = car.reentry
			car.v = 0.0
			car.offset = lanes[car.lane].offset
			lanes[car.lane].queue.append(car)


func _basis(forward: Vector3) -> Basis:
	var side := forward.cross(Vector3.UP).normalized()
	return Basis(forward, side.cross(forward), side)


func _straight(f: Dictionary, d: float, offset: float) -> Transform3D:
	var k := clampi(f.cum.bsearch(d) - 1, 0, f.points.size() - 2)
	var a: Vector3 = f.points[k]
	var direction := a.direction_to(f.points[k + 1])
	var centre: Vector3 = a + direction * (d - f.cum[k])
	# Interpolate the heading before applying the lane offset. Otherwise
	# each shape point displaces an outer lane by several metres in one frame.
	if f.points.size() > 2:
		var i: int = k if d - f.cum[k] < f.cum[k+1] - d else k + 1
		if i > 0 and i + 1 < f.points.size():
			var span := minf(5.0, minf(f.cum[i] - f.cum[i-1], f.cum[i+1] - f.cum[i]) * 0.5)
			var t: float = d - f.cum[i]
			if absf(t) < span:
				var vertex: Vector3 = f.points[i]
				var u: Vector3 = f.points[i-1].direction_to(vertex)
				var v: Vector3 = vertex.direction_to(f.points[i+1])
				var weight := (t + span) / (2.0 * span)
				centre = vertex + (v * weight * weight - u * (1-weight) * (1-weight)) * span
				direction = u.lerp(v, weight).normalized()
	var basis := _basis(direction)
	return Transform3D(basis, centre + basis.z * offset)


func _reach(f: Dictionary, trim := 0.0) -> float:
	# Leave a straight section between adjacent turns, including short links.
	return minf(7.0, 0.45 * (f.length - trim))


func _turn(f: Dictionary, g: Dictionary, offset: float, s: float, trim: Vector2) -> Transform3D:
	# One cubic shared by both sides of the transfer. Sample in lane space,
	# so mirrored traffic, narrowing carriageways and sloping roads agree.
	var before := _reach(f, trim.x)
	var after := _reach(g, trim.y)
	var a := _straight(f, f.length - trim.x - before, offset)
	var b := _straight(g, trim.y + after, g.offset)
	var t := clampf((s + before) / maxf(before + after, 0.001), 0.0, 1.0)
	# On nearly straight splits a strongly asymmetric Bezier advances
	# the visible bumper past the simulated queue. Keep longitudinal
	# speed uniform when the tangents and lane offsets already agree.
	if absf(offset - g.offset) < 0.05 and a.basis.x.dot(b.basis.x) > 0.995:
		return Transform3D(_basis(a.basis.x.lerp(b.basis.x, t).normalized()), a.origin.lerp(b.origin, t))
	var u := a.origin + a.basis.x * before * 0.62
	var v := b.origin - b.basis.x * after * 0.62
	var p := a.origin.bezier_interpolate(u, v, b.origin, t)
	var tangent := a.origin.bezier_derivative(u, v, b.origin, t)
	if tangent.length_squared() < 0.000001:
		return Transform3D(a.basis, p)
	return Transform3D(_basis(tangent.normalized()), p)


func pose(car: Dictionary) -> Transform3D:
	var result := _path_pose(car)
	if ground.cm.is_empty() or car.half <= 0 or data.edges[car.lane.x].get("bridge", false):
		return result
	return ground.seat(result, car.half)


func _path_pose(car: Dictionary) -> Transform3D:
	var f: Dictionary = lanes[car.lane]
	if car.previous != null and car.d - car.past_trim.y < _reach(f, car.past_trim.y):
		return _turn(lanes[car.previous], f, car.prior_offset, car.d - car.past_trim.y, car.past_trim)
	if car.next != null and car.d > f.length - car.trim.x - _reach(f, car.trim.x):
		return _turn(f, lanes[car.next], car.offset, car.d - f.length + car.trim.x, car.trim)
	return _straight(f, car.d, car.offset)
