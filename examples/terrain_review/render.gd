extends SceneTree
# Luz y primera cámara de Valparaíso según la revisión portuaria de PR 44.

func _initialize():
    run.call_deferred()

func run():
    var path = OS.get_cmdline_user_args()[0]
    var doc = GLTFDocument.new()
    var state = GLTFState.new()
    var err = doc.append_from_file(path, state)
    if err:
        quit(err)
        return
    var scene = doc.generate_scene(state)
    root.add_child(scene)
    var env = Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color("b0cdd8")
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color("e1ecff")
    env.ambient_light_energy = 0.66
    var sun = DirectionalLight3D.new()
    root.add_child(sun)
    sun.rotation_degrees = Vector3(-45,-34,0)
    sun.shadow_enabled = true
    sun.directional_shadow_max_distance = 2200
    sun.light_energy = 1.05
    var camera = Camera3D.new()
    root.add_child(camera)
    camera.environment = env
    camera.far = 4000
    camera.fov = 62
    camera.current = true
    var port = OS.get_cmdline_user_args()[1] == "val"
    var views = [
        [Vector3(-35.3,3.2,7.6), Vector3(-18,3,12)],
        [Vector3(-18,1.65,40), Vector3(-11,0,43)],
        [Vector3(-18,1.1,40), Vector3(-17.4,0,40.4)]
    ] if port else [
        [Vector3(68,3.2,53), Vector3(74,1,12)],
        [Vector3(68,1.65,53), Vector3(69,0,48)],
        [Vector3(8,1.1,8), Vector3(8.5,0,8.5)],
        [Vector3(14,1.1,7), Vector3(14.5,0,7.5)],
        [Vector3(-90.5,1.2,36.6), Vector3(-90.8,0,37)]
    ]
    if OS.get_cmdline_user_args()[1] == "stgo":
        views = [
            [Vector3(10,2.9,5), Vector3(4,0,-24)],
            [Vector3(10,1.55,5), Vector3(8,0,0)],
            [Vector3(10,1,5), Vector3(10.6,0,5.4)]
        ]
    if OS.get_cmdline_user_args()[1] == "metro":
        views = [
            [Vector3(1.5,2.7,-2.4), Vector3(-26,2.6,-31.2)],
            [Vector3(-12.8,5.45,17.3), Vector3(-9,3.4,21)],
            [Vector3(-12.8,4.95,17.3), Vector3(-12.2,3.7,17.7)]
        ]
    print("Device ", RenderingServer.get_video_adapter_name(), " ", RenderingServer.get_current_rendering_method())
    for i in range(views.size()):
        camera.position = views[i][0]
        camera.look_at(views[i][1])
        for frame in range(3):
            await RenderingServer.frame_post_draw
        print("METRICS ",i," ",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)," ",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME))
        if root.get_texture().get_image().save_jpg(path.get_basename() + "-" + str(i) + ".jpg", .94) != OK:
            quit(1)
            return
    quit()
