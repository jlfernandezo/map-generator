extends SceneTree
const Waves = preload("res://addons/mapgen/water_waves.gd")
const Clock = preload("res://addons/mapgen/water_clock.gd")
const Import = preload("res://addons/mapgen/view_ranges.gd")
var failures := 0


func check(ok: bool, what: String) -> void:
	if not ok:
		push_error(what)
		failures += 1


func _initialize() -> void:
	run.call_deferred()


func tile(x: float) -> MeshInstance3D:
	var mesh := PlaneMesh.new()
	mesh.size = Vector2(4, 4)
	var base := StandardMaterial3D.new()
	base.resource_name = "WaterSea"
	base.normal_texture = GradientTexture2D.new()
	mesh.material = base
	var node := MeshInstance3D.new()
	node.name = "Water"
	node.mesh = mesh
	node.position = Vector3(x, Waves.RENDER_OFFSET, 0)
	root.add_child(node, true)
	Import.apply_water(node)
	return node


func run() -> void:
	var a := tile(-2)
	var b := tile(2)
	var ma := a.get_surface_override_material(0) as ShaderMaterial
	var mb := b.get_surface_override_material(0) as ShaderMaterial
	var eye := Vector3(0, 2, 1)
	var xz := Vector2(1, 2)
	var flat := Waves.sample_at(null, xz, 3, 1, Vector2.ONE, eye)
	check(is_equal_approx(flat.height, 3.0) and is_equal_approx(flat.render_height, 3.12), "waterline")
	Waves.configure(ma, "WaterSea")
	Waves.configure(mb, "WaterSea")
	await process_frame
	await process_frame
	paused = true
	var stamp: float = ma.get_shader_parameter("wave_time")
	await process_frame
	await process_frame
	check(stamp > 0 and stamp == ma.get_shader_parameter("wave_time") and stamp == mb.get_shader_parameter("wave_time"), "pause")
	paused = false
	await process_frame
	await process_frame
	check(Clock.seconds > stamp, "resume")
	for i in 48:
		var t := float(i) * 0.25
		var l := Waves.sample(ma, a.to_global(Vector3(2, 0, 0)), t, Vector2.ONE, eye)
		var r := Waves.sample(mb, b.to_global(Vector3(-2, 0, 0)), t, Vector2.ONE, eye)
		check(l == r, "tile seam")
		var fixed := Waves.sample_at(ma, Vector2(l.position.x, l.position.z), 0, t, Vector2.ONE, eye)
		check(absf(fixed.render_height - l.height) < 0.0001, "inverse")
	Waves.configure(ma, "WaterPort")
	# Sample bow, hull centre and stern of two footprints next to the same fixed quay.
	for length_m in [5.0, 110.0]:
		for i in 20:
			for f in [-0.5, 0.0, 0.5]:
				var point := Vector2(2.0, length_m * f)
				var v := Waves.sample_at(ma, point, 0, i, Vector2(0.1, 1), eye)
				check(absf(v.height) < 0.01 and v.normal.is_normalized(), "port probes")
				var wall := Waves.sample_at(ma, Vector2(0, point.y), 0, i, Vector2(0, 1), eye)
				check(absf(wall.height) < 0.00001, "quay edge")
	Waves.configure(ma, "WaterRiver", 0)
	var p := PackedVector3Array([Vector3(0, 2.12, 0), Vector3(4, 2.12, 0), Vector3(0, 1.72, 4)])
	var masks := PackedVector2Array([Vector2.ONE, Vector2.ONE, Vector2.ONE])
	var river := Waves.sample_triangle(ma, Vector2(1, 1), p, masks, 5, eye)
	check(absf(river.height - 1.9) < 0.00001 and river.face_normal.z > 0, "sloped river")
	check(Waves.sample_triangle(ma, Vector2(5, 5), p, masks, 5, eye).is_empty(), "outside triangle")
	print("water probe failures=", failures)
	quit(1 if failures else 0)
