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


func _sample(face: Array, xz: Vector2, eye: Vector3) -> Dictionary:
	var s: Surface = face[0]
	var mat := s.node.get_surface_override_material(s.index) as ShaderMaterial
	if not mat or not s.node.is_visible_in_tree():
		return {}
	var vertices := PackedVector3Array()
	var masks := PackedVector2Array()
	for k in 3:
		var idx := s.indices[face[1] + k]
		vertices.append(s.node.global_transform * s.points[idx])
		masks.append(s.masks[idx])
	return waves.sample_triangle(mat, xz, vertices, masks, clock.seconds, eye)


func probe(xz: Vector2, eye: Vector3) -> Dictionary:
	var p: Vector3 = get_parent().to_local(Vector3(xz.x, 0, xz.y))
	var at := Vector2(p.x, p.z)
	var previous: Array = last.get(at, [])
	if not previous.is_empty():
		var hit := _sample(previous, xz, eye)
		if not hit.is_empty():
			return hit
	for face in cells.get(Vector2i((at / CELL).floor()), []):
		if not face[2].has_point(at) or is_same(face, previous):
			continue
		var hit := _sample(face, xz, eye)
		if not hit.is_empty():
			last[at] = face
			return hit
	return {}
