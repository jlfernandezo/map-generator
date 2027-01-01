extends SceneTree

# Camera positions in the local coordinates of the three review fixtures.
const VIEWS = {
    "stgo": [Vector3(-12.7,0,83), Vector3(-12,0,58)],
    "valpo": [Vector3(71,0,26), Vector3(88,0,-22)],
    "london": [Vector3(68,0,53), Vector3(74,0,12)]
}

func _initialize():
    run.call_deferred()

func ground(model, p):
    for node in model.find_children("Terrain*", "MeshInstance3D", true, false):
        var faces = node.mesh.get_faces()
        for i in range(0, faces.size(), 3):
            var hit = Geometry3D.ray_intersects_triangle(p + Vector3.UP * 300, Vector3.DOWN,
                faces[i], faces[i+1], faces[i+2])
            if hit != null:
                return hit
    push_error("Missing terrain")
    quit(1)
    return p

func run():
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
        var view = VIEWS[path.get_file().get_basename()]
        var start = ground(model, view[0])
        var end = ground(model, view[1])
        for mode in ["walk", "air"]:
            cam.position = start + Vector3.UP * 1.75 if mode == "walk" else end + Vector3(-11,27,13)
            if mode == "air" and path.get_file().get_basename() == "london":
                cam.position = end + Vector3(-9, 16, 34)
            cam.look_at(end + Vector3.UP * .4)
            for frame in range(3):
                await process_frame
            var calls = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
            print(path, " ", mode, " draws ", calls, " camera ", cam.position)
            if calls == 0 or root.get_texture().get_image().save_jpg(path + mode + ".jpg", .92) != OK:
                quit(1)
                return
        model.queue_free()
        await process_frame
    quit()
