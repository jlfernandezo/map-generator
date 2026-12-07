"""Revisión automática de la escena ya armada: errores que el generador puede ver solo.

No cambia nada de la geometría: solo informa. Revisa, con reglas generales que sirven en cualquier ciudad:

* ``edificio_sobre_via``: muros o techos de un edificio donde pasaría el tren (la caja envuelve o cruza la vía);
* ``agua_excesiva``: agua que cubre una fracción absurda de la tesela (un ``width`` de cauce mal puesto en OSM);
* ``vehiculos_superpuestos`` y ``vehiculo_en_edificio``: autos, buses o camiones metidos uno en otro o en un muro;
* ``objeto_flotando`` y ``objeto_enterrado``: árboles, mobiliario y vehículos lejos del suelo que tienen debajo;
* ``calle_tapada`` y ``vereda_tapada``: la planta baja de un edificio encima de una calzada o una vereda;
* ``etiqueta_imposible``: anchos, alturas, pisos o pistas de OSM que no pueden ser, con el enlace para editarlos.

Cada hallazgo lleva tipo, severidad (``error``, ``aviso``), posición (ejes de Godot, como el resto del
``.json``), ``osm_id`` cuando se sabe y ``edit_url`` para corregirlo en OpenStreetMap. ``scene.generate``
escribe la sección ``quality`` en el ``.json`` de cada escena o tramo; ``mapgen check`` revisa una salida ya
generada (el ``.glb`` y su ``.json``). Todas las búsquedas van con ``STRtree``: unos segundos aun en un mapa grande.
"""

from __future__ import annotations

import json
import math
import struct
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

VERSION = 1
MAX_PER_TYPE = 100  # hallazgos que se guardan de cada tipo (el conteo va completo)

# (a) vía: alto libre sobre el riel y medio ancho del tren más allá del riel
TRAIN_HEIGHT = 4.0
TRAIN_REACH = 0.8
RAIL_STEP = 2.0  # m entre puntos con que se recorre cada riel
# (b) agua
WATER_SHARE = 0.6  # más que esto de la tesela cubierta de agua (sin contar el mar) es sospechoso
STREAM_SHARE = 0.25  # un solo cauce dibujado como línea no tapa más que esto de la tesela
# (c) vehículos
VEHICLE_HEIGHT = 1.6
VEHICLE_SHRINK = 0.15  # m que se le quitan a cada lado: tocarse parachoque con parachoque no es un choque
VEHICLE_OVERLAP = 0.3  # m² de traslape desde los que se informa
PARKED_SIZE = (4.6, 1.9)  # caja de un auto estacionado (el .json no dice su forma)
# (d) suelo
FLOAT_TOL = 1.0  # m sobre la superficie más cercana de abajo
BURY_TOL = 0.8  # m bajo el terreno, sin ninguna superficie cerca
# (e) calles: planta baja hasta esta altura sobre el suelo; desde este traslape se informa
GROUND_FLOOR = 2.4
ROAD_COVER = 4.0  # m² de calzada bajo un edificio
SIDEWALK_COVER = 8.0  # m² de vereda bajo un edificio
MINOR_ROADS = ("service", "living_street", "track", "pedestrian")  # pasajes y accesos: OSM los dibuja a mano alzada, solo aviso
CORE_SHARE = 0.5  # fracción central de la calzada: un edificio ahí es un error y no un ancho mal estimado
EDGE_SLACK = 0.3  # m del borde de la calzada que se perdonan (el ancho de OSM es aproximado)
# (f) etiquetas
MAX_BUILDING_HEIGHT = 850.0  # más que el edificio más alto del mundo
MAX_LEVELS = 170
METRES_PER_LEVEL = (1.8, 12.0)
MAX_ROAD_WIDTH = 80.0
MAX_LANES = 16
MIN_LANE_WIDTH = 1.8

# Nodos del .glb: superficies donde algo puede apoyarse sobre el terreno
WALKABLE = ("Roads", "Sidewalks", "Paths", "PlazaBands", "Medians", "Bridges", "RailBridges", "Platforms", "Structures",
            "Piers", "Harbour", "QuayWalls", "RampEmbankments", "Embankments", "TramBed", "ColouredLanes", "Buildings",
            "Courts", "Airfield", "Ballast", "FrontYards")  # fmt: skip

SEVERITY_ORDER = {"error": 0, "aviso": 1, "info": 2}
NAMES = {
    "edificio_sobre_via": ("edificio sobre una vía", "edificios sobre una vía"),
    "agua_excesiva": ("agua que tapa demasiado", "aguas que tapan demasiado"),
    "vehiculos_superpuestos": ("par de vehículos superpuestos", "pares de vehículos superpuestos"),
    "vehiculo_en_edificio": ("vehículo dentro de un edificio", "vehículos dentro de edificios"),
    "objeto_flotando": ("objeto flotando", "objetos flotando"),
    "objeto_enterrado": ("objeto enterrado", "objetos enterrados"),
    "calle_tapada": ("calle tapada por un edificio", "calles tapadas por edificios"),
    "vereda_tapada": ("vereda tapada por un edificio", "veredas tapadas por edificios"),
    "etiqueta_imposible": ("etiqueta imposible en OSM", "etiquetas imposibles en OSM"),
}


# ------------------------------------------------------------------ datos de la escena


@dataclass
class Solid:
    """Un volumen de edificio: planta, base y techo (metros, z arriba)."""

    geom: Polygon
    bottom: float
    top: float
    osm_id: int = 0
    osm_type: str = "way"


