extends SceneTree
func _initialize():
    call_deferred("verify")
func verify():
    for file in OS.get_cmdline_user_args():
        var document = GLTFDocument.new()
        var state = GLTFState.new()
        if document.append_from_file(file, state) != OK:
            quit(1)
            return
        var scene = document.generate_scene(state)
        print(file, " meshes ", scene.find_children("*","MeshInstance3D",true,false).size())
        scene.free()
    quit()
