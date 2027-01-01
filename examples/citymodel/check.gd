extends SceneTree

func _initialize():
    for file in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(file, state) != OK:
            quit(1)
            return
        var root = doc.generate_scene(state)
        if not root or state.get_meshes().is_empty():
            quit(1)
            return
        var walls = 0
        for instance in root.find_children("*", "MeshInstance3D", true, false):
            for i in instance.mesh.get_surface_count():
                var mat = instance.mesh.surface_get_material(i)
                if not mat or not mat.resource_name.begins_with("CityModel_Facade_"):
                    continue
                var uv = instance.mesh.surface_get_arrays(i)[Mesh.ARRAY_TEX_UV]
                if not mat.albedo_texture or not mat.normal_texture or not uv or uv.is_empty():
                    push_error("Missing procedural material maps or UVs")
                    quit(1)
                    return
                walls += 1
        print(file, " meshes ", state.get_meshes().size(), " nodes ", state.get_nodes().size(), " procedural surfaces ", walls)
        root.free()
        if file.ends_with("after.glb") and walls == 0:
            quit(1)
            return
    quit()
