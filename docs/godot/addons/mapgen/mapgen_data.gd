## Datos de juego de un mapa generado con mapgen: grafo de calles, lugares y direcciones.
##
## Lee el `.json` que queda junto al modelo (y el `_grafo.json` al que apunta) y responde lo que
## suele necesitar un juego: el nodo más cercano, la ruta más corta entre dos puntos y los lugares
## de una categoría. Las posiciones son las del modelo: X este, Y arriba, -Z norte, en metros.
##
## Uso:
##     const MapgenData := preload("res://addons/mapgen/mapgen_data.gd")
##     var data := MapgenData.new()
##     if data.load_file("res://maps/santiago.json"):
##         var route := data.find_path(car.global_position, goal, "car")
##         if route["found"]:
##             print(route["length"], " m por ", route["points"].size(), " puntos")
##         for poi in data.pois("food"):
##             print(poi["name"], " en ", data.poi_position(poi))
##
## Modos de `find_path` y `nearest_node`: "car" (respeta el sentido único), "bicycle" (lo respeta
## salvo donde se permite ir a contramano), "foot" (camina en ambos sentidos) y "" (cualquier tramo).
##
## Si el mapa está dentro de un Node3D movido o girado, convierte antes las posiciones a su espacio
## local con `mapa.to_local(...)`.
extends RefCounted

const MODES := ["car", "bicycle", "foot", ""]

## El `.json` completo del mapa (origen, luces, semáforos, lugares…).
var meta: Dictionary = {}
## El grafo tal como viene en el archivo: `nodes`, `edges`, `stats`, `driving_side`…
var graph: Dictionary = {}
var nodes: Array = []
var edges: Array = []
## Posición de cada nodo; el índice es el id del nodo.
var node_positions := PackedVector3Array()
## Mensaje del último error de carga.
var error := ""
## Si las rutas pueden pasar por túneles y por pasillos interiores, que el modelo no dibuja.
## Cámbialos con `set_hidden_ways()`.
var use_tunnels := true
var use_indoor := true

var _links := {}  # modo -> Array por nodo de PackedInt32Array [tramo, otro nodo, al revés (0/1), ...]
var _usable := {}  # modo -> PackedByteArray por nodo: 1 = de él se puede salir, 2 = a él se puede llegar
var _edge_points: Array = []  # PackedVector3Array por tramo, armado cuando se pide


## Carga el `.json` del mapa. Devuelve `false` (y deja el motivo en `error`) si no se puede leer.
func load_file(path: String) -> bool:
	var parsed = _read_json(path)
	if not (parsed is Dictionary):
		error = "No se pudo leer %s" % path
		return false
	meta = parsed
	graph = {}
	var info = meta.get("graph", {})
	if info is Dictionary and info.has("nodes") and info["nodes"] is Array:
		graph = info  # grafo dentro del mismo archivo
	elif info is Dictionary and info.has("file"):
		var graph_path := path.get_base_dir().path_join(String(info["file"]))
		var loaded = _read_json(graph_path)
		if loaded is Dictionary:
			graph = loaded
		else:
			error = "No se pudo leer el grafo %s" % graph_path
	_index()
	return true


## Carga solo un grafo (`*_grafo.json`), sin el resto de los datos.
func load_graph_file(path: String) -> bool:
	var parsed = _read_json(path)
	if not (parsed is Dictionary) or not parsed.has("nodes"):
		error = "No se pudo leer %s" % path
		return false
	graph = parsed
	_index()
	return true


func has_graph() -> bool:
	return not nodes.is_empty()


## "right" o "left": el lado por el que se conduce en el mapa.
func driving_side() -> String:
	return String(graph.get("driving_side", meta.get("driving_side", "right")))


func node_position(node: int) -> Vector3:
	return node_positions[node]


## Puntos de un tramo, del nodo `from` al nodo `to`.
func edge_points(edge: int) -> PackedVector3Array:
	if _edge_points[edge] == null:
		var out := PackedVector3Array()
		for p in edges[edge]["points"]:
			out.append(Vector3(p[0], p[1], p[2]))
		_edge_points[edge] = out
	return _edge_points[edge]


