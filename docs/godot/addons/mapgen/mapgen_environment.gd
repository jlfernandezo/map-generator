## Ambiente recomendado para un mapa de mapgen: sol con sombras, cielo, luz ambiente,
## oclusión, niebla de distancia y resplandor.
##
## Uso: agrega un Node3D a tu escena y ponle este script. No hace falta nada más: crea su propio
## sol (DirectionalLight3D) y su propio WorldEnvironment. Cambia `hour` desde el inspector o desde
## código (`$Ambiente.hour = 18.5`) y el sol, el cielo y la niebla lo siguen.
##
## Un .glb no puede llevar nada de esto: solo geometría, materiales y luces puntuales. Por eso el
## mapa recién importado se ve plano. Con este nodo se ve como en las capturas del LÉEME.
##
## Si tu escena ya tiene un WorldEnvironment o un sol, bórralos o no uses este script: Godot
## solo usa un ambiente a la vez. Con `mapgen_night.gd`, apaga su `night_environment` y deja que
## este script oscurezca el cielo cuando `hour` es de noche.
##
## Cielo y bruma del lugar: si el mapa trae su nodo `MapgenAtmosphere` (o se indica su `.json` en
## `atmosphere_json`), las nubes (cobertura y tipo), la bruma de distancia (alcance y color), la latitud y
## la época del año salen de ahí, calculadas por mapgen según el clima, la ciudad, el valle y el mar
## (ver `mapgen/atmosphere.py`). La niebla tinta la lejanía (cerros, cordillera) sin borrarla del todo.
## `map_atmosphere = false` vuelve a los valores de este nodo; `clouds = false` deja el cielo liso.
##
## Perspectiva aérea: si el mapa trae `aerial` (ver `mapgen/aerial.py`), la niebla toma de ahí cuánto color saca
## del cielo, cuánto dispersa el sol y una niebla baja que llena los bajos; y un velo de pantalla destiñe lo
## lejano (`far_desaturation`): la cordillera se ve más pálida y azul que la calle de enfrente.
##
## La oclusión ambiental (SSAO) solo existe en el renderizador Forward+; en Mobile y
## Compatibility se ignora sin dar error. Las sombras, el cielo, la niebla y el resplandor
## funcionan en los tres.
@tool
extends Node3D

## Hora solar, de 0 a 24. A las 12 el sol está en lo más alto.
@export_range(0.0, 24.0, 0.05) var hour := 10.5:
	set(value):
		hour = value
		_apply()
## Latitud del mapa en grados (negativa en el hemisferio sur). Decide por dónde pasa el sol.
@export_range(-90.0, 90.0, 0.1) var latitude := -33.0:
	set(value):
		latitude = value
		_apply()
## Época del año: -23.4 es diciembre, 0 los equinoccios y 23.4 junio.
@export_range(-23.4, 23.4, 0.1) var declination := 0.0:
	set(value):
		declination = value
		_apply()
## Energía del sol al mediodía.
@export var sun_energy := 1.0:
	set(value):
		sun_energy = value
		_apply()
## Hasta dónde llegan las sombras del sol, en metros. Más lejos, sombras más borrosas de cerca.
@export var shadow_distance := 350.0:
	set(value):
		shadow_distance = value
		_apply()
## Distancia a la que la niebla ya tapa casi todo, en metros. 0 la apaga.
@export var visibility := 6000.0:
	set(value):
		visibility = value
		_apply()
## Usar el cielo y la bruma que mapgen calculó para el mapa (nodo `MapgenAtmosphere` o `atmosphere_json`).
## Con datos del mapa, mandan sobre `latitude`, `declination`, `visibility` y `cloud_coverage`.
@export var map_atmosphere := true:
	set(value):
		map_atmosphere = value
		_apply()
## `.json` de mapgen del que leer el cielo (opcional: si falta, se busca el nodo en la escena).
@export_file("*.json") var atmosphere_json := "":
	set(value):
		atmosphere_json = value
		reload_atmosphere()
