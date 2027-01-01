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
        var model = doc.generate_scene(state)
        if model == null:
            quit(2)
            return
        var surfaces = 0
        var triangles = 0
        for node in model.find_children("*", "", true, false):
            var mesh = null
            if node is MeshInstance3D:
                mesh = node.mesh
            elif node.get_class() == "ImporterMeshInstance3D":
                mesh = node.mesh.get_mesh()
            if mesh:
                surfaces += mesh.get_surface_count()
                for i in mesh.get_surface_count():
                    triangles += int(mesh.surface_get_array_index_len(i) / 3)
        print(path, " surfaces ", surfaces, " triangles ", triangles)
        model.free()
        if surfaces == 0:
            quit(3)
            return
    quit()
