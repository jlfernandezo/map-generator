extends SceneTree
## Optional Forward+ integration check. Pass examples/vessel_quay.py output and a map GLB.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	var path := "res://addons/mapgen/water_material.gd"
	if not ResourceLoader.exists(path):
		print("Skipped: water_material.gd unavailable")
		quit()
		return
	var water: Variant = load(path)
	var clock: Variant = load("res://addons/mapgen/water_clock.gd")
	var ext := preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(ext)
	var camera := Camera3D.new()
	root.add_child(camera)
	camera.look_at_from_position(Vector3(-79,5,-14), Vector3(-63,2,-4))
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-52,-33,0)
	root.add_child(sun)
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = Sky.new()
	env.sky.sky_material = ProceduralSkyMaterial.new()
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	root.world_3d.environment = env
	for file in OS.get_cmdline_user_args():
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		assert(doc.append_from_file(file, state) == OK)
		var scene := doc.generate_scene(state)
		for node in scene.find_children("Water*", "MeshInstance3D", true, false):
			water.apply_water(node)
		root.add_child(scene)
		var motion := scene.get_node("VesselMotion")
		var adapter := scene.get_node("VesselWater")
		var quay := scene.get_node_or_null("Quay") as Node3D
		var fixed := quay.global_transform if quay else Transform3D.IDENTITY
		if not quay:
			camera.look_at_from_position(Vector3(15, 18, 35), Vector3.ZERO)
		var peaks := {}
		for frame in 12:
			await process_frame
			for key in motion.hulls:
				var hull = motion.hulls[key]
				peaks[key] = maxf(peaks.get(key, 0.), absf(hull.heave))
				if quay:
					assert(quay.global_transform == fixed)
					var origin: Vector3 = hull.rest.origin
					var xz := Vector2(origin.x, origin.z)
					var hit: Dictionary = adapter.probe(xz, camera.global_position)
					assert(not hit.is_empty())
					assert(absf(hit.height + .12 - hit.render_height) < .00001)
					assert(absf(hit.render_height - origin.y - hull.heave) < hull.info.draft)
					assert(origin.z + hull.info.beam * .5 < 0.)
		print(file," hulls ",peaks.size()," cached probes ",adapter.last.size()," motion ", peaks if quay else peaks.values().max())
		assert(peaks.values().max() > .001)
		assert(adapter.last.size() == peaks.size() * 5)
		if quay:
			assert(peaks.size() == 2 and peaks.values().min() > .0001)
		var start := Time.get_ticks_usec()
		for i in 48:
			motion.update_water(motion, 1./60.)
		print("exact update ms ", (Time.get_ticks_usec() - start) / 48000.)
		paused = true
		var frozen: float = clock.seconds
		await process_frame
		await process_frame
		assert(clock.seconds == frozen)
		await RenderingServer.frame_post_draw
		root.get_texture().get_image().save_jpg(file + ".waves.jpg", .93)
		paused = false
		scene.queue_free()
		await process_frame
	GLTFDocument.unregister_gltf_document_extension(ext)
	quit()
