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
    var views = {
        "ground":[Vector3(-42,2.4,88),Vector3(-50,5,103)],
        "aerial":[Vector3(-4,62,99),Vector3(-32,0,61)]
    }
    for folder in OS.get_cmdline_user_args():
        for far in [false, true]:
            var path = folder + "/SGcsv"
            var scene = Node3D.new()
            root.add_child(scene)
            for file in DirAccess.get_files_at(path):
                if not file.ends_with(".glb") or file.ends_with("_lod.glb") != far: continue
                var doc = GLTFDocument.new()
                var state = GLTFState.new()
                if doc.append_from_file(path+"/"+file, state) != OK:
                    quit(1)
                    return
                scene.add_child(doc.generate_scene(state))
            for key in views:
                camera.position = views[key][0]
                camera.look_at(views[key][1])
                for i in 3:
                    await RenderingServer.frame_post_draw
                var suffix = "-far" if far else "-near"
                root.get_texture().get_image().save_jpg(path+"-"+key+suffix+".jpg",0.93)
            scene.free()
    quit()
