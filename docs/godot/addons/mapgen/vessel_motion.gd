extends Node
## Local +X is the bow, -Z port. All probes use the immutable, upright world pose.
## One pausable provider in group mapgen_water implements
## sample_water(world_xz, physical_y, profile, shore_m) -> Vector4(normal.xyz, physical_y).
## It owns the common wave clock. No provider means hydrostatic equilibrium.

class Hull:
	var rest: Transform3D
	var info: Dictionary
	var targets: Array = []
	var tilt := Vector2.ZERO
	var heave := 0.0
	var sampled := false
	var dormant := 0.
	var culled := false
	var remaining := 0.0
	var interval := 0.0
	var start := Vector4.ZERO
	var finish := Vector4.ZERO
	var slot := 0
	var draw_end := 0.

	func measure(parent: Transform3D, provider: Node) -> Vector4:
		sampled = provider != null
		var length := float(info.length)
		var beam := float(info.beam)
		var draft := float(info.draft)
		var offset := float(info.render_offset)
		var origin := parent * rest
		var slope := Vector2(info.slope[0], info.slope[1])
		var rise := 0.0
		var center := 0.0
		if provider != null:
			var heights := PackedFloat32Array()
			var local_normal := Vector3.ZERO
			for p in [Vector2.ZERO, Vector2(.35 * length, 0), Vector2(-.35 * length, 0),
					Vector2(0, .35 * beam), Vector2(0, -.35 * beam)]:
				var world := origin * Vector3(p.x, -offset + p.dot(slope), -p.y)
				var sample: Vector4 = provider.sample_water(Vector2(world.x, world.z), world.y, info.profile, info.shore)
				if heights.is_empty() and sample.is_finite():
					local_normal = origin.basis.transposed() * Vector3(sample.x, sample.y, sample.z)
				heights.append(sample.w - world.y if sample.is_finite() else 0.0)
			center = heights[0]
			rise = (center * 2 + heights[1] + heights[2] + heights[3] + heights[4]) / 6
			slope += Vector2((heights[1] - heights[2]) / (.7 * length), (heights[3] - heights[4]) / (.7 * beam))
			# Long hulls bridge wave crests. Only small craft follow the local normal closely.
			if local_normal.y > .5 and length < 30.:
				var tangent := Vector2(-local_normal.x, local_normal.z) / local_normal.y
				slope = slope.lerp(tangent, .2 * (1. - length / 30.))
		# Limit horizontal excursion of the submerged hull within the reserved berth.
		slope = slope.limit_length(minf(.16, .24 / maxf(draft, 1.0)))
		return Vector4(slope.x, slope.y, rise, center)

	func pose(parent: Transform3D, provider: Node, delta: float) -> Transform3D:
		remaining = 0.
		return integrate(measure(parent, provider), delta, provider == null)

	func integrate(state: Vector4, delta: float, reset: bool) -> Transform3D:
		var slope := Vector2(state.x, state.y)
		var rise := state.z
		var center := state.w
		var draft := float(info.draft)
		var length := float(info.length)
		var alpha := 1.0 - exp(-delta / (.11 + .034 * sqrt(length)))
		tilt = tilt.lerp(slope, alpha) if not reset else slope
		heave = lerpf(heave, rise, alpha) if not reset else 0.0
		heave = clampf(heave, center - .45 * draft, center + .45 * draft)
		var normal := Vector3(-tilt.x, 1.0, tilt.y).normalized()
		var result := rest
		result.basis = rest.basis * Basis(Quaternion(Vector3.UP, normal))
		result.origin.y += heave
		return result


var hulls := {}
var _active := false
var surfaces: Array = []
var eye := Vector3.ZERO
var lookahead := 0.0
var missed := 0


