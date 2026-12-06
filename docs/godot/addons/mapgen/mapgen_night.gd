## Día y noche para un mapa generado con `mapgen generate --night-lights`.
##
## Uso: agrega un Node3D a tu escena, ponle este script y arrastra el mapa importado a `map`.
## Cambia `night` desde el inspector o desde código (`$Noche.night = true`).
##
## El modelo trae las luces de los faroles y los materiales que brillan (ventanas y pantallas
## de farol). Lo que no viaja en un .glb es el ambiente: cielo oscuro, luz ambiente y resplandor.
## Eso lo pone este script mientras es de noche.
extends Node3D

@export var map: Node3D
@export var night := true:
	set(value):
		night = value
		if is_inside_tree():
			_apply()
## Multiplica la energía de cada luz de farol tal como la importó Godot.
@export var lamp_energy := 1.0
## Multiplica el brillo de ventanas y pantallas de farol durante la noche.
@export var glow_energy := 1.0
## Crea un WorldEnvironment nocturno propio. Apágalo si tu escena ya maneja el ambiente.
@export var night_environment := true

var _environment: WorldEnvironment


func _ready() -> void:
	if map == null:
		map = get_parent() as Node3D  # como hijo del mapa no hace falta asignarlo
	_apply()


func _apply() -> void:
	if map == null:
		return
	for found in map.find_children("*", "Light3D", true, false):
		var light: Light3D = found
		if not light.has_meta("mapgen_energy"):
			light.set_meta("mapgen_energy", light.light_energy)
		light.light_energy = float(light.get_meta("mapgen_energy")) * lamp_energy
		light.shadow_enabled = false  # cientos de sombras en tiempo real no son viables
		light.visible = night
	# Los charcos de luz bajo los faroles solo existen de noche: de día serían discos oscuros sobre la calle.
	for pools in map.find_children("LampPools*", "Node3D", true, false):
		pools.visible = night
	for node in map.find_children("*", "GeometryInstance3D", true, false):
		var mesh: Mesh = null
		if node is MeshInstance3D:
			mesh = node.mesh
		elif node is MultiMeshInstance3D and node.multimesh != null:
			mesh = node.multimesh.mesh
		if mesh == null:
			continue
		for surface in mesh.get_surface_count():
			var material: Material = mesh.surface_get_material(surface)
			# Los semáforos brillan a toda hora: no se tocan.
			if material is BaseMaterial3D and material.emission_enabled and not material.resource_name.begins_with("Traffic"):
				if not material.has_meta("mapgen_glow"):
					material.set_meta("mapgen_glow", material.emission_energy_multiplier)
				material.emission_energy_multiplier = float(material.get_meta("mapgen_glow")) * glow_energy if night else 0.0
	if night and night_environment:
		if _environment == null:
			_environment = WorldEnvironment.new()
			_environment.name = "MapgenNight"
			var env := Environment.new()
			env.background_mode = Environment.BG_COLOR
			env.background_color = Color(0.004, 0.006, 0.018)
			env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
			env.ambient_light_color = Color(0.25, 0.30, 0.45)
			env.ambient_light_energy = 0.25
			env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
			env.glow_enabled = true
			_environment.environment = env
			add_child(_environment)
	elif _environment != null:
		_environment.queue_free()
		_environment = null
