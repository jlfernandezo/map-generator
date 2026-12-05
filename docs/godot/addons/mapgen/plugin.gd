@tool
extends EditorPlugin

var _instancing: GLTFDocumentExtension
var _dock: Control


func _enter_tree() -> void:
	_instancing = preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(_instancing)
	_dock = preload("res://addons/mapgen/dock.gd").new()
	_dock.name = "Mapgen"
	add_control_to_dock(DOCK_SLOT_RIGHT_UL, _dock)


func _exit_tree() -> void:
	GLTFDocument.unregister_gltf_document_extension(_instancing)
	_instancing = null
	if _dock != null:
		remove_control_from_docks(_dock)
		_dock.queue_free()
		_dock = null