func sample_water(xz: Vector2, level: float, _profile: String, _shore: float) -> Vector4:
	for surface in surfaces:
		var hit: Dictionary = surface.probe(xz, eye, lookahead)
		if not hit.is_empty():
			var n: Vector3 = hit.face_normal
			if n.y < 0:
				n = -n
			return Vector4(n.x, n.y, n.z, hit.height)
	missed += 1
	return Vector4(0, 0, 0, level)


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_PAUSABLE
	var batches := {}
	var root := get_parent() as Node3D
	if root == null:
		return
	for node in root.find_children("*", "MeshInstance3D", true, false):
		var extras: Dictionary = node.get_meta("extras", {})
		if not extras.has("mapgen_vessel"):
			continue
		var key := String(node.name).trim_suffix("_near").trim_suffix("_far")
		if not hulls.has(key):
			var hull := Hull.new()
			hull.rest = root.global_transform.affine_inverse() * node.global_transform
			hull.info = extras.mapgen_vessel
			hull.slot = hulls.size()
			hulls[key] = hull
		hulls[key].draw_end = maxf(hulls[key].draw_end, float(extras.get("mapgen_range", 0.)))
		var cell := Vector3i((hulls[key].rest.origin / 80.0).floor())
		var batch := [node.mesh, cell, extras.mapgen_range]
		batches.get_or_add(batch, []).append([node, hulls[key]])
	# Share each repeated model in a bounded area, preserving an independent pivot per hull.
	for batch in batches.values():
		var source: MeshInstance3D = batch[0][0]
		if batch.size() == 1 and source.get_parent() == root:
			batch[0][1].targets.append([source, -1])
			continue
		var copies := MultiMeshInstance3D.new()
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = source.mesh
		mm.instance_count = batch.size()
		copies.multimesh = mm
		copies.visibility_range_begin = source.visibility_range_begin
		copies.visibility_range_end = source.visibility_range_end
		copies.cast_shadow = source.cast_shadow
		for i in batch.size():
			batch[i][0].visible = false
			batch[i][1].targets.append([mm, i])
		root.add_child.call_deferred(copies)
	update_water(null, 0.0)


func _process(delta: float) -> void:
	var provider := get_tree().get_first_node_in_group("mapgen_water")
	if provider != null and not provider.has_method("sample_water"):
		provider = null
	var camera := get_viewport().get_camera_3d()
	if provider == null and camera:
		surfaces = get_tree().get_nodes_in_group(&"mapgen_vessel_surfaces")
		if not surfaces.is_empty():
			eye = camera.global_position
			provider = self
	if provider != null or _active:
		update_water(provider, delta)
	_active = provider != null


func update_water(provider: Node, delta: float) -> void:
	var parent: Transform3D = get_parent().global_transform
	var camera := get_viewport().get_camera_3d() if provider == self else null
	var planes: Array = camera.get_frustum() if camera else []
	missed = 0
	for hull: Hull in hulls.values():
		hull.sampled = false
		var t: Transform3D
		if camera:
			var center := parent * hull.rest.origin
			var length := float(hull.info.length)
			# Include mast, bow and a guard band before the first visible frame.
			var distance := eye.distance_to(center) - .5 * length
			# A MultiMesh cell may still be visible up to a cell diagonal away.
			hull.culled = hull.draw_end > 0. and distance > hull.draw_end + 140.
			for plane: Plane in planes:
				if plane.distance_to(center) > 1.6 * length + 3.:
					hull.culled = true
					break
			if hull.culled:
				hull.dormant += delta
				hull.remaining = 0.
				continue
			if hull.dormant > 0.:
				# Reacquire all five current probes before showing the hull.
				t = hull.pose(parent, provider, hull.dormant + delta)
				hull.dormant = 0.
			elif distance > 45. and delta < .1:
				t = _interpolated(hull, parent, delta, 6 if distance < 120. else 12)
			else:
				t = hull.pose(parent, provider, delta)
		else:
			hull.culled = false
			hull.dormant = 0.
			t = hull.pose(parent, provider, delta)
		for target in hull.targets:
			if target[1] < 0:
				target[0].transform = t
			else:
				target[0].set_instance_transform(target[1], t)

## Interpolate physical targets, not transforms. Sample the next endpoint using
## the same wave clock and material. The damping filter still runs every frame.
func _interpolated(hull: Hull, parent: Transform3D, delta: float, stride: int) -> Transform3D:
	if hull.remaining <= 0.:
		hull.start = hull.measure(parent, self)
		hull.interval = minf(.2, delta * (1 + hull.slot % stride))
		hull.remaining = hull.interval
		lookahead = hull.remaining
		hull.finish = hull.measure(parent, self)
		lookahead = 0.
	else:
		hull.remaining -= delta
		if hull.remaining <= .00001:
			hull.start = hull.finish
			hull.interval = minf(delta * stride, .2)
			hull.remaining += hull.interval
			lookahead = hull.remaining
			hull.finish = hull.measure(parent, self)
			lookahead = 0.
	var weight := 1. - hull.remaining / maxf(hull.interval, .00001)
	return hull.integrate(hull.start.lerp(hull.finish, weight), delta, false)
