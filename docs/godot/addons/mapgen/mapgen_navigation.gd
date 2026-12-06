@tool
class_name MapgenNavigation
extends NavigationRegion3D
## Malla de navegación para peatones o autos sobre un mapa de mapgen.
##
## Se pone como hija (o hermana) del mapa. Al entrar al árbol hornea, en un hilo aparte, una malla de navegación
## con lo que choca del mapa: terreno, veredas, calles, puentes, edificios y las cajas de los objetos repetidos
## (todo lo que lleva el sufijo -col o -colonly). Solo hornea la zona de ``radius`` metros alrededor de
## ``center`` (o del nodo ``follow``, si se da), porque un mapa entero de una vez tarda: con ``follow`` vuelve a
## hornear cuando ese nodo se aleja más de ``rebake_distance``.
##
## Los agentes usan la malla con NavigationAgent3D, como cualquier otra.

## El mapa a recorrer (por omisión, el padre de este nodo).
@export var map_root: Node3D
## Medidas del agente: una persona por omisión. Para autos, radio 1.2 y alto 1.6.
@export var agent_radius := 0.35
@export var agent_height := 1.8
@export var agent_max_climb := 0.25
@export_range(0.0, 60.0) var agent_max_slope := 40.0
## Celda de la malla; más chica es más fiel y más lenta de hornear.
@export var cell_size := 0.25
## Centro y radio de la zona que se hornea.
@export var center := Vector3.ZERO
@export var radius := 150.0
## Si se da, la zona sigue a este nodo (el jugador).
@export var follow: Node3D
@export var rebake_distance := 60.0
## Hornear solo sobre calles y veredas (útil para autos): deja fuera el pasto y el terreno.
@export var only_paved := false

var _last_center := Vector3.INF


func _ready() -> void:
	if Engine.is_editor_hint():
		return
	if map_root == null:
		map_root = get_parent() as Node3D
	call_deferred("rebake")


func _process(_delta: float) -> void:
	if Engine.is_editor_hint() or follow == null or is_baking():
		return
	if follow.global_position.distance_to(_last_center) > rebake_distance:
		rebake()


## Vuelve a hornear alrededor de ``follow`` (o de ``center``).
func rebake() -> void:
	if map_root == null or is_baking():
		return
	_last_center = follow.global_position if follow != null else center
	var nav := NavigationMesh.new()
	nav.agent_radius = agent_radius
	nav.agent_height = agent_height
	nav.agent_max_climb = agent_max_climb
	nav.agent_max_slope = agent_max_slope
	nav.cell_size = cell_size
	nav.cell_height = max(0.1, cell_size * 0.4)
	nav.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
	nav.geometry_source_geometry_mode = NavigationMesh.SOURCE_GEOMETRY_GROUPS_EXPLICIT
	nav.geometry_source_group_name = &"mapgen_navigation"
	nav.filter_baking_aabb = AABB(Vector3(-radius, -200.0, -radius), Vector3(radius * 2.0, 400.0, radius * 2.0))
	nav.filter_baking_aabb_offset = _last_center
	_tag_sources(map_root)
	navigation_mesh = nav
	bake_navigation_mesh(true)


func _tag_sources(node: Node) -> void:
	for body in node.find_children("*", "StaticBody3D", true, false):
		var source := String(body.get_parent().name) if body.get_parent() != null else String(body.name)
		var paved := source.begins_with("Roads") or source.begins_with("Sidewalks") or source.begins_with("Bridges") \
			or source.begins_with("Platforms") or source.begins_with("PlazaBands")
		var solid := not source.begins_with("Terrain") and not source.begins_with("Ground")
		if not only_paved or paved or (solid and not source.begins_with("RampEmbankments")):
			body.add_to_group(&"mapgen_navigation")