## ¿Puede este tramo usarse en el modo dado? `reversed`: recorrerlo de `to` a `from`.
func edge_allows(edge: int, mode: String, reversed := false) -> bool:
	var e: Dictionary = edges[edge]
	if not use_tunnels and bool(e.get("tunnel", false)):
		return false
	if not use_indoor and bool(e.get("indoor", false)):
		return false
	if mode == "":
		return true
	if mode == "bus" and e.get("highway") == "busway":
		return not reversed or not bool(e.get("oneway", false))
	if mode == "bus":
		mode = "car"
	if not bool(e.get(mode, false)):
		return false
	if not reversed or mode == "foot":
		return true
	if mode == "bicycle":
		return not bool(e.get("oneway_bicycle", e.get("oneway", false)))
	return not bool(e.get("oneway", false))


## Decide si las rutas usan túneles y pasillos interiores (por omisión, sí). El modelo no los dibuja:
## quien los recorra pasa por debajo del terreno o por dentro de un edificio.
func set_hidden_ways(tunnels: bool, indoor: bool) -> void:
	use_tunnels = tunnels
	use_indoor = indoor
	_links = {}
	_usable = {}


## Tramos que salen de un nodo en el modo dado: [{edge, to, reversed}].
func edges_from(node: int, mode := "car") -> Array:
	var out: Array = []
	var links: PackedInt32Array = _links_for(mode)[node]
	for i in range(0, links.size(), 3):
		out.append({"edge": links[i], "to": links[i + 1], "reversed": links[i + 2] == 1})
	return out


## El nodo más cercano a una posición; con `mode`, solo entre los nodos que ese modo puede usar. -1 si no hay.
func nearest_node(position: Vector3, mode := "") -> int:
	_links_for(mode)
	var usable: PackedByteArray = _usable[mode]
	var best := -1
	var best_d := INF
	for i in node_positions.size():
		if usable[i] == 0:
			continue
		var d := position.distance_squared_to(node_positions[i])
		if d < best_d:
			best_d = d
			best = i
	return best


## Nodos del borde del mapa: por ahí entra y sale el tráfico. Con `mode`, solo los que ese modo puede usar.
func boundary_nodes(mode := "") -> PackedInt32Array:
	return _boundary(mode, 3)


## Nodos del borde por los que se puede entrar al mapa (tienen un tramo de salida hacia adentro).
func entry_nodes(mode := "car") -> PackedInt32Array:
	return _boundary(mode, 1)


## Nodos del borde por los que se puede salir del mapa (les llega un tramo).
func exit_nodes(mode := "car") -> PackedInt32Array:
	return _boundary(mode, 2)


## Fase del semáforo (0 o 1) que ve quien llega al nodo `node` por el tramo `edge`; -1 si ahí no hay semáforo.
## El cruce es `nodes[node]["signal"]`: el mismo número de `TrafficLight_j<cruce>_p<fase>` en el modelo.
func signal_phase(edge: int, node: int) -> int:
	var e: Dictionary = edges[edge]
	if not e.has("signal_phase"):
		return -1
	return int(e["signal_phase"][0 if int(e["from"]) == node else 1])


## Ruta más corta entre dos posiciones: se toma el nodo más cercano a cada una.
## Devuelve {found, length, seconds, nodes, edges, points}. `by_time` busca la más rápida según la velocidad máxima.
func find_path(from: Vector3, to: Vector3, mode := "car", by_time := false) -> Dictionary:
	return find_path_nodes(nearest_node(from, mode), nearest_node(to, mode), mode, by_time)