@dataclass
class Scene:
    """Lo que la revisión necesita de una escena, en coordenadas locales (x este, y norte, z arriba)."""

    area: object  # zona propia de la escena (en un corredor, la del tramo)
    terrain: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None
    solids: list[Solid] = field(default_factory=list)
    rails: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))  # puntos sobre los rieles
    water: list[dict] = field(default_factory=list)  # {"geom", "kind": "sea"|"stream"|"area", "osm_id", "osm_type"}
    roads: list[dict] = field(default_factory=list)  # filas de ``roads`` del .json
    vehicles: list[tuple] = field(default_factory=list)  # (x, y, z, giro, largo, ancho, nombre)
    items: list[tuple] = field(default_factory=list)  # (x, y, z, tipo)
    surfaces: np.ndarray = field(default_factory=lambda: np.zeros((0, 3, 3)))  # triángulos donde se puede apoyar algo
    tagged: list[tuple] = field(default_factory=list)  # (osm_id, osm_type, etiquetas, x, y)
    known: list[dict] = field(default_factory=list)  # hallazgos ya hechos (p. ej. de etiquetas, al revisar un .glb)


def godot(x: float, y: float, z: float) -> list[float]:
    return [round(float(x), 2), round(float(z), 2), round(float(-y), 2)]


def osm_type_of(tags: dict, geom) -> str:
    if geom is not None and getattr(geom, "geom_type", "") == "Point":
        return "node"
    return "relation" if (tags or {}).get("type") in ("multipolygon", "building", "boundary") else "way"


def edit_url(osm_type: str, osm_id: int) -> str:
    return f"https://www.openstreetmap.org/edit?{osm_type}={osm_id}" if osm_id and osm_id > 0 else ""


def finding(kind: str, severity: str, x: float, y: float, z: float, message: str, osm_id: int = 0, osm_type: str = "way", **more) -> dict:
    row = {"type": kind, "severity": severity, "position": godot(x, y, z), "osm_id": int(osm_id) if osm_id and osm_id > 0 else None}
    if row["osm_id"]:
        row["osm_type"] = osm_type
        row["osm_url"] = f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
        row["edit_url"] = edit_url(osm_type, osm_id)
    row["message"] = message
    row.update({k: v for k, v in more.items() if v is not None})
    return row


def _triangle_polys(tris: np.ndarray):
    """Polígonos 2D de triángulos (T, 3, 3)."""
    ring = np.concatenate([tris[:, :, :2], tris[:, :1, :2]], axis=1)
    return shapely.polygons(ring)


def _bary_z(tris: np.ndarray, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Altura de cada triángulo en (x, y) y si el punto cae dentro (con un pequeño margen)."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    v0, v1 = b[:, :2] - a[:, :2], c[:, :2] - a[:, :2]
    v2 = np.stack([x, y], 1) - a[:, :2]
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    ok = np.abs(den) > 1e-9
    den = np.where(ok, den, 1.0)
    u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
    v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    inside = ok & (u >= -0.02) & (v >= -0.02) & (u + v <= 1.02)
    return a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2]), inside


