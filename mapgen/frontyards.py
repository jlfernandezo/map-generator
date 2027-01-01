"""Antejardines, cierres frontales y muros medianeros en barrios de casas bajas.

En un barrio de casas (``building=house|detached|semidetached_house|terrace|bungalow``, o vivienda de uno o dos pisos)
la franja entre la vereda y la fachada es un antejardín: pasto con arbustos, maicillo o baldosas, con la entrada del
auto pavimentada. En el límite con la vereda va el cierre (reja de barrotes, muro bajo con reja, muro macizo, cerco de
madera o seto, o nada en los barrios de jardín abierto), con su portón peatonal y, donde hay acceso de autos
(``highway=service``, un garaje en el lote o, sin datos, a la suerte), su portón vehicular. Entre lotes vecinos van
los muros medianeros.

El lote sale de una parcela de OSM si la hay (``landuse=residential``, ``place=plot`` o un jardín privado que
contiene una sola casa); si no, de un diagrama de Voronoi de las plantas: el límite con el vecino es la bisectriz
entre las dos casas, cortado a la profundidad del lote. Los cierres que OSM ya dibuja (``barrier=*``) mandan: no se
agrega otro encima ni al lado.

El estilo se elige por región y clima, con una semilla por casa (``osm_id``): el mismo mapa sale siempre igual.
Todo se junta en pocas mallas por tesela que comparten los materiales de los cierres de OSM.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, MultiPoint, Point, Polygon, box
from shapely.ops import nearest_points, substring, unary_union

from . import casas
from .gltf import MeshBuilder
from .layers import drape, polygons_of, robust_union
from .osm import Feature, parse_length
from .streets import apply_context, classify_way

HOUSES = {"house", "detached", "semidetached_house", "terrace", "bungalow", "villa", "cabin", "farm", "residential", "chalet"}
ANY = {"yes", "residential"}  # sin tipo claro: casa solo si es baja, chica y sin comercio
ACCESSORY = {"garage", "garages", "carport", "shed", "hut", "roof", "kiosk", "greenhouse"}  # dentro del lote, no son vecinos
FRONTAGE = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street", "road", "busway",
            "primary_link", "secondary_link", "tertiary_link", "pedestrian", "footway"}  # fmt: skip

MIN_SETBACK = 1.2  # menos que esto: la casa está en la línea de la vereda, sin antejardín
MAX_SETBACK = 18.0
MAX_DEPTH = 45.0
BLOCK = 300.0  # el Voronoi se calcula por bloques de este lado (con margen), para que escale
PAD = 60.0

# Cierres frontales: alto total, alto del zócalo de muro (0 si no hay), espesor del muro, malla de la parte alta.
STYLES = {
    "bars": (1.8, 0.2, 0.18, "Fences"),
    "wall_bars": (1.9, 0.75, 0.2, "Fences"),
    "wall": (2.0, 2.0, 0.2, None),
    "low_wall": (0.8, 0.8, 0.2, None),
    "wood": (1.15, 0.0, 0.0, "Fences"),
    "hedge": (1.25, 0.0, 0.6, "Hedges"),
    "none": (0.0, 0.0, 0.0, None),
}
SIDE_STYLES = {"wall": (2.0, 0.18), "wood": (1.8, 0.0), "hedge": (1.6, 0.6), "low_wall": (1.0, 0.18)}

# Por región: cierre frontal, medianero, probabilidad de entrada de autos sin datos.
REGIONS = {
    "latin_america": ({"bars": 0.34, "wall_bars": 0.34, "wall": 0.2, "hedge": 0.06, "wood": 0.06}, {"wall": 0.85, "wood": 0.08, "hedge": 0.07}, 0.6),
    "north_america": ({"none": 0.68, "hedge": 0.1, "wood": 0.14, "low_wall": 0.08}, {"wood": 0.7, "hedge": 0.2, "wall": 0.1}, 0.7),
    "europe": ({"hedge": 0.3, "low_wall": 0.24, "wall_bars": 0.2, "wood": 0.14, "bars": 0.12}, {"hedge": 0.4, "wood": 0.3, "wall": 0.3}, 0.4),
    "africa_west_asia": ({"wall": 0.5, "wall_bars": 0.35, "bars": 0.15}, {"wall": 1.0}, 0.45),
    "east_asia": ({"low_wall": 0.35, "wall": 0.25, "hedge": 0.2, "wall_bars": 0.2}, {"wall": 0.7, "hedge": 0.3}, 0.4),
    "south_east_asia": ({"wall_bars": 0.45, "bars": 0.3, "wall": 0.25}, {"wall": 0.9, "hedge": 0.1}, 0.5),
    "oceania": ({"none": 0.3, "low_wall": 0.3, "wood": 0.2, "hedge": 0.2}, {"wood": 0.8, "wall": 0.2}, 0.6),
}
DRY = {"arid_hot", "arid_cold", "tropical_dry", "polar", "alpine"}
GRASS_SHARE = {"tropical_wet": 0.8, "subtropical": 0.75, "temperate": 0.85, "boreal": 0.8, "subpolar": 0.6, "mediterranean": 0.6,
               "tropical_dry": 0.45, "arid_hot": 0.2, "arid_cold": 0.3, "alpine": 0.5, "polar": 0.3}  # fmt: skip

WALL_TONES = [(0.93, 0.92, 0.88), (0.95, 0.89, 0.76), (0.88, 0.76, 0.58), (0.80, 0.55, 0.42), (0.72, 0.72, 0.70), (0.90, 0.84, 0.80)]
METAL_TONES = [(0.16, 0.16, 0.17), (0.12, 0.13, 0.12), (0.18, 0.26, 0.20), (0.85, 0.85, 0.83), (0.30, 0.22, 0.18)]
WOOD_TONES = [(0.55, 0.40, 0.26), (0.66, 0.52, 0.36), (0.93, 0.92, 0.88), (0.45, 0.33, 0.24)]
HEDGE_TONE = (0.55, 0.80, 0.45)


def region_of(lat: float, lon: float) -> str:
    """Gran región cultural, gruesa, solo para decidir cómo se cierra un lote."""
    if -170.0 <= lon <= -30.0:
        return "north_america" if lat >= 30.5 else "latin_america"
    if -25.0 <= lon <= 45.0 and lat >= 35.0:
        return "europe"
    if 110.0 <= lon <= 180.0 and lat <= -10.0:
        return "oceania"
    if 90.0 <= lon <= 150.0:
        return "east_asia" if lat > 20.0 else "south_east_asia"
    if lon > 45.0 and lat >= 50.0:
        return "europe"  # Rusia y vecinos: cercos de madera y muros bajos, como Europa del este
    return "africa_west_asia"


def weights(lat: float, lon: float, climate: str | None) -> tuple[dict, dict, float]:
    """Pesos del cierre frontal y del medianero, y la probabilidad de entrada de autos, según región y clima."""
    front, side, car = REGIONS[region_of(lat, lon)]
    front, side = dict(front), dict(side)
    if climate in DRY:  # sin riego un seto no prende: se cambia por muro
        for table, into in ((front, "wall"), (side, "wall")):
            moved = table.pop("hedge", 0.0) * 0.7
            if moved:
                table["hedge"] = moved / 0.7 * 0.3
                table[into] = table.get(into, 0.0) + moved
    return front, side, car


def _rng(osm_id: int, salt: int, seed: int = 0) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(f"{osm_id}:{salt}:{seed}".encode()))


def _pick(table: dict, value: float) -> str:
    total = sum(table.values())
    run = 0.0
    for key, weight in table.items():
        run += weight / total
        if value <= run:
            return key
    return next(reversed(table))


def is_house(tags: dict, height: float, area: float) -> bool:
    """¿Es una casa baja con lote propio?"""
    kind = tags.get("building", "")
    if any(tags.get(k) for k in ("shop", "amenity", "office", "craft", "tourism")) or kind in ACCESSORY:
        return False
    levels = parse_length(tags.get("building:levels"))
    if levels is not None and levels > 2:
        return False
    if height > 9.0 or area < 30.0:
        return False
    if kind in HOUSES - ANY:
        return area <= 900.0
    if kind in ANY:
        return area <= 350.0 and height <= 7.5
    return False


@dataclass
class Lot:
    osm_id: int
    house: Polygon
    cell: object  # la parcela entera (Voronoi o de OSM), sin la calle
    lot: object  # la parcela cortada a la profundidad del lote
    yard: object  # antejardín
    setback: float
    style: str = "none"
    side: str = "wall"
    ground: str = "grass"  # grass | gravel | paving
    tone: tuple = (1.0, 1.0, 1.0)  # color del muro o cerco
    metal: tuple = (0.2, 0.2, 0.2)  # color de la reja
    front: list = field(default_factory=list)  # tramos del cierre, ya sin portones
    gates: list = field(default_factory=list)  # (tramo LineString, "car" | "walk")
    paving: object = None  # entrada del auto y camino peatonal
    shrubs: list = field(default_factory=list)  # (x, y, radio, alto)


def _frontage(features: list[Feature], rules: dict, urban: bool):
    """Superficie de las calles a las que dan los lotes (calzada y veredas) y las líneas de acceso de autos."""
    shapes, drives = [], []
    for f in features:
        if f.kind != "road" or f.geom.geom_type != "LineString":
            continue
        tags = f.tags
        highway = tags.get("highway", "")
        if highway == "service" and tags.get("service") in (None, "driveway", "parking_aisle", "alley"):
            drives.append(f.geom)
            continue
        if highway not in FRONTAGE or tags.get("footway") in ("sidewalk", "crossing") or tags.get("tunnel") in ("yes", "building_passage"):
            continue
        way = classify_way(f, rules)
        if way is None or way.line is None:
            continue
        if way.kind == "path":
            shapes.append(way.line.buffer(way.width / 2, cap_style="flat", quad_segs=2))
            continue
        apply_context(way, urban)
        for sign, walk, track in ((1.0, way.sidewalk_left, way.track_left), (-1.0, way.sidewalk_right, way.track_right)):
            reach = way.edge(sign) + walk + track
            if reach > 0.2:
                shapes.append(way.line.buffer(sign * reach, single_sided=True))
        for end in (way.line.coords[0], way.line.coords[-1]):
            shapes.append(Point(end).buffer(way.width / 2 + max(way.sidewalk_left, way.sidewalk_right), quad_segs=3))
    surface = shapely.make_valid(unary_union(shapes)) if shapes else Polygon()
    return surface, drives


def _seeds(polys: list) -> tuple[np.ndarray, np.ndarray]:
    """Puntos del contorno de cada planta, con el índice de su dueño (sin repetir puntos)."""
    pts, owner = [], []
    for i, poly in enumerate(polys):
        ring = poly.exterior
        step = max(2.0, ring.length / 40.0)
        xy = np.asarray(ring.segmentize(step).coords)[:-1]
        pts.append(xy)
        owner.append(np.full(len(xy), i))
    if not pts:
        return np.zeros((0, 2)), np.zeros(0, int)
    xy, own = np.concatenate(pts), np.concatenate(owner)
    _, first = np.unique(np.round(xy, 2), axis=0, return_index=True)
    first.sort()
    return xy[first], own[first]


def voronoi_cells(polys: list, wanted: list[int], extent) -> dict[int, object]:
    """Celda de Voronoi de cada planta de ``wanted`` (la zona más cerca de esa planta que de cualquier otra)."""
    xy, owner = _seeds(polys)
    if len(xy) < 3:
        return {i: extent for i in wanted}
    # Un temblor de milímetros rompe los empates exactos (puntos en un mismo círculo) que dejan celdas mal cosidas.
    xy = xy + np.random.default_rng(len(xy)).uniform(-0.003, 0.003, xy.shape)
    cells = shapely.voronoi_polygons(MultiPoint(xy), extend_to=extent, ordered=True)
    parts = list(cells.geoms)
    out = {}
    for i in wanted:
        idx = np.nonzero(owner == i)[0]
        if len(idx):
            mine = [parts[k] for k in idx]
            try:  # las celdas de Voronoi no se traslapan: se unen como cobertura, que es exacta y rápida
                cell = shapely.coverage_union_all(mine)
            except shapely.errors.GEOSException:
                cell = robust_union([shapely.set_precision(g, 0.001) for g in mine])
            out[i] = shapely.make_valid(cell).intersection(extent)
    return out


def _component(geom, house: Polygon):
    """La parte de ``geom`` que toca la casa (una celda puede asomarse al otro lado de la calle)."""
    near = house.buffer(1.0)
    keep = [p for p in polygons_of(geom) if p.intersects(near)]
    return unary_union(keep) if keep else Polygon()


def _parcels(features: list[Feature]) -> list:
    out = []
    for f in features:
        tags = f.tags
        if f.geom.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        private_garden = tags.get("leisure") == "garden" and (tags.get("garden:type") == "residential" or tags.get("access") == "private")
        parcel = tags.get("landuse") == "residential" or tags.get("place") == "plot" or tags.get("boundary") == "lot" or private_garden
        if parcel and 40.0 <= f.geom.area <= 2500.0:
            out.append(f.geom)
    return out


def _lines(geom) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom] if geom.length > 0.05 else []
    if geom.geom_type == "LinearRing":
        return [LineString(geom.coords)]
    return [line for part in getattr(geom, "geoms", []) for line in _lines(part)]


def _merged(geom) -> list[LineString]:
    lines = _lines(geom)
    if len(lines) > 1:
        lines = _lines(shapely.line_merge(shapely.MultiLineString(lines)))
    return lines


def _cut(pieces: list[LineString], at: LineString, gap: float) -> list[LineString]:
    """Quita a los tramos el hueco de un portón (más ``gap`` a cada lado)."""
    hole = at.buffer(gap, cap_style="flat") if gap > 0 else at.buffer(0.02, cap_style="flat")
    out = []
    for piece in pieces:
        out += [p for p in _lines(piece.difference(hole)) if p.length > 0.3]
    return out


def _gate_on(pieces: list[LineString], point: Point, width: float):
    """Tramo del cierre donde va un portón de ``width`` centrado lo más cerca posible de ``point``."""
    usable = [p for p in pieces if p.length >= width + 0.4]
    if not usable:
        return None
    piece = min(usable, key=lambda p: p.distance(point))
    at = min(max(piece.project(point), width / 2 + 0.2), piece.length - width / 2 - 0.2)
    return substring(piece, at - width / 2, at + width / 2)


def _inward(line: LineString, surface) -> tuple[Point, np.ndarray]:
    """Centro del tramo y la dirección que se aleja de la calle."""
    mid = line.interpolate(0.5, normalized=True)
    (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
    t = np.array([x1 - x0, y1 - y0])
    t /= max(np.linalg.norm(t), 1e-9)
    n = np.array([-t[1], t[0]])
    if surface.contains(Point(mid.x + n[0] * 0.8, mid.y + n[1] * 0.8)):
        n = -n
    return mid, n


def plan(records: list[dict], features: list[Feature], rules: dict, area, *, lat: float, lon: float, climate: str | None = None,
         urban: bool = True, seed: int = 0, keep_out=None, separate_walks=None) -> tuple[list[Lot], list[tuple[LineString, str, tuple]]]:  # fmt: skip
    """Lotes con su antejardín, cierre y portones, y los medianeros (línea, estilo, color).

    ``records`` son los edificios de la escena (``poly``, ``feat``, ``height`` y ``skip`` para los de contexto);
    ``area`` es donde se dibuja; ``keep_out`` lo que ningún cierre puede pisar (calzadas, agua, zanjas)."""
    front_w, side_w, car_p = weights(lat, lon, climate)
    grass_p = GRASS_SHARE.get(climate or "", 0.65)
    polys, houses = [], []
    for rec in records:
        tags, poly = rec["feat"].tags, rec["poly"]
        if tags.get("building") in ACCESSORY or poly.area < 12.0:
            continue
        polys.append(poly)
        if not rec.get("skip") and is_house(tags, float(rec.get("height", 6.0)), poly.area) and area.contains(poly.centroid):
            houses.append((len(polys) - 1, rec["feat"].osm_id, tags))
    if not houses:
        return [], []
    surface, drives = _frontage(features, rules, urban)
    if separate_walks is not None:
        surface = surface.union(separate_walks)
    if surface.is_empty:
        return [], []
    every = unary_union(polys)
    accessory = [rec["poly"] for rec in records if rec["feat"].tags.get("building") in ("garage", "garages", "carport")]
    osm_lines = []
    for f in features:
        if f.tags.get("barrier") and f.geom.geom_type != "Point":
            osm_lines += _lines(f.geom.boundary if f.geom.geom_type in ("Polygon", "MultiPolygon") else f.geom)
    osm_barriers = unary_union(osm_lines).buffer(1.2) if osm_lines else None
    parcels = _parcels(features)
    parcel_tree = shapely.STRtree(parcels) if parcels else None
    blocked = every.buffer(0.25)
    if keep_out is not None and not keep_out.is_empty:
        blocked = blocked.union(keep_out)

    # Celdas por bloques: Voronoi de las plantas del bloque y su margen.
    centres = np.array([[polys[h[0]].centroid.x, polys[h[0]].centroid.y] for h in houses])
    keys = np.floor(centres / BLOCK).astype(int)
    cells: dict[int, object] = {}
    poly_tree = shapely.STRtree(polys)
    for key in {tuple(k) for k in keys}:
        mine = [houses[n][0] for n in np.nonzero((keys == key).all(axis=1))[0]]
        bx, by = key[0] * BLOCK, key[1] * BLOCK
        extent = box(bx - PAD, by - PAD, bx + BLOCK + PAD, by + BLOCK + PAD)
        near = sorted(int(i) for i in poly_tree.query(extent))
        local = {g: n for n, g in enumerate(near)}
        found = voronoi_cells([polys[g] for g in near], [local[g] for g in mine], extent)
        cells.update({near[n]: c for n, c in found.items()})

    gate_target = casas.gate_target(features)
    lots: list[Lot] = []
    for index, osm_id, tags in houses:
        house = polys[index]
        cell = cells.get(index)
        if cell is None or cell.is_empty:
            continue
        if parcel_tree is not None:
            for k in parcel_tree.query(house.centroid, predicate="within"):
                parcel = parcels[int(k)]
                others = sum(1 for h in houses if h[0] != index and parcel.contains(polys[h[0]].centroid))
                if not others and parcel.area >= house.area * 1.2:
                    cell = parcel
                    break
        x0, y0, x1, y1 = house.bounds
        reach = MAX_DEPTH + 5.0
        frame = box(x0 - reach, y0 - reach, x1 + reach, y1 + reach)
        near_surface = surface.intersection(frame)  # todo lo que sigue, solo en el entorno de la casa
        if near_surface.is_empty:
            continue
        setback = house.distance(near_surface)
        if setback < (MIN_SETBACK if tags.get("building") not in ANY else 2.0) or setback > MAX_SETBACK:
            continue
        near_blocked = blocked.intersection(frame)
        near_osm = osm_barriers.intersection(frame) if osm_barriers is not None else None
        edge_ring = near_surface.buffer(0.2, quad_segs=3).boundary
        # Sin vecinos a un lado (la última casa de la cuadra) el lote no sigue de largo: a lo más unos metros.
        cell = cell.intersection(house.buffer(max(8.0, setback + 3.0), join_style="mitre"))
        cell = _component(shapely.make_valid(cell).difference(near_surface), house)
        if cell.is_empty:
            continue
        street = near_surface.intersection(house.buffer(setback + 3.0, quad_segs=3))  # la calle a la que da la casa
        back = float(np.max(shapely.distance(street, shapely.points(np.asarray(house.exterior.coords)))))
        rng = _rng(osm_id, 1, seed)
        depth = min(MAX_DEPTH, back + rng.uniform(6.0, 12.0))
        lot = _component(cell.intersection(street.buffer(depth, quad_segs=3)), house)
        yard = lot.intersection(street.buffer(setback + 1.0, quad_segs=3)).difference(near_blocked)
        yard = _component(yard, house) if not yard.is_empty else yard
        if yard.is_empty or yard.area < 4.0:
            continue
        style = _pick(front_w, rng.random())
        item = Lot(osm_id, house, cell, lot, yard, setback, style=style, side=_pick(side_w, rng.random()))
        item.tone = WALL_TONES[int(rng.integers(len(WALL_TONES)))]
        item.metal = METAL_TONES[int(rng.integers(len(METAL_TONES)))]
        if style == "wood":
            item.tone = WOOD_TONES[int(rng.integers(len(WOOD_TONES)))]
        grass = rng.random() < grass_p
        item.ground = "grass" if grass else ("gravel" if rng.random() < 0.45 else "paving")

        # Cierre frontal: el borde de la vereda dentro del lote, sin pasar por casas ni por cierres que OSM ya tiene.
        edge = lot.intersection(edge_ring)
        front = [p.simplify(0.1) for p in _merged(edge.difference(near_blocked)) if p.length > 0.8]
        covered = 0.0
        if near_osm is not None and not near_osm.is_empty and front:
            total = sum(p.length for p in front)
            covered = sum(p.intersection(near_osm).length for p in front) / max(total, 1e-6)
            front = [q for p in front for q in _lines(p.difference(near_osm)) if q.length > 0.8]
        if covered > 0.5:
            front, item.style = [], "osm"  # OSM ya cierra este frente: se respeta tal cual
        # Portones: primero los accesos de autos que OSM conoce, luego un garaje del lote, después a la suerte.
        walkways, gates = [], []
        if item.style not in ("none", "osm") and front:
            car_at = None
            for line in drives:
                hit = line.intersection(lot.buffer(0.5))
                if not hit.is_empty:
                    cross = line.intersection(edge_ring)
                    points = [g for g in getattr(cross, "geoms", [cross]) if g.geom_type == "Point" and lot.buffer(0.5).contains(g)]
                    if points:
                        car_at = points[0]
                        break
            if car_at is None:
                for garage in accessory:
                    if garage.intersects(lot):
                        car_at = nearest_points(unary_union(front), garage.centroid)[0]
                        break
            longest = max(front, key=lambda p: p.length)
            if car_at is None and longest.length >= 8.0 and rng.random() < car_p:
                car_at = longest.interpolate(1.9 if rng.random() < 0.5 else longest.length - 1.9)
            if car_at is not None:
                span = _gate_on(front, car_at, 3.0)
                if span is not None:
                    gates.append((span, "car"))
                    front = _cut(front, span, 0.0)
            span = _gate_on(front, gate_target(house, front), 1.0)
            if span is not None:
                gates.append((span, "walk"))
                front = _cut(front, span, 0.0)
        for span, kind in gates:
            mid, n = _inward(span, near_surface)
            reach = setback + 1.5
            path = LineString([(mid.x - n[0] * 0.3, mid.y - n[1] * 0.3), (mid.x + n[0] * reach, mid.y + n[1] * reach)])
            walkways.append(path.buffer(1.35 if kind == "car" else 0.55, cap_style="flat"))
        item.front, item.gates = front, gates
        if walkways:
            paving = unary_union(walkways).intersection(yard)
            item.paving = paving if not paving.is_empty else None
        if item.ground == "grass":
            free = yard.buffer(-0.7)
            if item.paving is not None:
                free = free.difference(item.paving.buffer(0.6))
            count = int(np.clip(yard.area / 14.0, 1, 5))
            x0, y0, x1, y1 = free.bounds if not free.is_empty else (0, 0, 0, 0)
            for _ in range(count * 6):
                if free.is_empty or len(item.shrubs) >= count:
                    break
                x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
                if free.contains(Point(x, y)):
                    item.shrubs.append((x, y, float(rng.uniform(0.35, 0.8)), float(rng.uniform(0.5, 1.4))))
        lots.append(item)

    # Medianeros: el borde común de las celdas de dos casas vecinas, dentro de sus lotes.
    walls: list[tuple[LineString, str, tuple]] = []
    if len(lots) > 1:
        tree = shapely.STRtree([lot.cell for lot in lots])
        for a, b in zip(*tree.query([lot.cell for lot in lots], predicate="intersects")):
            if a >= b:
                continue
            la, lb = lots[int(a)], lots[int(b)]
            shared = lb.cell.boundary.intersection(la.cell.buffer(0.05))
            shared = shared.intersection(la.lot.union(lb.lot).buffer(0.05))
            if shared.is_empty:
                continue
            frame = box(*shared.buffer(1.0).bounds)
            shared = shared.difference(surface.intersection(frame).buffer(0.2, quad_segs=3)).difference(blocked.intersection(frame))
            if osm_barriers is not None:
                shared = shared.difference(osm_barriers.intersection(frame))
            open_front = [lot for lot in (la, lb) if lot.style == "none"]
            for lot in open_front:  # jardín abierto: el medianero empieza en la línea de la fachada
                shared = shared.difference(lot.yard.buffer(0.3))
            owner = la if la.osm_id < lb.osm_id else lb
            tone = owner.tone if owner.style in ("wall", "low_wall", "wall_bars") else WALL_TONES[(owner.osm_id >> 3) % len(WALL_TONES)]
            for line in _merged(shared):
                if line.length > 1.0:
                    walls.append((line.simplify(0.25), owner.side, tone))
    return lots, walls


# ---------------------------------------------------------------- mallas


def _strip(mesh: MeshBuilder, xy: np.ndarray, z0: np.ndarray, z1: np.ndarray, colour, u_scale: float = 2.0, v_full: bool = False) -> None:
    """Lámina vertical a lo largo de ``xy`` entre ``z0`` y ``z1`` (por punto). Normal hacia la derecha, según el orden de los vértices."""
    n = len(xy) - 1
    if n < 1:
        return
    a, b = np.column_stack([xy, z0]), np.column_stack([xy, z1])
    quads = np.stack([a[:-1], a[1:], b[1:], b[:-1]], axis=1).reshape(-1, 3)
    seg = np.diff(xy, axis=0)
    seg /= np.maximum(np.linalg.norm(seg, axis=1, keepdims=True), 1e-9)
    normal = np.column_stack([seg[:, 1], -seg[:, 0], np.zeros(n)])
    run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]) / u_scale
    h = (z1 - z0) if not v_full else np.full(len(xy), 1.0)
    v0, v1 = np.zeros(n), (h[:-1] + h[1:]) / 2 / (1.0 if v_full else u_scale)
    uv = np.stack([np.column_stack([run[:-1], v0]), np.column_stack([run[1:], v0]), np.column_stack([run[1:], v1]), np.column_stack([run[:-1], v1])], axis=1)
    base = np.arange(n) * 4
    idx = np.stack([base, base + 1, base + 2, base, base + 2, base + 3], axis=1).ravel()
    mesh.add(quads, np.repeat(normal, 4, axis=0), idx, uv.reshape(-1, 2), colour)


def _solid(mesh: MeshBuilder, xy: np.ndarray, z0: np.ndarray, z1: np.ndarray, thickness: float, colour) -> None:
    """Muro (o seto) con espesor: dos caras, el tope y las tapas de los extremos."""
    t = np.gradient(xy, axis=0)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    left = np.column_stack([-t[:, 1], t[:, 0]]) * thickness / 2
    lo_l, lo_r = xy + left, xy - left
    _strip(mesh, lo_r, z0, z1, colour)
    _strip(mesh, lo_l[::-1], z0[::-1], z1[::-1], colour)
    n = len(xy)
    top = np.concatenate([np.column_stack([lo_r, z1]), np.column_stack([lo_l, z1])])
    idx = np.array([[i, i + 1, n + i + 1, i, n + i + 1, n + i] for i in range(n - 1)]).ravel()
    mesh.add(top, np.array([0.0, 0.0, 1.0]), idx, top[:, :2] / 2.0, colour)
    for end, sign in ((0, -1.0), (-1, 1.0)):
        a, b = (lo_l[end], lo_r[end]) if sign < 0 else (lo_r[end], lo_l[end])
        quad = np.array([[*a, z0[end]], [*b, z0[end]], [*b, z1[end]], [*a, z1[end]]])
        mesh.add(quad, np.array([*(t[end] * sign), 0.0]), np.array([0, 1, 2, 0, 2, 3]), np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) * 0.5, colour)


def _post(mesh: MeshBuilder, x: float, y: float, z0: float, z1: float, size: float, colour) -> None:
    xy = np.array([[x - size / 2, y], [x + size / 2, y]])
    _solid(mesh, xy, np.array([z0, z0]), np.array([z1, z1]), size, colour)


def _shrub(mesh: MeshBuilder, x: float, y: float, z: float, radius: float, height: float, colour) -> None:
    """Arbusto bajo: cúpula de seis lados."""
    k = 6
    ang = np.arange(k) * 2 * math.pi / k
    ring0 = np.column_stack([x + np.cos(ang) * radius * 0.8, y + np.sin(ang) * radius * 0.8, np.full(k, z - 0.05)])
    ring1 = np.column_stack([x + np.cos(ang + 0.52) * radius, y + np.sin(ang + 0.52) * radius, np.full(k, z + height * 0.5)])
    top = np.array([[x, y, z + height]])
    pos = np.concatenate([ring0, ring1, top])
    nrm = pos - np.array([x, y, z + height * 0.35])
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    idx = []
    for i in range(k):
        j = (i + 1) % k
        idx += [i, j, k + i, j, k + j, k + i, k + i, k + j, 2 * k]
    mesh.add(pos, nrm, np.array(idx), pos[:, :2] / 1.5, colour)


def _profile(line: LineString, ground_z, step: float = 2.5) -> tuple[np.ndarray, np.ndarray]:
    xy = np.asarray(line.segmentize(step).coords, dtype=np.float64)
    return xy, ground_z(xy)


def _front(meshes: dict, line: LineString, style: str, lot: Lot, ground_z) -> None:
    height, wall_h, thick, upper = STYLES[style]
    xy, g = _profile(line, ground_z)
    if len(xy) < 2:
        return
    if style == "hedge":
        _solid(meshes["Hedges"], xy, g - 0.1, g + height, thick, HEDGE_TONE)
        return
    if wall_h > 0:
        _solid(meshes["Walls"], xy, g - 0.15, g + wall_h, thick, lot.tone)
    if upper == "Fences" and height > wall_h:
        colour = lot.tone if style == "wood" else lot.metal
        _strip(meshes["Fences"], xy, g + max(wall_h, 0.0) + (0.0 if wall_h else -0.05), g + height, colour, v_full=True)
        if style != "wood":  # pilares cada tanto
            for d in np.arange(0.0, line.length + 0.01, max(2.5, line.length / max(1, round(line.length / 3.0)))):
                p = line.interpolate(d)
                z = float(ground_z(np.array([[p.x, p.y]]))[0])
                _post(meshes["Walls"], p.x, p.y, z - 0.15, z + height + 0.05, 0.3, lot.tone)


def build(lots: list[Lot], walls: list, ground_z, tile_of, sizes: dict | None = None) -> tuple[dict[str, dict[str, MeshBuilder]], dict]:
    """Mallas por tesela: ``tile_of(x, y)`` da el nombre de la tesela. Devuelve {tesela: {malla: MeshBuilder}} y cifras.
    ``sizes`` da los metros por repetición de la textura de cada suelo (``Grass``, ``Gravel``, ``Paving``).

    Mallas: ``Walls``, ``Fences``, ``Hedges`` (con colisión), ``Grass``, ``Gravel``, ``Paving`` y ``Shrubs``."""
    out: dict[str, dict[str, MeshBuilder]] = {}
    size = {"Grass": 4.0, "Gravel": 4.0, "Paving": 2.0, **{k: v for k, v in (sizes or {}).items() if v}}
    stats = {"front_yards": 0, "front_fences_m": 0.0, "party_walls_m": 0.0, "gates": 0}

    def meshes_at(x: float, y: float) -> dict[str, MeshBuilder]:
        return out.setdefault(tile_of(x, y), {name: MeshBuilder() for name in ("Walls", "Fences", "Hedges", "Grass", "Gravel", "Paving", "Shrubs")})

    class _Ground:  # adaptador: ``drape`` pide un campo de alturas con ``sample``
        @staticmethod
        def sample(x, y):
            return ground_z(np.column_stack([x, y]))

    for lot in lots:
        c = lot.house.centroid
        meshes = meshes_at(c.x, c.y)
        stats["front_yards"] += 1
        bounds = lot.yard.bounds
        ground = lot.yard if lot.paving is None else lot.yard.difference(lot.paving)
        kind = {"grass": "Grass", "gravel": "Gravel", "paving": "Paving"}[lot.ground]
        drape(meshes[kind], ground, _Ground, bounds, 6.0, 0.04, size[kind], None, lot.ground if kind != "Paving" else None)
        if lot.paving is not None:
            drape(meshes["Paving"], lot.paving, _Ground, bounds, 6.0, 0.05, size["Paving"])
        for x, y, radius, height in lot.shrubs:
            z = float(ground_z(np.array([[x, y]]))[0])
            shade = 0.85 + 0.3 * ((lot.osm_id + int(x * 7)) % 5) / 4
            _shrub(meshes["Shrubs"], x, y, z, radius, height, tuple(min(1.0, v * shade) for v in HEDGE_TONE))
        if lot.style in ("none", "osm"):
            continue
        for line in lot.front:
            _front(meshes, line, lot.style, lot, ground_z)
            stats["front_fences_m"] += line.length
        height = max(STYLES[lot.style][0], 1.2)
        for span, kind in lot.gates:
            stats["gates"] += 1
            xy, g = _profile(span, ground_z, 1.0)
            gate_h = min(height, 2.0) if kind == "car" else min(height + 0.1, 2.1)
            _strip(meshes["Fences"], xy, g + 0.04, g + gate_h, lot.metal if lot.style != "wood" else lot.tone, v_full=True)
            for p in (span.coords[0], span.coords[-1]):
                z = float(ground_z(np.array([p]))[0])
                target = "Hedges" if lot.style == "hedge" else "Walls"
                _post(meshes[target], p[0], p[1], z - 0.15, z + height + 0.15, 0.35, HEDGE_TONE if target == "Hedges" else lot.tone)
    for line, style, tone in walls:
        mid = line.interpolate(0.5, normalized=True)
        meshes = meshes_at(mid.x, mid.y)
        height, thick = SIDE_STYLES.get(style, SIDE_STYLES["wall"])
        xy, g = _profile(line, ground_z)
        if style == "hedge":
            _solid(meshes["Hedges"], xy, g - 0.1, g + height, thick, HEDGE_TONE)
        elif style == "wood":
            _strip(meshes["Fences"], xy, g - 0.05, g + height, WOOD_TONES[0], v_full=True)
        else:
            _solid(meshes["Walls"], xy, g - 0.15, g + height, thick, tone)
        stats["party_walls_m"] += line.length
    stats["front_fences_m"] = round(stats["front_fences_m"])
    stats["party_walls_m"] = round(stats["party_walls_m"])
    return out, stats
