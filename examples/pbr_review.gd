# godot --rendering-method forward_plus --resolution 640x360 -s pbr_review.gd -- /ruta/mapa.glb
extends SceneTree

var materials := {}

func inspect(node):
    var mesh = null
    if node is MeshInstance3D:
        mesh = node.mesh
    elif node is MultiMeshInstance3D and node.multimesh:
        mesh = node.multimesh.mesh
        print(node.name, " copies=", node.multimesh.instance_count)
    if mesh:
        for i in mesh.get_surface_count():
            var mat = mesh.surface_get_material(i)
            if mat is StandardMaterial3D and not materials.has(mat):
                materials[mat] = true
                print(mat.resource_name, " base=", mat.albedo_texture != null,
                    " alpha=", mat.transparency, " cutoff=", mat.alpha_scissor_threshold,
                    " uv=", bool(mesh.surface_get_format(i) & Mesh.ARRAY_FORMAT_TEX_UV),
                    " normal=", mat.normal_enabled and mat.normal_texture != null,
                    " ao=", mat.ao_enabled and mat.ao_texture != null,
                    " rough=", mat.roughness_texture != null, " metal=", mat.metallic_texture != null,
                    " tangent=", bool(mesh.surface_get_format(i) & Mesh.ARRAY_FORMAT_TANGENT))
    for child in node.get_children():
        inspect(child)


func _initialize():
    run.call_deferred()


func run():
    var args = OS.get_cmdline_user_args()
    var file = args[0]
    # Godot 4.5 agrupa las copias en el origen sin la extensión del proyecto.
    if "--instancing" in args:
        var plugin = load("res://addons/mapgen/gpu_instancing.gd")
        if plugin == null:
            quit(1)
            return
        GLTFDocument.register_gltf_document_extension(plugin.new())
    var doc = GLTFDocument.new()
    var state = GLTFState.new()
    var start = Time.get_ticks_msec()
    if doc.append_from_file(file, state) != OK:
        quit(1)
        return
    var scene = doc.generate_scene(state)
    root.add_child(scene)
    print("import_ms=", Time.get_ticks_msec() - start)
    inspect(scene)
    var sun = DirectionalLight3D.new()
    sun.rotation_degrees = Vector3(-45, -35, 0)
    root.add_child(sun)
    var cam = Camera3D.new()
    root.add_child(cam)
    # Plaza de Armas de Santiago, mismo origen y encuadre para las dos versiones.
    var views = {
        "aerial": [Vector3(0, 95, 55), Vector3.ZERO],
        "street": [Vector3(12, 1.7, 9), Vector3(-6, 0.4, 0)],
        "bench": [Vector3(27.6, 1.25, 82.3), Vector3(26.71, .48, 83.78)]
    }
    for view in views:
        cam.position = views[view][0]
        cam.look_at(views[view][1])
        for i in 8:
            await process_frame
        await RenderingServer.frame_post_draw
        print(view, " calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
            " textures=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED),
            " video=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED))
        if root.get_texture().get_image().save_png(file + "." + view + ".png") != OK:
            quit(1)
            return
    quit()
