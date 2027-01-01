@tool
extends VBoxContainer
## Panel del editor: un punto y un radio, o un corredor a lo largo de una línea (el trazado de un tren, un
## metro o una carretera); botón de generar y botón de añadir a la escena.

const Generator := preload("res://addons/mapgen/generator.gd")
const SETTING_PYTHON := "mapgen/python"
const GROUNDS := ["tiled", "catalog", "satellite"]
const MODES := ["point", "corridor"]

var _mode: OptionButton
var _path: LineEdit
var _width: SpinBox
var _point_rows: Array = []
var _corridor_rows: Array = []
var _dialog: FileDialog
var _lat: LineEdit
var _lon: LineEdit
var _radius: SpinBox
var _name: LineEdit
var _folder: LineEdit
var _python: LineEdit
var _ground: OptionButton
var _visual: OptionButton
var _traffic: CheckBox
var _parked: CheckBox
var _night: CheckBox
var _instancing: CheckBox
var _offline: CheckBox
var _photos: CheckBox
var _kelvin: SpinBox
var _button: Button
var _add: Button
var _bar: ProgressBar
var _status: Label
var _thread: Thread
var _last_glb := ""


func _ready() -> void:
	if get_child_count() > 0:
		return
	_mode = OptionButton.new()
	for item in ["Un punto y un radio", "Un corredor a lo largo de una línea"]:
		_mode.add_item(item)
	_mode.item_selected.connect(_mode_changed)
	_row("Qué generar", _mode)
	_lat = _line("Latitud", "-33.4376")
	_lon = _line("Longitud", "-70.6512")
	_lat.tooltip_text = "También puedes pegar aquí «latitud, longitud» copiado de un mapa."
	_lat.text_changed.connect(_split_pasted)
	_radius = _spin("Radio (m)", 20, 5000, 250, 10)
	_point_rows = [_lat.get_parent(), _lon.get_parent(), _radius.get_parent()]
	_path = _line("Trazado", "")
	_path.tooltip_text = "GeoJSON con la línea (LineString o MultiLineString), o una lista de puntos lat,lon en .json o .csv."
	var browse := Button.new()
	browse.text = "…"
	browse.pressed.connect(_browse)
	_path.get_parent().add_child(browse)
	_width = _spin("Ancho a cada lado (m)", 20, 2000, 200, 10)
	_corridor_rows = [_path.get_parent(), _width.get_parent()]
	_dialog = FileDialog.new()
	_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_dialog.filters = PackedStringArray(["*.geojson, *.json ; Trazado", "*.csv ; Puntos lat,lon"])
	_dialog.file_selected.connect(func(path: String) -> void: _path.text = path)
	add_child(_dialog)
	_mode_changed(0)
	_name = _line("Nombre", "mapa")
	_folder = _line("Carpeta", "res://maps")
	_ground = OptionButton.new()
	for item in ["Materiales (liviano)", "Catálogo por baldosa", "Imagen satelital"]:
		_ground.add_item(item)
	_row("Suelo", _ground)
	_visual = OptionButton.new()
	for item in ["Bajo", "Medio", "Alto", "Ultra"]:
		_visual.add_item(item)
	_visual.select(1)
	_row("Detalle visual", _visual)
	_traffic = _check("Tráfico", false)
	_parked = _check("Autos estacionados", false)
	_night = _check("Luces de noche", false)
	_kelvin = _spin("Color de faroles (K)", 1800, 6500, 3000, 100)
	_instancing = _check("Copias como MultiMesh (archivo más liviano)", true)
	_photos = _check("Colores desde fotos de calle", true)
	_offline = _check("Sin conexión (solo lo ya descargado)", false)
	var settings := EditorInterface.get_editor_settings() if Engine.is_editor_hint() else null
	var saved := str(settings.get_setting(SETTING_PYTHON)) if settings != null and settings.has_setting(SETTING_PYTHON) else ""
	_python = _line("Programa", saved if saved != "" else Generator.new().python)
	_python.tooltip_text = "La ruta del ejecutable de mapgen, o el comando de Python donde mapgen está instalado."
	_button = Button.new()
	_button.text = "Generar mapa"
	_button.pressed.connect(_generate)
	add_child(_button)
	_bar = ProgressBar.new()
	_bar.max_value = 1.0
	_bar.visible = false
	add_child(_bar)
	_status = Label.new()
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.text = "Elige un punto y un radio."
	add_child(_status)
	_add = Button.new()
	_add.text = "Añadir a la escena"
	_add.disabled = true
	_add.pressed.connect(_add_to_scene)
	add_child(_add)


