## Real GLB + importer + runtime. Arguments: map base path, shot list JSON, output prefix.
extends SceneTree

const Lights := preload("../addons/mapgen/mapgen_traffic.gd")
const SkyRig := preload("../addons/mapgen/mapgen_environment.gd")
const Importer := preload("../addons/mapgen/gpu_instancing.gd")


func _initialize() -> void:
	call_deferred("run")


func vec(p: Array) -> Vector3:
	return Vector3(p[0],p[1],p[2])


func run() -> void:
	var args := OS.get_cmdline_user_args()
	var extension := Importer.new()
	GLTFDocument.register_gltf_document_extension(extension)
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(args[0] + ".glb", state) != OK:
		quit(1)
		return
	var scene := doc.generate_scene(state) as Node3D
	root.add_child(scene)
	var lights := Lights.new()
	lights.metadata_path = args[0] + ".json"
	scene.add_child(lights)
	lights.set_process(false)
	if lights.flow == null or lights.flow.cars.size() != lights.flow.data.meta.furniture.traffic.size():
		push_error("Incomplete GLB traffic binding")
		quit(1)
		return
	if args[1] == "trace":
		# Optional replay seed varies initial approach speeds only. Keep
		# every allocated vehicle, lane, starting pose and stopped queue.
		if args.size() > 3 and int(args[3]) != 0:
			var rng := RandomNumberGenerator.new()
			rng.seed = int(args[3])
			for car in lights.flow.cars:
				car.v *= rng.randf_range(0.7, 1.0)
		trace(lights, args[2])
		scene.free()
		GLTFDocument.unregister_gltf_document_extension(extension)
		quit()
		return
	var rig := SkyRig.new()
	rig.atmosphere_json = lights.metadata_path
	rig.latitude = lights.flow.data.meta.origin.lat
	rig.hour = 13.5
	scene.add_child(rig)
	var cam := Camera3D.new()
	scene.add_child(cam)
	cam.current = true
	cam.far = 650
	root.msaa_3d = Viewport.MSAA_4X
	var shots: Array = JSON.parse_string(FileAccess.get_file_as_string(args[1]))
	var tick := 0
	print("vehicles ", lights.flow.cars.size(), " bindings ", lights._bindings.size())
	for shot in shots:
		while tick < int(shot.tick):
			lights._process(0.05)
			tick += 1
		cam.fov = shot.get("fov", 55)
		cam.look_at_from_position(vec(shot.eye), vec(shot.target))
		for i in 3:
			await RenderingServer.frame_post_draw
		var path: String = args[2] + shot.name + ".jpg"
		var error := root.get_texture().get_image().save_jpg(path, 0.94)
		print(path, " error=", error, " calls=", Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
			" primitives=", Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
	scene.free()
	GLTFDocument.unregister_gltf_document_extension(extension)
	quit()


func trace(lights: Node, path: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	var times := []
	var kinds := {}
	var groups := {}
	for row in lights.flow.data.meta.furniture.traffic:
		kinds[row._car.id] = row.kind
	for binding in lights._bindings:
		var id: int = binding[2].id
		groups[id] = groups.get(id, 0) + 1
	for tick in 1200:
		var start := Time.get_ticks_usec()
		lights._process(0.05)
		times.append(Time.get_ticks_usec() - start)
		for car in lights.flow.cars:
			if car.exited:
				continue
			var p: Transform3D = lights.flow.pose(car)
			file.store_line("%d,%d,%d,%f,%f,%f,%f,%f,%f,%f,%s" % [tick+1, car.id, car.lane.x,
				p.origin.x, p.origin.y, p.origin.z, p.basis.x.x, p.basis.x.z, car.half, car.v, kinds[car.id]])
	times.sort()
	print(path, " fleet=", groups.size(), " min_bindings=", groups.values().min(),
		" max_bindings=", groups.values().max(), " median_us=", times[600], " p95_us=", times[1140])