## Nubes en el cielo. Apagado, el cielo es un degradado liso.
@export var clouds := true:
	set(value):
		clouds = value
		_sky = null
		_apply()
## Fracción del cielo con nubes cuando el mapa no trae la suya (0 a 1).
@export_range(0.0, 1.0, 0.01) var cloud_coverage := 0.3:
	set(value):
		cloud_coverage = value
		_apply()
## Oclusión ambiental en pantalla (SSAO, solo Forward+): el detalle fino de rincones y encuentros. La
## oclusión grande ya viene horneada en el mapa (ver `ambient_occlusion` en las reglas de mapgen).
@export var ambient_occlusion := true:
	set(value):
		ambient_occlusion = value
		_apply()
## Lo lejano pierde color con la distancia (cuánto y desde dónde lo dice el mapa, `aerial`). Lee la
## profundidad de la pantalla: en Compatibility puede no estar disponible y entonces no se nota.
@export var far_desaturation := true:
	set(value):
		far_desaturation = value
		_apply()
## Resplandor de lo que brilla: ventanas, faroles, semáforos y el cielo cerca del sol.
@export var glow := true:
	set(value):
		glow = value
		_apply()

var _sun: DirectionalLight3D
var _world: WorldEnvironment
var _sky: Material  # ProceduralSkyMaterial sin nubes, ShaderMaterial (SKY_SHADER) con nubes
var _atmo := {}
var _far: MeshInstance3D  # velo de pantalla que destiñe lo lejano (FAR_SHADER)
var _searched := false

const KINDS := {"cumulus": 0, "stratus": 1, "cirrus": 2}
# Cielo con degradado, sol y nubes de ruido (sin texturas): cobertura y tipo vienen del mapa. La bruma
# blanquea el horizonte con el mismo color que la niebla, así la lejanía se funde con el cielo.
const SKY_SHADER := """
shader_type sky;
render_mode use_debanding;
uniform vec3 zenith_color : source_color;
uniform vec3 horizon_color : source_color;
uniform vec3 ground_color : source_color;
uniform vec3 haze_color : source_color;
uniform float haze_amount = 0.4;
uniform float energy = 1.0;
uniform float coverage = 0.3;
uniform int kind = 0;
uniform vec2 wind = vec2(1.0, 0.0);
uniform float cloud_scale = 1.0;
uniform vec2 offset = vec2(0.0);
uniform vec3 cloud_lit : source_color = vec3(1.0);
uniform vec3 cloud_shade : source_color = vec3(0.6, 0.64, 0.7);

float hash(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}
float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.5;
	mat2 r = mat2(vec2(0.8, 0.6), vec2(-0.6, 0.8));
	for (int i = 0; i < 6; i++) {
		v += a * noise(p);
		p = r * p * 2.03 + vec2(17.1, 9.2);
		a *= 0.5;
	}
	return v;
}

void sky() {
	vec3 d = EYEDIR;
	float h = d.y;
	vec3 col = h >= 0.0 ? mix(horizon_color, zenith_color, pow(h, 0.45)) : mix(horizon_color, ground_color, clamp(-h * 6.0, 0.0, 1.0));
	float sun_up = 1.0;
	if (LIGHT0_ENABLED) {
		float c = max(dot(d, LIGHT0_DIRECTION), 0.0);
		sun_up = clamp(LIGHT0_DIRECTION.y * 4.0 + 0.4, 0.0, 1.0);
		float disk = smoothstep(0.99985, 0.99995, c) * step(0.0, h);
		col += LIGHT0_COLOR * LIGHT0_ENERGY * (disk * 10.0 + pow(c, 400.0) * 0.5 + pow(c, 8.0) * 0.15 * (0.3 + haze_amount));
	}
	if (h > 0.0 && coverage > 0.001) {
		vec2 uv = d.xz / (h + 0.06) * 0.55 * cloud_scale + offset;  // un plano de nubes sobre la cabeza
		float n;
		if (kind == 2) {  // cirros: vetas estiradas por el viento
			vec2 w = normalize(wind);
			vec2 q = vec2(dot(uv, w) * 0.6, dot(uv, vec2(-w.y, w.x)) * 1.8);
			n = fbm(q + 1.2 * vec2(fbm(q * 0.4), fbm(q * 0.4 + 5.3)));
		} else if (kind == 1) {  // estratos: una capa pareja, con poco relieve
			n = 0.75 * fbm(uv * 0.3) + 0.25 * fbm(uv * 1.7);
		} else {  // cúmulos: copos con bordes definidos
			n = fbm(uv + 0.9 * vec2(fbm(uv * 0.6 + 3.1), fbm(uv * 0.6 + 7.7)));
		}
		float t = mix(0.70, 0.30, kind == 2 ? coverage * 0.7 : coverage);
		float soft = kind == 0 ? 0.07 : 0.18;
		float dens = smoothstep(t - soft, t + soft, n) * smoothstep(0.0, 0.16, h);
		if (kind == 2) {
			dens *= 0.45;  // velos finos: se ve el azul a través
		}
		float thick = smoothstep(t, t + 0.25, n) * (kind == 2 ? 0.15 : (kind == 1 ? 0.55 : 0.8));
		vec3 lit = cloud_lit;
		if (LIGHT0_ENABLED) {
			float c = max(dot(d, LIGHT0_DIRECTION), 0.0);
			lit = lit * mix(0.35, 1.0, sun_up) + LIGHT0_COLOR * pow(c, 6.0) * 0.4 * (1.0 - thick);
		}
		col = mix(col, mix(lit, cloud_shade, thick), dens);
	}
	col = mix(col, haze_color, exp(-max(h, 0.0) * 10.0) * haze_amount);
	COLOR = col * energy;
}
"""

