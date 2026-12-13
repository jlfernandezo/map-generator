@tool
extends RefCounted
## Llama al programa `mapgen` (Python) y avisa del avance. No depende del editor: sirve también
## para generar mapas desde un juego o una herramienta propia.
##
##   var gen := preload("res://addons/mapgen/generator.gd").new()
##   var result := gen.run({"lat": -33.4376, "lon": -70.6512, "radius": 200, "output": "/ruta/mapa.glb"})
##   if result.ok: print(result.summary.stats)
##
## Con `"mode": "corridor"` genera una franja a lo largo de una línea (`mapgen corridor`): `path` es el
## trazado (GeoJSON o lista de puntos lat,lon), `corridor_width` el ancho a cada lado, `output` la carpeta
## (sin extensión) y el resumen trae `index`, la ruta de su `corredor.json`.

## El programa que genera: el ejecutable de mapgen (no necesita Python) o el comando de Python donde
## mapgen está instalado. Si el ejecutable está en `addons/mapgen/bin/`, se usa ese.
var python := default_program()
## Recibe (fracción de 0 a 1, mensaje) mientras se genera. Se llama desde el hilo que ejecuta `run`.
var on_progress := Callable()

const FLAGS := {
	"night_lights": "--night-lights",
	"instancing": "--instancing",
	"parked_cars": "--parked-cars",
	"traffic": "--traffic",
	"offline": "--offline",
	"flat": "--flat",
}
const NEGATED := {
	"buildings": "--no-buildings",
	"roads": "--no-roads",
	"water": "--no-water",
	"trees": "--no-trees",
	"furniture": "--no-furniture",
	"barriers": "--no-barriers",
	"photos": "--no-photos",
	"landmarks": "--no-landmarks",
	"collision": "--no-collision",
	"graph": "--no-graph",
	"places": "--no-places",
}
const VALUES := {
	"ground": "--ground",
	"visual": "--visual",
	"light_temperature": "--light-temperature",
	"light_intensity": "--light-intensity",
	"max_lights": "--max-lights",
	"cache_dir": "--cache-dir",
	"rules": "--rules",
	"models": "--models",
	"textures": "--textures",
}


static func default_program() -> String:
	var windows := OS.get_name() == "Windows"
	var bundled := "res://addons/mapgen/bin/" + ("mapgen.exe" if windows else "mapgen")
	if FileAccess.file_exists(bundled):
		return ProjectSettings.globalize_path(bundled)
	return "python" if windows else "python3"


## ¿`program` es el ejecutable de mapgen (y no un intérprete de Python)?
static func is_executable(program: String) -> bool:
	return program.get_file().get_basename().to_lower().begins_with("mapgen")


## Los argumentos para un diccionario de opciones: `mapgen generate …` o `python -m mapgen generate …`
## (o `mapgen corridor …` si `mode` es "corridor").
func build_args(options: Dictionary) -> PackedStringArray:
	var args := PackedStringArray([] if is_executable(python) else ["-m", "mapgen"])
	var corridor := is_corridor(options)
	if corridor:
		args.append_array(PackedStringArray(["corridor", "--path", str(options["path"]), "--output", str(options["output"]),
			"--corridor-width", str(options.get("corridor_width", 200)), "--chunk-along", str(options.get("chunk_along", 400))]))
		if str(options.get("origin", "")) != "":
			args.append_array(PackedStringArray(["--origin", str(options["origin"])]))
		if str(options.get("skip", "")) != "":
			args.append_array(PackedStringArray(["--skip", str(options["skip"])]))
	else:
		args.append_array(PackedStringArray(["generate", "--radius", str(options.get("radius", 250)), "--output", str(options["output"])]))
	for key in FLAGS:
		if options.get(key, false):
			args.append(FLAGS[key])
	for key in NEGATED:
		if not options.get(key, true):
			args.append(NEGATED[key])
	for key in VALUES:
		if options.has(key) and str(options[key]) != "":
			args.append(VALUES[key])
			args.append(str(options[key]))
	if not corridor:
		# Tras "--" van las coordenadas: así una latitud negativa no se confunde con una opción.
		args.append_array(PackedStringArray(["--", str(options["lat"]), str(options["lon"])]))
	return args