## Ruta más corta entre dos nodos (A*).
func find_path_nodes(start: int, goal: int, mode := "car", by_time := false) -> Dictionary:
	var result := {"found": false, "length": 0.0, "seconds": 0.0, "nodes": PackedInt32Array(), "edges": PackedInt32Array(), "points": PackedVector3Array()}
	if start < 0 or goal < 0 or start >= nodes.size() or goal >= nodes.size():
		return result
	var links: Array = _links_for(mode)
	var top_speed := 1.0
	if by_time:
		top_speed = maxf(1.0, _top_speed(mode))
	var count := nodes.size()
	var cost := PackedFloat32Array()
	cost.resize(count)
	cost.fill(INF)
	var came_node := PackedInt32Array()
	came_node.resize(count)
	came_node.fill(-1)
	var came_edge := PackedInt32Array()
	came_edge.resize(count)
	came_edge.fill(-1)
	var closed := PackedByteArray()
	closed.resize(count)
	var goal_pos := node_positions[goal]
	var heap_f := PackedFloat32Array()
	var heap_n := PackedInt32Array()
	cost[start] = 0.0
	_heap_push(heap_f, heap_n, node_positions[start].distance_to(goal_pos) / top_speed, start)
	while not heap_n.is_empty():
		var current := _heap_pop(heap_f, heap_n)
		if closed[current] == 1:
			continue
		closed[current] = 1
		if current == goal:
			break
		var out: PackedInt32Array = links[current]
		for i in range(0, out.size(), 3):
			var next := out[i + 1]
			if closed[next] == 1:
				continue
			var step := _edge_cost(out[i], mode, by_time)
			var total := cost[current] + step
			if total < cost[next]:
				cost[next] = total
				came_node[next] = current
				came_edge[next] = out[i]
				_heap_push(heap_f, heap_n, total + node_positions[next].distance_to(goal_pos) / top_speed, next)
	if start != goal and came_node[goal] < 0:
		return result
	var path_nodes := PackedInt32Array([goal])
	var path_edges := PackedInt32Array()
	var at := goal
	while at != start:
		path_edges.append(came_edge[at])
		at = came_node[at]
		path_nodes.append(at)
	path_nodes.reverse()
	path_edges.reverse()
	var points := PackedVector3Array([node_positions[start]])
	var length := 0.0
	var seconds := 0.0
	for i in path_edges.size():
		var e: Dictionary = edges[path_edges[i]]
		var pts := edge_points(path_edges[i]).duplicate()
		if int(e["from"]) != path_nodes[i]:
			pts.reverse()
		for k in range(1, pts.size()):
			points.append(pts[k])
		length += float(e["length"])
		seconds += float(e["length"]) / (_speed(e, mode) / 3.6)
	result["found"] = true
	result["length"] = length
	result["seconds"] = seconds
	result["nodes"] = path_nodes
	result["edges"] = path_edges
	result["points"] = points
	return result


## Lugares de una categoría ("food", "shop", "transport"…) o de un tipo de OSM ("restaurant", "bus_stop"…).
## Sin argumento, todos.
func pois(category := "") -> Array:
	var all: Array = meta.get("pois", [])
	if category == "":
		return all
	var out: Array = []
	for poi in all:
		if poi.get("category", "") == category or poi.get("type", "") == category:
			out.append(poi)
	return out


## Cuántos lugares hay por categoría.
func poi_categories() -> Dictionary:
	var out := {}
	for poi in meta.get("pois", []):
		var key := String(poi.get("category", ""))
		out[key] = int(out.get(key, 0)) + 1
	return out


func poi_position(poi: Dictionary) -> Vector3:
	var p: Array = poi.get("position", [0, 0, 0])
	return Vector3(p[0], p[1], p[2])


## El lugar más cercano a una posición, opcionalmente de una categoría o tipo. Diccionario vacío si no hay.
func nearest_poi(position: Vector3, category := "") -> Dictionary:
	var best := {}
	var best_d := INF
	for poi in pois(category):
		var d := position.distance_squared_to(poi_position(poi))
		if d < best_d:
			best_d = d
			best = poi
	return best


## Ficha de un edificio por su id (el campo `building` de un lugar). Diccionario vacío si no tiene ficha.
func building(id: int) -> Dictionary:
	for row in meta.get("buildings", []):
		if int(row.get("id", 0)) == id:
			return row
	return {}


## Lugares que están dentro de un edificio.
func pois_in_building(id: int) -> Array:
	var out: Array = []
	for poi in meta.get("pois", []):
		if int(poi.get("building", 0)) == id and id != 0:
			out.append(poi)
	return out


## Nombres de las calles del mapa.
func street_names() -> PackedStringArray:
	var out := PackedStringArray()
	for row in meta.get("streets", []):
		out.append(String(row.get("name", "")))
	return out


