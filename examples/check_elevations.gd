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
        for node in scene.find_children("*","MeshInstance3D",true,false):
            for i in node.mesh.get_surface_count():
                surfaces += 1
                tris += node.mesh.surface_get_array_index_len(i)/3
        print(path," ",surfaces," ",tris)
        scene.free()
        if surfaces == 0:
            quit(2)
            return
    quit()
