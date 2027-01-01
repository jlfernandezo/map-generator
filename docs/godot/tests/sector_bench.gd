## Godot 4.5.1 Forward+. Pass the absolute GLB path after --.
extends SceneTree

const Instancing := preload("../addons/mapgen/gpu_instancing.gd")


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var path := OS.get_cmdline_user_args()[0]
	var track: Array = JSON.parse_string(FileAccess.get_file_as_string(path.get_base_dir() + "/camera.json"))
	var extension := Instancing.new()
	GLTFDocument.register_gltf_document_extension(extension)
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var start := Time.get_ticks_usec()
	if doc.append_from_file(path, state) != OK:
		quit(1)
		return
	var scene := doc.generate_scene(state)
	var load_ms := (Time.get_ticks_usec() - start) / 1000.0
	GLTFDocument.unregister_gltf_document_extension(extension)
	root.add_child(scene)
	var sectors := scene.find_children("*", "MultiMeshInstance3D", true, false)
	var meshes := {}
	var copies := 0
	var geometry_bytes := 0
	for sector in sectors:
		var mm: MultiMesh = sector.multimesh
		copies += mm.instance_count
		if not meshes.has(mm.mesh):
			meshes[mm.mesh] = true
			for surface in mm.mesh.get_surface_count():
				var flags: int = mm.mesh.surface_get_format(surface)
				var vertices: int = mm.mesh.surface_get_array_len(surface)
				var stride := RenderingServer.mesh_surface_get_format_vertex_stride(flags, vertices)
				stride += RenderingServer.mesh_surface_get_format_normal_tangent_stride(flags, vertices)
				stride += RenderingServer.mesh_surface_get_format_attribute_stride(flags, vertices)
				geometry_bytes += stride * vertices + mm.mesh.surface_get_array_index_len(surface) * (2 if vertices < 65536 else 4)
	var camera := Camera3D.new()
	camera.far = 180
	root.add_child(camera)
	var viewport := root.get_viewport_rid()
	RenderingServer.viewport_set_measure_render_time(viewport, true)
	var cpu := []
	var calls := 0
	var triangles := 0
	var visible := 0
	for i in range(-20, 100):
		var a: Array = track[maxi(i, 0)]
		var b: Array = track[maxi(i, 0) + 1]
		camera.position = Vector3(a[0], 3, -a[1])
		camera.look_at(Vector3(b[0], 3, -b[1]))
		await RenderingServer.frame_post_draw
		if i >= 0:
			cpu.append(RenderingServer.viewport_get_measured_render_time_cpu(viewport))
			calls += root.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_DRAW_CALLS_IN_FRAME)
			triangles += root.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_PRIMITIVES_IN_FRAME)
			visible += root.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_OBJECTS_IN_FRAME)
	cpu.sort()
	print(JSON.stringify({"path":path, "load_ms":load_ms, "copies":copies, "sectors":sectors.size(),
		"meshes":meshes.size(), "geometry_B":geometry_bytes, "transform_B":48 * copies,
		"cpu_ms":[cpu[49],cpu[94]], "calls":calls / 100.0, "triangles":triangles / 100.0,
		"objects":visible / 100.0}))
	quit(0 if calls > 0 and copies > 0 else 1)
