extends SceneTree

func _initialize():
    run.call_deferred()

func run():
    GLTFDocument.register_gltf_document_extension(preload("res://addons/mapgen/gpu_instancing.gd").new())
    var cam = Camera3D.new()
    root.add_child(cam)
    cam.near = .09
    cam.fov = 65
    var env = Environment.new()
    env.background_mode = Environment.BG_SKY
    env.sky = Sky.new()
    env.sky.sky_material = ProceduralSkyMaterial.new()
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color(.86,.9,1)
    env.ambient_light_energy = .35
    env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
    env.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
    env.ambient_light_sky_contribution = 0.0
    cam.environment = env
    var sun = DirectionalLight3D.new()
    root.add_child(sun)
    sun.rotation_degrees = Vector3(-52, -32, 0)
    sun.light_energy = .63
    sun.shadow_enabled = true
    sun.directional_shadow_max_distance = 240
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var model = doc.generate_scene(state)
        root.add_child(model)
        # Honour GLB COLOR_0 even in the runtime importer.
        for part in model.find_children("*", "MeshInstance3D", true, false):
            for i in range(part.mesh.get_surface_count()):
                var mat = part.mesh.surface_get_material(i)
                if mat is BaseMaterial3D and part.mesh.surface_get_format(i) & Mesh.ARRAY_FORMAT_COLOR:
                    mat.vertex_color_use_as_albedo = true
        var chile = path.get_file().begins_with("CL")
        var end = Vector3(25,0,71.21) if chile else Vector3(6.2,0,16.8)
        cam.position = end + (Vector3(1.6,1.4,2.6) if chile else Vector3(-2.1,1.35,1.6))
        cam.look_at(end + Vector3.UP * .52)
        for frame in range(3):
            await process_frame
        var calls = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
        print(path, " draws ", calls, " camera ", cam.position)
        if calls == 0 or root.get_texture().get_image().save_jpg(path.get_basename() + ".jpg", .92) != OK:
            quit(1)
            return
        model.queue_free()
        await process_frame
    quit()
