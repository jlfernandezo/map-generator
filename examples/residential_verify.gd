extends SceneTree
func _initialize():
    for file in OS.get_cmdline_user_args():
        var asset = load("res://" + file)
        if not asset:
            quit(1)
            return
        var scene = asset.instantiate()
        var surfaces = 0
        for obj in scene.find_children("*","MeshInstance3D",true,false):
            surfaces += obj.mesh.get_surface_count()
        print(file, " surfaces ", surfaces)
        scene.free()
    quit()
