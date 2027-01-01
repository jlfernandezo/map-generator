extends SceneTree
func _init():
    run.call_deferred()

func run():
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        if not scene:
            quit(1)
            return
        var meshes = scene.find_children("*", "MeshInstance3D", true, false)
        var surfaces := 0
        for m in meshes:
            surfaces += m.mesh.get_surface_count()
        if surfaces == 0:
            quit(1)
            return
        print(path, " meshes=", meshes.size(), " surfaces=", surfaces)
        scene.free()
    quit()
