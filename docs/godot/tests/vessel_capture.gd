extends SceneTree

func _initialize() -> void:
	call_deferred("capture")

func capture() -> void:
	var ext := preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(ext)
	var sun := DirectionalLight3D.new()
	root.add_child(sun)
	root.msaa_3d = Viewport.MSAA_2X
	sun.rotation_degrees = Vector3(-43, -28, 0)
	sun.shadow_enabled = true
	sun.light_energy = 1.45
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(.63,.77,.89)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(.84,.92,1)
	env.ambient_light_energy = .65
	root.world_3d.environment = env
	var camera := Camera3D.new()
	root.add_child(camera)
	camera.fov = 44
	for path in OS.get_cmdline_user_args():
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(path, state) != OK:
			quit(1)
			return
		var map := doc.generate_scene(state)
		# Match editor and mapgen_streamer.gd. Proxy meshes are never render geometry.
		for proxy in map.find_children("*", "MeshInstance3D", true, false):
			if proxy.name.ends_with("-colonly") or proxy.name.ends_with("-occonly"):
				proxy.visible = false
		root.add_child(map)
		var motion := map.get_node_or_null("VesselMotion")
		var aim := Vector3(-32,1,19) if path.contains("monaco") else Vector3(67,1,-65)
		if path.contains("portales"):
			aim = Vector3(-21,1,40)
		camera.position = aim + Vector3(26,18,30)
		if path.contains("portales"):
			camera.position = aim + Vector3(5,9,18)
		if path.contains("helsinki"):
			aim = Vector3(19,2,-29)
			camera.position = aim + Vector3(31,19,26)
		camera.look_at(aim)
		if path.get_file().begins_with("fleet_"):
			var sample := map.find_child("Sample") as MeshInstance3D
			var size := sample.get_aabb().size
			var target := Vector3.UP * sample.get_aabb().end.y * .4
			camera.position = target + Vector3(.54,.39,.85) * maxf(size.x, size.y * 1.32)
			camera.look_at(target)
		for i in 6:
			await process_frame
		await RenderingServer.frame_post_draw
		var tex := root.get_texture().get_image()
		tex.save_jpg(path + ".jpg", .91)
		print(path," hulls=", motion.hulls.size() if motion else 0,
			" calls=", Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
			" primitives=", Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
		map.queue_free()
		await process_frame
	GLTFDocument.unregister_gltf_document_extension(ext)
	quit()
