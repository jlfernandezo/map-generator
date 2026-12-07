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
## Oclusión ambiental en pantalla (SSAO, solo Forward+): el detalle fino de rincones y encuentros. La
## oclusión grande ya viene horneada en el mapa (ver `ambient_occlusion` en las reglas de mapgen).
@export var ambient_occlusion := true:
	set(value):
		ambient_occlusion = value
		_apply()
## Resplandor de lo que brilla: ventanas, faroles, semáforos y el cielo cerca del sol.
@export var glow := true:
	set(value):
		glow = value
		_apply()

var _sun: DirectionalLight3D
var _world: WorldEnvironment
var _sky: ProceduralSkyMaterial


func _ready() -> void:
	_apply()


## Dirección hacia el sol en el sistema del mapa: +X es el este, +Y arriba y -Z el norte.
func sun_direction() -> Vector3:
	var lat := deg_to_rad(latitude)
	var dec := deg_to_rad(declination)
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

	_sky = ProceduralSkyMaterial.new()
	_sky.sun_angle_max = 25.0
	var sky := Sky.new()
	sky.sky_material = _sky
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = sky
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
	env.fog_sky_affect = 0.25
	env.fog_aerial_perspective = 0.6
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

	var zenith := Color(0.012, 0.016, 0.04).lerp(Color(0.26, 0.42, 0.68), day)
	var horizon := Color(0.03, 0.04, 0.08).lerp(Color(0.62, 0.72, 0.84).lerp(Color(0.95, 0.62, 0.42), low), day)
	_sky.sky_top_color = zenith
	_sky.sky_horizon_color = horizon
	_sky.ground_horizon_color = horizon
	_sky.ground_bottom_color = horizon.darkened(0.55)
	_sky.sky_energy_multiplier = lerpf(0.25, 1.0, day)
	_sky.ground_energy_multiplier = lerpf(0.25, 1.0, day)

	var env := _world.environment
	env.ambient_light_energy = lerpf(0.35, 1.25, day)
	env.ssao_enabled = ambient_occlusion
	env.glow_enabled = glow
	env.fog_enabled = visibility > 0.0
	if visibility > 0.0:
		env.fog_density = 3.0 / visibility  # a esa distancia queda un 5 % de lo que hay detrás
		env.fog_light_color = horizon
		env.fog_light_energy = lerpf(0.3, 1.0, day)
