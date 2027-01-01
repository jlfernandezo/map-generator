## Carga por partes un mapa generado con `mapgen generate --tiles METROS`, o un corredor de
## `mapgen corridor` (en ese caso `manifest` es su `corredor.json` y cada tramo se pone solo en su lugar).
##
## Uso: copia la carpeta del mapa (la que tiene `tiles.json`) dentro del proyecto, agrega un Node3D a
## tu escena, ponle este script, indica el `tiles.json` en `manifest` y el jugador o la cámara en
## `target`. Mientras el juego corre, las baldosas a menos de `near_distance` se cargan completas (con
## colisiones); hasta `far_distance` se usa su versión liviana (suelo, agua, calles y edificios, sin
## colisiones); más lejos se descargan. Todo se carga en segundo plano, sin detener el juego.
##
## Las baldosas ya vienen en su lugar: este nodo debe quedar sin mover ni girar, igual que el mapa.
##
## Dentro del proyecto (`res://`) usa las escenas que Godot ya importó. Con una carpeta de fuera del
## proyecto (`user://` o una ruta del disco) lee los .glb directamente y crea él mismo las colisiones.
##
## Al exportar el juego, agrega `*.json` en *Exportar → Recursos → Filtros para exportar archivos que
## no son recursos*, para que `tiles.json` vaya incluido.
extends Node3D

## Una baldosa quedó a la vista. `level` es LEVEL_FAR (liviana) o LEVEL_FULL (completa).
signal tile_loaded(id: String, level: int, node: Node3D)
## Una baldosa (o una de sus versiones) se quitó de la escena.
signal tile_unloaded(id: String, level: int)

const Traffic := preload("mapgen_traffic.gd")
const LEVEL_NONE := 0
const LEVEL_FAR := 1
const LEVEL_FULL := 2

## El `tiles.json` de la carpeta del mapa.
@export_file("*.json") var manifest := ""
## Nodo alrededor del cual se carga el mapa. Vacío: la cámara activa.
@export var target: NodePath
## Hasta esta distancia (m) las baldosas se cargan completas.
@export var near_distance := 300.0
## Hasta esta distancia (m) se muestra la versión liviana. 0: no usarla.
@export var far_distance := 1500.0
## Margen (m) antes de bajar de nivel o descargar, para que una baldosa no entre y salga en el borde.
@export var margin := 50.0
## Cada cuántos segundos se revisa qué cargar.
@export var update_interval := 0.25
## Cuántas baldosas se cargan a la vez en segundo plano.
@export var max_loading := 2
## En un corredor, muestra su lejanía (`lejania.glb`: cerros, cordillera y edificios altos fuera de la franja).
@export var show_backdrop := true
## Activa el tránsito y los semáforos de los tramos completos de un corredor al cargarlos.
@export var corridor_traffic := false
## Escribe en la consola cada carga y descarga.
@export var verbose := false

var _base := ""
var _tiles: Array[Dictionary] = []
var _loading := 0
var _clock := 0.0
var _road_seconds := 0.0
var _mutex := Mutex.new()
var _finished: Array = []  # [mapa, baldosa, nivel, nodo] que dejó listo un hilo
var _generation := 0  # cambia al abrir otro mapa: lo que llegue del anterior se descarta
var _textures := {}  # nombre -> WeakRef: al leer .glb sueltos, una sola copia de cada textura para todas las baldosas
static var _instancing_registered := false

const _TEXTURE_SLOTS := ["albedo_texture", "normal_texture", "roughness_texture", "metallic_texture", "ao_texture", "emission_texture"]


func _ready() -> void:
	if manifest != "":
		open(manifest)


