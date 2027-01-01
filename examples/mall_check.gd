extends SceneTree

func _initialize():
    check.call_deferred()

func check():
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var model = doc.generate_scene(state)
        if not model:
            quit(1)
            return
        var surfaces = 0
        var triangles = 0
        for node in model.find_children("*", "", true, false):
            if node.name.begins_with("Buildings_") or node.name.begins_with("Details_"):
                var mesh = node.mesh.get_mesh() if node.mesh is ImporterMesh else node.mesh
                surfaces += mesh.get_surface_count()
                for i in mesh.get_surface_count():
                    triangles += mesh.surface_get_array_index_len(i) / 3
        model.free()
        if triangles == 0:
            quit(1)
            return
        print(path, " surfaces=", surfaces, " triangles=", triangles)
    quit()
