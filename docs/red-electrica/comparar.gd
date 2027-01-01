extends SceneTree
func _initialize():
    run.call_deferred()

func run():
    var camera = Camera3D.new()
    var sun = DirectionalLight3D.new()
    sun.light_energy=0.68
    sun.rotation_degrees = Vector3(-40,-35,0)
    root.add_child(sun)
    root.add_child(camera)
    camera.fov=46
    var env = Environment.new()
    env.background_mode=Environment.BG_COLOR
    env.background_color=Color("c6dfec")
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color=Color.WHITE
    env.ambient_light_energy=0.36
    camera.environment=env
    for key in ["base","power"]:
        var gltf = GLTFDocument.new()
        var state = GLTFState.new()
        if gltf.append_from_file("res://"+key+".glb",state)!=OK:
            quit(1)
            return
        var model=gltf.generate_scene(state)
        root.add_child(model)
        camera.position=Vector3(-8,3,20)
        camera.look_at(Vector3(-26,8,0))
        for i in range(6): await process_frame
        await RenderingServer.frame_post_draw
        print(key, " calls ", Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME), " primitives ",Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
        root.get_texture().get_image().save_png("res://"+key+".png")
        root.remove_child(model)
        model.free()
    quit()
