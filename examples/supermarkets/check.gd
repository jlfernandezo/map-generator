extends SceneTree

func _initialize():
    call_deferred("run")

func run():
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        var surfaces = 0
        var triangles = 0
        var materials = {}
        for node in scene.find_children("*", "", true, false):
            if not (node.name.begins_with("Buildings_") or node.name.begins_with("Details_")):
                continue
            var mesh = node.mesh
            for i in mesh.get_surface_count():
                materials[mesh.get_surface_material(i) if mesh is ImporterMesh else mesh.surface_get_material(i)] = true
                surfaces += 1
                triangles += mesh.get_surface_arrays(i)[Mesh.ARRAY_INDEX].size() / 3 if mesh is ImporterMesh else mesh.surface_get_array_index_len(i) / 3
        print(path, " surfaces=", surfaces, " materials=", materials.size(), " triangles=", triangles)
        scene.free()
        if triangles == 0:
            quit(2)
            return
    quit()
