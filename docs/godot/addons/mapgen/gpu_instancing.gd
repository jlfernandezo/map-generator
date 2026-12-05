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


## Nombres de los nodos con la extensión, anotados al ir creándose: en Godot 4.5 ``state.get_scene_node()`` ya no
## los da en ``_import_post`` y el nodo que llega a ``_import_node`` se reemplaza después. Al final se buscan por
## nombre en la escena terminada.
var _pending: Array = []


func _import_preflight(_state: GLTFState, _extensions: PackedStringArray) -> Error:
	_pending.clear()
	return OK


func _import_node(_state: GLTFState, _gltf_node: GLTFNode, json: Dictionary, node: Node) -> Error:
	var extensions: Dictionary = json.get("extensions", {})
	if extensions.has(EXTENSION):
		_pending.append([String(node.name), extensions[EXTENSION].get("attributes", {})])
	return OK


func _import_post(state: GLTFState, root: Node) -> Error:
	var pending := _pending.duplicate()
	_pending.clear()
	var by_name := {}
	for found in root.find_children("*", "", true, false):
		if found is ImporterMeshInstance3D or found is MeshInstance3D:
			by_name.get_or_add(String(found.name), []).append(found)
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
		var places := _floats(state, int(attributes["TRANSLATION"]), 3)
		var turns := _floats(state, int(attributes.get("ROTATION", -1)), 4)
		var sizes := _floats(state, int(attributes.get("SCALE", -1)), 3)
		var count := places.size() / 3
		var multimesh := MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.mesh = mesh
		multimesh.instance_count = count
		for i in count:
			var basis := Basis.IDENTITY
			if turns.size() >= (i + 1) * 4:
				basis = Basis(Quaternion(turns[i * 4], turns[i * 4 + 1], turns[i * 4 + 2], turns[i * 4 + 3]).normalized())
			if sizes.size() >= (i + 1) * 3:
				basis = basis * Basis.from_scale(Vector3(sizes[i * 3], sizes[i * 3 + 1], sizes[i * 3 + 2]))
			multimesh.set_instance_transform(i, Transform3D(basis, Vector3(places[i * 3], places[i * 3 + 1], places[i * 3 + 2])))
		var copies := MultiMeshInstance3D.new()
		copies.multimesh = multimesh
		copies.transform = node.transform
		var name := node.name
		node.replace_by(copies)
		copies.name = name
		copies.owner = root
		node.queue_free()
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
