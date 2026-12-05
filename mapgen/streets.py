"""Calles según reglas: calzada, veredas con solera, demarcación, pasos de cebra y mobiliario."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from . import bridges, layers
from .gltf import MeshBuilder
from .osm import Feature, parse_length
from .rules import road_rule
from .terrain import HeightField

ROAD_OFFSET = 0.05  # la calzada va apenas sobre el terreno


@dataclass
class Way:
    feature: Feature
    line: LineString
    kind: str  # road | path
    highway: str
    width: float
    lanes: int
    oneway: bool
    sidewalk_left: float
    sidewalk_right: float
    rule: dict
    unpaved: bool = False  # ripio o tierra: sin veredas, sin demarcación y sin faroles
    lit: bool = True  # False: la regla no le pone faroles


@dataclass
class Streets:
    meshes: dict[str, MeshBuilder] = field(default_factory=dict)
    props: dict[str, list] = field(default_factory=dict)  # tipo -> filas (x, y, z, giro)
    carriage: object = None
    sidewalks: object = None
    lines: list = field(default_factory=list)
    count: int = 0
    spans: list = field(default_factory=list)  # puentes y pasos sobre nivel
    decks: object = None  # planta de los puentes: nada crece ni se planta ahí

    def ground_offset(self, x, y) -> np.ndarray:
        """Cuánto sobre el terreno queda el piso en cada punto (vereda o calzada)."""
        x, y = np.atleast_1d(np.asarray(x, dtype=np.float64)), np.atleast_1d(np.asarray(y, dtype=np.float64))
        out = np.zeros(len(x))
        if self.sidewalks is not None and not self.sidewalks.is_empty:
            out[shapely.contains_xy(self.sidewalks, x, y)] = self._sidewalk_top
        # Lo que está sobre un puente se apoya en el tablero, salvo que pertenezca a la calle que pasa por debajo.
        for span in self.spans:
            on = shapely.contains_xy(span.footprint().buffer(1.0), x, y)
            if self._near_ground is not None:
                on &= ~shapely.contains_xy(self._near_ground, x, y)
            if on.any():
                lateral = shapely.distance(span.line, shapely.points(x[on], y[on]))
                at = np.clip(shapely.line_locate_point(span.line, shapely.points(x[on], y[on])), 0, span.s[-1])
                curb = np.where(lateral > np.interp(at, span.s, span.half), self._sidewalk_top - ROAD_OFFSET, 0.0)
                out[on] = np.maximum(out[on], span.height(x[on], y[on]) - self._hf.sample(x[on], y[on]) + curb)
        return out

    _sidewalk_top: float = 0.2
    _hf: object = None
    _near_ground: object = None  # calzadas a nivel con su borde: ahí manda el suelo


def classify_way(feature: Feature, rules: dict) -> Way | None:
    """Aplica etiquetas de OSM y reglas a una vía. ``None`` si no se dibuja."""
    tags = feature.tags
    highway = tags.get("highway", "")
    if tags.get("tunnel") in ("yes", "building_passage") or tags.get("covered") == "yes":
        return None
    try:
        if float(tags.get("layer", "0")) < 0:
            return None
    except ValueError:
        pass
    explicit = parse_length(tags.get("width"))
    rule = road_rule(rules, highway)
    if rule is not None:
        oneway = tags.get("oneway") in ("yes", "1", "true", "-1") or tags.get("junction") == "roundabout"
        lanes_tag = parse_length(tags.get("lanes"))
        lanes = int(lanes_tag) if lanes_tag and 1 <= lanes_tag <= 12 else int(rule["lanes"])
        width = float(rule["width"])
        if lanes_tag:
            width = max(3.0, lanes * rules["lane_width"] + 0.6)
        elif oneway and lanes >= 2 and "link" not in highway:
            lanes = max(1, lanes // 2 + (1 if lanes >= 3 else 0))
            width = max(3.5, width * 0.7)
        if explicit and 2.0 <= explicit <= 40.0:
            width = explicit
        side = float(rule["sidewalk"])
        tag = tags.get("sidewalk") or tags.get("sidewalk:both")
        left = right = side
        if tag in ("no", "none", "separate"):
            left = right = 0.0
        elif tag == "left":
            left, right = max(side, 1.5), 0.0
        elif tag == "right":
            left, right = 0.0, max(side, 1.5)
        elif tag in ("both", "yes"):
            left = right = max(side, 1.5)
        if tags.get("sidewalk:left") in ("no", "separate"):
            left = 0.0
        if tags.get("sidewalk:right") in ("no", "separate"):
            right = 0.0
        if tags.get("bridge") == "yes" and not tag:
            left = right = min(left, 1.5)
        return Way(feature, feature.geom, "road", highway, width, lanes, oneway, left, right, rule)
    if highway in rules["paths"]:
        if tags.get("footway") in ("sidewalk", "crossing"):
            return None  # las veredas y los cruces se generan por regla
        width = explicit if explicit and 0.8 <= explicit <= 20.0 else float(rules["paths"][highway])
        return Way(feature, feature.geom, "path", highway, width, 0, False, 0.0, 0.0, {})
    return None


def junction_points(ways: list[Way]) -> dict[tuple[float, float], float]:
    """Cruces: puntos donde se juntan tres o más tramos. Valor: el mayor ancho que llega."""
    degree: dict[tuple[float, float], int] = {}
    widest: dict[tuple[float, float], float] = {}
    for way in ways:
        coords = list(way.line.coords)
        for index, (x, y) in enumerate(coords):
            key = (round(x, 2), round(y, 2))
            degree[key] = degree.get(key, 0) + (1 if index in (0, len(coords) - 1) else 2)
            widest[key] = max(widest.get(key, 0.0), way.width)
    return {key: widest[key] for key, count in degree.items() if count >= 3}


def stripe_pieces(line: LineString, dash: float, gap: float, width: float, phase: float = 0.0) -> list[Polygon]:
    """Trozos de línea pintada. Con ``gap`` 0 la línea es continua (en tramos cortos)."""
    pieces = []
    length = line.length
    if length < 0.6:
        return pieces
    step = dash + gap
    start = phase if gap > 0 else 0.0
    while start < length:
        end = min(length, start + dash)
        if end - start > 0.4:
            part = substring(line, start, end)
            if isinstance(part, LineString) and part.length > 0.2:
                pieces.append(part.buffer(width / 2, cap_style="flat", join_style="mitre"))
        start += step
    return pieces


def _lines(geom) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, LineString):
        return [geom] if geom.length > 0.3 else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(_lines(g))
    return out


def _offset(line: LineString, distance: float) -> list[LineString]:
    """Paralela a ``distance`` metros; positivo es a la izquierda del sentido de la vía."""
    if abs(distance) < 1e-6:
        return [line]
    return _lines(line.offset_curve(distance, join_style="mitre"))


def _direction(line: LineString, at: float) -> tuple[float, float]:
    a = line.interpolate(max(0.0, at - 0.5))
    b = line.interpolate(min(line.length, at + 0.5))
    dx, dy = b.x - a.x, b.y - a.y
    norm = math.hypot(dx, dy) or 1.0
    return dx / norm, dy / norm


def _add_flat(mesh: MeshBuilder, polys, hf: HeightField, offset: float, colour=None, height=None):
    """Polígonos pequeños (trazos de pintura): se apoyan vértice a vértice, en el terreno o en ``height(x, y)``."""
    for poly in polys:
        for piece in layers.polygons_of(poly):
            verts, idx = layers.triangulate(piece)
            if len(idx):
                z = (height(verts[:, 0], verts[:, 1]) if height else hf.sample(verts[:, 0], verts[:, 1])) + offset
                mesh.add(np.column_stack([verts, z]), layers.UP, idx, verts / 2.0, colour)


def _add_curb(mesh: MeshBuilder, geom, hf: HeightField, top: float, bottom: float, cell: float):
    """Cara vertical de la solera alrededor de cada vereda."""
    for poly in layers.polygons_of(geom):
        poly = shapely.geometry.polygon.orient(poly, 1.0)
        for ring in [poly.exterior, *poly.interiors]:
            xy = np.asarray(ring.segmentize(cell).coords)
            if len(xy) < 4:
                continue
            ground = hf.sample(xy[:, 0], xy[:, 1])
            p0, p1 = xy[:-1], xy[1:]
            seg = p1 - p0
            length = np.linalg.norm(seg, axis=1)
            keep = length > 1e-4
            p0, p1, seg, length = p0[keep], p1[keep], seg[keep], length[keep]
            g0, g1 = ground[:-1][keep], ground[1:][keep]
            n = len(p0)
            normal = np.column_stack([seg[:, 1] / length, -seg[:, 0] / length, np.zeros(n)])
            quads = np.stack(
                [
                    np.column_stack([p0, g0 + bottom]),
                    np.column_stack([p1, g1 + bottom]),
                    np.column_stack([p1, g1 + top]),
                    np.column_stack([p0, g0 + top]),
                ],
                axis=1,
            ).reshape(-1, 3)
            along = np.cumsum(length) / 2.0
            uv = np.stack(
                [
                    np.column_stack([along - length / 2, np.full(n, 0.2)]),
                    np.column_stack([along, np.full(n, 0.2)]),
                    np.column_stack([along, np.zeros(n)]),
                    np.column_stack([along - length / 2, np.zeros(n)]),
                ],
                axis=1,
            ).reshape(-1, 2)
            base = np.arange(n) * 4
            idx = np.stack([base, base + 1, base + 2, base, base + 2, base + 3], axis=1).ravel()
            mesh.add(quads, np.repeat(normal, 4, axis=0), idx, uv, [0.78, 0.78, 0.78])


def _along(way: Way, spacing: float, offset: float, alternate: bool, phase: float = 0.5) -> list[tuple[float, float, float]]:
    """Puntos cada ``spacing`` metros al costado de la vía: (x, y, giro hacia la calzada)."""
    out = []
    count = int(way.line.length // spacing)
    for k in range(count + (1 if way.line.length > spacing * 0.6 and count == 0 else 0)):
        at = (k + phase) * spacing if count else way.line.length / 2
        if at > way.line.length:
            break
        dx, dy = _direction(way.line, at)
        p = way.line.interpolate(at)
        sides = [1.0 if k % 2 == 0 else -1.0] if alternate else [1.0, -1.0]
        for side in sides:
            # izquierda del sentido = (-dy, dx)
            x, y = p.x - dy * offset * side, p.y + dx * offset * side
            out.append((x, y, math.atan2(-dx * side, dy * side)))  # +x del modelo mira a la calzada
    return out


UNPAVED = {"unpaved", "gravel", "fine_gravel", "compacted", "dirt", "ground", "earth", "mud", "sand", "grass", "pebblestone", "rock", "clay"}
# Vías menores: fuera de la ciudad y sin etiqueta ``surface``, se mira la imagen para saber si son de ripio.
MINOR = {"unclassified", "residential", "service", "track", "road", "tertiary", "living_street"}


def apply_context(way: Way, urban: bool, looks_unpaved=None) -> None:
    """Ajusta una vía a su entorno: ripio o pavimento, y veredas y faroles solo donde corresponden."""
    tags = way.feature.tags
    surface = tags.get("surface", "")
    if surface:
        way.unpaved = surface in UNPAVED
    elif way.highway == "track":
        way.unpaved = True
    elif not urban and way.highway in MINOR and looks_unpaved is not None:
        way.unpaved = bool(looks_unpaved(way.line))
    sidewalk_tagged = any(key.startswith("sidewalk") for key in tags)
    if way.unpaved or (not urban and not sidewalk_tagged):
        # Un camino rural no tiene veredas, salvo que OSM diga lo contrario.
        way.sidewalk_left = way.sidewalk_right = 0.0
    lit = tags.get("lit")
    way.lit = lit not in ("no", "disused") and (urban or lit in ("yes", "24/7", "automatic")) and not way.unpaved


def signal_phases(rows: list, reach: float = 45.0) -> list[tuple[int, int]]:
    """Agrupa los semáforos por cruce y les da fase: (cruce, fase) por fila.

    Los postes a menos de ``reach`` metros forman un cruce. Dentro de él, los de calles con el mismo
    rumbo comparten fase (0) y los de la calle que cruza van en la contraria (1).
    """
    centres: list[tuple[float, float, float]] = []  # x, y y rumbo de referencia del cruce
    out = []
    for row in rows:
        x, y, axis = row[3], row[4], row[5]
        for index, (cx, cy, reference) in enumerate(centres):
            if math.hypot(x - cx, y - cy) <= reach:
                break
        else:
            centres.append((x, y, axis))
            index, reference = len(centres) - 1, axis
        turn = abs((axis - reference + math.pi / 2) % math.pi - math.pi / 2)  # ángulo entre rumbos, sin sentido
        out.append((index, 1 if turn > math.pi / 4 else 0))
    return out


def paint_offsets(w: Way, marks: dict, lane: float) -> list[tuple[float, bool]]:
    """Líneas pintadas de una vía: (distancia al eje, continua)."""
    offsets: list[tuple[float, bool]] = []
    lanes = max(1, w.lanes)
    if w.oneway:
        offsets += [((k - lanes / 2) * min(lane, w.width / lanes), False) for k in range(1, lanes)]
    else:
        per_side = lanes // 2
        if w.rule.get("centre_line") and lanes >= 2:
            offsets.append((0.0, lanes >= int(marks["solid_centre_from_lanes"])))
        lane_w = min(lane, w.width / max(2, lanes))
        for k in range(1, per_side):
            offsets += [(k * lane_w, False), (-k * lane_w, False)]
    if w.rule.get("edge_lines"):
        offsets += [(w.width / 2 - 0.3, True), (-(w.width / 2 - 0.3), True)]
    return offsets


def build_streets(
    features: list[Feature], hf: HeightField, area, rules: dict, footprints: list, water, cell: float, urban: bool = True, looks_unpaved=None
) -> Streets:
    result = Streets()
    bounds = area.bounds
    ways = [w for w in (classify_way(f, rules) for f in features if f.kind == "road") if w is not None]
    roads = [w for w in ways if w.kind == "road"]
    for w in roads:
        apply_context(w, urban, looks_unpaved)
    paths = [w for w in ways if w.kind == "path"]
    result.count = len(ways)
    curb = float(rules["sidewalk"]["curb_height"])
    # ---- puentes: salen de la lista de vías a nivel, junto con el tramo de calle que les sirve de rampa
    rails = [f.geom for f in features if f.kind == "rail" and not bridges.is_bridge(f.tags)]
    spans = bridges.plan(roads, paths, hf, area, rails, water, ROAD_OFFSET)
    on_span = {id(w) for span in spans for w in span.ways}
    roads = [w for w in roads if id(w) not in on_span and w.line is not None]
    paths = [w for w in paths if id(w) not in on_span and w.line is not None]
    result.spans = spans
    result.decks = unary_union([span.footprint() for span in spans]) if spans else Polygon()
    sidewalk_top = ROAD_OFFSET + curb
    result._sidewalk_top = sidewalk_top
    marks = rules["markings"]

    carriage = layers.buffer_lines([(w.line, w.width) for w in roads], area)
    ramps = [span.footprint(approaches_only=True) for span in spans if span.kind == "road"]
    if any(not r.is_empty for r in ramps):
        carriage = unary_union([carriage, *ramps]).intersection(area)
    result.carriage = carriage
    result._hf = hf
    if spans and not carriage.is_empty:
        result._near_ground = carriage.buffer(3.0, quad_segs=2)

    # ---- veredas: franja a cada lado, menos la calzada, los edificios y el agua
    strips = []
    for w in roads:
        if w.sidewalk_left > 0:
            strips.append(w.line.buffer(w.width / 2 + w.sidewalk_left, single_sided=True, join_style="round", quad_segs=3))
        if w.sidewalk_right > 0:
            strips.append(w.line.buffer(-(w.width / 2 + w.sidewalk_right), single_sided=True, join_style="round", quad_segs=3))
    sidewalks = Polygon()
    if strips:
        blocked = [carriage]
        if footprints:
            gap = float(rules["sidewalk"]["building_gap"])
            built = unary_union(footprints)
            blocked.append(built.buffer(gap) if gap > 0 else built)
        if water is not None and not water.is_empty:
            blocked.append(water)
        # Cerrar las rendijas entre tramos antes de recortar.
        merged = unary_union(strips).buffer(0.4, quad_segs=2).buffer(-0.4, quad_segs=2)
        sidewalks = merged.intersection(area).difference(unary_union(blocked))
        sidewalks = unary_union([p for p in layers.polygons_of(sidewalks.buffer(-0.25).buffer(0.25, quad_segs=2)) if p.area > 3.0])
        sidewalks = sidewalks.difference(carriage) if not sidewalks.is_empty else sidewalks
    result.sidewalks = sidewalks

    road_mesh, walk_mesh, path_mesh, mark_mesh = MeshBuilder(), MeshBuilder(), MeshBuilder(), MeshBuilder()
    paved = layers.buffer_lines([(w.line, w.width) for w in roads if not w.unpaved], area)
    layers.drape(road_mesh, paved, hf, bounds, cell, ROAD_OFFSET, 4.0)
    gravel_mesh = MeshBuilder()
    gravel = layers.buffer_lines([(w.line, w.width) for w in roads if w.unpaved], area)
    if not gravel.is_empty:
        layers.drape(gravel_mesh, gravel.difference(paved) if not paved.is_empty else gravel, hf, bounds, cell, ROAD_OFFSET - 0.02, 3.0)
    if not sidewalks.is_empty:
        layers.drape(walk_mesh, sidewalks, hf, bounds, cell, sidewalk_top, 2.0)
        _add_curb(walk_mesh, sidewalks, hf, sidewalk_top, -0.15, cell)
    paths_geom = layers.buffer_lines([(w.line, w.width) for w in paths], area).difference(carriage)
    if not sidewalks.is_empty:
        paths_geom = paths_geom.difference(sidewalks)
    layers.drape(path_mesh, paths_geom, hf, bounds, cell, 0.09, 2.0)

    # ---- demarcación
    junctions = junction_points(roads)
    clear = float(marks["junction_clearance"])
    crossings = [f for f in features if f.kind == "crossing" and f.tags.get("crossing") not in ("no", "unmarked") and f.tags.get("crossing:markings") != "no"]
    zones = [Point(x, y).buffer(width / 2 + clear, quad_segs=3) for (x, y), width in junctions.items()]
    tree = shapely.STRtree([w.line for w in roads]) if roads else None
    zebra = []
    depth = float(marks["crosswalk_depth"])
    stripe, stripe_gap = float(marks["crosswalk_stripe"]), float(marks["crosswalk_gap"])
    for node in crossings:
        if tree is None:
            break
        index = int(tree.nearest(node.geom))
        way = roads[index]
        if way.line.distance(node.geom) > 1.0 or way.unpaved or way.highway in ("motorway", "trunk", "service", "track"):
            continue
        at = way.line.project(node.geom)
        dx, dy = _direction(way.line, at)
        centre = way.line.interpolate(at)
        count = max(2, int((way.width - 0.4) // (stripe + stripe_gap)))
        span = count * (stripe + stripe_gap) - stripe_gap
        for k in range(count):
            across = -span / 2 + k * (stripe + stripe_gap) + stripe / 2
            cx, cy = centre.x - dy * across, centre.y + dx * across
            hx, hy = dx * depth / 2, dy * depth / 2
            wx, wy = -dy * stripe / 2, dx * stripe / 2
            zebra.append(Polygon([(cx - hx - wx, cy - hy - wy), (cx + hx - wx, cy + hy - wy), (cx + hx + wx, cy + hy + wy), (cx - hx + wx, cy - hy + wy)]))
        zones.append(centre.buffer(depth / 2 + 1.0, quad_segs=3))
    no_paint = unary_union(zones) if zones else Polygon()
    painted = []
    line_width = float(marks["line_width"])
    lane = float(rules["lane_width"])
    for w in roads:
        if w.unpaved:
            continue
        offsets = paint_offsets(w, marks, lane)
        if not offsets:
            continue
        base = w.line.intersection(area)
        for distance, solid in offsets:
            for part in _lines(base):
                for shifted in _offset(part, distance):
                    for visible in _lines(shifted.difference(no_paint) if not no_paint.is_empty else shifted):
                        painted += stripe_pieces(visible, float(marks["dash"]), 0.0 if solid else float(marks["gap"]), line_width, phase=1.0)
    inside = [p for p in painted + zebra if area.contains(p)]
    _add_flat(mark_mesh, inside, hf, ROAD_OFFSET + 0.02)

    # ---- puentes: tablero, veredas, barandas, pilares y su pintura
    bridge_mesh = MeshBuilder()
    under = unary_union([w.line for w in roads] + rails) if roads or rails else None
    bridges.build(spans, hf, curb, road_mesh, walk_mesh, bridge_mesh, under)
    for span in spans:
        widest = max(span.ways, key=lambda w: w.width)
        if span.kind != "road" or widest.unpaved:
            continue
        strokes = []
        for distance, solid in paint_offsets(widest, marks, lane):
            for part in _lines(span.line.intersection(area)):
                for shifted in _offset(part, distance):
                    strokes += stripe_pieces(shifted, float(marks["dash"]), 0.0 if solid else float(marks["gap"]), line_width, phase=1.0)
        _add_flat(mark_mesh, [p for p in strokes if area.contains(p)], hf, 0.02, height=span.height)

    result.meshes = {"Roads": road_mesh, "RoadsUnpaved": gravel_mesh, "Sidewalks": walk_mesh, "Paths": path_mesh, "Markings": mark_mesh, "Bridges": bridge_mesh}

    # ---- mobiliario
    built_geom = unary_union(footprints) if footprints else Polygon()

    def free(x: float, y: float) -> bool:
        p = Point(x, y)
        return area.contains(p) and not carriage.contains(p) and not built_geom.contains(p)

    lamp_rule = rules["lamps"]
    lamp_nodes = [f for f in features if f.kind == "street_lamp" and area.contains(f.geom)]
    lamps = []
    if lamp_nodes and lamp_rule["prefer_osm"] and tree is not None:
        for node in lamp_nodes:
            way = roads[int(tree.nearest(node.geom))]
            near = way.line.interpolate(way.line.project(node.geom))
            lamps.append((node.geom.x, node.geom.y, math.atan2(near.y - node.geom.y, near.x - node.geom.x)))
    # La regla completa lo que OSM no trae: no pone un farol a menos de 20 m de uno real.
    known = shapely.STRtree([Point(x, y) for x, y, _ in lamps]) if lamps else None
    for w in roads:
        spacing = float(w.rule.get("lamps", 0)) if w.lit else 0.0
        if spacing > 0 and w.line.length > 12:
            for p in _along(w, spacing, w.width / 2 + float(lamp_rule["offset"]), alternate=True):
                if free(p[0], p[1]) and (known is None or len(known.query(Point(p[0], p[1]).buffer(20.0), predicate="intersects")) == 0):
                    lamps.append(p)
    result.props["lamps"] = lamps[: int(lamp_rule["max"])]

    street_trees = []
    tree_rule = rules["street_trees"]
    for w in roads:
        spacing = float(w.rule.get("trees", 0))
        if spacing > 0 and w.line.length > spacing:
            offset = w.width / 2 + float(tree_rule["offset"])
            street_trees += [p for p in _along(w, spacing, offset, alternate=False, phase=0.25) if free(p[0], p[1])]
    result.props["street_trees"] = street_trees[: int(tree_rule["max"])]

    signals = []
    right_side = -1.0 if rules.get("driving_side", "right") == "right" else 1.0
    for node in (f for f in features if f.kind == "traffic_signals" and area.contains(f.geom)):
        if tree is None:
            break
        # Todas las calles que pasan por el nodo: si el semáforo está dibujado en la esquina, cada una recibe los suyos.
        here = [roads[int(i)] for i in tree.query(node.geom.buffer(1.0), predicate="intersects")]
        here = [w for w in here if w.highway not in ("service", "track") or len(here) == 1]
        if not here:
            # No está sobre una calzada: toma el rumbo del paseo peatonal que lo lleva o, si no, el de la calle más cercana.
            walk = min(paths, key=lambda w: w.line.distance(node.geom), default=None)
            way = walk if walk is not None and walk.line.distance(node.geom) <= 1.0 else roads[int(tree.nearest(node.geom))]
            dx, dy = _direction(way.line, way.line.project(node.geom))
            signals.append((node.geom.x, node.geom.y, math.atan2(dy, dx), node.geom.x, node.geom.y, math.atan2(dy, dx)))
            continue
        for way in here:
            at = way.line.project(node.geom)
            dx, dy = _direction(way.line, at)
            reach = way.width / 2 + 0.5
            # En una esquina el poste va antes del cruce, no en medio de la otra calle.
            setback = max((w.width for w in here if w is not way), default=0.0) / 2 + (1.5 if len(here) > 1 else 0.0)
            # Un poste por sentido que llega al nodo, al lado derecho de quien llega, con las luces de frente.
            arrivals = ([1.0] if at > 0.5 else []) + ([-1.0] if not way.oneway and at < way.line.length - 0.5 else [])
            for forward in arrivals:
                side = right_side * forward
                x = node.geom.x - dy * reach * side - dx * forward * setback
                y = node.geom.y + dx * reach * side - dy * forward * setback
                if area.contains(Point(x, y)) and not built_geom.contains(Point(x, y)) and (len(here) > 1 or free(x, y)):
                    # Además del poste: el nodo del cruce y el rumbo de la calle, para agruparlos y darles fase.
                    signals.append((x, y, math.atan2(dy * forward, dx * forward), node.geom.x, node.geom.y, math.atan2(dy, dx)))
    result.props["traffic_lights"] = signals

    benches, shelters, bollards = [], [], []
    for f in features:
        if f.kind not in ("bench", "bus_stop", "bollard") or not area.contains(f.geom):
            continue
        x, y = f.geom.x, f.geom.y
        if f.kind == "bollard":
            bollards.append((x, y, 0.0))
            continue
        yaw = 0.0
        if tree is not None:
            way = roads[int(tree.nearest(f.geom))]
            near = way.line.interpolate(way.line.project(f.geom))
            if f.kind == "bus_stop" and way.line.distance(f.geom) < way.width / 2 + 0.5:
                # Nodo dibujado sobre la calzada: el paradero va a la vereda.
                dx, dy = _direction(way.line, way.line.project(f.geom))
                x, y = x - dy * (way.width / 2 + 1.2) * right_side, y + dx * (way.width / 2 + 1.2) * right_side
            # El frente del modelo (-y) mira a la calle.
            yaw = math.atan2(near.y - y, near.x - x) + math.pi / 2
        direction = parse_length(f.tags.get("direction")) if f.kind == "bench" else None
        if direction is not None:
            yaw = math.radians(-direction)
        if f.kind == "bench":
            benches.append((x, y, yaw))
        elif f.tags.get("shelter") != "no" and free(x, y):
            shelters.append((x, y, yaw))
    result.props.update({"benches": benches, "bus_shelters": shelters, "bollards": bollards})

    # ---- nada queda flotando en el agua: lo que OSM dibuja en los balcones de un puente va al borde del tablero
    if water is not None and not water.is_empty:
        for key, rows in result.props.items():
            kept = []
            for row in rows:
                point = Point(row[0], row[1])
                if not water.contains(point) or result.decks.contains(point):
                    kept.append(row)
                    continue
                near = min(spans, key=lambda span: span.line.distance(point), default=None)
                if near is None or near.line.distance(point) > 16.0:
                    continue
                at = near.line.project(point)
                foot = near.line.interpolate(at)
                reach = float(np.interp(at, near.s, near.half + np.maximum(near.walk_left, near.walk_right))) - 0.5
                gap = max(foot.distance(point), 1e-6)
                kept.append((foot.x + (point.x - foot.x) / gap * reach, foot.y + (point.y - foot.y) / gap * reach, *row[2:]))
            result.props[key] = kept

    # ---- ejes de las vías, para usarlos en Godot
    step = max(cell, 5.0)
    pieces = [(w, w.line, None) for w in ways if id(w) not in on_span and w.line is not None]
    pieces += [(max(span.ways, key=lambda w: w.width), span.line, span) for span in spans]
    for w, axis, span in pieces:
        clipped = axis.intersection(area)
        for line in _lines(clipped):
            xy = np.asarray(line.segmentize(step).coords)
            z = span.height(xy[:, 0], xy[:, 1]) if span else hf.sample(xy[:, 0], xy[:, 1]) + (ROAD_OFFSET if w.kind == "road" else 0.09)
            result.lines.append(
                {
                    "bridge": span is not None,
                    "id": w.feature.osm_id,
                    "name": w.feature.tags.get("name", ""),
                    "highway": w.highway,
                    "kind": w.kind,
                    "width": round(w.width, 2),
                    "lanes": w.lanes,
                    "oneway": w.oneway,
                    "surface": w.feature.tags.get("surface") or ("unpaved" if w.unpaved else "paved" if w.kind == "road" else ""),
                    "sidewalk_left": round(w.sidewalk_left, 2),
                    "sidewalk_right": round(w.sidewalk_right, 2),
                    "points": [[round(float(px), 2), round(float(pz), 2), round(float(-py), 2)] for (px, py), pz in zip(xy, z)],
                }
            )
    return result
