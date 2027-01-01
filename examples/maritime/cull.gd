extends SceneTree
func _initialize():
    check.call_deferred()
func check():
    var camera = Camera3D.new()
    root.add_child(camera)
    camera.far = 4000
    camera.position = Vector3(380,700,660)
    camera.current = true
    var folder = OS.get_cmdline_user_args()[0].trim_suffix("/") + "/"
    for far in [false,true]:
        var scene = Node3D.new()
        root.add_child(scene)
        var count = 0
        for file in DirAccess.get_files_at(folder):
            if not file.begins_with("tile_") or not file.ends_with(".glb") or file.ends_with("_lod.glb") != far:
                continue
            var doc = GLTFDocument.new()
            var data = GLTFState.new()
            assert(doc.append_from_file(folder + file,data) == OK)
            var tile = doc.generate_scene(data)
            scene.add_child(tile)
            for n in tile.find_children("*","VisualInstance3D",true,false):
                n.visible = n.name.begins_with("PortEquipment") or n.name.begins_with("PortDistant")
                if n.visible:
                    count += 1
                    assert(n.name.begins_with("PortDistant") == far)
        for target in [Vector3.ZERO, camera.position * 2]:
            camera.look_at(target)
            for i in range(6):
                await RenderingServer.frame_post_draw
            assert(count > 0)
            print("far ",far," nodes ",count," looking ",target," draws ", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)," triangles ",RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME))
        scene.free()
    quit()
