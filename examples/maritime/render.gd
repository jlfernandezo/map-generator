extends SceneTree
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
    camera.projection = Camera3D.PROJECTION_ORTHOGONAL
    var chile = OS.get_cmdline_user_args()[1] == "valparaiso"
    camera.size = 620 if chile else 355
    camera.far = 4000
    var target = Vector3(90,0,15) if chile else Vector3.ZERO
    var yard = OS.get_cmdline_user_args().size() > 2 and OS.get_cmdline_user_args()[2] == "yard"
    if yard:
        camera.size = 370 if chile else 660
        target = Vector3(0,0,145) if chile else Vector3.ZERO
    camera.position = target + Vector3(380,700,660)
    if OS.get_cmdline_user_args()[1] == "pier-access":
        target = Vector3(-26,0,-141)
        camera.size = 43
        camera.position = target + Vector3(3,62,4)
    camera.look_at(target)
    camera.current = true
    for i in range(6):
        await RenderingServer.frame_post_draw
    print("METRICS ",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)," ",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME))
    var im = root.get_texture().get_image()
    print("saved ",im.save_png(path.get_basename() + ".png"))
    var fixed := {}
    camera.size = 125 if chile else 110
    target = Vector3(206,0,-185) if chile else Vector3(32,0,-65)
    camera.position = target + Vector3(80,50,140)
    if yard:
        camera.projection = Camera3D.PROJECTION_PERSPECTIVE
        camera.fov = 62
        camera.position = Vector3(-35.3,3.2,7.6) if chile else Vector3(-368.1,3.2,-101)
        target = Vector3(-18,3,12) if chile else Vector3(-381,3,-82)
        if OS.get_cmdline_user_args()[1] == "best-photo":
            camera.position = Vector3(-195.9,3.2,-320.7)
            target = Vector3(-176,3.2,-320)
        if OS.get_cmdline_user_args()[1] == "valencia":
            camera.position = Vector3(-54.3,2.6,28.9)
            target = Vector3(-67,2.6,43)
        if OS.get_cmdline_user_args()[1] == "rotterdam":
            camera.position = Vector3(-398.97,1.37,-197.35)
            target = Vector3(-245,4,0)
            camera.fov = 72
    if OS.get_cmdline_user_args()[1] == "pier-access":
        camera.projection = Camera3D.PROJECTION_PERSPECTIVE
        camera.fov = 58
        camera.position = Vector3(-48,3.2,-138)
        target = Vector3(-24,0,-143)
    camera.look_at(target)
    for i in range(3):
        await RenderingServer.frame_post_draw
    root.get_texture().get_image().save_png(path.get_basename() + "-near.png")
    var sheets := []
    for child in scene.find_children("*","MeshInstance3D",true,false):
        if child.name.begins_with("Water"):
            sheets.append(child)
        if child.name.begins_with("Piers") or child.name.begins_with("PortEquipment") or child.name.begins_with("Quay"):
            fixed[child] = child.global_transform
    for y in [0.3,-0.6,0.3]:
        for sheet in sheets:
            sheet.position.y += y
        await process_frame
        for item in fixed:
            assert(item.global_transform == fixed[item])
    print("rigid ",fixed.size()," water ",sheets.size())
    quit()
