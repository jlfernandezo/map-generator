extends SceneTree

func _initialize():
	run.call_deferred()

func run():
	var ext = preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(ext)
	var camera := Camera3D.new()
	root.add_child(camera)
	camera.far = 9000
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("cad7e1")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("eff5ff")
	env.ambient_light_energy = .36
	camera.environment = env
	var sun := DirectionalLight3D.new()
	root.add_child(sun)
	sun.rotation_degrees = Vector3(-38, 42, 0)
	sun.light_energy = .53
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 180
	for path in OS.get_cmdline_user_args():
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(path,state) != OK:
			quit(1)
			return
		var world := doc.generate_scene(state)
		root.add_child(world)
		var copies := 0
		for node in world.find_children("Aircraft_*", "MultiMeshInstance3D", true, false):
			if node.name.ends_with("_near"):
				assert(node.visibility_range_end > 0)
				copies += node.multimesh.instance_count
			if node.name.ends_with("_far"):
				assert(node.visibility_range_begin > 0)
		print("Aircraft instances ", copies)
		var scl := path.get_file().begins_with("SCEL")
		var target := Vector3(-311,4.5,715) if scl else Vector3(364,1.4,151)
		var offset := Vector3(22,-2.7,-35) if scl else Vector3(-11,.3,10)
		camera.fov = 48 if scl else 46
		camera.near = .25
		camera.position = target + offset
		camera.look_at(target)
		for i in 5:
			await process_frame
		await RenderingServer.frame_post_draw
		print(path, " draw_calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME))
		root.get_texture().get_image().save_png(path.get_basename()+"-ground.png")
		world.free()
	quit()
