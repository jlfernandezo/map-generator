extends "road_flow.gd"


func build(graph: Dictionary) -> Flow:
	var data := Flow.Data.new()
	data.graph = graph
	data._index()
	return Flow.new(data, func(_j, _p): return "Green")


func run() -> void:
	for side in ["right", "left"]:
		var graph := network(side, "traffic_signals")
		graph.edges[0].erase("controls")
		graph.edges[0].merge({"lanes":4, "lanes_forward":2, "lanes_backward":2, "width":12}, true)
		graph.edges[1].maxspeed_forward = 18
		graph.edges[1].maxspeed_backward = 27
		var f := build(graph)
		check(is_equal_approx(f._lane(1, false, 0).limit, 7.5), "reverse speed")
		var start := row(20)
		var sign_side := -1.0 if side == "left" else 1.0
		start.offset *= sign_side
		var car := f.spawn(start)
		var other := row(12)
		other.lane = 1
		other.offset = sign_side * 4.5
		f.spawn(other)
		check(not f.request_lane(car, 1), "unsafe rear gap")
		f = build(graph)
		car = f.spawn(start)
		check(f.request_lane(car, 1), "clear adjacent lane")
		f.advance(1.5)
		check(is_equal_approx(car.offset, sign_side * 3.0), "mirrored midpoint")
		check(not f.request_lane(car, 0), "no double change")
		f.advance(2.0)
		check(f.lanes[car.origin_lane].queue.is_empty(), "release source")
		check(is_equal_approx(car.offset, sign_side * 4.5), "target centre")
		f.advance(4.4)
		check(car.lane.x == 0 and car.v < 6, "anticipate lower limit")
		f.advance(2)
		check(car.lane.x == 1 and car.v <= 5, "lower limit")
		f = build(graph)
		car = f.spawn(start)
		var slow := row(30)
		slow.speed = 0
		var leader := f.spawn(slow)
		check(f.request_lane(car, 1), "adjacent lane free")
		f.advance(2.5)
		check(leader.d - car.d >= 5.99, "keep source leader gap")
		f = build(graph)
		f.occupied_crossings[1] = true
		car = f.spawn(start)
		f.advance(10)
		check(car.v == 0 and car.d <= 94, "occupied crossing")
		f.occupied_crossings.erase(1)
		f.advance(4)
		check(car.lane.x == 1, "crossing clear")
		var bus := row(20)
		bus.merge({"model":"bus_1", "length":12, "speed":0}, true)
		graph.edges[0].merge({"highway":"busway", "car":false,
			"controls":[{"kind":"bus_stop","s":50,"forward":true,"dwell":4}]}, true)
		f = build(graph)
		check(f.spawn(start).is_empty(), "exclusive busway")
		var coach := f.spawn(bus)
		f.advance(1)
		check(is_equal_approx(coach.v, 1.1), "bus acceleration")
		f.advance(8)
		check(coach.v == 0 and absf(coach.d - 44) < 0.1 and f.reserved.is_empty(), "bus dwell")
		f.advance(14)
		check(coach.lane.x == 1, "bus returns to street")
		var merge := network(side, "give_way")
		merge.nodes.append({"position":[100,0,-100],"signal":-1})
		var branch: Dictionary = merge.edges[1].duplicate(true)
		branch.merge({"id":2,"from":3,"to":1,"points":[merge.nodes[3].position,merge.nodes[1].position]},true)
		merge.edges.append(branch)
		f = build(merge)
		car = f.spawn(row(88))
		car.v = 0
		var main := row(80)
		main.edge = 2
		f.spawn(main)
		f.advance(1)
		check(car.d == 88, "yield to approaching vehicle")
		f.advance(7)
		check(car.lane.x == 1, "release after priority traffic")
	print("road_behavior failures: ", failures)
	quit(failures)
