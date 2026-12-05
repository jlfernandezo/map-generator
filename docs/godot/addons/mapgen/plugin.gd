@tool
extends EditorPlugin

var _instancing: GLTFDocumentExtension


func _enter_tree() -> void:
	_instancing = preload("res://addons/mapgen/gpu_instancing.gd").new()
	GLTFDocument.register_gltf_document_extension(_instancing)


func _exit_tree() -> void:
	GLTFDocument.unregister_gltf_document_extension(_instancing)
	_instancing = null