## Abre un `tiles.json`. Devuelve false si no se pudo leer.
func open(path: String) -> bool:
	close()
	var text := FileAccess.get_file_as_string(path)
	var data = JSON.parse_string(text) if text != "" else null
	if typeof(data) != TYPE_DICTIONARY or data.get("format", "") not in ["mapgen-tiles", "mapgen-corridor"]:
		push_error("MapgenStreamer: no se pudo leer %s" % path)
		return false
	manifest = path
	_base = path.get_base_dir()
	# Un corredor trae «pieces»: cada tramo está en metros de su propio centro y el índice dice dónde va («offset»).
	for row in data.get("tiles", data.get("pieces", [])):
		var low: Array = row["min"]
		var high: Array = row["max"]
		var offset: Array = row.get("offset", [0.0, 0.0, 0.0])
		_tiles.append({
			"id": String(row["id"]),
			"metadata": row.get("metadata") if data.format == "mapgen-corridor" else null,
			"graph": row.get("graph"),
			"offset": Vector3(offset[0], offset[1], offset[2]),
			"files": {LEVEL_FULL: String(row["file"]), LEVEL_FAR: String(row["lod"]) if row.get("lod") != null else ""},
			"rect": Rect2(low[0], low[2], high[0] - low[0], high[2] - low[2]),
			"want": LEVEL_NONE,
			"nodes": {},
			"loading": {},
		})
	# La lejanía de un corredor (relieve y edificios altos fuera de la franja) está siempre a la vista, sin colisiones.
	var backdrop = data.get("backdrop")
	if show_backdrop and typeof(backdrop) == TYPE_DICTIONARY:
		_tiles.append({
			"id": "lejania",
			"offset": Vector3.ZERO,
			"files": {LEVEL_FULL: String(backdrop["file"]), LEVEL_FAR: ""},
			"rect": Rect2(),
			"always": true,
			"want": LEVEL_NONE,
			"nodes": {},
			"loading": {},
		})
	if verbose:
		print("MapgenStreamer: ", _tiles.size(), " baldosas en ", _base)
	_clock = update_interval
	return true


## Quita todas las baldosas y olvida el mapa.
func close() -> void:
	for tile in _tiles:
		tile["want"] = LEVEL_NONE
		for level in tile["nodes"].keys():
			_drop(tile, level)
	_tiles = []
	_loading = 0
	_generation += 1


## Niveles a la vista por baldosa: { "2_3": LEVEL_FULL, ... }.
func loaded_tiles() -> Dictionary:
	var out := {}
	for tile in _tiles:
		for level in tile["nodes"]:
			out[tile["id"]] = max(out.get(tile["id"], LEVEL_NONE), level)
	return out


## ¿Está ya a la vista todo lo que corresponde a la posición actual?
func is_settled() -> bool:
	for tile in _tiles:
		if not tile["loading"].is_empty() or (tile["want"] != LEVEL_NONE and not tile["nodes"].has(tile["want"])):
			return false
	return true


func _process(delta: float) -> void:
	_road_seconds += delta
	_collect()
	_clock += delta
	if _clock < update_interval or _tiles.is_empty():
		return
	_clock = 0.0
	var where = _target_position()
	if where == null:
		return
	var here := Vector2(where.x, where.z)
	var queue: Array = []
	for tile in _tiles:
		var distance := _distance(tile["rect"], here)
		var want := _wanted(tile, distance)
		tile["want"] = want
		if want == LEVEL_NONE:
			for level in tile["nodes"].keys():
				_drop(tile, level)
		elif tile["nodes"].has(want):
			for level in tile["nodes"].keys():
				if level != want:
					_drop(tile, level)  # la versión nueva ya está: se va la anterior
		elif not tile["loading"].has(want):
			queue.append([distance, tile])
	queue.sort_custom(func(a, b): return a[0] < b[0])  # primero lo más cercano
	for entry in queue:
		if _loading >= max_loading:
			break
		_request(entry[1], entry[1]["want"])


func _target_position():
	var node: Node3D = get_node_or_null(target) as Node3D if not target.is_empty() else null
	if node == null:
		node = get_viewport().get_camera_3d()
	if node == null:
		return null
	return to_local(node.global_position)


func _distance(rect: Rect2, point: Vector2) -> float:
	var dx := maxf(maxf(rect.position.x - point.x, point.x - rect.end.x), 0.0)
	var dy := maxf(maxf(rect.position.y - point.y, point.y - rect.end.y), 0.0)
	return Vector2(dx, dy).length()