## Nombre de la calle del tramo más cercano a una posición (vacío si no tiene).
func street_at(position: Vector3, mode := "") -> String:
	var node := nearest_node(position, mode)
	if node < 0:
		return ""
	var links: PackedInt32Array = _links_for(mode)[node]
	for i in range(0, links.size(), 3):
		var name := String(edges[links[i]].get("name", ""))
		if name != "":
			return name
	return ""


# ---- interno


func _read_json(path: String):
	if not FileAccess.file_exists(path):
		return null
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return null
	return JSON.parse_string(file.get_as_text())


func _index() -> void:
	nodes = graph.get("nodes", [])
	edges = graph.get("edges", [])
	node_positions = PackedVector3Array()
	node_positions.resize(nodes.size())
	for i in nodes.size():
		var p: Array = nodes[i]["position"]
		node_positions[i] = Vector3(p[0], p[1], p[2])
	_edge_points = []
	_edge_points.resize(edges.size())
	_links = {}
	_usable = {}


func _boundary(mode: String, mask: int) -> PackedInt32Array:
	_links_for(mode)
	var usable: PackedByteArray = _usable[mode]
	var out := PackedInt32Array()
	for i in nodes.size():
		if bool(nodes[i].get("boundary", false)) and (usable[i] & mask) != 0:
			out.append(i)
	return out


func _links_for(mode: String) -> Array:
	if _links.has(mode):
		return _links[mode]
	var links: Array = []
	links.resize(nodes.size())
	var usable := PackedByteArray()
	usable.resize(nodes.size())
	for i in nodes.size():
		links[i] = PackedInt32Array()
	for index in edges.size():
		var e: Dictionary = edges[index]
		var a := int(e["from"])
		var b := int(e["to"])
		if edge_allows(index, mode, false):
			links[a].append_array(PackedInt32Array([index, b, 0]))
			usable[a] |= 1
			usable[b] |= 2
		if a != b and edge_allows(index, mode, true):
			links[b].append_array(PackedInt32Array([index, a, 1]))
			usable[b] |= 1
			usable[a] |= 2
	_links[mode] = links
	_usable[mode] = usable
	return links


func _speed(e: Dictionary, mode: String) -> float:
	# km/h con que se estima el tiempo: el límite de la vía para autos, y un paso normal para el resto.
	if mode == "foot":
		return 5.0
	if mode == "bicycle":
		return 16.0
	var limit := float(e.get("maxspeed", 0))
	return limit if limit > 0.0 else 10.0


func _top_speed(mode: String) -> float:
	var top := 0.0
	for e in edges:
		top = maxf(top, _speed(e, mode))
	return top / 3.6


func _edge_cost(edge: int, mode: String, by_time: bool) -> float:
	var e: Dictionary = edges[edge]
	if by_time:
		return float(e["length"]) / (_speed(e, mode) / 3.6)
	return float(e["length"])


func _heap_push(keys: PackedFloat32Array, values: PackedInt32Array, key: float, value: int) -> void:
	keys.append(key)
	values.append(value)
	var i := keys.size() - 1
	while i > 0:
		var up := (i - 1) >> 1
		if keys[up] <= keys[i]:
			break
		var k := keys[up]
		keys[up] = keys[i]
		keys[i] = k
		var v := values[up]
		values[up] = values[i]
		values[i] = v
		i = up


func _heap_pop(keys: PackedFloat32Array, values: PackedInt32Array) -> int:
	var top := values[0]
	var last := keys.size() - 1
	keys[0] = keys[last]
	values[0] = values[last]
	keys.resize(last)
	values.resize(last)
	var i := 0
	while true:
		var left := 2 * i + 1
		var right := left + 1
		var smallest := i
		if left < last and keys[left] < keys[smallest]:
			smallest = left
		if right < last and keys[right] < keys[smallest]:
			smallest = right
		if smallest == i:
			break
		var k := keys[smallest]
		keys[smallest] = keys[i]
		keys[i] = k
		var v := values[smallest]
		values[smallest] = values[i]
		values[i] = v
		i = smallest
	return top
