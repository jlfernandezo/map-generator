extends SceneTree
## Forward+ with #45. Run exact and baseline on ccb6245, then optimized on the candidate.
## Arguments: mixed-malta.glb exact|baseline|optimized reference.bin
const DT := 1.0 / 60.0
const WARM := 24
const FRAMES := 120
const VIEWS := {
	"original": [Vector3(15,18,35), Vector3.ZERO, 75.],
	"pontoon": [Vector3(93,19,-35), Vector3(67,1,-65), 44.],
	"overview": [Vector3(0,200,210), Vector3.ZERO, 65.],
	"hidden": [Vector3(0,20,205), Vector3(0,20,350), 55.]
}

class Exact:
	extends Node
	var motion: Node
	var samples := PackedFloat32Array()
	func sample_water(xz: Vector2, level: float, profile: String, shore: float) -> Vector4:
		var v: Vector4 = motion.sample_water(xz, level, profile, shore)
		samples.append(v.w + .12)
		return v

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var mode := args[1]
	var clock: Variant = load("res://addons/mapgen/water_clock.gd")
	var material: Variant = load("res://addons/mapgen/water_material.gd")
	var waves: Variant = load("res://addons/mapgen/water_waves.gd")
	var ext := preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(ext)
	var camera := Camera3D.new()
	root.add_child(camera)
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-52,-33,0)
	root.add_child(light)
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	assert(doc.append_from_file(args[0], state) == OK)
	var scene := doc.generate_scene(state)
	# Match editor and mapgen_streamer.gd. Proxy meshes are never render geometry.
	for proxy in scene.find_children("*", "MeshInstance3D", true, false):
		if proxy.name.ends_with("-colonly") or proxy.name.ends_with("-occonly"):
			proxy.visible = false
	var mats := []
	for node in scene.find_children("Water*", "MeshInstance3D", true, false):
		material.apply_water(node, 1., false)
		for i in node.mesh.get_surface_count():
			var mat: ShaderMaterial = node.get_surface_override_material(i)
			if mat:
				mats.append(mat)
	root.add_child(scene)
	var motion := scene.get_node("VesselMotion")
	motion.set_process(false)
	motion.surfaces = get_nodes_in_group(&"mapgen_vessel_surfaces")
	var exact := Exact.new()
	exact.motion = motion
	var file := FileAccess.open(args[2], FileAccess.WRITE if mode == "exact" else FileAccess.READ)
	var fleet: Array = motion.hulls.values()
	assert(fleet.size() == 400 and mats.size() > 0)
	for key in VIEWS:
		var view: Array = VIEWS[key]
		camera.fov = view[2]
		camera.look_at_from_position(view[0], view[1])
		motion.eye = camera.global_position
		motion.update_water(null, 0.)
		var times := PackedInt64Array()
		var err := Vector2.ZERO
		var clips := 0
		var near := Vector2.ZERO
		var probes := 0
		var misses := 0
		var planes := camera.get_frustum()
		var visible := []
		for hull in fleet:
			var inside := true
			for plane in planes:
				if plane.distance_to(hull.rest.origin) > 1.6 * hull.info.length:
					inside = false
			visible.append(inside)
		for frame in range(-WARM, FRAMES):
			clock.seconds = 20. + frame * DT
			exact.samples.clear()
			var start := Time.get_ticks_usec()
			motion.update_water(exact if mode == "exact" else motion, DT)
			var duration := Time.get_ticks_usec() - start
			if frame < 0:
				continue
			times.append(duration)
			if mode == "optimized":
				misses += motion.missed
			var truth := PackedFloat32Array()
			if mode != "exact":
				truth = file.get_var()
			for i in fleet.size():
				var h = fleet[i]
				if mode == "exact":
					truth.append_array(PackedFloat32Array([h.heave, h.tilt.x, h.tilt.y, exact.samples[i*5]]))
					probes += 5
					continue
				if mode == "baseline":
					if h.elapsed == 0.:
						probes += 5
				elif h.sampled:
					probes += 5
				if not visible[i]:
					continue
				var normal := Vector3(-h.tilt.x,1.,h.tilt.y)
				var target := Vector3(-truth[i*4+1],1.,truth[i*4+2])
				var diff := Vector2(absf(h.heave - truth[i*4]), rad_to_deg(normal.angle_to(target)))
				err = err.max(diff)
				if camera.position.distance_to(h.rest.origin) - h.info.length * .5 < 45.:
					near = near.max(diff)
				var relative: float = h.heave + h.rest.origin.y - truth[i*4+3]
				if relative >= h.info.draft or relative <= -.7:
					clips += 1
			if mode == "exact":
				file.store_var(truth)
		for mat in mats:
			waves.set_time(mat, clock.seconds)
		for i in 4:
			await process_frame
		await RenderingServer.frame_post_draw
		times.sort()
		var total := 0
		for t in times:
			total += t
		print(mode," ",key, " visible=",visible.count(true)," us p50/p95=", times[FRAMES/2],"/",times[FRAMES*95/100],
			" probes/frame=",probes / float(FRAMES)," us/probe=", str(total / float(probes)) if probes else "n/a",
			" calls=",Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
			" error m/deg=",err," near=",near," clips=",clips, " misses=", misses if mode=="optimized" else -1)
	file.close()
	exact.free()
	GLTFDocument.unregister_gltf_document_extension(ext)
	quit()
