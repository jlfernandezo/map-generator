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
        var targets = {
            "CL": [Vector3(25,0,71.21),Vector3(1.6,1.4,2.6)],
            "ES": [Vector3(6.2,0,16.8),Vector3(-2.1,1.35,1.6)],
            "central": [Vector3(-7.18,0,-84.01),Vector3(-2,1.6,-3.2)],
            "reading": [Vector3(-14.68,1.41,-.82),Vector3(-1.5,1.5,2.8)]
        }
        var site = path.get_file().split("-")[0]
        var target = targets[site][0]
        var sectors = model.find_children("*", "MultiMeshInstance3D", true, false)
        var meshes := {}
        var pbr := 0
        var paired := 0
        for sector in sectors:
            var extras = sector.get_meta("extras", {})
            if not extras.has("mapgen_prop"):
                continue
            paired += 1
            var mesh = sector.multimesh.mesh
            meshes[mesh.get_instance_id()] = true
            var mat = mesh.surface_get_material(0)
            if mat.normal_enabled and mat.normal_texture and mat.ao_enabled and mat.ao_texture and mat.roughness_texture:
                pbr += 1
        print("MULTI ",sectors.size()," PROP ",paired," MESH ",meshes.size()," PBR ",pbr)
        if sectors.is_empty() or (OS.has_environment("REQUIRE_PROP_PBR") and (paired == 0 or pbr * 2 != paired)):
            quit(1)
            return
        for level in ["near", "far"]:
            cam.position = target + targets[site][1] if level == "near" else Vector3(30,76,85)
            cam.look_at(target + Vector3.UP * .52 if level == "near" else Vector3.ZERO)
            for frame in range(4):
                await process_frame
            await RenderingServer.frame_post_draw
            var calls = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
            var tris = RenderingServer.viewport_get_render_info(root.get_viewport_rid(), RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE, RenderingServer.VIEWPORT_RENDER_INFO_PRIMITIVES_IN_FRAME)
            var tex = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED)
            var buf = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED)
            var active := [0,0]
            for sector in sectors:
                if not sector.get_meta("extras", {}).has("mapgen_prop"):
                    continue
                var distance = cam.position.distance_to(sector.global_transform * sector.get_aabb().get_center())
                if distance >= sector.visibility_range_begin and distance < sector.visibility_range_end:
                    var mesh = sector.multimesh.mesh
                    active[int(sector.visibility_range_begin > 0)] += sector.multimesh.instance_count * mesh.surface_get_array_index_len(0) / 3
            print(path, " ", level, " calls ", calls, " visible ", tris, " tex ",tex," buf ",buf," LOD ",active)
            if calls == 0 or root.get_texture().get_image().save_jpg(path.get_basename() + "-" + level + ".jpg", .92) != OK:
                quit(1)
                return
        model.queue_free()
        await process_frame
    quit()