func _wanted(tile: Dictionary, distance: float) -> int:
	if tile.get("always", false):
		return LEVEL_FULL
	var current: int = tile["want"]
	if distance <= near_distance + (margin if current == LEVEL_FULL else 0.0):
		return LEVEL_FULL
	if far_distance > 0.0 and tile["files"][LEVEL_FAR] != "" and distance <= far_distance + (margin if current != LEVEL_NONE else 0.0):
		return LEVEL_FAR
	return LEVEL_NONE


func _request(tile: Dictionary, level: int) -> void:
	var path: String = _base.path_join(tile["files"][level])
	_loading += 1
	if path.begins_with("res://") and ResourceLoader.exists(path, "PackedScene"):
		if ResourceLoader.load_threaded_request(path, "PackedScene") != OK:
			_loading -= 1
			push_error("MapgenStreamer: no se pudo pedir %s" % path)
			return
		tile["loading"][level] = path
	else:
		if not _instancing_registered:
			# Fuera del editor nadie registró la lectura de copias (--instancing): se hace aquí, una vez.
			GLTFDocument.register_gltf_document_extension(preload("gpu_instancing.gd").new())
			_instancing_registered = true
		tile["loading"][level] = ""
		WorkerThreadPool.add_task(_load_file.bind(_generation, tile, level, path))


## Corre en un hilo: lee el .glb, arma sus nodos y deja lista la colisión de los que terminan en -col.
func _load_file(generation: int, tile: Dictionary, level: int, path: String) -> void:
	var document := GLTFDocument.new()
	var state := GLTFState.new()
	var scene: Node = null
	if document.append_from_file(path, state) == OK:
		scene = document.generate_scene(state)
	if scene != null:
		for node in scene.find_children("*-col", "MeshInstance3D", true, false):
			var body := StaticBody3D.new()
			var shape := CollisionShape3D.new()
			shape.shape = node.mesh.create_trimesh_shape()
			body.add_child(shape)
			node.add_child(body)
			node.name = String(node.name).trim_suffix("-col")
		# Las cajas de colisión de árboles, faroles y autos (-colonly): solo el cuerpo, sin malla visible.
		for node in scene.find_children("*-colonly", "MeshInstance3D", true, false):
			var body := StaticBody3D.new()
			var shape := CollisionShape3D.new()
			shape.shape = node.mesh.create_trimesh_shape()
			body.add_child(shape)
			body.transform = node.transform
			body.name = String(node.name).trim_suffix("-colonly")
			node.replace_by(body)
			node.free()
		# Los oclusores de los edificios (-occonly): lo que queda detrás de una manzana no se dibuja.
		for node in scene.find_children("*-occonly", "MeshInstance3D", true, false):
			var occluder := ArrayOccluder3D.new()
			var vertices := PackedVector3Array()
			var indices := PackedInt32Array()
			for i in node.mesh.get_surface_count():
				var arrays: Array = node.mesh.surface_get_arrays(i)
				var base := vertices.size()
				vertices.append_array(arrays[Mesh.ARRAY_VERTEX])
				for index in arrays[Mesh.ARRAY_INDEX]:
					indices.append(base + index)
			occluder.set_arrays(vertices, indices)
			var instance := OccluderInstance3D.new()
			instance.occluder = occluder
			instance.transform = node.transform
			instance.name = String(node.name).trim_suffix("-occonly")
			node.replace_by(instance)
			node.free()
		_share_textures(scene)
	_mutex.lock()
	_finished.append([generation, tile, level, scene])
	_mutex.unlock()


