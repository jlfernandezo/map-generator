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
	var elapsed := 0.0
	var slot := 0

	func pose(parent: Transform3D, provider: Node, delta: float) -> Transform3D:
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
		var alpha := 1.0 - exp(-delta / (.11 + .034 * sqrt(length)))
		tilt = tilt.lerp(slope, alpha) if provider != null else slope
		heave = lerpf(heave, rise, alpha) if provider != null else 0.0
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
var cycle := 0


func sample_water(xz: Vector2, level: float, _profile: String, _shore: float) -> Vector4:
	for surface in surfaces:
		var hit: Dictionary = surface.probe(xz, eye)
		if not hit.is_empty():
			var n: Vector3 = hit.face_normal
			if n.y < 0:
				n = -n
			return Vector4(n.x, n.y, n.z, hit.height)
	return Vector4(0, 1, 0, level)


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
	cycle += 1
	for hull: Hull in hulls.values():
		hull.elapsed += delta
		if provider == self:
			# Distribute distant probes across frames. Never integrate from an animated pose.
			var distance := eye.distance_to(parent * hull.rest.origin) - .5 * float(hull.info.length)
			var stride := 1 if distance < 45. else (4 if distance < 120. else 8)
			if (hull.slot + cycle) % stride != 0 and hull.elapsed < .14:
				continue
		var t := hull.pose(parent, provider, hull.elapsed)
		hull.elapsed = 0.
		for target in hull.targets:
			if target[1] < 0:
				target[0].transform = t
			else:
				target[0].set_instance_transform(target[1], t)
