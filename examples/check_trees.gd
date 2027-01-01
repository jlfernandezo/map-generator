extends SceneTree

func _initialize():
    run.call_deferred()

func run():
    GLTFDocument.register_gltf_document_extension(preload("res://addons/mapgen/gpu_instancing.gd").new())
    for path in OS.get_cmdline_user_args():
        print(path)
        var doc = GLTFDocument.new()
        var state = GLTFState.new()
        if doc.append_from_file(path, state) != OK:
            quit(1)
            return
        var scene = doc.generate_scene(state)
        root.add_child(scene)
        var stream = FileAccess.open(path+".bin3", FileAccess.WRITE)
        var rows = FileAccess.open(path+".list", FileAccess.WRITE)
        for node in scene.find_children("*","",true,false):
            if not (node is MeshInstance3D or node is MultiMeshInstance3D):
                continue
            var mm = node.multimesh if node is MultiMeshInstance3D else null
            var mesh = mm.mesh if mm else node.mesh
            if not mesh: continue
            for s in mesh.get_surface_count():
                var arr = mesh.surface_get_arrays(s)
                var v = arr[Mesh.ARRAY_VERTEX]
                var idx = arr[Mesh.ARRAY_INDEX]
                var faces: PackedVector3Array = v
                if idx != null:
                    faces = PackedVector3Array()
                    faces.resize(idx.size())
                    for j in idx.size():
                        faces[j] = v[idx[j]]
                var mat = mesh.surface_get_material(s)
                for k in (mm.instance_count if mm else 1):
                    var pose = node.global_transform
                    if mm: pose *= mm.get_instance_transform(k)
                    var world: PackedVector3Array = pose * faces
                    stream.store_buffer(world.to_byte_array())
                    rows.store_line(JSON.stringify([node.name,mat.resource_name if mat else "",k,world.size()/3,pose.origin.x,pose.origin.y,pose.origin.z]))
        stream.close()
        rows.close()
        scene.free()
    quit()
