extends SceneTree

var hits := {}
var bases := {}
var textures := {}
var albedos := {}
var triangles := 0

func _initialize():
    run.call_deferred()

func vec(a):
    return Vector3(a[0], a[1], a[2])

# World-space probes also work without physics shapes or an editor import.
func inspect(node, probes):
    if node is MeshInstance3D and node.mesh and node.is_visible_in_tree():
        for i in node.mesh.get_surface_count():
            var mat = node.get_active_material(i)
            if mat is BaseMaterial3D and mat.albedo_texture:
                var slot = str(node.name) + "/" + str(i)
                textures[slot] = mat.albedo_texture.get_width()
                var name = mat.resource_name if mat.resource_name else slot
                albedos[name] = albedos.get(name, 0) + 1
        var faces = node.global_transform * node.mesh.get_faces()
        triangles += faces.size() / 3
        var bounds = node.global_transform * node.get_aabb()
        for pattern in bases:
            if node.name.match(pattern):
                bases[pattern].append(bounds.position.y)
        for p in probes:
            var a = vec(p.from)
            var b = vec(p.to)
            if not node.name.match(p.mesh) or bounds.grow(0.001).intersects_segment(a, b) == null:
                continue
            for i in range(0, faces.size(), 3):
                var h = Geometry3D.segment_intersects_triangle(a, b, faces[i], faces[i+1], faces[i+2])
                if h != null and (not hits.has(p.id) or a.distance_to(h) < hits[p.id].distance):
                    hits[p.id] = {"mesh": node.name, "distance": a.distance_to(h), "y": h.y}
    for child in node.get_children():
        inspect(child, probes)

func run():
    var args = OS.get_cmdline_user_args()
    var dir = args[1]
    var plan = JSON.parse_string(FileAccess.get_file_as_string(dir + "/plan.json"))
    seed(int(plan.seed))
    var replay = plan.has("site")
    if replay:
        GLTFDocument.register_gltf_document_extension(load("res://addons/mapgen/gpu_instancing.gd").new())
    var doc = GLTFDocument.new()
    var state = GLTFState.new()
    if doc.append_from_file(args[0], state) != OK:
        quit(1)
        return
    var model = doc.generate_scene(state)
    if not model:
        quit(1)
        return
    root.add_child(model)
    for node in model.find_children("*-occonly", "MeshInstance3D", true, false):
        node.hide()
    for pattern in plan.grounded:
        bases[pattern] = []
    inspect(model, plan.probes)
    var report = {"albedos": albedos, "bases": bases, "hits": hits, "textures": textures, "triangles": triangles, "frames": []}
    if args[2] == "render":
        report.device = RenderingServer.get_video_adapter_name()
        report.renderer = RenderingServer.get_current_rendering_method()
        var sun = DirectionalLight3D.new()
        root.add_child(sun)
        sun.rotation_degrees = vec(plan.sun)
        var world = WorldEnvironment.new()
        world.environment = Environment.new()
        world.environment.background_mode = Environment.BG_COLOR
        world.environment.background_color = Color("b4cfe6")
        world.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
        world.environment.ambient_light_color = Color("ababab")
        root.add_child(world)
        var camera = Camera3D.new()
        root.add_child(camera)
        camera.fov = 60
        var traffic
        var water = []
        var tick = 0
        if replay:
            var waves = FileAccess.file_exists("res://addons/mapgen/water_material.gd")
            var adapter = load("res://addons/mapgen/water_material.gd" if waves else "res://addons/mapgen/view_ranges.gd")
            for node in model.find_children("Water*", "MeshInstance3D", true, false):
                if waves:
                    adapter.apply_water(node, 1.0, false)
                else:
                    adapter.apply_water(node)
                for index in node.mesh.get_surface_count():
                    var mat = node.get_surface_override_material(index)
                    if mat is ShaderMaterial:
                        water.append(mat)
            traffic = load("res://addons/mapgen/mapgen_traffic.gd").new()
            traffic.map = model
            traffic.metadata_path = args[0].get_basename() + ".json"
            model.add_child(traffic)
            traffic.set_process(false)
            report.cars = traffic.flow.cars.size()
            report.water = water.size()
        for view in plan.views:
            if replay:
                while tick < roundi(view.seconds * 60):
                    traffic._process(1.0 / 60.0)
                    tick += 1
                for mat in water:
                    mat.set_shader_parameter("wave_time", tick / 60.0)
            camera.look_at_from_position(vec(view.eye), vec(view.target))
            var cpu = []
            var calls = []
            for i in 9:
                await RenderingServer.frame_post_draw
                if i >= 4:
                    cpu.append(RenderingServer.get_frame_setup_time_cpu())
                    calls.append(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME))
            cpu.sort()
            calls.sort()
            report.frames.append({"id": view.id, "cpu_ms": cpu[2], "draws": calls[2]})
            if replay:
                var positions = []
                for car in traffic.flow.cars:
                    positions.append(str(traffic.flow.pose(car).origin))
                report.frames.back().traffic = positions
                report.frames.back().tick = tick
            var image = root.get_texture().get_image()
            if image.save_png(dir + "/" + view.id + ".png") != OK:
                quit(1)
                return
    var file = FileAccess.open(dir + "/state.json", FileAccess.WRITE)
    file.store_string(JSON.stringify(report, "  "))
    file.close()
    quit()