func _exit_tree() -> void:
	if _thread != null and _thread.is_started():
		_thread.wait_to_finish()


func _row(title: String, control: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = title
	label.custom_minimum_size.x = 130
	row.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	add_child(row)
	return row


func _line(title: String, value: String) -> LineEdit:
	var edit := LineEdit.new()
	edit.text = value
	_row(title, edit)
	return edit


func _spin(title: String, low: float, high: float, value: float, step: float) -> SpinBox:
	var spin := SpinBox.new()
	spin.min_value = low
	spin.max_value = high
	spin.step = step
	spin.value = value
	_row(title, spin)
	return spin


func _check(title: String, value: bool) -> CheckBox:
	var box := CheckBox.new()
	box.text = title
	box.button_pressed = value
	add_child(box)
	return box


func _mode_changed(index: int) -> void:
	for row in _point_rows:
		row.visible = index == 0
	for row in _corridor_rows:
		row.visible = index == 1
	if _button != null:
		_button.text = "Generar corredor" if index == 1 else "Generar mapa"


func _browse() -> void:
	_dialog.popup_centered_ratio(0.6)


func _split_pasted(text: String) -> void:
	var parts := text.split(",")
	if parts.size() == 2 and parts[0].strip_edges().is_valid_float() and parts[1].strip_edges().is_valid_float():
		_lat.text = parts[0].strip_edges()
		_lon.text = parts[1].strip_edges()


## Las opciones del panel, tal como las recibe el generador.
func options() -> Dictionary:
	var file := _name.text.strip_edges().validate_filename().replace(" ", "_")
	if file == "":
		file = "mapa"
	var folder := _folder.text.strip_edges().trim_suffix("/")
	if MODES[_mode.selected] == "corridor":
		# Un corredor es una carpeta: un .glb por tramo y el índice corredor.json, que lee mapgen_streamer.gd.
		return _common().merged({
			"mode": "corridor",
			"path": ProjectSettings.globalize_path(_path.text.strip_edges()),
			"corridor_width": _width.value,
			"output": ProjectSettings.globalize_path(folder + "/" + file),
			"resource": folder + "/" + file + "/corredor.json",
		})
	return _common().merged({
		"lat": _lat.text.strip_edges().to_float(),
		"lon": _lon.text.strip_edges().to_float(),
		"radius": _radius.value,
		"output": ProjectSettings.globalize_path(folder + "/" + file + ".glb"),
		"resource": folder + "/" + file + ".glb",
	})


func _common() -> Dictionary:
	return {
		"ground": GROUNDS[_ground.selected],
		"visual": ["low", "medium", "high", "ultra"][_visual.selected],
		"traffic": _traffic.button_pressed,
		"parked_cars": _parked.button_pressed,
		"night_lights": _night.button_pressed,
		"light_temperature": int(_kelvin.value),
		"instancing": _instancing.button_pressed,
		"photos": _photos.button_pressed,
		"offline": _offline.button_pressed,
		# Fuera del proyecto: Godot no tiene que revisar miles de archivos descargados.
		"cache_dir": OS.get_cache_dir().path_join("mapgen"),
	}


func _generate() -> void:
	if _thread != null and _thread.is_started():
		return
	var corridor: bool = MODES[_mode.selected] == "corridor"
	if not corridor and (not _lat.text.strip_edges().is_valid_float() or not _lon.text.strip_edges().is_valid_float()):
		_status.text = "Las coordenadas deben ser números, por ejemplo -33.4376 y -70.6512."
		return
	var opts := options()
	var generator := Generator.new()
	generator.python = _python.text.strip_edges()
	var wrong := generator.problem(opts)
	if wrong != "":
		_status.text = wrong
		return
	if Engine.is_editor_hint():
		EditorInterface.get_editor_settings().set_setting(SETTING_PYTHON, generator.python)
	DirAccess.make_dir_recursive_absolute(str(opts["output"]) if corridor else str(opts["output"]).get_base_dir())
	generator.on_progress = func(fraction: float, message: String) -> void: _progress.call_deferred(fraction, message)
	_button.disabled = true
	_add.disabled = true
	_bar.value = 0.0
	_bar.visible = true
	_status.text = "Empezando…"
	_thread = Thread.new()
	_thread.start(func() -> void: _finished.call_deferred(generator.run(opts), opts))


func _progress(fraction: float, message: String) -> void:
	_bar.value = fraction
	_status.text = message


func _finished(result: Dictionary, opts: Dictionary) -> void:
	_thread.wait_to_finish()
	_thread = null
	_button.disabled = false
	_bar.visible = false
	if not result["ok"]:
		_status.text = "No se pudo generar: " + str(result["error"])
		push_warning("mapgen: " + str(result["error"]) + "\n" + str(result["log"]))
		return
	_last_glb = str(opts["resource"])
	_add.disabled = false
	if Generator.is_corridor(opts):
		_status.text = "Listo: corredor de %d tramos." % int(result["summary"].get("pieces", 0))
		if Engine.is_editor_hint():
			EditorInterface.get_resource_filesystem().scan()
		return
	var stats: Dictionary = result["summary"].get("stats", {})
	var notes: Array = result["summary"].get("notes", [])
	_status.text = "Listo: %d edificios, %d calles, %d árboles, %.1f MB." % [stats.get("buildings", 0), stats.get("roads", 0), stats.get("trees", 0), stats.get("file_mb", 0.0)]
	if not notes.is_empty():
		_status.text += "\n" + "\n".join(PackedStringArray(notes))
	_last_glb = str(opts["resource"])
	_add.disabled = false
	if Engine.is_editor_hint():
		EditorInterface.get_resource_filesystem().scan()


## Pone el mapa en la escena abierta, con los nodos de noche y de semáforos ya conectados.
func _add_to_scene() -> void:
	var root := EditorInterface.get_edited_scene_root()
	if root == null:
		_status.text = "Abre o crea una escena 3D primero."
		return
	if _last_glb.ends_with(".json"):
		# Un corredor se pone como un cargador por partes: cada tramo aparece en su lugar al acercarse la cámara.
		var streamer := Node3D.new()
		streamer.name = _last_glb.get_base_dir().get_file().to_pascal_case()
		streamer.set_script(load("res://addons/mapgen/mapgen_streamer.gd"))
		streamer.set("manifest", _last_glb)
		root.add_child(streamer, true)
		streamer.owner = root
		_status.text = "Corredor añadido: indica en «target» al jugador o la cámara."
		return
	if not ResourceLoader.exists(_last_glb):
		_status.text = "Godot todavía está importando el mapa; prueba de nuevo en unos segundos."
		return
	var packed: PackedScene = load(_last_glb)
	var map: Node3D = packed.instantiate()
	map.name = _last_glb.get_file().get_basename().to_pascal_case()
	root.add_child(map, true)
	map.owner = root
	# Los ayudantes van como hijos del mapa: sin `map` asignado, cada script usa a su padre.
	if not map.find_children("*", "Light3D", true, false).is_empty():
		_helper(map, root, "MapgenNight", Node3D.new(), "res://addons/mapgen/mapgen_night.gd")
	var cars := map.find_child("Traffic_*", true, false) != null or map.find_child("Pedestrians_*", true, false) != null
	if cars or map.find_child("TrafficLights", true, false) != null:
		_helper(map, root, "MapgenTraffic", Node.new(), "res://addons/mapgen/mapgen_traffic.gd")
		if cars:
			map.get_node("MapgenTraffic").set("metadata_path", _last_glb.get_basename() + ".json")
	_status.text = "Mapa añadido a la escena."


func _helper(map: Node, root: Node, title: String, node: Node, script: String) -> void:
	node.name = title
	node.set_script(load(script))
	map.add_child(node, true)
	node.owner = root
