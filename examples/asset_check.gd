extends SceneTree

func _initialize():
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var model = doc.generate_scene(state)
        var parts = model.find_children("*", "MeshInstance3D", true, false)
        if model is MeshInstance3D:
            parts.append(model)
        if parts.size() != 1:
            quit(1)
            return
        var mesh = parts[0].mesh
        var mat = mesh.surface_get_material(0)
        print(path, " ", mesh.get_aabb(), " material ", mat)
        var far = path.ends_with("_far.glb")
        if not mat.albedo_texture or mat.albedo_texture.get_width() != (64 if far else 512):
            quit(1)
            return
        if not far and not (mat.normal_enabled and mat.normal_texture and mat.roughness_texture and mat.ao_enabled and mat.ao_texture):
            quit(1)
            return
        model.free()
    quit()
