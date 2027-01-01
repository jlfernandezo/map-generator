extends "road_flow.gd"


func confluence(side: String) -> void:
	var graph := network(side, "stop")
	graph.edges[0].erase("controls")
	graph.nodes[1].junction = true
	var sign_side := 1 if side == "right" else -1
	graph.nodes.append({"position":[60,0,30 * sign_side],"signal":-1})
	var branch: Dictionary = graph.edges[0].duplicate(true)
	branch.merge({"id":2, "from":3, "points":[graph.nodes[3].position,graph.nodes[1].position]},true)
	graph.edges.append(branch)
	for e in graph.edges:
		var count: int = [3,4,1][e.id]
		e.merge({"oneway":true,"lanes":count,"lanes_forward":count,"lanes_backward":0,
			"width":3.5 * count,"osm_id":e.id + 1},true)
	var data := Flow.Data.new()
	# JSON also exercises the numeric node keys produced by the importer.
	data.graph = JSON.parse_string(JSON.stringify(graph))
	data._index()
	var flow := Flow.new(data, func(_j,_p): return "Green")
	var outer := flow._lane(0,true,2)
	var feeder := flow._lane(2,true,0)
	check(outer.setback > 12 and feeder.setback > 12, "protect both approaches before lane centres converge")
	check(flow._exit_lane(outer).z == 2 and flow._exit_lane(feeder).z == 3, "preserve merging lane order")


func queue_at_signal(side: String) -> void:
	var graph := network(side, "traffic_signals")
	graph.edges[0].controls[0].s = 100
	graph.edges[1].controls = [{"s":6,"forward":true,"kind":"traffic_signals","signal":1,"phase":0}]
	var data := Flow.Data.new()
	data.graph = graph
	data._index()
	var flow := Flow.new(data, func(_j,_p): return "Red")
	var leader := row(2)
	leader.merge({"edge":1, "length":8, "speed":0}, true)
	var truck := flow.spawn(leader)
	var car := flow.spawn(row(75))
	flow.advance(8.0)
	var gap: float = 100 + truck.d - truck.half - car.d - car.half
	check(gap >= Flow.GAP - 0.01 and gap < Flow.GAP + 0.1, "stop behind protruding rear at red")


func ramp_reentry(side: String) -> void:
	var graph := network(side, "stop")
	graph.edges[0].erase("controls")
	graph.edges[0].highway = "motorway_link"
	var sign_side := 1 if side == "right" else -1
	graph.nodes.append({"position":[95,0,30 * sign_side],"signal":-1})
	var main: Dictionary = graph.edges[0].duplicate(true)
	main.merge({"id":2,"to":3,"width":16,"highway":"primary",
		"points":[graph.nodes[0].position,graph.nodes[3].position]},true)
	graph.edges.append(main)
	var data := Flow.Data.new()
	data.graph = graph
	data._index()
	var flow := Flow.new(data, func(_j,_p): return "Green")
	var car := flow.spawn(row(70))
	check(car.reentry > 30 and car.reentry <= 70, "reenter beyond ramp conflict")
	var lane: Dictionary = flow.lanes[car.lane]
	lane.queue.erase(car)
	var following := flow.spawn(row(car.reentry - 10))
	check(not flow._can_recycle(lane, car), "yield to approaching ramp traffic")
	following.d = car.reentry + 20
	check(flow._can_recycle(lane, car), "reenter clear ramp")
	var split := flow._lane(1,true,0)
	split.length = 2.0
	var straight := flow._turn(lane,split,lane.offset,-3.0,Vector2.ZERO)
	check(absf(straight.origin.x - 97.0) < 0.01, "straight split preserves distance")


func run() -> void:
	for side in ["left","right"]:
		confluence(side)
		queue_at_signal(side)
		ramp_reentry(side)
	print("road_merge failures: ", failures)
	quit(failures)
