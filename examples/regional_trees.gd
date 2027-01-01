extends SceneTree

func _initialize():
    run.call_deferred()

func run():
    GLTFDocument.register_gltf_document_extension(preload("res://addons/mapgen/gpu_instancing.gd").new())
    var camera = Camera3D.new()
    root.add_child(camera)
    var sun = DirectionalLight3D.new()
    sun.rotation_degrees = Vector3(-50, -35, 0)
    root.add_child(sun)
    var env = Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color(0.64,0.78,0.91)
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color.WHITE
    env.ambient_light_energy = 0.52
    camera.environment = env
    for path in OS.get_cmdline_user_args():
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        root.add_child(scene)
        var instances = scene.find_children("*","MultiMeshInstance3D",true,false)
        var trees = 0
        var triangles_file = FileAccess.open(path + ".triangles", FileAccess.WRITE) if path.ends_with("/AU.glb") else null
        for node in instances:
            if node.name.begins_with("Trees_"):
                trees += node.multimesh.instance_count
                if triangles_file:
                    var mesh = node.multimesh.mesh
                    var faces = mesh.get_faces()
                    for i in node.multimesh.instance_count:
                        var pose = node.global_transform * node.multimesh.get_instance_transform(i)
                        var world: PackedVector3Array = pose * faces
                        triangles_file.store_buffer(world.to_byte_array())
        if triangles_file:
            triangles_file.close()
        if not trees:
            push_error("Missing tree MultiMesh")
            quit(1)
            return
        print(path," MultiMesh=",instances.size(), " trees=",trees)
        for view in ["cab","air"]:
            camera.position = Vector3(0,3.1,45) if view == "cab" else Vector3(0,118,66)
            var focus = Vector3(0,6,0)
            if path.ends_with("/sg.glb") and view == "cab":
                camera.position = Vector3(-20,3.1,82)
                focus = Vector3(-34,6,56)
            if path.ends_with("/SG.glb") and view == "cab":
                camera.position = Vector3(10,3.1,92)
                focus = Vector3(-44,9,46)
            if path.ends_with("/AU.glb"):
                camera.position = Vector3(-42,3.1,35) if view == "cab" else Vector3(0,200,98)
                focus = Vector3(-66,5,-30) if view == "cab" else Vector3.ZERO
            camera.look_at(focus)
            for i in 3:
                await RenderingServer.frame_post_draw
            var start = Time.get_ticks_msec()
            for i in 5:
                await RenderingServer.frame_post_draw
            print(view," ms=",(Time.get_ticks_msec()-start)/5.0," draws=",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)," triangles=",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)," bytes=",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED))
            root.get_texture().get_image().save_jpg(path.get_basename()+"-"+view+".jpg",0.88)
        scene.free()
    quit()
