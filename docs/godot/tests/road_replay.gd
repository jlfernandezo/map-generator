extends "road_flow.gd"


func run() -> void:
	var args := OS.get_cmdline_user_args()
	var scene := Node3D.new()
	root.add_child(scene)
	var meta: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var groups := {}
	for vehicle in meta.furniture.traffic:
		if not groups.has(vehicle.model):
			groups[vehicle.model] = []
		var p: Array = vehicle.position
		groups[vehicle.model].append(Transform3D(Basis.IDENTITY, Vector3(p[0],p[1],p[2])))
	for model in groups:
		var copies := MultiMeshInstance3D.new()
		copies.name = "Traffic_" + model
		var mm := MultiMesh.new()
		mm.mesh = BoxMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.instance_count = groups[model].size()
		copies.multimesh = mm
		copies.set_meta("mapgen_poses", groups[model])
		scene.add_child(copies)
	var lights := Lights.new()
	lights.metadata_path = args[0]
	scene.add_child(lights)
	var flow := lights.flow
	check(flow.cars.size() == meta.furniture.traffic.size(), "all bound")
	var times := []
	var over := 0
	var overlap := 0
	var distance := 0.0
	var transfers := 0
	var previous := {}
	var log_file := FileAccess.open(args[1], FileAccess.WRITE)
	log_file.store_line("seconds,over_limit,overlap,stopped")
	for i in 1200:
		var start := Time.get_ticks_usec()
		lights._process(0.05)
		times.append(Time.get_ticks_usec() - start)
		var stopped := 0
		var excess := 0
		var contact := 0
		for lane in flow.lanes.values():
			var queue: Array = lane.queue.duplicate()
			queue.sort_custom(func(a,b): return a.d > b.d)
			var rear := INF
			for car in queue:
				if rear < car.d + car.half - 0.01:
					contact += 1
				rear = car.d - car.half
				if car.v > lane.limit + 0.01:
					excess += 1
				if car.v < 0.1:
					stopped += 1
				if previous.get(car.id,car.lane) != car.lane and car.previous != null:
					transfers += 1
				previous[car.id] = car.lane
				distance += car.v * 0.05
		over += excess
		overlap += contact
		log_file.store_csv_line(PackedStringArray([str((i+1)*0.05),str(excess),str(contact),str(stopped)]))
	times.sort()
	print("fleet=",flow.cars.size()," groups=",groups.size()," median_us=",times[600],
		" p95_us=",times[1140]," overspeed_samples=",over," overlap_samples=",overlap,
		" transfers=",transfers," integrated_m=",roundi(distance))
	scene.free()
	quit(failures)
