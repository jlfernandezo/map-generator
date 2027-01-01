extends SceneTree

const Motion = preload("res://addons/mapgen/vessel_motion.gd")

class Water:
	extends Node
	var clock := 0.0
	var probes := 0

	func _process(delta: float) -> void:
		clock += delta

	func sample_water(p: Vector2, base: float, profile: String, shore: float) -> Vector4:
		probes += 1
		var phase := .17 * p.x + .1 * p.y + clock
		var a := .46 * smoothstep(0, 6, shore) if profile == "WaterSea" else .0
		var n := Vector3(-.17 * a * cos(phase), 1, -.1 * a * cos(phase)).normalized()
		return Vector4(n.x, n.y, n.z, base + a * sin(phase))

func _initialize() -> void:
	call_deferred("test_motion")

func test_motion() -> void:
	var water := Water.new()
	root.add_child(water)
	water.add_to_group("mapgen_water")
	var tile := Node3D.new()
	root.add_child(tile)
	tile.position.x = 100
	var quay := Node3D.new()
	tile.add_child(quay)
	var fixed := quay.global_transform
	var motion := Motion.new()
	tile.add_child(motion)
	for size in [8., 180.]:
		var hull := Motion.Hull.new()
		hull.rest = Transform3D(Basis.IDENTITY, Vector3(-96, 3.12, 2))
		hull.info = {"length":size, "beam":size * .23, "draft":size * .06, "slope":[0.,0.],
			"profile":"WaterSea", "render_offset":.12, "shore":8.}
		motion.hulls[size] = hull
		assert(hull.pose(tile.global_transform, null, .1).is_equal_approx(hull.rest))
		var other := Motion.Hull.new()
		other.rest = tile.global_transform * hull.rest
		other.info = hull.info
		for i in 120:
			water.clock = i / 60.
			var t := hull.pose(tile.global_transform, water, 1./60.)
			var adjacent := other.pose(Transform3D.IDENTITY, water, 1./60.)
			assert((tile.global_transform * t).is_equal_approx(adjacent))
			assert(t.origin.x == -96 and t.origin.z == 2 and t.basis.is_finite())
			assert(t.origin.y < 3.6 and t.origin.y > 2.64)
		print(size," m tilt ", hull.tilt," heave ", hull.heave)
	assert(water.probes == 2400)
	assert(motion.hulls[8.].tilt.length() > motion.hulls[180.].tilt.length())
	paused = true
	var frozen := water.clock
	await process_frame
	await process_frame
	assert(frozen == water.clock and fixed == quay.global_transform)
	paused = false
	var river = motion.hulls[8.]
	river.info.slope = [.03, .01]
	river.info.profile = "WaterRiver"
	var t: Transform3D = river.pose(tile.global_transform, null, 1)
	assert(is_equal_approx(t.basis.y.x / t.basis.y.y, -.03))
	assert(is_equal_approx(t.basis.y.z / t.basis.y.y, .01))
	# Missing tiles preserve the physical rest level and the river grade.
	motion.missed = 0
	var hydrostatic: Vector4 = river.measure(tile.global_transform, motion)
	assert(motion.missed == 5)
	assert(hydrostatic.is_equal_approx(Vector4(.03,.01,0.,0.)))
	var start := Time.get_ticks_usec()
	for i in 4000:
		river.pose(tile.global_transform, water, .033)
	print("400 poses x 5 probes ms ", (Time.get_ticks_usec() - start) / 10000.)
	var ext := preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(ext)
	for path in OS.get_cmdline_user_args():
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		assert(doc.append_from_file(path, state) == OK)
		var scene := doc.generate_scene(state)
		root.add_child(scene)
		await process_frame
		var live := scene.get_node("VesselMotion")
		assert(live.hulls.size() > 0)
		live.update_water(null, 0.)
		for hull in live.hulls.values():
			assert(is_equal_approx(hull.rest.origin.y, hull.info.level + hull.info.render_offset))
			assert(hull.targets.size() == 2)
		var count := water.probes
		start = Time.get_ticks_usec()
		for i in 60:
			water.clock += 1. / 60.
			live.update_water(water, 1. / 60.)
		print(path, " update ms ", (Time.get_ticks_usec() - start) / 60000.)
		assert(water.probes - count == 60 * 5 * live.hulls.size())
		var moving := 0
		for hull in live.hulls.values():
			if abs(hull.heave) > .001:
				moving += 1
			assert(abs(hull.heave) <= .46)
		print("moving ", moving, "/", live.hulls.size())
		assert(moving > 0)
		paused = true
		count = water.probes
		await process_frame
		await process_frame
		assert(count == water.probes)
		paused = false
		scene.queue_free()
		await process_frame
	GLTFDocument.unregister_gltf_document_extension(ext)
	quit()
