@tool
extends VBoxContainer
## Panel del editor: coordenadas y radio, botón de generar y botón de añadir a la escena.

const Generator := preload("res://addons/mapgen/generator.gd")
const SETTING_PYTHON := "mapgen/python"
const GROUNDS := ["tiled", "catalog", "satellite"]

var _lat: LineEdit
var _lon: LineEdit
var _radius: SpinBox
var _name: LineEdit
var _folder: LineEdit
var _python: LineEdit
var _ground: OptionButton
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
	_lat = _line("Latitud", "-33.4376")
	_lon = _line("Longitud", "-70.6512")
	_lat.tooltip_text = "También puedes pegar aquí «latitud, longitud» copiado de un mapa."
	_lat.text_changed.connect(_split_pasted)
	_radius = _spin("Radio (m)", 20, 5000, 250, 10)
	_name = _line("Nombre", "mapa")
	_folder = _line("Carpeta", "res://maps")
	_ground = OptionButton.new()
	for item in ["Materiales (liviano)", "Catálogo por baldosa", "Imagen satelital"]:
		_ground.add_item(item)
	_row("Suelo", _ground)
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


func _row(title: String, control: Control) -> void:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = title
	label.custom_minimum_size.x = 130
	row.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	add_child(row)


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
	return {
		"lat": _lat.text.strip_edges().to_float(),
		"lon": _lon.text.strip_edges().to_float(),
		"radius": _radius.value,
		"output": ProjectSettings.globalize_path(folder + "/" + file + ".glb"),
		"resource": folder + "/" + file + ".glb",
		"ground": GROUNDS[_ground.selected],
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
	if not _lat.text.strip_edges().is_valid_float() or not _lon.text.strip_edges().is_valid_float():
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
	DirAccess.make_dir_recursive_absolute(str(opts["output"]).get_base_dir())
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
	if map.find_child("TrafficLights", true, false) != null:
		_helper(map, root, "MapgenTraffic", Node.new(), "res://addons/mapgen/mapgen_traffic.gd")
	_status.text = "Mapa añadido a la escena."


func _helper(map: Node, root: Node, title: String, node: Node, script: String) -> void:
	node.name = title
	node.set_script(load(script))
	map.add_child(node, true)
	node.owner = root
