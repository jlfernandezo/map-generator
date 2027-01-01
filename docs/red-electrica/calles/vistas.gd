extends SceneTree

func _initialize():
    run.call_deferred()

func run():
    var camera = Camera3D.new()
    var sun = DirectionalLight3D.new()
    sun.light_energy = 0.69
    sun.light_color = Color("fff3d9")
    sun.rotation_degrees = Vector3(-47, -26, 0)
    sun.shadow_enabled = true
    sun.directional_shadow_max_distance = 205
    sun.shadow_bias = 0.035
    root.add_child(sun)
    root.add_child(camera)
    var env = Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color("98c5e6")
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color("deebff")
    env.ambient_light_energy = 0.38
    env.fog_enabled = false
    env.fog_density = 0.00125
    env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
    env.tonemap_exposure = 0.88
    camera.environment = env
    var angles = {
        "nz": [Vector3(-1, 1.7, 14), Vector3(4, 4.3, -4)],
        "val": [Vector3(5.5, 1.32, -6.6), Vector3(-2.1, 5.25, 10)],
        "jpn": [Vector3(-0.3, 1.66, 7), Vector3(8.0, 4.55, -2.25)],
        "sf": [Vector3(0, 1.65, 0.45), Vector3(16, 4.4, 14)]
    }
    for key in OS.get_cmdline_user_args():
        var gltf = GLTFDocument.new()
        var state = GLTFState.new()
        if gltf.append_from_file("res://" + key + ".glb", state) != OK:
            quit(1)
            return
        var model = gltf.generate_scene(state)
        root.add_child(model)
        for obj in model.find_children("*", "GeometryInstance3D", true, false):
            if obj.name.ends_with("-colonly") or obj.name.ends_with("-occonly"):
                obj.visible = false
        var cc = key.get_slice("_", 0)
        for view in ["calle", "aire"]:
            if view == "calle":
                camera.projection = Camera3D.PROJECTION_PERSPECTIVE
                camera.fov = 59
                camera.position = angles[cc][0]
                camera.look_at(angles[cc][1])
            else:
                camera.projection = Camera3D.PROJECTION_ORTHOGONAL
                camera.size = 56
                camera.position = Vector3(0, 95, 42)
                camera.look_at(Vector3.ZERO)
            for i in range(2):
                await process_frame
            await RenderingServer.frame_post_draw
            var result = root.get_texture().get_image()
            print(key, " ", view, " calls ", Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
                  " primitives ", Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
            if result.save_jpg("res://" + key + "_" + view + ".jpg", 0.95) != OK:
                quit(1)
                return
        root.remove_child(model)
        model.free()
    quit()
