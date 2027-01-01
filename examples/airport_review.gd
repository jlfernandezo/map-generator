extends SceneTree

func _initialize():
	run.call_deferred()

func run():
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
	sun.directional_shadow_max_distance = 600
	for path in OS.get_cmdline_user_args():
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(path,state) != OK:
			quit(1)
			return
		var world := doc.generate_scene(state)
		root.add_child(world)
		var scl := path.get_file().begins_with("SCEL")
		var target := Vector3(-322,5,670) if scl else Vector3(-90,0,0)
		var offset := Vector3(73,46,104) if scl else Vector3(490,820,830)
		camera.fov = 48 if scl else 58
		camera.near = 2 if scl else 25
		camera.position = target + offset
		camera.look_at(target)
		for i in 5:
			await process_frame
		await RenderingServer.frame_post_draw
		print(path, " draw_calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME))
		root.get_texture().get_image().save_png(path.get_basename()+".png")
		world.free()
	quit()