# Velo de pantalla para lo lejano: un cuadro que cubre la pantalla, lee el color ya dibujado y la profundidad, y
# lo mezcla con su gris (y un poco con el color del aire) según la distancia. El cielo no se toca.
const FAR_SHADER := """
shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, depth_test_disabled, cull_disabled, shadows_disabled, fog_disabled;
uniform sampler2D screen_tex : hint_screen_texture, filter_linear;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform float amount = 0.3;
uniform float distance = 15000.0;
uniform vec3 air_color : source_color = vec3(0.7, 0.78, 0.88);
uniform float tint = 0.15;
uniform bool gl_depth = false;

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

void fragment() {
	float depth = texture(depth_tex, SCREEN_UV).r;
	vec3 ndc = gl_depth ? vec3(SCREEN_UV, depth) * 2.0 - 1.0 : vec3(SCREEN_UV * 2.0 - 1.0, depth);
	vec4 view = INV_PROJECTION_MATRIX * vec4(ndc, 1.0);
	float d = length(view.xyz / view.w);
	bool sky = gl_depth ? depth >= 0.99999 : depth <= 0.00001;
	float k = sky ? 0.0 : amount * (1.0 - exp(-d / distance));
	vec3 col = texture(screen_tex, SCREEN_UV).rgb;
	float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
	ALBEDO = mix(vec3(luma), air_color * max(luma, 0.0) * 1.6, tint);
	ALPHA = k;
}
"""


func _ready() -> void:
	_apply()
	if _atmosphere().is_empty():
		_searched = false
		call_deferred("_apply")  # el mapa puede entrar a la escena después que este nodo


## Vuelve a buscar el cielo del mapa (por ejemplo, después de cargar otro mapa).
func reload_atmosphere() -> void:
	_atmo = {}
	_searched = false
	_apply()


## Datos de cielo y bruma del mapa (vacío si no hay o si `map_atmosphere` está apagado).
func atmosphere() -> Dictionary:
	return _atmosphere()


func _atmosphere() -> Dictionary:
	if not map_atmosphere:
		return {}
	if not _searched and is_inside_tree():
		_searched = true
		_atmo = _find_atmosphere()
	return _atmo


