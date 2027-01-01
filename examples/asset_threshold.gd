extends SceneTree
# Render each actual baked sector alone. One draw and the expected geometry must reach the viewport.
func _initialize():
	run.call_deferred()


func paint(node, color):
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	node.material_override = material


func run():
	GLTFDocument.register_gltf_document_extension(preload("res://addons/mapgen/gpu_instancing.gd").new())
	var args := OS.get_cmdline_user_args()
	var model: Node
	if args[0].begins_with("res://"):
		model = load(args[0]).instantiate()
	else:
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(args[0], state) != OK:
			quit(1)
			return
		model = doc.generate_scene(state)
	var cam := Camera3D.new()
	root.add_child(cam)
	cam.cull_mask = 2
	for part in model.find_children("*", "GeometryInstance3D", true, false):
		part.layers = 1
	root.add_child(model)
	root.mesh_lod_threshold = 0
	RenderingServer.set_default_clear_color(Color.BLACK)
	var count := 0
	var errors := 0
	var samples := 0
	for n in model.find_children("*_near", "MeshInstance3D", true, false):
		if not n.get_meta("extras", {}).has("mapgen_prop"):
			continue
		count += 1
		var f := n.get_parent().get_node(str(n.name).trim_suffix("_near") + "_far") as MeshInstance3D
		if f.custom_aabb != n.custom_aabb or not f.custom_aabb.has_volume():
			print("Bounds mismatch ", n.name)
			errors += 1
		var bounds: AABB = n.get_aabb().merge(f.get_aabb())
		var center: Vector3 = bounds.get_center()
		var radius: float = f.visibility_range_begin
		paint(n, Color.RED)
		paint(f, Color.GREEN)
		n.layers = 2
		f.layers = 2
		cam.fov = rad_to_deg(2 * atan(0.75 * bounds.size.length() / radius))
		var culled: float = f.visibility_range_end - radius + 1
		for offset in [-0.1, -0.001, 0.0, 0.001, 0.1, 0.0, -0.001, culled]:
			cam.position = center + Vector3.BACK * (radius + offset)
			await process_frame
			await RenderingServer.frame_post_draw
			var rid := root.get_viewport_rid()
			var calls := RenderingServer.viewport_get_render_info(rid, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE, RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME)
			var tris := RenderingServer.viewport_get_render_info(rid, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE, RenderingServer.VIEWPORT_RENDER_INFO_PRIMITIVES_IN_FRAME)
			var img := root.get_texture().get_image()
			img.convert(Image.FORMAT_RGBA8)
			var pixels := img.get_data().to_int32_array()
			# Opaque RGBA8 pixels read as little-endian signed integers.
			var red := pixels.has(-16776961)
			var green := pixels.has(-16711936)
			samples += 1
			var failed: bool = calls != 1 or red == green or (offset < 0 and not red) or (offset > 0 and not green)
			if offset == culled:
				failed = calls != 0 or red or green
			if failed:
				errors += 1
				print(n.name, " offset ", offset, " calls ", calls, " triangles ", tris, " red ",red," green ",green)
		n.layers = 1
		f.layers = 1
	model.free()
	print("Baked pairs ",count," samples ",samples," errors ",errors)
	quit(int(errors > 0 or count == 0 or (args.size() > 1 and count != int(args[1]))))
