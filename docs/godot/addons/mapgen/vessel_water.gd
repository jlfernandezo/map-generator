extends Node
## Optional adapter for water_waves.gd. Each streamed tile owns its own index.
## Keep vertices local until a probe needs them, so moving a tile cannot change phase.
const WAVES := "res://addons/mapgen/water_waves.gd"
const CLOCK := "res://addons/mapgen/water_clock.gd"
const CELL := 5.0
const GROUP := &"mapgen_vessel_surfaces"

var waves: Variant
var clock: Variant
var cells := {}
var last := {}

class Surface:
	var node: MeshInstance3D
	var index: int
	var points: PackedVector3Array
	var masks: PackedVector2Array
	var indices: PackedInt32Array
	var positions := {}
	var seconds := -1.
	var eye := Vector3.ZERO
	var transform: Transform3D
	var material: ShaderMaterial


func _ready() -> void:
	if not ResourceLoader.exists(WAVES) or not ResourceLoader.exists(CLOCK):
		return
	waves = load(WAVES)
	clock = load(CLOCK)
	for water in get_parent().find_children("Water*", "MeshInstance3D", true, false):
		if not water.mesh is ArrayMesh:
			continue
		for i in water.mesh.get_surface_count():
			if water.mesh.surface_get_format(i) & Mesh.ARRAY_FORMAT_TEX_UV2:
				_index(water, i)
	if not cells.is_empty():
		add_to_group(GROUP)


func _index(water: MeshInstance3D, i: int) -> void:
	var surface := Surface.new()
	surface.node = water
	surface.index = i
	var arrays := water.mesh.surface_get_arrays(i)
	surface.masks = arrays[Mesh.ARRAY_TEX_UV2]
	surface.points = arrays[Mesh.ARRAY_VERTEX]
	surface.indices = arrays[Mesh.ARRAY_INDEX]
	var local: Transform3D = get_parent().global_transform.affine_inverse() * water.global_transform
	for j in range(0, surface.indices.size(), 3):
		var rect := Rect2()
		for k in 3:
			var p := local * surface.points[surface.indices[j + k]]
			var xz := Vector2(p.x, p.z)
			rect = Rect2(xz, Vector2.ZERO) if k == 0 else rect.expand(xz)
		# A crest can move a neighboring face across the fixed probe.
		rect = rect.grow(1.)
		var a := Vector2i((rect.position / CELL).floor())
		var b := Vector2i((rect.end / CELL).floor())
		var face := [surface, j, rect]
		for x in range(a.x, b.x + 1):
			for z in range(a.y, b.y + 1):
				cells.get_or_add(Vector2i(x, z), []).append(face)


func _sample(face: Array, xz: Vector2, eye: Vector3, seconds: float) -> Dictionary:
	var s: Surface = face[0]
	var mat := s.node.get_surface_override_material(s.index) as ShaderMaterial
	if not mat or not s.node.is_visible_in_tree():
		return {}
	var transform := s.node.global_transform
	# Neighboring probes may share a vertex, never a final height or shore mask.
	if seconds != s.seconds or eye != s.eye or transform != s.transform or mat != s.material:
		s.positions.clear()
		s.seconds = seconds
		s.eye = eye
		s.transform = transform
		s.material = mat
	var p := PackedVector3Array()
	for k in 3:
		var idx := s.indices[face[1] + k]
		if not s.positions.has(idx):
			var v: Dictionary = waves.sample(mat, transform * s.points[idx], seconds, s.masks[idx], eye)
			s.positions[idx] = v.position
		p.append(s.positions[idx])
	# Intersect the displaced facet with the vertical line at the fixed probe.
	var a := Vector2(p[0].x, p[0].z)
	var u := Vector2(p[1].x, p[1].z) - a
	var v := Vector2(p[2].x, p[2].z) - a
	var area := u.cross(v)
	if absf(area) < 1e-8:
		return {}
	var b := (xz - a).cross(v) / area
	var c := u.cross(xz - a) / area
	if minf(1. - b - c, minf(b, c)) < -.00001:
		return {}
	var height := p[0].y + b * (p[1].y - p[0].y) + c * (p[2].y - p[0].y)
	var normal := (p[2] - p[0]).cross(p[1] - p[0]).normalized() * signf(area)
	return {"height": height - waves.RENDER_OFFSET, "render_height": height, "face_normal": normal}


func probe(xz: Vector2, eye: Vector3, ahead := 0.) -> Dictionary:
	var seconds := float(clock.seconds) + ahead
	var p: Vector3 = get_parent().to_local(Vector3(xz.x, 0, xz.y))
	var at := Vector2(p.x, p.z)
	var previous: Array = last.get(at, [])
	if not previous.is_empty():
		var hit := _sample(previous, xz, eye, seconds)
		if not hit.is_empty():
			return hit
	for face in cells.get(Vector2i((at / CELL).floor()), []):
		if not face[2].has_point(at) or is_same(face, previous):
			continue
		var hit := _sample(face, xz, eye, seconds)
		if not hit.is_empty():
			last[at] = face
			return hit
	return {}
