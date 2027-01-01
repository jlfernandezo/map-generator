extends SceneTree
func _initialize():
    for file in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        var err = doc.append_from_file(file, state)
        if err != OK:
            quit(1)
            return
        var root = doc.generate_scene(state)
        print(file, " meshes ", state.get_meshes().size(), " nodes ", state.get_nodes().size())
        root.free()
    quit()
