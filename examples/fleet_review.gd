extends SceneTree

var camera := Camera3D.new()
var ext := preload("res://addons/mapgen/gpu_instancing.gd").new()
const SHOTS := {
	"car_sedan_4": 4.6, "car_hatch_6": 4.05, "car_suv_1": 4.65,
	"car_pickup_5": 5.15, "car_van_1": 5.5, "truck_6": 7.4,
	"moto_1": 2.9, "BikeParking_2": 2.4, "semi_6": 16.4, "car_wagon_4": 4.65,
}

func _initialize():
	run.call_deferred()

func run():
	GLTFDocument.register_gltf_document_extension(ext)
	root.add_child(camera)
	camera.fov = 31
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("cad7e1")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("eff5ff")
	env.ambient_light_energy = 0.32
	camera.environment = env
	var sun := DirectionalLight3D.new()
	root.add_child(sun)
	sun.rotation_degrees = Vector3(-40, 40, 0)
	sun.light_energy = 0.59
	var meshes := {}
	for edition in ["before","after"]:
		meshes.clear()
		for country in ["US","GB","VN"]:
			var path := "res://%s/%s.glb" % [edition,country]
			var doc := GLTFDocument.new()
			var state := GLTFState.new()
			assert(doc.append_from_file(path,state)==OK)
			var world := doc.generate_scene(state)
			root.add_child(world)
			var total := 0
			var far := 0
			for material in state.get_materials():
				if material.resource_name == "CarPaint":
					assert(material.vertex_color_use_as_albedo)
			for node in world.find_children("*", "MultiMeshInstance3D",true,false):
				var key := str(node.name)
				if key.begins_with("Traffic_") and key.ends_with("_far"):
					far += node.multimesh.instance_count
					assert(node.visibility_range_begin == 38)
				if key.begins_with("Traffic_") and key.ends_with("_near"):
					assert(node.visibility_range_end == 38)
					total += node.multimesh.instance_count
					key = key.trim_prefix("Traffic_").rsplit("_",true,2)[0]
				elif key.begins_with("BikeParking_2") and not key.ends_with("_far"):
					key = "BikeParking_2"
				else:
					continue
				if not meshes.has(key):
					meshes[key] = node.multimesh.mesh
			var meta = JSON.parse_string(FileAccess.get_file_as_string(path.get_basename()+".json"))
			assert(total == meta.furniture.traffic.size() and total == far)
			camera.position = Vector3(19, 2.9, 10)
			camera.look_at(Vector3(-15, 1, 1))
			await capture(edition+"_"+country)
			print(edition," ",country," near instances ",total," draw calls ",Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))
			world.free()
		var floor_mesh := MeshInstance3D.new()
		floor_mesh.mesh = PlaneMesh.new()
		floor_mesh.scale = Vector3(70,1,70)
		var mat := StandardMaterial3D.new()
		mat.albedo_color = Color("555f68")
		floor_mesh.material_override = mat
		root.add_child(floor_mesh)
		sun.shadow_enabled = true
		for key in SHOTS:
			if not meshes.has(key):
				print("Absent ",key)
				continue
			var model := MeshInstance3D.new()
			model.mesh = meshes[key]
			print(key," ",model.mesh.surface_get_arrays(0)[Mesh.ARRAY_COLOR][0], " ",model.mesh.get_surface_count())
			root.add_child(model)
			var height: float = {"car_suv_1":1.75,"car_van_1":2.4,"truck_6":3.35,"BikeParking_2":1.05,"moto_1":1.72}.get(key,model.get_aabb().size.y)
			var size: float = SHOTS[key]
			var target := Vector3(0,height*0.5,0)
			camera.position = target + Vector3(.995,.41,1.29)*size
			if key=="BikeParking_2":
				camera.position = target + Vector3(1.36,.45,.68)*size
			camera.look_at(target)
			await capture(edition+"_"+key)
			model.free()
		sun.shadow_enabled = false
		floor_mesh.free()
	GLTFDocument.unregister_gltf_document_extension(ext)
	quit()

func capture(label):
	for i in 4:
		await RenderingServer.frame_post_draw
	root.get_texture().get_image().save_png("res://"+label+".png")
