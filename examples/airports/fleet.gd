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
		var airport := path.get_file().get_basename()
		var views = {
			"SCEL": [
				["wide",Vector3(318,6,1224),Vector3(-44,1.8,46)],
				["cargo",Vector3(-325,5,1848),Vector3(-47,1.8,32)]],
			"EETN": [
				["prop",Vector3(-1320,3,-351),Vector3(-26,1.7,16)],
				["regional",Vector3(-1232,3,-271),Vector3(25,1.7,17)]],
			"EGKA": [["ground",Vector3(364,1.4,151),Vector3(-11,1.7,10)]]
		}
		for view in views[airport]:
			var target: Vector3 = view[1]
			camera.fov = 48
			camera.near = .25
			camera.position = Vector3(target.x,0,target.z) + view[2]
			camera.look_at(target)
			for i in 5:
				await process_frame
			await RenderingServer.frame_post_draw
			print(path, " ",view[0]," draw_calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME))
			root.get_texture().get_image().save_png(path.get_basename()+"-"+view[0]+".png")
		world.free()
	quit()
