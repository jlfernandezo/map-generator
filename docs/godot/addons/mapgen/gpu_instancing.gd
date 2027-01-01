@tool
extends GLTFDocumentExtension
## Godot no lee EXT_mesh_gpu_instancing: sin esto, cada grupo de árboles o faroles llega como una
## sola copia en el origen. Aquí cada nodo con esa extensión pasa a ser un MultiMeshInstance3D.
##
## También sirve al cargar un .glb mientras el juego corre:
##   GLTFDocument.register_gltf_document_extension(preload("res://addons/mapgen/gpu_instancing.gd").new())

const EXTENSION := "EXT_mesh_gpu_instancing"


func _get_supported_extensions() -> PackedStringArray:
	return PackedStringArray([EXTENSION])


## Distancia de dibujo y sombra que mapgen anota en los ``extras`` de lo chico (pasto, mobiliario, alcorques):
## más allá de ``mapgen_range`` metros no se dibuja, y lo que no aporta sombra no la proyecta.
static func apply_view_range(node: Node, extras: Dictionary) -> void:
	if not (node is GeometryInstance3D or node is ImporterMeshInstance3D):
		return
	var margin := float(extras.get("mapgen_margin", 10.0))
	if extras.has("mapgen_range_begin"):
		node.set("visibility_range_begin", float(extras["mapgen_range_begin"]))
		node.set("visibility_range_begin_margin", margin)
	if extras.has("mapgen_range"):
		node.set("visibility_range_end", float(extras["mapgen_range"]))
		node.set("visibility_range_end_margin", margin)
	if extras.has("mapgen_shadow") and not bool(extras["mapgen_shadow"]):
		node.set("cast_shadow", GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)


## Las copias horneadas tienen extremos distintos al girar las siluetas de cada nivel.
## Godot mide al centro de la caja. Usar la unión conserva ambas mallas dentro del recorte.
static func align_baked_props(root: Node) -> void:
	for near_node in root.find_children("*_near", "MeshInstance3D", true, false):
		var prop = near_node.get_meta("extras", {}).get("mapgen_prop")
		if not prop:
			continue
		var sibling := String(near_node.name).trim_suffix("_near") + "_far"
		var far_node := near_node.get_parent().get_node_or_null(sibling) as MeshInstance3D
		if not far_node or far_node.get_meta("extras", {}).get("mapgen_prop") != prop:
			continue
		if near_node.transform != far_node.transform:
			continue
		var bounds: AABB = near_node.get_aabb().merge(far_node.get_aabb())
		near_node.custom_aabb = bounds
		far_node.custom_aabb = bounds
		# Ambos límites son inclusivos. El nivel lejano decide el cambio incluso a distancia exacta.
		near_node.visibility_range_end = 0.0
		near_node.visibility_parent = near_node.get_path_to(far_node)


## Nombres de los nodos con la extensión, anotados al ir creándose: en Godot 4.5 ``state.get_scene_node()`` ya no
## los da en ``_import_post`` y el nodo que llega a ``_import_node`` se reemplaza después. Al final se buscan por
## nombre en la escena terminada.
var _pending: Array = []
var _has_vessels := false
var _has_water := false
var _ranges: Array = []  # [nombre, extras] con distancia de dibujo o sin sombra: al cargar un mapa con el juego andando
## (en el editor lo aplica ``view_ranges.gd``, después de que Godot convierte las mallas)


func _import_preflight(_state: GLTFState, _extensions: PackedStringArray) -> Error:
	_pending.clear()
	_ranges.clear()
	_has_vessels = false
	_has_water = false
	return OK


func _import_node(_state: GLTFState, _gltf_node: GLTFNode, json: Dictionary, node: Node) -> Error:
	var extras: Dictionary = json.get("extras", {})
	if String(node.name).begins_with("Water"):
		_has_water = true
	if extras.has("mapgen_vessel"):
		_has_vessels = true
		node.set_meta("extras", extras)
	if extras.has("mapgen_range") or extras.has("mapgen_shadow"):
		_ranges.append([String(node.name), extras])
	var extensions: Dictionary = json.get("extensions", {})
	if extensions.has(EXTENSION):
		_pending.append([String(node.name), extensions[EXTENSION].get("attributes", {}), json.get("extras", {})])
	return OK


