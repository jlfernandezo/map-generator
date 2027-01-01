## Run from docs/godot: godot --headless --script tests/traffic_pose_bench.gd
## Isolates CPU pose evaluation and transform writes, not rendering or simulation.
extends SceneTree

const Lights := preload("../addons/mapgen/mapgen_traffic.gd")
const Flow := preload("../addons/mapgen/road_flow.gd")
const COUNT := 256
const REPEATS := 40


class Recorder:
	var transforms: Array[Transform3D] = []

	func set_instance_transform(i: int, t: Transform3D) -> void:
		transforms[i] = t


func baseline(lights: Lights) -> void:
	for b in lights._bindings:
		var car: Dictionary = b[2]
		var pose := lights.flow.pose(car)
		if car.exited:
			pose.basis = Basis.IDENTITY.scaled(Vector3.ZERO)
		b[0].set_instance_transform(b[1], b[3] * pose * b[4])


func sample(callback: Callable) -> float:
	var start := Time.get_ticks_usec()
	for i in REPEATS:
		callback.call()
	return float(Time.get_ticks_usec() - start) / REPEATS


func _initialize() -> void:
	var lights := Lights.new()
	var data := Flow.Data.new()
	data.graph = {"nodes":[{"position":[0,0,0]}, {"position":[3000,30,0]}],
		"edges":[{"from":0, "to":1, "points":[[0,0,0],[1500,10,5],[3000,30,0]],
		"length":3000, "car":true, "lanes":2, "lanes_forward":1, "lanes_backward":1,
		"width":6, "oneway":false, "maxspeed":36, "in_model":true}]}
	data._index()
	lights.flow = Flow.new(data, lights.state_at)
	var out := Recorder.new()
	out.transforms.resize(COUNT * 3)
	for i in COUNT:
		var car := lights.flow.spawn({"edge":0, "lane":0, "forward":true, "speed":10.0,
			"offset":1.5, "s":i * 10.0})
		car.exited = i % 11 == 0
		for j in 3:
			var correction := Transform3D(Basis.IDENTITY, Vector3(0, -j * 0.01, 0))
			lights._bindings.append([out, i * 3 + j, car, Transform3D.IDENTITY, correction])
	for frame in 2:
		baseline(lights)
		var expected := out.transforms.duplicate()
		out.transforms.fill(Transform3D.IDENTITY)
		lights._update_instances()
		if expected != out.transforms:
			push_error("Changed instance transforms")
			lights.free()
			quit(1)
			return
		for car in lights.flow.cars:
			car.d += 1.0
			car.exited = not car.exited
	var before := []
	var after := []
	for i in 7:
		if i % 2 == 0:
			before.append(sample(baseline.bind(lights)))
		after.append(sample(lights._update_instances))
		if i % 2 == 1:
			before.append(sample(baseline.bind(lights)))
	before.sort()
	after.sort()
	print("256 cars x 3, median microseconds per update with recorder: ", before[3], " -> ", after[3])
	lights.free()
	quit()