## Cada .glb leído suelto trae sus propias copias de las texturas compartidas: se cambian por la que
## ya esté en uso, para no repetirlas en la memoria de video.
func _share_textures(scene: Node) -> void:
	var seen := {}
	for node in scene.find_children("*", "MeshInstance3D", true, false):
		for i in node.mesh.get_surface_count():
			var material := node.mesh.surface_get_material(i) as BaseMaterial3D
			if material == null or seen.has(material):
				continue
			seen[material] = true
			for slot in _TEXTURE_SLOTS:
				var texture: Texture2D = material.get(slot)
				if texture == null or texture.resource_name == "":
					continue
				_mutex.lock()
				var known: WeakRef = _textures.get(texture.resource_name)
				var shared: Texture2D = known.get_ref() if known != null else null
				if shared == null:
					_textures[texture.resource_name] = weakref(texture)
				_mutex.unlock()
				if shared != null and shared != texture:
					material.set(slot, shared)


## Recoge lo que terminó de cargarse y lo pone en la escena.
func _collect() -> void:
	for tile in _tiles:
		for level in tile["loading"].keys():
			var path: String = tile["loading"][level]
			if path == "":
				continue
			var status := ResourceLoader.load_threaded_get_status(path)
			if status == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
				continue
			var scene: Node = null
			if status == ResourceLoader.THREAD_LOAD_LOADED:
				scene = (ResourceLoader.load_threaded_get(path) as PackedScene).instantiate()
			_place(tile, level, scene)
	_mutex.lock()
	var ready := _finished
	_finished = []
	_mutex.unlock()
	for entry in ready:
		if entry[0] == _generation:
			_place(entry[1], entry[2], entry[3])
		elif entry[3] != null:
			entry[3].free()  # el mapa se cerró mientras cargaba


func _place(tile: Dictionary, level: int, scene: Node) -> void:
	tile["loading"].erase(level)
	_loading -= 1
	if scene == null:
		push_error("MapgenStreamer: no se pudo cargar %s" % tile["files"][level])
		return
	if tile["want"] != level:
		scene.free()  # el jugador ya se alejó (o se acercó) mientras cargaba
		return
	scene.name = "Tile_%s%s" % [tile["id"], "_lod" if level == LEVEL_FAR else ""]
	if scene is Node3D:
		(scene as Node3D).position = tile["offset"]
	# Loose GLBs bypass the editor post-import. Work on the main thread.
	for water in scene.find_children("Water*", "MeshInstance3D", true, false):
		if not water.has_node("MapgenWaterClock"):
			preload("water_material.gd").apply_water(water)
		for i in water.mesh.get_surface_count():
			var mat := water.get_surface_override_material(i) as ShaderMaterial
			if mat and mat.shader == preload("water.gdshader"):
				mat.set_shader_parameter("wave_range", clampf(near_distance * 0.8, 1.0, 480.0))
	if corridor_traffic and level == LEVEL_FULL and scene is Node3D:
		_attach_traffic(tile, scene)
	add_child(scene)
	tile["nodes"][level] = scene
	for other in tile["nodes"].keys():
		if other != level:
			_drop(tile, other)
	if verbose:
		print("MapgenStreamer: + ", scene.name)
	tile_loaded.emit(tile["id"], level, scene)


func _road_time() -> float:
	return _road_seconds


func _attach_traffic(tile: Dictionary, scene: Node3D) -> void:
	if not (tile.get("metadata") is String) or tile.metadata.is_empty():
		return
	var path := _base.path_join(tile.metadata)
	if not FileAccess.file_exists(path):
		return
	# El importador o el juego pueden haber instalado su propio controlador.
	if scene.find_child("MapgenTraffic", true, false) != null:
		return
	for child in scene.get_children():
		if child is Traffic:
			return
	var controller := Traffic.new()
	controller.name = "MapgenTraffic"
	controller.clock_seconds = _road_time
	if tile.get("graph") is String and not tile.graph.is_empty() and FileAccess.file_exists(_base.path_join(tile.graph)):
		controller.metadata_path = path
	# La pieza es dueña del controlador y su simulación. Al descargarla se liberan juntos.
	scene.add_child(controller)


func _drop(tile: Dictionary, level: int) -> void:
	var node: Node = tile["nodes"][level]
	tile["nodes"].erase(level)
	if verbose:
		print("MapgenStreamer: - ", node.name)
	node.queue_free()
	tile_unloaded.emit(tile["id"], level)
