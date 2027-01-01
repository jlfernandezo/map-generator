extends SceneTree

const Lights := preload("../addons/mapgen/mapgen_traffic.gd")
const Flow := preload("../addons/mapgen/road_flow.gd")
var failures := 0
var colour := "Red"


func check(ok: bool, message: String) -> void:
	if not ok:
		failures += 1
		push_error(message)


func network(side: String, rule: String) -> Dictionary:
	var nodes := []
	var edges := []
	for i in 3:
		nodes.append({"position":[i * 100, 0, 0], "signal":-1})
	for i in 2:
		edges.append({"id":i, "from":i, "to":i+1, "points":[nodes[i].position, nodes[i+1].position],
			"length":100, "car":true, "lanes":2, "lanes_forward":1, "lanes_backward":1,
			"width":6, "oneway":false, "maxspeed":36, "in_model":true})
	edges[0].controls = [{"s":90, "forward":true, "kind":rule, "signal":0, "phase":0}]
	return {"nodes":nodes, "edges":edges, "driving_side":side}


func row(s: float) -> Dictionary:
	return {"model":"car_sedan_1", "edge":0, "lane":0, "forward":true, "speed":10.0, "offset":1.5,
		"s":s, "length":4.0, "position":[s,0,1.5]}


func make_flow(side: String, kind: String) -> Flow:
	var data := Flow.Data.new()
	data.graph = network(side, kind)
	data._index()
	return Flow.new(data, func(_j, _p): return colour)


func _initialize() -> void:
	call_deferred("run")


func run() -> void:
	for side in ["right", "left"]:
		colour = "Red"
		var flow := make_flow(side, "traffic_signals")
		var first := flow.spawn(row(50))
		var second := flow.spawn(row(40))
		flow.advance(8.0)
		check(absf(first.d - 88) < 0.2 and first.v == 0, "front bumper at red")
		check(second.d <= first.d - 6 and second.v == 0, "rear gap")
		colour = "Green"
		flow.advance(5.0)
		check(first.lane.x == 1 and first.v <= 10, "continue across edges")
		check(flow.pose(first).origin.z * (1 if side == "right" else -1) > 0, "driving side")
	var stop := make_flow("right", "stop")
	var stopped := stop.spawn(row(88))
	stopped.v = 0.0
	stop.advance(0.6)
	check(stopped.d == 88, "stop before proceeding")
	stop.advance(1.0)
	check(stopped.d > 88, "release stop")
	var yield_flow := make_flow("right", "give_way")
	var lead := yield_flow.spawn(row(60))
	yield_flow.reserved[1] = 42
	yield_flow.advance(6.0)
	check(lead.d <= 88 and lead.v == 0, "yield when occupied")
	yield_flow.reserved.clear()
	yield_flow.advance(5.0)
	check(lead.lane.x == 1, "yield release")
	colour = "Amber"
	var amber := make_flow("right", "traffic_signals")
	var near := amber.spawn(row(84))
	amber.advance(1.0)
	check(near.d > 90, "cannot brake on amber")
	# Two maps sharing an imported MultiMesh must not mutate the same resource.
	var map := Node3D.new()
	root.add_child(map)
	var copies := MultiMeshInstance3D.new()
	copies.name = "Traffic_car_sedan_1"
	var mm := MultiMesh.new()
	mm.mesh = BoxMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.instance_count = 1
	mm.set_instance_transform(0, Transform3D(Basis.IDENTITY, Vector3(50,0,1.5)))
	copies.set_meta("mapgen_poses", [Transform3D(Basis.IDENTITY, Vector3(50,0,1.5))])
	copies.multimesh = mm
	map.add_child(copies)
	var lights := Lights.new()
	lights.metadata_path = "user://test_mapgen_flow.json"
	var file := FileAccess.open(lights.metadata_path, FileAccess.WRITE)
	file.store_string(JSON.stringify({"graph":network("right", "stop"), "furniture":{"traffic":[row(50)]}}))
	file.close()
	map.add_child(lights)
	lights._process(0.5)
	check(lights._bindings.size() == 1 and copies.multimesh != mm, "isolated binding")
	check(lights.flow.cars.size() == 1 and lights.flow.cars[0].d > 50, "moving instance")
	check(lights.state_at(0, 0) == "Green" and lights.state_at(0, 1) == "Red", "opposite phases")
	DirAccess.remove_absolute(ProjectSettings.globalize_path(lights.metadata_path))
	map.free()
	print("road_flow failures: ", failures)
	quit(failures)
