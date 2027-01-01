extends SceneTree
## Run after --editor --headless --import with the Mapgen plug-in enabled.
## Pass the imported quay GLB and optionally the 400-hull marina, both under res://.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	var camera := Camera3D.new()
	root.add_child(camera)
	for path in OS.get_cmdline_user_args():
		var scene: Node = load(path).instantiate()
		root.add_child(scene)
		var quay := scene.get_node_or_null("Quay") as Node3D
		if quay:
			camera.look_at_from_position(Vector3(-79,5,-14), Vector3(-63,2,-4))
		else:
			camera.look_at_from_position(Vector3(15,18,35), Vector3.ZERO)
		var fixed := quay.global_transform if quay else Transform3D.IDENTITY
		for frame in 8:
			await process_frame
		var motion := scene.get_node("VesselMotion")
		assert(motion.hulls.size() == (2 if quay else 400))
		var water := scene.get_node_or_null("VesselWater")
		if water and not water.cells.is_empty():
			assert(motion.missed == 0 and water.last.size() > 0)
			if quay:
				assert(water.last.size() == 10 and quay.global_transform == fixed)
		print(path, " editor hulls=", motion.hulls.size(), " probes=", water.last.size() if water else 0)
		scene.queue_free()
		await process_frame
	quit()
