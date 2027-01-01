extends SceneTree

const Flow := preload("../addons/mapgen/road_flow.gd")
const Fixture := preload("road_flow.gd")
var failures := 0
var green := false


func check(value: bool, label: String) -> void:
	if not value:
		push_error(label)
		failures += 1


func _initialize() -> void:
	var fixture := Fixture.new()
	for side in ["right", "left"]:
		var data := Flow.Data.new()
		data.graph = fixture.network(side, "stop")
		data.graph.edges[0].erase("controls")
		data.graph.edges[0].osm_id = 12
		data.graph.crosswalks = [{"node":1,"way":12,"ends":[[100,0,-3],[100,0,3]],"depth":3,
			"signal":0, "phase":0, "signalised":true}]
		data._index()
		green = false
		var flow := Flow.new(data, func(_j, phase): return "Green" if green and phase == 1 else "Red")
		var person: Dictionary = flow.walkers.add(Vector3(100,0,-4))
		flow.advance(2)
		check(not person.active, "wait for green")
		var car := flow.spawn(fixture.row(60))
		green = true
		flow.advance(0.5)
		check(person.active and person.progress > 0, "start crossing")
		green = false
		flow.advance(4.8)
		check(person.active and car.d <= 95.5 and car.v < 0.5, "hold until clear")
		flow.advance(3)
		check(not person.active and person.start.z > 3 and car.v > 0, "finish after red and release traffic")
		var fast := Flow.new(data, func(_j, _p): return "Green")
		var waiting: Dictionary = fast.walkers.add(Vector3(100,0,4))
		fast.spawn(fixture.row(80))
		fast.advance(1.2)
		check(not waiting.active, "avoid vehicle already committed")
		data.graph.crosswalks[0].signal = -1
		data.graph.crosswalks[0].signalised = false
		var plain := Flow.new(data, func(_j, _p): return "Red")
		var unsignalled: Dictionary = plain.walkers.add(Vector3(100,0,-4))
		plain.advance(1.5)
		check(unsignalled.active, "unsignalised zebra")
	fixture.free()
	print("crosswalk failures: ", failures)
	quit(failures)
