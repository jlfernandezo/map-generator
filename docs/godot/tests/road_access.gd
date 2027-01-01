extends "road_flow.gd"


func scenario(side: String, blocked: bool, closed: bool, angle := 0.0) -> Flow:
	var graph := network(side, "stop")
	graph.edges[0].erase("controls")
	var sign_side := 1 if side == "right" else -1
	for e in graph.edges:
		e.merge({"lanes":3, "lanes_forward":3, "lanes_backward":0, "oneway":true,
			"width":9, "osm_id":7, "highway":"primary"}, true)
	graph.nodes.append({"position":[100,0,25*sign_side],"signal":-1})
	graph.nodes.append({"position":[150,0,25*sign_side],"signal":-1})
	graph.nodes.append({"position":[150,0,0],"signal":-1})
	graph.edges[1].to = 5
	graph.edges[1].points[1] = graph.nodes[5].position
	for pair in [[1,3], [3,4], [4,5], [5,2]]:
		var e: Dictionary = graph.edges[0].duplicate(true)
		e.merge({"id":graph.edges.size(),"from":pair[0],"to":pair[1],
			"points":[graph.nodes[pair[0]].position,graph.nodes[pair[1]].position]},true)
		if pair[0] != 5:
			e.merge({"lanes":1,"lanes_forward":1,"width":3.8,"highway":"service","osm_id":8},true)
		if closed and pair[0] == 4:
			e.car = false
		graph.edges.append(e)
	if angle != 0.0:
		for n in graph.nodes:
			var p := Vector3(n.position[0], 0, n.position[2]).rotated(Vector3.UP, angle) + Vector3(342,0,-71)
			n.position = [p.x, p.y, p.z]
		for e in graph.edges:
			e.points = [graph.nodes[e.from].position, graph.nodes[e.to].position]
			e.osm_id += 186402
	var data := Flow.Data.new()
	data.graph = graph
	if blocked:
		data.meta = {"furniture":{"parked_cars":[[126,0,25*sign_side,0]]}}
	data._index()
	return Flow.new(data, func(_j,_p): return "Green")


func run() -> void:
	var ground := Flow.Ground.new({"nx":2,"ny":2,"x":0,"y":0,"dx":10,"dy":10,"cm":[0,100,200,400]})
	check(is_equal_approx(ground.height(Vector3(7,0,-2)),1.35), "terrain below diagonal")
	check(is_equal_approx(ground.height(Vector3(2,0,-7)),1.85), "terrain above diagonal")
	for side in ["right","left"]:
		var vehicle := row(65)
		vehicle.kind = "sedan"
		vehicle.lane = 2
		vehicle.offset = 3 if side == "right" else -3
		for blocked in [false,true]:
			var skipped := scenario(side, blocked, not blocked)
			check(skipped.spawn(vehicle).route.is_empty(), "occupied or closed access rejected")
		var flow := scenario(side,false,false)
		var car := flow.spawn(vehicle)
		check(car.route.size() == 4, "mapped route to curb lane")
		check(flow.visits.plan(vehicle,car.lane).is_empty(), "one arrival per approach")
		for angle in [0.37, -1.28, 3.0]:
			var transformed := scenario(side, false, false, angle)
			check(transformed.spawn(vehicle).route == car.route, "route invariant under rigid motion and id change")
		var traversed := {}
		var previous := flow.pose(car)
		for i in 780:
			flow.advance(0.05)
			var p := flow.pose(car)
			check(p.origin.distance_to(previous.origin) < 0.8, "no jumps")
			check(p.basis.x.dot(previous.basis.x) > 0.90, "continuous heading")
			traversed[car.lane.x] = true
			previous = p
			if car.lane.x == 5:
				break
		check(traversed.has_all([2,3,4,5]) and car.lane.z == 2, "rejoin at curb")
	print("road_access failures: ", failures)
	quit(failures)
