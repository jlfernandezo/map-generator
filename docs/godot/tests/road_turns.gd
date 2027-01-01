extends "road_flow.gd"


func corner(side: String, link: float) -> Flow:
	var data := Flow.Data.new()
	var graph := network(side, "stop")
	graph.edges[0].erase("controls")
	graph.nodes[2].position = [100, 0, link]
	graph.edges[1].points[1] = graph.nodes[2].position
	graph.edges[1].length = link
	graph.nodes.append({"position":[100,0,link + 100], "signal":-1})
	var third: Dictionary = graph.edges[1].duplicate(true)
	third.merge({"id":2, "from":2, "to":3, "length":100,
		"points":[graph.nodes[2].position, graph.nodes[3].position]}, true)
	graph.edges.append(third)
	data.graph = graph
	data._index()
	return Flow.new(data, func(_j, _p): return "Green")


func run() -> void:
	for side in ["right", "left"]:
		var sign_side := 1.0 if side == "right" else -1.0
		var flow := corner(side, 40.0)
		var start := row(82)
		start.offset = sign_side * 1.5
		var car := flow.spawn(start)
		var last := flow.pose(car)
		var tail_protected := false
		for i in 550:
			flow.advance(0.01)
			var now := flow.pose(car)
			check(now.origin.distance_to(last.origin) < 0.18, "continuous turn position")
			check(now.basis.x.dot(last.basis.x) > 0.995, "continuous turn direction")
			check(is_equal_approx(now.basis.determinant(), 1.0), "unit orientation")
			if car.lane.x == 1 and car.d < 2:
				tail_protected = true
				check(car.v < 5.0, "slow down for turn")
				check(flow.reserved.get(1) == car.id, "tail protection")
			last = now
		check(tail_protected and not flow.reserved.has(1), "reservation released")
		check(is_equal_approx(last.origin.x, 100.0 - 1.5 * sign_side), "correct outgoing side")

	var flow := corner("right", 3.0)
	var car := flow.spawn(row(70))
	flow.reserved[2] = 99
	flow.advance(7)
	check(car.lane.x == 0 and car.d <= 94.01 and car.v == 0, "wait before blocked short link")
	flow.reserved.erase(2)
	flow.advance(6)
	check(car.lane.x == 2 and flow.reserved.is_empty(), "cross both nodes after release")
	print("road_turns failures: ", failures)
	quit(failures)
