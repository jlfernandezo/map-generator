@tool
extends EditorPlugin

var _instancing: GLTFDocumentExtension
var _dock: Control
var _ranges: EditorScenePostImportPlugin


func _enter_tree() -> void:
	_instancing = preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(_instancing)
	_ranges = preload("res://addons/mapgen/view_ranges.gd").new()
	add_scene_post_import_plugin(_ranges)
	_dock = preload("res://addons/mapgen/dock.gd").new()
	_dock.name = "Mapgen"
	add_control_to_dock(DOCK_SLOT_RIGHT_UL, _dock)


func _exit_tree() -> void:
	GLTFDocument.unregister_gltf_document_extension(_instancing)
	_instancing = null
	if _ranges != null:
		remove_scene_post_import_plugin(_ranges)
		_ranges = null
	if _dock != null:
		remove_control_from_docks(_dock)
		_dock.queue_free()
		_dock = null
