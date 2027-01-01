## Simulation in map space. One queue per directed lane, one reservation per junction.
## No physics bodies, per-car nodes or game singletons.
extends RefCounted

const Data := preload("mapgen_data.gd")
const GAP := 2.0
const BRAKE := 3.0
var walkers: RefCounted
var data: Data
var cars: Array[Dictionary] = []
var lanes := {}
var reserved := {}
var clock: Callable
var _routes := {}


func _init(source: Data, light_state: Callable) -> void:
	data = source
	clock = light_state
	walkers = preload("crosswalk_flow.gd").new(data.graph, clock)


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
	var lane := {"source":int(e.from if forward else e.to), "key":key, "dest":dest, "points":points, "cum":cum, "length":length,
		"offset":side * offset, "bars":bars, "limit":maxf(1.0, float(e.maxspeed) / 3.6), "queue":[]}
	lanes[key] = lane
	return lane


func spawn(row: Dictionary) -> Dictionary:
	var edge := int(row.edge)
	if edge < 0 or edge >= data.edges.size() or not data.edge_allows(edge, "car", not row.forward):
		return {}
	var lane := _lane(edge, row.forward, int(row.lane))
	var d := float(row.s) if row.forward else float(lane.length) - float(row.s)
	var car := {"id":cars.size(), "lane":lane.key, "d":d, "v":float(row.speed),
		"offset":float(row.offset), "half":float(row.get("length", 4.6)) * 0.5,
		"passed":-1, "wait":0.0, "next":null, "origin_lane":lane.key, "exited":false}
	for i in lane.bars.size():
		if lane.bars[i].d < d - 0.1:
			car.passed = i
	cars.append(car)
	lane.queue.append(car)
	return car


func _exit_lane(f: Dictionary) -> Variant:
	if _routes.has(f.key):
		return _routes[f.key]
	var best := -2.0
	var choice: Variant = null
	var incoming: Vector3 = (f.points[-1] - f.points[-2]).normalized()
	for out in data.edges_from(f.dest):
		var e: Dictionary = data.edges[out.edge]
		if out.edge == f.key.x or not e.in_model:
			continue
		var count := int(e.lanes_backward if out.reversed else e.lanes_forward)
		if count < 1:
			continue
		var g := _lane(out.edge, not out.reversed, mini(count - 1, f.key.z))
		var score := incoming.dot((g.points[1] - g.points[0]).normalized())
		if score > best:
			best = score
			choice = g.key
	_routes[f.key] = choice
	return choice


func _space(g: Dictionary, car: Dictionary) -> bool:
	for other in g.queue:
		if other.d - other.half < car.half + GAP:
			return false
	return true


func _clear(f: Dictionary, car: Dictionary) -> bool:
	if reserved.has(f.dest) and reserved[f.dest] != car.id:
		return false
	return car.next == null or _space(lanes[car.next], car)


func _hold(car: Dictionary, f: Dictionary, bar: Dictionary, gap: float, dt: float) -> bool:
	var rule: Dictionary = bar.rule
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
	for f in lanes.values():
		if f.queue.is_empty():
			continue
		f.queue.sort_custom(func(a, b): return a.d > b.d)
		active.append(f)
	active.sort_custom(func(a, b): return a.bars.is_empty() and not b.bars.is_empty())
	for f in active:
		var rear := INF
		for car in f.queue:
			if car.exited:
				continue
			var remaining: float = f.length - car.d
			var gap := minf(rear - car.d - car.half - GAP, walkers.gap(f, car))
			var lookahead: float = 15.0 + car.v * car.v / (2.0 * BRAKE) + car.half
			var pending: bool = car.passed + 1 < f.bars.size()
			if remaining < lookahead or (pending and f.bars[car.passed + 1].d - car.d < lookahead):
				car.next = _exit_lane(f)
				var approach: float = remaining - car.half - minf(4.0, f.length * 0.3)
				if pending:
					var bar: Dictionary = f.bars[car.passed + 1]
					var distance: float = bar.d - car.d - car.half
					if distance <= gap and _hold(car, f, bar, distance, dt):
						gap = minf(gap, distance)
				elif not _clear(f, car):
					gap = minf(gap, approach)
				elif approach <= car.v * dt + 0.5 and car.next != null:
					reserved[f.dest] = car.id
			var target := minf(f.limit, sqrt(2.0 * BRAKE * maxf(gap, 0.0)))
			car.v = move_toward(car.v, target, dt * (2.0 if target > car.v else BRAKE))
			car.d += minf(maxf(0.0, gap), car.v * dt)
			if gap <= 0.01:
				car.v = 0.0
			rear = car.d - car.half
			if car.d >= f.length:
				moving.append(car)
	for car in moving:
		var f: Dictionary = lanes[car.lane]
		f.queue.erase(car)
		if reserved.get(f.dest, -1) == car.id:
			reserved.erase(f.dest)
		car.exited = car.next == null
		car.lane = car.origin_lane if car.exited else car.next
		car.d = 0.0 if car.exited else car.d - f.length
		car.next = null
		car.passed = -1
		car.wait = 0.0
		if not car.exited:
			car.offset = lanes[car.lane].offset
			lanes[car.lane].queue.append(car)
	for car in cars:
		if car.exited and _space(lanes[car.lane], car):
			car.exited = false
			car.v = 0.0
			car.offset = lanes[car.lane].offset
			lanes[car.lane].queue.append(car)


func pose(car: Dictionary) -> Transform3D:
	var f: Dictionary = lanes[car.lane]
	var k := clampi(f.cum.bsearch(car.d) - 1, 0, f.points.size() - 2)
	var a: Vector3 = f.points[k]
	var forward: Vector3 = a.direction_to(f.points[k + 1])
	var side := forward.cross(Vector3.UP).normalized()
	var p: Vector3 = a + forward * (car.d - f.cum[k]) + side * car.offset
	return Transform3D(Basis(forward, side.cross(forward), side), p)
