extends SceneTree
## Comparación reproducible desde el puesto de conducción.
## godot --script res://addons/mapgen/cab_views.gd -- mapa.glb [osm_id] [referencia.json]

const Instancing = preload("res://addons/mapgen/gpu_instancing.gd")
const Import = preload("res://addons/mapgen/view_ranges.gd")


func _initialize() -> void:
	capture.call_deferred()


func vector(v: Array) -> Vector3:
	return Vector3(v[0], v[1], v[2])


func capture() -> void:
	var args = OS.get_cmdline_user_args()
	if args.is_empty():
		push_error("Falta la ruta del GLB.")
		quit(1)
		return
	var path = args[0]
	var metadata = args[2] if args.size() > 2 else path.get_basename() + ".json"
	var data = JSON.parse_string(FileAccess.get_file_as_string(metadata))
	if not data is Dictionary or not data.has("cab_views"):
		push_error("Genera la escena con rails.cab_views activado.")
		quit(1)
		return
	var doc = GLTFDocument.new()
	var state = GLTFState.new()
	var ext = Instancing.new()
	GLTFDocument.register_gltf_document_extension(ext)
	if doc.append_from_file(path, state) != OK:
		quit(1)
		return
	var scene = doc.generate_scene(state)
	root.add_child(scene)
	for node in scene.find_children("*", "GeometryInstance3D", true, false):
		if node.name.ends_with("-colonly") or node.name.ends_with("-occonly"):
			node.visible = false
		if node is MeshInstance3D:
			Import.apply_water(node)
		if node.has_meta("extras") and node.get_meta("extras") is Dictionary:
			Instancing.apply_view_range(node, node.get_meta("extras"))
	var env = Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = Sky.new()
	env.sky.sky_material = ProceduralSkyMaterial.new()
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	root.world_3d.environment = env
	var sun = DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-52, -34, 0)
	sun.light_energy = 1.2
	root.add_child(sun)
	var cam = Camera3D.new()
	cam.fov = 55
	cam.far = 2500
	root.add_child(cam)
	var count = 0
	for view in data.cab_views:
		if args.size() > 1 and int(view.osm_id) != int(args[1]):
			continue
		cam.position = vector(view.position)
		cam.look_at(vector(view.target))
		for frame in 4:
			await RenderingServer.frame_post_draw
		var target = "%s-cab-%d-%d-%d.jpg" % [path.get_basename(), view.osm_id, view.direction, count]
		if root.get_texture().get_image().save_jpg(target, 0.94) != OK:
			quit(1)
			return
		print(target)
		count += 1
	if count == 0:
		push_error("No hay cámaras para la vía solicitada en esta pieza.")
	quit(0 if count else 1)
