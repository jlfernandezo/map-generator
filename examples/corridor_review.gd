extends SceneTree

# godot --path /tmp/viewer --rendering-method gl_compatibility --script "$PWD/examples/corridor_review.gd" -- /absolute/path.glb ...
func _initialize():
    run.call_deferred()

func run():
    var cam = Camera3D.new()
    root.add_child(cam)
    cam.projection = Camera3D.PROJECTION_ORTHOGONAL
    cam.size = 310
    cam.position = Vector3(0, 320, 0)
    cam.rotation_degrees.x = -90
    var sun = DirectionalLight3D.new()
    root.add_child(sun)
    sun.rotation_degrees.x = -65
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var model = doc.generate_scene(state)
        if not model:
            quit(1)
            return
        root.add_child(model)
        for frame in range(8):
            await process_frame
        var calls = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
        print(path, " draws ", calls, " meshes ", state.get_meshes().size())
        if calls == 0 or root.get_texture().get_image().save_png(path + ".png") != OK:
            quit(1)
            return
        model.queue_free()
        await process_frame
    quit()