class SurfaceSampler:
    """Alturas de una malla de triángulos bajo puntos sueltos, con STRtree."""

    def __init__(self, tris: np.ndarray):
        tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
        if len(tris):
            e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
            nz = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
            norm = np.linalg.norm(np.cross(e1, e2), axis=1)
            tris = tris[np.abs(nz) > 0.2 * np.maximum(norm, 1e-12)]  # sin muros: solo lo que se puede pisar
        self.tris = tris
        self.tree = shapely.STRtree(_triangle_polys(tris)) if len(tris) else None

    def pairs(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(índice de punto, altura) de cada triángulo bajo cada punto."""
        if self.tree is None or not len(x):
            return np.zeros(0, int), np.zeros(0)
        pt, tri = self.tree.query(shapely.points(np.stack([x, y], 1)), predicate="intersects")
        if not len(pt):
            return np.zeros(0, int), np.zeros(0)
        z, inside = _bary_z(self.tris[tri], x[pt], y[pt])
        return pt[inside], z[inside]

    def highest(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """La altura más alta bajo cada punto (NaN si no hay malla)."""
        out = np.full(len(x), -np.inf)
        pt, z = self.pairs(np.asarray(x, float), np.asarray(y, float))
        np.maximum.at(out, pt, z)
        return np.where(np.isfinite(out), out, np.nan)


# ------------------------------------------------------------------ reglas


def check_tracks(scene: Scene) -> list[dict]:
    """(a) Muros o techos de un edificio donde pasa el tren: entre el riel y ``TRAIN_HEIGHT`` sobre él."""
    rails = scene.rails
    if not len(rails) or not scene.solids:
        return []
    tree = shapely.STRtree([s.geom for s in scene.solids])
    pt, idx = tree.query(shapely.points(rails[:, :2]), predicate="dwithin", distance=TRAIN_REACH)
    worst: dict[int, tuple] = {}
    for p, i in zip(pt, idx):
        solid, z = scene.solids[int(i)], float(rails[p, 2])
        # El tren ocupa (z, z + alto): choca si el edificio está entre medio (no si va por debajo o por encima).
        if solid.bottom < z + TRAIN_HEIGHT - 0.05 and solid.top > z + 0.3:
            depth = min(solid.top, z + TRAIN_HEIGHT) - max(solid.bottom, z)
            if int(i) not in worst or depth > worst[int(i)][0]:
                worst[int(i)] = (depth, rails[p])
    out = []
    for i, (depth, (x, y, z)) in sorted(worst.items(), key=lambda kv: -kv[1][0]):
        s = scene.solids[i]
        out.append(finding("edificio_sobre_via", "error", x, y, z,
                           f"El tren pasaría por dentro de un edificio (de {s.bottom - z:+.1f} a {s.top - z:+.1f} m sobre el riel)",
                           s.osm_id, s.osm_type, clash_m=round(float(depth), 2)))  # fmt: skip
    return out


def check_water(scene: Scene) -> list[dict]:
    """(b) Agua que tapa una fracción absurda de la escena: un cauce demasiado ancho o el total sin mar."""
    area = scene.area
    if area is None or area.is_empty or area.area <= 0 or not scene.water:
        return []
    out = []
    total = area.area
    for body in scene.water:
        if body.get("kind") != "stream":
            continue
        share = body["geom"].intersection(area).area / total
        if share > STREAM_SHARE:
            c = body["geom"].intersection(area).representative_point()
            out.append(finding("agua_excesiva", "error", c.x, c.y, _z(scene, c.x, c.y),
                               f"Un cauce dibujado como línea tapa el {share:.0%} de la escena: revisa su ancho (width={body.get('width', '?')})",
                               body.get("osm_id", 0), body.get("osm_type", "way"), share=round(share, 3)))  # fmt: skip
    inland = [b["geom"] for b in scene.water if b.get("kind") != "sea"]
    if inland:
        wet = unary_union(inland).intersection(area)
        share = wet.area / total
        if share > WATER_SHARE and not out:
            c = wet.representative_point()
            out.append(finding("agua_excesiva", "aviso", c.x, c.y, _z(scene, c.x, c.y),
                               f"El agua (sin contar el mar) tapa el {share:.0%} de la escena", share=round(share, 3)))  # fmt: skip
    return out


def _z(scene: Scene, x: float, y: float) -> float:
    if scene.terrain is None:
        return 0.0
    z = float(np.asarray(scene.terrain(np.array([x]), np.array([y])))[0])
    return 0.0 if math.isnan(z) else z


def _box(x: float, y: float, yaw: float, length: float, width: float) -> Polygon:
    c, s = math.cos(yaw), math.sin(yaw)
    hl, hw = length / 2, width / 2
    return Polygon([(x + c * a - s * b, y + s * a + c * b) for a, b in ((hl, hw), (-hl, hw), (-hl, -hw), (hl, -hw))])


def check_vehicles(scene: Scene) -> list[dict]:
    """(c) Vehículos metidos uno en otro o en un edificio."""
    if not scene.vehicles:
        return []
    boxes = [_box(x, y, yaw, max(0.5, ln - 2 * VEHICLE_SHRINK), max(0.5, w - 2 * VEHICLE_SHRINK)) for x, y, _, yaw, ln, w, _ in scene.vehicles]
    zs = np.array([v[2] for v in scene.vehicles], dtype=float)
    out = []
    tree = shapely.STRtree(boxes)
    a, b = tree.query(boxes, predicate="intersects")
    for i, j in zip(a, b):
        if i >= j or abs(zs[i] - zs[j]) > VEHICLE_HEIGHT:
            continue  # cada par una vez; uno sobre un puente y otro debajo no chocan
        overlap = boxes[i].intersection(boxes[j]).area
        if overlap >= VEHICLE_OVERLAP:
            c = boxes[i].intersection(boxes[j]).centroid
            out.append(finding("vehiculos_superpuestos", "error", c.x, c.y, zs[i],
                               f"{scene.vehicles[i][6]} y {scene.vehicles[j][6]} se superponen ({overlap:.1f} m²)", overlap_m2=round(overlap, 2)))  # fmt: skip
    if scene.solids:
        st = shapely.STRtree([s.geom for s in scene.solids])
        a, b = st.query(boxes, predicate="intersects")
        seen = set()
        for i, k in zip(a, b):
            s = scene.solids[int(k)]
            if i in seen or s.bottom >= zs[i] + VEHICLE_HEIGHT or s.top <= zs[i] + 0.2:
                continue  # bajo un techo alto (cochera, paso) o sobre el edificio: no choca
            overlap = boxes[i].intersection(s.geom).area
            if overlap >= VEHICLE_OVERLAP:
                seen.add(i)
                c = boxes[i].intersection(s.geom).centroid
                out.append(finding("vehiculo_en_edificio", "error", c.x, c.y, zs[i],
                                   f"{scene.vehicles[i][6]} metido en un edificio ({overlap:.1f} m²)", s.osm_id, s.osm_type, overlap_m2=round(overlap, 2)))  # fmt: skip
    return out


def check_ground(scene: Scene) -> list[dict]:
    """(d) Árboles, mobiliario y vehículos lejos del suelo: flotando sobre lo que tienen debajo o enterrados."""
    if not scene.items or scene.terrain is None:
        return []
    arr = np.array([[x, y, z] for x, y, z, _ in scene.items], dtype=float)
    x, y, z = arr[:, 0], arr[:, 1], arr[:, 2]
    # Superficies bajo cada objeto: el terreno y lo que se puede pisar (calles, veredas, puentes, andenes, techos…)
    ground = np.asarray(scene.terrain(x, y), dtype=float)
    has = ~np.isnan(ground)
    pt, cz = np.flatnonzero(has), ground[has]
    if len(scene.surfaces):
        sp, sz = SurfaceSampler(scene.surfaces).pairs(x, y)
        pt, cz = np.concatenate([pt, sp]), np.concatenate([cz, sz])
    nearest = np.full(len(x), np.inf)
    np.minimum.at(nearest, pt, np.abs(z[pt] - cz))
    below = np.full(len(x), -np.inf)  # lo más alto que tiene debajo
    np.maximum.at(below, pt, np.where(cz <= z[pt] + 0.3, cz, -np.inf))
    above = np.full(len(x), np.inf)  # lo más bajo que tiene encima
    np.minimum.at(above, pt, np.where(cz > z[pt] + 0.3, cz, np.inf))
    best = np.where(nearest <= min(FLOAT_TOL, BURY_TOL), 0.0, np.where(np.isfinite(below), z - below, z - above))
    out = []
    for k in np.flatnonzero(np.isfinite(best)):
        kind = scene.items[k][3]
        gap = float(best[k])
        if gap > FLOAT_TOL:
            out.append(finding("objeto_flotando", "error" if gap > 3.0 else "aviso", x[k], y[k], z[k],
                               f"{kind} a {gap:.1f} m sobre el suelo", what=kind, gap_m=round(gap, 2)))  # fmt: skip
        elif gap < -BURY_TOL:
            out.append(finding("objeto_enterrado", "error" if gap < -3.0 else "aviso", x[k], y[k], z[k],
                               f"{kind} a {-gap:.1f} m bajo el suelo", what=kind, gap_m=round(gap, 2)))  # fmt: skip
    return out


def _road_line(row: dict) -> LineString | None:
    pts = [(p[0], -p[2]) for p in row.get("points") or []]
    return LineString(pts) if len(pts) >= 2 else None


def check_streets(scene: Scene) -> list[dict]:
    """(e) La planta baja de un edificio encima de una calzada o una vereda (no un paso bajo él, que OSM marca aparte)."""
    if not scene.roads or not scene.solids:
        return []
    low = []
    for s in scene.solids:
        c = s.geom.representative_point()
        if s.bottom - _z(scene, c.x, c.y) <= GROUND_FLOOR:
            low.append(s)
    if not low:
        return []
    tree = shapely.STRtree([s.geom for s in low])
    out = []
    for row in scene.roads:
        if row.get("bridge") or row.get("kind") != "road":
            continue
        line = _road_line(row)
        if line is None:
            continue
        half = float(row.get("width") or 0) / 2
        if half <= EDGE_SLACK:
            continue
        carriage = line.buffer(half - EDGE_SLACK, cap_style="flat")
        core = line.buffer(half * CORE_SHARE, cap_style="flat")  # la mitad central: ahí ya no es un ancho mal estimado
        side = max(float(row.get("sidewalk_left") or 0), float(row.get("sidewalk_right") or 0))
        walk = line.buffer(half + side, cap_style="flat").difference(line.buffer(half, cap_style="flat")) if side > 0.5 else None
        reach = line.buffer(half + side + 0.1, cap_style="flat")
        name = f" de {row['name']}" if row.get("name") else ""
        road_id = int(row["id"]) if row.get("id") else None
        for k in tree.query(reach, predicate="intersects"):
            s = low[int(k)]
            hit = carriage.intersection(s.geom)
            if hit.area >= ROAD_COVER:
                deep = core.intersection(s.geom).area if row.get("highway") not in MINOR_ROADS else 0.0
                c = hit.representative_point()
                text = "en medio de la calzada" if deep >= ROAD_COVER else "de la calzada (¿pasaje o calle más angosta que su ancho estimado?)"
                out.append(finding("calle_tapada", "error" if deep >= ROAD_COVER else "aviso", c.x, c.y, _z(scene, c.x, c.y),
                                   f"Un edificio tapa {hit.area:.0f} m² {text}{name}", s.osm_id, s.osm_type,
                                   road_osm_id=road_id, covered_m2=round(hit.area, 1)))  # fmt: skip
                continue  # si tapa la calzada, la vereda ya va incluida
            hit = walk.intersection(s.geom) if walk is not None else None
            if hit is not None and hit.area >= SIDEWALK_COVER:
                c = hit.representative_point()
                out.append(finding("vereda_tapada", "aviso", c.x, c.y, _z(scene, c.x, c.y), f"Un edificio tapa {hit.area:.0f} m² de la vereda{name}",
                                   s.osm_id, s.osm_type, road_osm_id=road_id, covered_m2=round(hit.area, 1)))  # fmt: skip
    return out


def _num(value) -> float | None:
    from .osm import parse_length

    try:
        return parse_length(str(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def tag_problems(tags: dict) -> list[tuple[str, str]]:
    """Problemas de las etiquetas de un objeto de OSM: [(severidad, mensaje)]."""
    from .water import STREAM_MAX_WIDTH, STREAM_MAX_WIDTHS

    out = []

    def unreadable(key: str) -> bool:
        if tags.get(key) not in (None, "") and _num(tags[key]) is None:
            out.append(("aviso", f"{key}={tags[key]} no es un número"))
            return True
        return False

    if tags.get("building") or tags.get("building:part"):
        height = None
        for key in ("height", "building:height"):
            if not unreadable(key) and _num(tags.get(key)) is not None:
                height = _num(tags[key])
                if height > MAX_BUILDING_HEIGHT:
                    out.append(("error", f"{key}={tags[key]}: más alto que cualquier edificio del mundo"))
                elif height < 1.0:
                    out.append(("aviso", f"{key}={tags[key]}: un edificio de menos de 1 m"))
                break
        levels = None if unreadable("building:levels") else _num(tags.get("building:levels"))
        if levels is not None and levels > MAX_LEVELS:
            out.append(("error", f"building:levels={tags['building:levels']}: más pisos que cualquier edificio"))
        low = None if unreadable("min_height") else _num(tags.get("min_height"))
        if low is not None and height is not None and low >= height:
            out.append(("error", f"min_height={tags['min_height']} no es menor que la altura ({height:g} m)"))
        if height is not None and levels and levels >= 1 and height <= MAX_BUILDING_HEIGHT and levels <= MAX_LEVELS:
            per = height / levels
            if not METRES_PER_LEVEL[0] <= per <= METRES_PER_LEVEL[1] and "roof:levels" not in tags:
                out.append(("aviso", f"altura {height:g} m y {levels:g} pisos: {per:.1f} m por piso"))
    if tags.get("highway"):
        width = None if unreadable("width") else _num(tags.get("width"))
        if width is not None and width > MAX_ROAD_WIDTH:
            out.append(("error", f"width={tags['width']}: una calle de más de {MAX_ROAD_WIDTH:g} m"))
        elif width is not None and width < 0.5:
            out.append(("aviso", f"width={tags['width']}: una vía de menos de 0,5 m"))
        lanes = None if unreadable("lanes") else _num(tags.get("lanes"))
        if lanes is not None and lanes > MAX_LANES:
            out.append(("error", f"lanes={tags['lanes']}: más pistas de las que puede tener una calle"))
        if width is not None and lanes and lanes >= 1 and width <= MAX_ROAD_WIDTH and width / lanes < MIN_LANE_WIDTH \
                and tags["highway"] not in ("footway", "path", "cycleway", "steps", "pedestrian"):  # fmt: skip
            out.append(("aviso", f"width={tags['width']} con {lanes:g} pistas: {width / lanes:.1f} m por pista"))
    if tags.get("waterway"):
        width = None if unreadable("width") else _num(tags.get("width"))
        top = STREAM_MAX_WIDTHS.get(tags["waterway"], STREAM_MAX_WIDTH)
        if width is not None and width > top:
            out.append(("error", f"width={tags['width']}: más ancho que cualquier {tags['waterway']} ({top:g} m como máximo)"))
    return out


def check_tags(scene: Scene) -> list[dict]:
    """(f) Anchos, alturas, pisos y pistas imposibles en las etiquetas de OSM."""
    out = []
    seen = set()
    for osm_id, osm_type, tags, x, y in scene.tagged:
        if (osm_type, osm_id) in seen:
            continue
        seen.add((osm_type, osm_id))
        for severity, message in tag_problems(tags):
            out.append(finding("etiqueta_imposible", severity, x, y, _z(scene, x, y), message, osm_id, osm_type))
    return out


CHECKS = (check_tracks, check_water, check_vehicles, check_ground, check_streets, check_tags)


def review(scene: Scene) -> dict:
    """La sección ``quality`` del .json: conteos y hallazgos (los más graves primero, hasta ``MAX_PER_TYPE`` de cada tipo)."""
    started = time.time()
    found: list[dict] = list(scene.known)
    failed = []
    for check in CHECKS:
        if scene.known and check is check_tags and not scene.tagged:
            continue
        try:
            found += check(scene)
        except Exception as exc:  # una regla que falla no debe tumbar la generación
            failed.append(f"{check.__name__}: {exc}")
    found.sort(key=lambda f: (SEVERITY_ORDER.get(f["severity"], 3), f["type"]))
    counts: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    kept: list[dict] = []
    for f in found:
        counts[f["type"]] = counts.get(f["type"], 0) + 1
        by_severity[f["severity"]] = by_severity.get(f["severity"], 0) + 1
        if counts[f["type"]] <= MAX_PER_TYPE:
            kept.append(f)
    section = {"version": VERSION, "counts": counts, "by_severity": by_severity, "findings": kept,
               "truncated": len(kept) < len(found), "seconds": round(time.time() - started, 2)}  # fmt: skip
    if failed:
        section["failed_checks"] = failed
    return section


def note(section: dict) -> str | None:
    """Resumen de una línea para las notas, o ``None`` si no hay nada."""
    counts = section.get("counts") or {}
    if not counts:
        return None
    parts = [f"{n} {NAMES.get(k, (k, k))[0 if n == 1 else 1]}" for k, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    sev = section.get("by_severity") or {}
    return (f"Revisión automática: {sev.get('error', 0)} errores y {sev.get('aviso', 0)} avisos ({', '.join(parts)}); "
            "quality.findings dice dónde y edit_url abre el editor de OSM")  # fmt: skip


# ------------------------------------------------------------------ armar la escena


def items_from_meta(meta: dict) -> tuple[list[tuple], list[tuple]]:
    """(objetos, vehículos) en coordenadas locales, desde las listas del .json."""
    from .traffic import SIZES

    items: list[tuple] = []
    vehicles: list[tuple] = []

    def local(p) -> tuple[float, float, float]:
        return float(p[0]), -float(p[2]), float(p[1])

    for row in meta.get("trees") or []:
        items.append((*local(row), f"árbol ({row[4]})" if len(row) > 4 else "árbol"))
    names = {"lamps": "farol", "traffic_lights": "semáforo", "benches": "banca", "bus_shelters": "paradero", "signs": "señal",
             "waste_baskets": "basurero", "bicycle_parkings": "bicicletero", "bollards": "bolardo", "drinking_waters": "bebedero",
             "post_boxs": "buzón", "hydrants": "grifo"}  # fmt: skip
    furniture = meta.get("furniture") or {}
    for key, rows in furniture.items():
        if key in ("parked_cars", "traffic") or not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, (list, tuple)) and len(row) >= 3:
                items.append((*local(row), names.get(key, key)))
    for row in furniture.get("parked_cars") or []:
        x, y, z = local(row)
        vehicles.append((x, y, z, float(row[3]) if len(row) > 3 else 0.0, *PARKED_SIZE, "auto estacionado"))
    for row in furniture.get("traffic") or []:
        x, y, z = local(row["position"])
        length, width = SIZES.get(row.get("kind"), PARKED_SIZE)
        label = {"bus": "bus", "truck": "camión"}.get(row.get("kind"), "auto")
        vehicles.append((x, y, z, float(row.get("yaw", 0.0)), length, width, f"{label} en tránsito"))
    items += [(x, y, z, name) for x, y, z, _, _, _, name in vehicles]
    return items, vehicles


def roads_tagged(meta: dict) -> list[tuple]:
    """Anchos y pistas de las calles del .json, para cuando no están las etiquetas de OSM."""
    out = []
    for row in meta.get("roads") or []:
        if not row.get("id") or not row.get("points"):
            continue
        p = row["points"][len(row["points"]) // 2]
        tags = {"highway": row.get("highway") or "road", "width": str(row.get("width") or "")}
        if row.get("lanes"):
            tags["lanes"] = str(row["lanes"])
        out.append((int(row["id"]), "way", tags, float(p[0]), -float(p[2])))
    return out


def rail_points(tris: np.ndarray, step: float = RAIL_STEP) -> np.ndarray:
    """Puntos cada ``step`` metros a lo largo de los triángulos de los rieles (los rectos son triángulos muy largos)."""
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    if not len(tris):
        return np.zeros((0, 3))
    out = [tris.reshape(-1, 3)]
    for a, b in ((0, 1), (1, 2), (2, 0)):
        p, q = tris[:, a], tris[:, b]
        n = np.ceil(np.linalg.norm(q[:, :2] - p[:, :2], axis=1) / step).astype(int)
        long = np.flatnonzero(n > 1)
        if len(long):
            reps = n[long]
            t = np.concatenate([np.arange(1, k) / k for k in reps])
            rows = np.repeat(long, reps - 1)
            out.append(p[rows] + (q[rows] - p[rows]) * t[:, None])
    pts = np.concatenate(out)
    # Sin repetidos: un punto cada 0,5 m alcanza
    _, keep = np.unique(np.round(pts / 0.5).astype(np.int64), axis=0, return_index=True)
    return pts[np.sort(keep)]


def solids_from_triangles(pos: np.ndarray, tri: np.ndarray, min_area: float = 2.0) -> list[Solid]:
    """Volúmenes de edificio desde la malla ya armada: piezas conexas, con la planta de lo que mira hacia arriba."""
    if not len(tri):
        return []
    key = np.round(pos / 0.02).astype(np.int64)
    _, weld = np.unique(key, axis=0, return_inverse=True)
    weld = weld.ravel()
    t = weld[tri]
    labels = np.arange(int(weld.max()) + 1)
    for _ in range(200):  # componentes conexas: mínimo por triángulo y saltos de puntero hasta que no cambie
        m = labels[t].min(axis=1)
        new = labels.copy()
        np.minimum.at(new, t.ravel(), np.repeat(m, 3))
        np.minimum.at(new, labels, new)
        while True:
            nxt = new[new]
            if np.array_equal(nxt, new):
                break
            new = nxt
        if np.array_equal(new, labels):
            break
        labels = new
    comp = labels[t[:, 0]]
    tris = pos[tri]
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    cross = np.cross(e1, e2)
    up = cross[:, 2] > 0.3 * np.maximum(np.linalg.norm(cross, axis=1), 1e-12)
    order = np.argsort(comp, kind="stable")
    bounds = np.flatnonzero(np.diff(comp[order])) + 1
    out = []
    for group in np.split(order, bounds):
        z = tris[group][:, :, 2]
        roof = group[up[group]]
        if len(roof):
            geom = shapely.union_all(_triangle_polys(tris[roof]).tolist())
        else:
            geom = shapely.MultiPoint(tris[group][:, :, :2].reshape(-1, 2)).convex_hull
        geom = shapely.make_valid(geom)
        for poly in getattr(geom, "geoms", [geom]):
            if poly.geom_type == "Polygon" and poly.area >= min_area:
                out.append(Solid(poly, float(z.min()), float(z.max())))
    return out


def scene_from_meshes(parts: Iterable[tuple[str, str, np.ndarray, np.ndarray]], meta: dict | None,
                      area=None, terrain=None, solids: list[Solid] | None = None) -> Scene:  # fmt: skip
    """Escena desde mallas sueltas (nombre de nodo, material, posiciones locales, triángulos) y el .json.

    Sirve igual para lo que arma ``scene.generate`` (sus ``Node``) y para un ``.glb`` ya escrito."""
    groups: dict[str, list[np.ndarray]] = {"terrain": [], "rail": [], "water": [], "surface": [], "building": []}
    building_parts: list[tuple[np.ndarray, np.ndarray]] = []
    for name, mat, pos, tri in parts:
        if not len(tri):
            continue
        tris = pos[tri]
        if mat == "RailSteel":
            groups["rail"].append(tris)
        elif name.startswith("Terrain"):
            groups["terrain"].append(tris)
        elif name == "Water" or name.startswith("Water_"):
            groups["water"].append(tris)
        elif name.startswith("Buildings"):
            groups["surface"].append(tris)
            building_parts.append((pos, tri))
        if name.startswith(WALKABLE) and not name.startswith("Buildings"):
            groups["surface"].append(tris)
    cat = {k: (np.concatenate(v) if v else np.zeros((0, 3, 3))) for k, v in groups.items()}
    if terrain is None and len(cat["terrain"]):
        terrain = SurfaceSampler(cat["terrain"]).highest
    if area is None:
        src = cat["terrain"] if len(cat["terrain"]) else None
        if src is not None:
            lo, hi = src[:, :, :2].reshape(-1, 2).min(0), src[:, :, :2].reshape(-1, 2).max(0)
            area = shapely.box(lo[0], lo[1], hi[0], hi[1])
    if solids is None:
        solids = []
        if building_parts:
            starts = np.cumsum([0] + [len(p) for p, _ in building_parts[:-1]])
            pos = np.concatenate([p for p, _ in building_parts])
            tri = np.concatenate([t + k for (_, t), k in zip(building_parts, starts)])
            solids = solids_from_triangles(pos, tri)
    water = []
    if len(cat["water"]):
        wet = shapely.union_all(_triangle_polys(cat["water"]).tolist())
        water.append({"geom": wet, "kind": "area"})
    meta = meta or {}
    items, vehicles = items_from_meta(meta)
    scene = Scene(area=area, terrain=terrain, solids=solids, rails=rail_points(cat["rail"]), water=water, roads=list(meta.get("roads") or []),
                  vehicles=vehicles, items=items, surfaces=cat["surface"])  # fmt: skip
    return scene


def wanted(name: str, material: str, terrain: bool = True) -> bool:
    """¿Sirve esta malla para la revisión? (las demás ni se leen)"""
    return (material == "RailSteel" or name == "Water" or name.startswith(("Water_", *WALKABLE))
            or (terrain and name.startswith("Terrain")))  # fmt: skip


def node_parts(nodes, materials, terrain: bool = True) -> Iterable[tuple[str, str, np.ndarray, np.ndarray]]:
    """Mallas de los ``Node`` de ``scene.generate`` (sin las copias: esas van en el .json)."""
    stack = list(nodes)
    while stack:
        node = stack.pop()
        stack.extend(node.children)
        if node.instances is not None:
            continue
        for mesh, mat in node.primitives:
            if mesh.empty:
                continue
            name = materials[mat].name if isinstance(mat, int) and 0 <= mat < len(materials) else ""
            if not wanted(node.name, name, terrain):
                continue
            pos, _, _, _, idx = mesh.arrays()
            pos = np.asarray(pos, dtype=np.float64)
            if node.placement is not None:
                px, py, pz, yaw = node.placement
                c, s = math.cos(yaw), math.sin(yaw)
                pos = np.column_stack([pos[:, 0] * c - pos[:, 1] * s + px, pos[:, 0] * s + pos[:, 1] * c + py, pos[:, 2] + pz])
            yield node.name, name, pos, np.asarray(idx, dtype=np.int64).reshape(-1, 3)


def from_generation(meta: dict, records: list[dict], features: list, hf, area, nodes, materials, sea=None) -> dict:
    """La sección ``quality`` de una escena recién armada por ``scene.generate``, con los ``osm_id`` de cada cosa."""
    from .layers import parse_length

    solids = []
    for rec in records:
        if rec.get("skip") or "top" not in rec:
            continue
        poly, feat = rec["poly"], rec["feat"]
        ring = np.asarray(poly.exterior.coords)
        low = float(np.min(hf.sample(ring[:, 0], ring[:, 1])))
        ref = float(rec.get("ref", low))
        bottom = ref + rec["min_height"] if rec.get("min_height", 0) > 0 else low - 0.5
        solids.append(Solid(poly, bottom, float(rec["top"]) + float(rec.get("rise") or 0.0), feat.osm_id, osm_type_of(feat.tags, poly)))
    scene = scene_from_meshes(node_parts(nodes, materials, terrain=False), meta, area=area, terrain=hf.sample, solids=solids)
    water = []
    if sea is not None and not sea.is_empty:
        water.append({"geom": sea, "kind": "sea"})
    for f in features:
        if f.kind == "water" and f.geom.geom_type in ("Polygon", "MultiPolygon"):
            water.append({"geom": f.geom, "kind": "area", "osm_id": f.osm_id, "osm_type": osm_type_of(f.tags, f.geom)})
        elif f.kind == "waterway" and f.tags.get("tunnel") not in ("yes", "culvert") and f.geom.geom_type == "LineString":
            # El mismo ancho con que se dibuja el cauce (ver «agua» en scene.generate)
            default = 14.0 if f.tags.get("waterway") == "river" else 6.0 if f.tags.get("waterway") == "canal" else 2.5
            width = parse_length(f.tags.get("width")) or default
            water.append({"geom": f.geom.buffer(width / 2, cap_style="flat"), "kind": "stream", "osm_id": f.osm_id,
                          "osm_type": "way", "width": f.tags.get("width") or default})  # fmt: skip
    if water:
        scene.water = water
    if area is not None:
        shapely.prepare(area)
    for f in features:
        if not f.tags or not f.osm_id or not (f.tags.get("building") or f.tags.get("building:part") or f.tags.get("highway") or f.tags.get("waterway")):
            continue
        if area is not None and not area.intersects(f.geom):
            continue
        c = f.geom.interpolate(0.5, normalized=True) if f.geom.geom_type == "LineString" else f.geom.representative_point()
        scene.tagged.append((f.osm_id, osm_type_of(f.tags, f.geom), f.tags, c.x, c.y))
    return review(scene)


# ------------------------------------------------------------------ leer un .glb


_COMPONENTS = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def glb_parts(path: str | Path) -> Iterable[tuple[str, str, np.ndarray, np.ndarray]]:
    """Mallas de un .glb: (nombre del nodo, material, posiciones locales con z arriba, triángulos). Sin copias instanciadas."""
    from .gltf import _node_matrix

    data = Path(path).read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"{path} no es un archivo .glb")
    size = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20 : 20 + size])
    binary = memoryview(data)[20 + size + 8 :]
    names = [m.get("name", "") for m in doc.get("materials", [])]

    def accessor(index: int) -> np.ndarray:
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        dtype, width = np.dtype(_COMPONENTS[acc["componentType"]]), _WIDTHS[acc["type"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = view.get("byteStride") or dtype.itemsize * width
        rows = np.lib.stride_tricks.as_strided(
            np.frombuffer(binary, dtype=np.uint8, count=stride * (acc["count"] - 1) + dtype.itemsize * width, offset=start),
            shape=(acc["count"], dtype.itemsize * width), strides=(stride, 1))  # fmt: skip
        return np.ascontiguousarray(rows).view(dtype).reshape(acc["count"], width)

    out = []

    def visit(index: int, parent: np.ndarray, name: str) -> None:
        node = doc["nodes"][index]
        world = parent @ _node_matrix(node)
        own = node.get("name") or name
        if "mesh" in node and "EXT_mesh_gpu_instancing" not in (node.get("extensions") or {}):
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                mat = prim.get("material")
                mat_name = names[mat] if mat is not None and mat < len(names) else ""
                if prim.get("mode", 4) != 4 or "POSITION" not in prim["attributes"] or not wanted(own, mat_name):
                    continue
                pos = accessor(prim["attributes"]["POSITION"]).astype(np.float64) @ world[:3, :3].T + world[:3, 3]
                idx = accessor(prim["indices"]).astype(np.int64).ravel() if "indices" in prim else np.arange(len(pos))
                local = np.stack([pos[:, 0], -pos[:, 2], pos[:, 1]], axis=1)  # glTF (Y arriba) -> local (z arriba)
                out.append((own, mat_name, local, idx[: len(idx) // 3 * 3].reshape(-1, 3)))
        for child in node.get("children", []):
            visit(child, world, own)

    scene = doc["scenes"][doc.get("scene", 0)]
    for root in scene.get("nodes", []):
        visit(root, np.eye(4), "")
    return out


def check_glb(path: str | Path) -> dict:
    """Revisa un .glb ya generado (y su .json, si está al lado). Devuelve la sección ``quality``."""
    path = Path(path)
    meta_path = path.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    scene = scene_from_meshes(glb_parts(path), meta)
    if isinstance(meta.get("size_m"), (int, float)) and "corridor" not in meta and "tiles" not in meta:
        half = float(meta["size_m"]) / 2
        scene.area = shapely.box(-half, -half, half, half)
    # Las etiquetas de OSM no van en el .glb: se toman las de la revisión anterior, o los anchos de las calles del .json
    previous = (meta.get("quality") or {}).get("findings") or []
    scene.known = [f for f in previous if f.get("type") == "etiqueta_imposible"]
    if not scene.known:
        scene.tagged = roads_tagged(meta)
    return review(scene)


def outputs(target: str | Path) -> list[Path]:
    """Los .glb que revisar: el archivo dado, o los de la carpeta (un corredor, un mapa por partes)."""
    target = Path(target)
    if target.is_file():
        return [target]
    if not target.is_dir():
        raise ValueError(f"No existe {target}")
    found = sorted(p for p in target.rglob("*.glb")
                   if not p.name.endswith("_lod.glb") and not any(part.startswith("_") for part in p.relative_to(target).parts[:-1]))  # fmt: skip
    if not found:
        raise ValueError(f"No hay archivos .glb en {target}")
    return found


def check_output(target: str | Path, write: bool = False, progress: Callable[[str], None] | None = None) -> dict:
    """``mapgen check``: revisa uno o varios .glb; con ``write`` guarda la sección ``quality`` en cada .json."""
    rows = []
    totals: dict[str, int] = {}
    for glb in outputs(target):
        if progress:
            progress(f"Revisando {glb}")
        section = check_glb(glb)
        for k, n in section["counts"].items():
            totals[k] = totals.get(k, 0) + n
        meta_path = glb.with_suffix(".json")
        if write and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["quality"] = section
            meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        rows.append({"glb": str(glb), **section})
    return {"files": len(rows), "counts": totals, "results": rows}
