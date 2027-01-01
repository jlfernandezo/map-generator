extends SceneTree

func _initialize():
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var model = doc.generate_scene(state)
        var triangles = 0
        for obj in model.find_children("*", "MeshInstance3D", true, false):
            if obj.name.begins_with("Power"):
                for i in range(obj.mesh.get_surface_count()):
                    var mat = obj.get_active_material(i)
                    if mat == null or mat.albedo_texture == null:
                        quit(1)
                        return
                    var count = obj.mesh.surface_get_array_index_len(i) / 3
                    print(obj.name, " ", mat.resource_name, " ", count, " palette ", mat.albedo_texture != null)
                    triangles += count
        print(path, " ", triangles)
        model.free()
        if triangles == 0:
            quit(1)
            return
    quit()
