## Compare two PackedScenes imported by the 4.5.1 editor with the MapGen plugin enabled.
## Pass two res:// GLB paths after --. Use the full corridor pieces, not their far LOD.
extends SceneTree


func snapshot(path: String) -> Dictionary:
	var packed := load(path) as PackedScene
	if not packed:
		return {}
	var scene := packed.instantiate()
	var nodes := {}
	var meshes := {}
	var sectors := 0
	var surfaces_with_lod := 0
	for node in scene.find_children("*", "GeometryInstance3D", true, false):
		var mesh: ArrayMesh
		if node is MultiMeshInstance3D:
			mesh = node.multimesh.mesh
			sectors += 1
			meshes[mesh] = true
		elif node is MeshInstance3D:
			mesh = node.mesh
		else:
			continue
		var surfaces := []
		# The editor serializes the generated index buffers and LOD thresholds here.
		for surface in mesh.get("_surfaces"):
			var material := surface.get("material") as BaseMaterial3D
			var flags := []
			if material:
				flags = [material.resource_name, material.transparency, material.alpha_scissor_threshold,
					material.render_priority, material.cull_mode]
			if surface.has("lods"):
				surfaces_with_lod += 1
			surfaces.append([surface.get("lods", []), surface.get("index_data"), surface.get("vertex_data"),
				surface.get("attribute_data"), flags])
		nodes[str(scene.get_path_to(node))] = [node.cast_shadow, node.visibility_range_end,
			node.visibility_range_begin, node.lod_bias, surfaces]
	print(path, " sectors=", sectors, " meshes=", meshes.size(), " nodes=", nodes.size(),
		" surfaces_with_lod=", surfaces_with_lod)
	scene.free()
	return nodes if sectors > 0 else {}


func _initialize() -> void:
	var paths := OS.get_cmdline_user_args()
	if paths.size() != 2:
		quit(1)
		return
	var before := snapshot(paths[0])
	var after := snapshot(paths[1])
	if before.is_empty() or before != after:
		push_error("Missing instanced scene or differing surfaces, LOD, materials or visibility")
		quit(1)
		return
	quit()
