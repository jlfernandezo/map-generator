"""Pipeline completo: coordenadas -> archivo .glb + metadatos .json."""

from __future__ import annotations

import functools
import io
import json
import math
import os
import time
import zlib
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image
import shapely
from shapely.geometry import LineString, Point, box
from shapely.ops import nearest_points, unary_union

from . import detail_surfaces
from . import extras as city_extras, footprints as ml_footprints
from . import ground_finish
from . import catalog as material_catalog
from .asset_library import Library
from . import public_facades, public_grounds
from . import architecture, barriers, civic, climate, facade_types, facades, frontyards, ground, iconic, landmarks, layers, lod, photos, props, textures
from . import forecourts, fuel_evidence, fuel_site, typology, volumes, wallcolour
from . import mall_access, mall_district
from . import residential, residential_context, residential_sites, residential_panels
from . import massing, massing_roofs, office_sites, offices
from . import hospitals, hospital_campus, hospital_rhythm
from . import temples
from . import casas, casas_barrio, casas_evidence, casas_identity
from . import landmark_context, landmark_forms, landmark_views
from . import luminaires
from . import supermarkets, store_front, store_site
from . import vessels, boats, brands, colliders, curbside, pedestrians, places, portals as tunnel_portals, roadgraph, stations, streetlife, traffic, trees, vehicle_boxes
from . import vehicles, waterscape
from . import roofs as roof_styles
from . import tiles as tile_export
from . import airfield as airfield_marks, airside, airparking, runway_data
from . import atmosphere
from . import harbour_art, dockside, maritime, container_yard, yard_photo
from . import coast
from . import harbour
from . import quays as quay_walls
from . import rooftops
from . import pavement
from . import water as water_levels
from . import frontages
from . import rails as railways
from . import earthworks, overhead, pole_streets, power, railgear, trackside
from . import grime, weathering
from . import occlusion
from . import soil, agriculture
from . import signs as road_signs
from . import signage as road_signage
from . import groundfloor
from .fetch import FetchError, Fetcher
from .geo import Projection, meters_per_pixel
from .gltf import Material, MeshBuilder, Node, bake_instances, load_glb, spatial_groups, split_node, write_glb
from .imagery import PROVIDERS, Imagery
from .osm import Feature, LEFT_HAND_TRAFFIC, country_of, fetch_shelter, fetch_moorings, fetch_stadiums, fetch_osm, fetch_power, fetch_rail_items, fetch_street_items, ground_class, parse_osm, sea_polygons
from .rules import apply_tags, load_rules
from .regional_facades import RegionalFacades
from .streets import classify_way, signal_phases, _add_curb, _add_flat, build_streets
from .terrain import HeightField, correct_blocks, _gaussian_blur, fetch_heightfield, flat_heightfield, sample_points

MAX_RADIUS = 5000.0
WATER_BED = 1.5  # metros que se hunde el fondo bajo el agua abierta


@dataclass
class Options:
    lat: float
    lon: float
    radius: float = 300.0  # mitad del lado del cuadrado, en metros
    output: str = "output/map.glb"
    terrain_step: float = 4.0  # tamaño de celda del terreno, en metros
    terrain_smooth: float = 15.0  # suavizado del relieve, en metros
    flat: bool = False  # terreno plano (sin descargar elevación)
    resolution: float = 0.3  # metros por píxel de la textura del suelo
    # Suelo: "tiled" = cada material con su textura repetida a tamaño real (nítido de cerca);
    # "catalog" = una imagen pintada por baldosa, con bordes suaves; "satellite" = la foto satelital encima.
    ground: str = "tiled"
    textures_dir: str | None = None  # carpeta con texturas propias (grass.jpg, grass_normal.jpg, grass_orm.jpg…)
    texture_size: int = 1024  # lado en píxeles de cada textura de material
    download_textures: bool = True  # bajar las texturas CC0 del catálogo (si no, las generadas por código)
    chunk_size: float = 512.0  # lado de cada baldosa de terreno, en metros
    max_texture: int = 4096
    imagery_url: str = PROVIDERS["esri"]["url"]
    imagery_max_zoom: int = PROVIDERS["esri"]["max_zoom"]
    imagery_attribution: str = PROVIDERS["esri"]["attribution"]
    buildings: bool = True
    roads: bool = True
    water: bool = True
    level_water: bool = True  # lagos y mar planos, ríos que solo bajan (corrige la elevación bajo el agua)
    trees: bool = True
    furniture: bool = True  # faroles, semáforos, bancas, paraderos, bolardos
    barriers: bool = True  # rejas, muros, setos y defensas camineras
    front_yards: bool = True  # antejardines, cierres frontales con portones y medianeros en barrios de casas
    rails: bool = True  # vías, andenes y viaductos ferroviarios; sin ellos su franja igual queda libre
    night_lights: bool = False  # una luz por farol dentro del modelo, y faroles y ventanas que brillan
    max_lights: int = 300  # tope de luces dentro del modelo; el .json las trae todas
    light_intensity: float = 150.0  # candelas, como pide glTF
    light_tile: float = 40.0  # con luces, el suelo y las calles se parten en piezas de este lado (m)
    light_temperature: float = 3000.0  # Kelvin: 2000 sodio anaranjado, 3000 LED cálido, 4000 neutro, 5500 frío
    max_trees: int = 6000
    tree_inventory: str | None = None
    date: str | None = None  # fecha (AAAA-MM-DD) para la estación del follaje; sin ella, el mes del cielo o la fecha de hoy
    climate: str = "auto"  # clima para elegir la vegetación: auto, o una clase de ``mapgen.climate`` (temperate, arid_hot…)
    roof_satellite_max_height: float = 30.0  # sobre esta altura el techo usa textura genérica
    collision: bool = True  # sufijo -col: Godot genera la colisión al importar
    photos: bool = True  # color de fachadas desde fotos a nivel de calle
    roof_details: bool = True  # pretiles, equipos sobre techos planos grandes, zócalo comercial y balizas
    facade_details: bool = True  # fachadas con relieve, variantes, planta baja propia, cornisas y balcones
    urban_details: bool = True  # letreros con el nombre de cada local y toldos
    parked_cars: bool = False  # autos estacionados donde OSM dice que se estaciona
    traffic: bool = False  # autos, buses y camiones circulando por las pistas (ver ``mapgen.traffic``)
    pedestrians: bool = False  # peatones en veredas, cruces, paraderos, plazas y andenes (ver ``mapgen.pedestrians``)
    power_lines: bool = True  # postes, torres y cables de las líneas eléctricas de OSM
    ml_buildings: bool = True  # completar con huellas detectadas en imágenes los edificios que OSM no tiene
    landmarks: bool = True  # edificios emblemáticos: tipo, foto de referencia y datos de Wikidata
    save_references: bool = False  # guardar las fotos de referencia junto al modelo
    mapillary_token: str | None = None  # si falta, se usa la variable MAPILLARY_TOKEN
    city_model: str | None = None
    photo_coverage: bool = False
    max_photos: int = 400
    yard_ortho: str | None = None
    rules_path: str | None = None  # archivo JSON con reglas de calles
    rules: dict | None = None  # reglas sueltas que se aplican encima del archivo
    models_dir: str | None = None  # carpeta con modelos .glb propios
    instancing: bool = False  # árboles y mobiliario como copias (EXT_mesh_gpu_instancing): Godot las necesita con su complemento
    graph: bool = True  # grafo de calles para navegación, en un archivo «_grafo.json» junto al modelo
    places: bool = True  # lugares con nombre, direcciones y nombres de calles dentro del .json
    quality: bool = True  # revisión automática de la escena (sección «quality» del .json; ver ``mapgen.quality``)
    # Tope de triángulos para todas las copias fundidas (árboles, mobiliario): sobre él, los modelos que más
    # se repiten se simplifican. 0 = no simplificar. No rige con ``instancing``.
    copy_triangles: int = 500_000
    tiles: float = 0.0  # > 0: el mapa se escribe en partes de este lado (m), en una carpeta con índice, en vez de un solo .glb
    tiles_lod: bool = True  # con ``tiles``, además una versión liviana de cada parte para ver de lejos
    compact: bool = True  # datos de malla en formato compacto (color en bytes, índices de 16 bits, vértices unidos)
    agriculture: str | None = None  # GeoJSON opcional con licencia y procedencia
    # Modo corredor (ver ``mapgen.corridor``): este mapa es un tramo de una franja y solo se escribe su parte.
    piece: object | None = None
    cache_dir: str = ".mapgen-cache"
    offline: bool = False  # no usar la red: solo lo que ya está en la caché
    seed: int = 1
    visual: str | None = None
    fuel_mode: str = "evidence"
    ais_snapshot: str | None = None
    ais_at: str | None = None
    ais_max_age: int = 300


Progress = Callable[[float, str], None]
# Archivos que se buscan en ``models_dir``; los árboles admiten variantes (tree_palm_2.glb, ...).
MODEL_FILES = {"lamps": "lamp", "traffic_lights": "traffic_light", "benches": "bench", "bus_shelters": "bus_shelter", "bollards": "bollard"}
BUILTIN_PROPS = {
    "lamps": props.street_lamp,
    "traffic_lights": props.traffic_light,
    "benches": props.bench,
    "bus_shelters": props.bus_shelter,
    "bollards": props.bollard,
}
NODE_NAMES = {"lamps": "Lamps", "traffic_lights": "TrafficLights", "benches": "Benches", "bus_shelters": "BusShelters", "bollards": "Bollards"}
TREE_HEIGHTS = climate.DEFAULT_HEIGHTS  # alturas por especie si el clima no dice otra cosa


def _jpeg(img, quality: int = 90) -> bytes:
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _godot(x: float, y: float, z: float) -> list[float]:
    return [round(float(x), 2), round(float(z), 2), round(float(-y), 2)]


WARM_CLIMATES = {"tropical_wet", "tropical_dry", "arid_hot"}  # sin chimeneas


TOTEM_STREETS = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
                 "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}


def _hash(value: int, salt: int) -> float:
    return (zlib.crc32(f"{value}:{salt}".encode()) & 0xFFFFFF) / 0xFFFFFF


def vehicle_levels(node, standard, instancing):
    """Misma partición espacial en ambos niveles, incluso al hornear copias en índices de 16 bits."""
    width = max(len(m.arrays()[0]) for m, _ in [*node.primitives, *standard])
    limit = len(node.instances) if instancing else max(1, 65535 // width)
    for index, copies in enumerate(spatial_groups(node.instances, limit, span=36.0)):
        name = f"{node.name}_{index:03d}"
        yield Node(name + "_near", node.primitives, copies, extras={"mapgen_range": 38, "mapgen_margin": 2})
        yield Node(name + "_far", standard, copies, extras={"mapgen_range_begin": 38, "mapgen_margin": 2})


def generate(opts: Options, progress: Progress | None = None) -> dict:
    """Genera el modelo y devuelve un resumen. Escribe ``output`` y un ``.json`` al lado."""
    if not -85.0 <= opts.lat <= 85.0 or not -180.0 <= opts.lon <= 180.0:
        raise ValueError("Coordenadas fuera de rango")
    if not 20.0 <= opts.radius <= MAX_RADIUS:
        raise ValueError(f"El radio debe estar entre 20 y {MAX_RADIUS:.0f} metros")
    rules = load_rules(opts.rules_path, opts.rules)
    regional_facades = RegionalFacades(rules["buildings"])
    enhanced = opts.visual in ("high", "ultra")
    if opts.visual is not None:
        rules["vehicles"]["detail"] = "full" if opts.visual == "medium" else opts.visual
    started = time.time()
    say = progress or (lambda fraction, message: None)
    fetcher = Fetcher(opts.cache_dir or None, offline=opts.offline)
    piece = opts.piece
    proj = piece.projection() if piece else Projection(opts.lat, opts.lon)
    r = opts.radius
    side = 2 * r
    bounds = (-r, -r, r, r)
    area = box(*bounds)
    notes: list[str] = []

    # ---- grilla: baldosas cuadradas, cada una con un número entero de celdas
    n_chunks = max(1, math.ceil(side / opts.chunk_size - 1e-6))
    cells = max(2, round(side / n_chunks / opts.terrain_step))
    n_cells = n_chunks * cells
    step = side / n_cells

    say(0.02, "Descargando OpenStreetMap")
    lat_s, lon_w = proj.to_geo(-r, -r)
    lat_n, lon_e = proj.to_geo(r, r)
    geo_box = (float(lat_s), float(lon_w), float(lat_n), float(lon_e))
    try:
        osm = fetch_osm(fetcher, *geo_box)
    except FetchError as exc:
        # Sin OpenStreetMap no hay calles ni edificios: no vale la pena seguir.
        hint = "Genera este lugar una vez con conexión para dejarlo en la caché." if opts.offline else "Los servidores públicos se saturan a ratos: prueba de nuevo en unos minutos o con un radio menor."
        raise FetchError(f"No se pudieron obtener los datos de OpenStreetMap. {exc}. {hint}") from exc
    tagged_by_hand = apply_tags(osm, rules)
    if tagged_by_hand:
        notes.append(f"Etiquetas propias aplicadas a {tagged_by_hand} objetos de OSM (reglas, «tags»)")
    country = country_of(osm)
    if rules.get("driving_side", "auto") == "auto":
        # El lado de conducción sale del país del punto elegido; si no se sabe, derecha.
        rules["driving_side"] = "left" if country in LEFT_HAND_TRAFFIC else "right"
    if rules.get("country", "auto") == "auto":
        rules["country"] = country  # estilos de pintura y señales del país
    public_trees = []
    features = parse_osm(osm, proj)
    sea = unary_union(sea_polygons(features, area))
    # Una pieza puede ser dueña de un edificio que mira hacia los rieles de
    # otra. Conservar solo el índice de ejes antes de recortar el contexto.
    surface_routes = frontages.routes(features) if (opts.buildings and opts.facade_details and opts.landmarks) or (opts.roads and not opts.flat) else None
    if piece:
        # De un tramo solo importa su franja y un margen de contexto: el resto del cuadrado no se procesa.
        features = [f for f in features if piece.near(f.geom)]

    # ---- edificios que OSM no tiene, desde el catálogo abierto de huellas
    added_buildings = 0
    if opts.buildings and opts.ml_buildings:
        say(0.04, "Buscando edificios que faltan en el mapa")
        try:
            extra, extra_notes = ml_footprints.fetch_buildings(fetcher, geo_box)
            notes += extra_notes
            mapped = [f.geom for f in features if f.kind in ("building", "building_part")]
            known = shapely.STRtree(mapped) if mapped else None
            # El catálogo confunde barcos, puentes y andenes con edificios: nada sobre el agua ni atravesado por una vía.
            wet = [f.geom if f.geom.geom_type != "LineString" else f.geom.buffer(4.0) for f in features if f.kind in ("water", "waterway")]
            wet = unary_union([sea, *wet]) if wet or not sea.is_empty else None
            lanes = [f.geom for f in features if f.kind in ("road", "rail") and f.tags.get("tunnel") != "yes" and f.tags.get("highway") not in ("footway", "path", "steps", "pedestrian")]
            crossing = shapely.STRtree(lanes) if lanes else None
            for number, item in enumerate(extra):
                lon, lat = np.asarray(item["ring"], dtype=float).T
                x, y = proj.to_local(lat, lon)
                poly = shapely.Polygon(np.column_stack([x, y]))
                if not poly.is_valid:
                    poly = poly.buffer(0)
                if poly.is_empty or poly.geom_type != "Polygon" or poly.area < 12.0 or not poly.intersects(area):
                    continue
                if known is not None and len(known.query(poly.buffer(1.0), predicate="intersects")):
                    continue  # ya está en OSM
                if wet is not None and poly.intersection(wet).area > 0.15 * poly.area:
                    continue
                if crossing is not None and any(lanes[i].intersection(poly).length > 4.0 for i in crossing.query(poly, predicate="intersects")):
                    continue
                # Sin más datos: lo pequeño se trata como casa (techo a cuatro aguas); lo grande, como galpón o bloque.
                tags = {"building": "house" if poly.area < 220.0 else "yes", "source": "ml"}
                if item.get("height"):
                    tags["height"] = f"{float(item['height']):.1f}"
                features.append(Feature("building", poly, tags, -(number + 1)))
                added_buildings += 1
        except Exception as exc:  # es un complemento: sin él el modelo sale igual
            notes.append(f"No se pudo consultar el catálogo de huellas de edificios: {exc}")

    # ---- lista de edificios: se necesita antes del relieve, para reconocer lomos falsos
    records = []
    district = None
    icon_rules = rules["buildings"].get("iconic", {})
    building_features, bowls = features, {}
    if opts.buildings and opts.landmarks and icon_rules.get("enabled", True) and icon_rules.get("stadiums", True):
        building_features, bowls = typology.stadiums(features)
    sites = {}
    if opts.buildings and opts.facade_details:
        building_features, sites = office_sites.collect(building_features, osm, proj, rules["buildings"]["volumes"], area)
    massings = {}
    if opts.buildings:
        scope = area.intersection(piece.limit) if piece and piece.limit is not None else area
        roof_surveys = massing_roofs.observations(rules["buildings"].get("roof_observations", []), proj)
        building_features, massings = massing.collect(building_features, scope, roof_surveys, massing_roofs.viewpoints(osm, proj))
    stone_parts, datums, surveys, wings = {}, {}, {}, {}
    if opts.buildings and opts.landmarks and icon_rules.get("enabled", True):
        surveys, wings = landmark_context.index(building_features, rules, proj, notes)
        if surveys:
            building_features = landmark_context.visible_context(building_features, surveys)
            features = landmark_context.visible_context(features, surveys)
    registered = {}
    if opts.buildings and opts.landmarks and icon_rules.get("enabled", True) and icon_rules.get("arches", True):
        registered = {id(f): gaps for f, _, gaps in landmark_views.gates(building_features)
                      if f.tags.get("building") in ("city_gate", "triumphal_arch", "gate", "monument")
                      or "registered" in surveys.get(id(f), {}).get("panels", {})}
        surveys = {k: s for k, s in surveys.items() if k in registered or "registered" not in s.get("panels", {})}
    kept_features = layers.filter_building_parts(building_features)
    houses = [Feature(f.kind, f.geom, f.tags, f.osm_id) for f in kept_features if agriculture.greenhouse(f)]
    if houses:
        kept_features = [f for f in kept_features if not agriculture.greenhouse(f)]
    if opts.buildings:
        kept_features = hospital_campus.restore_envelopes(building_features, kept_features)
    if opts.buildings and opts.landmarks and icon_rules.get("enabled", True) and icon_rules.get("arches", True):
        stone_parts = landmark_forms.masonry(building_features, kept_features, wings, registered)
    caps = landmark_forms.exposed_caps(kept_features, stone_parts) if stone_parts else {}
    openings = landmark_forms.spans(kept_features, stone_parts) if stone_parts else {}
    repeated = set()
    if opts.buildings and opts.landmarks:
        kept_features, repeated = typology.classify(kept_features, features)
    # Una parte chica (menos de 4 m²) se queda solo si sostiene otra: un pilar bajo el remate de un minarete.
    # Los pináculos sueltos de un techo gótico no sostienen nada y se descartan como antes.
    tiny = [f for f in kept_features if "building:part" in f.tags and f.geom.area < 4.0]
    if tiny:
        others = [f for f in kept_features if "building:part" in f.tags and f.geom.area >= 4.0]
        tree_o = shapely.STRtree([f.geom for f in others]) if others else None
        bases = [layers.building_heights(f.tags, f.osm_id, f.geom.area)[1] for f in others]
        drop = set()
        # Una pieza pequeña puede ser el único muro de un acceso cartografiado.
        if opts.facade_details and opts.landmarks and icon_rules.get("temples", True):
            from . import temple_access
            tiny_records = [{"feat": f, "poly": f.geom, "min_height": layers.building_heights(
                f.tags, f.osm_id, f.geom.area)[1]} for f in tiny]
            protected = temple_access.part_nodes(features, tiny_records, proj)
            tiny = [f for i, f in enumerate(tiny) if i not in protected]
        for f in tiny:
            top = layers.building_heights(f.tags, f.osm_id, f.geom.area)[0]
            hits = tree_o.query(f.geom.buffer(1.0)) if tree_o is not None else []
            if not any(abs(bases[int(i)] - top) <= 0.5 for i in hits):
                drop.add(id(f))
        kept_features = [f for f in kept_features if id(f) not in drop]
    # Un techo suelto (``building=roof``, cochera, marquesina) no tiene muros: sobre una vía, que pase el tren.
    rail_axes = [f.geom for f in features if f.kind == "rail" and f.tags.get("tunnel") not in ("yes", "building_passage")]
    track_tree = shapely.STRtree(rail_axes) if rail_axes else None
    # Franja libre de las vías a nivel o en trinchera (no las de un viaducto, que pasan por encima).
    ground_tracks = [f.geom for f in features if f.kind == "rail" and f.tags.get("tunnel") not in ("yes", "building_passage")
                     and f.tags.get("bridge") in (None, "no")]  # fmt: skip
    track_strip = unary_union([g.buffer(layers.TRACK_STRIP, cap_style="flat") for g in ground_tracks]) if ground_tracks else None
    raised_tracks = [f.geom for f in features if f.kind == "rail" and f.tags.get("tunnel") in (None, "no")
                     and (f.tags.get("bridge") not in (None, "no") or railways._number(f.tags.get("layer")) > 0)]  # fmt: skip
    raised_strip = unary_union([g.buffer(layers.TRACK_STRIP, cap_style="flat") for g in raised_tracks]) if raised_tracks else None
    air_items, runway_audit = runway_data.measure(airside.axes(features), proj)
    air_items, apron_audit = runway_data.apron_evidence(air_items, runway_audit, proj)
    runway_strip = airside.clearance(air_items)
    aprons = unary_union([f.geom for f in air_items if f.kind == "apron"])
    housing = casas.estimate(kept_features, features) if opts.buildings else {}
    for feat in kept_features:
        if not runway_strip.is_empty and runway_strip.distance(feat.geom) < 1:
            continue
        # En un corredor cada edificio va entero en un solo tramo; los de los vecinos solo sirven de contexto.
        for whole in layers.polygons_of(feat.geom):
            # La altura sin datos se estima con la planta completa: un edificio cortado por el borde del mapa
            # queda igual de alto que su otra mitad en el mapa vecino.
            over_track = track_tree is not None and feat.tags.get("building") in layers.OPEN_ROOFS \
                and len(track_tree.query(whole, predicate="intersects")) > 0
            height, min_height = layers.building_heights(feat.tags, feat.osm_id, whole.area, over_track=over_track)
            mass = massings.get(id(feat.geom))
            if mass:
                height = mass.bands[-1].top
            estimate = housing.get(id(feat))
            if estimate and not mass:
                height = casas.height_with_roof(feat.tags, estimate, height)
            for shape, context in piece.building_parts(whole, area) if piece else [(whole.intersection(area), False)]:
                # Una parte chica (``building:part``) es un pilar o una columna que sostiene otra parte: se queda.
                part = "building:part" in feat.tags
                # Sobre una vía a nivel el edificio queda en alto (el tren pasa por debajo) o no se pone.
                for sub, h, low in layers.split_over_tracks(shape, height, min_height, feat.tags, track_strip, raised_strip):
                    for poly in layers.polygons_of(sub):
                        # Mantener las esquinas casi colineales que delimitan una vista rectificada.
                        precision = .03 if opts.facade_details and feat.tags.get("mapgen:survey") and public_facades.use(feat.tags) else .15
                        poly = poly if mass or id(feat) in stone_parts or (part and poly.area < 4.0) else poly.simplify(precision)
                        if poly.is_empty or poly.area < (0.04 if part else 4.0) or poly.geom_type != "Polygon":
                            continue
                        records.append({"feat": feat, "poly": poly, "height": h, "min_height": low, "skip": context})
    for rec in records:
        rec["architecture"] = architecture.classify(rec["feat"].tags, rec["poly"])
    if opts.buildings:
        forecourts.associate(records, osm, proj, area)
        fuel_site.prepare(records, features, osm, proj, area, rules, mode=opts.fuel_mode)
    if opts.buildings and opts.facade_details:
        hospital_campus.prepare(fetcher, geo_box, proj, records, features, rules["buildings"]["volumes"])
    marks: list = []
    if opts.buildings and opts.landmarks and records:
        say(0.05, "Identificando edificios emblemáticos")
        # Recintos (campus, hospitales, puertos) y contornos de edificios dibujados por partes.
        owners = [f for f in features if f.kind == "precinct" or (f.kind == "building" and (landmarks.category(f.tags) or f.tags.get("wikidata")))]
        owners += fetch_stadiums(fetcher, *geo_box, proj)  # sus edificios son graderías (consulta aparte, opcional)
        marks = landmarks.find_landmarks(records, sorted(owners, key=lambda f: f.kind != "building"))
        where = {}
        for lm in marks:
            point = records[lm.index]["poly"].representative_point()
            lat, lon = proj.to_geo(point.x, point.y)
            where[lm.index] = (float(lat), float(lon))
        notes += landmarks.try_wikidata(fetcher, marks, geo_box, where)
        for lm in marks:
            rec = records[lm.index]
            rec["landmark"] = lm
            tags = rec["feat"].tags
            if not (tags.get("height") or tags.get("building:height") or tags.get("building:levels")):
                # OSM no dice la altura: vale la de Wikidata si es razonable.
                if lm.height and 3.0 <= lm.height <= 600.0:
                    rec["height"] = float(lm.height)
                elif lm.floors and 1 <= lm.floors <= 150:
                    rec["height"] = float(lm.floors) * layers.LEVEL_HEIGHT + 0.6
                elif not lm.inherited and "building:part" not in tags and not supermarkets.applies(tags, rec["poly"].area):
                    # Sin ningún dato: un templo o un palacio rara vez tiene un solo piso.
                    rec["height"] = max(rec["height"], 12.0 if lm.category == "worship" else 9.0)
    fetched_details: list = []

    def city_details() -> list:
        """Detalles de OSM (lomos de toro, pasos a nivel, grifos, monumentos…): se piden una sola vez."""
        if not fetched_details:
            fetched_details.append(city_extras.fetch_details(fetcher, *geo_box, proj))
        return fetched_details[0]

    # ---- estatuas grandes dentro de una planta: ese edificio es su pedestal (techo plano, sin torres ni cúpulas)
    if opts.buildings and opts.urban_details and rules["details"]["enabled"] and rules["details"]["osm"] and records:
        try:
            big = [f for f in city_details() if f.kind == "monument" and f.geom.geom_type == "Point" and city_extras.big_statue(f.tags)]
        except Exception as exc:  # sin detalles el modelo sale igual
            big = []
            notes.append(f"No se pudieron pedir los monumentos: {exc}")
        if big:
            rec_tree = shapely.STRtree([rec["poly"] for rec in records])
            for f in big:
                for i in rec_tree.query(f.geom, predicate="within"):
                    if records[int(i)]["poly"].area <= city_extras.PEDESTAL_MAX_AREA:
                        records[int(i)]["pedestal"] = f.osm_id
    # ---- edificios icónicos: qué son y, en las torres altas, sus retranqueos
    if opts.buildings and opts.landmarks and icon_rules.get("enabled", True) and records:
        wanted = {"church": "temples", "orthodox": "temples", "mosque": "temples", "synagogue": "temples", "east_asian": "temples",
                  "pagoda": "temples", "hindu": "temples", "skyscraper": "skyscrapers", "mall": "malls", "supermarket": "malls", "market": "malls", "stadium": "stadiums", "arch": "arches"}  # fmt: skip
        seen_marks: set = set()
        pitches = [f for f in features if f.tags.get("leisure") == "pitch" and f.geom.geom_type == "Polygon"]
        part_index = [i for i, r in enumerate(records) if "building:part" in r["feat"].tags]
        part_recs = [(records[i]["poly"], records[i]["height"]) for i in part_index]
        part_tree = shapely.STRtree([pp for pp, _ in part_recs]) if part_recs else None
        for rec in list(records):
            tags, lm = rec["feat"].tags, rec.get("landmark")
            if id(rec["feat"].geom) in massings or rec.get("skip") or rec.get("pedestal") or rec["min_height"] > 0 or "building:part" in tags \
                    or (lm is not None and lm.inherited and lm.category != "stadium"):  # fmt: skip
                continue
            merged = lm.tags if lm is not None and lm.tags else tags
            k = iconic.kind(merged, lm.category if lm is not None else None, rec["height"], rec["poly"].area, country)
            if k == "skyscraper" and (rec["architecture"].preserve or rec["feat"].osm_id in sites):
                continue
            if k is None or not icon_rules.get(wanted[k], True):
                continue
            if lm is not None and k != "stadium":
                if id(lm) in seen_marks:
                    continue  # un edificio partido en varias plantas lleva sus torres una sola vez
                seen_marks.add(id(lm))
            family = iconic.style_family(merged, lm.styles if lm is not None else (), lm.year if lm is not None else None)
            rec.update(iconic=k, family=family, total_height=lm.height if lm is not None else None)
            if k == "church" and tags.get("tower:height"):
                rec["total_height"] = layers.parse_length(tags["tower:height"]) or rec["total_height"]
            if part_tree is not None and k in ("church", "orthodox", "mosque"):
                near = part_tree.query(rec["poly"].buffer(3.0))
                rec["towers_in_osm"] = iconic.tall_parts_near(rec["poly"], rec["height"], [part_recs[int(i)] for i in near])
                # Esas torres dibujadas por partes llevan lo que las hace campanario o minarete: vanos y remate.
                for i in near:
                    if iconic.tall_parts_near(rec["poly"], rec["height"], [part_recs[int(i)]]):
                        records[part_index[int(i)]]["belfry"] = (k, family)
            if k == "stadium":
                if not (tags.get("height") or tags.get("building:height") or tags.get("building:levels")):
                    rec["height"] = iconic.stand_height(rec["poly"])
                if not rec["poly"].interiors:
                    # Tribuna suelta: sube desde el borde de la cancha más cercana.
                    near = [f.geom for f in pitches if f.geom.distance(rec["poly"]) <= 40.0]
                    if near:
                        rec["pitch_edge"] = min(near, key=lambda g: g.distance(rec["poly"])).exterior
            if k == "market" and part_tree is not None:
                # La nave central de un mercado suele estar en OSM como parte más alta: el techo de mercado va ahí.
                inner = [part_index[int(i)] for i in part_tree.query(rec["poly"], predicate="intersects")]
                inner = [i for i in inner if records[i]["height"] > rec["height"] + 1.0 and records[i]["poly"].area >= 150.0
                         and records[i]["poly"].intersection(rec["poly"]).area >= 0.8 * records[i]["poly"].area]  # fmt: skip
                if inner:
                    hall = max(inner, key=lambda i: (records[i]["height"], records[i]["poly"].area))
                    records[hall].update(iconic="market", family=family, total_height=None)
                    del rec["iconic"]
                    continue
            share = float(icon_rules.get("setback_share", 0))
            if k == "skyscraper" and share > 0 and not tags.get("roof:shape"):
                tiers = iconic.setbacks(rec["poly"], rec["height"], family, rec["feat"].osm_id, share)
                if len(tiers) > 1:
                    rec["height"], rec["crown"] = tiers[0][2], False
                    rec["setbacks"] = len(tiers) - 1
                    rec["estimated_steps"] = True
                    for k_t, (tier_poly, z0, z1) in enumerate(tiers[1:], 1):
                        records.append({"feat": rec["feat"], "poly": tier_poly, "height": z1, "min_height": z0, "skip": False, "tier": True,
                                        "iconic": "skyscraper", "family": family, "total_height": rec["total_height"],
                                        "crown": k_t == len(tiers) - 1})  # fmt: skip
    if opts.facade_details:
        residential_context.prepare(records, kept_features)
        residential_sites.separate_wings(records)
        residential.setbacks(records)
    built_heights = np.zeros((n_cells + 1, n_cells + 1))
    for rec in records:
        x0, y0, x1, y1 = rec["poly"].bounds
        i0, i1 = int(max(0, (x0 + r) // step)), int(min(n_cells, (x1 + r) // step + 1))
        j0, j1 = int(max(0, (y0 + r) // step)), int(min(n_cells, (y1 + r) // step + 1))
        view = built_heights[j0 : j1 + 1, i0 : i1 + 1]
        np.maximum(view, rec["height"], out=view)

    say(0.08, "Descargando elevación")
    levels = None  # nivel de cada cuerpo de agua (ver ``mapgen.water``)
    road_mask = None
    coast_stats: dict = {}
    if opts.flat:
        hf = flat_heightfield(-r, -r, n_cells + 1, n_cells + 1, step, step)
        elevation = 0.0
    else:
        try:
            hf = fetch_heightfield(
                fetcher, proj, -r, -r, n_cells + 1, n_cells + 1, step, step, opts.terrain_smooth, rules["terrain"]["flatten"], built_heights
            )
            if getattr(hf, "missing_tiles", 0):
                notes.append("Faltó parte de la elevación: esa zona quedó a la altura media del resto")
        except FetchError as exc:
            # Sin relieve el mapa igual sirve: sale plano y se avisa.
            notes.append(f"No se pudo descargar la elevación y el terreno salió plano ({exc})")
            hf = flat_heightfield(-r, -r, n_cells + 1, n_cells + 1, step, step)
        flatten = rules["terrain"]["flatten"]
        if flatten and flatten.get("enabled", True) and flatten.get("street_plane", True):
            correct_blocks(hf, [f.geom for f in features if f.kind == "building" and f.tags.get("source") != "ml"],
                           [f.geom for f in features if f.kind == "road" and not f.tags.get("bridge") and not f.tags.get("tunnel")])
        if opts.level_water:
            # La elevación abierta trae ruido sobre el agua (barcos, grúas) y en las orillas:
            # cada cuerpo de agua queda a su nivel, y el terreno que lo toca, también.
            levels = water_levels.level_water(features, sea, hf, area, step)
            # Costa baja: el error de la elevación junto al mar no deja un acantilado falso (ver ``mapgen.coast``).
            seas = [(b["geom"], b["level"]) for b in levels.bodies if b["kind"] == "sea"]
            if seas:
                coast_stats = coast.ease(hf, seas, area, coast.low_ground(features, records), rules["terrain"]["coast"],
                                         coast.built_near(features, records))
        elif not sea.is_empty:
            gx, gy = np.meshgrid(-r + np.arange(n_cells + 1) * step, -r + np.arange(n_cells + 1) * step)
            hf.heights[shapely.contains_xy(sea, gx, gy)] = 0.0
        if opts.roads and flatten and flatten.get("enabled", True) and flatten.get("road_bench", True) and surface_routes is not None:
            avoid = [f.geom for f in features if f.kind in ("building", "water") and f.geom.area > 0]
            if levels is not None:
                avoid.extend(body["geom"] for body in levels.bodies)
            road_mask = earthworks.road_bench(hf, features, rules, surface_routes, [sea, *avoid])
        elevation = piece.datum if piece else float(hf.sample(0.0, 0.0))
        hf.heights -= elevation  # el punto elegido queda en altura 0
        if levels is not None:
            levels.shift(-elevation)
    # Trincheras y terraplenes marcados en OSM: el terreno baja o sube bajo la vía, con taludes a los lados.
    dug = {"cuttings": 0, "embankments": 0}
    if earthworks.works(features):
        dug_out = [rec["poly"].buffer(1.0) for rec in records]
        dug_out += [f.geom for f in features if f.kind == "water" and f.geom.geom_type in ("Polygon", "MultiPolygon")]
        dug = earthworks.apply(hf, features, rules, unary_union(dug_out) if dug_out else None)
    if piece:
        piece.stitch(hf)  # el relieve calza con el de los tramos vecinos ya generados

    # ---- imagen satelital y terreno, por baldosa
    imagery = Imagery(fetcher, proj, opts.imagery_url, opts.imagery_max_zoom, opts.imagery_attribution)
    resolution = max(opts.resolution, side / 32768.0)
    zoom = imagery.pick_zoom(resolution)
    materials: list[Material] = []
    nodes: list[Node] = []
    chunks: list[layers.Chunk] = []
    col = "-col" if opts.collision else ""
    chunk_len = side / n_chunks
    catalog = opts.ground != "satellite"
    tiled = opts.ground == "tiled"
    named: dict[str, int] = {}
    library = material_catalog.Catalog(fetcher, opts.textures_dir, opts.texture_size, opts.download_textures)

    def material(name: str, **kwargs) -> int:
        if name not in named:
            if name in {"Ballast", "RoadsSetts", "RoadsSlabs", "Bark"}:
                kwargs = material_catalog.complete_surface(kwargs, opts.texture_size)
            materials.append(Material(name, **kwargs))
            named[name] = len(materials) - 1
        return named[name]

    def finish(name: str) -> int:
        if name not in named:
            material(name, **detail_surfaces.finish(name, opts.texture_size))
        return named[name]

    surface_cache = {}

    def pbr(name: str, slot: str, fallback: Callable[[], dict]):
        """Material del catálogo (color, relieve y rugosidad). Devuelve (material, metros por repetición, color medio).

        Si no hay textura de catálogo, usa la generada por código que describe ``fallback``.
        """
        if name in surface_cache:
            return surface_cache[name]
        tex = library.get(slot)
        if tex is None:
            spec = fallback()
            size, mean = spec.pop("size_m", None), spec.pop("mean", None)
        else:
            spec = dict(image=tex.color, normal_image=tex.normal, orm_image=tex.orm, repeat=True, roughness=0.9)
            size, mean = tex.size_m, tex.mean
        if name not in named:
            material(name, **material_catalog.complete_surface(spec, opts.texture_size))
        surface_cache[name] = named[name], size, mean
        return surface_cache[name]

    finish_px = min(opts.texture_size, {"low": 256, "ultra": 1024}.get(opts.visual, 512))

    @functools.lru_cache(maxsize=None)
    def ground_material(name: str):
        def generated() -> dict:
            spec = ground_finish.fallback(name, finish_px)
            span = ground_finish.SPANS.get(name, 6.)
            return dict(**spec, size_m=span, mean=np.asarray(textures.GROUND_BASE[name]))

        return pbr("Ground_" + name.capitalize(), name, generated)

    def soft_ground(name: str) -> int:
        """El mismo suelo, con opacidad por vértice: para lo que se desvanece sobre el vecino (``layers.drape_soft``)."""
        solid, label = ground_material(name)[0], "Ground_" + name.capitalize() + "_soft"
        if label not in named:
            materials.append(replace(materials[solid], name=label, blend=True))
            named[label] = len(materials) - 1
        return named[label]

    seen_trees: list[np.ndarray] = []  # árboles vistos en la imagen
    sat_refs: dict[int, tuple] = {}  # imagen de referencia por baldosa, para leer el color de los techos
    roof_refs = sat_refs if catalog else {}
    # ¿Ciudad o campo? Cuenta lo construido y las calles sobre la tierra firme del área.
    open_water = unary_union([sea, *[f.geom for f in features if f.kind == "water" and f.geom.geom_type in ("Polygon", "MultiPolygon")]]).intersection(area)
    land = max(1.0, area.area - open_water.area)
    # Bajo el agua abierta el fondo se hunde: con el suelo a centímetros de la superficie, de lejos
    # la cámara no los distingue y el fondo asoma a rayas. El agua, los puentes y todo lo demás siguen leyendo `hf`.
    road_length = sum(f.geom.intersection(area).length for f in features if f.kind == "road" and f.geom.geom_type == "LineString")
    urban = sum(rec["poly"].area for rec in records) > 0.05 * land or road_length > 0.02 * land
    if rules.get("context", "auto") in ("urban", "rural"):
        urban = rules["context"] == "urban"
    # Muelles: en la ciudad, donde el agua toca suelo duro, la orilla es un muro. Desde aquí `hf` los conoce.
    quays = None
    if opts.water and levels is not None and urban and rules["quays"]["enabled"]:
        hard, soft = quay_walls.hard_and_soft(features, records, ground_class)
        quays = quay_walls.plan(levels, hf, area, hard, soft, step, features)
        if quays is not None:
            hf = quays.field
            levels.hf = hf
    # Edificios en una cuesta fuerte: en escalones, cada uno con su piso (ver layers.step_on_slope). Con el relieve
    # ya definitivo; los emblemáticos, los íconos y las partes elevadas quedan enteros.
    # El cerro bajo cada edificio se mide en el relieve suavizado: los saltos del tamaño de un edificio que traen
    # los datos de elevación en algunas ciudades no lo escalonan ni lo suben sobre una base alta.
    hills = HeightField(hf.x0, hf.y0, hf.dx, hf.dy, _gaussian_blur(hf.heights, layers.HILL_SCALE / max(hf.dx, hf.dy)))
    slope_buildings = 0
    if opts.buildings and not opts.flat and rules["buildings"].get("step_on_slopes", True):
        stepped = []
        for rec in records:
            plain = not rec.get("skip") and rec["min_height"] <= 0 and rec["feat"].kind == "building" \
                and "building:part" not in rec["feat"].tags and not rec.get("landmark") and not rec.get("iconic") \
                and not rec.get("total_height")  # fmt: skip
            steps = layers.step_on_slope(rec["poly"], hills.sample) if plain and rec["feat"].osm_id not in sites else [rec["poly"]]
            slope_buildings += len(steps) > 1
            rec["poly"] = steps[0]
            stepped += [{**rec, "poly": extra} for extra in steps[1:]]
        records += stepped
    for rec in records:
        ring = np.asarray(rec["poly"].exterior.coords)
        rise = hills.sample(ring[:, 0], ring[:, 1])
        rec["hill"] = 0.0 if opts.flat else float(rise.max() - rise.min())
    # Bocas de túnel: la zanja que baja hasta donde la vía entra bajo tierra. El terreno y los suelos se recortan ahí.
    portal_plan = None
    if opts.roads and rules["portals"]["enabled"]:
        wet_lines = [f.geom.buffer(3.0) for f in features if f.kind == "waterway" and f.geom.geom_type == "LineString"]
        no_dig = unary_union([open_water, *wet_lines]) if wet_lines or not open_water.is_empty else None
        portal_plan = tunnel_portals.plan(features, hf, piece.clip if piece else area, [rec["poly"] for rec in records], no_dig,
                                          quays.cells if quays is not None else None, rules)  # fmt: skip
    bed = HeightField(hf.x0, hf.y0, hf.dx, hf.dy, hf.heights.copy())
    if not open_water.is_empty:
        gx, gy = np.meshgrid(hf.x0 + np.arange(hf.nx) * hf.dx, hf.y0 + np.arange(hf.ny) * hf.dy)
        inner = open_water.buffer(-step)
        if not inner.is_empty:
            bed.heights[shapely.contains_xy(inner, gx, gy)] -= WATER_BED
    if quays is not None:
        bed = quay_walls.QuayField(bed, quays)
    seen_tints: dict[str, np.ndarray] = {}  # tinte de cada suelo del lugar: las matas de pasto toman el mismo tono
    ground_cover: dict[str, list] = {}  # suelo -> parches puestos sobre el terreno ("base": el suelo de todo lo demás)
    soil_rule = rules.get("soil", {})
    soil_on, soil_dry, soil_zones = False, 0.3, {"weeds": [], "sparse": [], "vacant": []}  # suelo vivo (ver mapgen.soil)
    if catalog:
        # La imagen solo se lee (a ~0,7 m por píxel basta) para saber qué suelo hay; no va al modelo.
        ref_zoom = imagery.pick_zoom(max(0.7, resolution))
        out_px = int(min(opts.max_texture, max(64, round(chunk_len / resolution))))
        px_m = chunk_len / out_px
        pad_px = int(round(24.0 / px_m))
        pad = pad_px * px_m
        ref_px = int(min(1024, max(96, round((chunk_len + 2 * pad) / 0.9))))
        osm_ground = []
        yards_to_paint = []
        catalog_tiles = {}
        for f in features:
            name = "forest" if f.kind == "wood" else ground_class(f.tags) if f.kind in ("ground", "park", "apron") else None
            if f.kind in ("landuse", "precinct", "ground") and f.geom.geom_type in ("Polygon", "MultiPolygon"):
                surface = ground_finish.terminal_material(f.tags)
                if surface and rules["harbour"]["enabled"]:
                    name = surface
                    if surface == "concrete":
                        yards_to_paint.extend((poly, ground_finish.wear(f.tags)) for poly in layers.polygons_of(f.geom))
            if name and f.geom.geom_type in ("Polygon", "MultiPolygon"):
                osm_ground.append((f.geom, name))
        if not sea.is_empty:
            osm_ground.append((sea, "sand"))  # el fondo bajo el mar
        osm_ground.sort(key=lambda item: -item[0].area)
        road_lines = [(f.geom, 9.0) for f in features if f.kind in ("road", "rail") and f.geom.geom_type == "LineString"]
        building_polys = [rec["poly"] for rec in records] + layers.polygons_of(open_water)
        refs = []
        for cy in range(n_chunks):
            for cx in range(n_chunks):
                say(0.12 + 0.25 * len(refs) / n_chunks**2, f"Leyendo el suelo {len(refs) + 1}/{n_chunks**2}")
                x0, y0 = -r + cx * chunk_len, -r + cy * chunk_len
                rect = (x0 - pad, y0 - pad, x0 + chunk_len + pad, y0 + chunk_len + pad)
                try:
                    sat = np.asarray(imagery.crop(*rect, ref_zoom, ref_px))
                except Exception:
                    sat = None
                refs.append((cx, cy, rect, sat))
        if all(sat is None for *_, sat in refs) and rules["harbour"]["enabled"]:
            # Explanadas de carga sobre suelo duro cuando no se pudo clasificar la imagen.
            # Las superficies OSM explícitas y el mar conservan prioridad.
            aprons = maritime.terminals(features)[0]
            if aprons:
                mapped_ground = unary_union([g for g, _ in osm_ground])
                for terminal in aprons:
                    osm_ground.insert(0, (terminal.difference(mapped_ground), "concrete"))
        if any(sat is None for *_, sat in refs):
            notes.append("No se pudo leer la imagen satelital en parte del área: ahí el suelo sale solo de OpenStreetMap")
        # Suelo por omisión: pavimento en ciudad; fuera de ella, el que más se ve.
        default = ground.INDEX["paved"]
        if not urban:
            counts = np.zeros(len(ground.CLASSES) + 1)
            for *_, sat in refs:
                if sat is not None:
                    seen = ground.classify_satellite(sat, urban)
                    counts += np.bincount(np.where(seen == ground.UNKNOWN, len(ground.CLASSES), seen).ravel(), minlength=len(counts))
            default = int(counts[:-1].argmax()) if counts[:-1].sum() else ground.INDEX["dirt"]
        maps = []
        samples: dict[int, list] = {}
        sat_shade = ground.SatShade()
        for cx, cy, rect, sat in refs:
            near = box(*rect)
            classes, opined, hidden, canopy, forced = ground.class_map(
                sat, *rect,
                [(g, n) for g, n in osm_ground if g.intersects(near)],
                [p for p in building_polys if p.intersects(near)],
                [(g, w) for g, w in road_lines if g.intersects(near)],
                urban, default,
            )  # fmt: skip
            maps.append((classes, hidden, forced))
            if sat is not None:
                sat_shade.add(sat, hidden, rect)
            if canopy.any():
                # Árboles que se ven en la imagen y OSM no trae: se plantan después, solo dentro de la baldosa.
                spots = ground.trees_from_canopy(canopy, *rect, 9.0 if urban else 7.0, np.random.default_rng(opts.seed + cy * n_chunks + cx))
                x0, y0 = -r + cx * chunk_len, -r + cy * chunk_len
                inside = (spots[:, 0] >= x0) & (spots[:, 0] < x0 + chunk_len) & (spots[:, 1] >= y0) & (spots[:, 1] < y0 + chunk_len)
                seen_trees.append(spots[inside])
            if sat is not None:
                sat_refs[cy * n_chunks + cx] = (sat, rect)
                for index in np.unique(classes):
                    picked = sat[(classes == index) & opined]
                    if len(picked) > 50:
                        samples.setdefault(int(index), []).append(picked[:: max(1, len(picked) // 4000)].astype(np.float32))
        tones = ground.local_tones(samples)
        ground_stats = np.zeros(len(ground.CLASSES))
        for classes, hidden, _ in maps:
            inner = int(round(pad / (chunk_len + 2 * pad) * classes.shape[1]))
            view = (slice(inner, classes.shape[0] - inner), slice(inner, classes.shape[1] - inner))
            ground_stats += np.bincount(classes[view][~hidden[view]], minlength=len(ground.CLASSES))  # solo el suelo a la vista
        # El suelo más común es la base del terreno; los demás van encima, como parches.
        base_class = int(ground_stats.argmax()) if ground_stats.sum() else default
        seen_colour = {index: np.median(np.concatenate(parts), axis=0) for index, parts in samples.items() if parts}

        def ground_tint(index: int, mean) -> np.ndarray | None:
            """Tinte que lleva la textura hacia el tono que se ve en el lugar (solo suelos naturales).

            Desde el satélite todo se ve más oscuro y apagado (atmósfera, sombras de árboles y edificios): el tinte
            solo acerca el tono, sin oscurecer más de un cuarto ni torcer un canal mucho más que los otros."""
            if ground.CLASSES[index] not in ground.NATURAL or index not in seen_colour or mean is None:
                return None
            tint = material_catalog.tint_towards(seen_colour[index], mean, 0.7)
            is_grass = ground.CLASSES[index] == "grass"
            level = float(tint @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32))
            tint = tint / max(level, 1e-3) * max(level, 0.75)
            centre = float(tint.mean())
            tint = np.clip(centre + np.clip(tint - centre, -0.08, 0.08), 0.0, 1.0).astype(np.float32)
            if is_grass:
                seen_tints["grass"] = tint
            return tint

        overlay_cell = max(step * 2, 6.0)
        if rules["terrain"].get("satellite_shade", True):
            for index, colour in seen_colour.items():
                sat_shade.set_reference(ground.CLASSES[index], colour)
            layers.GROUND_SHADE = sat_shade
        soil_on = bool(soil_rule.get("enabled", True))
        if soil_on:
            # Sequedad del pasto: el clima del lugar (con lo que se ve en el suelo) y el mes, si se fijó.
            seen_now = {ground.CLASSES[i]: float(v / max(1.0, ground_stats.sum())) for i, v in enumerate(ground_stats) if v > 0}
            soil_code = climate.classify(opts.lat, opts.lon, elevation, {"surfaces": seen_now, "urban": urban}, opts.climate).code
            soil_dry = soil.dryness(soil_code, opts.lat, int(rules.get("atmosphere", {}).get("month", 0) or 0))
            # Donde la imagen ve pasto, su color manda: un pasto que se ve verde está regado aunque el clima sea seco.
            seen_dry = soil.seen_dryness(seen_colour.get(ground.INDEX["grass"]))
            soil_grass_dry = soil_dry if seen_dry is None else 0.35 * soil_dry + 0.65 * seen_dry
            layers.GROUND_SHADE = soil.Tone(soil_grass_dry, layers.GROUND_SHADE)

            def areas_of(pick):
                return unary_union([f.geom for f in features if f.kind in ("ground", "park") and f.geom.geom_type in ("Polygon", "MultiPolygon") and pick(f.tags)])

            soil_watered = areas_of(soil.irrigated) if urban else None
            soil_vacant = areas_of(soil.vacant) if soil_rule.get("vacant", True) else shapely.Polygon()
            yards = areas_of(lambda t: t.get("landuse") == "railway")
            if not yards.is_empty and soil_rule.get("vacant", True):
                # Área ferroviaria lejos de los rieles: maleza, no ripio limpio (junto al balasto ya la pone ``trackside``).
                rails_near = [f.geom.buffer(4.0) for f in features if f.kind == "rail" and f.geom.intersects(yards)]
                soil_vacant = unary_union([soil_vacant, yards.difference(unary_union(rails_near)) if rails_near else yards])
    groups = {}
    block = min(3, int(1200 / chunk_len))
    for cy in range(n_chunks):
        for cx in range(n_chunks):
            done = len(chunks) / n_chunks**2
            x0, y0 = -r + cx * chunk_len, -r + cy * chunk_len
            if catalog:
                say(0.38 + 0.14 * done, f"Pintando el suelo {len(chunks) + 1}/{n_chunks**2}")
                classes, hidden, forced = maps[len(chunks)]
            if tiled:
                base_mat, base_size, base_mean = ground_material(ground.CLASSES[base_class])
                chunk = layers.Chunk(cx, cy, x0, y0, x0 + chunk_len, y0 + chunk_len, base_mat)
                chunk.uv_size = base_size
                chunks.append(chunk)
                mesh = layers.build_terrain(bed, chunk, cx * cells, (cx + 1) * cells, cy * cells, (cy + 1) * cells, ground_tint(base_class, base_mean),
                                            ground.CLASSES[base_class], quays=quays, portals=portal_plan)  # fmt: skip
                nodes.append(Node(f"Terrain_{chunk.name}{col}", [(mesh, chunk.material)]))
                # Parches de los otros suelos: primero las áreas de OSM (borde exacto), después lo leído en la imagen.
                cell_box = box(x0, y0, x0 + chunk_len, y0 + chunk_len)
                rect = (x0 - pad, y0 - pad, x0 + chunk_len + pad, y0 + chunk_len + pad)
                patches: dict[int, list] = {}
                seen_parts: dict[int, list] = {}  # lo que salió de la imagen y no de OSM
                claimed = []
                for geom, name in reversed(osm_ground):  # de la más chica a la más grande: la chica queda encima
                    if not geom.intersects(cell_box):
                        continue
                    part = geom.intersection(cell_box)
                    if claimed:
                        part = part.difference(unary_union(claimed))
                    claimed.append(geom.intersection(cell_box))
                    if not part.is_empty and ground.INDEX[name] != base_class and geom is not sea:
                        patches.setdefault(ground.INDEX[name], []).append(part)
                taken = unary_union(claimed) if claimed else None
                for index in np.unique(classes):
                    if int(index) == base_class:
                        continue
                    found = ground.regions((classes == index) & ~forced, *rect)
                    if found is None:
                        continue
                    found = found.intersection(cell_box)
                    if taken is not None:
                        found = found.difference(taken)
                    if not found.is_empty:
                        patches.setdefault(int(index), []).append(found)
                        seen_parts.setdefault(int(index), []).append(found)
                if soil_on and soil_rule.get("edges", True) and patches:
                    # Bordes graduales e irregulares entre suelos naturales (ver ``mapgen.soil``).
                    patches = {i: [g] for i, g in soil.soften(patches, ground.CLASSES, float(soil_rule.get("warp_m", 0.55)),
                                                              {i: unary_union(p) for i, p in seen_parts.items()}).items()}  # fmt: skip
                for index, parts in patches.items():
                    ground_cover.setdefault(ground.CLASSES[index], []).extend(parts)
                ground_cover.setdefault("base", [ground.CLASSES[base_class]])
                prims = []
                fringe_m = float(soil_rule.get("fringe_m", 1.6)) if soil_on and soil_rule.get("edges", True) else 0.0
                whole = {i: unary_union(p) for i, p in patches.items()}
                order = soil.stacking(whole, ground.CLASSES)
                no_soil = [g for g in (quays.water if quays is not None else None, portal_plan.hole if portal_plan is not None else None) if g is not None]
                for index, parts in sorted(patches.items()):
                    mat, size_m, mean = ground_material(ground.CLASSES[index])
                    patch_mesh = MeshBuilder()
                    patch = unary_union(parts)
                    if quays is not None:  # junto a un muelle el suelo termina en el canto: no baja al fondo del agua
                        patch = patch.difference(quays.water)
                    if portal_plan is not None:
                        patch = patch.difference(portal_plan.hole)
                    layers.drape(patch_mesh, patch, bed, bounds, overlay_cell, 0.025, size_m, ground_tint(index, mean), ground.CLASSES[index])
                    if not patch_mesh.empty:
                        prims.append((patch_mesh, mat))
                    if fringe_m > 0 and ground.CLASSES[index] in soil.SOFT:
                        # Se desvanece sobre lo que tiene debajo; lo de más arriba (el pavimento, un parche más chico) no se pisa.
                        edge_mesh = MeshBuilder()
                        above = unary_union([whole[i] for i in order[: order.index(index)]] + no_soil)
                        layers.drape_soft(edge_mesh, patch, bed, cell_box.bounds, overlay_cell, 0.035, size_m, ground_tint(index, mean),
                                          ground.CLASSES[index], fringe_m, above)  # fmt: skip
                        if not edge_mesh.empty:
                            prims.append((edge_mesh, soft_ground(ground.CLASSES[index])))
                if soil_on:
                    # Pasto seco, matas sobre la tierra y maleza en los sitios eriazos: manchones encima del suelo.
                    merged = {i: unary_union(p) for i, p in patches.items()}
                    grass_z, watered_z, dirt_z, empty_z = soil.chunk_zones(merged, ground.CLASSES, ground.CLASSES[base_class], cell_box,
                                                                           {i: unary_union(p) for i, p in seen_parts.items()},
                                                                           soil_watered, soil_vacant, urban)  # fmt: skip
                    extra = soil.overlays(grass_z if soil_rule.get("dry_grass", True) else None, watered_z,
                                          dirt_z if soil_rule.get("sparse_grass", True) else None, empty_z, soil_dry, urban, soil_grass_dry)  # fmt: skip
                    for name, geom in sorted(extra.items()):
                        if quays is not None:
                            geom = geom.difference(quays.water)
                        if portal_plan is not None:
                            geom = geom.difference(portal_plan.hole)
                        mat, size_m, mean = ground_material(name)
                        over_mesh = MeshBuilder()
                        tint = soil.dry_tint(mean) if name == "scrub" else ground_tint(ground.INDEX[name], mean)
                        # Ralos: se ve el suelo entre las matas, y el borde se pierde.
                        hard = unary_union([g for i, g in whole.items() if ground.CLASSES[i] not in soil.SOFT] + no_soil)
                        layers.drape_soft(over_mesh, geom, bed, cell_box.bounds, overlay_cell, 0.04, size_m, tint, name, soil.OVERLAY_FADE, hard, alpha=0.8)
                        if not over_mesh.empty:
                            prims.append((over_mesh, soft_ground(name)))
                    if not empty_z.is_empty:
                        soil_zones["vacant"].append(empty_z)
                    if "scrub" in extra:
                        soil_zones["weeds"].append(extra["scrub"])
                    if "grass" in extra:
                        soil_zones["sparse"].append(extra["grass"])
                if prims:
                    nodes.append(Node(f"Ground_{chunk.name}", prims))
                continue
            if catalog:
                origin = (int(round((x0 + r) / px_m)) - pad_px, int(round((r - y0 - chunk_len) / px_m)) - pad_px)
                for index in np.unique(classes):
                    name = ground.CLASSES[index]
                    if name not in catalog_tiles:
                        catalog_tiles[name] = ground_finish.catalog_tile(name, library, px_m)
                img = ground.paint(classes, out_px + 2 * pad_px, origin, tones,
                                   rough=0.6 if soil_on and soil_rule.get("edges", True) else 0.0,
                                   tiles=catalog_tiles, pixel=px_m, dry=soil_grass_dry if soil_on else 0.)
                img = img.crop((pad_px, pad_px, pad_px + out_px, pad_px + out_px))
                rect = (x0, y0, x0 + chunk_len, y0 + chunk_len)
                for yard, yard_wear in yards_to_paint:
                    if yard.intersects(box(*rect)):
                        ground_finish.yard(img, yard, rect, enhanced, classes, pad_px, yard_wear)
                materials.append(Material(f"Ground_{cx}_{cy}", image=_jpeg(img, 93 if enhanced else 88), roughness=0.95))
            else:
                say(0.12 + 0.4 * done, f"Imagen satelital {len(chunks) + 1}/{n_chunks**2} (zoom {zoom})")
                try:
                    img = imagery.crop(x0, y0, x0 + chunk_len, y0 + chunk_len, zoom, opts.max_texture)
                    if opts.buildings:
                        thumb = img.copy()
                        thumb.thumbnail((512, 512))
                        roof_refs[cy * n_chunks + cx] = (np.asarray(thumb.convert("RGB")), (x0, y0, x0 + chunk_len, y0 + chunk_len))
                except FetchError:
                    img = Image.new("RGB", (256, 256), (110, 112, 104))
                    if not any("imagen satelital" in note for note in notes):
                        notes.append("No se pudo descargar la imagen satelital en parte del área: esas baldosas quedaron en gris")
                materials.append(Material(f"Satellite_{cx}_{cy}", image=_jpeg(img), roughness=0.95))
            chunk = layers.Chunk(cx, cy, x0, y0, x0 + chunk_len, y0 + chunk_len, len(materials) - 1)
            chunks.append(chunk)
            mesh = layers.build_terrain(bed, chunk, cx * cells, (cx + 1) * cells, cy * cells, (cy + 1) * cells, quays=quays, portals=portal_plan)
            prims = [(mesh, chunk.material)]
            if catalog:
                finishes = ("concrete", "paved", "grass", "gravel", "dirt", "rock")
                fringes = []
                prims = ground_finish.detail_faces(mesh, chunk.material, classes, pad_px, img,
                                                   ground_material, finishes,
                                                   lambda m, n: fringes.append((m, soft_ground(n))))
                if fringes:
                    nodes.append(Node(f"GroundFade_{chunk.name}", fringes))
                if block > 1 and n_chunks > 1 and not opts.tiles and not piece:
                    prims = ground_finish.batch(prims, chunk.material, groups, cx, cy, block)
            if prims:
                nodes.append(Node(f"Terrain_{chunk.name}{col}", prims))
    for (bx, by, mat), part in groups.items():
        nodes.append(Node(f"Terrain_detail_{bx}_{by}_{mat}{col}", [(part, mat)]))
    layers.GROUND_SHADE = None

    # ---- clima: decide la vegetación sin etiquetar y el techo normal de las casas
    tagged_trees: dict[str, float] = {}
    for f in features:
        if f.kind in ("tree", "tree_row", "wood") and f.geom.intersects(area):
            found = props.tagged_species(f.tags)
            for name in ("conifer", "broadleaf") if found == "mixed" else (found,) if found else ():
                tagged_trees[name] = tagged_trees.get(name, 0) + (0.5 if found == "mixed" else 1)
    seen_surfaces = {ground.CLASSES[i]: float(v / max(1.0, ground_stats.sum())) for i, v in enumerate(ground_stats) if v > 0} if catalog else {}
    veg = climate.classify(opts.lat, opts.lon, elevation, {"surfaces": seen_surfaces, "tagged": tagged_trees, "urban": urban}, opts.climate)

    def seen_at(xy: np.ndarray) -> np.ndarray | None:
        """Color de la imagen de referencia en cada punto (x, y); ``None`` si no hay imagen."""
        out = []
        for x, y in np.asarray(xy, dtype=float).reshape(-1, 2):
            ref = sat_refs.get(chunk_of(x, y))
            if ref is None:
                continue
            sat, (rx0, ry0, rx1, ry1) = ref
            px = min(sat.shape[1] - 1, max(0, int((x - rx0) / (rx1 - rx0) * sat.shape[1])))
            py = min(sat.shape[0] - 1, max(0, int((ry1 - y) / (ry1 - ry0) * sat.shape[0])))
            out.append(sat[py, px])
        return np.asarray(out, dtype=np.float32) if out else None

    def looks_unpaved(line) -> bool | None:
        """¿Se ve de ripio o tierra? El asfalto es oscuro y gris; el ripio, claro o terroso."""
        clipped = line.intersection(area)
        if clipped.is_empty or clipped.length < 8:
            return None
        colours = seen_at([clipped.interpolate(d).coords[0] for d in np.arange(2.0, clipped.length, 5.0)])
        if colours is None or len(colours) < 3:
            return None
        r, g, b = np.median(colours, axis=0)
        lum = (r + g + b) / 3
        return bool(lum >= 125 or (r > b * 1.15 and lum >= 95))

    def roof_seen(poly) -> np.ndarray | None:
        """Color del techo visto desde arriba: mediana de la imagen de referencia dentro de la planta."""
        ref = roof_refs.get(chunk_of(poly.centroid.x, poly.centroid.y))
        if ref is None:
            return None
        sat, (rx0, ry0, rx1, ry1) = ref
        inner = poly.buffer(-1.0)
        inner = poly if inner.is_empty else inner
        bx0, by0, bx1, by1 = inner.bounds
        gx, gy = np.meshgrid(np.linspace(bx0, bx1, 9), np.linspace(by0, by1, 9))
        keep = shapely.contains_xy(inner, gx, gy)
        if not keep.any():
            point = inner.representative_point()
            gx, gy, keep = np.array([point.x]), np.array([point.y]), np.array([True])
        x, y = gx[keep], gy[keep]
        inside = (x >= rx0) & (x < rx1) & (y > ry0) & (y <= ry1)
        if not inside.all():
            return None  # no repetir píxeles del borde sobre otra baldosa
        px = ((x - rx0) / (rx1 - rx0) * sat.shape[1]).astype(int)
        py = ((ry1 - y) / (ry1 - ry0) * sat.shape[0]).astype(int)
        indices = np.unique(py * sat.shape[1] + px)
        return roof_styles.observed_colour(sat.reshape(-1, 3)[indices], direct=not catalog)

    def chunk_of(x: float, y: float) -> int:
        cx = min(n_chunks - 1, max(0, int((x + r) / chunk_len)))
        cy = min(n_chunks - 1, max(0, int((y + r) / chunk_len)))
        return cy * n_chunks + cx

    stats = {"slope_buildings": slope_buildings, "buildings": 0, "landmarks": 0, "landmarks_with_reference_colour": 0, "buildings_with_photo_colour": 0,
             "buildings_from_ml": 0, "photos": 0, "roads": 0, "trees": 0, "trees_from_imagery": 0, "furniture": 0, "bridges": 0, "barriers": 0, "lights": 0}  # fmt: skip
    if dug["cuttings"] or dug["embankments"]:
        stats.update(cuttings=dug["cuttings"], embankments=dug["embankments"])
    if coast_stats.get("coast_lowered_m"):
        stats.update(coast_stats)

    # ---- grafitis y manchas de uso (ver ``mapgen.grime``): se juntan aquí y se escriben al final
    grime_site = grime.Site(features, hf, rules, urban, opts.seed) if rules["grime"]["enabled"] else None
    ages = None  # edad de los edificios para su desgaste (ver ``mapgen.weathering``)

    # ---- edificios: el color desde fotos y luego las mallas
    if not opts.buildings:
        records = []
    footprints = [rec["poly"] for rec in records]
    solids, city_report = {}, None
    if opts.city_model and records:
        from . import citymodel

        # Protect independently emitted parts. A consolidated parent can use a validated solid.
        parts_tree = shapely.STRtree([f.geom for f in building_features if f.kind == "building_part"])
        for rec in records:
            feat = rec["feat"]
            rec["protected_site"] = feat.osm_id in sites or (
                feat.kind == "building" and len(parts_tree.query(feat.geom, predicate="covers")) >= 2)
        solids, city_report = citymodel.load(opts.city_model, records, proj, area, hf)
        if not solids:
            notes.append("Modelo 3D externo sin coincidencias válidas. Se conserva la generación habitual.")
        solid_rows = {row["source_id"]: row for row in city_report["objects"] if row["status"] == "matched"}
        for index, solid in solids.items():
            records[index]["height"] = solid.height

    used_photos: list = []
    photo_audit = []
    used_logos: list = []
    if records and opts.landmarks and opts.facade_details and icon_rules.get("enabled", True) and icon_rules.get("malls", True):
        district = mall_district.District(features, records, rules, osm, proj)
    store_profiles = None
    if opts.photos and records:
        from .store_profiles import Profiles
        store_profiles = Profiles(records)
        say(0.54, "Buscando fotos de calle")
        token = opts.mapillary_token or os.environ.get("MAPILLARY_TOKEN") or None
        try:
            strips = fuel_evidence.collectors(records)
            def observe_profile(index, photo, hit, z, rgb):
                if district and district.sites:
                    district.views.observe(index, photo, hit, z, rgb)
                store_profiles.sample(index, photo, np.asarray(hit), z, rgb)

            found, used_photos, photo_notes = photos.colours_from_photos(
                fetcher, proj, geo_box, footprints, [rec["height"] for rec in records], token, opts.max_photos,
                lambda f, m: say(0.54 + 0.1 * f, m),
                audit=photo_audit, coverage=opts.photo_coverage, bases=[rec["min_height"] for rec in records],
                wallless={i for i, rec in enumerate(records) if rec["feat"].tags.get("wall") == "no"
                          or rec["feat"].tags.get("building") in ("roof", "carport", "canopy")},
                visible=strips or None,
                observer=observe_profile if store_profiles.walls or (district and district.sites) else None,
                **({"office_indices": {j for j, rec in enumerate(records) if rec["feat"].osm_id in sites}} if sites else {}),
                supplement=lambda candidates, selected, slots: hospital_rhythm.supplement(records, candidates, selected, slots),
                panorama_targets=[r["poly"] for r in records if opts.facade_details and r.get("architecture") and r["architecture"].kind == "hospital"],
                prepare_tracks=casas_identity.sequence_tracks if housing else None,
            )  # fmt: skip
            notes += photo_notes
            for strip in strips.values():
                strip.apply()
            for index, info in found.items():
                rec = records[index]
                if id(rec["feat"]) in housing and opts.facade_details and opts.front_yards and opts.barriers:
                    rec["house_candidates"] = info.get("candidate_photo_ids", [])
                    if info.get("colour") is not None:
                        rec["house_luma"] = float((info["colour"] ** (1/2.2)) @ [.30, .59, .11])
                else:
                    rec["photo"] = info
            if opts.facade_details:
                funnel = hospital_rhythm.assign(records, used_photos, fetcher)
                if funnel:
                    stats["hospital_funnel"] = funnel
        except Exception as exc:  # las fotos son un extra: sin ellas el modelo sale igual
            notes.append(f"No se pudo usar fotos de calle: {exc}")
        stats["photos"] = len(used_photos)

    if marks:
        say(0.65, "Leyendo fotos de referencia")
        notes += landmarks.colours_from_references(fetcher, marks)

    if records:
        say(0.66, "Construyendo edificios")

        def facade_material(style: str, floodlit: bool = False, variant: int = 0, night: int = 0, *, lod2=False) -> int:
            make, _, _, roughness, metallic = textures.FACADE_STYLES[style]
            floodlit = floodlit and opts.night_lights
            night = night if opts.night_lights and not floodlit else 0
            name = ("CityModel_" if lod2 else "") + "Facade_" + style.capitalize() + (f"_{variant + 1}" if variant else "") + ("_Lit" if floodlit else "") + ("_N2" if night else "")
            if name in named:
                return named[name]
            if opts.facade_details:
                # Con relieve: el vidrio brilla y el muro no, y cada hueco tiene su sombra.
                sheet = facades.VARIANTS[style][variant]() if style in facades.VARIANTS else facades.from_plain(make(), rough=roughness)
                image, relief = sheet.color, dict(normal_image=sheet.normal, orm_image=sheet.orm)
                roughness, metallic = 1.0, 1.0  # los da la textura
                transmit = sheet.light  # de noche: qué deja pasar cada vidrio (interior, cortinas)
            else:
                image, relief, transmit = make(), {}, None
            glow = {}
            if opts.night_lights:
                lit_share, light = textures.NIGHT_WINDOWS.get(style, (0.42, "warm"))
                # Cada estilo tiene dos patrones de ventanas encendidas: dos vecinos iguales no se ven idénticos.
                windows = textures.window_glow(image, len(named) + 7919 * night, lit_share, light, transmit)
                # Un edificio emblemático se ve iluminado con focos: toda la fachada brilla un poco, cálida.
                glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=textures.floodlit(image, windows) if floodlit else windows)
            return material(name, image=image, repeat=True, roughness=roughness, metallic=metallic, **relief, **glow)

        def ground_floor_material(kind: str, bars: bool = True, gate: bool = True) -> int:
            name = {"office": "Facade_Lobby", "house": "Facade_Ground_House", "house_shutters": "Facade_Ground_House_2"}.get(kind, "Facade_Ground")
            if kind != "office":  # variantes del primer piso (ver mapgen.groundfloor): sin rejas, sin portón pintado
                name += ("" if bars else "_Open") + ("" if gate or kind == "residential" else "_NoGate")
            if name not in named:
                sheet = facades.ground_floor(kind, bars=bars, gate=gate)
                return material(name, image=sheet.color, normal_image=sheet.normal, orm_image=sheet.orm, repeat=True, roughness=1.0, metallic=1.0)
            return named[name]

        def shopfront_material(closed: bool = False) -> int:
            if "Facade_Shopfront" + ("_Closed" if closed else "") in named:
                return named["Facade_Shopfront" + ("_Closed" if closed else "")]
            if opts.facade_details:
                # Vitrinas con relieve y un tablero liso arriba, donde van los letreros con el nombre de cada local.
                # ``closed``: la misma fila con cortinas metálicas bajadas (ver mapgen.groundfloor).
                sheet, lit = facades.shopfront(closed)
                glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=lit, emissive_strength=1.6) if opts.night_lights else {}
                return material("Facade_Shopfront" + ("_Closed" if closed else ""), image=sheet.color, normal_image=sheet.normal, orm_image=sheet.orm, repeat=True,
                                roughness=1.0, metallic=1.0, **glow)  # fmt: skip
            glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=textures.shopfront_glow(), emissive_strength=1.6) if opts.night_lights else {}
            return material("Facade_Shopfront", image=textures.facade_shopfront(), repeat=True, roughness=0.5, **glow)

        def blind_material(style: str) -> int:
            kind = "brick" if style == "brick" else "plaster"
            name = "Facade_Blind" + ("_Brick" if kind == "brick" else "")
            if name not in named:
                sheet = facades.blind_wall(kind)
                return material(name, image=sheet.color, normal_image=sheet.normal, orm_image=sheet.orm, repeat=True, roughness=1.0, metallic=1.0)
            return named[name]

        def party_walls(number: int, poly):
            """Prueba de muro medianero para el edificio ``number``: sus vecinos pegados, de cierto tamaño."""
            if not opts.facade_details or records[number]["feat"].kind != "building":
                return None
            near = []
            own_part = "building:part" in records[number]["feat"].tags
            for j in footprint_tree.query(poly.buffer(layers.PARTY_TOLERANCE)):
                other = records[int(j)]
                if own_part and "building:part" in other["feat"].tags:
                    continue  # dos partes del mismo edificio: lo que asoma de una sobre la otra es fachada, no medianero
                # Un techo sobre la vereda (portal, cobertizo) o un cuerpo en altura no tapa el muro: no cuenta.
                grounded = other["min_height"] <= 0 and other["feat"].tags.get("building") not in ("roof", "carport", "canopy")
                if int(j) != number and other["feat"].kind == "building" and grounded and other["poly"].area >= 30.0 and other["height"] >= 3.5:
                    near.append(other["poly"])
            return layers.party_wall_test(near, poly)

        # Lo público a lo que puede dar una vitrina o una puerta: calles, sendas y plazas (no túneles).
        public_ways = [f.geom for f in features if f.kind == "road" and f.tags.get("tunnel") not in ("yes", "building_passage")]
        public_space = unary_union(public_ways).buffer(1.0) if public_ways else None
        if public_space is not None:
            shapely.prepare(public_space)

        def street_front(number: int, poly, blind):
            """Muros de la planta baja que no dan a la calle (patio, fondo) ni son medianeros: ahí no va vitrina."""
            others = [records[int(j)]["poly"] for j in footprint_tree.query(poly.buffer(layers.STREET_REACH)) if int(j) != number
                      and records[int(j)]["min_height"] <= 0 and records[int(j)]["feat"].kind == "building"]  # fmt: skip
            back = layers.street_front_test(poly, public_space, others)
            if back is None or blind is None:
                return back
            return lambda a, b: back(a, b) and not blind(a, b)

        # Comercio a la calle: lo dice el edificio, o un punto de comercio dibujado dentro de él.
        # Los puntos con nombre no pasan por ``parse_osm`` (no son geometría del mapa): se leen de la respuesta misma.
        shop_nodes, anchor_areas = [], []
        for el in osm.get("elements", []):
            if el.get("type") == "node" and "lat" in el and groundfloor.street_trade(el.get("tags") or {}):
                px, py = proj.to_local(el["lat"], el["lon"])
                shop_nodes.append(Feature("shop", Point(float(px), float(py)), el["tags"], int(el.get("id", 0))))
            elif el.get("type") == "way" and el.get("geometry") and brands.is_anchor(el.get("tags") or {}) and not (el.get("tags") or {}).get("building"):
                # Tienda ancla dibujada como área dentro de un centro comercial: cuenta su centro.
                lat = sum(g["lat"] for g in el["geometry"]) / len(el["geometry"])
                lon = sum(g["lon"] for g in el["geometry"]) / len(el["geometry"])
                px, py = proj.to_local(lat, lon)
                anchor_areas.append(Feature("shop", Point(float(px), float(py)), el["tags"], int(el.get("id", 0))))
        shop_points = [f.geom for f in shop_nodes]
        with_shop = {i for i, rec in enumerate(records) if layers.is_retail(rec["feat"].tags)}
        if shop_points and opts.roof_details:
            hit_pt, hit_rec = shapely.STRtree(footprints).query(shop_points, predicate="dwithin", distance=1.5)
            with_shop.update(int(i) for i in hit_rec)
        footprint_tree = shapely.STRtree(footprints)
        mall_entries = {}
        if opts.landmarks and icon_rules.get("enabled", True) and icon_rules.get("malls", True):
            mall_entries = mall_access.plan(records, features, fetcher, osm, geo_box, proj,
                                            district.excluded if district else None)
        apartment_sites = None

        # Primer piso (ver mapgen.groundfloor): calles importantes, suelo comercial, accesos vehiculares y rejas del país.
        ground_rules = groundfloor.settings(rules)
        ground_on = bool(ground_rules["enabled"]) and opts.facade_details
        ground_ctx: dict = {}
        if ground_on:
            major_ways = [f.geom for f in features if f.kind == "road" and f.tags.get("highway") in groundfloor.MAJOR_STREETS
                          and f.tags.get("tunnel") not in ("yes", "building_passage")]  # fmt: skip
            ground_ctx["major"] = unary_union(major_ways).buffer(1.0) if major_ways else None
            zones = [f.geom for f in features if f.kind == "landuse" and f.tags.get("landuse") in groundfloor.COMMERCIAL_LANDUSE]
            ground_ctx["zone"] = unary_union(zones) if zones else None
            for key in ("major", "zone"):
                if ground_ctx[key] is not None:
                    shapely.prepare(ground_ctx[key])
            drives = [f.geom for f in features if f.kind == "road" and f.tags.get("highway") == "service" and f.tags.get("service") == "driveway"]
            ground_ctx["drives"] = drives
            ground_ctx["drive_tree"] = shapely.STRtree(drives) if drives else None
            ground_ctx["bars"] = groundfloor.bars_share(rules)
            ground_ctx["garages"] = 0

        def ground_neighbours(number: int, poly) -> list:
            return [records[int(j)]["poly"] for j in footprint_tree.query(poly.buffer(groundfloor.FRONT_REACH)) if int(j) != number
                    and records[int(j)]["min_height"] <= 0 and records[int(j)]["feat"].kind == "building"]  # fmt: skip

        def ground_becomes_shop(number: int, feat, poly, style: str, floors: int) -> bool:
            """¿Un edificio sin local en OSM tiene igual vitrinas? Uso mixto o departamentos en suelo comercial, frente a una avenida."""
            if not ground_on or ground_ctx.get("major") is None:
                return False
            in_zone = ground_ctx["zone"] is not None and ground_ctx["zone"].contains(poly.representative_point())
            if not groundfloor.mixed_use(feat.tags) and not (in_zone and floors >= 3):
                return False
            if not ground_ctx["major"].intersects(poly.buffer(groundfloor.FRONT_REACH)):
                return False
            walls = groundfloor.facing_walls(poly, ground_ctx["major"], ground_neighbours(number, poly))
            fronts = any(w[2] for w in walls)
            return groundfloor.ground_use(feat.tags, style, floors, feat.osm_id, fronts_major=fronts, commercial_zone=in_zone, rules=ground_rules) == "shop"

        # Los detalles a escala del tren se concentran en las caras que dan al trazado.
        rail_faces = {}
        mall_parts = set()
        if opts.facade_details and opts.landmarks and surface_routes is not None and icon_rules.get("enabled", True):
            for i, rec in enumerate(records):
                lm = rec.get("landmark")
                poly = rec["poly"]
                campus = lm is not None and lm.category == "education" and poly.area >= 750
                tags = rec["feat"].tags
                # Un ala alta del mall puede ser lo único visible sobre el zócalo.
                part = ("building:part" in tags and lm is not None and lm.category == "mall"
                        and lm.tags.get("shop") == "mall" and poly.area >= 1500 and rec["height"] >= 12
                        and not tags.get("parking") and not tags.get("amenity") and icon_rules.get("malls", True))
                if not (part or campus or (rec.get("iconic") == "mall" and poly.area >= 6000)):
                    continue
                if rec["min_height"] > 0 or rec.get("skip") or ("building:part" in tags and not part):
                    continue
                faces = frontages.facing(poly, surface_routes, party_walls(i, poly), retail=not campus)
                if faces:
                    rail_faces[i] = faces
                    if part:
                        mall_parts.add(i)

        # Letreros: un local con nombre (punto dentro del edificio, o el edificio mismo) lleva el suyo sobre la vitrina.
        shop_signs: dict[int, list] = {}
        sign_material = logo_material = None
        sign_tags: dict[int, dict] = {}
        brand_band: dict[int, tuple] = {}  # edificio -> color de su marca
        sign_area = opts.piece.clip if opts.piece else area
        if opts.urban_details and int(rules["shop_signs"]["max"]) > 0:
            wanted = []
            named_points = shop_nodes + anchor_areas
            anchors_per_mall: dict[int, int] = {}

            def big_store(j: int) -> bool:
                # Centro comercial, o un edificio grande de una sola tienda (supermercado, gran tienda, cine).
                return records[j].get("iconic") == "mall" or (records[j]["poly"].area >= brands.BIG_STORE_AREA and records[j]["min_height"] <= 0)
            if named_points:
                hit_pt, hit_rec = footprint_tree.query([f.geom for f in named_points], predicate="dwithin", distance=1.5)
                # Un punto entre dos edificios vecinos va solo al más cercano (si no, el letrero sale dos veces).
                closest: dict[int, tuple[float, int]] = {}
                for i, j in zip(hit_pt, hit_rec):
                    d = footprints[int(j)].distance(named_points[int(i)].geom)
                    if big_store(int(j)) and brands.is_anchor(named_points[int(i)].tags):
                        d -= 1000.0  # una tienda ancla es del centro comercial, aunque caiga en un edificio de adentro
                    if int(i) not in closest or d < closest[int(i)][0]:
                        closest[int(i)] = (d, int(j))
                for i, (_, j) in sorted(closest.items(), key=lambda h: _hash(named_points[h[0]].osm_id, 41)):
                    f = named_points[int(i)]
                    # Las tiendas ancla de un centro comercial tienen su letrero grande afuera, aunque estén adentro.
                    anchor = big_store(int(j)) and brands.is_anchor(f.tags)
                    if anchor and anchors_per_mall.get(int(j), 0) < brands.MAX_ANCHORS:
                        anchors_per_mall[int(j)] = anchors_per_mall.get(int(j), 0) + 1
                        wanted.append((int(j), f.geom, f.tags, f.osm_id, True))
                    # Un local al fondo de una galería no tiene letrero a la calle.
                    elif int(i) < len(shop_nodes) and footprints[int(j)].exterior.distance(f.geom) <= 8.0:
                        wanted.append((int(j), f.geom, f.tags, f.osm_id, False))
            with_point = {w[0] for w in wanted if not w[4]}
            wanted += [(i, None, rec["feat"].tags, rec["feat"].osm_id, False) for i, rec in enumerate(records)
                       if (i not in with_point or rec.get("iconic") in ("mall", "supermarket")) and layers.is_retail(rec["feat"].tags)]  # fmt: skip
            for i in sorted(mall_parts):
                lm = records[i]["landmark"]
                # Una tienda en el interior no sustituye al nombre del conjunto.
                if lm.name and not layers.is_retail(records[i]["feat"].tags):
                    wanted.append((i, None, lm.tags, records[i]["feat"].osm_id, False))
            # Un centro comercial dibujado como recinto (sus edificios aparte): su nombre va en el edificio más grande.
            biggest: dict[int, int] = {}
            for i, rec in enumerate(records):
                lm = rec.get("landmark")
                if rec.get("iconic") == "mall" and lm is not None and lm.name and (lm.inherited or rec["feat"].tags.get("name") != lm.name):
                    k = id(lm)
                    if k not in biggest or rec["poly"].area > records[biggest[k]]["poly"].area:
                        biggest[k] = i
            for i in biggest.values():
                lm = records[i]["landmark"]
                tags = dict(lm.tags or {}) | {"name": lm.name} | ({"wikidata": lm.wikidata} if lm.wikidata else {})
                wanted.append((i, None, tags, records[i]["feat"].osm_id, False))
            # Instituciones (universidad, hospital, municipio, museo, hotel): su logo en el edificio más grande del recinto.
            inst_owners: dict[str, tuple[int, dict]] = {}
            if rules["shop_signs"].get("logos", True) and rules["shop_signs"].get("institutions", True):
                for i, rec in enumerate(records):
                    lm = rec.get("landmark")
                    if lm is None or lm.category not in brands.INSTITUTIONS or rec["min_height"] > 0 or rec["poly"].area < 400.0:
                        continue
                    inst_owner = lm.owner_tags if lm.inherited and lm.owner_tags else (lm.tags or rec["feat"].tags)
                    inst_key = inst_owner.get("name") or lm.name
                    if inst_key and (inst_key not in inst_owners or rec["poly"].area > records[inst_owners[inst_key][0]]["poly"].area):
                        inst_owners[inst_key] = (i, inst_owner)
                inst_owners = dict(sorted(inst_owners.items(), key=lambda kv: -records[kv[1][0]]["poly"].area)[: brands.MAX_INSTITUTIONS])
            institution_qid: dict[str, str] = {}
            if inst_owners:
                inst_unknown = {inst_key: brands.name_candidates(inst_owner) for inst_key, (_, inst_owner) in inst_owners.items()
                           if not brands.qids_of(inst_owner, ("brand:wikidata", "operator:wikidata", "wikidata"))}  # fmt: skip
                if inst_unknown:
                    say(0.6, "Buscando instituciones en Wikidata")
                    try:
                        inst_hits = brands.resolve_names(fetcher, {c for inst_cands in inst_unknown.values() for c in inst_cands}, rules.get("country", ""))
                    except (FetchError, OSError, ValueError):
                        inst_hits = {}
                    for inst_key, inst_cands in inst_unknown.items():
                        for c in inst_cands:  # el más largo que calza: «Inacap Santiago Sur» antes que «Inacap»
                            if c in inst_hits:
                                institution_qid[inst_key] = inst_hits[c]
                                break
                for k, (inst_key, (i, inst_owner)) in enumerate(inst_owners.items()):
                    inst_qids = brands.qids_of(inst_owner, ("brand:wikidata", "operator:wikidata", "wikidata")) or ([institution_qid[inst_key]] if inst_key in institution_qid else [])
                    if inst_qids:
                        wanted.append((i, None, {"name": inst_key, "brand:wikidata": ";".join(inst_qids)}, -(k + 1), False))
            # Un nombre corto explícito en el propio edificio permite identificar la
            # institución sin conexión. Nunca rotular todos los edificios del recinto.
            if rules["shop_signs"].get("institutions", True):
                assigned = {j for j, _, _, oid, _ in wanted if oid < 0}
                for j in rail_faces:
                    feat = records[j]["feat"]
                    label = feat.tags.get("operator:short_name")
                    if label and j not in assigned and j not in mall_parts and records[j].get("iconic") != "mall":
                        wanted.append((j, None, {"name": label}, -(brands.MAX_INSTITUTIONS + j + 1), False))
            # Logos de marca (Wikidata P154): del local, o del centro comercial y su operador.
            logos: dict[str, brands.Logo] = {}
            logo_catalog, branch_ids = {}, {}
            if rules["shop_signs"].get("logos", True):
                branch_ids = brands.branch_ids(w[2] for w in wanted)
                try:
                    logo_catalog = brands.local_logos(rules["shop_signs"]["catalog"], country)
                except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
                    notes.append(f"Catálogo de marcas inválido: {exc}")
                asks = set()
                for j, _, tags, _, _ in wanted:
                    if brands.branch_logo(tags, branch_ids, logo_catalog, {}) is not None:
                        continue
                    asks.update(brands.qids_of(tags, ("brand:wikidata",)))
                for rec in records:
                    if rec.get("iconic") == "mall":
                        asks.update(brands.qids_of(rec["feat"].tags))
                        if rec.get("landmark") is not None and rec["landmark"].wikidata:
                            asks.add(rec["landmark"].wikidata)
                if asks:
                    say(0.6, "Buscando logos de marcas")
                    try:
                        logos = brands.fetch_logos(fetcher, asks)
                    except (FetchError, OSError, ValueError) as exc:
                        notes.append(f"No se pudieron leer los logos de marcas: {exc}")

                if country and rules["shop_signs"].get("branch_photos", True):
                    try:
                        from . import branch_photos
                    except ImportError:
                        pass  # optional recognition dependencies
                    else:
                        searches = branch_photos.fill(fetcher, (w[2] for w in wanted), country, branch_ids, logo_catalog, logos)
                        if searches:
                            stats["branch_photos"] = searches

            def logo_for(tags, lm=None, keys=("brand:wikidata",)):
                shared = brands.branch_logo(tags, branch_ids, logo_catalog, logos)
                if shared is not None:
                    return shared
                if len(brands.qids_of(tags, ("brand:wikidata",))) > 1:
                    return None
                for q in brands.qids_of(tags, keys) + ([lm.wikidata] if lm is not None and lm.wikidata else []):
                    if q in logos:
                        return logos[q]
                return None

            texts, seeds = [], []
            for j, point, tags, osm_id, anchor in sorted(wanted, key=lambda w: _hash(w[3], 41)):
                own = records[j]["feat"].osm_id == osm_id
                logo = logo_for(tags, records[j].get("landmark") if own else None,
                                ("brand:wikidata", "operator:wikidata", "wikidata") if own else ("brand:wikidata",))  # fmt: skip
                if own and records[j].get("iconic") == "supermarket" and supermarkets.qualified_name(tags):
                    logo = None
                text = streetlife.sign_text(tags) or streetlife.sign_icon(tags)  # sin nombre: el dibujo de su rubro
                if osm_id < 0 and logo is None and j in rail_faces:
                    text = streetlife.sign_text({"name": records[j]["feat"].tags.get("operator:short_name")})
                elif osm_id < 0 and logo is None:
                    continue  # una institución sin logo no lleva un letrero inventado
                if (text is None and logo is None) or len(texts) >= int(rules["shop_signs"]["max"]):
                    continue
                trade = tags.get("shop") or tags.get("amenity") or ""
                shop_signs.setdefault(j, []).append((point, len(texts), osm_id, trade, logo, anchor))
                sign_tags[osm_id] = tags
                texts.append(text or "")
                seen_sign = (records[j].get("photo") or {}).get("sign_colour") if logo is None else None
                # El color del letrero que se ve en las fotos de la planta baja, si lo hay.
                if seen_sign is None and own and records[j].get("iconic") == "supermarket":
                    seen_sign = layers.parse_colour(tags.get("mapgen:store:accent"))
                seeds.append(tuple(float(c) for c in seen_sign) if seen_sign is not None else int(_hash(osm_id, 43) * 1000))
                if logo is not None:
                    logo.users.append(osm_id)
            if district:
                district.labels(mall_entries, texts, seeds, int(rules["shop_signs"]["max"]))
            if texts:
                sheet, sheet_glow = streetlife.sign_atlas(texts, seeds)
                glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=sheet_glow, emissive_strength=0.9) if opts.night_lights else {}
                sign_material = material("ShopSigns", image=sheet, image_mime="image/png", roughness=0.6, **glow)
            # Edificio de una sola marca (su propia etiqueta, o el edificio grande de una tienda ancla): franja de su color.
            if rules["shop_signs"].get("brand_bands", True):
                brand_marks_in: dict[int, dict] = {}  # edificio -> marcas con logo que tiene (la suya y las de adentro)
                for j, _, tags, osm_id, anchor in wanted:
                    if records[j].get("iconic") != "mall" and osm_id != records[j]["feat"].osm_id:
                        brand_found = logo_for(tags)
                        # Un local sin logo también cuenta: el edificio deja de ser de una sola marca.
                        brand_marks_in.setdefault(j, {})[id(brand_found) if brand_found is not None else f"local {osm_id}"] = brand_found
                for j, rec in enumerate(records):
                    if rec.get("iconic") != "mall" and (brand_found := logo_for(rec["feat"].tags)) is not None:
                        brand_marks_in.setdefault(j, {})[id(brand_found)] = brand_found
                for j, brand_marks in brand_marks_in.items():
                    if len(brand_marks) != 1:
                        continue  # varias marcas en un edificio: ninguna se queda con la fachada
                    logo = next(iter(brand_marks.values()))
                    if logo is None:
                        continue
                    is_whole = layers.is_retail(records[j]["feat"].tags) or any(w[0] == j and w[4] for w in wanted)
                    if is_whole:
                        colour_of = brands.brand_colour(logo.image)
                        if colour_of is not None:
                            brand_band[j] = colour_of
            used_logos = [l for l in logos.values() if l.users]
            used_logos.extend(item for group in logo_catalog.values() for item in group if item.users)
            if used_logos:
                sheet, sheet_glow = brands.atlas(used_logos)
                glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=sheet_glow, emissive_strength=0.9) if opts.night_lights else {}
                logo_material = material("BrandLogos", image=sheet, image_mime="image/png", roughness=0.5, **glow)
            road_lines = unary_union([f.geom for f in features if f.kind == "road"]) if shop_signs else None
        details = {"shopfronts": 0, "parapets": 0, "rooftop_units": 0, "beacons": 0, "floodlit": 0, "pitched_roofs": 0,
                   "ground_floors": 0, "cornices": 0, "balconies": 0, "roof_extras": 0, "chimneys": 0, "shop_signs": 0, "awnings": 0, "party_walls": 0, "eaves": 0, "ridges": 0}  # fmt: skip

        builders: dict[tuple[int, int], MeshBuilder] = {}
        trims: dict[tuple[int, int], MeshBuilder] = {}  # molduras y balcones: sin colisión y fuera de la vista lejana

        def builder(chunk_index: int, mat: int) -> MeshBuilder:
            return builders.setdefault((chunk_index, mat), MeshBuilder())

        def trim(chunk_index: int, mat: int) -> MeshBuilder:
            return trims.setdefault((chunk_index, mat), MeshBuilder())

        fuel_labels = fuel_site.Lettering(records)
        grounds_index = None
        public_entries = public_facades.entrances(osm, proj) if opts.facade_details else None
        temple_context = None
        temple_part_doors = {}
        if opts.facade_details and opts.landmarks and icon_rules.get("temples", True):
            from . import temple_access
            temple_part_doors = temple_access.part_nodes(features, records, proj)
        roads_for_icons: list = []
        icon_rows: list = []
        brand_rows: list = []  # letreros con logo: dónde quedaron y hacia dónde miran

        totem_done: set = set()
        totem_lines: list = []

        def totem_streets():
            """Las calles por donde pasa la gente (no los pasillos de un estacionamiento ni las veredas)."""
            if not totem_lines:
                main = [f.geom for f in features if f.kind == "road" and f.tags.get("highway") in TOTEM_STREETS]
                totem_lines.append(unary_union(main) if main else None)
            return totem_lines[0]

        def brand_row(logo, kind_, centre, out, z0, wide, tall, shop_id, tags):
            brand_rows.append({"kind": kind_, "name": tags.get("brand") or tags.get("name", ""), "wikidata": logo.qid or None, "logo": logo.file, "source": "photo" if logo.photograph else "catalog" if logo.local else "commons",
                               "osm_id": shop_id, "x": round(float(centre[0]), 1), "y": round(float(centre[1]), 1),
                               "z": round(float(z0), 1), "width": round(float(wide), 1), "height": round(float(tall), 1),
                               "facing": round(float(np.degrees(np.arctan2(out[0], out[1])) % 360.0), 1)})  # fmt: skip

        retail_context = None

        def road_point(poly):
            """Punto de la calle más cercana al edificio (para saber dónde está su frente), o ``None``."""
            if not roads_for_icons:
                roads_for_icons.append(unary_union([f.geom for f in features if f.kind == "road"]) if any(f.kind == "road" for f in features) else None)
            lines = roads_for_icons[0]
            if lines is None or lines.is_empty:
                return None
            near = nearest_points(lines, poly.centroid)[0]
            return (near.x, near.y) if poly.centroid.distance(near) <= 80.0 else None

        def add_icon_pieces(pieces, home: int, kind: str) -> None:
            """Agrega las piezas de un edificio icónico a las mallas del modelo (las grandes, con colisión)."""
            glow = {}
            if opts.night_lights:
                glow = dict(emissive=(0.75, 0.85, 1.0), emissive_strength=1.6) if kind == "skyscraper" else dict(emissive=(1.0, 0.78, 0.5), emissive_strength=0.8)
            targets = (
                (pieces.solid, lambda: builder(home, material("Iconic", roughness=0.75))),
                (pieces.metal, lambda: builder(home, material("IconicMetal", roughness=0.35, metallic=0.85))),
                (pieces.glass, lambda: trim(home, material("CrownLights" if kind == "skyscraper" else "IconicGlass", roughness=0.2, metallic=0.1, **glow))),
                (pieces.paint, lambda: trim(home, material("RoofPaint", roughness=0.85))),
                (pieces.trim, lambda: trim(home, material("BuildingTrim", roughness=0.85))),
            )
            for mesh, target in targets:
                if not mesh.empty:
                    pos, nrm, uv, col, idx = mesh.arrays()
                    target().add(pos, nrm, idx, uv, col)
            for key, n in pieces.counts.items():
                details[key] = details.get(key, 0) + n

        def clear_of_buildings(own: int):
            """¿Está libre el punto? Un balcón no se pone contra el edificio de al lado."""
            def free(x: float, y: float) -> bool:
                return all(int(i) == own for i in footprint_tree.query(Point(x, y), predicate="intersects"))
            return free

        def chunk_at(x: float, y: float) -> int:
            cx = min(n_chunks - 1, max(0, int((x + r) / chunk_len)))
            cy = min(n_chunks - 1, max(0, int((y + r) / chunk_len)))
            return cy * n_chunks + cx

        def add_garages(number: int, rec: dict, poly, home: int, ref: float, top_free: float, blind, bay: float) -> None:
            """Portones de garaje donde llega un acceso vehicular (o, sin accesos en el mapa, en algunas casas): una
            sola lámina compartida para todos (ver mapgen.groundfloor)."""
            feat = rec["feat"]
            tree, drives = ground_ctx["drive_tree"], []
            near = False
            if tree is not None:
                drives = [ground_ctx["drives"][int(j)] for j in tree.query(poly.buffer(groundfloor.DRIVEWAY_REACH))]
                near = len(tree.query(poly.buffer(150.0))) > 0  # el barrio tiene accesos dibujados: no se inventan
            own_garage = feat.tags.get("building") in groundfloor.GARAGE_BUILDINGS
            fallback = 1.0 if own_garage else (0.0 if near else float(ground_rules["garage_share"]))
            if not drives and fallback <= 0:
                return
            walls = groundfloor.wall_fronts(poly, public_space, None, ground_neighbours(number, poly))
            spots = groundfloor.garage_spots(poly, walls, drives, feat.osm_id, row=feat.tags.get("building") == "garages", fallback=fallback, closed=blind,
                                               bay=bay if rec.get("ground_kind") else None)  # fmt: skip
            if not spots:
                return
            if "GarageDoors" not in named:
                sheet = facades.garage_doors()
                material("GarageDoors", image=sheet.color, normal_image=sheet.normal, orm_image=sheet.orm, roughness=1.0, metallic=1.0)
            doors = trim(home, named["GarageDoors"])
            kind = groundfloor.garage_style(feat.osm_id)
            tint = np.full(3, 0.86 + 0.14 * _hash(feat.osm_id, 71), dtype=np.float32)
            for centre, along, out, wide in spots:
                if ground_ctx["garages"] >= int(ground_rules["max_garages"]):
                    break
                ends = np.array([centre - along * wide / 2, centre, centre + along * wide / 2])
                z0 = float(np.min(hf.sample(ends[:, 0], ends[:, 1])))
                z0 = max(z0, ref - 1.0)
                tall = min(groundfloor.GARAGE_HEIGHT, top_free - 0.25 - z0)
                if tall < 1.8 or not sign_area.contains(Point(*centre)):
                    continue
                groundfloor.add_garage_door(doors, centre, along, out, wide, z0, tall, kind, tint)
                if grime_site is not None:
                    grime_site.openings.append(LineString(ends))
                ground_ctx["garages"] += 1
                details["garage_doors"] = details.get("garage_doors", 0) + 1

        def add_shop_awnings(number: int, feat, poly, home: int, shop_low: float, wall_base: float, blind) -> None:
            """Toldos de colores sobre vitrinas de locales sin letrero, solo en los muros a la calle (no al patio)."""
            walls = groundfloor.wall_fronts(poly, public_space, None, ground_neighbours(number, poly))
            if blind is not None:
                walls = [(a, b, "back" if blind(a, b) else f) for a, b, f in walls]
            trade = feat.tags.get("shop") or feat.tags.get("amenity") or ""
            share = float(ground_rules["awnings"]) * (2.0 if trade in streetlife.AWNING_TRADES else 1.0)
            for centre, along, out, wide in groundfloor.awning_spots(walls, feat.osm_id, min(1.0, share), layers.SHOPFRONT_BAY):
                if not sign_area.contains(Point(*centre)):
                    continue
                ends = np.array([centre - along * wide / 2, centre, centre + along * wide / 2])
                zg = float(np.min(hf.sample(ends[:, 0], ends[:, 1])))
                z = layers.place_in_span(shop_low + streetlife.SIGN_BASE, shop_low, wall_base, layers.shop_span(shop_low, wall_base, zg))
                seed = feat.osm_id * 7 + int(round(centre[0] * 10 + centre[1]))
                tone = streetlife.AWNING_COLOURS[int(_hash(seed, 53) * len(streetlife.AWNING_COLOURS))]
                cloth = trim(home, finish(detail_surfaces.CLOTH))
                streetlife.add_awning(cloth, centre, along, out, wide, z - 0.06, tone, _hash(seed, 59) < 0.5)
                details["awnings"] += 1
                details["shop_awnings"] = details.get("shop_awnings", 0) + 1

        default_roofs = dict(rules["buildings"]["default_roofs"])
        house_roof = veg.profile["house_roof"] if rules["buildings"].get("roofs_by_climate", True) else None
        if house_roof:
            # El techo normal de una casa depende del clima: plano en el desierto cálido, empinado donde nieva.
            for kind in layers.HOUSE_KINDS:
                if kind in default_roofs and (house_roof == "flat" or default_roofs[kind] == "hipped"):
                    default_roofs[kind] = house_roof
        pitch = 40.0 if house_roof == "gabled" else 25.0 if house_roof == "hipped" else layers.TILE_PITCH
        wall_tones = wallcolour.assign([(k, rec["feat"].osm_id, rec["feat"].tags, rec["poly"], rec["height"]) for k, rec in enumerate(records)
                                        if not rec.get("skip")], veg.code, roof_seen if catalog else None) \
            if rules["buildings"].get("colours_by_region", True) else {}  # fmt: skip
        # Edad de cada edificio (OSM, o su tipo y la de los vecinos) para el desgaste de la fachada (mapgen.weathering).
        ages = weathering.Ages([(rec["feat"].osm_id, rec["feat"].tags, rec["poly"]) for rec in records if not rec.get("skip")]) \
            if rules["grime"].get("weathering", True) else None  # fmt: skip
        weather = weathering.weather(veg.code)
        # Azoteas: estanques, equipos y antenas como copias de modelos compartidos (ver mapgen.rooftops), sin
        # pisar los paneles solares ni los mástiles que OSM ya pone sobre los techos.
        roof_prefs = rules["buildings"].get("rooftops", {})
        roof_gear = rooftops.RoofGear(int(roof_prefs.get("max_per_tile", rooftops.MAX_PER_TILE))) if opts.roof_details and opts.facade_details else None
        roof_panels, roof_masts = [], []
        if roof_gear is not None and opts.urban_details and rules["details"]["enabled"] and rules["details"]["osm"]:
            try:
                for f in city_details():
                    if f.kind == "solar" and f.geom.geom_type == "Polygon":
                        roof_panels.append(f.geom)
                    elif f.geom.geom_type == "Point" and f.tags.get("man_made") in ("mast", "communications_tower", "tower", "flagpole"):
                        roof_masts.append(f.geom)
            except Exception:  # sin detalles de OSM los techos se llenan igual
                pass
        panel_tree = shapely.STRtree(roof_panels) if roof_panels else None
        mast_tree = shapely.STRtree(roof_masts) if roof_masts else None
        roof_climate = veg.summary().get("climate")  # para variar forma y material de los techos sin dato (mapgen.roofs)
        office_names = {r["feat"].osm_id: r["feat"].tags["name"] for r in records
                        if r["feat"].osm_id in sites and r["feat"].tags.get("name")}
        if office_names:
            sheet, _ = streetlife.sign_atlas(list(office_names.values()), [(0.03, 0.045, 0.05)] * len(office_names))
            office_sign = material("OfficeEntry", image=sheet, image_mime="image/png")
        for number, rec in enumerate(records):
            if rec.get("skip"):
                continue
            feat, poly, height, min_height = rec["feat"], rec["poly"], rec["height"], rec["min_height"]
            # Un techo suelto sin altura mínima en OSM es una losa delgada sobre lo más alto del suelo que cubre.
            open_roof = feat.tags.get("building") in layers.OPEN_ROOFS and min_height > 0 \
                and not feat.tags.get("min_height") and not feat.tags.get("building:min_level")
            open_roof = open_roof or rec.get("hospital_cover", False)
            if rec.get("fuel") and min_height > 0:
                open_roof = True
            else:
                height = max(height, min_height + (layers.ROOF_SLAB if open_roof else 2.0))
            lm = rec.get("landmark")
            ring = np.asarray(rec.get("apartment_base", poly).exterior.coords)
            ring_z = hf.sample(ring[:, 0], ring[:, 1])
            ref = float(ring_z.max()) if open_roof else layers.floor_level(ring_z, rec.get("hill"))
            if rec.get("iconic") == "supermarket":
                if retail_context is None:
                    retail_context = supermarkets.Context(osm, proj, features)
                if wall := store_front.observation(poly, feat.tags):
                    a, axis, normal, length = wall
                    ref = float(hf.sample(*(a + axis * length / 2 + normal * .5)))
                elif min_height <= 0:
                    ref = retail_context.entry_level(feat.osm_id, hf, ref)
            top = ref + height if open_roof else max(ref + height, float(ring_z.max()) + 2.0)
            base = ref + min_height if min_height > 0 else float(ring_z.min()) - 0.5
            style = layers.facade_style(feat.tags, height)
            photo = rec.get("photo")
            if photo and photo["glass"] and height >= 15 and style == "residential":
                style = "office"
            if lm:
                style = landmarks.facade_style(lm, feat.tags, style)
                if opts.facade_details:
                    style = facade_types.landmark_style(lm, feat.tags, style)
            elif landmarks.material_style(feat.tags):
                style = landmarks.material_style(feat.tags)
            elif opts.facade_details:  # sin material en OSM: ladrillo o hormigón a la vista según tipo y año (ver mapgen.facade_types)
                style = facade_types.pick_style(feat.tags, height, feat.osm_id, style, photo.get("colour") if photo else None)
            apartment = opts.facade_details and residential.eligible(feat.tags) and not rec.get("iconic") and (
                not lm or bool(feat.tags.get("mapgen:gallery_faces")))
            # Keep the selected facade independent of the roof profile computed below.
            facade_profile = None
            if opts.facade_details and (not lm or apartment):
                facade_profile = facade_types.PROFILES.get(feat.tags.get("mapgen:facade"))
                if facade_profile:
                    details["reference_facades"] = details.get("reference_facades", 0) + 1
                elif not rec.get("iconic") and not open_roof and style in ("residential", "office", "brick", "concrete"):
                    choice = regional_facades.choose(feat.tags, feat.osm_id, rules["country"], veg.code, photo)
                    if choice:
                        facade_profile = facade_types.PROFILES[choice]
                        counts = details.setdefault("regional_facades", {})
                        counts[choice] = counts.get(choice, 0) + 1
                if facade_profile:
                    style = facade_profile[0]
            office_finish = offices.finish(feat.tags, photo) if opts.facade_details and not lm and not facade_profile and not apartment else None
            if office_finish is not None:
                style = "office"
            rec["style"] = style
            colour = layers.building_colour(feat.tags, feat.osm_id, style)
            if style == "brick":
                colour = np.array([0.50, 0.22, 0.15], dtype=np.float32) * (0.85 + 0.3 * _hash(feat.osm_id, 4))
            elif style in ("concrete", "metal", "wood"):  # la textura trae el color del material; solo varía el tono
                colour = np.full(3, 0.88 + 0.12 * _hash(feat.osm_id, 4), dtype=np.float32)
            tagged = feat.tags.get("building:colour") or feat.tags.get("building:color")
            rec["colour_source"] = "osm" if tagged else "paleta"
            if not tagged and number in wall_tones and style not in wallcolour.KEEP_STYLES:  # material, clima y vecinos
                colour, rec["colour_source"] = wall_tones[number]
            if tagged:
                colour = layers.building_colour(feat.tags, feat.osm_id, style)
            elif style not in ("office", "concrete", "metal", "wood"):  # esos llevan el color de su material
                if lm and lm.colour is not None:
                    colour, rec["colour_source"] = lm.colour.astype(np.float32), "foto de referencia"
                elif photo and photo.get("colour") is not None:
                    colour, rec["colour_source"] = photo["colour"].astype(np.float32), "fotos de calle"
                    stats["buildings_with_photo_colour"] += 1
                # Sin material en OSM, un muro del color del ladrillo visto en fotos se dibuja de ladrillo.
                if not facade_profile and style in photos.BRICK_STYLES and not feat.tags.get("building:material") and rec["colour_source"] not in ("paleta", "material") \
                        and photos.looks_like_brick(colour):  # fmt: skip
                    style = rec["style"] = "brick"
                    stats["brick_from_photos"] = stats.get("brick_from_photos", 0) + 1
            wear = None
            if ages is not None:  # desgaste por edad y clima; el color visto en fotos ya viene gastado
                glassy = bool(photo and photo["glass"]) or style == "office"
                age = ages.estimate(feat.osm_id, feat.tags, poly, style, height, glassy)
                wear = weathering.wear(age, style, weather, special=bool(lm or rec.get("iconic")), glass=glassy)
                rec["year"] = age.year
                if rec["colour_source"] not in ("fotos de calle", "foto de referencia"):
                    colour = weathering.fade(colour, wear)
            home = chunk_at(poly.centroid.x, poly.centroid.y)
            route = rec.get("architecture") or architecture.classify(feat.tags, poly)
            routes = stats.setdefault("architecture", {})
            # Emit verified geometry before procedural envelope planners.
            if number in solids:
                solid = solids[number]
                solid_ring = np.asarray(solid.footprint.exterior.coords)
                floor = float(hf.sample(solid_ring[:, 0], solid_ring[:, 1]).min())
                facade = None
                module = None
                if opts.facade_details and feat.tags.get("window") != "no":
                    _, bay, level, _, _ = textures.FACADE_STYLES[style]
                    module = facade_types.measured_module(feat.tags, bay, level)
                    variant = 0
                    if not lm and style in facades.VARIANTS:
                        floors = max(1, round(solid.height / module[1]))
                        variant = facade_profile[1] if facade_profile else facade_types.pick_variant(
                            style, feat.tags, height, floors, feat.osm_id, photo)
                    facade = builder(home, facade_material(style, variant=variant, lod2=True))
                textured = citymodel.emit(solid, floor, builder(home, material("CityModelWalls")),
                                          builder(home, material("CityModelRoofs")), colour,
                                          facade=facade, module=module, blind=party_walls(number, solid.footprint))
                solid_rows[solid.identifier].update(facade="procedural" if textured else "plain",
                                                    facade_triangles=textured, windows_measured=False)
                # A footprint box up to the ridge could occlude visible space above the eaves.
                rec.update(top=floor + solid.height, rise=0., ref=floor, roof="lod2", volume="lod2")
                stats["buildings"] += 1
                routes[route.kind] = routes.get(route.kind, 0) + 1
                continue
            routes[route.kind] = routes.get(route.kind, 0) + 1
            site = sites.get(feat.osm_id)
            if site and feat.kind == "building" and not min_height:
                sign = uv = None
                if feat.osm_id in office_names:
                    sign = trim(home, office_sign)
                    uv = streetlife.sign_uv(list(office_names).index(feat.osm_id), len(office_names))
                info = office_sites.build(site, feat, base, ref, hf.sample,
                                          builder(home, material("VolumeConcrete")), builder(home, facade_material("office")),
                                          trim(home, material("BuildingTrim", roughness=.85)), sign, uv, photo)
                stats.setdefault("office_sites", []).append(info)
                rec.update(top=ref + max(height, site.sections[-1][1]), rise=0., ref=ref, volume="office_site")
                stats["buildings"] += 1
                continue
            mass = massings.get(id(feat.geom))
            if mass:
                centre, u, v, _, _ = roof_styles.axes(poly, feat.tags, "flat")

                def terrace_finish(tags):
                    kind = roof_styles.tagged_material(tags, False) or roof_styles.tagged_material(feat.tags, False) or "flat"
                    roof_mat, size, mean = pbr("Roof_" + kind.capitalize(), "roof_" + kind,
                                               lambda: roof_styles.generated_material(kind))

                    def terrace_uv(points):
                        offset = points[:, :2] - centre
                        return np.stack([offset @ u, offset @ v], axis=1) / size

                    tint = layers.parse_colour(tags.get("roof:colour") or feat.tags.get("roof:colour"))
                    if tint is None:
                        tint = ground.roof_tint(None, kind) if mean is None else np.ones(3, dtype=np.float32)
                    return builder(home, roof_mat), terrace_uv, tint

                roof_mesh, terrace_uv, tint = terrace_finish(feat.tags)
                variant = 0
                shared = layers.parse_colour(mass.wall_colour)
                if not tagged and shared is not None:
                    colour = shared
                    rec["colour_source"] = "osm_parts"
                    # A warm light wall cannot be represented by tinting the dark glass sheet.
                    if (style == "office" and opts.facade_details and not photo and not facade_profile
                            and not feat.tags.get("building:material") and not feat.tags.get("building:facade:material")
                            and min(shared) > .2 and shared[0] > 1.15 * shared[2]):
                        variant = facades.CLADDING_VARIANT
                massing.build(mass, feat, base, ref, builder(home, facade_material(style, variant=variant)),
                              roof_mesh, style, colour, terrace_uv, tint, terrace_finish)
                report = mass.report(feat.osm_id)
                report["estimated_cladding"] = bool(variant)
                report["guardrail_posts"] = 0
                if mass.lookout and opts.roof_details:
                    report["guardrail_posts"] = massing_roofs.guardrail(
                        trim(home, material("BuildingTrim", roughness=.85)),
                        mass.lookout.footprint, ref + mass.lookout.top)
                report["estimated_guardrail"] = bool(report["guardrail_posts"])
                rec.update(top=ref + mass.bands[-1].top, rise=0., ref=ref, volume="massing")
                stats.setdefault("massing", []).append(report)
                stats["buildings"] += 1
                continue
            airport_kind = airside.classify(feat.tags)
            if airport_kind and not min_height and feat.tags.get("roof:shape", "flat") in ("flat", "gabled", "hipped", "skillion"):
                mat = material("AirportSkin", roughness=.58)
                relief = trim(home, mat) if opts.facade_details and opts.visual != "low" else None
                airside.building(builder(home, mat), relief, poly, airport_kind, base, top, feat.tags, aprons)
                counts = stats.setdefault("airport_buildings", {})
                counts[airport_kind] = counts.get(airport_kind, 0) + 1
                stats["buildings"] += 1
                continue
            if rec.get("estimated_steps"):
                stats.setdefault("massing", []).append(dict(id=feat.osm_id, source="estimated_style"))
            if id(feat) in stone_parts and poly.equals(feat.geom) and min_height == stone_parts[id(feat)][1]:
                owner, low, high = stone_parts[id(feat)]
                parent = wings.get(id(owner), owner)
                survey = surveys.get(id(parent))
                first_part = id(owner) not in datums
                if first_part:
                    edge = np.asarray(owner.geom.exterior.coords)
                    datums[id(owner)] = layers.floor_level(hf.sample(edge[:, 0], edge[:, 1]))
                datum = datums[id(owner)]
                # Mantener el PBR declarado de la cubierta sin texturizar muros ni duplicar tapas.
                cap_finish = roof_styles.tagged_material(feat.tags, feat.tags.get("roof:shape") == "pyramidal")
                cap_mesh = MeshBuilder() if cap_finish else None
                masonry = landmark_forms.monument(
                    feat.geom, feat.tags, owner, datum, low, high, colour, openings.get(id(feat)),
                    caps.get(id(feat)), float(ring_z.min()), roof_mesh=cap_mesh,
                )
                if masonry.counts:
                    if cap_mesh is not None and not cap_mesh.empty:
                        roof_mat, size, _ = pbr("Roof_" + cap_finish.capitalize(), "roof_" + cap_finish,
                                                lambda: roof_styles.generated_material(cap_finish))
                        centre, u, v, _, _ = roof_styles.axes(poly, feat.tags, "flat")
                        pos, nrm, _, tint, idx = cap_mesh.arrays()
                        uv = (pos[:, :2] - centre) @ np.stack([u, v], axis=1) / size
                        builder(home, roof_mat).add(pos, nrm, idx, uv, tint)
                    if first_part:
                        stats.setdefault("landmark_evidence", []).append({
                            "osm_id": owner.osm_id, "source": "osm_parts", "geometry_confidence": "mapped_intervals",
                            "appearance": "registered" if survey and id(owner) in registered and "registered" in survey.get("panels", {}) else "reviewed_samples" if survey and "mesh" in survey else "estimated"})
                    if id(feat) in openings:
                        masonry.count("support_constrained_spans")
                    coarse = opts.visual == "low"
                    if survey and "mesh" in survey:
                        if id(owner) in registered and "registered" in survey.get("panels", {}):
                            landmark_views.decorate(masonry, owner, datum, survey, registered[id(owner)], first_part, coarse)
                        else:
                            landmark_context.classical(masonry, owner, feat.geom, datum, low, high, survey, coarse)
                        mesh = survey["mesh"]
                        if not mesh.empty:
                            pos, nrm, uv, panel_colour, idx = mesh.arrays()
                            trim(home, material(f"Survey_{parent.osm_id}", image=survey["image"])).add(pos, nrm, idx, uv, panel_colour)
                            survey["mesh"] = MeshBuilder()
                        survey["used"] = True
                    elif first_part and owner.tags.get("historic") == "city_gate" and id(owner) in registered:
                        landmark_views.vaults(masonry, owner, datum, registered[id(owner)], np.asarray(colour))
                    if first_part and owner is parent:
                        if opts.barriers:
                            landmark_context.forecourt(owner, features, hf.sample, masonry, coarse)
                        if fetched_details:
                            sculpture = landmark_context.crown(owner, fetched_details[0], datum, masonry, survey, proj, fetcher)
                            if sculpture is not None:
                                fetched_details[0].remove(sculpture)
                    add_icon_pieces(masonry, home, "arch")
                    rec.update(top=datum + high, height=high, rise=0.0, ref=datum, iconic="arch")
                    stats["buildings"] += 1
                    continue
            volume = feat.tags.get("mapgen:volume")
            if volume:
                spec = rules["buildings"]["volumes"].get(volume)
                if spec is not None and "envelope" in spec:
                    try:
                        if route.preserve or rec.get("iconic") in ("mall", "supermarket", "stadium"):
                            raise ValueError("Conservar la huella y el uso cartografiado")
                        if not any(layers.parse_length(feat.tags.get(key)) for key in ("height", "building:height")):
                            raise ValueError("Falta altura medida")
                        solid = volumes.envelope(poly, base, top, spec)
                    except ValueError:
                        stats["photo_fallback"] = stats.get("photo_fallback", 0) + 1
                        spec = None
                    else:
                        mat = material("Elevation_" + volume, image=volumes.atlas(spec), image_mime="image/png")
                        pieces = [(solid, mat)]
                elif spec is not None:
                    solid, glass = volumes.build(poly, base, top, spec)
                    if "VolumeGlass" not in named:
                        material("VolumeGlass", image=volumes.panel(), image_mime="image/png", roughness=.19, metallic=.38)
                    pieces = [(solid, material("VolumeConcrete")), (glass, named["VolumeGlass"])]
                if spec is not None:
                    for mesh, mat in pieces:
                        pos, normals, uv, colours, indices = mesh.arrays()
                        builder(home, mat).add(pos, normals, indices, uv, colours)
                    rec.update(top=top, rise=0., ref=ref, volume=volume)
                    stats["buildings"] += 1
                    stats["volume_buildings"] = stats.get("volume_buildings", 0) + 1
                    continue
            if rec.get("iconic") == "stadium":
                stadium_tags = {**(lm.tags if lm and lm.tags else {}), **feat.tags}
                bowl = bowls.get(id(feat)) if poly.interiors else None
                fixtures = landmark_forms.equipment(poly, fetched_details[0] if fetched_details else [])
                lights = stadium_tags.get("lit") != "no" and not any(f.kind == "tower" for f in fixtures)
                survey = surveys.get(id(feat))
                if survey is None and bowl and opts.facade_details and not min_height:
                    survey = landmark_context.bowl_profile(poly, stadium_tags, features, top-ref)
                entrance = landmark_context.entrance(poly, survey, features)
                rim = ref + (top-ref)*survey["rim"] if entrance else top
                pieces = iconic.stadium(poly, ref, rim, stadium_tags, rec.get("pitch_edge"), lights=lights, details=bowl,
                                        low_detail=opts.visual == "low", gallery=bool(entrance), sample=hf.sample)
                if fixtures:
                    landmark_forms.install(pieces, poly, fixtures, ref, rim, opts.visual == "low", hf.sample)
                    used = {id(f) for f in fixtures}
                    fetched_details[0] = [f for f in fetched_details[0] if id(f) not in used]
                if pieces.counts:  # las graderías reemplazan al techo; el muro de afuera es hormigón sin ventanas
                    style = "industrial"
                    _, bay_width, level_height, _, _ = textures.FACADE_STYLES[style]
                    if entrance:
                        landmark_context.galleries(pieces, poly, ref, top, rim, entrance, survey, bowl, opts.visual == "low", base)
                        survey["used"] = True
                    else:
                        layers.add_walls(builder(home, blind_material(style)), shapely.Polygon(poly.exterior), base, top + 1.0, ref, colour if tagged else iconic.CONCRETE,
                                     feat.osm_id, style, bay_width, level_height, lambda a, b: True, builder(home, blind_material(style)))  # fmt: skip
                    stats.setdefault("landmark_evidence", []).append({
                        "osm_id": feat.osm_id, "source": "osm_footprint", "mapped_equipment": len(fixtures),
                        "geometry_confidence": "partial" if fixtures or bowl else "fallback",
                        "rim_above_ground_m": round(float(rim-ref), 3),
                        "access_part": entrance.osm_id if entrance else None,
                        "appearance": ("estimated_from_levels" if survey.get("estimated") else "measured_intervals")
                                      if entrance else "estimated"})
                    add_icon_pieces(pieces, home, "stadium")
                    icon_rows.append({"kind": "stadium", "style": None, "name": (lm.name if lm is not None else feat.tags.get("name", "")),
                                      "osm_id": feat.osm_id, "x": round(float(poly.centroid.x), 1), "y": round(float(poly.centroid.y), 1),
                                      "ground": round(float(ref), 1), "height": round(float(top - ref), 1), "parts": sorted(pieces.counts)})  # fmt: skip
                    rec["top"], rec["rise"], rec["ref"] = top, 0.0, ref
                    stats["buildings"] += 1
                    continue
            form = feat.tags.get("mapgen:form")
            if form == "concrete_volume" or (form == "recessed_tower" and not min_height):
                pieces = (iconic.concrete_volume(poly, base, top) if form == "concrete_volume"
                          else iconic.recessed_tower(poly, base, ref, top, feat.tags))
                if pieces is not None:
                    add_icon_pieces(pieces, home, form)
                    if form == "recessed_tower":
                        rec["occluder_inset"] = max(poly.minimum_rotated_rectangle.length * .08, 1.0)
                    icon_rows.append({"kind": form, "style": rec.get("family"), "name": feat.tags.get("name", ""), "osm_id": feat.osm_id,
                                      "x": round(float(poly.centroid.x), 1), "y": round(float(poly.centroid.y), 1), "ground": round(float(ref), 1),
                                      "height": round(float(top - ref), 1), "parts": list(pieces.counts)})  # fmt: skip
                    rec["top"], rec["rise"], rec["ref"] = top, 0.0, ref
                    stats["buildings"] += 1
                    continue
            if rec.get("iconic") == "arch":
                pieces = iconic.arch(poly, ref, top, colour)
                if not pieces.solid.empty:  # el arco, con su vano, reemplaza al bloque
                    stats.setdefault("landmark_evidence", []).append({
                        "osm_id": feat.osm_id, "source": "osm_footprint",
                        "geometry_confidence": "fallback", "appearance": "estimated"})
                    add_icon_pieces(pieces, home, "arch")
                    icon_rows.append({"kind": "arch", "style": rec.get("family"), "name": feat.tags.get("name", ""), "osm_id": feat.osm_id,
                                      "x": round(float(poly.centroid.x), 1), "y": round(float(poly.centroid.y), 1), "ground": round(float(ref), 1),
                                      "height": round(float(top - ref), 1), "parts": ["arches"]})  # fmt: skip
                    rec["top"], rec["rise"], rec["ref"] = top, 0.0, ref
                    stats["buildings"] += 1
                    continue
            seen_roof = roof_seen(poly) if height <= opts.roof_satellite_max_height else None
            tiled = seen_roof is not None and seen_roof[0] > seen_roof[1] * 1.12 and seen_roof[0] > seen_roof[2] * 1.25
            homely = not lm and default_roofs.get("house", "flat") != "flat" and layers.looks_like_house(feat.tags, poly, height, urban, bool(tiled))
            # Techos variados: formas y materiales plausibles donde OSM no los dice (no en iconos, hitos ni techos sueltos).
            plain_roof = not lm and not open_roof and not rec.get("pedestal") and not rec.get("iconic")
            estimate = housing.get(id(feat)) if plain_roof else None
            roof_tags, roof_seed = feat.tags, feat.osm_id
            if estimate:
                default = default_roofs.get(feat.tags["building"])
                roof_tags = estimate.roof(feat.tags, default, seen_roof)
                reference_tile = roof_refs.get(chunk_of(poly.centroid.x, poly.centroid.y))
                evidence = casas_evidence.roof(reference_tile, poly)
                if "roof_rgb" in evidence:
                    seen_roof = np.asarray(evidence["roof_rgb"], dtype=float)
                if ("possible_ridge" in evidence and not any(k in feat.tags for k in ("roof:orientation", "roof:direction"))
                        and roof_tags.get("roof:shape", default) == "gabled" and not estimate.orientation):
                    roof_tags["roof:orientation"] = evidence["possible_ridge"]
                    evidence["ridge_applied"] = True
                rec["house_evidence"] = evidence
                if estimate.row is not None:
                    roof_seed = estimate.row
                    details["houses_joined"] = details.get("houses_joined", 0) + 1
                if estimate.levels:
                    details["house_levels_estimated"] = details.get("house_levels_estimated", 0) + 1
            shape = layers.roof_shape(roof_tags, default_roofs, poly, height, homely)
            if plain_roof:
                shape = roof_styles.vary_shape(roof_tags, shape, poly, height, feat.osm_id, roof_climate,
                                               homely or feat.tags.get("building") in layers.HOUSE_KINDS)  # fmt: skip
            if rec.get("apartment_pitch"):
                shape = "flat"
            if rec.get("pedestal"):
                shape = "flat"  # sostiene una estatua
            icon = rec.get("iconic")
            if icon and not feat.tags.get("roof:shape"):
                wanted_roof = iconic.ICON_ROOFS.get(icon)
                if wanted_roof == "flat" or (wanted_roof and layers._simple_plan(poly) and height <= 60.0):
                    shape = wanted_roof
            roof_pick = roof_styles.material(roof_tags, seen_roof, shape != "flat", poly.area, style, roof_seed, roof_climate) if plain_roof else None
            roof_pitch = roof_styles.pitch(shape, roof_pick, pitch, roof_seed) if plain_roof else pitch
            if estimate and shape in ("gabled", "hipped"):
                roof_pitch = estimate.pitch(poly, roof_tags, top - ref, roof_pitch)
            rise, profile = layers.roof_profile(poly, shape, roof_tags, top - ref, roof_pitch) if shape != "flat" else (0.0, None)
            if route.kind == "hospital" and shape == "hipped" and rise > 0 and not layers._simple_plan(poly):
                profile = hospital_campus.wing_profile(poly, rise)
            faces = layers.roof_faces(poly, shape, roof_tags) if rise > 0 else None
            eave = top - rise
            rec["top"], rec["rise"], rec["ref"] = top, rise, ref  # para lo que va sobre el techo y para los oclusores
            _, bay_width, level_height, _, _ = textures.FACADE_STYLES[style]
            # Con focos solo lo que de verdad se ilumina así: templos, palacios, museos; no una torre de 200 m.
            lit = bool(lm) and not lm.inherited and lm.category in ("worship", "heritage", "civic", "museum", "stadium") and height <= 80.0
            details["floodlit"] += int(lit and opts.night_lights)
            seen_level = photo.get("level_height") if photo and not lm and style in ("residential", "office", "brick", "retail", "institutional") else None
            if seen_level and photos.LEVEL_RANGE[0] <= seen_level <= photos.LEVEL_RANGE[1]:
                if not feat.tags.get("building:levels"):  # con pisos en OSM, el alto de piso ya lo dicen ellos
                    level_height = float(seen_level)
                    details["levels_from_photos"] = details.get("levels_from_photos", 0) + 1
            if opts.facade_details:
                bay_width, level_height = facade_types.measured_module(feat.tags, bay_width, level_height)
            if apartment:
                bay_width = rec.get("residential_evidence", {}).get("bay_from_plan_m", bay_width)
                level_height = rec.get("apartment_pitch") or residential.storeys(feat.tags, eave - ref, level_height)
            office = None
            if (not apartment and opts.facade_details and style == "office" and not lm and not rec.get("tier")
                    and not rec.get("setbacks") and min_height <= 0 and not rise):
                office = offices.plan(feat.tags, eave - ref, opts.roof_details)
                if office and office.levels:
                    level_height = (eave - ref) / office.levels
            floors_here = max(1, round((eave - ref) / level_height))
            variant = 0
            facade_label = None
            if opts.facade_details and (not lm or apartment) and style in facades.VARIANTS:
                # Variante según tipo, pisos, año y fotos de calle (ver mapgen.facade_types).
                variant = facade_profile[1] if facade_profile else facade_types.pick_variant(style, feat.tags, height, floors_here, feat.osm_id, photo)
                if office_finish is not None:
                    variant = office_finish
                    if office_finish == 0:
                        colour = offices.tint(feat.tags, colour)
                    elif office and not feat.tags.get("mapgen:office_pier"):
                        office.pier = "concrete"
                if id(feat) in repeated and style == "residential" and not photo and not facade_profile and not architecture.balconies(feat.tags):
                    variant = facades.SOCIAL_VARIANT
                if photo and photo.get("window_ratio") is not None and style == "residential":
                    details["windows_from_photos"] = details.get("windows_from_photos", 0) + 1
                facade_label = facade_types.label(style, variant)
            rec["facade_variant"] = variant + 1
            twin = facade_types.twin_night(style, variant) or variant == 0
            medical = route.kind == "hospital"
            walls = None if medical else builder(home, facade_material(style, lit, variant, int(twin and _hash(feat.osm_id, 37) < 0.5)))
            temple_tags = (lm.tags if lm is not None and lm.tags else feat.tags)
            temple = temples.applies(icon, temple_tags, rec.get("family"))
            surveyed_temple = False
            if temple and temple_tags.get("mapgen:survey"):
                from .temple_survey import read as read_temple_survey
                surveyed_temple = bool(read_temple_survey(temple_tags))
            accesses = []
            views = []
            if icon in temples.KINDS:
                from . import temple_access
                if temple_context is None:
                    from .temple_grounds import Context
                    temple_context = Context(features, rules, hf, area)
                if opts.facade_details and not surveyed_temple and temple_tags.get("mapgen:temple_views"):
                    views = temple_access.bind_views(temple_tags, proj, temples.faces(poly, None, None))
                    if views:
                        temple = True
                if opts.facade_details and not surveyed_temple and not temple_tags.get("entrance:direction"):
                    approaches = temples.faces(poly, None, None)
                    accesses = temple_access.detect(poly, approaches, temple_context)
                    if temple_tags.get("mapgen:temple_nodes"):
                        accesses = temple_access.bind_nodes(temple_tags, proj, approaches, accesses)
                    # No desplazar una silueta respaldada por un estilo o torres documentadas.
                    if accesses and not rec.get("family") and icon == "church" and not rec.get("total_height"):
                        temple = True
            if icon == "church" and (iconic.nave_windows(poly, rec.get("family"), eave - ref)
                                     or (rec.get("family") == "modern" and feat.tags.get("tower") == "no"
                                         and poly.area >= .98 * poly.minimum_rotated_rectangle.area and eave - ref > 4)):
                walls = builder(home, blind_material(style))
            if estimate and opts.facade_details and not feat.tags.get("mapgen:facade") and not feat.tags.get("mapgen:elevations"):
                rec["house_finish"], rec["house_row"] = colour, estimate.row is not None
            wall_base = base
            shop_low = None  # dónde parte la planta baja con vitrinas o puerta, si la hay
            blind = party_walls(number, poly) if min_height <= 0 else None
            observed_walls = []
            surveyed = []
            if apartment and min_height <= 0 and not rec.get("tier") and feat.tags.get("mapgen:residential_views"):
                specs = [rules["buildings"]["volumes"].get(k) for k in feat.tags["mapgen:residential_views"].split(",")]
                for n, verts, png, v, spec, axis in residential_panels.panels(poly, proj, ref, eave, blind, specs):
                    mat = material(f"ResidentialView_{number}_{len(surveyed)}", image=png, image_mime="image/png")
                    builder(home, mat).add(verts, [*n, 0], [0, 1, 2, 0, 2, 3], [(0, 1), (1, 1), (1, v), (0, v)])
                    residential_panels.relief(trim(home, material("BuildingTrim", roughness=0.85)),
                                              np.array(verts[0][:2]), axis, n, ref, eave, spec)
                    surveyed.append(spec["credits"])
                    details["residential_views"] = details.get("residential_views", 0) + 1
            public_use = public_facades.use(feat.tags)
            public = (public_use or route.kind in ("hospital", "church")) and min_height <= 0 and not rec.get("tier")
            if (public and opts.facade_details and feat.tags.get("mapgen:elevations") and not rise
                    and layers.parse_length(feat.tags.get("height")) and not feat.tags.get("tower:height")):
                keys = feat.tags["mapgen:elevations"].split(",")
                specs = [rules["buildings"]["volumes"].get(key) for key in keys]
                observed_walls = civic.observed(poly, ref, eave, specs, blind)
                for i, (normal, vertices, image) in enumerate(observed_walls):
                    mat = material(f"Observed_{number}_{i}", image=image, image_mime="image/png")
                    builder(home, mat).add(vertices, [*normal, 0], [0, 1, 2, 0, 2, 3],
                                           [(0, 1), (1, 1), (1, 0), (0, 0)])
                    details["observed_walls"] = details.get("observed_walls", 0) + 1
                if not observed_walls:
                    stats["photo_fallback"] = stats.get("photo_fallback", 0) + 1
            reference = photo or (lm and (lm.colour is not None or lm.photo_glass)) or any(
                feat.tags.get(key) for key in ("mapgen:facade", "mapgen:bay_width", "mapgen:floor_height")
            )
            measured_front = surveyed_temple or bool(views) or bool(temple and accesses)
            if temple and not observed_walls and (not reference or measured_front) and opts.facade_details and eave-ref >= 2.5:
                walls = builder(home, blind_material(style))
                if surveyed_temple:
                    # El mapa de ladrillos ciegos repite cada cuatro metros.
                    bay_width, level_height = 4/layers.FACADE_BAYS, 4/layers.FACADE_FLOORS
            fallback = public and opts.facade_details and not (facade_profile or observed_walls or reference or (lm and lm.styles))
            custom_public = False
            matched = None
            if (public and public_use and opts.facade_details and feat.tags.get("mapgen:survey")
                    and not feat.tags.get("mapgen:front_bays") and not feat.tags.get("mapgen:elevations")):
                from .public_views import panel
                matched = panel(poly, proj, blind, feat.tags["mapgen:survey"], ref, eave)
            if ((fallback or matched) and public_use and not icon and number not in with_shop
                    and style in ("institutional", "monumental", "brick", "concrete", "residential")
                    and not feat.tags.get("mapgen:elevations")):
                mapped_floors = layers.parse_length(feat.tags.get("building:levels"))
                floors = int(mapped_floors) if mapped_floors and 1 <= mapped_floors <= 100 else floors_here
                site = None
                if opts.urban_details:
                    if grounds_index is None:
                        grounds_index = public_grounds.context(features)
                    site = (grounds_index, hf, piece.clip if piece else area, public_trees)
                survey = None
                if matched and 1 <= floors <= 6 and 2.35 <= (eave - ref) / floors <= 6:
                    survey, normal, vertices, png, evidence = matched
                    mat = material(f"Survey_{number}", image=png, image_mime="image/png")
                    trim(home, mat).add(vertices, [*normal, 0], [0, 1, 2, 0, 2, 3],
                                        [(0, 1), (1, 1), (1, 0), (0, 0)])
                    stats.setdefault("public_surveys", {})[str(feat.osm_id)] = evidence
                elif not feat.tags.get("mapgen:front_bays"):
                    details["public_approximation"] = details.get("public_approximation", 0) + 1
                bays = public_facades.build(public_use, poly, ref, eave, floors, blind, public_entries,
                                            road_point(poly), style, veg.code, opts.lat, clear_of_buildings(number), feat.tags, site, survey)
                if bays.counts:
                    custom_public = True
                    walls = builder(home, blind_material(style))
                    add_icon_pieces(bays, home, public_use)
            if medical and observed_walls:
                rec["observed_hospital"] = True
            if public and medical and opts.facade_details and not observed_walls and number not in with_shop:
                sample = hospital_rhythm.sampled_pattern(rec) if not lm and not rec.get("hospital_survey") else None
                if (fallback or sample) and style in ("institutional", "concrete", "office", "residential") and hospitals.can_estimate(feat.tags):
                    module = hospitals.module(feat.tags, eave - ref, floors_here)
                    if module:
                        pattern, level_height, source = module
                        if sample:
                            pattern = sample
                            rec["sampled_ratio"] = photo["window_ratio"]
                        bay_width = 3.6 if pattern in ("ribbon", "sampled_45") else 4.2
                        walls = builder(home, material("Hospital_" + pattern, **hospitals.finish(pattern, opts.night_lights)))
                        facade_label = "hospital_" + pattern
                        key = "hospital_levels_" + source
                        details[key] = details.get(key, 0) + 1
                canopy = hospitals.exterior(feat.tags, poly, ref, eave, blind,
                                            lambda shape: not len(footprint_tree.query(shape, predicate="intersects")))
                hospital_campus.public_details(canopy, rec, ref, eave, blind, hf.sample)
                match = rec.get("hospital_survey")
                if not match:
                    hospital_rhythm.decorate(canopy, rec, ref, eave, blind, colour)
                if match and not any(feat.tags.get(k) for k in ("mapgen:facade", "mapgen:bay_width", "mapgen:floor_height")):
                    sampled = hospital_campus.reconstruct(canopy, match, poly, ref, eave, blind)
                    if sampled:
                        mesh, atlas = sampled
                        mat = material("HospitalSurvey_" + str(feat.osm_id), image=atlas, roughness=.75)
                        pos, nrm, uv, tint, idx = mesh.arrays()
                        trim(home, mat).add(pos, nrm, idx, uv, tint)
                        rec["survey_credits"] = match[0]["sources"]
                        canopy.count("hospital_surveyed")
                add_icon_pieces(canopy, home, route.kind)
            if facade_label:
                kinds = details.setdefault("facade_types", {})
                kinds[facade_label] = kinds.get(facade_label, 0) + 1
            if walls is None:
                walls = builder(home, facade_material(style, lit, variant, int(twin and _hash(feat.osm_id, 37) < 0.5)))
            if not medical and not custom_public and number not in with_shop and min_height <= 0 and not lm and ground_becomes_shop(number, feat, poly, style, floors_here):
                with_shop.add(number)  # uso mixto o suelo comercial frente a una avenida: locales en la planta baja
                details["mixed_use_shops"] = details.get("mixed_use_shops", 0) + 1
            rear = street_front(number, poly, blind) if min_height <= 0 and opts.facade_details and number in with_shop else None
            closed = (lambda a, b: rear(a, b) or blind(a, b)) if rear is not None and blind is not None else (rear or blind)
            lift = layers.parse_length(feat.tags.get("mapgen:pilotis")) if apartment else None
            raised = bool(lift and 2.8 <= lift <= 8 and min_height <= 0 and eave - ref >= lift + 6
                          and not poly.interiors and poly.area > 120 and poly.area > .8 * poly.minimum_rotated_rectangle.area)
            annex = feat.tags.get("mapgen:residential_annex")
            if opts.facade_details and ((annex == "lobby" and apartment and floors_here <= 2 and min_height <= 0)
                                        or (annex == "portico" and open_roof)):
                if apartment_sites is None:
                    apartment_sites = residential_sites.Sites(features, osm, proj, footprint_tree)
                residential_sites.annex(builder(home, material("BuildingTrim", roughness=0.85)), poly, feat.tags,
                                        hf.sample, base, eave, apartment_sites.doors, colour)
                details["residential_annexes"] = details.get("residential_annexes", 0) + 1
                if annex == "lobby":
                    wall_base = eave
            elif raised:
                wall_base = ref + lift
                rec["min_height"] = lift  # impedir oclusor macizo
                level_height = (eave - wall_base) / max(1, floors_here - 1)
                supports = builder(home, material("BuildingTrim", roughness=0.85))
                count = residential_sites.undercroft(supports, poly, feat.tags, ref, wall_base, hf.sample, colour)
                details["residential_piers"] = details.get("residential_piers", 0) + count
            elif icon == "supermarket" and not reference:
                walls = builder(home, blind_material(style))
            elif opts.roof_details and number in with_shop and min_height <= 0 and style != "industrial" and eave - ref >= layers.SHOPFRONT_HEIGHT + 1.5:
                # Zócalo comercial: vitrinas y letreros en el primer piso; el resto de la fachada parte encima.
                wall_base = ref + layers.SHOPFRONT_HEIGHT
                shop_low = ref
                shut = ground_on and groundfloor.shutters_closed(feat.osm_id, float(ground_rules["closed_shutters"]))
                details["closed_shopfronts"] = details.get("closed_shopfronts", 0) + int(shut)
                rec["shopfront"] = True
                band = builder(home, shopfront_material(shut))
                layers.add_shopfront(band, poly, wall_base - layers.SHOPFRONT_HEIGHT, wall_base, 0.5 + 0.5 * colour, feat.osm_id, blind=blind,
                                     blind_mesh=builder(home, blind_material(style)) if blind else None, blind_colour=colour,
                                     ground=hf.sample, filler=(builder(home, blind_material(style)), colour) if opts.facade_details else None,
                                     skip=rear)  # fmt: skip
                if rear is not None:
                    # El fondo del local (patio, pasaje, sitio de atrás): puerta de servicio y ventanas con reja, sin vitrina.
                    kind = "office" if style == "office" else ("residential" if floors_here >= 3 else "house")
                    layers.add_shopfront(builder(home, ground_floor_material(kind, gate=not (ground_on and ground_rules["garages"]))), poly, wall_base - layers.SHOPFRONT_HEIGHT, wall_base,
                                         colour if kind != "office" else 0.6 + 0.4 * colour, feat.osm_id, bay_width, ground=hf.sample,
                                         filler=(builder(home, blind_material(style)), colour) if opts.facade_details else None,
                                         skip=lambda a, b: not rear(a, b))  # fmt: skip
                if base < wall_base - layers.SHOPFRONT_HEIGHT:  # en pendiente: la base que lo nivela
                    kind = layers.add_base(walls, poly, base, wall_base - layers.SHOPFRONT_HEIGHT, colour, feat.osm_id, style, bay_width, level_height,
                                           blind, builder(home, blind_material(style)) if blind else None)  # fmt: skip
                    details["slope_bases_" + kind] = details.get("slope_bases_" + kind, 0) + 1
                details["shopfronts"] += 1
            elif not medical and not custom_public and opts.facade_details and (not lm or apartment) and style in ("residential", "office") and min_height <= 0 and eave - ref >= 0.8 * level_height:
                # Planta baja propia: puerta, ventanas con reja y portón en vivienda; acceso vidriado en oficinas.
                wall_base = min(eave, ref + level_height * (2.0 if rec.get("iconic") == "skyscraper" else 1.1 if style == "office" else 1.0))
                if office and office.lobby:
                    wall_base = ref + office.lobby
                shop_low = ref
                ground_kind = facade_types.ground_kind(style, floors_here, feat.osm_id)
                bars = True
                if ground_on and ground_kind != "office":  # rejas según el país; el portón va aparte, donde llega un acceso
                    ground_kind, bars = groundfloor.dress_house(ground_kind, feat.osm_id, ground_ctx["bars"])
                    details["barred_ground_floors"] = details.get("barred_ground_floors", 0) + int(bars)
                rec["ground_kind"] = ground_kind
                band = builder(home, ground_floor_material(ground_kind, bars, gate=not (ground_on and ground_rules["garages"])))
                layers.add_shopfront(band, poly, ref, wall_base, colour if style == "residential" else 0.6 + 0.4 * colour, feat.osm_id, bay_width, blind=blind,
                                     blind_mesh=builder(home, blind_material(style)) if blind else None, blind_colour=colour,
                                     ground=hf.sample, filler=(builder(home, blind_material(style)), colour) if opts.facade_details else None)  # fmt: skip
                if base < ref:  # en pendiente: la base que lo nivela
                    kind = layers.add_base(walls, poly, base, ref, colour, feat.osm_id, style, bay_width, level_height,
                                           blind, builder(home, blind_material(style)) if blind else None)  # fmt: skip
                    details["slope_bases_" + kind] = details.get("slope_bases_" + kind, 0) + 1
                details["ground_floors"] += 1
            if ground_on and ground_rules["garages"] and min_height <= 0 and not lm and ground_ctx["garages"] < int(ground_rules["max_garages"]) \
                    and (rec.get("ground_kind") in groundfloor.HOUSE_KINDS or feat.tags.get("building") in groundfloor.GARAGE_BUILDINGS) \
                    and eave - ref >= 2.2:  # fmt: skip
                add_garages(number, rec, poly, home, ref, (wall_base if shop_low is not None else eave), blind, bay_width)
            if apartment and min_height <= 0 and floors_here >= 4 and (raised or rec.get("ground_kind") or feat.tags.get("mapgen:arcade")):
                if apartment_sites is None:
                    apartment_sites = residential_sites.Sites(features, osm, proj, footprint_tree)
                apartment_sites.build(number, poly, trim(home, material("BuildingTrim", roughness=0.85)),
                                      hf.sample, wall_base, raised, details, rec.get("residential_evidence"),
                                      bool(feat.tags.get("mapgen:arcade")))
                if raised and feat.tags.get("mapgen:glazed_hall") and residential_sites.glazed_hall(
                        supports, poly, feat.tags["mapgen:glazed_hall"], wall_base, hf.sample, apartment_sites.obstacles):
                    details["residential_halls"] = details.get("residential_halls", 0) + 1
            if apartment and min_height <= 0 and (feat.tags.get("mapgen:arcade") or feat.tags.get("mapgen:vertical_core")):
                count = residential_sites.frontage(
                    trim(home, material("BuildingTrim", roughness=0.85)), poly, feat.tags, hf.sample, wall_base, top, colour,
                    lambda strip: all(int(i) == number for i in footprint_tree.query(strip, predicate="intersects")))
                details["residential_frontage"] = details.get("residential_frontage", 0) + count
            if apartment and apartment_sites and min_height <= 0 and feat.tags.get("mapgen:terrace"):
                count = residential_sites.terrace(
                    trim(home, material("BuildingTrim", roughness=0.85)), poly, feat.tags["mapgen:terrace"], hf.sample,
                    lambda zone: all(not len(tree.query(zone, predicate="intersects")) for tree in
                                     (footprint_tree, apartment_sites.paths, apartment_sites.obstacles)))
                details["residential_shades"] = details.get("residential_shades", 0) + count
            gallery = None
            if (apartment and not surveyed and style == "residential" and floors_here >= 3 and wall_base >= ref
                    and eave - wall_base >= 2 and residential.has_gallery(feat.tags, variant, floors_here, feat.osm_id)):
                def clear_strip(strip):
                    return all(records[int(i)]["feat"] is feat for i in footprint_tree.query(strip, predicate="intersects"))

                gallery = residential.Galleries(
                    feat.tags, poly, walls, lambda: trim(home, material("BuildingTrim", roughness=0.85)),
                    wall_base, eave, level_height, bay_width, colour, clear_strip, details, variant,
                    None if feat.tags.get("mapgen:gallery_faces") else road_point(poly))
            if apartment and not rec.get("tier"):
                evidence = residential_context.report(rec, photo, gallery, level_height)
                if evidence:
                    if surveyed:
                        evidence.update(facade_source="partial_survey", facade_confidence="medium", credits=surveyed)
                    if feat.tags.get("mapgen:height_iou"):
                        evidence.update(height_source="external", height_confidence="matched",
                                        height_iou=feat.tags["mapgen:height_iou"])
                    stats.setdefault("residential_evidence", []).append(evidence)
            if wall_base < eave - 0.05 and not (rec.get("fuel") and open_roof):
                run = None
                wall_ref = ref
                if office:
                    if office.levels and wall_base > ref:
                        wall_ref = wall_base
                        level_height = (eave - wall_base) / (office.levels - 1)
                    if office.observations or office.screen or office.pier:
                        run = office.bind(trim(home, material("BuildingTrim", roughness=0.85)), wall_base, eave)
                details["party_walls"] += layers.add_walls(walls, poly, wall_base, eave, wall_ref, colour, feat.osm_id, style,
                                                           bay_width, level_height, blind, builder(home, blind_material(style)) if blind else None,
                                                           wall_run=gallery, exterior_run=run)
                if office:
                    details["office_approximate"] = details.get("office_approximate", 0) + 1
                    for key in ("levels", "hits", "piers", "rails"):
                        details["office_" + key] = details.get("office_" + key, 0) + getattr(office, key)
            details["setbacks"] = details.get("setbacks", 0) + rec.get("setbacks", 0)
            if grime_site is not None and not rec.get("tier") and min_height <= 0:
                near = [(records[int(j)]["poly"], records[int(j)]["height"]) for j in footprint_tree.query(poly.buffer(1.0)) if int(j) != number]
                details["grime"] = details.get("grime", 0) + grime_site.building(
                    poly, ref, eave, feat.osm_id, style, feat.tags, special=bool(lm or icon or observed_walls or custom_public or medical or temple),
                    glass=bool(photo and photo["glass"]) or style == "office",
                    blind=blind, shop=number in with_shop or shop_low is not None, variant=variant,
                    level_height=level_height, bay_width=bay_width, wall_base=wall_base, neighbours=near,
                    windows=opts.facade_details and not lm and style == "residential" and not gallery, wear=wear)  # fmt: skip
            if grime_site is not None:
                grime_site.openings.clear()
            if rec.get("fuel_site") and open_roof:
                if "Concrete" not in named:
                    pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=.9))
                if "FuelSigns" not in named and fuel_labels.rows:
                    material("FuelSigns", image=fuel_labels.image(), image_mime="image/png", alpha_cutoff=.45)
                signs = trim(home, named["FuelSigns"]) if fuel_labels.rows else None
                extra = fuel_site.render(rec, hf, base, eave, builder(home, named["Concrete"]), signs, fuel_labels, opts)
                add_icon_pieces(extra, home, "fuel")
            pieces = None
            entries = mall_entries.get(number, [])
            # En un cuerpo bajo solo se agrega el acceso. La parte ya tiene su propia altura y techo.
            district_body = district is not None and number in district.sites
            decoration = "mall_part" if (district_body or entries) and not icon else icon
            if (decoration and not observed_walls and icon != "arch" and (icon != "skyscraper" or rec.get("crown", True))
                    and not (icon == "church" and reference and not rec.get("family") and not feat.tags.get("tower:height") and not measured_front)):
                # Lo que distingue al edificio: torres, cúpulas, minaretes, aleros, remate, accesos (ver mapgen.iconic).
                if temple:
                    pieces = temples.decorate(icon, poly, ref, eave, top, temple_tags, colour, rec.get("family"),
                                              road_point(poly), rec.get("towers_in_osm"), opts.facade_details and (not reference or measured_front),
                                              country, temple_context, accesses, photo, views)
                elif icon == "supermarket":
                    doors = retail_context.by_way.get(feat.osm_id, ())
                    inferred, evidence = store_profiles.infer(number, poly, doors) if store_profiles else ({}, {})
                    store_tags = feat.tags | inferred
                    pieces, store_info = supermarkets.decorate(
                        poly, ref, eave, store_tags, road_point(poly), doors,
                        retail_context.parking(poly), clear_of_buildings(number), opts.facade_details,
                        climate=roof_climate, plain=not reference and not rise, night=opts.night_lights,
                        address_road=retail_context.address_road(poly, feat.tags))
                    rec["store_sign"] = store_front.frontage(pieces, store_info, store_tags, poly, ref, eave, hf,
                                                             clear_of_buildings(number), opts.night_lights, opts.roof_details)
                    if rec["store_sign"] is None:
                        evidence = {"method": "procedural_fallback", "confidence": "low"}
                    elif store_tags.get("mapgen:store:method") == "multiview":
                        evidence = {"method": "multiview", "confidence": "medium", "views": store_tags.get("mapgen:store:views")}
                    store_info["facade"] = evidence or {"method": "procedural_fallback", "confidence": "low"}
                    rec["retail_access"] = store_info
                    store_info["osm_id"] = feat.osm_id
                    stats.setdefault("supermarkets", []).append(store_info)
                    rec["store_front"] = next((Point(a["xy"]) for a in store_info["accesses"]
                                               if a["source"] not in ("service", "loading")), None)
                else:
                    pieces = iconic.decorate(decoration, poly, ref, eave, top, (lm.tags if lm is not None and lm.tags else feat.tags), colour,
                                             family=rec.get("family"), country=country, seed=feat.osm_id, road_point=road_point(poly),
                                             total_height=rec.get("total_height"), night=opts.night_lights,
                                             towers_in_osm=bool(rec.get("towers_in_osm")), mapped_mall=bool(entries))  # fmt: skip
                    if district_body:
                        district.decorate(number, rec, pieces, entries, hf, top,
                                          lambda g: all(j == number for j in footprint_tree.query(g, predicate="intersects")),
                                          district.label(number, lambda: trim(home, sign_material)), opts.roads)
                    elif entries:
                        mall_access.draw(pieces, poly, ref, top, entries, opts.facade_details,
                                         lambda apron: all(j == number for j in footprint_tree.query(apron, predicate="intersects")))
                if icon in temples.KINDS and "surveyed_temples" not in pieces.counts:
                    pieces.count("procedural_temple")
                for tower_poly, z0, z1 in pieces.towers:
                    # Muro liso de la misma piedra: los vanos del campanario van arriba, aparte.
                    layers.add_walls(walls, tower_poly, z0, z1, ref, colour, feat.osm_id, style, bay_width, level_height,
                                     (lambda a, b: True) if opts.facade_details else None, builder(home, blind_material(style)) if opts.facade_details else None)
                add_icon_pieces(pieces, home, decoration)
                icon_rows.append({"kind": decoration, "style": rec.get("family"), "name": (lm.name if lm is not None else feat.tags.get("name", "")),
                                  "osm_id": feat.osm_id, "x": round(float(poly.centroid.x), 1), "y": round(float(poly.centroid.y), 1),
                                  "ground": round(float(ref), 1), "height": round(float(top - ref), 1), "parts": sorted(pieces.counts)})  # fmt: skip
                if entries:
                    icon_rows[-1]["entrance_nodes"] = [key for key, _, _ in entries]
                if icon in temples.KINDS:
                    icon_rows[-1]["evidence"] = temple_access.source_info(temple_tags, accesses, photo, surveyed_temple)
                    if views:
                        n = pieces.counts.get("multiview_recesses", 0)
                        icon_rows[-1]["evidence"].update(facade="partial_multiview" if n else "abstain", openings=n)
            elif rec.get("belfry") and icon_rules.get("temples", True):
                # Torre de templo dibujada por partes en OSM: vanos de campanario y remate según el estilo.
                owner_kind, owner_family = rec["belfry"]
                pieces = iconic.belfry(owner_kind, poly, ref, eave, owner_family, (lm.tags if lm is not None and lm.tags else feat.tags), colour,
                                       base=ref + min_height)  # fmt: skip
                if pieces.counts:
                    add_icon_pieces(pieces, home, owner_kind)
                    icon_rows.append({"kind": "belfry", "style": owner_family, "name": (lm.name if lm is not None else feat.tags.get("name", "")),
                                      "osm_id": feat.osm_id, "x": round(float(poly.centroid.x), 1), "y": round(float(poly.centroid.y), 1),
                                      "ground": round(float(ref), 1), "height": round(float(top - ref), 1), "parts": sorted(pieces.counts)})  # fmt: skip
            if number in temple_part_doors and not observed_walls:
                if temple_context is None:
                    from .temple_grounds import Context
                    temple_context = Context(features, rules, hf, area)
                door_pieces = iconic.Pieces()
                temple_access.decorate(door_pieces, temple_part_doors[number], ref, eave, None, temple_context)
                add_icon_pieces(door_pieces, home, "church")
            band_h = min(1.4, 0.18 * (eave - ref)) if number in brand_band and min_height <= 0 and eave - ref >= 4.0 and feat.tags.get("mapgen:store:band") != "no" else 0.0
            if band_h > 0:
                band = trim(home, material("BrandBands", roughness=0.55))
                ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)
                for a, b in zip(ring[:-1], ring[1:]):
                    d = b - a
                    length = float(np.hypot(*d))
                    if length < 2.0:
                        continue
                    along = d / length
                    normal = np.array([along[1], -along[0]])
                    layers.add_oriented_box(band, (a + b) / 2 + normal * 0.12, along, length / 2 + 0.12, 0.12,
                                            eave - band_h, eave + 0.05, brand_band[number])  # fmt: skip
                details["brand_bands"] = details.get("brand_bands", 0) + 1
            fronts = rail_faces.get(number, [])
            mall_front = icon == "mall" or number in mall_parts
            if fronts:
                additions = frontages.decorate(fronts, feat.tags, style, ref, eave, mall_front)
                add_icon_pieces(additions, home, "frontage")
            if number in shop_signs and min_height <= 0 and eave - ref >= streetlife.SIGN_BASE + 0.9:
                taken: list = []
                # Primero el nombre del centro comercial y sus anclas: se quedan con los mejores muros.
                def sign_priority(sign):
                    if number in mall_parts and sign[2] == feat.osm_id:
                        return -1
                    return int(not (sign[5] or sign[2] == feat.osm_id or sign[2] < 0))

                for point, cell, shop_id, trade, logo, anchor in sorted(shop_signs[number], key=sign_priority):
                    own_name = point is None
                    if own_name and rec.get("store_sign") is not None:
                        centre, along, out, wide, z0 = rec["store_sign"]
                        if logo is not None:
                            wide = min(wide, (2.8 if feat.tags.get("mapgen:store:gable") else 1.55) * logo.aspect)
                            streetlife.add_sign(trim(home, logo_material), centre, along, out, wide, z0, logo.uv, tall=wide / logo.aspect)
                            brand_row(logo, "supermarket", centre, out, z0, wide, wide / logo.aspect, shop_id, sign_tags.get(shop_id, {}))
                        else:
                            streetlife.add_sign(trim(home, sign_material), centre, along, out, wide, z0, streetlife.sign_uv(cell, len(texts)))
                        details["shop_signs"] += 1
                        continue
                    towards_train = bool(fronts) and own_name and (shop_id < 0 or (mall_front and shop_id == feat.osm_id))
                    if towards_train:
                        point = Point(fronts[0].centre)
                    elif own_name and rec.get("store_front") is not None:
                        point = rec["store_front"]
                    elif point is None:  # el nombre es del edificio: el letrero va en el muro que da a la calle
                        if road_lines is None or road_lines.is_empty:
                            continue
                        street = road_point(poly) if icon == "supermarket" and logo is not None else None
                        point = nearest_points(poly.exterior, Point(street) if street is not None else road_lines)[0]
                    elif anchor:  # el ancla da la cara en el muro más cercano a ella
                        point = nearest_points(poly.exterior, point)[0]
                    if not sign_area.contains(point):
                        continue
                    institution = shop_id < 0
                    grocery = icon == "supermarket" and own_name and logo is not None and eave - ref >= 6
                    big = grocery or ((mall_front and shop_id == feat.osm_id) or anchor or institution) and eave - ref >= 6.0
                    want = float(min(20.0 if towards_train else 16.0 if shop_id == feat.osm_id else 10.0 if institution else 12.0, 0.3 * poly.exterior.length / 4)) if big \
                        else streetlife.frontage_width(poly, len(shop_signs[number]))  # fmt: skip
                    if logo is not None:  # el letrero toma la proporción del logo, sin pasarse de alto
                        want = min(want, (min(3.5 if institution else 4.5, (0.3 if institution else 0.45) * (eave - ref)) if big else 1.1) * logo.aspect)
                    if grocery:
                        want = min(want, (eave - band_h - ref - 4.8) * logo.aspect)
                        if want < 0.5:
                            continue
                    free = clear_of_buildings(-1)
                    if towards_train and number in mall_parts:
                        # Una parte alta se solapa en planta con el zócalo que la rodea.
                        # Comprobar obstáculos a la cota inferior del cartel.
                        sill = eave - band_h - (want / logo.aspect if logo else want * streetlife.SIGN_SIZE[1] / streetlife.SIGN_SIZE[0]) - 0.6

                        def free(x, y):
                            return all(j != number and records[j].get("top", hf.sample(x, y) + records[j]["height"]) < sill
                                       for j in footprint_tree.query(Point(x, y), predicate="intersects"))

                    found = streetlife.wall_spot(poly, point, want, free, taken, blind if towards_train or (own_name and icon == "supermarket") else closed, 15.0 if big else 0.7,
                                                 anywhere=big and own_name)
                    if found is None:
                        continue
                    centre, along, out, wide = found
                    tall = wide / logo.aspect if logo is not None else None
                    if big:  # el nombre del centro comercial o de un ancla, grande y arriba
                        high = (tall if tall is not None else wide * streetlife.SIGN_SIZE[1] / streetlife.SIGN_SIZE[0])
                        top_free = eave - band_h  # bajo la franja de la marca, si la hay
                        z0 = min(max(ref + 3.5, top_free - high - 0.6), top_free - high - 0.3) if (anchor or institution or towards_train) else min(top_free - high - 0.5, ref + 6.0)
                        if fronts:
                            # Sacar el letrero por delante de la celosía y del muro cortina.
                            depth = 0.64 if institution else 1.15
                            layers.add_oriented_box(trim(home, material("BuildingTrim", roughness=0.85)),
                                                    centre + out * depth / 2, along, wide / 2, depth / 2,
                                                    z0, z0 + high, iconic.DARK, bottom=True)
                            centre = centre + out * depth
                        if logo is not None:
                            streetlife.add_sign(trim(home, logo_material), centre, along, out, wide, z0, logo.uv, tall=tall)
                            brand_row(logo, "supermarket" if grocery else "institution" if institution else "anchor" if anchor else "mall", centre, out, z0, wide, tall, shop_id, sign_tags.get(shop_id, {}))
                        else:
                            streetlife.add_sign(trim(home, sign_material), centre, along, out, wide, z0, streetlife.sign_uv(cell, len(texts)))
                        which = "supermarket_signs" if grocery else "mall_signs" if shop_id == feat.osm_id else "institution_signs" if institution else "anchor_signs"
                        details[which] = details.get(which, 0) + 1
                        # Tótem junto a la calle con el logo: el del mall, o el de una tienda grande con edificio propio.
                        if logo is not None and not institution and number not in totem_done and rules["shop_signs"].get("totems", True) \
                                and (shop_id == feat.osm_id or big_store(number)) and totem_streets() is not None:  # fmt: skip
                            on_road, on_wall = nearest_points(totem_streets(), poly.exterior)
                            gap = on_road.distance(on_wall)
                            if gap >= 12.0:  # hay antejardín o estacionamiento entre la calle y el edificio
                                d = np.array([on_wall.x - on_road.x, on_wall.y - on_road.y]) / gap
                                spot = np.array([on_road.x, on_road.y]) + d * min(10.0, gap * 0.45)
                                if clear_of_buildings(-1)(*spot) and sign_area.contains(Point(*spot)):
                                    totem_done.add(number)
                                    face = np.array([-d[1], d[0]])  # de frente a quien pasa por la calle
                                    zg = float(hf.sample(spot[0], spot[1]))
                                    t_wide = float(min(4.0, 2.2 * logo.aspect))
                                    t_tall = t_wide / logo.aspect
                                    t_z0 = zg + 7.5
                                    pole = trim(home, material("TotemPoles", roughness=0.5, metallic=0.6))
                                    for side in (-1.0, 1.0):
                                        props.tube(pole, [[*(spot + np.array([face[1], -face[0]]) * side * t_wide * 0.35), zg - 0.3],
                                                          [*(spot + np.array([face[1], -face[0]]) * side * t_wide * 0.35), t_z0 + t_tall]],
                                                   0.16, 8, np.array([0.55, 0.56, 0.58], dtype=np.float32))  # fmt: skip
                                    along_t = np.array([face[1], -face[0]])
                                    for facing in (face, -face):
                                        a_ = along_t if facing is face else -along_t
                                        streetlife.add_sign(trim(home, logo_material), spot - facing * 0.15, a_, facing, t_wide, t_z0, logo.uv, tall=t_tall)
                                    brand_row(logo, "totem", spot, face, t_z0, t_wide, t_tall, shop_id, sign_tags.get(shop_id, {}))
                                    details["totems"] = details.get("totems", 0) + 1
                        continue
                    if anchor or institution:
                        continue
                    # Sobre la misma planta baja escalonada que tiene detrás (ver ``layers.add_shopfront``).
                    zg = float(np.min(hf.sample(np.array([centre[0] - along[0] * wide / 2, centre[0], centre[0] + along[0] * wide / 2]),
                                                np.array([centre[1] - along[1] * wide / 2, centre[1], centre[1] + along[1] * wide / 2]))))  # fmt: skip
                    sign_z = ref + streetlife.SIGN_BASE
                    if shop_low is not None:
                        sign_z = layers.place_in_span(sign_z, shop_low, wall_base, layers.shop_span(shop_low, wall_base, zg))
                    if logo is not None:
                        streetlife.add_sign(trim(home, logo_material), centre, along, out, wide, sign_z, logo.uv, tall=tall)
                        brand_row(logo, "shop", centre, out, sign_z, wide, tall, shop_id, sign_tags.get(shop_id, {}))
                        details["logo_signs"] = details.get("logo_signs", 0) + 1
                    else:
                        streetlife.add_sign(trim(home, sign_material), centre, along, out, wide, sign_z, streetlife.sign_uv(cell, len(texts)))
                    details["shop_signs"] += 1
                    chance = 0.7 if trade in streetlife.AWNING_TRADES else 0.25
                    if not (own_name and icon == "supermarket") and rules["shop_signs"]["awnings"] and _hash(shop_id, 47) < chance:
                        tone = streetlife.AWNING_COLOURS[int(_hash(shop_id, 53) * len(streetlife.AWNING_COLOURS))]
                        cloth = trim(home, finish(detail_surfaces.CLOTH))
                        streetlife.add_awning(cloth, centre, along, out, wide + 0.3, sign_z - 0.06, tone, _hash(shop_id, 59) < 0.5)
                        details["awnings"] += 1
            if ground_on and rec.get("shopfront") and rules["shop_signs"]["awnings"] and number not in shop_signs and shop_low is not None:
                add_shop_awnings(number, feat, poly, home, shop_low, wall_base, blind)
            if opts.facade_details and not medical and not lm and min_height <= 0 and poly.area >= 30.0:
                plain = trim(home, finish(detail_surfaces.MINERAL))
                classic = facade_types.classic(style, variant)
                if wall_base > ref + 2.0 and eave - wall_base > 2.0 and style != "industrial":
                    layers.add_band(plain, poly, wall_base - 0.12, wall_base + 0.1, 0.07 if classic else 0.04, colour * 0.93, top=False)
                if rise <= 0 and classic and height >= 6.0:
                    layers.add_band(plain, poly, top - 0.5, top - 0.08, 0.22, colour * 1.04)
                    details["cornices"] += 1
                balconies = facade_types.balcony_kind(style, variant, feat.tags, floors_here, feat.osm_id)
                if balconies and not gallery and (not surveyed or architecture.balconies(feat.tags)):
                    if balconies == "corrido":  # losa a lo largo de todo el muro, piso a piso
                        spots = facade_types.continuous_spots(poly, ref, eave, level_height, layers.BALCONY_DEPTH, 1, clear_of_buildings(number), layers.MAX_BALCONIES)
                        details["continuous_balconies"] = details.get("continuous_balconies", 0) + int(bool(spots))
                    else:
                        spots = layers.balcony_spots(poly, ref, eave, feat.osm_id, bay_width, level_height, 1, clear_of_buildings(number))
                    if spots:
                        rail = trim(home, material("Fences", image=textures.fence(), image_mime="image/png", repeat=True, roughness=0.6, metallic=0.3, double_sided=True, alpha_cutoff=0.5))
                        for point, along, width, z in spots:
                            layers.add_balcony(plain, rail, point, along, width, z, colour * 0.9)
                        details["balconies"] += len(spots)
            if min_height > 0 and not rec.get("fuel"):
                # Parte elevada (un puente entre edificios, un voladizo): se cierra por abajo.
                verts, idx = layers.triangulate(poly)
                if len(idx):
                    walls.add(np.column_stack([verts, np.full(len(verts), base)]), -layers.UP, idx.reshape(-1, 3)[:, ::-1].ravel(), np.full((len(verts), 2), 0.004), colour * 0.6)
            roof_cell = float(np.clip(math.sqrt(poly.area) / 10.0, 0.8, 3.0))
            units: list = []
            roof_block = rooftops.blocker(feat.tags) if rise <= 0 and opts.roof_details else None
            if roof_block is None and rise <= 0 and roof_gear is not None and rooftops.solar_covered(poly, roof_panels, panel_tree):
                roof_block = "solar"
            if apartment and opts.roof_details and not rise and not roof_block and residential_sites.roof(
                    trim(home, material("BuildingTrim", roughness=0.85)), poly, feat.tags, top, colour):
                roof_block = "residential"
            if opts.roof_details and not rise and feat.tags.get("mapgen:store:deck") == "yes" and iconic.rooftop_parking(feat.tags) and not icon:
                deck = iconic.Pieces()
                iconic.roof_parking(deck, poly, top)
                add_icon_pieces(deck, home, "parking")
                roof_block = "parking"
            if roof_block:
                details["roofs_kept_" + roof_block] = details.get("roofs_kept_" + roof_block, 0) + 1
            if rise > 0:
                if rise >= 8.0:  # un hastial de varios pisos (o el costado de la punta de una torre) tiene ventanas
                    layers.add_roof_gables(walls, poly, profile, eave, colour, roof_cell, faces, facade=(bay_width, level_height))
                elif opts.facade_details:  # el hastial es muro liso: el de los medianeros, no un rincón de la fachada
                    layers.add_roof_gables(builder(home, blind_material(style)), poly, profile, eave, colour, roof_cell, faces, facades.BLIND_SIZE_M)
                else:
                    layers.add_roof_gables(walls, poly, profile, eave, colour, roof_cell, faces)
                rec["roof"] = shape
                details["pitched_roofs"] += 1
            elif opts.roof_details and not rec.get("fuel") and not rec.get("apartment_terrace") and (not lm or icon == "mall") and not (pieces is not None and pieces.counts.get("helipads")):
                parapet = rooftops.parapet_height(style, height, poly.area, feat.osm_id)  # según uso y altura
                if parapet > 0:
                    layers.add_parapet(walls, poly, top, parapet, colour * 0.92, thickness=0.2 if opts.facade_details else 0.0)
                    details["parapets"] += 1
                big = poly.area >= (350.0 if style in ("office", "retail", "institutional", "industrial") else 600.0)
                parked = pieces is not None and pieces.counts.get("roof_parking")
                if big and not parked and not roof_block and height >= (6.0 if style != "residential" else 12.0):
                    units = layers.rooftop_units(poly, feat.osm_id, height, int(np.clip(poly.area / 500.0, 1, 5)))
                    if units:
                        gear = builder(home, material("Rooftop", roughness=0.7, metallic=0.2))
                        for c, axis, hu, hv, tall in units:
                            tone = 0.42 + 0.3 * _hash(feat.osm_id, int(c[0] * 7 + c[1] * 13))
                            layers.add_oriented_box(gear, c, axis, hu, hv, top, top + tall, (tone, tone, tone * 1.03))
                        details["rooftop_units"] += len(units)
            if opts.roof_details and opts.facade_details and not lm and min_height <= 0:
                extras = trim(home, material("BuildingTrim", roughness=0.85))
                if rise <= 0 and not roof_block and not (pieces is not None and pieces.counts.get("helipads")):
                    occupied = [(np.asarray(c), float(max(hu, hv))) for c, _, hu, hv, _ in units]
                    details["roof_extras"] += layers.add_roof_extras(extras, poly, feat.osm_id, height, top, style, colour, occupied,
                                                                     floors_here, instanced=roof_gear is not None, masonry=trim(home, finish(detail_surfaces.MINERAL)))  # fmt: skip
                    if roof_gear is not None:
                        masted = mast_tree is not None and len(mast_tree.query(poly, predicate="contains")) > 0
                        placed = rooftops.plan(poly, feat.osm_id, height, floors_here, style, veg.summary().get("climate"), occupied, not masted,
                                               lat=opts.lat, country=rules.get("country"), prefs=roof_prefs)  # fmt: skip
                        details["roof_extras"] += roof_gear.add(home, placed, top)
                elif homely and house_roof != "flat" and veg.summary().get("climate") not in WARM_CLIMATES and shape in ("gabled", "hipped", *roof_styles.PLANE_SHAPES) and _hash(feat.osm_id, 90) < 0.6:
                    details["chimneys"] += int(layers.add_chimney(extras, poly, profile, eave, feat.osm_id, colour * 0.85))
            crown = opts.roof_details and opts.night_lights and height >= 45.0
            if crown:
                # Solo en lo más alto de cada conjunto: una torre dibujada por partes lleva balizas en su punta, no en cada escalón.
                around = footprint_tree.query(poly.buffer(1.0), predicate="intersects")
                crown = all(records[int(i)]["height"] <= height + 0.5 for i in around)
            if crown:
                # Balizas rojas de obstáculo en las esquinas de los edificios altos: solo brillan, no iluminan.
                beacons = builder(home, material("AviationLight", color=(0.9, 0.05, 0.03, 1.0), roughness=0.4, emissive=(1.0, 0.0, 0.0), emissive_strength=1.2))
                spot = poly.representative_point()
                for bx, by in layers.beacon_points(poly) if poly.area >= 150.0 else [(spot.x, spot.y)]:
                    layers.add_oriented_box(beacons, (bx, by), (1.0, 0.0), 0.45, 0.45, top - 0.2, top + 1.3, (1.0, 1.0, 1.0))
                    details["beacons"] += 1
            # Alero: un techo inclinado sobresale del muro, salvo si está pegado a otro edificio.
            roof_poly = poly
            if rise > 0 and faces and opts.roof_details and not lm and min_height <= 0 and blind is None:
                reach = 0.45 if homely else 0.3
                wider = poly.buffer(reach, join_style="mitre", mitre_limit=2.0)
                if all(int(j) == number for j in footprint_tree.query(wider.buffer(0.1), predicate="intersects")):
                    roof_poly = wider
                    details["eaves"] += 1
            roof_tint = layers.parse_colour(feat.tags.get("roof:colour") or feat.tags.get("roof:color"))
            if roof_tint is None:
                roof_tint = iconic.roof_tint(feat.tags)  # cobre verde, pizarra, plomo, oro... según roof:material
            tagged = roof_styles.tagged_material(feat.tags, rise > 0)
            satellite_roof = not catalog and seen_roof is not None and roof_tint is None and tagged is None
            if not satellite_roof:
                # Techo de catálogo: el tipo y el color salen de OSM o de lo que se ve desde arriba.
                seen = None if tagged == "green" else seen_roof
                if roof_pick is None:  # hitos, iconos y techos sueltos: como antes, salvo un roof:material que se reconozca
                    kind = tagged or ground.roof_kind(feat.tags, seen, rise > 0)
                elif (rise > 0) != (shape != "flat"):  # la forma pedía aguas pero el edificio es muy bajo para ellas
                    kind = roof_styles.material(feat.tags, seen, rise > 0, poly.area, style, feat.osm_id, roof_climate)
                else:
                    kind = roof_pick
                if tagged is None and not feat.tags.get("roof:material") and seen is None:
                    if icon == "supermarket" or route.kind in ("fuel", "supermarket"):
                        kind = "metal"
                    elif icon == "church" and rec.get("family") in ("gothic", "romanesque") and rise > 0:
                        kind = "slate"
                    elif route.kind == "hospital" and rise <= 0:
                        kind = "cool"
                if icon == "market" and not feat.tags.get("roof:material") and tagged is None:
                    kind = "metal"
                if kind == "flat" and not feat.tags.get("roof:material"):
                    warm = veg.summary().get("climate") in WARM_CLIMATES or veg.summary().get("climate") in ("mediterranean", "subtropical")
                    kind = ground.flat_finish(feat.tags, poly.area, style, warm, _hash(feat.osm_id, 97))
                if seen is None and roof_tint is None and kind != "green":
                    seen = (np.array([180, 184, 187]) if rec.get("fuel") and kind == "metal"
                            else roof_styles.fallback_colour(kind, roof_seed))
                    details["roofs_estimated"] = details.get("roofs_estimated", 0) + 1
                rec["roof_material"] = kind
                details["roof_" + kind] = details.get("roof_" + kind, 0) + 1
                roof_material, roof_size, roof_mean = pbr(
                    "Roof_" + kind.capitalize(), "roof_" + kind,
                    lambda: roof_styles.generated_material(kind),
                )  # fmt: skip
                if roof_tint is not None:
                    tint = roof_tint
                elif roof_mean is None:
                    tint = ground.roof_tint(seen, kind)
                elif seen is not None:
                    # La textura ya trae su color: solo se la lleva hacia el que se ve desde arriba.
                    tint = material_catalog.tint_towards(np.maximum(seen, 70.0), roof_mean, 0.75)
                else:
                    tint = np.ones(3, dtype=np.float32)
                centre, long_axis, short_axis, _, _ = roof_styles.axes(poly, roof_tags, shape)  # hileras paralelas a la cumbrera
                aligned = lambda v, c=centre, a=long_axis, b=short_axis, k=roof_size: np.stack([(v[:, :2] - c) @ a, (v[:, :2] - c) @ b], axis=1) / k
            for index, chunk in enumerate(chunks):
                if satellite_roof:
                    part = shapely.clip_by_rect(roof_poly, chunk.x0, chunk.y0, chunk.x1, chunk.y1)
                else:
                    part = roof_poly if index == home else None
                for roof_part in layers.polygons_of(part):
                    if satellite_roof:
                        target, uv_fn, tint = builder(index, chunk.material), (lambda v, c=chunk: c.uv(v[:, 0], v[:, 1])), None
                    else:
                        target, uv_fn = builder(index, roof_material), aligned
                    if rise > 0 and shape in ("dome", "onion") and iconic.roundness(roof_poly) >= 0.78:
                        if index == home:  # cúpula o bulbo redondo: sólido de revolución, liso
                            layers.add_flat_roof(target, roof_part, eave, uv_fn, tint, poly)  # el anillo entre el muro y el bulbo
                            iconic.revolved_roof(target, roof_poly, eave, rise, shape,
                                                 np.asarray(tint if tint is not None else colour * 0.9, dtype=np.float32))  # fmt: skip
                            details["revolved_roofs"] = details.get("revolved_roofs", 0) + 1
                        continue
                    if rise > 0:
                        steep = (walls, colour, bay_width, level_height) if rise >= 8.0 and index == home else None
                        details["steep_roofs_as_facade"] = details.get("steep_roofs_as_facade", 0) + int(
                            layers.add_shaped_roof(target, roof_part, profile, eave, uv_fn, tint, roof_cell, faces, wear=tint is not None, steep=steep) > 0)
                        if tint is not None and index == home and opts.roof_details:
                            ridges = layers.ridge_lines(roof_poly, faces)
                            layers.add_ridges(target, ridges, profile, eave, uv_fn, np.asarray(tint, dtype=np.float32) * 0.82)
                            details["ridges"] += len(ridges)
                        continue
                    layers.add_flat_roof(target, roof_part, top, uv_fn, tint, poly, wear=tint is not None)
            if roof_poly is not poly:
                layers.add_eaves(trim(home, material("BuildingTrim", roughness=0.85)), poly, roof_poly, profile, eave, colour * 0.9, faces)
            stats["buildings"] += 0 if rec.get("tier") else 1
        for index, chunk in enumerate(chunks):
            prims = [(mesh, mat) for (ci, mat), mesh in sorted(builders.items(), key=lambda kv: kv[0]) if ci == index and not mesh.empty]
            if prims:
                nodes.append(Node(f"Buildings_{chunk.name}{col}", prims))
            prims = [(mesh, mat) for (ci, mat), mesh in sorted(trims.items(), key=lambda kv: kv[0]) if ci == index and not mesh.empty]
            if prims:
                nodes.append(Node(f"Details_{chunk.name}", prims))
        if roof_gear is not None and roof_gear.counts():
            nodes.extend(roof_gear.nodes(material("RoofGear", roughness=0.6, metallic=0.3)))
            details.update(roof_gear.counts())
        stats["building_details"] = details
        if any("fuel_site" in rec for rec in records):
            stats["fuel_evidence"] = [fuel_evidence.report(rec) for rec in records if "fuel_site" in rec]
        if district and (district.sites or district.excluded):
            stats["mall_excluded_bodies"] = list(district.excluded.values())
            stats["mall_observations"] = district.views.report
            stats["mall_rhythms"] = district.views.rhythms
            stats["mall_setbacks"] = district.views.setbacks
            stats["mall_upper_accesses"] = district.views.accesses
        stats["iconic_buildings"] = icon_rows
        if brand_rows:
            stats["brand_signs"] = brand_rows
        key = lambda lm: (lm.name, lm.wikidata) if (lm.name or lm.wikidata) else id(lm)
        own = [lm for lm in marks if not lm.inherited]
        stats["landmarks"] = len({key(lm) for lm in own})
        stats["landmarks_with_reference_colour"] = len({key(lm) for lm in own if records[lm.index].get("colour_source") == "foto de referencia"})

    drape_cell = max(step * 2, 6.0)
    own_area = piece.clip if piece else area  # donde se planta y se cierra: en un corredor, solo la parte del tramo

    if opts.buildings:
        detached = fuel_site.detached(records, osm, proj, own_area)
        if detached:
            pumps = fuel_site.standalone_mesh(detached, hf, opts.facade_details)
            prims = [(pumps.solid, material("Iconic", roughness=0.75))]
            if not pumps.trim.empty:
                prims.append((pumps.trim, material("BuildingTrim", roughness=0.85)))
            nodes.append(Node("MappedFuelPumps", prims))
            stats["fuel_without_roof"] = [osm_id for osm_id, _, _ in detached]

    # ---- agua
    water_geom = shapely.Polygon()
    vessel_surfaces = []
    shelter = []
    if opts.water and levels and levels.bodies and (enhanced or not sea.is_empty or any(
            f.kind in ("pier", "quay") or f.tags.get("industrial") == "port"
            or f.tags.get("landuse") in ("harbour", "port") or f.tags.get("man_made") == "container_terminal"
            for f in features)):
        shelter = fetch_shelter(fetcher, geo_box, proj)
    if opts.water:
        shapes = [f.geom for f in features if f.kind == "water"]
        if not sea.is_empty:
            shapes.append(sea)
        streams = []
        for f in features:
            if f.kind == "waterway" and f.tags.get("tunnel") not in ("yes", "culvert"):
                streams.append((f.geom, water_levels.stream_width(f.tags)))  # un ancho imposible no inunda el mapa
        if streams:
            shapes.append(layers.buffer_lines(streams, area))
        if shapes:
            water_geom = unary_union(shapes).intersection(area)
            sheets = {}
            if levels is not None:
                # Agua a un solo nivel: un plano por cuerpo. Agua que baja: sigue el cauce ya emparejado,
                # cortada con la misma grilla del terreno para que en pendiente fuerte no se asome el suelo.
                areas = stats.setdefault("water_m2", {})
                wave_cell = waterscape.wave_spacing(levels.bodies, opts.visual) if rules["water_waves"] else None
                for name, body in waterscape.surfaces(levels.bodies, features + shelter, harbour.yards(features), enhanced):
                    vessel_surfaces.append((name, body))
                    areas[name] = round(areas.get(name, 0) + body["geom"].area, 2)
                    blend = "others" in body
                    target = sheets.setdefault((name, blend), MeshBuilder())
                    mesh = MeshBuilder() if wave_cell else target
                    scale = waterscape.SURFACES[name][2]
                    if "level" in body:
                        for strip in waterscape.strips(body):
                            for sheet in layers.split_by_grid(strip, bounds, wave_cell or max(drape_cell * 8, 64.0), street=bool(wave_cell)):
                                verts, idx = layers.triangulate(sheet)
                                if len(idx):
                                    colours = waterscape.gradient(name, body, verts) if blend else None
                                    positions = np.column_stack([verts, np.full(len(verts), body["level"] + waterscape.RENDER_OFFSET)])
                                    mesh.add(positions, layers.UP, idx, verts / (18.0 if blend else scale), colours)
                    else:
                        surface = quays.below if quays is not None else hf  # junto a un muelle, el agua sigue a su nivel
                        layers.drape(mesh, body["geom"], surface, bounds, step if body["geom"].area < 40000.0 else drape_cell, waterscape.RENDER_OFFSET, scale)
                    if wave_cell and not mesh.empty:
                        waterscape.append_waves(target, mesh, body["geom"], opts.visual)
            else:
                sheets["Water", False] = MeshBuilder()
                layers.drape(sheets["Water", False], water_geom, hf, bounds, drape_cell, waterscape.RENDER_OFFSET, 8.0)
            if sheets:
                ripples = textures.water_ripples()
                wet = []
                for (name, blend), mesh in sheets.items():
                    if mesh.empty:
                        continue
                    colour, rough, _, strength = waterscape.SURFACES[name]
                    if blend:
                        colour, rough, strength = waterscape.TINT, 0.17, 0.65
                    normal = material_catalog.normal_from_height(ripples * 255.0, strength=strength)
                    wet.append((mesh, material(name + ("Blend" if blend else ""), color=(*colour, 1.), roughness=rough, repeat=True, normal_image=normal)))
                if wet:
                    nodes.append(Node("Water", wet))
    if quays is not None:
        # Muro de muelle: del material que dice OSM; sin dato, ladrillo donde la ciudad es de ladrillo y sillería en las demás.
        brick = sum(rec.get("style") == "brick" for rec in records) >= 0.3 * max(1, len(records))
        default = "brick" if brick else "stone"
        for run in quays.runs:
            run.material = run.material or default
        coping_mat = pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))[0]
        prims = []
        for kind in sorted({run.material for run in quays.runs}):
            if kind == "brick":
                sheet, tile_m, tone = facades.blind_wall("brick"), facades.BLIND_SIZE_M, (0.6, 0.36, 0.28)
            elif kind == "stone":
                sheet, tile_m, tone = facades.quay_stone(), facades.QUAY_SIZE_M, (0.6, 0.58, 0.54)
            else:
                sheet, tile_m, tone = None, 3.0, {"concrete": (0.62, 0.61, 0.58), "wood": (0.42, 0.3, 0.2), "steel": (0.3, 0.32, 0.33)}[kind]
            wall, coping = quay_walls.walls(quays, tile_m, kind)
            if wall.empty:
                continue
            wall._col = [np.asarray(c, dtype=np.float32) * np.asarray(tone, dtype=np.float32) for c in wall._col]
            if sheet is not None:
                wall_mat = material("QuayWalls" + ("_Brick" if kind == "brick" else ""), image=sheet.color, normal_image=sheet.normal,
                                    orm_image=sheet.orm, repeat=True, roughness=1.0, metallic=1.0)  # fmt: skip
            elif kind == "concrete":
                wall_mat = material("QuayWalls_Concrete", image=textures.concrete(), repeat=True, roughness=0.9)
            else:
                wall_mat = material("QuayWalls_" + kind.title(), color=(1.0, 1.0, 1.0, 1.0), roughness=0.8 if kind == "wood" else 0.5,
                                    metallic=0.0 if kind == "wood" else 0.6)  # fmt: skip
            prims += [(wall, wall_mat), (coping, coping_mat)]
        if prims:
            nodes.append(Node(f"QuayWalls{col}", prims))
        stats["quay_materials"] = sorted({run.material for run in quays.runs})
        stats.update(quay_walls.summary(quays))

    if portal_plan is not None:
        meshes = tunnel_portals.build(portal_plan, hf)
        concrete_mat = pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))[0]
        prims = [(meshes["concrete"], concrete_mat)]
        if not meshes["dark"].empty:
            prims.append((meshes["dark"], material("TunnelDark", color=(0.02, 0.02, 0.022, 1.0), roughness=1.0)))
        if not meshes["rail"].empty:
            prims.append((meshes["rail"], material("Railings", color=(0.22, 0.25, 0.24, 1.0), roughness=0.5, metallic=0.6)))
        if not meshes["stripes"].empty:
            prims.append((meshes["stripes"], material("WarningStripes", roughness=0.6)))
        for key in ("lamps", "wall_lamps"):
            if not meshes[key].empty:
                prims.append((meshes[key], material("TunnelLamps", color=(1.0, 0.8, 0.5, 1.0), roughness=0.4, emissive=tunnel_portals.LAMP, emissive_strength=2.0)))
        nodes.append(Node(f"TunnelPortals{col}", [pr for pr in prims if not pr[0].empty]))
        stats["tunnel_portals"] = len(portal_plan.portals)

    # ---- calles según reglas
    streets = None
    if opts.roads:
        say(0.74, "Trazando calles y veredas")
        tracks = railways.plan(features, rules)
        sign_nodes = road_signage.fetch_signs(fetcher, *geo_box, proj) if opts.furniture and rules["signs"]["enabled"] and rules["signs"].get("osm", True) else []
        street_features = [f for f in features if f.kind != "road" or f.osm_id not in district.links] if district and district.links else features
        streets = build_streets(street_features, hf, area, rules, footprints, water_geom, drape_cell, urban, looks_unpaved if sat_refs else None,
                                reserved=railways.corridor(tracks), holes=portal_plan.hole if portal_plan is not None else None,
                                sign_nodes=sign_nodes, road_mask=road_mask)  # fmt: skip
        if sign_nodes:
            stats["traffic_sign_nodes"] = len(sign_nodes)
        stats["roads"] = streets.count
        if portal_plan is not None and rules["signs"]["enabled"]:
            streets.signs += tunnel_portals.height_signs(portal_plan, rules.get("driving_side", "right") == "right", float(rules["signs"]["offset"]))
        if portal_plan is not None:
            # Nada de faroles, árboles, señales ni mobiliario dentro de la zanja de una boca de túnel.
            pit = portal_plan.hole.buffer(0.4)
            shapely.prepare(pit)

            def outside(rows):
                return [row for row in rows if not pit.contains(Point(float(row[0]), float(row[1])))]

            streets.props = {kind: outside(rows) for kind, rows in streets.props.items()}
            streets.signs = outside(streets.signs)
        if piece:
            streets.props = {kind: piece.rows_inside(rows) for kind, rows in streets.props.items()}
            streets.signs = piece.rows_inside(streets.signs)
            streets.lines = piece.clip_lines(streets.lines)
        # El perfil de un viaducto que sigue fuera del mapa sale del relieve en sus propios puntos: igual en cada tramo.
        far_ground = None if opts.flat else (lambda x, y, d=step, z0=elevation: sample_points(fetcher, proj, x, y, d) - z0)
        railway = railways.build(tracks, features, hf, area, rules, drape_cell, streets, water_geom,
                                 roofs=unary_union(footprints) if footprints else None, far_ground=far_ground)
        if opts.rails:
            streets.meshes.update(railway.meshes)
        # Sobre las vías y los andenes, igual que sobre un puente, no se planta ni se cierra nada.
        streets.decks = unary_union([streets.decks, railway.footprint])
        stats["rail_m"], stats["platforms"] = (int(round(railway.length)), railway.platforms) if opts.rails else (0, 0)
        if opts.rails and railway.canopies:
            stats["platform_roofs"] = railway.canopies
        if opts.rails and tracks and rules["rail_gear"]["enabled"]:
            # Catenarias, desvíos, topes, señales y pasos a nivel: los nodos vienen en una consulta aparte y opcional.
            rail_nodes = [row for row in fetch_rail_items(fetcher, *geo_box, proj) if area.contains(row[1])]
            if opts.urban_details and rules["details"]["enabled"] and rules["details"]["osm"]:
                # Los pasos a nivel también vienen en la consulta de detalles: se juntan sin repetir.
                seen_nodes = {(round(p.x, 1), round(p.y, 1)) for _, p, _ in rail_nodes}
                rail_nodes += [("level_crossing", f.geom, f.tags) for f in city_details() if f.tags.get("railway") == "level_crossing"
                               and f.geom.geom_type == "Point" and area.contains(f.geom) and (round(f.geom.x, 1), round(f.geom.y, 1)) not in seen_nodes]  # fmt: skip
            street_ways = [w for w in (classify_way(f, rules) for f in features if f.kind == "road" and isinstance(f.geom, LineString)) if w is not None and w.kind == "road"]
            no_mast = unary_union([g for g in (streets.carriage, *footprints) if g is not None and not g.is_empty]) if footprints or streets.carriage is not None else None
            gear = railgear.build(tracks, rail_nodes, rules, street_ways, rules.get("driving_side", "right") == "right", no_mast,
                                  spans=railway.spans)
            glow = {"LampsRed": (1.0, 0.08, 0.04), "LampsGreen": (0.15, 1.0, 0.3)}
            gear_prims = []
            for name, mesh in gear.meshes.items():
                if mesh.empty:
                    continue
                if name in glow:
                    index = material(name, color=(*glow[name], 1.0), roughness=0.4, emissive=glow[name], emissive_strength=1.5)
                elif name == "CatenaryWires":
                    index = material("RailWires", color=(0.25, 0.2, 0.15, 1.0), roughness=0.5, metallic=0.6)
                else:
                    index = material("RailGear", roughness=0.6, metallic=0.5)
                gear_prims.append((mesh, index))
            if gear_prims:
                nodes.append(Node("RailGear", gear_prims))
            rules["details"]["_level_crossings_drawn"] = True  # la cruz de San Andrés ya va con el resto del paso
            stats.update({k: int(round(v)) for k, v in (("third_rail_m", gear.third_rail_m), ("viaduct_railing_m", gear.railing_m)) if v})
            stats.update(catenary_masts=gear.masts, switches=gear.switches, buffer_stops=gear.buffer_stops, rail_signals=gear.signals,
                         level_crossings=gear.level_crossings)  # fmt: skip
        if opts.rails and tracks and rules["trackside"]["enabled"]:
            rail_side = trackside.build(tracks, features, hf, area, rules, streets.carriage,
                                        unary_union(footprints) if footprints else None,
                                        unary_union([p for p, _, _ in railway.platform_spots]) if railway.platform_spots else None)
            if grime_site is not None:
                grime_site.surfaces(rail_side.meshes.get("Walls"), "track")
            nodes += trackside.nodes(rail_side, material, lambda: pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))[0],
                                     stats)  # fmt: skip
        asphalt = ("asphalt", lambda: ground_finish.fallback("asphalt", finish_px))
        paving = ("sidewalk", lambda: ground_finish.fallback("sidewalk", finish_px))
        concrete_spec = ("concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))
        paint = dict(color=(0.92, 0.92, 0.88, 1.0), roughness=0.6)
        if railway.textured_sleepers:
            sleeper_spec = dict(image=railways.sleeper_texture(rules["rails"]["sleeper_colour"]), image_mime="image/png", repeat=True, alpha_cutoff=0.5, roughness=0.9)
        else:
            sleeper_spec = dict(roughness=0.9)
        # Malla -> (material, cómo se arma, si se puede pisar)
        mat_args = {
            "Roads": ("Roads", asphalt, True),
            "RoadsUnpaved": ("RoadsUnpaved", ("gravel", lambda: ground_finish.fallback("gravel", finish_px)), True),
            "Sidewalks": ("Sidewalks", paving, True),
            "Paths": ("Sidewalks", paving, False),
            "PlazaBands": ("Sidewalks", paving, False),
            "Markings": ("Markings", paint, False),
            # Desgaste del pavimento: un solo material con mezcla (opacidad apenas bajo 1 para que vaya como BLEND).
            "Decals": ("PavementWear", dict(image=pavement.atlas(), image_mime="image/png", color=(1.0, 1.0, 1.0, 0.98), roughness=0.85), False),
            "ColouredLanes": ("ColouredLanes", dict(roughness=0.85), True),
            "Medians": ("Medians", None, True),
            "Bridges": ("Concrete", concrete_spec, True),
            "RampEmbankments": ("Embankments", None, True),
            "Ballast": ("Ballast", dict(image=railways.ballast_texture(), repeat=True, roughness=1.0), True),
            "Sleepers": ("Sleepers", sleeper_spec, False),
            "RailSteel": ("RailSteel", dict(color=(0.9, 0.9, 0.9, 1.0), roughness=0.35, metallic=0.85), False),
            "TramBed": ("Concrete", concrete_spec, True),
            "RailBridges": ("Concrete", concrete_spec, True),
            "Platforms": ("Sidewalks", paving, True),
            "PlatformEdges": ("Markings", paint, False),
            "Embankments": ("Embankments", None, True),
            "TramGrass": ("TramGrass", None, True),
            "PlatformRoofs": ("PlatformRoofs", dict(roughness=0.5, metallic=0.4, double_sided=True), True),
        }
        stats["bridges"], stats["rail_bridges"] = len(streets.spans), len(railway.spans) if opts.rails else 0
        from .street_finish import paving as street_paving
        for key in ("RoadsSetts", "RoadsSlabs"):
            if key in streets.meshes and not streets.meshes[key].empty:
                mat_args[key] = (key, street_paving(key == "RoadsSetts"), True)
        for name, mesh in streets.meshes.items():
            if not mesh.empty:
                mat_name, spec, solid = mat_args[name]
                if spec is None:
                    index = ground_material("grass")[0]
                else:
                    index = pbr(mat_name, *spec)[0] if isinstance(spec, tuple) else material(mat_name, **spec)
                nodes.append(Node(name + (col if solid else ""), [(mesh, index)]))
        if grime_site is not None:
            grime_site.surfaces(streets.meshes.get("Bridges"), "bridge")
            grime_site.surfaces(streets.meshes.get("RailBridges"), "rail")

    # ---- aeropuertos y muelles
    airfield_geom = runway_strip
    if runway_audit:
        stats["runway_dimensions"] = runway_audit
    if apron_audit:
        stats["apron_evidence"] = apron_audit
    if opts.roads and any(f.kind in ("parking_position", "jet_bridge") for f in air_items):
        mapped = unary_union([f.geom for f in features if f.kind in ("building", "building_part")])
        obstacles = unary_union([*footprints, water_geom, *([streets.carriage] if streets else [])])
        aircraft = airparking.plan(air_items, mapped, own_area, runway_strip, aprons, hf, opts.seed, obstacles)
        if aircraft:
            aircraft_material = material("AircraftEnamel", metallic=.16, roughness=.36)
            nodes.extend(airparking.nodes(aircraft, aircraft_material, enhanced, opts.instancing))
            stats["illustrative_aircraft"] = [
                dict(kind=kind, anchor_osm_id=osm_id, position=_godot(*transform[:3]), yaw=round(transform[3], 5))
                for kind, transform, osm_id in aircraft
            ]
    if opts.buildings and air_items:
        jetways, labels = MeshBuilder(), MeshBuilder()
        count, sheet = airside.bridges(jetways, labels, air_items, hf, own_area, runway_strip, enhanced)
        if not jetways.empty:
            nodes.append(Node("JetBridges", [(jetways, material("AirportSkin", roughness=.58))]))
            stats["jet_bridges"] = count
            if sheet:
                nodes.append(Node("JetBridgeSigns", [(labels, material("GateLabels", image=sheet, image_mime="image/png"))]))
    if opts.roads and air_items:
        patches, covered = airside.surfaces(air_items, area)
        airfield_geom = covered.union(runway_strip)
        prims = []
        cell = side * 2 if opts.flat else drape_cell
        mask = None if opts.flat else np.broadcast_to(True, hf.heights.shape)
        for kind, patch in patches.items():
            mesh = MeshBuilder()
            if kind in ("grass", "dirt"):
                index, size, _ = ground_material(kind)
            else:
                texture = textures.asphalt if kind == "asphalt" else textures.concrete
                index, size, _ = pbr("Air" + kind.title(), kind, lambda: dict(image=texture(), repeat=True, roughness=.9))
            tone = (.52, .52, .50) if kind == "concrete" else None
            layers.drape(mesh, patch, hf, bounds, cell, .04, size or 6., tone, conform=mask)
            if not mesh.empty:
                prims.append((mesh, index))
        if prims:
            nodes.append(Node(f"AirfieldSurface{col}", prims))
        paved = unary_union([g for k, g in patches.items() if k in ("asphalt", "concrete")])
        painted = airfield_marks.marks(air_items, paved)
        for key, colour in (("white", (0.92, 0.92, 0.88, 1.0)), ("yellow", (0.93, 0.72, 0.12, 1.0))):
            paint = MeshBuilder()
            _add_flat(paint, layers.polygons_of(painted[key]), hf, .08, conform=mask)
            if not paint.empty:
                name = "Markings" if key == "white" else "MarkingsYellow"
                nodes.append(Node("AirfieldMarkings" + ("" if key == "white" else "Yellow"), [(paint, material(name, color=colour, roughness=0.6))]))
        stats["airfield_marks"] = painted["counts"]
        stats["airfield_surface_m2"] = {k: round(g.area, 1) for k, g in patches.items()}
        stats["airfield_width_estimates"] = sum(1 for f in air_items if f.kind in ("runway", "taxiway")
                                                and not layers.parse_length(f.tags.get("width")))
    port_features = features + shelter
    pier_shapes, fixed_port = [], shapely.Polygon()
    terminals, fallback = maritime.terminals(port_features) if opts.water else ([], [])
    port_obstacles = shapely.Polygon()
    if opts.water and (terminals or fallback or shelter or any(f.kind == "pier" for f in features)):
        port_obstacles = maritime.obstacles(features, footprints, streets)
        mesh = MeshBuilder()
        pier_shapes, fixed_port, works = maritime.structures(
            port_features, area, levels, port_obstacles, hf, elevation, mesh, enhanced, streets)
        stats["maritime"] = dict(sites=maritime.inventory(port_features, area), works=works,
                                 triangles=mesh.triangle_count, surfaces=int(not mesh.empty),
                                 water_render_offset_m=maritime.RENDER_OFFSET)
        if not mesh.empty:
            nodes.append(Node(f"Piers{col}", [(mesh, pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))[0])]))

    # ---- cierres: rejas, muros y setos
    if opts.barriers:
        wet, quay_strip = quay_walls.keep_out(quays)
        blocked_lines = unary_union([*footprints, *([streets.carriage, streets.decks] if streets else []), *([wet] if wet is not None else []),
                                     *([portal_plan.hole] if portal_plan is not None else [])])  # fmt: skip
        barrier_meshes, stats["barriers"] = barriers.build(features, hf, own_area, blocked_lines, quay_strip)
        prims = []
        for name, mesh in barrier_meshes.items():
            if mesh.empty:
                continue
            if name == "Walls":
                index = pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))[0]
            elif name == "Hedges":
                index = material("Leaves", image=textures.leaves(), repeat=True, roughness=0.9, double_sided=True)
            else:
                index = material("Fences", image=textures.fence(), image_mime="image/png", repeat=True, roughness=0.6, metallic=0.3, double_sided=True, alpha_cutoff=0.5)
            prims.append((mesh, index))
        if prims:
            nodes.append(Node(f"Barriers{col}", prims))
        if grime_site is not None:
            grime_site.surfaces(barrier_meshes.get("Walls"), "wall")

    # ---- antejardines, rejas y medianeros de las casas (ver ``mapgen.frontyards``)
    garden_trees = []
    if opts.barriers and opts.front_yards and records:
        say(0.79, "Cerrando antejardines")
        yard_out = [*([streets.carriage, streets.decks, streets._raised, streets.paths] if streets else []), water_geom,
                    *([portal_plan.hole] if portal_plan is not None else [])]  # fmt: skip
        separate = casas_barrio.separate_walks(features, records, own_area) if housing and streets else None
        lots, party = frontyards.plan(records, features, rules, own_area, lat=opts.lat, lon=opts.lon, climate=veg.code, urban=urban,
                                      seed=opts.seed, separate_walks=separate, keep_out=unary_union([g for g in yard_out if g is not None and not g.is_empty]))  # fmt: skip
        if housing and opts.facade_details:
            fronts, counts, garden_trees = casas_barrio.build(
                records, features, lots, lambda x, y: chunks[chunk_of(x, y)].name,
                streets.carriage if streets else None, own_area,
                lambda x, y: roof_refs.get(chunk_of(x, y)),
                [Point(*proj.to_local(el["lat"], el["lon"])) for el in osm.get("elements", [])
                 if el.get("type") == "node" and el.get("tags", {}).get("entrance") in ("yes", "main", "home")
                 and "lat" in el and "lon" in el], cameras=used_photos, fetcher=fetcher)
            if opts.trees and separate is not None:
                garden_trees += casas_evidence.verge(separate, streets.carriage, streets.paths, lots,
                                                     lambda x, y: roof_refs.get(chunk_of(x, y)))
            if fronts:
                street_material = material("HouseStreet", image=casas_barrio.atlas(), double_sided=True)
                nodes.extend(Node(f"HouseFront_{tile}", [(mesh, street_material)]) for tile, mesh in fronts.items())
                stats.update(counts)
        if lots:
            yard_mats = {"Grass": ground_material("grass"), "Gravel": ground_material("gravel"),
                         "Paving": pbr("Sidewalks", "sidewalk", lambda: dict(image=textures.pavement(), repeat=True, roughness=0.9))}  # fmt: skip
            by_tile, yard_stats = frontyards.build(lots, party, lambda xy: hf.sample(xy[:, 0], xy[:, 1]), lambda x, y: chunks[chunk_of(x, y)].name,
                                                   {k: v[1] for k, v in yard_mats.items()})  # fmt: skip
            if separate is not None and not separate.is_empty:
                # Solo rellenar tramos ausentes en la capa de calles.
                blockers = [*yard_out, streets.sidewalks, *footprints]
                missing = separate.difference(unary_union([g for g in blockers if g is not None and not g.is_empty]))
                for part in layers.polygons_of(missing):
                    tile = chunks[chunk_of(part.centroid.x, part.centroid.y)].name
                    paving = by_tile.setdefault(tile, {}).setdefault("Paving", MeshBuilder())
                    layers.drape(paving, part, hf, part.bounds, 5, .06, yard_mats["Paving"][1] or 2)
                stats["house_walks_m2"] = round(missing.area, 1)
            yard_index: dict[str, int] = {}

            def yard_material(name: str) -> int:  # los mismos materiales de las rejas y muros de OSM, creados una vez
                if name not in yard_index:
                    if name == "Walls":
                        yard_index[name] = pbr("Concrete", "concrete", lambda: dict(image=textures.concrete(), repeat=True, roughness=0.9))[0]
                    elif name == "Fences":
                        yard_index[name] = material("Fences", image=textures.fence(), image_mime="image/png", repeat=True, roughness=0.6, metallic=0.3,
                                                    double_sided=True, alpha_cutoff=0.5)  # fmt: skip
                    elif name in ("Hedges", "Shrubs"):
                        yard_index[name] = material("Leaves", image=textures.leaves(), repeat=True, roughness=0.9, double_sided=True)
                    else:
                        yard_index[name] = yard_mats[name][0]
                return yard_index[name]

            for tile, made in sorted(by_tile.items()):
                solid = [(mesh, yard_material(name)) for name, mesh in made.items() if name in ("Walls", "Fences", "Hedges") and not mesh.empty]
                flat = [(mesh, yard_material(name)) for name, mesh in made.items() if name not in ("Walls", "Fences", "Hedges") and not mesh.empty]
                if solid:
                    nodes.append(Node(f"FrontFences_{tile}{col}", solid))
                if flat:
                    nodes.append(Node(f"FrontYards_{tile}", flat))
            if yard_stats["front_yards"]:
                stats.update(yard_stats)

    def ground_z(xy: np.ndarray) -> np.ndarray:
        z = hf.sample(xy[:, 0], xy[:, 1])
        return z + streets.ground_offset(xy[:, 0], xy[:, 1]) if streets else z

    def seat_z(xy: np.ndarray, yaw, prims, on_platform=False) -> np.ndarray:
        """Altura donde apoyar cada copia de un mueble: la más alta del suelo bajo lo que toca el suelo."""
        if not len(xy):
            return np.zeros(0)
        contact = layers.contact_box([m for m, _ in prims])
        z = layers.ground_under(ground_z, xy, yaw, contact)[0]
        if on_platform and opts.roads and opts.rails and railway.platform_spots:
            raised = stations.platform_seats(railway.platform_spots, xy, yaw, contact, z)
            if np.any(raised > z):
                stats["platform_furniture"] = stats.get("platform_furniture", 0) + int(np.sum(raised > z))
            return raised
        return z

    def seat_tilted(xy: np.ndarray, yaw, prims) -> np.ndarray:
        """Columnas (z, dz/dx, dz/dy) para un objeto que sigue la pendiente del suelo: autos, bicicleteros."""
        if not len(xy):
            return np.zeros((0, 3))
        z, gx, gy, _ = layers.ground_plane(ground_z, xy, yaw, layers.contact_box([m for m, _ in prims]))
        return np.column_stack([z, gx, gy])

    LAMP_COLOUR = props.kelvin_rgb(opts.light_temperature)

    fleet_models = {}
    distant = {}

    def register_vehicle(fleet, key, kind, tone, livery=None):
        # Sin una segunda malla propia se conserva el modelo original en ambos niveles.
        if not enhanced or key in distant:
            return
        custom = opts.models_dir and (Path(opts.models_dir) / f"{key}.glb").is_file()
        if custom and (Path(opts.models_dir) / f"{key}_far.glb").is_file():
            distant[key] = model_prims(key + "_far", lambda: {})[0]
        elif kind != "bus" and not custom:
            distant[key] = model_prims(key + "_far", lambda: vehicles.build(
                kind, tone, livery, fleet.curb_side, "full", fleet.liveries))[0]
        else:
            distant[key] = fleet_models[key][0]


    prop_library = Library(notes) if enhanced and rules["asset_library"] else None

    def model_prims(key: str, builtin, copies=0, lamp_height=None) -> tuple[list, float]:
        """Primitivas de un modelo (propio si existe en ``models_dir``) y su altura."""
        shared_vehicle = enhanced and key.startswith(("car_", "truck_", "bus_", "moto_", "semi_"))
        if shared_vehicle and key in fleet_models:
            return fleet_models[key]
        path = Path(opts.models_dir) / f"{key}.glb" if opts.models_dir else None
        custom = path and path.is_file()
        selected = prop_library.select(key, copies) if prop_library and not custom else None
        if custom or selected:
            prims = []
            scale = float(rules["vehicles"]["model_scale"].get(key.removesuffix("_far"), 1.0)) if key.startswith(
                ("car_", "truck_", "semi_", "bus_", "moto_", "bike_rack_")
            ) else 1.0
            if not math.isfinite(scale) or scale <= 0:
                raise ValueError(f"Escala de vehículo inválida para {key}")
            if selected and lamp_height is not None:
                scale = lamp_height / float(selected[0][0].arrays()[0][:, 2].max())
            for mesh, mat in selected or load_glb(str(path)):
                if scale != 1.0:
                    pos, normal, uv, colour, indices = mesh.arrays()
                    attributes = mesh.attributes()
                    mesh = MeshBuilder()
                    mesh.add(pos * scale, normal, indices, uv, colour, attributes)
                mat.name = f"{key}_{mat.name}"
                materials.append(mat)
                prims.append((mesh, len(materials) - 1))
        else:
            mat_index = {
                "leaves": lambda: material("Leaves", image=textures.leaves(), repeat=True, roughness=0.9, double_sided=True),
                "grass": lambda: material("GrassCards", image=textures.grass_cards(), image_mime="image/png", roughness=0.9, alpha_cutoff=0.4),
                "cards": lambda: material("LeafCards", image=textures.leaf_cards(), image_mime="image/png", roughness=0.85, alpha_cutoff=0.45),
                "autumn_cards": lambda: material("LeafCardsAutumn", image=trees.autumn_cards(textures.leaf_cards()), image_mime="image/png",
                                                 roughness=0.85, alpha_cutoff=0.45),
                "bark": lambda: material("Bark", image=textures.bark(), normal_image=textures.bark_relief(), repeat=True, roughness=0.95),
                "props": lambda: finish(detail_surfaces.BENCH) if key == "bench" else material("Props", roughness=0.55, metallic=0.3),
                "paint": lambda: material("CarPaint", roughness=0.35, metallic=0.35),
                "rubber": lambda: material("Tyres", roughness=0.83),
                "alloy": lambda: material("Alloy", roughness=0.28, metallic=0.7),
                "tinted": lambda: material("CarTint", roughness=.12, metallic=.15, color=(1.,1.,1.,.53), double_sided=True),
                "headlights": lambda: material("CarLights", roughness=.16, emissive=(1.,.88,.69) if opts.night_lights else None),
                "taillights": lambda: material("TailLights", roughness=.16, emissive=(.8,.007,.002) if opts.night_lights else None),
                "glass": lambda: material("CarGlass", roughness=0.08, metallic=0.55),
                "people": lambda: material("People", roughness=0.85),
                "hull": lambda: material("BoatHull", roughness=0.3, metallic=0.1),
                "soil": lambda: material("TreePits", roughness=0.95),
                "glow": lambda: material("LampGlow", roughness=0.4, emissive=LAMP_COLOUR, emissive_strength=3.0) if opts.night_lights
                else material("Props", roughness=0.55, metallic=0.3),
            }
            prims = [(mesh, mat_index[name]()) for name, mesh in builtin().items() if not mesh.empty]
        if selected:
            prop_library.bind(key, prims[0][1], materials, scale)
        top = max(float(mesh.arrays()[0][:, 2].max()) for mesh, _ in prims)
        if shared_vehicle:
            fleet_models[key] = prims, top
        return prims, top

    # ---- detalles de la ciudad: líneas de playas y canchas, juegos, tumbas, fuentes y monumentos
    detail_rule = rules["details"]
    details: list = []
    details_keep = None
    retail_keep = None
    if opts.urban_details and detail_rule["enabled"]:
        say(0.835, "Pintando canchas y poniendo monumentos")
        if detail_rule["osm"]:
            details = city_details()
        city_extras.MAX_HEADSTONES = int(detail_rule["max_headstones"])
        built = unary_union(footprints) if footprints else None
        road_carriage = streets.carriage if streets is not None and streets.carriage is not None and not streets.carriage.is_empty else None
        def ground_xy(xs, ys):
            return ground_z(np.column_stack([np.atleast_1d(xs), np.atleast_1d(ys)]))

        bases = [rec for rec in records if rec.get("pedestal") and "top" in rec]
        base_tree = shapely.STRtree([rec["poly"] for rec in bases]) if bases else None

        def pedestal_top(x: float, y: float):
            """Techo del edificio-pedestal bajo una estatua grande, o None."""
            if base_tree is None:
                return None
            hits = base_tree.query(Point(x, y), predicate="within")
            return float(max(bases[int(i)]["top"] for i in hits)) if len(hits) else None

        stone = MeshBuilder()
        made = city_extras.build(features, details, hf, own_area, built, carriage=road_carriage, ground=ground_xy, pedestal_top=pedestal_top, stone=stone)
        details_keep = made["keep_out"]
        if opts.facade_details:
            retail_keep = store_site.build(made, records, features, own_area, hf, ground_xy, built, streets)
            if retail_keep is not None:
                details_keep = retail_keep if details_keep is None else details_keep.union(retail_keep)
        city_prims = []
        if not made["objects"].empty:
            city_prims.append((made["objects"], material("CityDetails", roughness=0.7)))
        if not stone.empty:
            city_prims.append((stone, finish(detail_surfaces.MINERAL)))
        if city_prims:
            nodes.append(Node(f"CityDetails{col}", city_prims))
        if not made["paint"].empty:
            nodes.append(Node("GroundLines", [(made["paint"], material("Markings", color=(0.92, 0.92, 0.88, 1.0), roughness=0.6))]))
        if not made["courts"].empty:
            nodes.append(Node(f"Courts{col}", [(made["courts"], material("Courts", roughness=0.8))]))
        if not made["bronze"].empty:
            nodes.append(Node(f"MonumentBronze{col}", [(made["bronze"], material("Bronze", metallic=0.8, roughness=0.45))]))
        if not made["uplights"].empty:
            glow = dict(emissive=(1.0, 0.82, 0.55), emissive_strength=2.5) if opts.night_lights else {}
            nodes.append(Node(f"MonumentLights{col}", [(made["uplights"], material("Uplights", roughness=0.4, **glow))]))
        if not made["water"].empty:
            nodes.append(Node("FountainWater", [(made["water"], material("FountainWater", color=(0.1, 0.24, 0.27, 1.0), roughness=0.05))]))
        if streets is not None and details_keep is not None:
            shapely.prepare(details_keep)
            for kind, rows in streets.props.items():
                streets.props[kind] = [row for row in rows if not details_keep.contains(Point(row[0], row[1]))]
        stats.update({f"details_{k}": v for k, v in made["counts"].items() if v})
        if opts.roads and streets is not None:
            street_made = city_extras.build_street(features, details, hf, own_area, rules, road_carriage, built, ground_xy)
            if not street_made["objects"].empty:
                nodes.append(Node(f"StreetDetails{col}", [(street_made["objects"], material("CityDetails", roughness=0.7))]))
            if street_made["names"]:
                xy = np.array([[x, y] for x, y, _ in street_made["names"]])
                poles, plates, atlas = road_signs.name_blades(street_made["names"], ground_z(xy), rules)
                nodes.append(Node("StreetNames", [(poles, material("Props", roughness=0.55, metallic=0.3)),
                                                  (plates, material("StreetNameSigns", image=atlas, image_mime="image/png", roughness=0.5))]))  # fmt: skip
            if street_made["keep_out"] is not None:
                details_keep = street_made["keep_out"] if details_keep is None else details_keep.union(street_made["keep_out"])
                shapely.prepare(details_keep)
                for kind, rows in streets.props.items():
                    streets.props[kind] = [row for row in rows if not details_keep.contains(Point(row[0], row[1]))]
            stats.update({k: v for k, v in street_made["counts"].items() if v})
            # Nombre de la estación y logo de la red en los accesos y en los andenes (ver ``mapgen.stations``).
            st_rule = rules.get("station_signs", {})
            st_platforms = railway.platform_spots if opts.rails else []
            if st_rule.get("enabled", True) and (street_made["entrances"] or st_platforms):
                st_pad = stations.REACH / 111000.0
                st_known = stations.fetch(fetcher, geo_box[0] - st_pad, geo_box[1] - st_pad / max(0.2, math.cos(math.radians(opts.lat))),
                                          geo_box[2] + st_pad, geo_box[3] + st_pad / max(0.2, math.cos(math.radians(opts.lat))), proj)  # fmt: skip
                st_rows = []  # (tipo, x, y, z, hacia afuera, en fachada, nombre, Q de la red)
                for ex, ey, ez, eout, inside, ef in street_made["entrances"]:
                    st_tags = stations.station_for(Point(ex, ey), st_known)
                    st_rows.append(("entrance", ex, ey, ez, eout, inside, stations.name_of(ef.tags, st_tags), stations.network_qids(ef.tags, st_tags)))
                for st_poly, st_top, st_tags_own in st_platforms:
                    st_tags = stations.station_for(st_poly.centroid, st_known)
                    st_name = stations.name_of(st_tags_own, st_tags)
                    for st_c, st_along in stations.board_spots(st_poly, float(st_rule.get("board_every", stations.BOARD_EVERY))):
                        if own_area.contains(Point(*st_c)):
                            st_rows.append(("platform", st_c[0], st_c[1], float(np.atleast_1d(st_top(np.array([st_c[0]]), np.array([st_c[1]])))[0]),
                                            st_along, False, st_name, stations.network_qids(st_tags_own, st_tags)))  # fmt: skip
                st_logos: dict = {}
                st_asks = {q for row in st_rows for q in row[7]}
                if st_asks and st_rule.get("logos", True):
                    try:
                        st_logos = brands.fetch_logos(fetcher, st_asks)
                    except (FetchError, OSError, ValueError) as exc:
                        notes.append(f"No se pudieron leer los logos de las redes de transporte: {exc}")
                st_names = sorted({row[6] for row in st_rows if row[6]})
                st_used = [st_logos[q] for q in sorted(st_logos)]
                st_poles, st_boards, st_marks = MeshBuilder(), MeshBuilder(), MeshBuilder()
                if st_names:
                    st_sheet, st_glow = streetlife.sign_atlas(st_names, [stations.SIGN_SEED] * len(st_names))
                if st_used:
                    st_logo_sheet, st_logo_glow = brands.atlas(st_used)
                st_count = {"station_name_boards": 0, "station_logos": 0}
                for kind_, sx, sy, sz, sdir, inside, sname, sq in st_rows:
                    slogo = next((st_logos[q] for q in sq if q in st_logos), None)
                    suv = streetlife.sign_uv(st_names.index(sname), len(st_names)) if sname else None
                    centre = np.array([sx, sy])
                    if kind_ == "platform":
                        if suv is None:
                            continue
                        z0 = sz + stations.BOARD_LIFT
                        stations.board_poles(st_poles, centre, sdir, sz, z0 + stations.BOARD_HEIGHT, stations.BOARD_WIDTH)
                        stations.two_faces(lambda *a: streetlife.add_sign(st_boards, *a[:5], a[5], tall=a[6]), centre, sdir,
                                           stations.BOARD_WIDTH, z0, suv, stations.BOARD_HEIGHT)  # fmt: skip
                        st_count["station_name_boards"] += 1
                        if slogo is not None:  # el logo de la red, al lado de la placa
                            l_wide = stations.BOARD_HEIGHT * 1.2 * min(2.5, slogo.aspect)
                            l_c = centre + np.asarray(sdir) * (stations.BOARD_WIDTH / 2 + l_wide / 2 + 0.1)
                            stations.two_faces(lambda *a: streetlife.add_sign(st_marks, *a[:5], a[5], tall=a[6]), l_c, sdir,
                                               l_wide, z0 - 0.05, slogo.uv, l_wide / slogo.aspect)  # fmt: skip
                            stations.board_poles(st_poles, l_c, sdir, sz, z0 - 0.05, l_wide * 0.3)
                            st_count["station_logos"] += 1
                        continue
                    along = np.array([sdir[1], -sdir[0]])  # a lo largo de la fachada o de la vereda
                    if inside:  # sobre el vano del acceso en la fachada (ver ``extras.subway_doorway``)
                        if suv is not None:
                            streetlife.add_sign(st_boards, centre + sdir * 0.13, along, sdir, 2.2, sz + 3.35, suv, tall=0.45)
                            st_count["station_name_boards"] += 1
                        if slogo is not None:
                            l_tall = 0.38
                            streetlife.add_sign(st_marks, centre + sdir * 0.52 - along * 0.75, along, sdir, l_tall * slogo.aspect, sz + 2.81, slogo.uv, tall=l_tall)
                            st_count["station_logos"] += 1
                        continue
                    # Tótem junto a la vereda (ver ``extras.subway_totem``): el logo en el cubo y el nombre bajo él.
                    if slogo is not None:
                        stations.cube_faces(lambda *a: streetlife.add_sign(st_marks, *a[:5], a[5], tall=a[6]), centre, sz + 2.72, slogo.uv)
                        st_count["station_logos"] += 1
                    if suv is not None:
                        stations.two_faces(lambda *a: streetlife.add_sign(st_boards, *a[:5], a[5], tall=a[6]), centre, along, 1.6, sz + 2.15, suv, 0.4)
                        st_count["station_name_boards"] += 1
                st_prims = []
                if not st_poles.empty:
                    st_prims.append((st_poles, material("Props", roughness=0.55, metallic=0.3)))
                if not st_boards.empty:
                    glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=st_glow, emissive_strength=0.9) if opts.night_lights else {}
                    st_prims.append((st_boards, material("StationNames", image=st_sheet, image_mime="image/png", roughness=0.5, **glow)))
                if not st_marks.empty:
                    glow = dict(emissive=(1.0, 1.0, 1.0), emissive_image=st_logo_glow, emissive_strength=0.9) if opts.night_lights else {}
                    st_prims.append((st_marks, material("StationLogos", image=st_logo_sheet, image_mime="image/png", roughness=0.5, **glow)))
                    used_logos = used_logos + [l for l in st_used if l.qid not in {u.qid for u in used_logos}]
                if st_prims:
                    nodes.append(Node("StationSigns", st_prims))
                stats.update({k: v for k, v in st_count.items() if v})
                if st_names:
                    stats["station_names"] = st_names
        built_up = city_extras.build_structures(details, features, hf, own_area, records if opts.buildings else None, ground_xy, opts.lat > 0, built)
        if not built_up["objects"].empty or not built_up["steps"].empty:
            prims = []
            if not built_up["objects"].empty:
                prims.append((built_up["objects"], material("CityDetails", roughness=.7)))
            if not built_up["steps"].empty:
                prims.append((built_up["steps"], finish(detail_surfaces.MINERAL)))
            nodes.append(Node(f"Structures{col}", prims))
        if not built_up["panels"].empty:
            nodes.append(Node("SolarPanels", [(built_up["panels"], material("SolarPanels", roughness=0.15, metallic=0.4))]))
        if built_up["keep_out"] is not None:
            details_keep = built_up["keep_out"] if details_keep is None else details_keep.union(built_up["keep_out"])
        stats.update({k: v for k, v in built_up["counts"].items() if v})
        if detail_rule["house_numbers"] and opts.buildings and records:
            roads_only = [f for f in features if f.kind == "road"]
            numbers = city_extras.house_numbers(osm, records, proj, roads_only, ground_xy)
            if numbers:
                plates, atlas = road_signs.number_plates(numbers, rules)
                nodes.append(Node("HouseNumbers", [(plates, material("HouseNumbers", image=atlas, image_mime="image/png", roughness=0.4))]))
                stats["house_numbers"] = min(len(numbers), road_signs.MAX_NUMBERS)
    if opts.buildings and rules["occluders"]["enabled"] and records:
        blockers = city_extras.occluders(records)
        if not blockers.empty:
            nodes.append(Node("BuildingOccluders-occonly", [(blockers, material("Occluders", roughness=1.0))]))
            stats["occluders"] = blockers.triangle_count

    # Reserve imported parcels before synthetic planting. Crop geometry follows the observed trunks.
    fields = [f for f in features if f.kind == "ground" and agriculture.classify(f.tags)] if opts.ground == "tiled" else []
    if opts.ground == "tiled" and opts.agriculture:
        fields = [Feature(f.kind, f.geom, f.tags, f.osm_id) for f in fields]
        fields += agriculture.read(opts.agriculture, proj, own_area, houses, fields)
    agriculture_date = opts.date  # antes de la fecha de referencia del arbolado
    # ---- árboles
    from . import regional_trees

    tree_points = []
    tree_evidence = []
    tree_conflicts = []
    tree_passages = []
    road_graph = None
    habitat = veg
    planted_mix = veg.planted_mix()
    trunk_xy = np.zeros((0, 2))  # dónde quedó cada árbol: al pie crece pasto que la cortadora no alcanza
    species_count: dict[str, int] = {}
    season: dict = {}
    if opts.trees:
        say(0.84, "Plantando árboles")
        rng = np.random.default_rng(opts.seed)
        # Fecha del follaje (estación según el hemisferio, ver ``mapgen.trees``); queda en las opciones para que un
        # mapa agrandado después use la misma.
        season_day = trees.scene_date(opts.date, (rules.get("atmosphere") or {}).get("month"))
        if season_day is not None:
            opts.date = season_day.isoformat()
        tree_day = season_day or trees.REFERENCE_DAY  # para la edad de árboles y calles
        # Cada entrada: (x, y, etiquetas, origen, clave). Árboles de una misma hilera comparten clave, y con ella especie.
        # Un sexto campo opcional es la semilla propia del árbol (su ``osm_id``); sin él, su posición en la lista.
        observed = regional_trees.observations(opts.tree_inventory, proj, own_area, features, tree_conflicts)
        local = climate.classify(opts.lat, opts.lon, elevation) if piece and piece.local_tree_climate else veg
        habitat = regional_trees.habitat(local, opts.lat, opts.lon)
        habitat = regional_trees.region(rules.get("tree_regions", []), habitat, opts.lat, opts.lon)
        planted_mix = regional_trees.palette(observed, habitat.planted_mix())
        planted = [(f.geom.x, f.geom.y, f.tags, "tree", None, f.osm_id) for f in observed]
        planted.extend(public_trees)
        for f in features:
            if f.kind == "tree_row":
                line = f.geom.intersection(own_area)
                if isinstance(line, LineString) and line.length > 4:
                    # Hilera: una especie, a distancia regular según su porte (ver ``mapgen.trees``).
                    family, row_tags = regional_trees.resolve(f.tags, _hash(f.osm_id, 7), opts.lat, planted_mix)
                    form, _ = trees.look(family, row_tags, f.osm_id, habitat.code)
                    planted += [(x, y, f.tags, "row", f.osm_id) for x, y in trees.row_points(line, trees.ROW_SPACING.get(form, 8.0))]
        street_roads = [f for f in features if f.kind == "road" and isinstance(f.geom, LineString)]
        new_streets = {("street", f.osm_id) for f in street_roads if trees.recent(f.tags, tree_day)}  # calles recién abiertas
        # Árboles sueltos de OSM sin especie a lo largo de una misma calle: una hilera, con una sola especie.
        loose = [k for k, p in enumerate(planted) if p[3] == "tree" and not trees.genus_of(p[2]) and not props.tagged_species(p[2])]
        for k, row in zip(loose, trees.street_neighbours([(planted[k][0], planted[k][1]) for k in loose], street_roads)):
            if row is not None:
                planted[k] = (*planted[k][:4], row, planted[k][5])
        if streets:
            street_xy = [(x, y) for x, y, _ in streets.props.get("street_trees", [])]
            planted += [(x, y, {}, "street", row) for (x, y), row in zip(street_xy, trees.street_keys(street_xy, street_roads))]
        blocked = unary_union([*footprints, water_geom, airfield_geom, *([streets.carriage, streets.decks] if streets else []),
                               *([portal_plan.hole.buffer(0.5)] if portal_plan is not None else []), *([details_keep] if details_keep is not None else [])])  # fmt: skip
        budget = max(0, opts.max_trees - len(planted))
        for kind, spacing in (("wood", habitat.profile["wood"]), ("park", habitat.profile["park"])):
            for f in features:
                if f.kind != kind or budget <= 0:
                    continue
                zone = f.geom.intersection(own_area).difference(blocked.buffer(1.5))
                found = layers.scatter_points(zone, spacing, rng, budget)
                budget -= len(found)
                planted += [(px, py, f.tags, kind, None) for px, py in found]
        # Matorral y brezal de OSM: arbustos bajos, que cuestan muy pocos triángulos.
        scrub_budget = min(budget, opts.max_trees // 3)
        for f in features:
            if f.kind != "ground" or f.tags.get("natural") not in ("scrub", "heath", "shrubbery") or scrub_budget <= 0:
                continue
            zone = f.geom.intersection(own_area).difference(blocked.buffer(1.0))
            found = layers.scatter_points(zone, 6.0, rng, scrub_budget)
            scrub_budget -= len(found)
            budget -= len(found)
            planted += [(px, py, f.tags, "scrub", None) for px, py in found]
        # Arbustos en el borde de parques y jardines, en grupos con huecos: en los jardines, más tupidos.
        border_budget = min(budget, opts.max_trees // 4)
        paths_zone = streets.paths.buffer(0.8) if streets and streets.paths is not None else None
        for f in features:
            if f.kind != "park" or border_budget <= 0 or f.geom.area < 150.0:
                continue
            garden = f.tags.get("leisure") == "garden"
            line = f.geom.intersection(own_area).buffer(-1.2, join_style="mitre")
            if line.is_empty:
                continue
            found = layers.border_points(line.boundary, 2.2 if garden else 3.5, -0.15 if garden else 0.25)
            if len(found):
                keep = ~shapely.contains_xy(blocked.buffer(1.0), found[:, 0], found[:, 1])
                if paths_zone is not None and not paths_zone.is_empty:
                    keep &= ~shapely.contains_xy(paths_zone, found[:, 0], found[:, 1])
                found = found[keep][:border_budget]
            border_budget -= len(found)
            budget -= len(found)
            planted += [(float(px), float(py), {}, "border", None) for px, py in found]
            stats["border_shrubs"] = stats.get("border_shrubs", 0) + len(found)
        if seen_trees and budget > 0:
            # Árboles que se ven en la imagen: no dentro de un bosque o parque ya plantado, ni pegados a un árbol de OSM.
            spots = np.concatenate(seen_trees)
            filled = unary_union([f.geom for f in features if f.kind in ("wood", "park")] + [blocked.buffer(1.5)])
            spots = spots[~shapely.contains_xy(filled, spots[:, 0], spots[:, 1])]
            if piece:
                spots = spots[piece.inside(spots[:, 0], spots[:, 1])]
            if planted and len(spots):
                known = shapely.STRtree(shapely.points([(p[0], p[1]) for p in planted]))
                near = known.query(shapely.points(spots), predicate="dwithin", distance=5.0)[0]
                spots = np.delete(spots, np.unique(near), axis=0)
            rng.shuffle(spots)
            spots = spots[:budget]
            planted += [(float(px), float(py), {}, "imagery", None) for px, py in spots]
            stats["trees_from_imagery"] = len(spots)
        if garden_trees and len(planted) < opts.max_trees:
            known = shapely.STRtree([Point(*p[:2]) for p in planted])
            extras = [p for p in garden_trees if not len(known.query(Point(*p[:2]), predicate="dwithin", distance=4))
                      and not blocked.contains(Point(*p[:2]))]
            extras = extras[:opts.max_trees - len(planted)]
            planted.extend(extras)
        # También se reserva el suelo de capas desactivadas en la exportación.
        hidden_surfaces = [f.geom for f in houses]
        if not opts.buildings:
            hidden_surfaces.extend(f.geom for f in features if f.kind in ("building", "building_part"))
        if not opts.water:
            hidden_surfaces.extend([sea, *(f.geom for f in features if f.kind == "water")])
            hidden_surfaces.extend(f.geom.buffer(water_levels.stream_width(f.tags) / 2) for f in features
                                   if f.kind == "waterway" and f.tags.get("tunnel") not in ("yes", "culvert"))
        if not opts.roads:
            ways = (classify_way(f, rules) for f in street_roads)
            hidden_surfaces.extend(w.line.buffer(w.width / 2) for w in ways if w and w.kind == "road")
        axes = list(rail_axes)
        if streets is not None:
            axes.extend(LineString(track.xy) for track in tracks if track.xy is not None and len(track.xy) >= 2)
        rail_index = shapely.STRtree(axes) if axes else None
        road_index = None
        if streets and streets.carriage is not None and not streets.carriage.is_empty:
            road_index = shapely.STRtree(shapely.get_parts(streets.carriage.boundary))
        # Preserve a passage at mapped doors and paths, not the entire sidewalk:
        # trees in planting pits are expected between the curb and walking line.
        passages = [Point(*proj.to_local(el["lat"], el["lon"])) for el in osm.get("elements", [])
                    if el.get("type") == "node" and "lat" in el and "lon" in el and
                    ((el.get("tags") or {}).get("entrance") not in (None, "no") or
                     (el.get("tags") or {}).get("barrier") in ("gate", "lift_gate"))]
        for rec in records:
            report = rec.get("house_report", {})
            door = report.get("estimated", {}).get("door_xy") or report.get("osm", {}).get("door_xy")
            if door:
                passages.append(Point(*door))
        from . import tree_passages as passage_plan

        def passage_graph():
            nonlocal road_graph
            if road_graph is None:
                road_graph = roadgraph.build(osm, proj, bounds, tunnel_portals.Field(hf, portal_plan) if portal_plan is not None else hf,
                                             rules, country, urban, streets, clip=piece.clip if piece else None)
            return road_graph

        def trunk_radius(entry):
            # Circumscribe the square gameplay collider regardless of final yaw.
            seed = entry[5]
            family, tags = regional_trees.resolve(entry[2], _hash(entry[4] if entry[4] is not None else seed, 7), opts.lat, planted_mix)
            lo, hi = habitat.heights(family)
            if family == "broadleaf" and trees.genus_of(tags) == "samanea":
                lo, hi = 12., 24.
            if family == "palm" and trees.genus_of(tags) == "jubaea":
                lo, hi = 10., 17.
            height = trees.size(family, tags, lo, hi, entry[4], seed)[0]
            return max(.20, .025 * min(45., height) * 2**.5)

        routes = [line for line in streets.lines if line["kind"] == "path" and not line["bridge"] and len(line["points"]) >= 2] if streets else []
        clearance = unary_union([blocked.buffer(0.3), *hidden_surfaces, *(line.buffer(3.60) for line in axes)])
        parcels = unary_union([f.geom for f in (*features, *fields) if f.tags.get("landuse") in
                               ("orchard", "vineyard", "farmland", "greenhouse_horticulture")])
        planted, passage_index, dropped = passage_plan.reserve(
            planted, passages, routes, clearance, nodes, passage_graph, trunk_radius, tree_passages)
        if dropped:
            stats["tree_sites_in_passages"] = dropped
        planted = regional_trees.clear_sites(planted, clearance, parcels, opts.max_trees)
        if garden_trees:
            stats["house_trees_estimated"] = sum(p[3] == "garden" for p in planted)
        if planted:
            xy = np.array([[p[0], p[1]] for p in planted])
            trunk_xy = xy
            z = ground_z(xy)
            groups: dict[tuple, list] = {}
            chosen = []
            stakes = []  # tutores de los árboles recién plantados
            states: dict[str, int] = {}
            # Las observaciones recuperadas no deben cambiar las semillas del resto del arbolado.
            recovered = {tuple(p["position"]) for p in tree_passages if p["reason"] == "lateral_route"}
            index = -1
            for entry, pz in zip(planted, z):
                if (entry[0], -entry[1]) not in recovered:
                    index += 1
                px, py, tags, origin, key = entry[:5]
                seed = entry[5] if len(entry) > 5 and entry[5] else index
                # Lo plantado a mano (calles, parques, árboles sueltos) nunca es matorral; el monte sí puede serlo.
                wild = origin in ("wood", "scrub") or (origin == "imagery" and not urban)  # en ciudad, lo que se ve son árboles plantados
                mix = habitat.mix if wild else planted_mix
                chance = _hash(key, 7) if key is not None else _hash(seed, 7)
                species, tags = regional_trees.resolve(tags, chance, opts.lat, mix)
                tree_evidence.append(regional_trees.provenance(entry, tags))
                if (origin == "scrub" and species != "shrub" and _hash(index, 11) < 0.85) or origin == "border":
                    species = "shrub"
                chosen.append(species)
                # Forma de copa, tono, edad y tamaño (ver ``mapgen.trees``): una hilera comparte los suyos.
                form, tone = trees.look(species, tags, key if key is not None else seed, habitat.code)
                state = "leaf" if season_day is None else trees.foliage(trees.deciduous(species, tags, habitat.code, key if key is not None else seed),
                                                                         season_day, opts.lat, habitat.code, key if key is not None else seed)  # fmt: skip
                tone = trees.season_tone(tone, state, tags)
                states[state] = states.get(state, 0) + 1
                young = trees.is_young(species, origin, tags, key, tree_day, key in new_streets)
                stout = species == "palm" and trees.genus_of(tags) == "jubaea"
                low, high = (10.0, 17.0) if stout else habitat.heights(species)
                if species == "broadleaf" and trees.genus_of(tags) == "samanea":
                    low, high = 12.0, 24.0
                height, width, crown = trees.size(species, tags, low, high, key, seed, use_tags=origin not in ("scrub", "border"), young=young)
                measured = origin == "tree" and trees._metres(tags.get("height"))
                height = min(max(height, 0.6 if measured or species == "shrub" else 2.5), 45.0)
                count = trees.VARIANTS.get(form, 3) if species == "broadleaf" else props.TREE_SPECIES[species][2]
                if stout:
                    count = 4
                variant = min(count - 1, int(_hash(seed, 9) * count))
                base = "shrub" if species == "shrub" else f"tree_{species}"
                if opts.models_dir and (Path(opts.models_dir) / (f"{base}_{variant + 1}.glb" if variant else f"{base}.glb")).is_file():
                    form, tone = species, "mid"  # modelo propio: se usa tal cual para todas las formas y tonos
                if young and urban:
                    stakes.append((px, py, pz, _hash(seed, 51) * np.pi, 1.0, 1.0))
                groups.setdefault((species, form, tone, variant, stout), []).append((px, py, pz, rng.uniform(0, 2 * np.pi), width, height, np.nan if crown is None else crown))
                tree_points.append(_godot(px, py, pz) + [round(height, 1), species])
                species_count[species] = species_count.get(species, 0) + 1
            walk_index = regional_trees.walk_index(nodes) if not opts.models_dir else None
            for (species, form, tone, variant, stout), rows in sorted(groups.items()):
                build, _, _ = props.TREE_SPECIES[species]
                name = "shrub" if species == "shrub" else f"tree_{species}"
                if species == "broadleaf":
                    make = lambda v=variant, f=form: props.tree_broadleaf(v + 1, form=f)  # noqa: E731
                elif stout:
                    make = lambda v=variant: props.tree_palm(v + 1, stout=True)
                else:
                    make = lambda b=build, v=variant: b(v + 1)  # noqa: E731
                prims, model_height = model_prims(f"{name}_{variant + 1}" if variant else name, lambda m=make, t=tone: trees.tinted(m(), t),
                                                   copies=len(rows) if tone == "mid" else 0)
                wide = trees.model_width(prims)
                if tone == "bare" and not (opts.models_dir and (Path(opts.models_dir) / f"{name}.glb").is_file()):
                    full = make()  # sin hojas se escala como el árbol con copa: el mismo tronco a la misma altura
                    model_height, wide = trees.model_top(full), trees.model_width([(m, 0) for m in full.values() if not m.empty])
                inst = np.array(rows)
                scale = inst[:, 5] / model_height
                inst[:, 4] = [trees.crown_scale(s, w, None if np.isnan(c) else c, wide) for s, w, c in zip(scale, inst[:, 4], inst[:, 6])]
                inst[:, 5] = scale
                label = "_".join([species, *([form] if species == "broadleaf" and form != "round" else []), *([tone] if tone != "mid" else []), str(variant + 1)])
                label = f"Trees_{label}" + ("_stout" if stout else "")
                lift = species == "broadleaf" and not opts.models_dir and all(
                    materials[m].name in ("Leaves", "Bark", "LeafCards", "LeafCardsAutumn") for _, m in prims)
                batches, adjusted = regional_trees.street_batches(road_index, label, prims, inst, model_height, lift)
                if adjusted:
                    stats["road_crowns_trimmed"] = stats.get("road_crowns_trimmed", 0) + adjusted
                for name, geometry, batch in regional_trees.walk_batches(walk_index, batches, materials, stats):
                    adjusted = regional_trees.protect_roads(passage_index, geometry, batch, clearance=2.4, margin=0.6)
                    if adjusted:
                        stats["passage_crowns_trimmed"] = stats.get("passage_crowns_trimmed", 0) + adjusted
                    adjusted = regional_trees.protect_crowns(rail_index, geometry, batch)
                    if adjusted:
                        stats["rail_crowns_trimmed"] = stats.get("rail_crowns_trimmed", 0) + adjusted
                    nodes.append(Node(name, geometry, batch[:, :6]))
            trimmed = regional_trees.protect_structures(nodes, directional=not opts.models_dir)
            if trimmed:
                stats["structure_crowns_trimmed"] = trimmed
            stats["trees"] = len(planted)
            if stakes:
                prims, _ = model_prims("tree_stake", trees.stake)
                stake_instances = np.array(stakes)
                regional_trees.protect_crowns(rail_index, prims, stake_instances)
                nodes.append(Node("TreeStakes", prims, stake_instances))
                stats["tree_stakes"] = len(stakes)
            season = {} if season_day is None else {"season": {"date": season_day.isoformat(), "hemisphere": "sur" if opts.lat < 0 else "norte",
                                 "name": trees.season_name(tree_day, opts.lat), "foliage": dict(sorted(states.items()))}}
            # Alcorques: al pie de los árboles plantados en la vereda, alineados con la calle y sin tocar la calzada.
            tree_rule = rules["street_trees"]
            if streets is not None and urban and float(tree_rule["pit"]) > 0 and streets.carriage is not None and not streets.carriage.is_empty:
                # En suelo duro junto a la calle: no en pasto, parque, bosque ni tierra (ahí el árbol sale del suelo).
                origin = np.array([p[3] for p in planted])
                soft = unary_union([f.geom for f in features if f.kind in ("park", "wood") or (f.kind == "ground" and ground_class(f.tags) not in (None, "paved", "concrete"))]
                                   + list(ground_cover.get("grass", [])) + list(ground_cover.get("dirt", [])))
                pick = ~np.isin(origin, ["scrub", "border", "wood", "park"])
                pick &= shapely.distance(streets.carriage, shapely.points(xy)) < 12.0
                if not soft.is_empty:
                    pick &= ~shapely.contains_xy(soft, xy[:, 0], xy[:, 1])
                pick &= np.array(chosen) != "shrub"
                if pick.any():
                    pts = shapely.points(xy[pick])
                    gap = shapely.distance(streets.carriage, pts)
                    if footprints:
                        gap = np.minimum(gap, shapely.distance(unary_union(footprints), pts))
                    size = np.minimum(float(tree_rule["pit"]), 2.0 * (gap - 0.12))
                    near = shapely.get_coordinates(shapely.shortest_line(pts, streets.carriage))[1::2]
                    yaw = np.arctan2(near[:, 1] - xy[pick][:, 1], near[:, 0] - xy[pick][:, 0])
                    fits = size >= 0.7
                    if fits.any():
                        pit_xy, pit_yaw, pit_size = xy[pick][fits], yaw[fits], size[fits]
                        placed_pits = 0
                        grate = np.array([_hash(int(x * 7.0) * 100_003 + int(y * 7.0), 73) < float(tree_rule["grates"]) for x, y in pit_xy])
                        for with_grate in (False, True):
                            members = np.nonzero(grate == with_grate)[0]
                            if not len(members):
                                continue
                            key = "tree_pit_grate" if with_grate else "tree_pit"
                            prims, _ = model_prims(key, lambda g=with_grate: props.tree_pit(g))
                            z, gx, gy, bump = layers.ground_plane(ground_z, pit_xy[members], pit_yaw[members], layers.contact_box([m for m, _ in prims]))
                            flat = bump <= streetlife.MAX_GROUND_STEP  # sobre un escalón de la vereda quedaría una esquina en el aire
                            members, seat = members[flat], np.column_stack([z, gx, gy])[flat]
                            if not len(members):
                                continue
                            placed_pits += len(members)
                            nodes.append(Node("TreePitGrates" if with_grate else "TreePits", prims,
                                              np.column_stack([pit_xy[members], seat[:, 0], pit_yaw[members], pit_size[members], np.ones(len(members)), seat[:, 1:]])))
                        stats["tree_pits"] = placed_pits

    # ---- parcelas e invernaderos, una vez conocidas las superficies de transporte
    if fields or (houses and opts.buildings):
        exclude = [*footprints, open_water, water_geom, airfield_geom, track_strip, raised_strip]
        if streets:
            exclude.extend([streets.carriage, streets.paths, streets.decks, streets.sidewalks, streets._raised])
        stats["agriculture"] = agriculture.build(
            nodes, material, fields, houses if opts.buildings else [], features, exclude, own_area, bed,
            opts.lat, agriculture_date, opts.visual, opts.collision, trunk_xy)

    # ---- suelo vivo: senderos de tierra, atajos marcados por el uso, maleza y basura en sitios eriazos (ver mapgen.soil)
    if soil_on and opts.ground == "tiled":
        soil_out = [*footprints, water_geom, airfield_geom, *([portal_plan.hole] if portal_plan is not None else [])]
        if streets:
            soil_out += [streets.carriage, streets.decks, streets.sidewalks, streets._raised]
            if streets.paths is not None:
                soil_out.append(streets.paths.difference(streets.trails) if streets.trails is not None else streets.paths)
        soil_out = unary_union([g for g in soil_out if g is not None and not g.is_empty])
        trails = []
        if streets is not None and streets.trails is not None and not streets.trails.is_empty:
            trails.append(soil.warp(streets.trails, amp=0.14, scale=2.2, salt=131, spacing=0.4))
        if soil_rule.get("shortcuts", True) and int(soil_rule.get("max_shortcuts", 0)) > 0:
            grassy = [*ground_cover.get("grass", []), *ground_cover.get("scrub", []), *soil_zones["vacant"]]
            if ground_cover.get("base") in (["grass"], ["dirt"], ["scrub"]):
                covered = unary_union([g for name, parts in ground_cover.items() if name != "base" and name != ground_cover["base"][0] for g in parts])
                grassy.append(own_area.difference(covered) if not covered.is_empty else own_area)
            walks = [f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString" and f.tags.get("highway") in rules["paths"]
                     and f.tags.get("footway") not in ("crossing",)]  # fmt: skip
            if streets is not None and streets.sidewalks is not None and not streets.sidewalks.is_empty:
                walks += [shapely.LineString(p.exterior.coords) for p in layers.polygons_of(streets.sidewalks) if p.area > 20.0]
            if grassy and walks:
                allowed = unary_union(grassy).intersection(own_area).difference(soil_out.buffer(0.3))
                cuts = soil.shortcuts(walks, allowed.buffer(0.05), limit=int(soil_rule["max_shortcuts"]))
                if cuts:
                    worn = soil.trail_shapes(cuts).difference(soil_out)
                    trails.append(worn)
                    stats["desire_paths"] = len(cuts)
                    if streets is not None and not worn.is_empty:
                        streets.paths = worn if streets.paths is None else streets.paths.union(worn)  # ahí no crecen matas
        trails = [t for t in trails if t is not None and not t.is_empty]
        if trails:
            trail_geom = unary_union(trails).difference(soil_out)  # recortar después de ondular los bordes
            mat, size_m, _ = ground_material("dirt")
            trail_mesh = MeshBuilder()
            layers.drape(trail_mesh, trail_geom, bed, bounds, drape_cell, 0.045, size_m, None, "dirt")
            if not trail_mesh.empty:
                nodes.append(Node("Trails", [(trail_mesh, mat)]))
                stats["trails_m2"] = round(trail_geom.area, 1)
        # Matas de maleza (en manchones) y basura liviana: copias de un solo modelo cada una.
        if opts.trees and (soil_zones["weeds"] or soil_zones["vacant"] or soil_zones["sparse"]):
            rng = np.random.default_rng(opts.seed + 23)
            keep = soil_out.buffer(0.3)
            if streets is not None and streets.paths is not None:
                keep = keep.union(streets.paths.buffer(0.3))
            budget = int(soil_rule.get("max_tufts", 0))
            placed = 0
            for name, zones, colour in (("weeds", soil_zones["weeds"] + soil_zones["vacant"], soil.weed_colour(soil_dry)),
                                        ("sparse", soil_zones["sparse"], soil.weed_colour(min(soil_dry, 0.3)))):  # fmt: skip
                if not zones or placed >= budget:
                    continue
                zone = unary_union(zones).intersection(own_area).difference(keep)
                pts = layers.scatter_points(zone, float(soil_rule.get("tuft_spacing", 1.6)), rng, (budget - placed) * 2)
                if len(pts):
                    pts = pts[soil.fbm(pts[:, 0], pts[:, 1], 6.0, 141) > soil.threshold(0.55)][: budget - placed]  # en grupos, no parejo
                if not len(pts):
                    continue
                prims, _ = model_prims(f"grass_{name}", lambda colour=colour: props.grass_tuft("wild", colour))
                size = rng.uniform(0.6, 1.25, len(pts))
                nodes.append(Node(f"Weeds_{name}", prims, np.column_stack([pts, ground_z(pts), rng.uniform(0, 2 * np.pi, len(pts)), size, size])))
                placed += len(pts)
            stats["weed_tufts"] = placed
            if soil_zones["vacant"] and int(soil_rule.get("max_litter", 0)) > 0:
                zone = unary_union(soil_zones["vacant"]).intersection(own_area).difference(keep)
                pts = layers.scatter_points(zone, float(soil_rule.get("litter_spacing", 7.0)), rng, int(soil_rule["max_litter"]))
                for variant in range(2):
                    pick = pts[variant::2]
                    if len(pick):
                        prims, _ = model_prims(f"litter_{variant + 1}", lambda v=variant: soil.litter_model(v))
                        size = rng.uniform(0.8, 1.2, len(pick))
                        nodes.append(Node(f"Litter_{variant + 1}", prims, np.column_stack([pick, ground_z(pick) + 0.03, rng.uniform(0, 2 * np.pi, len(pick)), size, size])))
                stats["litter"] = int(len(pts))

    # ---- matas de pasto en parques y prados: lo que más cambia el suelo visto a la altura de los ojos
    grass_rule = rules["grass"]
    if opts.trees and grass_rule["enabled"] and int(grass_rule["max"]) > 0:
        lawns, meadows = [], []
        for f in features:
            if f.kind in ("ground", "park") and f.geom.geom_type in ("Polygon", "MultiPolygon") and ground_class(f.tags) == "grass":
                wild = f.tags.get("natural") == "grassland" or f.tags.get("landuse") in ("meadow", "recreation_ground")
                (meadows if wild else lawns).append(f.geom)
        # Lo que se leyó como pasto en la imagen, y el suelo de todo el resto si es pasto: en la ciudad es césped
        # (plazas, bandejones, patios); en el campo, potrero o prado.
        seen_grass = list(ground_cover.get("grass", []))
        if ground_cover.get("base") == ["grass"]:
            covered = unary_union([g for name, parts in ground_cover.items() if name not in ("base", "grass") for g in parts])
            seen_grass.append(own_area.difference(covered) if not covered.is_empty else own_area)
        (lawns if urban else meadows).extend(seen_grass)
        beds = [f.geom for f in features if f.kind == "ground" and f.tags.get("landuse") == "flowerbed"]
        if lawns or meadows or beds:
            say(0.89, "Sembrando pasto")
            keep_out = [*footprints, water_geom, airfield_geom, *([portal_plan.hole] if portal_plan is not None else []), *([details_keep] if details_keep is not None else [])]
            if streets:
                keep_out += [streets.carriage, streets.decks, streets.sidewalks, streets._raised]
                if streets.paths is not None:
                    keep_out.append(streets.paths.buffer(0.3))
            keep_out = unary_union([g for g in keep_out if g is not None and not g.is_empty]).buffer(0.25)
            rng = np.random.default_rng(opts.seed + 17)
            budget, spacing = int(grass_rule["max"]), float(grass_rule["spacing"])
            zones = {kind: unary_union(layers.polygons_of(unary_union(geoms).intersection(own_area).difference(keep_out)))
                     for kind, geoms in (("lawn", lawns), ("wild", meadows), ("flowers", beds)) if geoms}  # fmt: skip
            zones = {kind: z for kind, z in zones.items() if not z.is_empty}
            total = sum(z.area for kind, z in zones.items() if kind == "wild")
            # Con poco espacio, una mata cada ``spacing`` metros; si no alcanza el tope, se ralean parejo.
            spacing = max(spacing, math.sqrt(total / budget)) if total > 0 else spacing
            texture_mean = np.array([0.36, 0.57, 0.16], dtype=np.float32)  # tono medio de la lámina, lineal
            mean = ground_material("grass")[2]
            target = np.array([0.12, 0.15, 0.045], dtype=np.float32) if mean is None else (np.clip(np.asarray(mean, dtype=np.float32), 1, 255) / 255.0) ** 2.2
            # 1.45: las láminas se ven contra el cielo y se sombrean entre ellas; sin esto quedan más oscuras que el suelo.
            base = np.clip(1.45 * target / texture_mean * seen_tints.get("grass", np.ones(3, dtype=np.float32)), 0.0, 1.0)
            planted_grass = 0
            for kind, zone in zones.items():
                if kind == "lawn":
                    # Un césped cortado no tiene matas: solo donde no entra la cortadora, en los bordes y al pie de los árboles.
                    edge = zone.boundary.buffer(0.45).intersection(zone)
                    pts = layers.scatter_points(edge, 0.55, rng, budget - planted_grass)
                    if len(trunk_xy):
                        inside = trunk_xy[shapely.contains_xy(zone, trunk_xy[:, 0], trunk_xy[:, 1])]
                        ang = rng.uniform(0, 2 * np.pi, (len(inside), 6))
                        reach = rng.uniform(0.25, 0.7, (len(inside), 6))
                        ring = np.stack([inside[:, None, 0] + np.cos(ang) * reach, inside[:, None, 1] + np.sin(ang) * reach], axis=-1).reshape(-1, 2)
                        pts = np.vstack([pts, ring[: max(0, budget - planted_grass - len(pts))]])
                elif kind == "flowers":  # un cantero va tupido: es poca superficie
                    pts = layers.scatter_points(zone, 0.45, rng, budget - planted_grass)
                else:
                    pts = layers.scatter_points(zone, spacing, rng, budget - planted_grass)
                if not len(pts):
                    continue
                z = ground_z(pts)
                # Tres tonos, elegidos con la misma variación que el suelo de abajo: la mata calza con su mancha.
                shade = layers.ground_variation(pts[:, 0], pts[:, 1], "grass")
                level = np.digitize(shade.mean(axis=1) / max(1e-6, float(shade.mean())), [0.95, 1.05])
                for tone in range(3):
                    pick = level == tone
                    if not pick.any():
                        continue
                    tone_base = np.full(3, 0.85, dtype=np.float32) if kind == "flowers" else base  # las flores traen su color
                    colour = np.clip(tone_base * shade[pick].mean(axis=0) / max(1e-6, float(shade.mean())), 0.0, 1.0)
                    prims, _ = model_prims(f"grass_{kind}_{tone + 1}", lambda: props.grass_tuft(kind, colour))
                    size = rng.uniform(0.75, 1.3, int(pick.sum()))
                    inst = np.column_stack([pts[pick], z[pick], rng.uniform(0, 2 * np.pi, int(pick.sum())), size, size])
                    nodes.append(Node(f"Grass_{kind}_{tone + 1}", prims, inst))
                planted_grass += len(pts)
            stats["grass_tufts"] = planted_grass

    # Antes de crear instancias y luces, colocar los brazos en los postes cartografiados.
    if opts.power_lines:
        power_data = fetch_power(fetcher, *geo_box, proj, rules=rules)
        observed_only = rules["overhead_lines"]["observed_only"]
        if streets is not None:
            stats.update(pole_streets.align(power_data, streets, features, footprints, track_tree, area, rules, opts.furniture))

    # ---- mobiliario urbano
    furniture = {}
    signal_rows: list[dict] = []
    lamp_lights: list[dict] = []
    lamp_nodes: dict = {}  # estilo de farol -> (nodo, filas): los de barrio se pueden montar después en un poste

    def lamp_prims(style: str, count: int) -> list:
        """Primitivas de un estilo de farol: ``lamp_<estilo>.glb`` o, para los de poste con brazo, ``lamp.glb`` si
        están en ``models_dir``; si no, el modelo de ``mapgen.luminaires`` al alto de su estilo."""
        key = f"lamp_{style}"
        if opts.models_dir and style in ("street", "avenue", "highway") and not (Path(opts.models_dir) / f"{key}.glb").is_file():
            key = "lamp"
        height = luminaires.heights(rules)[style]
        return model_prims(key, lambda: luminaires.model(style, height),
                           copies=0 if opts.night_lights else count, lamp_height=height)[0]

    if opts.furniture and streets:
        say(0.9, "Colocando mobiliario")
        groups = streets.props.copy()
        if prop_library and not (opts.models_dir and (Path(opts.models_dir) / "bench.glb").is_file()):
            simple = {(f.geom.x, f.geom.y) for f in features if f.kind == "bench" and f.tags.get("backrest") == "no"}
            if simple:
                benches = groups.get("benches", [])
                groups["bench_simple"] = [r for r in benches if tuple(r[:2]) in simple]
                groups["benches"] = [r for r in benches if tuple(r[:2]) not in simple]
        for kind, rows in groups.items():
            if kind == "street_trees" or not rows:
                continue
            xy = np.array([[row[0], row[1]] for row in rows])
            z = ground_z(xy)
            yaws = np.array([float(row[2]) for row in rows])
            if kind == "traffic_lights":
                # Cada semáforo es un nodo propio, con su cruce y su fase en el nombre: un script puede hacerlos funcionar.
                custom = opts.models_dir and (Path(opts.models_dir) / "traffic_light.glb").is_file()
                body = material("Props", roughness=0.55, metallic=0.3)
                across = 1.0 if rules.get("driving_side", "right") == "right" else -1.0  # la calzada, a la izquierda de quien llega
                lens_colours = {**props.SIGNAL_COLOURS, **props.EXTRA_LENSES}

                def lens(name: str, lit: bool) -> int:
                    colour = lens_colours[name]
                    label = "".join(part.capitalize() for part in name.split("_"))
                    if lit:
                        return material(f"Traffic{label}On", color=(*colour, 1.0), roughness=0.3, emissive=colour, emissive_strength=2.5)
                    return material(f"Traffic{label}Off", color=(*(c * 0.16 for c in colour), 1.0), roughness=0.3)

                variants: dict = {}

                def variant(phase: int, arrow: bool, walk: bool):
                    # Sin script el modelo queda en un instante creíble: una calle en verde y la que cruza en rojo; los
                    # peatones cruzan la calle que está en rojo.
                    key = (phase, arrow, walk)
                    if key not in variants:
                        if custom:
                            variants[key] = model_prims("traffic_light", props.traffic_light)[0]
                        else:
                            parts = props.traffic_light(arrow=arrow, walk=walk, across=across)
                            lit = {"green" if phase == 0 else "red", "arrow" if phase == 0 else "", "walk_red" if phase == 0 else "walk_green"}
                            variants[key] = [(parts["props"], body)] + [(parts[name], lens(name, name in lit)) for name in parts if name != "props"]
                    return variants[key]

                z = seat_z(xy, yaws, variant(0, False, False))
                phases = signal_phases(rows)
                children = []
                for number, (row, (px, py), pz, (junction, phase)) in enumerate(zip(rows, xy, z, phases)):
                    name = f"TrafficLight_j{junction:03d}_p{phase}_{number:03d}"
                    arrow, walk = (bool(row[6]), bool(row[7])) if len(row) >= 8 else (False, False)
                    children.append(Node(name, variant(phase, arrow, walk), placement=(float(px), float(py), float(pz), float(row[2])),
                                         extras={"junction": junction, "phase": phase, "turn_arrow": arrow, "pedestrian": walk}))  # fmt: skip
                    signal_rows.append({"name": name, "position": _godot(px, py, pz), "yaw": round(float(row[2]), 3), "junction": junction, "phase": phase,
                                        "turn_arrow": arrow, "pedestrian": walk})  # fmt: skip
                nodes.append(Node(NODE_NAMES[kind], children=children))
                furniture[kind] = [_godot(px, py, pz) + [round(float(row[2]), 3)] for (px, py), pz, row in zip(xy, z, rows)]
                stats["furniture"] += len(rows)
                continue
            if kind == "lamps":
                # Un modelo por estilo de farol (ver ``mapgen.luminaires``), copiado con instancias; el alto de cada
                # uno, con la escala vertical de su copia.
                z = np.zeros(len(rows))
                for style, (ids, scale) in luminaires.groups(rows, rules).items():
                    prims = lamp_prims(style, len(ids))
                    z[ids] = ground_z(xy[ids]) if style == "bracket" else seat_z(xy[ids], yaws[ids], prims)
                    node = Node(luminaires.node_name(style), prims, np.column_stack([xy[ids], z[ids], yaws[ids], np.ones(len(ids)), scale]))
                    nodes.append(node)
                    lamp_nodes[style] = (node, ids)
            else:
                if kind in ("hydrant", "hydrant_aged", "planter", "planter_long"):
                    name = kind.capitalize()
                    prims, _ = model_prims(kind, lambda: props.utility_prop(kind), copies=len(rows))
                elif kind == "bench_simple":
                    name = "BenchesSimple"
                    prims, _ = model_prims(kind, props.bench, copies=len(rows))
                else:
                    name = NODE_NAMES[kind]
                    prims, _ = model_prims(MODEL_FILES[kind], BUILTIN_PROPS[kind], copies=len(rows))
                z = seat_z(xy, yaws, prims, on_platform=kind in ("benches", "bench_simple"))
                inst = np.column_stack([xy, z, [row[2] for row in rows], np.ones(len(rows)), np.ones(len(rows))])
                nodes.append(Node(name, prims, inst))
            dest = "benches" if kind == "bench_simple" else kind
            furniture.setdefault(dest, []).extend(_godot(px, py, pz) + [round(float(row[2]), 3)] for (px, py), pz, row in zip(xy, z, rows))
            stats["furniture"] += len(rows)
            if kind == "lamps":
                # La luz sale de cada pantalla (al final del brazo, hacia la calzada, o en la punta del poste).
                lamp_lights = luminaires.light_rows(rows, z, LAMP_COLOUR, opts.light_intensity, rules)
                head = np.array([[l["x"], l["y"], l["z"] - l["ground"]] for l in lamp_lights]).reshape(-1, 3)
                stats["lamp_styles"] = {style: len(ids) for style, (_, ids) in sorted(lamp_nodes.items())}
                if opts.night_lights and lamp_lights:
                    # Si hay más faroles que el tope, se reparten parejo por el mapa en vez de cortar una zona.
                    step = max(1, int(np.ceil(len(lamp_lights) / max(1, opts.max_lights))))
                    chosen = lamp_lights[::step]
                    nodes.append(Node("LampLights", lights=chosen))
                    stats["lights"] = len(chosen)
                    if float(rules["lamps"]["pool"]) > 0 and step > 1:
                        # Los faroles que se quedaron sin luz real llevan un charco de luz pegado al suelo (sigue
                        # veredas y soleras): así la calle se lee iluminada parejo, sin costo de luces.
                        pool_share = float(rules["lamps"]["pool"])
                        rings, sides = 6, 18
                        rr = np.linspace(0.0, 1.0, rings + 1)[1:]
                        ang = np.arange(sides) * 2 * np.pi / sides
                        disc = np.vstack([[0.0, 0.0], (rr[:, None, None] * np.stack([np.cos(ang), np.sin(ang)], -1)[None]).reshape(-1, 2)])
                        tri = [[0, 1 + k, 1 + (k + 1) % sides] for k in range(sides)]
                        for ring in range(rings - 1):
                            a, b = 1 + ring * sides, 1 + (ring + 1) * sides
                            for k in range(sides):
                                k1 = (k + 1) % sides
                                tri += [[a + k, b + k, b + k1], [a + k, b + k1, a + k1]]
                        tri = np.array(tri)
                        pools = MeshBuilder()
                        for hx, hy, hh in np.delete(head, np.arange(0, len(head), step), axis=0):
                            flat = disc * hh * pool_share + (hx, hy)
                            pz = ground_z(flat) + 0.04
                            pools.add(np.column_stack([flat, pz]), np.tile([0.0, 0.0, 1.0], (len(flat), 1)), tri.ravel(), disc * 0.5 + 0.5, None)
                        pool_rgba, pool_glow = textures.light_pool()
                        nodes.append(Node("LampPools", [(pools, material("LampPools", color=(*LAMP_COLOUR, 0.99), image=pool_rgba, image_mime="image/png", roughness=1.0,
                                                                         emissive=LAMP_COLOUR, emissive_image=pool_glow, emissive_strength=0.3))]))  # fmt: skip
                        stats["lamp_pools"] = len(head) - len(chosen)

    if opts.furniture and streets and streets.signs:
        xy = np.array([[row[0], row[1]] for row in streets.signs])
        z = ground_z(xy)
        _, plates, atlas = road_signs.build(streets.signs, z, rules, poles_too=False)
        nodes.append(Node("Signs", [(plates, material("Signs", image=atlas, image_mime="image/png", alpha_cutoff=0.5, roughness=0.6))]))
        nodes.append(Node("SignPoles", [(road_signs.pole_mesh(), material("Props", roughness=0.55, metallic=0.3))],
                          instances=road_signs.pole_instances(streets.signs, z, rules)))  # fmt: skip
        furniture["signs"] = [_godot(px, py, pz) + [round(float(row[2]), 3), row[3], row[4]] for (px, py), pz, row in zip(xy, z, streets.signs)]
        stats["signs"] = len(streets.signs)

    if opts.traffic and streets is not None and road_graph is None:
        road_graph = roadgraph.build(osm, proj, bounds, tunnel_portals.Field(hf, portal_plan) if portal_plan is not None else hf, rules, country, urban, streets,
                                     clip=piece.clip if piece else None)  # fmt: skip

    # ---- autos estacionados: en las franjas de estacionamiento de las calles y en las playas
    parked_boxes: list = []  # sus cajas, para que el tránsito no los pise (ver mapgen.vehicle_boxes)
    if opts.parked_cars:
        car_rule = rules["parked_cars"]
        spots = list(streets.parking_spots) if streets else []
        if spots and rules["details"]["enabled"] and rules["details"]["osm"]:
            try:  # frente a un grifo no se estaciona (ver mapgen.curbside)
                hydrants = [(f.geom.x, f.geom.y) for f in city_details() if f.kind == "hydrant" and f.geom.geom_type == "Point"]
            except Exception:  # sin detalles los autos salen igual
                hydrants = []
            spots = curbside.away_from(spots, hydrants, float(car_rule["curbside"]["hydrant"]))
        lot_aisles = streetlife.parking_aisles(features)
        for f in features:
            if f.tags.get("amenity") == "parking" and f.geom.geom_type == "Polygon" and "building" not in f.tags:
                spots += streetlife.lot_spots(f.geom, aisles=lot_aisles)
        built = shapely.STRtree(footprints) if footprints else None
        kept, cells = [], set()
        for x, y, yaw in spots:
            here = Point(x, y)
            if not runway_strip.is_empty and runway_strip.distance(here) < 10:
                continue
            if retail_keep is not None and retail_keep.distance(here) < 2.2:
                continue
            cell = (int(x // 2.5), int(y // 2.5))
            if any((cell[0] + i, cell[1] + j) in cells for i in (-1, 0, 1) for j in (-1, 0, 1)):
                continue  # dos playas dibujadas una sobre otra, o una playa y la franja de la calle: un solo auto
            if _hash(int(x * 7.0) * 100_003 + int(y * 7.0), 61) >= float(car_rule["occupancy"]) or not own_area.contains(here):
                continue
            if built is not None and len(built.query(here.buffer(2.0), predicate="intersects")):
                continue
            kept.append((x, y, yaw))
            cells.add(cell)
        if len(kept) > int(car_rule["max"]):
            kept = kept[:: int(np.ceil(len(kept) / max(1, int(car_rule["max"]))))]
        # Ningún auto encima de otro ni de un paradero: revisión con cajas orientadas (ver mapgen.vehicle_boxes).
        fleet = vehicles.Fleet(rules)  # tipo y color según el parque (ver mapgen.vehicles)
        car_kind = [fleet.parked((int(x * 7.0) * 100_003 + int(y * 7.0), 67)) for x, y, _ in kept]
        stop_boxes = [vehicle_boxes.box(float(r[0]), float(r[1]), float(r[2]), 4.2, 1.6, "shelter") for r in (streets.props.get("bus_shelters", []) if streets else [])]
        alone, overlapped = curbside.untangle(kept, [vehicles.SIZES[k[0]] for k in car_kind], stop_boxes)
        if opts.traffic and road_graph is not None:
            blocked = traffic.obstructed_stalls(road_graph, kept, car_kind)
            overlapped += sum(i in blocked for i in alone)
            alone = [i for i in alone if i not in blocked]
        kept, car_kind = [kept[i] for i in alone], [car_kind[i] for i in alone]
        if overlapped:
            stats["parked_cars_removed"] = overlapped
        if kept:
            say(0.93, "Estacionando autos")
            xy = np.array([[x, y] for x, y, _ in kept])
            z = np.zeros(len(kept))
            groups: dict[tuple, list] = {}
            for index, kind in enumerate(car_kind):
                groups.setdefault(kind, []).append(index)
            for (shape, tone), members in sorted(groups.items()):
                prims, _ = model_prims(vehicles.model_key(shape, tone), lambda: vehicles.build(shape, tone, detail=fleet.detail, curb_side=fleet.curb_side))
                register_vehicle(fleet, vehicles.model_key(shape, tone), shape, tone)
                seat = seat_tilted(xy[members], np.array([kept[i][2] for i in members]), prims)
                z[members] = seat[:, 0]
                nodes.append(Node(f"ParkedCars_{vehicles.model_key(shape, tone).removeprefix('car_')}", prims,
                                  np.array([[*kept[i][:2], h, kept[i][2], 1.0, 1.0, gx, gy] for i, (h, gx, gy) in zip(members, seat)])))
            furniture["parked_cars"] = [_godot(x, y, h) + [round(float(yaw), 3)] for (x, y, yaw), h in zip(kept, z)]
            stats["parked_cars"] = len(kept)
            parked_boxes = [vehicle_boxes.box(x, y, yaw, *vehicles.SIZES[k[0]], "parked", float(h))
                            for (x, y, yaw), k, h in zip(kept, car_kind, z)]  # fmt: skip

    # ---- tránsito: vehículos en las pistas, sacados del grafo de calles (el mismo que va en «_grafo.json»)
    if opts.traffic and road_graph is not None:
        way_tags = {int(el["id"]): el["tags"] for el in osm.get("elements", []) if el.get("type") == "way" and "highway" in (el.get("tags") or {})}
        # Obstáculos de la revisión final con cajas orientadas: autos estacionados de verdad, paraderos y tableros
        # de puentes y viaductos (los de calle y los ferroviarios) bajo los que no cabe un vehículo.
        shelter_boxes = [vehicle_boxes.box(float(r[0]), float(r[1]), float(r[2]), 4.2, 1.6, "shelter") for r in streets.props.get("bus_shelters", [])]
        deck_spans = [vehicle_boxes.Deck.from_span(span) for span in [*streets.spans, *(railway.spans if opts.rails else [])]]
        moved_out: dict = {}
        bus_counts, bus_tones = traffic.fetch_bus_routes(fetcher, *geo_box)
        land_zones = [(f.geom, f.tags.get("landuse")) for f in features if f.kind == "landuse" and f.geom.geom_type in ("Polygon", "MultiPolygon")
                      and f.tags.get("landuse") in ("commercial", "retail", "industrial")]  # fmt: skip
        moving = traffic.plan(road_graph, rules, bus_counts, way_tags, own_area, streets.carriage,
                              opts.tiles if opts.tiles > 0 else None, list(streets.parking_spots or []) if opts.parked_cars else None,
                              parked_boxes + shelter_boxes, deck_spans, moved_out, zones=land_zones, route_colours=bus_tones)  # fmt: skip
        if not runway_strip.is_empty:
            moving = [v for v in moving if runway_strip.distance(Point(v["x"], v["y"])) > traffic.SIZES[v["kind"]][0]]
        if any(moved_out.values()):
            stats["traffic_removed"] = {key: n for key, n in moved_out.items() if n}
        if moving:
            say(0.932, "Poniendo vehículos en las calles")
            xy = np.array([[v["x"], v["y"]] for v in moving])
            seat = np.zeros((len(moving), 3))
            groups = {}
            fleet = vehicles.Fleet(rules)
            for index, v in enumerate(moving):
                groups.setdefault((v["kind"], v["colour"], v.get("livery") or ""), []).append(index)
            for (kind, tone, livery), members in sorted(groups.items()):
                key = traffic.model_key(kind, tone, livery or None, fleet.curb_side)
                prims, _ = model_prims(key, lambda: traffic.model(kind, tone, livery or None, fleet.curb_side, fleet.detail, fleet.liveries))
                register_vehicle(fleet, key, kind, tone, livery or None)
                seat[members] = seat_tilted(xy[members], np.array([moving[i]["yaw"] for i in members]), prims)
                for i in members:
                    v = moving[i]
                    if v["z"] > seat[i, 0] + 0.5 and traffic.on_deck(v, streets.spans):
                        # Sobre un tablero o su rampa: la altura del grafo, que sigue al puente y no al suelo de abajo.
                        seat[i] = (v["z"], v["grade"] * v["dx"], v["grade"] * v["dy"])
                nodes.append(Node(f"Traffic_{key}", prims,
                                  np.array([[moving[i]["x"], moving[i]["y"], seat[i, 0], moving[i]["yaw"], 1.0, 1.0, seat[i, 1], seat[i, 2]] for i in members])))
            furniture["traffic"] = [{"position": _godot(v["x"], v["y"], h), "yaw": round(v["yaw"], 3), "kind": v["kind"],
                                     "model": traffic.model_key(v["kind"], v["colour"], v.get("livery"), fleet.curb_side),
                                     "edge": v["edge"], "forward": v["forward"], "lane": v["lane"], "offset": v["offset"], "s": v["s"],
                                     "stopped": v["stopped"], "speed": v["speed"], "length": traffic.SIZES[v["kind"]][0]} for v, h in zip(moving, seat[:, 0])]  # fmt: skip
            stats["traffic"] = len(moving)
            stats["traffic_stopped"] = sum(1 for v in moving if v["stopped"])

    # ---- mobiliario menor: basureros, bicicleteros, buzones y bebederos
    item_rule = rules["street_items"]
    if opts.urban_details and opts.furniture and item_rule["enabled"]:
        found_items = fetch_street_items(fetcher, *geo_box, proj)
        found_items = [(k, p, t) for k, p, t in found_items if own_area.contains(p)]
        lines = [f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString"]
        road_tree = shapely.STRtree(lines) if lines else None
        walls_tree = shapely.STRtree(footprints) if footprints else None
        carriage = streets.carriage if streets is not None and streets.carriage is not None and not streets.carriage.is_empty else None
        if carriage is not None:
            shapely.prepare(carriage)

        def near_road(x: float, y: float):
            if road_tree is None:
                return None
            line = lines[int(road_tree.nearest(Point(x, y)))]
            q = line.interpolate(line.project(Point(x, y)))
            return math.atan2(q.y - y, q.x - x) + math.pi / 2 if q.distance(Point(x, y)) > 0.05 else None

        def free_spot(x: float, y: float) -> bool:
            return own_area.contains(Point(x, y)) and (walls_tree is None or not len(walls_tree.query(Point(x, y), predicate="intersects")))

        placed = streetlife.place_street_items(found_items, streets.props.get("benches", []) if streets else [], streets.props.get("bus_shelters", []) if streets else [],
                                               bool(item_rule["generated_bins"]), near_road, free_spot, int(item_rule["max"]))  # fmt: skip
        if placed:
            say(0.935, "Poniendo basureros y bicicleteros")
            # Nada sobre un tronco ni metido en un muro: el bicicletero ocupa todo su largo, y si no cabe donde
            # OSM lo pone se corre a lo largo de la vereda o lleva menos bicicletas.
            fitted, keys = [], []
            bikes_left = int(item_rule["max_bikes"])
            for kind, x, y, yaw, tags in placed:
                key, half, depth = kind, 0.3, 0.3
                if kind == "bicycle_parking":
                    capacity = int(layers.parse_length(tags.get("capacity")) or 4)
                    want = min(bikes_left, int(np.clip(round(min(capacity, 6) * (0.4 + 0.6 * _hash(int(x * 13) + int(y * 7), 71))), 1, 6)))
                    # Con al menos una bicicleta: un bicicletero vacío solo si ya no quedan bicicletas que repartir.
                    choices = [(n, streetlife.rack_half_length(n), streetlife.RACK_DEPTH if n else 0.35) for n in (range(want, 0, -1) if want else [0])]
                else:
                    choices = [(None, half, depth)]
                spot = None
                if carriage is not None and carriage.contains(Point(x, y)):
                    # OSM lo deja sobre la calzada (un punto mal puesto o el centro de la calle): pasa a la vereda más cercana.
                    edge = shapely.get_coordinates(shapely.shortest_line(Point(x, y), carriage.boundary))[1]
                    away = edge - (x, y)
                    away /= max(float(np.hypot(*away)), 1e-6)
                    x, y = (float(c) for c in edge + away * (streetlife.RACK_DEPTH + 0.35))
                for bikes, half, depth in choices:

                    def clear(px, py, half=half, depth=depth):
                        if streetlife.hits_trunk(px, py, yaw, half, depth, trunk_xy) or not own_area.contains(Point(px, py)):
                            return False
                        if half > 0.5:  # algo largo sigue la pendiente, pero el suelo bajo él tiene que ser parejo
                            bump = layers.ground_plane(ground_z, [[px, py]], [yaw], (-half, half, -depth, depth))[3]
                            if bump[0] > streetlife.MAX_GROUND_STEP:
                                return False
                        box = shapely.Polygon(streetlife.footprint(px, py, yaw, half, depth))
                        if carriage is not None and carriage.intersects(box):
                            return False  # nada sobre la calzada
                        if portal_plan is not None and portal_plan.hole.intersects(box):
                            return False  # ni dentro de la zanja de una boca de túnel
                        return walls_tree is None or not len(walls_tree.query(box, predicate="intersects"))

                    spot = streetlife.fit_along(x, y, yaw, half, clear)
                    if spot is not None:
                        if kind == "bicycle_parking":
                            key = f"bicycle_parking_{bikes}"
                            bikes_left -= bikes
                        break
                if spot is not None:
                    fitted.append((kind, spot[0], spot[1], yaw, tags))
                    keys.append(key)
            placed = fitted
        if placed:
            z = np.zeros(len(placed))
            groups: dict[str, list] = {}
            for index, key in enumerate(keys):
                groups.setdefault(key, []).append(index)
            colour = streetlife.POST_BOX_COLOURS.get(country, (0.7, 0.08, 0.06))
            builders = {"waste_basket": ("WasteBins", "waste_bin", streetlife.waste_bin), "post_box": ("PostBoxes", "post_box", lambda: streetlife.post_box(colour)),
                        "drinking_water": ("DrinkingFountains", "drinking_fountain", streetlife.drinking_fountain)}  # fmt: skip
            for key, rows in sorted(groups.items()):
                if key.startswith("bicycle_parking_"):
                    bikes = int(key.rsplit("_", 1)[1])
                    name, model, build = f"BikeParking_{bikes}", f"bike_rack_{bikes}", (lambda n=bikes: streetlife.bike_rack(n, n, enhanced))
                else:
                    name, model, build = builders[key]
                prims, _ = model_prims(model, build, copies=len(rows))
                if enhanced and key.startswith("bicycle_parking_") and not (
                    opts.models_dir and (Path(opts.models_dir) / f"{model}.glb").is_file()
                ):
                    distant[name] = model_prims(model + "_far", lambda n=bikes: streetlife.bike_rack(n, n))[0]
                xy = np.array([placed[i][1:3] for i in rows])
                yaws = np.array([placed[i][3] for i in rows])
                if key.startswith("bicycle_parking_"):  # el bicicletero sigue la pendiente; lo demás queda a plomo
                    seat = seat_tilted(xy, yaws, prims)
                else:
                    seat = np.column_stack([seat_z(xy, yaws, prims, on_platform=key == "waste_basket"), np.zeros(len(rows)), np.zeros(len(rows))])
                z[rows] = seat[:, 0]
                nodes.append(Node(name, prims, np.array([[*placed[i][1:3], h, placed[i][3], 1.0, 1.0, gx, gy] for i, (h, gx, gy) in zip(rows, seat)])))
            for kind in ("waste_basket", "bicycle_parking", "post_box", "drinking_water"):
                rows = [(x, y, h, yaw) for (k, x, y, yaw, _), h in zip(placed, z) if k == kind]
                if rows:
                    furniture[kind + "s"] = [_godot(x, y, h) + [round(float(yaw), 3)] for x, y, h, yaw in rows]
                    stats[kind + "s"] = len(rows)
            stats["furniture"] += len(placed)

    # ---- peatones (solo con --pedestrians): en veredas, cruces, paraderos, plazas y andenes; ver ``mapgen.pedestrians``
    walker_rule = {**pedestrians.DEFAULTS, **rules.get("pedestrians", {})}
    if opts.pedestrians and walker_rule["enabled"] and streets is not None:
        rail_lines = [f.geom for f in features if f.kind == "rail" and f.geom.geom_type == "LineString" and f.tags.get("railway") in railways.TRACK_KINDS
                      and f.tags.get("tunnel") in (None, "no") and f.tags.get("bridge") in (None, "no")]  # fmt: skip
        walkers = pedestrians.gather(features, osm, proj, streets, railway.platform_spots if opts.rails else [], footprints, rail_lines,
                                     unary_union([g for g in (details_keep, portal_plan.hole if portal_plan is not None else None) if g is not None]),
                                     own_area, furniture, trunk_xy, walker_rule, opts.tiles if opts.tiles > 0 else float(walker_rule["tile"]))  # fmt: skip
        if walkers:
            say(0.936, "Poniendo peatones")
            z = np.array([w[7] for w in walkers], float)
            for pose, outfit in pedestrians.KINDS:
                members = [i for i, w in enumerate(walkers) if w[3] == pose and w[4] == outfit]
                if not members:
                    continue
                prims, _ = model_prims(f"person_{pose}_{outfit + 1}", lambda pose=pose, outfit=outfit: pedestrians.person(pose, outfit))
                xy = np.array([walkers[i][:2] for i in members])
                floor_z = seat_z(xy, np.array([walkers[i][2] for i in members]), prims)
                z[members] = np.where(np.isnan(z[members]), floor_z, z[members])
                nodes.append(Node(f"Pedestrians_{pose}_{outfit + 1}", prims,
                                  np.array([[walkers[i][0], walkers[i][1], z[i], walkers[i][2], walkers[i][5], walkers[i][6]] for i in members])))
            furniture["pedestrians"] = [_godot(w[0], w[1], h) + [round(w[2], 3), w[3], w[8]] for w, h in zip(walkers, z)]
            stats["pedestrians"] = len(walkers)
            stats["pedestrian_places"] = {place: sum(w[8] == place for w in walkers) for place in sorted({w[8] for w in walkers})}

    # ---- botes amarrados: solo donde OSM marca una marina, un borde de amarre o un amarre suelto
    boat_rule = rules["boats"]
    piers = [f for f in port_features if f.kind == "pier"]
    pier_masks = [f.geom if f.geom.geom_type == "Polygon" else f.geom.buffer(
        (layers.parse_length(f.tags.get("width")) or 5.0) / 2, cap_style="flat") for f in piers]
    occupied = []
    water_floor = quays.below if quays is not None else hf
    def boat_material(detailed):
        if "BoatHull" not in named:
            material("BoatHull", **(vessels.enamel() if detailed else dict(roughness=.4, metallic=.1)))
        return named["BoatHull"]

    ais_info = None
    if opts.ais_snapshot:
        from . import ais

        if not opts.water or levels is None or not boat_rule["enabled"]:
            raise ValueError("La importación AIS requiere agua nivelada y barcos habilitados")
        fixes, ais_info = ais.plan(opts.ais_snapshot, opts.ais_at, opts.ais_max_age, proj,
                                   levels.geom.intersection(own_area).difference(fixed_port), pier_masks, int(boat_rule["max"]))
        ais_info["rendered"] = 0
        for i, fix in enumerate(fixes):
            mid = boat_material(enhanced)
            near = [(ais.meshes(fix, enhanced), mid)]
            far = [(ais.meshes(fix, False), mid)] if enhanced else None
            sample = list(vessels.float_nodes(
                f"Ships_{fix.kind}_AIS_{i}", near, far, (fix.x, fix.y, fix.yaw),
                (fix.length, fix.beam, fix.draft), vessel_surfaces, water_floor,
                levels.geom.boundary.distance(Point(fix.x, fix.y))))
            for node in sample:
                node.extras["mapgen_ais"] = {**fix.metadata, "synthetic": ais_info["synthetic"]}
            if sample:
                nodes.extend(sample)
                ais_info["rendered"] += 1
        if ais_info["rendered"]:
            stats["ais_vessels"] = ais_info["rendered"]
        else:
            notes.append("Sin observaciones AIS válidas sobre agua. Se usa el modo procedural.")
    elif opts.ais_at:
        raise ValueError("--ais-at requiere --ais-snapshot")

    def boat_model(key, shape, tone, detailed):
        # Compartir una superficie pintada por vértices. Conservar los materiales de modelos externos.
        if opts.models_dir and (Path(opts.models_dir) / f"{key}.glb").is_file():
            return model_prims(key, lambda: {})[0]
        merged = MeshBuilder()
        for mesh in boats.boat(shape, tone, detailed).values():
            if not mesh.empty:
                pos, normals, uv, colors, indices = mesh.arrays()
                merged.add(pos, normals, indices, uv, colors)
        return [(merged, boat_material(detailed))]

    observed = bool(ais_info and ais_info["rendered"])
    if not observed and opts.water and levels is not None and boat_rule["enabled"] and not levels.geom.is_empty:
        moorings = fetch_moorings(fetcher, *geo_box, proj)
        moorings = vessels.contextual_moorings(moorings, shelter, zip(piers, pier_masks))
        placed_boats = boats.plan(moorings, levels.geom.difference(fixed_port), pier_shapes, own_area,
                                  int(boat_rule["max"])) if moorings else []
        if placed_boats:
            say(0.937, "Amarrando botes")
            kept = []
            models = {}
            shoreline = levels.geom.boundary
            for i, (x, y, yaw, shape) in enumerate(placed_boats):
                tone = int(_hash(int(x * 7.0) * 100_003 + int(y * 7.0), 71) * len(boats.HULLS))
                key = f"boat_{shape}_{tone + 1}"
                if key not in models:
                    near = boat_model(key, shape, tone, enhanced)
                    far = boat_model(key + "_far", shape, tone, False) if enhanced else None
                    models[key] = near, far
                length, beam, _, depth = boats.SHAPES[shape]
                floating = list(vessels.float_nodes(f"Boats_{shape}_{tone + 1}_{i}", *models[key], (x, y, yaw),
                                (length, beam, depth), vessel_surfaces, water_floor, shoreline.distance(Point(x, y))))
                if floating:
                    nodes.extend(floating)
                    occupied.append(boats.footprint(x, y, yaw, shape))
                    kept.append(_godot(x, y, floating[0].placement[2]) + [round(float(yaw), 3), shape])
            furniture["boats"] = kept
            stats["boats"] = len(kept)

    # ---- puerto: barcos y contenedores de la imagen satelital, grúas pórtico en los terminales
    port_rule = rules["harbour"]
    if opts.water and levels is not None and port_rule["enabled"] and (not levels.geom.is_empty or terminals):
        yard_polys = terminals
        ship_water = levels.geom.intersection(own_area).difference(fixed_port)
        ship_water = shapely.Polygon() if observed else harbour.water_for_ships(ship_water, [*pier_masks, *occupied])
        sat_img = None
        if (port_rule["ships"] and not ship_water.is_empty) or (port_rule["containers"] and yard_polys):
            try:
                port_zoom = imagery.pick_zoom(float(port_rule["resolution"]))
                sat_rect = own_area.bounds
                sat_img = np.asarray(imagery.crop(*sat_rect, port_zoom, 6144).convert("RGB"))
            except FetchError as exc:
                notes.append(f"Sin imagen general para el puerto ({exc})")
        metal_mesh, box_mesh = MeshBuilder(), MeshBuilder()
        paint = harbour_art.paint_material(library.get("ship_paint"))
        paint_mean = paint["mean"]
        box_atlas = None
        if sat_img is not None and port_rule["ships"] and not ship_water.is_empty:
            candidates = harbour.find_ships(sat_img, sat_rect, ship_water, {**port_rule, "vessel_variants": enhanced})
            ships, reserved = [], []
            shoreline = levels.geom.boundary
            for index, ship in enumerate(candidates):
                hull = dockside.footprint(ship.centre, ship.axis, ship.length, ship.beam).buffer(.6)
                if not ship_water.covers(hull) or any(hull.intersects(other) for other in reserved):
                    continue
                if ship.kind == "container" and box_atlas is None:
                    box_atlas = harbour_art.container_atlas(library.get("container_steel"))
                local = replace(ship, centre=(0., 0.), axis=(1., 0.))

                def ship_model(detail):
                    steel, cargo = MeshBuilder(), MeshBuilder()
                    harbour.ship_mesh(steel, cargo, local, 0., index, paint_mean,
                                      box_atlas["mean"] if box_atlas else None, detail=detail)
                    ship_prims = [(steel, material("ShipPaint", image=paint["image"], normal_image=paint["normal_image"],
                                   orm_image=paint["orm_image"], repeat=True, roughness=0.6))]
                    if not cargo.empty:
                        ship_prims.append((cargo, material("Container", image=box_atlas["image"],
                                           normal_image=box_atlas["normal_image"], orm_image=box_atlas["orm_image"], roughness=.7)))
                    return ship_prims

                x, y = ship.centre
                yaw = math.atan2(ship.axis[1], ship.axis[0])
                dims = (ship.length, ship.beam, vessels.draft(ship.kind, ship.length, ship.beam))
                floating = list(vessels.float_nodes(f"Ships_{ship.kind}_{index}", ship_model(opts.visual),
                                ship_model("far") if enhanced else None, (x, y, yaw), dims,
                                vessel_surfaces, water_floor, shoreline.distance(Point(x, y))))
                if floating:
                    ships.append(ship)
                    reserved.append(hull)
                    nodes.extend(floating)
            if ships:
                stats["ships"] = len(ships)
                stats["container_ships"] = sum(s.kind == "container" for s in ships)
                stats["ship_kinds"] = {k: sum(s.kind == k for s in ships) for k in sorted({s.kind for s in ships})}
        ship_meshes = metal_mesh, box_mesh
        ship_atlas = box_atlas
        metal_mesh, box_mesh = MeshBuilder(), MeshBuilder()
        far_port = MeshBuilder() if (piece.lod if piece else opts.tiles and opts.tiles_lod) else None
        cranes = []
        if port_rule["cranes"] and terminals and not levels.geom.is_empty:
            limit = int(port_rule["max_cranes"])
            mapped, inferred = [], []
            for terminal in terminals:
                points = maritime.mapped_cranes(shelter, [terminal], levels.geom)
                if points:
                    mapped.extend(points)
                else:
                    inferred.extend(harbour.berth_cranes([terminal], levels.geom, float(port_rule["crane_spacing"]), limit))
            if enhanced:
                inferred = dockside.refine_cranes(inferred, sat_img, own_area.bounds, levels.geom, terminals)
            cranes = maritime.safe_cranes(mapped + inferred, terminals, own_area, levels.geom, port_obstacles, limit)
        if port_rule["containers"] and yard_polys:
            # El centro cartografiado puede dejar el carro trasero tierra adentro de la franja de maniobra.
            crane_reservations = [unary_union(dockside.crane_supports(at, axis)).convex_hull.buffer(2)
                                  for at, axis in cranes]
            port_blocked = unary_union([port_obstacles.buffer(2, quad_segs=2), fixed_port, *crane_reservations,
                                        levels.geom.buffer(harbour.APRON, quad_segs=2)])
            yard_image, yard_rect, evidence = sat_img, own_area.bounds, None
            if opts.yard_ortho:
                yard_image, yard_rect, evidence = yard_photo.load(opts.yard_ortho, proj, own_area.bounds)
            rails = [f.geom for f in features if f.kind == "rail"]
            layout, report = container_yard.plan(yard_polys, own_area, port_blocked, ground_z, port_rule,
                                                 yard_image, yard_rect, rails)
            if evidence:
                report["reference"] = evidence
                notes.append("Ortofoto de patio usada para posición y color. Alturas, longitudes y cantidades estimadas.")
            stats["container_yard"] = report
            stacks = [s.equipment() for s in layout]
            if stacks:
                box_atlas = box_atlas or harbour_art.container_atlas(library.get("container_steel"))
                if report["compact_stacks"]:
                    box_atlas = yard_photo.stack_atlas(box_atlas)
                container_yard.draw(box_mesh, layout, box_atlas["mean"])
                if far_port is not None:
                    for stack in layout:
                        top = stack.base + stack.tiers * (2.896 if stack.high else 2.591)
                        harbour_art.box(far_port, stack.center, stack.axis, container_yard.LENGTH / 2,
                                        container_yard.WIDTH / 2, stack.base, top, stack.colour)
                report["triangles"] = box_mesh.triangle_count
                stats["container_stacks"] = len(stacks)
                if yard_image is None:
                    notes.append("Patio de contenedores OSM sin ortofoto. Pilas, colores y densidad estimados, sin inventario real.")
                if enhanced:
                    locks = container_yard.door_details(layout, rails, material("YardLocks", metallic=.62, roughness=.54))
                    if locks:
                        nodes.append(locks)
                        report["lock_instances"] = len(locks.instances)
                    yards = [p.intersection(own_area) for p in yard_polys]
                    reservations = []
                    gear = {}
                    if yard_image is None:
                        report["lane_marks_m"] = container_yard.lane_marks(
                            metal_mesh, layout, own_area, port_blocked, terminals, ground_z, paint_mean)
                    elif not evidence:
                        gear = dockside.yard_gear(metal_mesh, stacks, yards, port_blocked, ground_z, paint_mean, reservations)
                    if port_rule["cranes"]:
                        gantries = dockside.yard_gantry(metal_mesh, stacks, yards, unary_union([port_blocked, *reservations]), ground_z, paint_mean)
                        if gantries:
                            gear["rtg"] = gantries
                    if gear:
                        stats["yard_gear"] = gear
        if cranes:
            stats["port_crane_positions"] = [
                dict(edge_xy=list(at), seaward=list(axis), source="osm" if (at, axis) in mapped else "estimated")
                for at, axis in cranes]
            crane_colour = harbour.crane_colour(cranes)
            for at, seaward in cranes:
                edge, sea_dir = np.asarray(at), np.asarray(seaward)
                crane_z = float(ground_z((edge-sea_dir*5)[None,:])[0])
                harbour.crane_mesh(metal_mesh, at, seaward, crane_z, crane_colour, paint_mean, detail=opts.visual)
                if far_port is not None:
                    dockside.distant_crane(far_port, at, seaward, crane_z, crane_colour)
                if enhanced:
                    if (at, seaward) in mapped:
                        center = shapely.Point(edge - 18 * sea_dir)
                        edge = np.asarray(shapely.shortest_line(center, levels.geom).coords[-1])
                    dockside.berth(metal_mesh, edge, sea_dir, crane_z, levels.geom, paint_mean, ground_z, own_area, port_obstacles)
            stats["port_cranes"] = len(cranes)
        if far_port is not None and not far_port.empty:
            nodes.append(Node("PortDistant", [(far_port, material("PortDistant", roughness=.76))]))
            stats["port_lod_triangles"] = far_port.triangle_count
        for name, (metal_mesh, box_mesh), atlas in [("Harbour", ship_meshes, ship_atlas),
                                                    ("PortEquipment", (metal_mesh, box_mesh), box_atlas)]:
            prims = []
            if not metal_mesh.empty:
                prims.append((metal_mesh, material("ShipPaint", image=paint["image"], normal_image=paint["normal_image"], orm_image=paint["orm_image"],
                                                   repeat=True, roughness=0.6)))  # fmt: skip
            if not box_mesh.empty and atlas is not None:
                label = "YardContainer" if ship_atlas and atlas is not ship_atlas else "Container"
                prims.append((box_mesh, material(label, image=atlas["image"], normal_image=atlas["normal_image"],
                                                 orm_image=atlas["orm_image"], roughness=0.7)))  # fmt: skip
            if prims:
                say(0.938, "Llenando el puerto")
                nodes.append(Node(f"{name}{col}", prims))

    # ---- tendido eléctrico: postes, torres y cables de las líneas que OSM tiene dibujadas
    if opts.power_lines:
        first_power_node = len(nodes)
        power_lines, power_poles = power_data.lines, power_data.poles
        rail_reserve = power.RailEnvelope(tracks if streets is not None else [], layers.TRACK_STRIP)
        carriage = streets.carriage if streets is not None else None

        def near_rail(geom, margin=0.0):
            return track_tree is not None and len(track_tree.query(geom, predicate="dwithin", distance=layers.TRACK_STRIP + margin)) > 0

        def crosses_transport(line):
            return near_rail(line) or (carriage is not None and carriage.intersects(line))

        # Cableado aéreo de barrio: postes generados por las veredas donde la red de distribución es aérea.
        street_grid = overhead.street_poles(rules, country, urban, features, records, streets, power_data, area, own_area, footprints,
                                            trunk_xy, streets.props.get("lamps", []) if opts.furniture and streets else [], near_rail)  # fmt: skip
        power_lines, power_poles = power_lines + street_grid["lines"], power_poles + street_grid["poles"]
        if street_grid.get("lamp_ids") and lamp_nodes:
            # Los faroles de barrio que quedaron donde va un poste se montan en él: solo el brazo, sin poste propio.
            stats["lamps_mounted"] = luminaires.remount(nodes, lamp_nodes, streets.props["lamps"], street_grid["lamp_ids"], lamp_lights,
                                                        luminaires.heights(rules)["bracket"], lambda m: model_prims("lamp_bracket", lambda: m)[0])  # fmt: skip
        supports, spans = [], []
        if power_lines or power_poles:
            walls = shapely.STRtree(footprints) if footprints else None
            supports, spans = streetlife.power_layout(power_lines, power_poles, area, own_area,
                                                      lambda line: crosses_transport(line) or
                                                      (walls is not None and len(walls.query(line, predicate="intersects")) > 0),
                                                      observed_only=observed_only)
        if supports or spans:
            say(0.94, "Tendiendo cables")
            specs: dict[int, power.Spec] = {}

            def spec_of(info: dict, style: str) -> power.Spec:
                # Un apoyo, una forma: la misma para todos los vanos que sostiene.
                if id(info) not in specs:
                    specs[id(info)] = power.support_spec(info["kind"], info["line"], info["node"], country, info["turn"], info["end"], style)
                return specs[id(info)]

            def invades_track(x, y, style, info):
                spec = spec_of(info, style)
                radius = power.body_width(spec)[0] * 1.42 if spec.lattice else 0.55
                if spec.design in ("h_frame", "guyed_v"):
                    radius = max(radius, max(abs(u) for u, _ in spec.phases))
                return near_rail(Point(x, y), radius)

            if track_tree is not None:
                supports = [s for s in supports if not invades_track(s[0], s[1], s[3], s[4])]
                spans = [s for s in spans if not any(invades_track(*s[i], s[i + 4], s[i + 6]) for i in (0, 1))]

            # El tramo es dueño del vano entero por su punto medio (power_layout).
            far_power = MeshBuilder() if (piece.lod if piece else opts.tiles and opts.tiles_lod) else None
            masts, cables, insulators = MeshBuilder(), MeshBuilder(), MeshBuilder()
            kinds: dict[str, int] = {}
            # Casas para las acometidas y los transformadores: plantas chicas y bajas, enteras.
            house_recs = [r for r in records if not r.get("skip") and r["min_height"] <= 0 and r["poly"].area <= 350.0 and r["height"] <= 12.0
                          and r["feat"].tags.get("building") in power.HOUSE_TYPES]  # fmt: skip
            house_tree = shapely.STRtree([r["poly"] for r in house_recs]) if house_recs else None
            marked = [f.geom for f in power_data.extra if f.kind == "transformer"]
            marked_tree = shapely.STRtree(marked) if marked else None
            candidates = []
            # Donde la línea se mete bajo tierra: un extremo de un tramo subterráneo o un nodo ``power=terminal``.
            ends = [Point(c) for f in power_data.extra if f.kind == "cable" for c in (f.geom.coords[0], f.geom.coords[-1])]
            ends += [f.geom for f in power_data.extra if f.kind == "terminal"]
            ends_tree = shapely.STRtree(ends) if ends else None
            extras_count = {"transformers": 0, "guys": 0, "service_drops": 0}

            def ground1(x: float, y: float) -> float:
                return float(ground_z(np.array([[x, y]]))[0])

            lights = MeshBuilder()
            groups: dict[tuple, list] = {}  # firma del apoyo -> (spec, filas de copias)
            for x, y, across, style, info in supports:
                spec = spec_of(info, style)
                zg = ground1(x, y)
                if far_power is not None:
                    power.add_silhouette(far_power, x, y, zg, across, spec)
                groups.setdefault(power.signature(spec), [spec, []])[1].append((x, y, zg, math.atan2(across[1], across[0]), across))
            for k_g, (spec, rows) in enumerate(groups.values()):
                if len(rows) >= power.INSTANCE_MIN:
                    # Apoyos iguales: un solo modelo con sus copias (Godot los importa como MultiMesh).
                    model, model_ins, model_light = MeshBuilder(), MeshBuilder(), MeshBuilder()
                    power.add_support(model, 0.0, 0.0, 0.0, (1.0, 0.0), spec, model_ins)
                    beacon = opts.night_lights and power.add_beacon(model_light, 0.0, 0.0, 0.0, spec)
                    prims_g = [(model, material("PowerPoles", roughness=0.85)), (model_ins, material("Insulators", roughness=0.35))]
                    if beacon:
                        prims_g.append((model_light, material("AviationLight", color=(0.9, 0.05, 0.03, 1.0), roughness=0.4, emissive=(1.0, 0.0, 0.0),
                                                                    emissive_strength=1.2)))  # fmt: skip
                    name = "PowerTowers" if spec.lattice or spec.design == "monopole" else "PowerPoles"
                    nodes.append(Node(f"{name}_{spec.design}_{k_g}", [p for p in prims_g if not p[0].empty],
                                      instances=np.array([[x, y, zg, yaw, 1.0, 1.0] for x, y, zg, yaw, _ in rows])))  # fmt: skip
                else:
                    for x, y, zg, _, across in rows:
                        power.add_support(masts, x, y, zg, across, spec, insulators)
                        if opts.night_lights:
                            power.add_beacon(lights, x, y, zg, spec)
                kinds[spec.design] = kinds.get(spec.design, 0) + len(rows)
                extras_count["beacons"] = extras_count.get("beacons", 0) + (len(rows) if power.top_of(spec) >= power.BEACON_HEIGHT else 0)
            for x, y, across, style, info in supports:
                spec = spec_of(info, style)
                zg = ground1(x, y)
                if ends_tree is not None and len(ends_tree.query(Point(x, y).buffer(4.0))):
                    power.add_down_leads(masts, x, y, zg, across, spec)
                    extras_count["terminals"] = extras_count.get("terminals", 0) + 1
                if spec.design not in ("pole", "h_frame") or spec.vclass != "distribution":
                    continue
                here = Point(x, y)
                near = [int(i) for i in house_tree.query(here.buffer(power.DROP_REACH))] if house_tree is not None else []
                if marked_tree is not None and len(marked_tree.query(here, predicate="dwithin", distance=3.0)):
                    info["transformer"] = True
                if power.wants_transformer(spec, info, int(abs(x) * 7 + abs(y) * 13), 0 if observed_only else len(near)):
                    power.add_transformer(masts, x, y, zg, across, spec)
                    extras_count["transformers"] += 1
                    if not (info.get("transformer") or info["node"].get("transformer")):
                        extras_count["inferred_transformers"] = extras_count.get("inferred_transformers", 0) + 1
                if observed_only:
                    continue
                if power.needs_guy(spec, info) and not crosses_transport(LineString([(x, y), power.guy_anchor(x, y, spec, info["pull"])])):
                    power.add_guy(cables, x, y, zg, spec, info["pull"], ground1)
                    extras_count["guys"] += 1
                for i in near:
                    distance = house_recs[i]["poly"].distance(here)
                    if 0.1 < distance <= power.DROP_REACH:
                        candidates.append((distance, x, y, i, zg + spec.height - 0.9))
            # Primero la acometida viable más corta, independiente del orden de los postes en OSM.
            served = set()
            drops = {}
            for _, x, y, i, start_z in sorted(candidates):
                if len(served) >= power.MAX_DROPS:
                    break
                if i in served or drops.get((x, y), 0) >= power.DROPS_PER_POLE:
                    continue
                rec = house_recs[i]
                here = Point(x, y)
                wall = nearest_points(rec["poly"].exterior, here)[0]
                drop = LineString([here, wall])
                if crosses_transport(drop) or (walls is not None and len(walls.query(drop, predicate="crosses"))):
                    continue
                zw = ground1(wall.x, wall.y) + min(rec["height"] - 0.6, 3.6)
                power.add_drop(cables, (x, y, start_z), (wall.x, wall.y, zw))
                served.add(i)
                drops[x, y] = drops.get((x, y), 0) + 1
            extras_count["service_drops"] = len(served)
            conductors = 0
            telecom = not observed_only and bool(rules["overhead_lines"].get("telecom", True))
            braced: set[tuple[float, float]] = set()
            for a, b, across_a, across_b, style_a, style_b, info_a, info_b in spans:
                inside = [area.contains(Point(a)), area.contains(Point(b))]
                za, zb = ground_z(np.array([a if inside[0] else b, b if inside[1] else a]))  # fuera del mapa no hay terreno
                spec_a, spec_b = spec_of(info_a, style_a), spec_of(info_b, style_b)
                route = LineString([a, b])
                width = max(abs(u) for sp in (spec_a, spec_b) for u, _ in sp.phases) + 0.3
                crossing = near_rail(route, width)
                ceiling = rail_reserve.ceiling(route, width) if crossing else None
                generated = bool(info_a["node"].get("generated")) and bool(info_b["node"].get("generated"))
                if (crossing and (generated or info_a["line"].get("inferred") or ceiling is None)) or (
                        generated and carriage is not None and carriage.intersects(route)):
                    extras_count["omitted_spans"] = extras_count.get("omitted_spans", 0) + 1
                    continue
                drawn = power.add_span(cables, (a[0], a[1], float(za)), (b[0], b[1], float(zb)), across_a, across_b,
                                       spec_a, spec_b, steps=8 if all(inside) else 24, ceiling=ceiling,
                                       distant=far_power,
                                       inside=None if all(inside) else lambda x, y: area.contains(Point(x, y)))  # fmt: skip
                if not drawn:
                    extras_count["omitted_spans"] = extras_count.get("omitted_spans", 0) + 1
                    continue
                if info_a["line"].get("inferred") or generated:
                    extras_count["inferred_spans"] = extras_count.get("inferred_spans", 0) + 1
                if generated:
                    extras_count["street_spans"] = extras_count.get("street_spans", 0) + 1
                else:
                    conductors += drawn
                # Bajo los cables de energía de un barrio, los de telecomunicaciones, de poste en poste.
                if telecom and not crossing and not crosses_transport(route) and all(inside) and (generated or urban) and all(sp.design == "pole" and sp.vclass == "distribution" for sp in (spec_a, spec_b)):
                    overhead.add_telecom_span(cables, (a[0], a[1], float(za)), (b[0], b[1], float(zb)), across_a, across_b,
                                              int(abs(a[0] + b[0]) * 7 + abs(a[1] + b[1]) * 13))  # fmt: skip
                    for p, zp in ((a, za), (b, zb)):
                        if (round(float(p[0]), 1), round(float(p[1]), 1)) not in braced:
                            braced.add((round(float(p[0]), 1), round(float(p[1]), 1)))
                            overhead.add_telecom_brackets(cables, float(p[0]), float(p[1]), float(zp))
                    extras_count["telecom_spans"] = extras_count.get("telecom_spans", 0) + 1
            prims = [(masts, material("PowerPoles", roughness=0.85)), (insulators, material("Insulators", roughness=0.35))]
            if not lights.empty:
                prims.append((lights, material("AviationLight", color=(0.9, 0.05, 0.03, 1.0), roughness=0.4, emissive=(1.0, 0.0, 0.0), emissive_strength=1.2)))
            if any(not p[0].empty for p in prims):
                nodes.append(Node("PowerLines", [p for p in prims if not p[0].empty]))
            if far_power is not None and not far_power.empty:
                nodes.append(Node("PowerDistant", [(far_power, material("PowerPoles", roughness=0.85))]))
            if not cables.empty:
                # Los cables, finos y muchos, van en una malla por baldosa: el motor descarta las que no ve.
                for key, part in sorted(tile_export._split_mesh(cables, tile_export.Grid(area.bounds, opts.chunk_size)).items()):
                    nodes.append(Node(f"PowerLines_Cables_{tile_export.tile_name(key)}", [(part, material("Cables", roughness=0.6))]))
            made = [s for s in supports if s[4]["node"].get("generated")]
            if made:
                stats["street_poles"], stats["street_lamps_on_poles"] = len(made), street_grid["lamps"]
                for s_made in made:
                    kinds[spec_of(s_made[4], s_made[3]).design] -= 1
                kinds = {k: v for k, v in kinds.items() if v > 0}
            stats["power_supports"], stats["power_spans"] = len(supports) - len(made), len(spans) - extras_count.get("street_spans", 0) - extras_count.get("omitted_spans", 0)
            stats["power_designs"], stats["power_conductors"] = dict(sorted(kinds.items())), conductors
            stats.update({f"power_{k}": v for k, v in extras_count.items()})
        # Instalaciones: subestaciones, aerogeneradores, pórticos sueltos y ductos sobre el suelo.
        plant, plant_fence, plant_white, pipes = MeshBuilder(), MeshBuilder(), MeshBuilder(), MeshBuilder()
        plant_lights, plant_beacons = MeshBuilder(), MeshBuilder()
        gravel = []
        plant_counts = {"substations": 0, "wind_turbines": 0, "pipelines": 0}

        def ground_xy1(x: float, y: float) -> float:
            return float(ground_z(np.array([[x, y]]))[0])

        for f in power_data.extra:
            if f.kind == "substation" and f.tags.get("location") in ("underground", "indoor", "underwater"):
                continue
            if f.kind == "substation" and own_area.intersects(f.geom) and area.contains(f.geom):
                made = power.substation(f.geom, ground_xy1, f.tags, f.osm_id)
                for src, dst in ((made["steel"], plant), (made["fence"], plant_fence), (made["lights"], plant_lights)):
                    if not src.empty:
                        pos, nrm, uv, col, idx = src.arrays()
                        dst.add(pos, nrm, idx, uv, col)
                if made["gravel"] is not None:
                    gravel.append(made["gravel"])
                plant_counts["substations"] += 1
            elif f.kind == "generator" and f.tags.get("generator:source") == "wind" and own_area.contains(f.geom):
                turbine, hub = power.wind_turbine(f.tags, f.osm_id)
                zt = ground_xy1(f.geom.x, f.geom.y)
                if opts.night_lights:  # baliza sobre la góndola
                    layers.add_oriented_box(plant_beacons, (f.geom.x, f.geom.y), (1.0, 0.0), 0.3, 0.3, zt + hub + power.nacelle_top(f.tags, hub),
                                            zt + hub + power.nacelle_top(f.tags, hub) + 0.5, (1.0, 1.0, 1.0))  # fmt: skip
                yaw = power._hash(f.osm_id, 7) * 2 * math.pi
                pos, nrm, uv, col, idx = turbine.arrays()
                c, sn = math.cos(yaw), math.sin(yaw)
                rot = np.array([[c, -sn, 0.0], [sn, c, 0.0], [0.0, 0.0, 1.0]])
                plant_white.add(pos @ rot.T + [f.geom.x, f.geom.y, ground_xy1(f.geom.x, f.geom.y)], nrm @ rot.T, idx, uv, col)
                plant_counts["wind_turbines"] += 1
            elif f.kind == "portal" and f.geom.geom_type == "LineString" and own_area.contains(f.geom.centroid):
                p0, p1 = np.asarray(f.geom.coords[0]), np.asarray(f.geom.coords[-1])
                power.add_gantry(plant, p0, p1, min(ground_xy1(*p0), ground_xy1(*p1)), power._number(f.tags.get("height")) or 12.0)
            elif f.kind == "pipeline" and own_area.intersects(f.geom):
                clipped = f.geom.intersection(own_area)
                for part in getattr(clipped, "geoms", [clipped]):
                    if part.geom_type == "LineString" and part.length >= 4.0:
                        power.pipeline(pipes, part, ground_xy1, f.tags)
                plant_counts["pipelines"] += 1
        prims = [(plant, material("PowerPlant", roughness=0.7, metallic=0.4)), (plant_fence, material("Fences", roughness=0.8, double_sided=True)),
                 (plant_white, material("WindTurbines", roughness=0.45)), (pipes, material("Pipelines", roughness=0.5, metallic=0.5))]  # fmt: skip
        if not plant_lights.empty:
            glow = dict(emissive=(1.0, 0.9, 0.7), emissive_strength=3.0) if opts.night_lights else {}
            prims.append((plant_lights, material("PlantLights", roughness=0.4, **glow)))
        if not plant_beacons.empty:
            prims.append((plant_beacons, material("AviationLight", color=(0.9, 0.05, 0.03, 1.0), roughness=0.4, emissive=(1.0, 0.0, 0.0), emissive_strength=1.2)))
        if gravel:
            gravel_mesh = MeshBuilder()
            layers.drape(gravel_mesh, unary_union(gravel).intersection(own_area), hf, area.bounds, 4.0, 0.06, 2.0, list(power.GRAVEL))
            prims.append((gravel_mesh, material("Gravel", roughness=0.95)))
        prims = [p for p in prims if not p[0].empty]
        if prims:
            nodes.append(Node("PowerPlant", prims))
        stats.update({f"power_{k}": v for k, v in plant_counts.items() if v})
        # Solo primitivas de color liso de este bloque. Mantener UV de grava, luces y cercos.
        palette = power.tint_texture() if len(nodes) > first_power_node else None
        for node in nodes[first_power_node:]:
            for i, (mesh, index) in enumerate(node.primitives):
                mat = materials[index]
                if mat.name in ("PowerPoles", "Insulators", "Cables", "PowerPlant") and mat.image in (None, palette):
                    mat.image, mat.image_mime = palette, "image/png"
                    node.primitives[i] = (power.tint_uv(mesh), index)

    # ---- grafitis y manchas: un solo material para todas las calcomanías, en piezas para que Godot deje de dibujarlas de lejos
    if grime_site is not None and not grime_site.mesh.empty:
        grime_index = material("Grime", **grime.material_spec(grime_site.region))
        nodes.extend(grime.nodes(grime_site.mesh, grime_index))
        stats["grime"] = dict(grime_site.counts)
        stats["graffiti_detail"] = grime_site.audit
    if ages is not None and sum(ages.counts.values()):
        stats["building_ages"] = dict(ages.counts)  # de dónde salió la edad: osm, vecinos o tipo
    # ---- oclusión ambiental horneada: muros más oscuros abajo y en los rincones, manchas de contacto en el suelo
    if occlusion.settings(rules)["enabled"]:
        say(0.94, "Horneando la oclusión ambiental")
        ao_spans = (list(streets.spans) + (list(railway.spans) if opts.rails else [])) if streets else []
        stats["ambient_occlusion"] = occlusion.bake(nodes, records, tree_points, ao_spans, hf, streets, rules, material)

    # La oclusión necesita los cuadriláteros originales antes de separar las caras por UV.
    swatches = {}
    for node in nodes:
        if opts.facade_details and node.name.startswith("Buildings_"):
            masonry = MeshBuilder()
            for i, (mesh, index) in enumerate(node.primitives):
                mat = materials[index]
                if mat.name.startswith("Facade_") and mat.image:
                    node.primitives[i] = detail_surfaces.extract_masonry(mesh, mat, masonry, swatches), index
            if not masonry.empty:
                node.primitives.append((masonry, finish(detail_surfaces.MINERAL)))
        for i, (mesh, index) in enumerate(node.primitives):
            if index == named.get(detail_surfaces.MINERAL):
                node.primitives[i] = detail_surfaces.project(mesh), index
            elif index == named.get(detail_surfaces.CLOTH):
                node.primitives[i] = detail_surfaces.project(mesh, .1), index

    # ---- exportación
    say(0.95, "Escribiendo el modelo")
    sources = [
        "Geometría © colaboradores de OpenStreetMap (ODbL)",
        opts.imagery_attribution if not catalog else "Imagen satelital usada solo como referencia de materiales y colores (no va dentro del modelo): " + opts.imagery_attribution,
        "Elevación: Mapzen Terrain Tiles (AWS Open Data)",
    ]
    if ref := stats.get("container_yard", {}).get("reference"):
        sources.append(f"Ortofoto de patio {ref['date']} — {ref['credit']}")
    if any("airport" in row for row in runway_audit):
        sources.append("Runway dimensions: OurAirports (public domain, https://ourairports.com/data/)")
    if apron_audit:
        sources.append("Published apron data: " + apron_audit["source"])
    if observed:
        sources.append(ais_info["attribution"])
    sources.extend(dict.fromkeys(credit for rec in records for credit in rec.get("survey_credits", [])))
    sources.extend(sorted({row[key] for row in stats.get("agriculture", []) for key in ("source", "ortho")
                           if key in row and row[key] != "OpenStreetMap"}))
    hospital_rows = hospital_rhythm.report(records)
    if hospital_rows:
        stats["hospital_evidence"] = hospital_rows
    if library.used_online:
        sources.append(material_catalog.ATTRIBUTION)
    if added_buildings:
        sources.append(ml_footprints.ATTRIBUTION)
    if prop_library and prop_library.used:
        stats["asset_library"] = prop_library.used
        stats["asset_budget"] = prop_library.budget()
        sources.append("Poly Haven (CC0) — https://polyhaven.com/license")
    stats["buildings_from_ml"] = added_buildings
    if used_logos:
        sources.append(brands.attribution(used_logos))
    if solids:
        sources.append(f"LoD2 © {city_report['source']} ({city_report['license']}) {city_report['url']} · "
                       "Geometría reproyectada, triangulada y situada sobre el terreno local")
        terrain_source = city_report.get("terrain", {})
        if terrain_source.get("applied"):
            sources.append(f"Corte de base estimado con © {terrain_source['source']} ({terrain_source['license']}) {terrain_source['url']}")
    if used_photos:
        sources.append("Colores de fachada a partir de fotos de " + " y ".join(sorted({p.source.capitalize() for p in used_photos})) + " (" + ", ".join(sorted({p.license or "sin licencia indicada" for p in used_photos})) + ")")
    out = Path(opts.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    for survey in surveys.values():
        if survey.get("used"):
            sources.append(survey["credit"])
            stats.setdefault("landmark_surveys", []).append({k: v for k, v in survey.items() if k not in ("image", "atlas", "mesh", "relief")})
    if opts.trees and habitat is not veg:
        sources.extend(habitat.reasons)
    sources.extend(sorted({f"{info['source']} ({info['license']})" for info in tree_evidence if "source" in info}))
    extras = {"origin_lat": opts.lat, "origin_lon": opts.lon, "origin_elevation": round(elevation, 2), "attribution": sources}
    # Cielo y bruma del lugar (ver ``mapgen.atmosphere``): en el .json y en un nodo vacío del .glb para Godot y el visor.
    atmo_rules = rules["atmosphere"]
    atmo = atmosphere.describe(opts.lat, opts.lon, elevation, veg.code, rules, urban=urban, seed=opts.seed,
                               built_fraction=sum(rec["poly"].area for rec in records) / land,
                               mean_height=float(np.mean([rec["height"] for rec in records])) if records else 0.0,
                               coast=levels is not None and any(b["kind"] == "sea" for b in levels.bodies),
                               enclosed=atmosphere.probe_basin(fetcher, proj, atmo_rules["basin_probe_km"] * 1000.0)
                               if atmo_rules["enabled"] and atmo_rules["haze"] and not opts.flat else None)  # fmt: skip
    if atmo:
        extras["atmosphere"] = atmo
    if not opts.instancing and opts.copy_triangles > 0:
        lightened = lod.lighten_copies(nodes, opts.copy_triangles)
        if lightened["after"] < lightened["before"]:
            stats["copies_simplified"] = lightened
            notes.append(
                f"Muchas copias de árboles o mobiliario: sus modelos se simplificaron ({lightened['before']} -> {lightened['after']} triángulos) "
                "para que el archivo no pese de más. Con --instancing se conservan completos."
            )
    if opts.collision:
        # Lo que se repite (árboles, faroles, autos, bancas…) choca como una caja: un nodo de colisión sin malla visible.
        solid = colliders.node(nodes, len(materials) - 1 if materials else 0)
        if solid is not None:
            nodes.append(solid)
            stats["prop_colliders"] = int(solid.primitives[0][0].arrays()[0].shape[0] // 8)

    # Los niveles comparten las mismas colisiones y sombras de contacto.
    if prop_library and prop_library.used:
        nodes = list(prop_library.levels(nodes, opts.instancing))

    # Después de sombras y colisiones: el nivel lejano no es otro vehículo físico.
    if distant:
        paired = []
        for node in nodes:
            if node.name.startswith("BikeParking_") and node.name in distant and node.instances is not None:
                paired.extend(vehicle_levels(node, distant[node.name], opts.instancing))
            elif node.name.startswith(("ParkedCars_", "Traffic_")) and node.instances is not None:
                key = node.name.replace("ParkedCars_", "car_", 1).removeprefix("Traffic_")
                paired.extend(vehicle_levels(node, distant[key], opts.instancing))
            else:
                paired.append(node)
        nodes = paired

    def light_pieces(group: list[Node]) -> list[Node]:
        if not (stats.get("lights") and opts.light_tile > 0):
            return group
        # Cada malla recibe solo unas pocas luces en la mayoría de los motores: las superficies grandes se parten.
        pieces: list[Node] = []
        for node in group:
            if (node.extras or {}).get("mapgen_prop"):
                pieces.append(node)  # no cortar solo parte de una pareja LOD
                continue
            if node.primitives and node.instances is not None and not opts.instancing and not node.children:
                node = Node(node.name, [(bake_instances(mesh, node.instances), mat) for mesh, mat in node.primitives], extras=node.extras)
            splittable = node.primitives and node.instances is None and not node.children and node.placement is None
            pieces.extend(split_node(node, opts.light_tile) if splittable else [node])
        return pieces

    tile_manifest = None
    if piece:
        nodes = piece.cut(nodes)
        nodes += [atmosphere.node(atmo)] if atmo else []
        extras = {**extras, "corridor_origin_lat": piece.origin[0], "corridor_origin_lon": piece.origin[1],
                  "corridor_offset": [round(piece.offset[0], 3), 0.0, round(-piece.offset[1], 3)]}  # fmt: skip
        piece.row = piece.write(str(out), nodes, materials, extras, instancing=opts.instancing, compact=opts.compact,
                                far=piece.lod, prepare=light_pieces)  # fmt: skip
        file_bytes = piece.row["bytes"]
    elif opts.tiles > 0:
        tiles_dir = out.with_suffix("")
        tile_manifest = tile_export.write_tiles(str(tiles_dir), nodes, materials, opts.tiles, bounds, extras, instancing=opts.instancing,
                                                compact=opts.compact, far=opts.tiles_lod, prepare=light_pieces)  # fmt: skip
        file_bytes, texture_bytes = tile_export.folder_bytes(str(tiles_dir))
        # Lo que hace falta para agrandar el mapa después («mapgen extend») sin que se note la unión.
        from . import extend

        extend.save_map_state(tiles_dir, opts, bounds, hf, elevation, country, rules["driving_side"], veg.summary().get("climate", opts.climate))
    else:
        nodes = light_pieces(nodes) + ([atmosphere.node(atmo)] if atmo else [])
        write_glb(str(out), nodes, materials, extras, instancing=opts.instancing, compact=opts.compact)
        file_bytes = out.stat().st_size
    triangles = 0
    for node in [n for top in nodes for n in (top, *top.children)]:
        if node.name == "PortDistant":  # La geometría alternativa se cuenta en port_lod_triangles.
            continue
        copies = len(node.instances) if node.instances is not None else 1
        triangles += copies * sum(mesh.triangle_count for mesh, _ in node.primitives)
    landmark_rows = []
    seen_refs: set[str] = set()
    refs_dir = out.with_name(out.stem + "_referencias")
    for lm in marks:
        rec = records[lm.index]
        if rec.get("skip") or (lm.inherited and not rec["feat"].tags.get("name")):
            continue
        centre = rec["poly"].representative_point()
        landmark_rows.append(
            {
                "name": lm.name,
                "category": lm.category,
                "category_name": landmarks.CATEGORY_NAMES.get(lm.category, lm.category),
                "osm_id": rec["feat"].osm_id,
                "wikidata": lm.wikidata,
                "wikidata_matched_by_name": lm.matched_by_name,
                "position": _godot(centre.x, centre.y, float(hf.sample(centre.x, centre.y))),
                "height": round(float(rec["height"]), 1),
                "style": rec.get("style", ""),
                "roof": rec.get("roof", "flat"),
                "colour_source": rec.get("colour_source", ""),
                "materials": lm.materials,
                "architectural_styles": lm.styles,
                "reference_photo": lm.page_url,
                "more_photos": "https://commons.wikimedia.org/wiki/Category:" + lm.commons_category.replace(" ", "_") if lm.commons_category else "",
                **landmarks.recognisability(lm, rec["feat"].tags, rec.get("colour_source", ""), proj.to_geo(centre.x, centre.y)),
            }
        )
        if opts.save_references and lm.image and lm.image not in seen_refs:
            seen_refs.add(lm.image)
            try:
                blob = fetcher.get(lm.image_url, allow_404=True)
            except Exception:
                blob = None
            if blob:
                refs_dir.mkdir(parents=True, exist_ok=True)
                safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in (lm.name or lm.wikidata or lm.image))[:80].strip()
                (refs_dir / f"{safe}.jpg").write_bytes(blob)
    incomplete = [row for row in landmark_rows if row["missing"]]
    if incomplete:
        notes.append(f"{len(incomplete)} de {len(landmark_rows)} edificios emblemáticos tienen datos incompletos en OSM: "
                     "landmarks[].missing dice qué falta y edit_url abre el editor ahí")  # fmt: skip
    if any(row["reference_photo"] for row in landmark_rows):
        sources.append("Fotos de referencia de Wikimedia Commons (licencia de cada foto en su página)")
    hidden = ("city_model", "cache_dir", "output", "mapillary_token", "yard_ortho", "ais_snapshot", "tree_inventory", "agriculture")
    summary = {
        "glb": str(out) if tile_manifest is None else None,
        "origin": {"lat": opts.lat, "lon": opts.lon, "elevation_m": round(elevation, 2)},
        "size_m": side,
        "houses": [rec["house_report"] for rec in records if "house_report" in rec],
        "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; origen en el punto elegido",
        "terrain": {"cell_m": round(step, 3), "chunks": n_chunks**2, "mean_y": round(float(hf.heights.mean()), 2),
                    "min_y": round(float(hf.heights.min()), 2), "max_y": round(float(hf.heights.max()), 2)},
        "country": country,
        "driving_side": rules["driving_side"],
        "context": "urban" if urban else "rural",
        "water": levels.summary() if levels is not None else {},
        "vegetation": {**veg.summary(), "tree_habitat": habitat.code,
                       "tree_wild_mix": habitat.mix, "tree_planted_mix": planted_mix,
                       "wood_spacing_m": habitat.profile["wood"], "park_spacing_m": habitat.profile["park"],
                       "planted": dict(sorted(species_count.items(), key=lambda kv: -kv[1])), **season},
        "ground": {
            "mode": opts.ground if catalog else "satellite",
            "m_per_px": round(px_m, 3) if catalog else round(meters_per_pixel(opts.lat, zoom), 3),
            "surfaces": {ground.CLASSES[i]: round(float(v / max(1.0, ground_stats.sum())), 3) for i, v in enumerate(ground_stats) if v > 0} if catalog else {},
        },
        "imagery": {"zoom": zoom, "m_per_px": round(px_m, 3) if catalog else round(meters_per_pixel(opts.lat, zoom), 3), "used_as": "referencia" if catalog else "textura"},
        "stats": {**stats, "triangles": triangles, "nodes": len(nodes), "file_mb": round(file_bytes / 1e6, 2), "seconds": round(time.time() - started, 1)},
        "notes": notes,
        "network": dict(getattr(fetcher, "stats", {})),
        "atmosphere": atmo or {},
        "attribution": sources,
        "options": {k: v for k, v in asdict(replace(opts, piece=None)).items() if k not in hidden and k != "piece"},
    }
    if ais_info:
        summary["ais"] = ais_info
    if tile_manifest is not None:
        summary["tiles"] = {
            "folder": str(tiles_dir),
            "manifest": str(tiles_dir / tile_export.MANIFEST),
            "tile_size_m": opts.tiles,
            "count": len(tile_manifest["tiles"]),
            "with_lod": sum(1 for row in tile_manifest["tiles"] if row["lod"]),
            "textures_mb": round(texture_bytes / 1e6, 2),
        }
    if piece:
        summary["corridor"] = {"piece": piece.name, "origin": {"lat": piece.origin[0], "lon": piece.origin[1], "elevation_m": round(piece.datum, 2)},
                               "offset": [round(piece.offset[0], 3), 0.0, round(-piece.offset[1], 3)]}  # fmt: skip
    meta = {
        **summary,
        "roads": streets.lines if streets else [],
        "trees": tree_points,
        "tree_evidence": tree_evidence,
        "tree_conflicts": tree_conflicts,
        "tree_passages": tree_passages,
        "furniture": furniture,
        "traffic_signals": signal_rows,
        # Todas las luces de farol, estén o no dentro del modelo: sirven para crearlas en Godot solo cerca del jugador.
        "lights": {
            "in_model": bool(opts.night_lights),
            "color": list(LAMP_COLOUR),
            "temperature_k": opts.light_temperature,
            "lamps": [_godot(l["x"], l["y"], l["z"]) for l in lamp_lights],
            "styles": [l["style"] for l in lamp_lights],  # estilo de cada luz (ver ``mapgen.luminaires``), en el mismo orden
        },
        "landmarks": landmark_rows,
        **({"city_model": city_report} if city_report is not None else {}),
        "photo_evidence": {"version": 1, "frames": photo_audit,
                           "footprints": [{"osm_id": rec["feat"].osm_id,
                                           "colour_support": "photo_estimate" if (rec.get("photo") or {}).get("colour") is not None else "no_photo",
                                           "outline_m": np.asarray(rec["poly"].exterior.coords).round(3).tolist()}
                                          for rec in records] if photo_audit else []},
        "photos": [{**p.record(), "position": _godot(p.x, p.y, 0.0), "heading": p.heading} for p in used_photos],
    }
    if opts.roads and opts.rails and rules["rails"].get("cab_views"):
        meta["cab_views"] = railways.cab_views(tracks, piece.clip if piece else area, float(rules["rails"]["cab_eye_m"]))
    # ---- datos para el juego: grafo de calles (archivo aparte) y lugares con nombre
    if opts.graph:
        graph = road_graph or roadgraph.build(osm, proj, bounds, tunnel_portals.Field(hf, portal_plan) if portal_plan is not None else hf, rules, country, urban, streets, clip=piece.clip if piece else None)
        # Preserve the terrain diagonal for moving tyres. Bound metadata on
        # large maps, where the original per-edge height profile remains valid.
        if opts.traffic and stats.get("traffic") and hf.heights.size <= 262144:
            graph["traffic_ground"] = dict(x=hf.x0, y=hf.y0, dx=hf.dx, dy=hf.dy, nx=hf.nx, ny=hf.ny,
                                           cm=np.rint(hf.heights.ravel() * 100).astype(int).tolist())
        meta["graph"] = summary["graph"] = roadgraph.export(out.with_name(out.stem + "_grafo.json"), graph)
    if opts.places:
        found = places.collect(osm, features, proj, own_area, hf, {rec["feat"].osm_id: rec["height"] for rec in records})
        if piece:
            mine = {f.osm_id for f in features if f.kind == "building" and piece.owns_building(f.geom)}
            found["buildings"] = [row for row in found["buildings"] if row.get("osm_id") in mine]
        meta.update(found)
        summary["places"] = meta["places"] = places.counts(found)
    # ---- revisión automática (ver mapgen.quality): solo informa, no cambia la geometría
    if opts.quality:
        say(0.995, "Revisando la escena")
        from . import quality

        try:
            meta["quality"] = quality.from_generation(meta, records, features, hf, own_area, nodes, materials, sea)
            summary["quality"] = {k: meta["quality"][k] for k in ("counts", "by_severity")}
            if quality.note(meta["quality"]):
                notes.append(quality.note(meta["quality"]))
        except Exception as exc:  # es un informe: si falla, el modelo sale igual
            notes.append(f"No se pudo revisar la escena: {exc}")
    meta_path = out.with_suffix(".json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    summary["metadata"] = str(meta_path)
    say(1.0, "Listo")
    return summary
