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
        var details = 0
        for node in scene.find_children("*", "", true, false):
            var mesh
            if node is ImporterMeshInstance3D:
                mesh = node.mesh.get_mesh()
            elif node is MeshInstance3D:
                mesh = node.mesh
            else:
                continue
            for i in mesh.get_surface_count():
                surfaces += 1
                var count = mesh.surface_get_array_index_len(i) / 3
                triangles += count
                if node.name.begins_with("Details_"):
                    details += count
        print(path, " surfaces=", surfaces, " triangles=", triangles, " details=", details)
        scene.free()
        if surfaces == 0:
            quit(2)
            return
    quit()
