extends SceneTree

const Stream := preload("../addons/mapgen/mapgen_streamer.gd")
var failures := 0


func check(ok: bool, label: String) -> void:
	if not ok:
		failures += 1
		push_error(label)


func _initialize() -> void:
	call_deferred("run")


func write(path: String, data: Dictionary) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(JSON.stringify(data))
	file.close()


func load_piece(stream: Stream, tile: Dictionary, level: int, scene: Node3D) -> Node:
	tile.want = level
	stream._loading += 1
	stream._place(tile, level, scene)
	return scene.get_node_or_null("MapgenTraffic")


func run() -> void:
	var path := "user://stream_test_%s" % Time.get_ticks_usec()
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(path))
	write(path + "/a.json", {"graph":{"file":"a_grafo.json"}})
	write(path + "/a_grafo.json", {"nodes":[{"position":[0,0,0]}], "edges":[]})
	var row := {"id":"a", "min":[100,0,20], "max":[200,1,120], "offset":[150,0,70],
		"file":"a.glb", "lod":"a_lod.glb", "metadata":"a.json", "graph":"a_grafo.json"}
	write(path + "/corredor.json", {"format":"mapgen-corridor", "pieces":[row]})
	var stream := Stream.new()
	root.add_child(stream)
	stream.set_process(false)
	check(stream.open(path + "/corredor.json"), "open manifest")
	var tile := stream._tiles[0]
	check(load_piece(stream, tile, Stream.LEVEL_FULL, Node3D.new()) == null, "default disabled")
	stream._drop(tile, Stream.LEVEL_FULL)
	stream.corridor_traffic = true
	stream._process(21.5)
	var first := load_piece(stream, tile, Stream.LEVEL_FULL, Node3D.new())
	check(first != null and first.flow != null, "read relative graph")
	check(first.map.position == Vector3(150,0,70), "map space")
	check(first.state_at(0,0) == "Red", "streamer time at load")
	check(load_piece(stream, tile, Stream.LEVEL_FAR, Node3D.new()) == null, "no LOD simulation")
	await process_frame
	check(not is_instance_valid(first), "released on LOD change")
	stream._process(2.0)
	var second := load_piece(stream, tile, Stream.LEVEL_FULL, Node3D.new())
	check(second.state_at(0,1) == "Green", "reload follows shared time")
	stream._drop(tile, Stream.LEVEL_FULL)
	var existing := Node3D.new()
	var custom := Stream.Traffic.new()
	existing.add_child(custom)
	load_piece(stream, tile, Stream.LEVEL_FULL, existing)
	check(existing.get_child_count() == 1, "preserve existing controller")
	stream._drop(tile, Stream.LEVEL_FULL)
	tile.graph = null
	var signals := load_piece(stream, tile, Stream.LEVEL_FULL, Node3D.new())
	check(signals != null and signals.flow == null, "signals without graph")
	stream.close()
	await process_frame
	check(not is_instance_valid(signals), "release on close")
	stream.free()
	for file in ["corredor.json", "a.json", "a_grafo.json", ""]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path.path_join(file)))
	print("corridor_traffic failures: ", failures)
	quit(failures)
