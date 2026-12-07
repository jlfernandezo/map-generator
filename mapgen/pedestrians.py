"""Peatones: figuras humanas livianas en veredas, cruces, paraderos, plazas y andenes.

Son personas comunes, no estatuas: las estatuas de bronce de monumentos (``mapgen.extras.figure``) son otra cosa
y no se tocan. Aquí hay unas pocas siluetas de pocos triángulos (de pie, caminando, con bolso y niño), cada una en
algunas tenidas con colores por vértice, que se copian como instancias con su alto propio (1,55 a 1,85 m un
adulto). Reglas generales, para cualquier ciudad:

* caminan por las veredas de las calles a lo largo de ellas, más donde hay comercio (``shop``, ``amenity``), cerca
  de estaciones y paraderos; poco en calles residenciales y nada en autopistas;
* esperan, mirando a la calle, en los paraderos (bajo el refugio o a su lado) y en los pasos peatonales;
* en las plazas (``highway=pedestrian`` con ``area=yes``) y en los andenes al aire libre hay gente repartida;
* nunca sobre la calzada, las vías, dentro de un edificio ni encima de un árbol, banca, poste o paradero;
* hay un tope por tesela (``tile`` metros, o el lado de las partes del mapa) y un tope total.

Todo es determinista: la suerte de cada lugar sale del ``osm_id`` de su vía, cruce o paradero y de su posición.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from . import layers, props
from .gltf import MeshBuilder

# ------------------------------------------------------------------ figuras

POSES = ("standing", "walking", "bag", "child")
ADULT_HEIGHT = 1.72  # alto del modelo de adulto; cada copia se escala a su alto propio
CHILD_HEIGHT = 1.15
ADULT_RANGE = (1.55, 1.85)
CHILD_RANGE = (1.0, 1.32)

SKIN = [(0.93, 0.76, 0.64), (0.8, 0.6, 0.45), (0.6, 0.42, 0.3), (0.38, 0.25, 0.18)]
HAIR = [(0.06, 0.05, 0.05), (0.22, 0.14, 0.08), (0.45, 0.3, 0.16), (0.78, 0.65, 0.38), (0.6, 0.6, 0.6)]
TOPS = [(0.92, 0.92, 0.9), (0.12, 0.16, 0.3), (0.62, 0.12, 0.12), (0.78, 0.6, 0.2), (0.2, 0.36, 0.26),
        (0.45, 0.46, 0.48), (0.08, 0.08, 0.09), (0.5, 0.66, 0.82), (0.78, 0.5, 0.56)]  # fmt: skip
BOTTOMS = [(0.16, 0.24, 0.4), (0.07, 0.07, 0.08), (0.6, 0.54, 0.4), (0.32, 0.33, 0.35), (0.25, 0.3, 0.48)]
SHOES = [(0.05, 0.05, 0.05), (0.85, 0.85, 0.83), (0.3, 0.2, 0.12)]
BAGS = [(0.35, 0.2, 0.1), (0.08, 0.08, 0.08), (0.55, 0.1, 0.12), (0.7, 0.6, 0.45)]
OUTFITS = 6  # tenidas por silueta: cada una es un modelo aparte (un nodo de copias)
KINDS = [(pose, outfit) for pose in POSES for outfit in range(OUTFITS)]


def _unit(*values) -> float:
    """Número en [0, 1) que depende solo de ``values`` (enteros): la suerte determinista de cada cosa."""
    h = 0x811C9DC5
    for v in values:
        h = ((h ^ (int(v) & 0xFFFFFFFF)) * 0x01000193) & 0xFFFFFFFF
        h ^= h >> 13
        h = (h * 0x5BD1E995) & 0xFFFFFFFF
        h ^= h >> 15
    return (h & 0xFFFFFF) / float(0x1000000)


def outfit_colours(outfit: int, pose: str) -> dict:
    """Piel, pelo, polera, pantalón, zapatos y bolso de una tenida: fijos para cada (silueta, tenida), y distintos
    entre las tenidas de una misma silueta (cada tabla se recorre con un paso propio)."""
    p = POSES.index(pose)

    def pick(table, step, salt):
        return table[(outfit * step + p * salt) % len(table)]

    return {"skin": pick(SKIN, 3, 1), "hair": pick(HAIR, 2, 3), "top": pick(TOPS, 4, 2), "bottom": pick(BOTTOMS, 3, 1), "shoes": pick(SHOES, 1, 1),
            "bag": pick(BAGS, 1, 2), "sleeves": (outfit + p) % 3 != 0}  # fmt: skip


def _squash(dst: MeshBuilder, src: MeshBuilder, sx: float = 1.0) -> None:
    """Copia en ``dst`` las piezas de ``props.tube`` hechas en ``src``, achatando x (el fondo del cuerpo: el torso no
    es un cilindro)."""
    if src.empty:
        return
    pos, nrm, uv, col, idx = src.arrays()
    pos = pos.copy()
    pos[:, 0] *= sx
    nrm = nrm.copy()
    nrm[:, 0] /= sx
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    dst.add(pos, nrm, idx, uv, col)


def person(pose: str, outfit: int) -> dict:
    """Persona de pocos triángulos, con los pies en z = 0, mirando a +x (los hombros a lo largo de y).

    ``standing``: de pie, brazos a los lados; ``walking``: dando un paso, brazos al compás; ``bag``: caminando con
    un bolso al hombro; ``child``: un niño caminando, de cabeza proporcionalmente más grande."""
    c = outfit_colours(outfit, pose)
    m, t, torso = MeshBuilder(), MeshBuilder(), MeshBuilder()  # cajas, tubos, torso
    child = pose == "child"
    k = CHILD_HEIGHT / ADULT_HEIGHT if child else 1.0
    head = 1.22 if child else 1.0
    stride = 0.0 if pose == "standing" else (0.15 if child else 0.2)
    swing = stride * 0.7
    hip, knee, shoulder = 0.9 * k, 0.48 * k, 1.42 * k
    if child:  # piernas algo más cortas y cabeza más grande: la cabeza cabe en el mismo alto total
        hip, knee, shoulder = 0.82 * k, 0.44 * k, 1.36 * k
    sides = 5
    for side in (-1, 1):
        fx = side * stride  # pie derecho (y < 0) adelante, izquierdo atrás, o al revés: da igual
        fy = side * 0.1 * k
        props.box_mesh(m, [fx - 0.05 * k, fy - 0.045 * k, 0.0], [fx + 0.18 * k, fy + 0.045 * k, 0.075 * k], c["shoes"])
        props.tube(t, [[fx + 0.02 * k, fy, 0.06 * k], [fx * 0.5, side * 0.095 * k, knee], [0.0, side * 0.09 * k, hip]],
                   [0.05 * k, 0.06 * k, 0.085 * k], sides, c["bottom"])  # fmt: skip
        # Brazo: al caminar se mueve al revés que la pierna del mismo lado.
        hand_x = -side * swing
        elbow = [hand_x * 0.5 + 0.01 * k, side * 0.235 * k, shoulder - 0.29 * k]
        hand = [hand_x + 0.03 * k, side * 0.225 * k, shoulder - 0.56 * k]
        if pose == "bag" and side > 0:  # el brazo del bolso queda quieto, sujetando la correa
            elbow, hand = [0.03 * k, 0.24 * k, shoulder - 0.28 * k], [0.09 * k, 0.2 * k, shoulder - 0.42 * k]
        props.tube(t, [[0.0, side * 0.2 * k, shoulder - 0.02 * k], elbow], [0.052 * k, 0.045 * k], 4, c["top"])
        props.tube(t, [elbow, hand], [0.043 * k, 0.034 * k], 4, c["top"] if c["sleeves"] else c["skin"], cap=True)
    # Caderas (del color del pantalón) y torso, achatados de adelante hacia atrás.
    props.tube(torso, [[0.0, 0.0, hip - 0.06 * k], [0.0, 0.0, hip + 0.08 * k]], [0.15 * k, 0.155 * k], 6, c["bottom"])
    props.tube(torso, [[0.0, 0.0, hip + 0.05 * k], [0.0, 0.0, hip + 0.3 * k], [0.0, 0.0, shoulder - 0.04 * k], [0.0, 0.0, shoulder + 0.03 * k]],
               [0.15 * k, 0.145 * k, 0.185 * k, 0.12 * k], 6, c["top"], cap=True)  # fmt: skip
    _squash(m, torso, 0.62)
    # Cuello, cara y pelo.
    neck = shoulder + 0.02 * k
    r = 0.09 * k * head
    props.tube(t, [[0.0, 0.0, neck - 0.02 * k], [0.0, 0.0, neck + 0.07 * k]], 0.045 * k * head, 4, c["skin"])
    top = ADULT_HEIGHT * k
    chin = top - 2.45 * r
    props.tube(t, [[0.01 * k, 0.0, chin], [0.01 * k, 0.0, chin + 0.9 * r], [0.01 * k, 0.0, chin + 1.7 * r]], [0.75 * r, r, 0.95 * r], 6, c["skin"])
    props.tube(t, [[-0.02 * k, 0.0, chin + 1.15 * r], [-0.015 * k, 0.0, chin + 1.75 * r], [-0.01 * k, 0.0, top]], [1.06 * r, 1.03 * r, 0.45 * r], 6,
               c["hair"], cap=True)  # fmt: skip
    if pose == "bag":
        props.box_mesh(m, [-0.13 * k, 0.21 * k, hip - 0.1 * k], [0.11 * k, 0.29 * k, hip + 0.15 * k], c["bag"])
        props.tube(t, [[0.0, -0.11 * k, shoulder + 0.01 * k], [0.0, 0.25 * k, hip + 0.15 * k]], 0.014, 3, c["bag"])
    _squash(m, t)
    return {"people": m}


def model_height(pose: str) -> float:
    return CHILD_HEIGHT if pose == "child" else ADULT_HEIGHT


# ------------------------------------------------------------------ dónde

STREET_WEIGHT = {  # probabilidad base de que haya alguien en cada puesto de vereda, según la calle
    "primary": 0.2, "secondary": 0.18, "tertiary": 0.14, "unclassified": 0.07, "residential": 0.06, "living_street": 0.12,
    "service": 0.02, "primary_link": 0.05, "secondary_link": 0.05, "tertiary_link": 0.04,
    "pedestrian": 0.45, "footway": 0.1, "path": 0.03,
}  # fmt: skip
STATION_TAGS = {"railway": ("station", "halt", "subway_entrance", "tram_stop"), "public_transport": ("station",), "amenity": ("bus_station", "ferry_terminal")}
NOT_ATTRACTIONS = {"bench", "waste_basket", "parking", "parking_space", "parking_entrance", "bicycle_parking", "post_box", "drinking_water",
                   "vending_machine", "telephone", "recycling", "waste_disposal", "fountain", "clock", "motorcycle_parking", "shelter", "grit_bin",
                   "hunting_stand", "loading_dock", "charging_station", "atm", "compressed_air", "water_point", "bbq"}  # fmt: skip
# Holgura (m) alrededor de lo que ya ocupa la vereda; por omisión, OBSTACLE_GAP.
OBSTACLE_GAPS = {"bus_shelters": 2.3, "parked_cars": 2.5, "benches": 1.0, "bicycle_parkings": 1.2, "trees": 0.65, "boats": 0.0}
OBSTACLE_GAP = 0.5
BODY = 0.3  # medio ancho de una persona: la vereda tiene que caberla entera
SPACING = 0.8  # distancia mínima entre dos personas


def attractions(osm: dict, proj, features: list) -> tuple[list, list]:
    """Puntos de comercio y servicios (``shop``, ``amenity``) y de estaciones y paraderos grandes, en metros."""
    shops, stations = [], []
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        if not tags:
            continue
        if "lat" in el:
            lat, lon = el["lat"], el["lon"]
        elif "center" in el:
            lat, lon = el["center"]["lat"], el["center"]["lon"]
        else:
            continue
        station = any(tags.get(key) in values for key, values in STATION_TAGS.items())
        shop = "shop" in tags or (tags.get("amenity") and tags["amenity"] not in NOT_ATTRACTIONS and tags["amenity"] not in STATION_TAGS["amenity"])
        if station or shop:
            x, y = proj.to_local(lat, lon)
            (stations if station else shops).append((float(x), float(y)))
    for f in features:  # edificios de comercio dibujados como tales
        if f.kind == "building" and ("shop" in f.tags or f.tags.get("building") in ("retail", "commercial", "supermarket")):
            c = f.geom.centroid
            shops.append((c.x, c.y))
    return shops, stations


class _Grid:
    """Puntos con radio en una grilla de celdas de ``cell`` metros, para preguntar rápido si algo cae cerca."""

    def __init__(self, cell: float = 2.0):
        self.cell, self.items = cell, {}

    def add(self, x: float, y: float, r: float = 0.0, tag: str = "") -> None:
        self.items.setdefault((int(math.floor(x / self.cell)), int(math.floor(y / self.cell))), []).append((x, y, r, tag))

    def hits(self, x: float, y: float, reach: float, skip: tuple = ()) -> bool:
        n = int(math.ceil((reach + 3.0) / self.cell))
        cx, cy = int(math.floor(x / self.cell)), int(math.floor(y / self.cell))
        for i in range(cx - n, cx + n + 1):
            for j in range(cy - n, cy + n + 1):
                for px, py, r, tag in self.items.get((i, j), ()):
                    if tag not in skip and math.hypot(px - x, py - y) < reach + r:
                        return True
        return False


def _near_counts(points: list, xy: np.ndarray, reach: float) -> np.ndarray:
    if not points or not len(xy):
        return np.zeros(len(xy))
    tree = shapely.STRtree(shapely.points(np.asarray(points, float)))
    hit, _ = tree.query(shapely.points(xy), predicate="dwithin", distance=reach)
    return np.bincount(hit, minlength=len(xy)).astype(float)


def _nearest_distance(points: list, xy: np.ndarray) -> np.ndarray:
    if not points or not len(xy):
        return np.full(len(xy), np.inf)
    tree = shapely.STRtree(shapely.points(np.asarray(points, float)))
    queried = shapely.points(xy)
    _, d = tree.query_nearest(queried, return_distance=True, all_matches=False)
    return np.asarray(d, float)


def _line_xy(row: dict) -> np.ndarray:
    """Los puntos de un eje de ``Streets.lines`` (vienen en ejes de Godot: x, alto, -y) en el plano del mapa."""
    pts = np.asarray(row["points"], float)
    return np.column_stack([pts[:, 0], -pts[:, 2]])


def plan(lines: list, walk, carriage, plaza, platforms: list, crossings: list, stops: list, shelters: list, shops: list,
         stations: list, blocked, obstacles: list, area, rule: dict, tile: float) -> list[tuple]:
    """Dónde va cada persona: [(x, y, rumbo, silueta, tenida, escala horizontal, escala vertical, z o NaN, lugar)].

    ``lines``: ejes de calles y sendas como en ``Streets.lines``; ``walk``: por dónde se camina (veredas, sendas,
    plazas); ``carriage``: la calzada; ``plaza``: las plazas; ``platforms``: andenes [(polígono, alto del piso(x, y))];
    ``crossings``: pasos peatonales [(x, y, osm_id)]; ``stops``: paraderos sin refugio [(x, y, osm_id)];
    ``shelters``: refugios de paradero [(x, y, giro)] (su frente, -y del modelo, mira a la calle); ``shops`` y
    ``stations``: puntos que atraen gente; ``blocked``: geometrías donde nadie puede estar (edificios, vías, monumentos);
    ``obstacles``: [(x, y, tipo)] de lo que ocupa la vereda (árboles, bancas, postes…); ``area``: el mapa.
    El rumbo es el giro del modelo, que mira a +x. ``z`` NaN: apoyar en el suelo; si no, el piso del andén."""
    rng_rule = {**DEFAULTS, **(rule or {})}
    weights = {**STREET_WEIGHT, **rng_rule.get("streets", {})}
    shop_reach, station_reach = float(rng_rule["shop_reach"]), float(rng_rule["station_reach"])
    walk = walk if walk is not None and not walk.is_empty else None
    carriage = carriage if carriage is not None and not carriage.is_empty else None
    blocked = [g for g in (blocked or []) if g is not None and not g.is_empty]
    blocked_tree = shapely.STRtree(blocked) if blocked else None
    for geom in (walk, carriage, area):
        if geom is not None:
            shapely.prepare(geom)
    taken = _Grid(2.0)
    for x, y, kind in obstacles:
        taken.add(x, y, OBSTACLE_GAPS.get(kind, OBSTACLE_GAP), kind)
    people = _Grid(2.0)
    out: list[tuple] = []

    def free(x: float, y: float, on_walk: bool = True, skip: tuple = ()) -> bool:
        if area is not None and not shapely.contains_xy(area, x, y):
            return False
        if blocked_tree is not None and len(blocked_tree.query(Point(x, y).buffer(BODY, quad_segs=2), predicate="intersects")):
            return False
        if carriage is not None and carriage.intersects(Point(x, y).buffer(0.2, quad_segs=2)):
            return False
        if on_walk and walk is not None and not walk.contains(Point(x, y).buffer(BODY, quad_segs=2)):
            return False
        if on_walk and walk is None:
            return False
        return not taken.hits(x, y, BODY, skip) and not people.hits(x, y, SPACING)

    def pose_for(u: float, waiting: bool) -> int:
        if waiting:
            return 0 if u < 0.75 else 2  # de pie; algunos con bolso
        return 1 if u < 0.6 else (2 if u < 0.85 else 0)

    def put(x, y, yaw, pose, seed, place, z=float("nan")):
        outfit = int(_unit(seed, 11) * OUTFITS)
        name = POSES[pose]
        low, high = CHILD_RANGE if name == "child" else ADULT_RANGE
        height = low + (high - low) * (0.5 * (_unit(seed, 12) + _unit(seed, 13)))  # más gente de estatura media
        sv = height / model_height(name)
        sh = sv * (0.92 + 0.14 * _unit(seed, 14))
        out.append((float(x), float(y), float(yaw), name, outfit, round(sh, 3), round(sv, 3), z, place))
        people.add(x, y)

    # Cuánta gente atrae cada lugar: el comercio cercano, las estaciones y los paraderos.
    stop_points = [(x, y) for x, y, _ in shelters] + [(x, y) for x, y, _ in stops]

    def busy(xy: np.ndarray) -> np.ndarray:
        bonus = float(rng_rule["shop_bonus"]) * np.minimum(_near_counts(shops, xy, shop_reach), float(rng_rule["shop_cap"]))
        d = _nearest_distance(stations, xy)
        bonus += float(rng_rule["station_bonus"]) * np.clip(1.0 - d / station_reach, 0.0, 1.0)
        d = _nearest_distance(stop_points, xy)
        bonus += float(rng_rule["stop_bonus"]) * np.clip(1.0 - d / 30.0, 0.0, 1.0)
        return bonus

    # ---- paraderos: gente esperando bajo el refugio o a su lado, mirando a la calle
    for n, (x, y, yaw) in enumerate(shelters):
        seed = int(round(x * 10)) * 100_003 + int(round(y * 10))
        count = int(_unit(seed, 21) * (int(rng_rule["stop_max"]) + 1))
        c, s = math.cos(yaw), math.sin(yaw)
        facing = yaw - math.pi / 2  # el frente del refugio (-y del modelo) mira a la calle
        slots = [(-1.2, -0.3), (0.0, -0.35), (1.2, -0.3), (2.7, -0.2), (-2.7, -0.2)]
        start = int(_unit(seed, 22) * len(slots))
        for k in range(count):
            u, v = slots[(start + k) % len(slots)]
            px, py = x + c * u - s * v, y + s * u + c * v
            if free(px, py, on_walk=False, skip=("bus_shelters", "benches")):
                put(px, py, facing + (_unit(seed, 30 + k) - 0.5) * 0.8, pose_for(_unit(seed, 40 + k), True), seed + k, "stop")
    road_lines = [(row, LineString(_line_xy(row))) for row in lines if row.get("kind") == "road" and len(row.get("points", ())) >= 2]
    road_tree = shapely.STRtree([g for _, g in road_lines]) if road_lines else None

    def road_at(x: float, y: float, reach: float):
        if road_tree is None:
            return None
        i = int(road_tree.nearest(Point(x, y)))
        row, line = road_lines[i]
        if line.distance(Point(x, y)) > reach or weights.get(row.get("highway"), 0.0) <= 0.0:
            return None
        return row, line

    # ---- paraderos sin refugio: de pie en la vereda junto al punto, mirando a la calle
    for x, y, osm_id in stops:
        hit = road_at(x, y, 25.0)
        if hit is None:
            continue
        row, line = hit
        foot = line.interpolate(line.project(Point(x, y)))
        away = np.array([x - foot.x, y - foot.y])
        if np.hypot(*away) < 0.5:
            continue  # punto sobre el eje: no se sabe de qué lado espera la gente
        away /= np.hypot(*away)
        reach = row["width"] / 2 + 1.0
        count = int(_unit(osm_id, 21) * (int(rng_rule["stop_max"]) + 1))
        along = np.array([-away[1], away[0]])
        for k in range(count):
            px, py = np.array([foot.x, foot.y]) + away * (reach + 0.3 * _unit(osm_id, 50 + k)) + along * (k - (count - 1) / 2) * 0.9
            if free(px, py):
                put(px, py, math.atan2(-away[1], -away[0]) + (_unit(osm_id, 30 + k) - 0.5) * 0.6, pose_for(_unit(osm_id, 40 + k), True), osm_id * 7 + k, "stop")

    # ---- pasos peatonales: gente esperando en cada lado, mirando a la calle que va a cruzar
    cross_xy = np.array([[x, y] for x, y, _ in crossings]) if crossings else np.zeros((0, 2))
    cross_busy = busy(cross_xy)
    for (x, y, osm_id), extra in zip(crossings, cross_busy):
        hit = road_at(x, y, 1.5)
        if hit is None:
            continue
        row, line = hit
        at = line.project(Point(x, y))
        a, b = line.interpolate(max(0.0, at - 1.0)), line.interpolate(min(line.length, at + 1.0))
        d = np.array([b.x - a.x, b.y - a.y])
        if np.hypot(*d) < 1e-6:
            continue
        d /= np.hypot(*d)
        normal = np.array([-d[1], d[0]])
        p = min(float(rng_rule["busy_cap"]), float(rng_rule["crossing"]) + extra)
        for side in (-1, 1):
            for k in range(2):
                if _unit(osm_id, side + 3, k) >= p * (1.0 if k == 0 else 0.5):
                    break
                lateral = (k - 0.5) * 1.1 + (_unit(osm_id, side + 7, k) - 0.5) * 0.4
                px, py = np.array([x, y]) + normal * side * (row["width"] / 2 + 0.9 + 0.4 * _unit(osm_id, side, k)) + d * lateral
                if free(px, py):
                    put(px, py, math.atan2(-normal[1] * side, -normal[0] * side) + (_unit(osm_id, side, k, 9) - 0.5) * 0.5,
                        pose_for(_unit(osm_id, side, k, 5), True), osm_id * 13 + side * 3 + k, "crossing")  # fmt: skip

    # ---- andenes: gente repartida, la mayoría mirando a la vía
    density = float(rng_rule["platform_density"])
    for poly, top in platforms:
        inner = poly.buffer(-1.0, join_style="mitre")
        if inner.is_empty:
            continue
        rect = poly.minimum_rotated_rectangle
        coords = np.asarray(rect.exterior.coords)[:3]
        e0, e1 = coords[1] - coords[0], coords[2] - coords[1]
        axis = e0 if np.hypot(*e0) >= np.hypot(*e1) else e1
        axis_yaw = math.atan2(axis[1], axis[0])
        centre = np.array([poly.centroid.x, poly.centroid.y])
        step = 3.0
        x0, y0, x1, y1 = inner.bounds
        for gx in np.arange(x0 + step / 2, x1, step):
            for gy in np.arange(y0 + step / 2, y1, step):
                seed = int(round(gx * 10)) * 100_003 + int(round(gy * 10))
                if _unit(seed, 61) >= density * step * step:
                    continue
                px, py = gx + (_unit(seed, 62) - 0.5) * step * 0.8, gy + (_unit(seed, 63) - 0.5) * step * 0.8
                if not inner.contains(Point(px, py)) or not free(px, py, on_walk=False):
                    continue
                u = _unit(seed, 64)
                if u < 0.6:  # esperando el tren: mira al borde más cercano
                    out_side = 1.0 if (np.array([px, py]) - centre) @ np.array([-math.sin(axis_yaw), math.cos(axis_yaw)]) > 0 else -1.0
                    yaw, pose = axis_yaw + out_side * math.pi / 2, pose_for(_unit(seed, 65), True)
                else:
                    yaw, pose = axis_yaw + (math.pi if _unit(seed, 66) < 0.5 else 0.0), pose_for(_unit(seed, 65), False)
                z = float(np.atleast_1d(top(np.array([px]), np.array([py])))[0])
                put(px, py, yaw, pose, seed, "platform", z)

    # ---- veredas y sendas: gente caminando a lo largo de la calle
    spacing = float(rng_rule["spacing"])
    spots, info = [], []
    for row in lines:
        weight = weights.get(row.get("highway"), 0.0)
        if weight <= 0.0 or len(row.get("points", ())) < 2:
            continue
        line = LineString(_line_xy(row))
        if line.length < 1.0:
            continue
        osm_id = int(row.get("id") or 0)
        if row.get("kind") == "path":
            half = max(0.4, float(row.get("width") or 1.6) / 2 - 0.5)
            sides = [(0.0, tuple(np.arange(-half, half + 0.01, 0.7)) if half > 0.5 else (-0.3, 0.3))]
        else:
            half = float(row["width"]) / 2
            sides = []
            for sign, walk_w in ((1.0, float(row.get("sidewalk_left") or 0.0)), (-1.0, float(row.get("sidewalk_right") or 0.0))):
                if walk_w > 0.6:
                    sides.append((sign, tuple(half + d for d in np.arange(0.5, walk_w + 2.6, 0.5))))
        for n, at in enumerate(np.arange(spacing * 0.5, line.length, spacing)):
            a, b = line.interpolate(max(0.0, at - 0.5)), line.interpolate(min(line.length, at + 0.5))
            d = np.array([b.x - a.x, b.y - a.y])
            if np.hypot(*d) < 1e-6:
                continue
            d /= np.hypot(*d)
            p = line.interpolate(at)
            for sign, offsets in sides:
                seed = osm_id * 1_000 + n * 2 + (sign > 0)
                shift = (_unit(seed, 71) - 0.5) * spacing * 0.6
                spots.append((p.x + d[0] * shift, p.y + d[1] * shift, d, sign, offsets, seed, weight))
    if spots:
        extra = busy(np.array([[s[0], s[1]] for s in spots]))
        cap = float(rng_rule["busy_cap"])
        for (x, y, d, sign, offsets, seed, weight), bonus in zip(spots, extra):
            if _unit(seed, 72) >= min(cap, weight + bonus):
                continue
            normal = np.array([-d[1], d[0]]) * (sign if sign else 1.0)
            start = int(_unit(seed, 73) * len(offsets))
            order = list(offsets[start:]) + list(offsets[:start])
            yaw = math.atan2(d[1], d[0]) + (math.pi if _unit(seed, 74) < 0.5 else 0.0)
            pose = pose_for(_unit(seed, 75), False)
            for off in order:
                px, py = x + normal[0] * off, y + normal[1] * off
                if free(px, py):
                    put(px, py, yaw + (_unit(seed, 76) - 0.5) * 0.15, pose, seed, "sidewalk")
                    if pose != 0 and _unit(seed, 77) < float(rng_rule["children"]):
                        # Un niño de la mano, al lado: hacia la calle o hacia la fachada, donde quepa.
                        for lateral in (0.55, -0.55):
                            cx, cy = px + normal[0] * lateral, py + normal[1] * lateral
                            if free(cx, cy):
                                put(cx, cy, yaw, POSES.index("child"), seed + 1, "sidewalk")
                                break
                    break

    # ---- plazas: gente repartida, caminando en cualquier dirección o detenida
    if plaza is not None and not plaza.is_empty:
        step = 5.0
        x0, y0, x1, y1 = plaza.bounds
        grid = [(gx, gy) for gx in np.arange(x0 + step / 2, x1, step) for gy in np.arange(y0 + step / 2, y1, step)]
        if grid:
            grid_xy = np.array(grid)
            inside = shapely.contains_xy(plaza, grid_xy[:, 0], grid_xy[:, 1])
            grid_xy = grid_xy[inside]
            extra = busy(grid_xy)
            base = float(rng_rule["plaza_density"]) * step * step
            for (gx, gy), bonus in zip(grid_xy, extra):
                seed = int(round(gx * 10)) * 100_003 + int(round(gy * 10))
                if _unit(seed, 81) >= min(float(rng_rule["busy_cap"]), base * (1.0 + 2.0 * bonus)):
                    continue
                px, py = gx + (_unit(seed, 82) - 0.5) * step * 0.8, gy + (_unit(seed, 83) - 0.5) * step * 0.8
                if not plaza.contains(Point(px, py)) or not free(px, py):
                    continue
                u = _unit(seed, 84)
                pose = 3 if u < 0.08 else pose_for(_unit(seed, 85), _unit(seed, 86) < 0.3)
                put(px, py, _unit(seed, 87) * 2 * math.pi, pose, seed, "plaza")

    return cap_per_tile(out, tile, int(rng_rule["per_tile"]), int(rng_rule["max"]))


def cap_per_tile(rows: list, tile: float, per_tile: int, total: int) -> list:
    """A lo más ``per_tile`` personas por tesela de ``tile`` metros y ``total`` en todo el mapa.

    Se queda con una muestra pareja (por suerte de cada lugar), no con las primeras: lo que se recorta es gente
    de todos los contextos por igual."""
    order = sorted(range(len(rows)), key=lambda i: _unit(int(round(rows[i][0] * 10)), int(round(rows[i][1] * 10)), 91))
    counts: dict = {}
    kept = []
    for i in order:
        x, y = rows[i][0], rows[i][1]
        key = (int(math.floor(x / tile)), int(math.floor(y / tile)))
        if counts.get(key, 0) >= per_tile:
            continue
        counts[key] = counts.get(key, 0) + 1
        kept.append(i)
    if len(kept) > total:
        kept = kept[:total]
    return [rows[i] for i in sorted(kept)]


DEFAULTS = {
    "enabled": True,
    "max": 400,  # tope en todo el mapa
    "per_tile": 40,  # tope por tesela
    "tile": 100.0,  # lado de la tesela (m) si el mapa no va en partes
    "spacing": 7.0,  # cada cuántos metros, por lado de calle, puede haber alguien
    "shop_reach": 40.0,
    "shop_bonus": 0.1,  # por cada local a menos de shop_reach
    "shop_cap": 6,
    "station_reach": 150.0,
    "station_bonus": 0.35,
    "stop_bonus": 0.2,
    "busy_cap": 0.85,
    "crossing": 0.25,  # probabilidad base de que alguien espere en cada lado de un paso
    "stop_max": 3,
    "platform_density": 0.02,  # personas por m² en los andenes
    "plaza_density": 0.006,  # personas por m² en las plazas, antes de lo que atrae el comercio
    "children": 0.08,
}


def squares(features: list, area):
    """Plazas y explanadas peatonales: áreas ``highway=pedestrian|footway`` con ``area=yes`` o ``place=square``, sin
    lo que tienen adentro con otro suelo (prados, jardineras, piletas)."""
    found = []
    for f in features:
        tags = f.tags
        if not ((tags.get("highway") in ("pedestrian", "footway") and tags.get("area") == "yes") or tags.get("place") == "square"):
            continue
        geom = f.geom
        if geom.geom_type == "LineString" and geom.is_closed and len(geom.coords) >= 4:
            geom = shapely.Polygon(geom.coords)
        found += [p.buffer(0) for p in layers.polygons_of(geom) if p.area >= 20.0]
    if not found:
        return shapely.Polygon()
    plaza = unary_union(found).intersection(area)
    soft = [f.geom for f in features if f.kind in ("park", "wood", "water") or (f.kind == "ground" and tags_soft(f.tags))]
    soft = [g for g in soft if g.geom_type in ("Polygon", "MultiPolygon") and g.intersects(plaza) and g.area < 0.8 * plaza.area]
    return plaza.difference(unary_union(soft)) if soft else plaza


def tags_soft(tags: dict) -> bool:
    """Un área de suelo que no se pisa al caminar: pasto, jardín, tierra, arena, agua."""
    from .osm import ground_class

    return ground_class(tags) not in (None, "paved", "concrete")


def gather(features: list, osm: dict, proj, streets, platforms: list, footprints: list, rail_lines: list, keep_out, own_area,
           furniture: dict, trunk_xy, rule: dict, tile: float) -> list[tuple]:
    """Junta lo que ``plan`` necesita a partir de lo que ya armó la escena y devuelve su resultado."""
    plaza = squares(features, own_area)
    walk = unary_union([g for g in (streets.sidewalks, streets.paths, plaza) if g is not None and not g.is_empty])
    # Las ciclovías van entre las sendas, pero no se camina por ellas.
    bikes = [LineString(_line_xy(row)).buffer(float(row.get("width") or 2.0) / 2 + 0.2, cap_style="flat") for row in streets.lines
             if row.get("highway") == "cycleway" and len(row.get("points", ())) >= 2]  # fmt: skip
    if bikes and not walk.is_empty:
        walk = walk.difference(unary_union(bikes))
    shops, station_points = attractions(osm, proj, features)
    crossings = [(f.geom.x, f.geom.y, f.osm_id) for f in features if f.kind == "crossing" and f.tags.get("crossing") != "no" and own_area.contains(f.geom)]
    shelters = [(float(r[0]), float(r[1]), float(r[2])) for r in streets.props.get("bus_shelters", [])]
    stops = [(f.geom.x, f.geom.y, f.osm_id) for f in features if f.kind == "bus_stop" and own_area.contains(f.geom)
             and not any(math.hypot(f.geom.x - sx, f.geom.y - sy) < 8.0 for sx, sy, _ in shelters)]  # fmt: skip
    blocked = [*footprints]
    blocked += [line.buffer(2.2, cap_style="flat") for line in rail_lines]
    if keep_out is not None and not keep_out.is_empty:
        blocked.append(keep_out)
    obstacles = []
    for kind, rows in furniture.items():
        for row in rows:
            pos = row.get("position") if isinstance(row, dict) else row  # el tránsito guarda filas con nombre
            if pos is not None and len(pos) >= 3:
                obstacles.append((float(pos[0]), float(-pos[2]), kind))
    obstacles += [(float(x), float(y), "trees") for x, y in np.asarray(trunk_xy, float).reshape(-1, 2)]
    own_platforms = []
    roofs = shapely.STRtree(footprints) if footprints else None
    for poly, top, _tags in platforms:
        for part in layers.polygons_of(poly.intersection(own_area)):
            covered = sum(part.intersection(footprints[int(i)]).area for i in roofs.query(part, predicate="intersects")) if roofs is not None else 0.0
            if covered < 0.5 * part.area:  # un andén dentro de un edificio (una estación cerrada) queda sin gente
                own_platforms.append((part, top))
    return plan(streets.lines, walk, streets.carriage, plaza, own_platforms, crossings, stops, shelters, shops, station_points,
                blocked, obstacles, own_area, rule, tile)  # fmt: skip