func _find_atmosphere() -> Dictionary:
	if atmosphere_json != "":
		var text := FileAccess.get_file_as_string(atmosphere_json)
		var data = JSON.parse_string(text) if text != "" else null
		if data is Dictionary and data.get("atmosphere") is Dictionary:
			return data["atmosphere"]
	var root: Node = get_tree().root
	if Engine.is_editor_hint() and get_tree().edited_scene_root != null:
		root = get_tree().edited_scene_root
	for node in root.find_children("MapgenAtmosphere*", "", true, false):
		var extras = node.get_meta("extras") if node.has_meta("extras") else null
		if extras is Dictionary and extras.get("mapgen_atmosphere") is Dictionary:
			return extras["mapgen_atmosphere"]
	return {}


func _latitude() -> float:
	return float(_atmosphere().get("latitude", latitude))


func _declination() -> float:
	var atmo := _atmosphere()
	return float(atmo["sun_declination"]) if int(atmo.get("month", 0)) > 0 else declination


## Dirección hacia el sol en el sistema del mapa: +X es el este, +Y arriba y -Z el norte.
func sun_direction() -> Vector3:
	var lat := deg_to_rad(_latitude())
	var dec := deg_to_rad(_declination())
	var angle := deg_to_rad((hour - 12.0) * 15.0)
	var up := sin(lat) * sin(dec) + cos(lat) * cos(dec) * cos(angle)
	var east := -cos(dec) * sin(angle)
	var north := cos(lat) * sin(dec) - sin(lat) * cos(dec) * cos(angle)
	return Vector3(east, up, -north).normalized()


func _build() -> void:
	_sun = DirectionalLight3D.new()
	_sun.name = "MapgenSun"
	_sun.shadow_enabled = true
	_sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	_sun.directional_shadow_blend_splits = true
	_sun.shadow_bias = 0.1
	_sun.shadow_normal_bias = 1.5
	_sun.shadow_blur = 1.2
	add_child(_sun, false, Node.INTERNAL_MODE_BACK)

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = Sky.new()
	env.ambient_light_source = Environment.AMBIENT_SOURCE_BG
	env.ambient_light_sky_contribution = 0.55
	env.ambient_light_color = Color(0.80, 0.80, 0.78)  # lo que rebota del suelo y las fachadas
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.tonemap_white = 6.0
	# mapgen ya trae horneada la oclusión grande (base de los muros, rincones, halos en el suelo, bajo
	# árboles y puentes): aquí la SSAO queda más corta y suave, para el detalle fino y sin oscurecer doble.
	env.ssao_radius = 1.0
	env.ssao_intensity = 1.5
	env.ssao_power = 1.4
	env.glow_intensity = 0.6
	env.glow_bloom = 0.04
	env.glow_hdr_threshold = 1.1
	env.fog_sun_scatter = 0.12
	_world = WorldEnvironment.new()
	_world.name = "MapgenEnvironment"
	_world.environment = env
	add_child(_world, false, Node.INTERNAL_MODE_BACK)


