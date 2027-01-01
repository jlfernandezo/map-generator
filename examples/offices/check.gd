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
        var tris = 0
        for node in scene.find_children("*", "Node3D", true, false):
            if not (node is MeshInstance3D or node is ImporterMeshInstance3D):
                continue
            var mesh = node.mesh.get_mesh() if node is ImporterMeshInstance3D else node.mesh
            for i in mesh.get_surface_count():
                surfaces += 1
                tris += mesh.surface_get_array_index_len(i) / 3
        print(path, " ", surfaces, " ", tris)
        scene.free()
        if surfaces == 0:
            quit(2)
            return
    quit()
