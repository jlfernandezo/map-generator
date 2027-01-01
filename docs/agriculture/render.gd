extends SceneTree

func _initialize():
    call_deferred("render")

func render():
    var cam = Camera3D.new()
    root.add_child(cam)
    var sky = Environment.new()
    sky.background_mode = Environment.BG_COLOR
    sky.background_color = Color("c4d9e8")
    sky.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    sky.ambient_light_color = Color("e8f0ff")
    sky.ambient_light_energy = 0.52
    cam.environment = sky
    cam.fov = 60
    var sun = DirectionalLight3D.new()
    root.add_child(sun)
    sun.rotation_degrees = Vector3(-42, -42, 0)
    sun.shadow_enabled = true
    sun.directional_shadow_max_distance = 440
    for base in OS.get_cmdline_user_args():
        var state = GLTFState.new()
        var doc = GLTFDocument.new()
        if doc.append_from_file(base + ".glb", state) != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        root.add_child(scene)
        for view in ["cab", "air"]:
            if view == "air":
                cam.look_at_from_position(Vector3(0,278,0),Vector3.ZERO,Vector3.FORWARD)
            elif base.get_file().begins_with("cl"):
                cam.look_at_from_position(Vector3(0,3,0),Vector3(-35,0,29))
            elif base.get_file().begins_with("li"):
                cam.look_at_from_position(Vector3(0,3,0),Vector3(4,0,-35))
            else:
                cam.look_at_from_position(Vector3(13,3,23.8),Vector3(-16,2,15))
            for i in 3:
                await RenderingServer.frame_post_draw
            print(base, view, " draws ", Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))
            root.get_texture().get_image().save_png(base+view+".png")
        root.remove_child(scene)
        scene.free()
    quit()