func _apply() -> void:
	if not is_inside_tree():
		return
	if _sun == null:
		_build()
	var to_sun := sun_direction()
	var height := to_sun.y  # 1 en el cenit, 0 en el horizonte, negativo de noche
	var day: float = smoothstep(-0.10, 0.12, height)  # 0 de noche, 1 de día
	var low: float = 1.0 - smoothstep(0.0, 0.45, absf(height))  # 1 con el sol rasante

	# De noche el "sol" hace de luna: sigue alumbrando desde arriba, muy tenue y azulado.
	var from := to_sun if height > -0.02 else Vector3(-to_sun.x, maxf(-to_sun.y, 0.35), -to_sun.z).normalized()
	var side := Vector3.UP if absf(from.y) < 0.99 else Vector3.FORWARD
	_sun.basis = Basis.looking_at(-from, side)
	_sun.light_color = Color(1.0, 0.96, 0.9).lerp(Color(1.0, 0.62, 0.36), low * day).lerp(Color(0.55, 0.65, 1.0), 1.0 - day)
	_sun.light_energy = lerpf(0.04, sun_energy * lerpf(1.0, 0.55, low), day)
	_sun.directional_shadow_max_distance = shadow_distance

	var atmo := _atmosphere()
	var haze: Dictionary = atmo.get("haze", {})
	var cloud: Dictionary = atmo.get("clouds", {})
	var cover := float(cloud.get("coverage", 0.0 if atmo.has("version") else cloud_coverage))
	var dimming := float(cloud.get("sun_dimming", 0.75 * cover * cover))
	_sun.light_energy *= 1.0 - dimming  # las nubes tapan parte del sol...

	var zenith := Color(0.012, 0.016, 0.04).lerp(Color(0.26, 0.42, 0.68), day)
	var horizon := Color(0.03, 0.04, 0.08).lerp(Color(0.62, 0.72, 0.84).lerp(Color(0.95, 0.62, 0.42), low), day)
	var haze_amount := 0.0
	if not haze.is_empty():
		# Aire turbio: el cielo pierde azul y el horizonte toma el color de la bruma (polvo, smog, humedad).
		var tint: Array = haze.get("colour", [0.75, 0.8, 0.86])
		var murk := clampf(1.0 - float(haze.get("visibility_m", 40000.0)) / 120000.0, 0.0, 1.0)
		var haze_colour := Color(tint[0], tint[1], tint[2])
		haze_amount = lerpf(0.25, 0.85, murk)
		horizon = horizon.lerp(haze_colour * lerpf(0.06, 1.0, day), haze_amount * day).lerp(Color(0.95, 0.62, 0.42), low * day * 0.5)
		zenith = zenith.lerp(horizon, murk * 0.35 * day)
	var energy := lerpf(0.25, 1.0, day)
	if clouds:
		if not (_sky is ShaderMaterial):
			var shader := Shader.new()
			shader.code = SKY_SHADER
			var fresh := ShaderMaterial.new()
			fresh.shader = shader
			_sky = fresh
			_world.environment.sky.sky_material = _sky
		var wind_rad := deg_to_rad(float(cloud.get("wind_deg", 60.0)))
		var sky_seed := int(atmo.get("seed", 7))
		var mat := _sky as ShaderMaterial
		mat.set_shader_parameter("zenith_color", zenith)
		mat.set_shader_parameter("horizon_color", horizon)
		mat.set_shader_parameter("ground_color", horizon.darkened(0.55))
		mat.set_shader_parameter("haze_color", horizon)
		mat.set_shader_parameter("haze_amount", haze_amount)
		mat.set_shader_parameter("energy", energy)
		mat.set_shader_parameter("coverage", cover)
		mat.set_shader_parameter("kind", KINDS.get(cloud.get("kind", "cumulus"), 0))
		mat.set_shader_parameter("wind", Vector2(sin(wind_rad), -cos(wind_rad)))
		mat.set_shader_parameter("cloud_scale", float(cloud.get("scale", 1.0)))
		mat.set_shader_parameter("offset", Vector2(sky_seed % 997, (sky_seed / 997) % 991) * 0.37)
		mat.set_shader_parameter("cloud_lit", Color(1.0, 0.99, 0.97).lerp(horizon, 0.15))
		mat.set_shader_parameter("cloud_shade", zenith.lerp(horizon, 0.6).darkened(0.25 + 0.25 * cover))
	else:
		if not (_sky is ProceduralSkyMaterial):
			var fresh := ProceduralSkyMaterial.new()
			fresh.sun_angle_max = 25.0
			_sky = fresh
			_world.environment.sky.sky_material = _sky
		var proc := _sky as ProceduralSkyMaterial
		proc.sky_top_color = zenith
		proc.sky_horizon_color = horizon
		proc.ground_horizon_color = horizon
		proc.ground_bottom_color = horizon.darkened(0.55)
		proc.sky_energy_multiplier = energy
		proc.ground_energy_multiplier = energy

	var env := _world.environment
	env.ambient_light_energy = lerpf(0.35, 1.25, day) * (1.0 + 0.5 * dimming)  # ...y la luz se reparte desde todo el cielo
	env.ssao_enabled = ambient_occlusion
	env.glow_enabled = glow
	var depth: Dictionary = haze.get("depth_fog", {})
	if not depth.is_empty() and "fog_mode" in env:
		# Bruma del mapa: crece como la real de cerca y tiene tope, así la cordillera queda tintada y no borrada.
		env.fog_enabled = true
		env.fog_mode = Environment.FOG_MODE_DEPTH
		env.fog_density = float(depth.get("max", 0.9))
		env.fog_depth_begin = float(depth.get("begin_m", 0.0))
		env.fog_depth_end = float(depth.get("end_m", 20000.0))
		env.fog_depth_curve = float(depth.get("curve", 0.6))
		env.fog_sky_affect = 0.0 if clouds else 0.25  # el cielo con nubes ya trae su bruma
		# Perspectiva aérea del mapa: cuánto del color de la niebla sale del cielo cerca del horizonte (aire
		# limpio: azul) y cuánto es el velo plano de la bruma; la luz del sol que dispersa; y la niebla baja.
		var air: Dictionary = atmo.get("aerial", {})
		var ground_fog: Dictionary = air.get("ground_fog", {})
		env.fog_aerial_perspective = float(air.get("aerial_perspective", 0.35))
		env.fog_sun_scatter = float(air.get("sun_scatter", 0.12))
		env.fog_height = float(ground_fog.get("height_m", 0.0))
		env.fog_height_density = float(ground_fog.get("density_per_m", 0.0))
		env.fog_light_color = horizon
		env.fog_light_energy = lerpf(0.3, 1.0, day)
		_far_veil(air, horizon)
		return
	_far_veil({}, horizon)
	if "fog_mode" in env:
		env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	var reach := float(haze.get("visibility_m", visibility)) if not haze.is_empty() else visibility
	env.fog_sky_affect = 0.25
	env.fog_aerial_perspective = 0.6
	env.fog_enabled = reach > 0.0
	if reach > 0.0:
		env.fog_density = 3.0 / reach  # a esa distancia queda un 5 % de lo que hay detrás
		env.fog_light_color = horizon
		env.fog_light_energy = lerpf(0.3, 1.0, day)


