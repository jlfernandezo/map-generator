# Godot 4.5.1 --rendering-method forward_plus --resolution 800x450 -s review.gd -- map.glb x y z tx ty tz
extends SceneTree

func _initialize():
    render.call_deferred()

func render():
    var args = OS.get_cmdline_user_args()
    var doc = GLTFDocument.new()
    var state = GLTFState.new()
    if doc.append_from_file(args[0], state) != OK:
        quit(1)
        return
    root.add_child(doc.generate_scene(state))
    var env = Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color(.71, .82, .91)
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color(.86, .9, 1)
    env.ambient_light_energy = .9
    var sun = DirectionalLight3D.new()
    sun.rotation_degrees = Vector3(-48, -35, 0)
    root.add_child(sun)
    var cam = Camera3D.new()
    root.add_child(cam)
    cam.environment = env
    cam.fov = 56
    var pos = Vector3(float(args[1]), float(args[2]), float(args[3]))
    var target = Vector3(float(args[4]), float(args[5]), float(args[6]))
    for view in ["cab", "air"]:
        cam.position = pos if view == "cab" else pos + Vector3(0, 13, 0)
        cam.look_at(target)
        for i in 5:
            await RenderingServer.frame_post_draw
        var start = Time.get_ticks_msec()
        for i in 8:
            await RenderingServer.frame_post_draw
        print(view, " ms=", (Time.get_ticks_msec() - start) / 8.0,
            " calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
            " primitives=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME))
        if root.get_texture().get_image().save_png(args[0] + "." + view + ".png") != OK:
            quit(1)
            return
    quit()