static func is_corridor(options: Dictionary) -> bool:
	return str(options.get("mode", "point")) == "corridor"


## Qué le falta al diccionario de opciones, o "" si está bien.
func problem(options: Dictionary) -> String:
	if is_corridor(options):
		var path := str(options.get("path", ""))
		if path == "":
			return "Falta el archivo con el trazado del corredor"
		if not FileAccess.file_exists(path):
			return "No se encuentra el trazado: " + path
		var width := float(options.get("corridor_width", 200))
		if width < 20.0 or width > 2000.0:
			return "El ancho del corredor debe estar entre 20 y 2000 metros"
		if str(options.get("output", "")) == "":
			return "Falta dónde guardar el corredor"
		return ""
	if not options.has("lat") or not options.has("lon"):
		return "Faltan las coordenadas"
	if absf(float(options["lat"])) > 85.0 or absf(float(options["lon"])) > 180.0:
		return "Coordenadas fuera de rango"
	var radius := float(options.get("radius", 250))
	if radius < 20.0 or radius > 5000.0:
		return "El radio debe estar entre 20 y 5000 metros"
	if str(options.get("output", "")) == "":
		return "Falta dónde guardar el modelo"
	return ""


## Genera el mapa y espera a que termine. Devuelve {ok, summary (el .json de mapgen), error, log}.
## Tarda desde segundos hasta minutos: llámalo desde un hilo si no quieres congelar la ventana.
func run(options: Dictionary) -> Dictionary:
	var wrong := problem(options)
	if wrong != "":
		return {"ok": false, "error": wrong, "log": ""}
	var pipe := OS.execute_with_pipe(python, build_args(options))
	if pipe.is_empty():
		return {"ok": false, "error": "No se pudo ejecutar «%s». Indica la ruta del ejecutable de mapgen o del Python donde está instalado." % python, "log": ""}
	var stderr: FileAccess = pipe["stderr"]
	var stdio: FileAccess = pipe["stdio"]
	var log := PackedStringArray()
	# El avance llega por la salida de errores, una línea por paso: "[ 38%] Pintando el suelo".
	while stderr.is_open() and stderr.get_error() == OK:
		var line := stderr.get_line()
		if line == "" and stderr.get_error() != OK:
			break
		if line == "":
			continue
		log.append(line)
		if line.begins_with("[") and on_progress.is_valid():
			var close := line.find("%]")
			if close > 0:
				on_progress.call(float(line.substr(1, close - 1)) / 100.0, line.substr(close + 2).strip_edges())
	var out := ""
	while stdio.is_open() and stdio.get_error() == OK:
		var chunk := stdio.get_line()
		if chunk == "" and stdio.get_error() != OK:
			break
		out += chunk + "\n"
	var pid: int = pipe["pid"]
	while OS.is_process_running(pid):
		OS.delay_msec(50)
	var code := OS.get_process_exit_code(pid)
	var text := "\n".join(log)
	if code != 0:
		var error := "mapgen terminó con un error"
		if log.is_empty():
			error = "No se pudo ejecutar «%s». Indica la ruta del ejecutable de mapgen o del Python donde está instalado." % python
		for line in log:
			if line.begins_with("Error:"):
				error = line.trim_prefix("Error:").strip_edges()
			elif line.contains("No module named"):
				error = "Python no encuentra mapgen. Instálalo con: pip install mapgen"
		return {"ok": false, "error": error, "log": text}
	var summary = JSON.parse_string(out)
	if typeof(summary) != TYPE_DICTIONARY:
		return {"ok": false, "error": "mapgen no devolvió un resumen", "log": text}
	return {"ok": true, "summary": summary, "error": "", "log": text}
