extends SceneTree
func _initialize():
    call_deferred("run")
func run():
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        var err = doc.append_from_file(path,state)
        if err != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        var surfaces = 0
        var tris = 0
        var materials = {}
        for resource in state.get_meshes():
            var mesh = resource.mesh.get_mesh()
            for i in mesh.get_surface_count():
                surfaces += 1
                materials[mesh.surface_get_material(i)] = true
                tris += mesh.surface_get_array_index_len(i)/3
        print(path," ",surfaces," ",tris," ",materials.size())
        scene.free()
        if surfaces == 0:
            quit(2)
            return
    quit()