## Velo de pantalla que destiñe lo lejano (ver FAR_SHADER): con los datos `aerial` del mapa, o sus valores por
## omisión según `visibility`. Se apaga con `far_desaturation = false`.
func _far_veil(air: Dictionary, horizon: Color) -> void:
	var amount := float(air.get("desaturation", 0.3))
	var reach := float(air.get("desaturation_distance_m", visibility * 0.4))
	if not far_desaturation or amount <= 0.0 or reach <= 0.0:
		if _far != null:
			_far.visible = false
		return
	if _far == null:
		var shader := Shader.new()
		shader.code = FAR_SHADER
		var mat := ShaderMaterial.new()
		mat.shader = shader
		var quad := QuadMesh.new()
		quad.size = Vector2(2.0, 2.0)
		_far = MeshInstance3D.new()
		_far.name = "MapgenFarVeil"
		_far.mesh = quad
		_far.material_override = mat
		_far.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_far.extra_cull_margin = 16384.0  # cubre la pantalla desde cualquier cámara: que nunca quede fuera de vista
		_far.custom_aabb = AABB(Vector3(-1e6, -1e6, -1e6), Vector3(2e6, 2e6, 2e6))
		add_child(_far, false, Node.INTERNAL_MODE_BACK)
	_far.visible = true
	var veil := _far.material_override as ShaderMaterial
	var tint: Array = air.get("colour", [horizon.r, horizon.g, horizon.b])
	veil.set_shader_parameter("amount", amount)
	veil.set_shader_parameter("distance", reach)
	veil.set_shader_parameter("air_color", Color(tint[0], tint[1], tint[2]))
	veil.set_shader_parameter("gl_depth", RenderingServer.get_current_rendering_method() == "gl_compatibility")
