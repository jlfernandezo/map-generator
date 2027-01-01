extends SceneTree

func _initialize():
    call_deferred("run")

func run():
    var light = DirectionalLight3D.new()
    root.add_child(light)
    light.rotation_degrees = Vector3(-47, -30, 0)
    light.light_energy = 1.5
    var cam = Camera3D.new()
    root.add_child(cam)
    cam.current = true
    var world = WorldEnvironment.new()
    world.environment = Environment.new()
    world.environment.background_mode = Environment.BG_COLOR
    world.environment.background_color = Color("b3c9dd")
    world.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    world.environment.ambient_light_color = Color.WHITE
    world.environment.ambient_light_energy = 0.55
    root.add_child(world)
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        root.add_child(scene)
        var surfaces = 0
        var tris = 0
        for node in scene.find_children("*", "Node3D", true, false):
            if node is ImporterMeshInstance3D:
                var visible_mesh = MeshInstance3D.new()
                visible_mesh.mesh = node.mesh.get_mesh()
                visible_mesh.name = node.name
                node.replace_by(visible_mesh)
                visible_mesh.transform = node.transform
                node.free()
                node = visible_mesh
            if "occonly" in node.name:
                node.hide()
            elif node is MeshInstance3D and node.mesh:
                surfaces += node.mesh.get_surface_count()
                for i in node.mesh.get_surface_count():
                    tris += node.mesh.surface_get_array_index_len(i) / 3
        var key = path.get_file().get_basename()
        var h = {"berlin":115.0, "alden":19.2, "plaza":149.0, "arctic":28.8, "dexter":51.8, "cyrene":54.4, "park":70.4, "mstreet":51.0, "columbia":103.63, "interchem":168.0,"salesforce":192.0,"apparel":153.0,"swiss":82.0}[key]
        var dim = {"berlin":146.0, "alden":75.0, "plaza":181.0, "arctic":85.0, "dexter":125.0, "cyrene":112.0, "park":120.0, "mstreet":125.0, "columbia":145.0, "interchem":210.0,"salesforce":235.0,"apparel":200.0,"swiss":110.0}[key]
        cam.projection = Camera3D.PROJECTION_ORTHOGONAL
        cam.size = dim
        var target = Vector3(0, h * 0.43, 0)
        for view in [0, 1]:
            var pos = Vector3(1, 0.75, 1.3) if view == 0 else Vector3(-0.9, 0.10, -1.2)
            cam.look_at_from_position(target + 230 * pos, target)
            for frame in 6:
                await process_frame
            var calls = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
            print(path, " ", view, " surfaces ", surfaces, " triangles ", tris, " draw ", calls)
            if root.get_texture().get_image().save_png(path + str(view) + ".png") != OK or calls == 0 or tris == 0:
                quit(2)
                return
        scene.free()
    quit()
