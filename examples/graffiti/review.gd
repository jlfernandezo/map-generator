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
    if args.size() == 2:
        await details(cam, sun, args[0], args[1])
        quit()
        return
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

# Pasar el código de sitio en vez de seis coordenadas para repetir el recorrido y los detalles.
func details(cam, sun, path, site):
    var views = {
        "cl": [Vector3(-108.7, 1.65, -65.7), Vector3(-112.62, 1.14, -65.29)],
        "gb": [Vector3(-101.1, 1.65, -59.05), Vector3(-99.17, 1.04, -61.23)],
        "de": [Vector3(79.4, 1.65, 18.95), Vector3(75.6, 1.33, 17.07)],
        "jp": [Vector3(-22.7, 1.65, 142.8), Vector3(-22.28, 1.05, 140.18)]
    }
    var pos = views[site][0]
    var target = views[site][1]
    cam.position = pos
    cam.look_at(target)
    for i in 5:
        await RenderingServer.frame_post_draw
    await capture(path + ".near")
    await capture(path + ".repeat")
    if site == "cl":
        var forward = Vector3(-.114, 0, -.993).normalized()
        for i in 48:
            cam.position = Vector3(-107.4, 2.86, -56) + forward * i * .4
            cam.look_at(cam.position + Vector3(-5.42, -1.7, -11))
            await capture(path + ".run%02d" % i)
    if site == "de":
        sun.rotation_degrees = Vector3(-16, 68, 0)
        await capture(path + ".sun")
        cam.position = Vector3(79.35, 1.65, 12.45)
        cam.look_at(target)
        await capture(path + ".angle")

func capture(path):
    for i in 2:
        await RenderingServer.frame_post_draw
    if root.get_texture().get_image().save_png(path + ".png") != OK:
        quit(1)
