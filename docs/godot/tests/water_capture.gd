extends SceneTree
## Render a fixed view of the Valparaíso mixto regression, in metres.
## Arguments: input.glb output_prefix [frame_count] [strength]
const Import = preload("res://addons/mapgen/view_ranges.gd")
const Instancing = preload("res://addons/mapgen/gpu_instancing.gd")
const Waves = preload("res://addons/mapgen/water_waves.gd")


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var args := OS.get_cmdline_user_args()
	var count := int(args[2]) if args.size() > 2 else 1
	var strength := float(args[3]) if args.size() > 3 else 1.0
	var ext := Instancing.new()
	GLTFDocument.register_gltf_document_extension(ext)
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(args[0], state) != OK:
		quit(1)
		return
	var scene := doc.generate_scene(state)
	root.add_child(scene)
	var materials: Array[ShaderMaterial] = []
	for node in scene.find_children("*", "MeshInstance3D", true, false):
		Import.apply_water(node, strength, false)
		if not node.name.begins_with("Water"):
			continue
		for i in node.mesh.get_surface_count():
			var mat := node.get_surface_override_material(i) as ShaderMaterial
			if mat:
				materials.append(mat)
				print("water ", node.mesh.surface_get_material(i).resource_name, " ", mat.get_shader_parameter("amplitudes"))
	if materials.is_empty():
		push_error("No mapgen water material")
		quit(1)
		return
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = Sky.new()
	env.sky.sky_material = ProceduralSkyMaterial.new()
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.82
	root.world_3d.environment = env
	var sun := DirectionalLight3D.new()
	root.add_child(sun)
	sun.look_at(Vector3(1.0, -0.43, -0.42))
	sun.light_energy = 1.35
	var camera := Camera3D.new()
	root.add_child(camera)
	camera.current = true
	camera.fov = 52
	camera.far = 1100
	camera.look_at_from_position(Vector3(431, -6.8, -90), Vector3(350, -17, -68))
	for i in 4:
		await RenderingServer.frame_post_draw
	var times := []
	for i in count:
		var start := Time.get_ticks_usec()
		for mat in materials:
			Waves.set_time(mat, 9.0 + i / 24.0)
		await RenderingServer.frame_post_draw
		times.append(Time.get_ticks_usec() - start)
		if root.get_texture().get_image().save_png(args[1] + ("%04d.png" % i)) != OK:
			quit(1)
			return
	times.sort()
	print("calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		" primitives=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME),
		" median_us=", times[times.size() / 2])
	scene.free()
	GLTFDocument.unregister_gltf_document_extension(ext)
	quit()