func _import_post(state: GLTFState, root: Node) -> Error:
	if _has_water and ResourceLoader.exists(preload("res://addons/mapgen/vessel_water.gd").WAVES):
		var adapter := preload("res://addons/mapgen/vessel_water.gd").new()
		adapter.name = "VesselWater"
		root.add_child(adapter)
		adapter.owner = root
	if _has_vessels:
		var motion := preload("res://addons/mapgen/vessel_motion.gd").new()
		motion.name = "VesselMotion"
		root.add_child(motion)
		motion.owner = root
	var pending := _pending.duplicate()
	_pending.clear()
	# Los suelos que se funden se dibujan antes que las sombras de contacto y los charcos de luz, que van encima: entre
	# transparentes Godot ordena por distancia al centro de cada nodo, y al mover la cámara el suelo los taparía a ratos.
	for material in state.get_materials():
		# Godot 4.7 puede omitir COLOR_0 en la pintura compartida de la flota.
		if material is BaseMaterial3D and material.resource_name == "CarPaint":
			material.vertex_color_use_as_albedo = true
		if material is BaseMaterial3D and material.resource_name.begins_with("Ground_") and material.resource_name.ends_with("_soft"):
			material.render_priority = -1
	var by_name := {}
	for found in root.find_children("*", "", true, false):
		if found is ImporterMeshInstance3D or found is MeshInstance3D:
			by_name.get_or_add(String(found.name), []).append(found)
	for entry in _ranges:
		for found in by_name.get(entry[0], []):
			apply_view_range(found, entry[1])
	_ranges.clear()
	# Todos los sectores de un mismo modelo y nivel comparten la malla estática.
	var prop_meshes := {}
	for entry in pending:
		var matches: Array = by_name.get(entry[0], [])
		if matches.is_empty():
			continue
		var node: Node = matches.pop_front()
		var attributes: Dictionary = entry[1]
		if not attributes.has("TRANSLATION"):
			continue
		var mesh: Mesh = null
		if node is ImporterMeshInstance3D:
			mesh = node.mesh.get_mesh()
		elif node is MeshInstance3D:
			mesh = node.mesh
		if mesh == null:
			continue
		var prop: Dictionary = entry[2]
		if prop.has("mapgen_prop"):
			var key := str(prop["mapgen_prop"]) + ("_far" if prop.has("mapgen_range_begin") else "_near")
			mesh = prop_meshes.get_or_add(key, mesh)
		var places := _floats(state, int(attributes["TRANSLATION"]), 3)
		var turns := _floats(state, int(attributes.get("ROTATION", -1)), 4)
		var sizes := _floats(state, int(attributes.get("SCALE", -1)), 3)
		var count := places.size() / 3
		var multimesh := MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.mesh = mesh
		multimesh.instance_count = count
		var poses: Array[Transform3D] = []
		var moving := str(node.name).contains("Pedestrians") or str(node.name).begins_with("Traffic_") or str(node.name).begins_with("ContactShadows_Objects_Traffic")
		for i in count:
			var basis := Basis.IDENTITY
			if turns.size() >= (i + 1) * 4:
				basis = Basis(Quaternion(turns[i * 4], turns[i * 4 + 1], turns[i * 4 + 2], turns[i * 4 + 3]).normalized())
			if sizes.size() >= (i + 1) * 3:
				basis = basis * Basis.from_scale(Vector3(sizes[i * 3], sizes[i * 3 + 1], sizes[i * 3 + 2]))
			var pose := Transform3D(basis, Vector3(places[i * 3], places[i * 3 + 1], places[i * 3 + 2]))
			multimesh.set_instance_transform(i, pose)
			if moving:
				poses.append(pose)
		var copies := MultiMeshInstance3D.new()
		copies.multimesh = multimesh
		if moving:
			copies.set_meta("mapgen_poses", poses)
		copies.transform = node.transform
		var extras: Dictionary = entry[2] if entry.size() > 2 else {}
		copies.set_meta("extras", extras)
		apply_view_range(copies, extras)
		var name := node.name
		node.replace_by(copies)
		copies.name = name
		copies.owner = root
		node.queue_free()
	align_baked_props(root)
	return OK


## Lee un accesor de números de 32 bits (los únicos que usa la extensión) directamente del archivo.
func _floats(state: GLTFState, accessor_index: int, width: int) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	if accessor_index < 0:
		return out
	var accessor: Dictionary = state.json["accessors"][accessor_index]
	if int(accessor.get("componentType", 0)) != 5126 or not accessor.has("bufferView"):
		return out
	var view: Dictionary = state.json["bufferViews"][int(accessor["bufferView"])]
	var data: PackedByteArray = state.buffers[int(view.get("buffer", 0))]
	var start := int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
	var stride := int(view.get("byteStride", width * 4))
	var count := int(accessor["count"])
	out.resize(count * width)
	for i in count:
		for k in width:
			out[i * width + k] = data.decode_float(start + i * stride + k * 4)
	return out
