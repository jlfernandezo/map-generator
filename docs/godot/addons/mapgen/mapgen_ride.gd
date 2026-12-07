## Cámara que viaja como desde la ventana del tren por un recorrido de `mapgen recorrido`.
##
## Uso: genera el recorrido con `mapgen recorrido <carpeta_del_corredor>` (escribe `recorrido.json`
## dentro de la carpeta), agrega un Camera3D a la escena del corredor, ponle este script e indica el
## archivo en `ride`. Junto a un `mapgen_streamer.gd` con el `corredor.json` de la misma carpeta, los
## tramos se cargan solos a medida que avanza el tren.
##
## Los puntos ya vienen en el sistema del corredor: el nodo padre debe quedar sin mover ni girar.
extends Camera3D

## Llegó al final del recorrido (si `loop` está apagado).
signal finished

## El `recorrido.json`.
@export_file("*.json") var ride := ""
## Velocidad en km/h.
@export var speed_kmh := 50.0
## Al llegar al final, volver a empezar.
@export var loop := true
## Avanza solo al correr el juego.
@export var playing := true
## Metros desde el inicio.
@export var distance := 0.0

var _points := PackedVector3Array()
var _along := PackedFloat32Array()
var _eye := 2.2
var _look := 60.0


func _ready() -> void:
	if ride != "":
		open(ride)


## Lee un recorrido. Devuelve false si el archivo no sirve.
func open(path: String) -> bool:
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	if typeof(data) != TYPE_DICTIONARY or data.get("points", []).size() < 2:
		push_warning("mapgen_ride: no se pudo leer " + path)
		return false
	_points.clear()
	_along.clear()
	var total := 0.0
	for p in data["points"]:
		var v := Vector3(p[0], p[1], p[2])
		if _points.size() > 0:
			total += Vector2(v.x, v.z).distance_to(Vector2(_points[-1].x, _points[-1].z))
		_points.append(v)
		_along.append(total)
	_eye = float(data.get("eye_height", 2.2))
	_look = float(data.get("look_ahead", 60.0))
	distance = clampf(distance, 0.0, length())
	_place()
	return true


## Largo del recorrido en metros.
func length() -> float:
	return _along[-1] if _along.size() > 0 else 0.0


func _process(delta: float) -> void:
	if not playing or _points.size() < 2:
		return
	distance += speed_kmh / 3.6 * delta
	var end := maxf(length() - _look, 0.0)
	if distance > end:
		if loop:
			distance = 0.0
		else:
			distance = end
			playing = false
			finished.emit()
	_place()


func _at(s: float) -> Vector3:
	s = clampf(s, 0.0, length())
	var lo := 0
	var hi := _along.size() - 1
	while hi - lo > 1:  # búsqueda binaria del tramo que contiene s
		var mid := (lo + hi) / 2
		if _along[mid] <= s:
			lo = mid
		else:
			hi = mid
	var span := _along[hi] - _along[lo]
	return _points[lo].lerp(_points[hi], 0.0 if span <= 0.0 else (s - _along[lo]) / span)


func _place() -> void:
	if _points.size() < 2:
		return
	var eye := _at(distance) + Vector3(0, _eye, 0)
	var aim := _at(distance + _look) + Vector3(0, _eye - 1.0, 0)
	if eye.distance_to(aim) > 0.1:
		look_at_from_position(eye, aim, Vector3.UP)
