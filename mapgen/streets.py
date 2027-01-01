"""Calles según reglas: calzada, veredas con solera, demarcación, pasos de cebra y mobiliario."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from . import bridges, curbside, layers, luminaires, pavement, roadmarks, signage, soil, street_curves, street_finish
from .gltf import MeshBuilder
from .osm import Feature, parse_length
from .rules import country_style, road_rule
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
    track_left: float = 0.0  # ciclovía segregada, a la altura de la vereda
    track_right: float = 0.0
    # Franjas a nivel de calzada fuera de las pistas: ciclovía pintada y estacionamiento, por lado.
    extra_left: float = 0.0
    extra_right: float = 0.0
    cycle: dict = field(default_factory=dict)  # lado ("left"/"right") -> "lane" | "track"
    parking: dict = field(default_factory=dict)  # lado -> "parallel" | "diagonal" | "perpendicular"

    fitted_width: bool = False  # calzada estimada a partir de hileras de árboles

    def lane_limit(self, default: float) -> float:
        from .traffic import MAX_LANE
        return MAX_LANE if self.fitted_width else default

    def edge(self, side: float) -> float:
        """Distancia del eje al borde de la calzada por un lado (positivo: izquierda)."""
        return self.width / 2 + (self.extra_left if side > 0 else self.extra_right)


@dataclass
class Streets:
    meshes: dict[str, MeshBuilder] = field(default_factory=dict)
    props: dict[str, list] = field(default_factory=dict)  # tipo -> filas (x, y, z, giro)
    carriage: object = None
    sidewalks: object = None
    lines: list = field(default_factory=list)
    count: int = 0
    spans: list = field(default_factory=list)  # puentes y pasos sobre nivel
    crosswalks: list = field(default_factory=list)  # painted centres and kerbs in map coordinates
    stop_lines: list = field(default_factory=list)  # OSM way, rule, painted centre, travel direction, control point
    signs: list = field(default_factory=list)  # señales: (x, y, giro, tipo, texto)
    medians: object = None  # bandejones centrales
    decks: object = None  # planta de los puentes: nada crece ni se planta ahí
    paths: object = None  # senderos y veredas sueltas: nada crece encima
    trails: object = None  # senderos de tierra (también en ``paths``): los dibuja ``scene`` con ``mapgen.soil``
    parking_spots: list = field(default_factory=list)  # puestos de estacionamiento en la calle: (x, y, giro)
    ways: list = field(default_factory=list)  # las calzadas a nivel (Way), para lo que se pone a lo largo de ellas

    def ground_offset(self, x, y) -> np.ndarray:
        """Cuánto sobre el terreno queda el piso en cada punto (vereda o calzada)."""
        x, y = np.atleast_1d(np.asarray(x, dtype=np.float64)), np.atleast_1d(np.asarray(y, dtype=np.float64))
        out = np.zeros(len(x))
        raised = self._raised if self._raised is not None else self.sidewalks
        if raised is not None and not raised.is_empty:
            out[shapely.contains_xy(raised, x, y)] = self._sidewalk_top
        for geom, anchor, gradient in self._drops:
            on = shapely.intersects_xy(geom, x, y)
            if on.any():
                t = (x[on] - anchor[0]) * gradient[0] + (y[on] - anchor[1]) * gradient[1]
                out[on] = ROAD_OFFSET + (self._sidewalk_top - ROAD_OFFSET) * np.clip(t, 0, 1)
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

    _drops: list = field(default_factory=list)
    _sidewalk_top: float = 0.2
    _hf: object = None
    _near_ground: object = None  # calzadas a nivel con su borde: ahí manda el suelo
    _raised: object = None  # todo lo que queda a la altura de la vereda: veredas, bandejones y ciclovías segregadas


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
        by_lane = [parse_length(v) for v in str(tags.get("width:lanes", "")).split("|")] if tags.get("width:lanes") else []
        if by_lane and all(v and 1.5 <= v <= 7.0 for v in by_lane):
            width = sum(by_lane) + 0.6  # el ancho de cada pista, si OSM lo trae, más las orillas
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


SOFT_KINDS = ("park", "ground", "wood", "water")


def plaza_areas(features: list, area) -> Polygon:
    """Áreas peatonales de OSM (``highway=pedestrian`` o ``footway`` cerrada con ``area=yes``), sin lo que tienen adentro:
    prados, jardineras y piletas se quedan con su propio suelo."""
    squares = []
    for f in features:
        if f.kind != "road" or f.tags.get("highway") not in ("pedestrian", "footway") or f.tags.get("area") != "yes":
            continue
        coords = list(f.geom.coords)
        if len(coords) >= 4 and coords[0] == coords[-1]:
            poly = Polygon(coords).buffer(0)
            if poly.area >= 20.0:
                squares.append(poly)
    if not squares:
        return Polygon()
    plaza = unary_union(squares).intersection(area)
    inner = [f.geom for f in features if f.kind in SOFT_KINDS and f.geom.geom_type in ("Polygon", "MultiPolygon")
             and f.geom.intersects(plaza) and f.geom.area < 0.8 * plaza.area]  # fmt: skip
    return plaza.difference(unary_union(inner)) if inner else plaza


def plaza_bands(plaza, edge: float = 0.5, width: float = 0.6, every: float = 7.0, line: float = 0.35):
    """Guardas de una plaza: una franja a lo largo de cada borde y, en las grandes, una cuadrícula alineada con ella."""
    out = [plaza.buffer(-edge, join_style="mitre").difference(plaza.buffer(-edge - width, join_style="mitre"))]
    for piece in layers.polygons_of(plaza):
        if piece.area < 500.0:
            continue
        frame = piece.minimum_rotated_rectangle
        if frame.geom_type != "Polygon":
            continue
        c = np.asarray(frame.exterior.coords)[:4]
        u, v = c[1] - c[0], c[3] - c[0]
        lu, lv = float(np.linalg.norm(u)), float(np.linalg.norm(v))
        if lu < 1e-3 or lv < 1e-3:
            continue
        lines = [LineString([c[0] + u * t / lu, c[0] + u * t / lu + v]) for t in np.arange(every, lu - every / 2, every)]
        lines += [LineString([c[0] + v * t / lv, c[0] + v * t / lv + u]) for t in np.arange(every, lv - every / 2, every)]
        if lines:
            grid = unary_union(lines).buffer(line / 2, cap_style="flat")
            out.append(grid.intersection(piece.buffer(-edge - width, join_style="mitre")))
    return unary_union(out)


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


def paint_surface(shapes, pavement, holes):
    """Clip at tile and pavement boundaries, including tunnel mouths."""
    if not shapes or pavement.is_empty:
        return Polygon()
    # Keep only nearby strokes before the more expensive polygon overlay.
    shapely.prepare(pavement)
    nearby = np.asarray(shapes, dtype=object)
    nearby = nearby[shapely.intersects(pavement, nearby)]
    paint = unary_union(nearby).intersection(pavement)
    return paint.difference(holes) if holes is not None and not holes.is_empty else paint


def _add_flat(mesh: MeshBuilder, polys, hf: HeightField, offset: float, colour=None, height=None, conform=None):
    """Polígonos pequeños (trazos de pintura): se apoyan vértice a vértice, en el terreno o en ``height(x, y)``."""
    for poly in polys:
        parts = layers.polygons_of(poly)
        # Joined strokes can span a whole corridor. Bound terrain work by
        # tiling long polygons before enumerating underlying height cells.
        if conform is not None:
            parts = [tile for part in parts for tile in (
                layers.split_by_grid(part, part.bounds, 16., street=True)
                if part.length > 64. else [part]
            )]
        for piece in (cut for part in parts for cut in layers._surface_parts(part, hf, conform)):
            verts, idx = layers.triangulate(piece)
            if len(idx):
                z = (height(verts[:, 0], verts[:, 1]) if height else hf.sample(verts[:, 0], verts[:, 1])) + offset
                mesh.add(np.column_stack([verts, z]), layers.UP, idx, verts / 2.0, colour)


def _add_curb(mesh: MeshBuilder, geom, hf: HeightField, top: float, bottom: float, cell: float):
    """Cara vertical de la solera alrededor de cada vereda."""
    for poly in layers.polygons_of(geom):
        poly = shapely.geometry.polygon.orient(poly, 1.0)
        for ring in [poly.exterior, *poly.interiors]:
            xy = np.asarray(ring.simplify(.005).segmentize(cell).coords)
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
            reach = offset + (way.extra_left if side > 0 else way.extra_right)
            x, y = p.x - dy * reach * side, p.y + dx * reach * side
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


def centre_lane(w: Way) -> tuple[str, float]:
    """Pista central compartida por los dos sentidos (``lanes:both_ways``): (tipo, medio ancho).

    ``turn`` es la pista de viraje a la izquierda de ambos sentidos (lo corriente); ``reversible`` es una pista
    que cambia de sentido según la hora (``turn:lanes:both_ways=none|through``, o la vía entera con
    ``oneway=reversible``). ``("", 0)`` si no hay."""
    tags = w.feature.tags
    if w.oneway:
        return "", 0.0
    if tags.get("oneway") == "reversible":
        return "reversible", 0.0
    both = int(parse_length(tags.get("lanes:both_ways")) or 0)
    if both < 1 or w.lanes < 3:
        return "", 0.0
    turn = str(tags.get("turn:lanes:both_ways", "left")).lower()
    kind = "turn" if "left" in turn or "right" in turn else "reversible"
    width = parse_length(str(tags.get("width:lanes:both_ways", "")).split("|")[0]) or 0.0
    return kind, (width if 2.0 <= width <= 6.0 else min(3.3, w.width / w.lanes)) / 2


def lane_widths(w: Way, direction: int = 1) -> list[float] | None:
    """Ancho de cada pista según ``width:lanes`` (de izquierda a derecha de quien avanza), si OSM lo trae y calza."""
    tags = w.feature.tags
    key = "width:lanes" if w.oneway else "width:lanes:forward" if direction > 0 else "width:lanes:backward"
    raw = tags.get(key)
    if not raw:
        return None
    values = [parse_length(v) for v in str(raw).split("|")]
    if not values or any(v is None or not 1.5 <= v <= 7.0 for v in values):
        return None
    return [float(v) for v in values]


def side_lanes(w: Way) -> tuple[int, int]:
    """Pistas (adelante, atrás) de una vía de doble sentido, sin contar la central."""
    tags = w.feature.tags
    total = max(1, w.lanes)
    both = 1 if centre_lane(w)[1] > 0 else 0
    rest = max(2, total - both)
    forward = int(parse_length(tags.get("lanes:forward")) or 0) or max(1, rest // 2)
    backward = int(parse_length(tags.get("lanes:backward")) or 0) or max(1, rest - forward)
    return forward, backward


def paint_offsets(w: Way, marks: dict, lane: float) -> list[tuple[float, bool]]:
    """Líneas pintadas de una vía: (distancia al eje, continua). Ver ``paint_lines`` para el color."""
    return [(d, solid) for d, solid, _ in paint_lines(w, marks, lane)]


def paint_lines(w: Way, marks: dict, lane: float) -> list[tuple[float, bool, bool]]:
    """Líneas pintadas de una vía: (distancia al eje, continua, de eje). Las de eje van amarillas donde el país las pinta así."""
    offsets: list[tuple[float, bool, bool]] = []
    lanes = max(1, w.lanes)
    if w.oneway:
        widths = lane_widths(w)
        if widths and len(widths) == lanes:
            edge = sum(widths) / 2
            for k in range(1, lanes):
                offsets.append((edge - sum(widths[:k]), False, False))
        else:
            offsets += [((k - lanes / 2) * min(w.lane_limit(lane), w.width / lanes), False, False) for k in range(1, lanes)]
    else:
        kind, half = centre_lane(w)
        if kind == "turn":
            # Pista de viraje compartida: a cada lado, una continua por fuera y una segmentada por dentro.
            for sign in (1.0, -1.0):
                offsets += [(sign * half, True, True), (sign * (half - 0.25), False, True)]
        elif kind == "reversible":
            # Pista reversible: doble segmentada a cada lado (o al eje, si la vía entera cambia de sentido).
            if half:
                for sign in (1.0, -1.0):
                    offsets += [(sign * half, False, True), (sign * (half - 0.25), False, True)]
            else:
                offsets += [(0.12, False, True), (-0.12, False, True)]
        elif w.rule.get("centre_line") and lanes >= 2:
            offsets.append((0.0, lanes >= int(marks["solid_centre_from_lanes"]), True))
        forward, backward = side_lanes(w)
        for sign, count, direction in ((-1.0, forward, 1), (1.0, backward, -1)):
            widths = lane_widths(w, direction)
            if widths and len(widths) == count:
                steps = np.cumsum(widths[::-1] if sign < 0 else widths)[:-1]  # desde el eje hacia afuera
                offsets += [(sign * (half + float(d)), False, False) for d in steps]
                continue
            lane_w = min(lane, (w.width / 2 - half) / max(1, count)) if half or count != lanes // 2 else min(lane, w.width / max(2, lanes))
            offsets += [(sign * (half + k * lane_w), False, False) for k in range(1, count)]
    if w.rule.get("edge_lines"):
        offsets += [(w.width / 2 - 0.3, True, False), (-(w.width / 2 - 0.3), True, False)]
    return offsets


def _band(line: LineString, a: float, b: float):
    """Franja entre dos paralelas a la vía, a ``a`` y ``b`` metros del eje (positivo: a la izquierda)."""

    def side(distance: float):
        return line.buffer(distance, single_sided=True, join_style="round", quad_segs=3) if abs(distance) > 1e-6 else Polygon()

    low, high = min(a, b), max(a, b)
    if low >= 0:
        return side(high).difference(side(low))
    if high <= 0:
        return side(low).difference(side(high))
    return unary_union([side(low), side(high)])


def lane_layout(w: Way, direction: int, driving_right: bool, lane: float, count: int | None = None) -> list[tuple[float, float]]:
    """Pistas de un sentido, de izquierda a derecha de quien avanza: (distancia al eje de la vía, ancho).

    La distancia va en el marco de la vía (positivo a la izquierda de como está dibujada), así que sirve
    directo para desplazar su eje. ``count`` fuerza cuántas pistas hay (las que anota ``turn:lanes``).
    """
    total = max(1, w.lanes)
    if w.oneway:
        n = count or total
        widths = lane_widths(w)
        if widths and len(widths) == n:
            edge = sum(widths) / 2
            return [(edge - sum(widths[:k]) - widths[k] / 2, widths[k]) for k in range(n)]
        width = min(w.lane_limit(lane), w.width / n) if n == total else w.width / n
        return [((n / 2 - k - 0.5) * width, width) for k in range(n)]
    forward, backward = side_lanes(w)
    _, half = centre_lane(w)
    n = count or (forward if direction > 0 else backward)
    widths = lane_widths(w, direction)
    out = []
    if widths and len(widths) == n:
        # De izquierda a derecha de quien avanza; con tránsito por la derecha, la primera es la más cercana al eje.
        order = widths if driving_right else widths[::-1]
        inner = half
        spots = []
        for wide in order:
            spots.append((inner + wide / 2, wide))
            inner += wide
        if not driving_right:
            spots = spots[::-1]
        for dist, wide in spots:
            own = -dist if driving_right else dist
            out.append((own * direction, wide))
        return out
    width = min(lane, (w.width / 2 - half) / n)
    for k in range(n):
        own = -(half + (k + 0.5) * width) if driving_right else half + (n - k - 0.5) * width  # en el marco de quien avanza
        out.append((own * direction, width))
    return out


def apply_lane_tags(w: Way, rules: dict, driving_right: bool, built=None) -> None:
    """Franjas laterales de la vía según OSM: ciclovía y estacionamiento. Ensanchan la calzada solo si caben."""
    tags = w.feature.tags
    if w.unpaved or bridges.is_bridge(tags) or w.highway in ("motorway", "motorway_link", "trunk_link", "track", "busway"):
        return
    cycle = roadmarks.cycle_sides(tags, w.oneway, driving_right)
    parking = roadmarks.parking_sides(tags)
    for name, sign in (("left", 1.0), ("right", -1.0)):
        extra = float(rules["cycleways"]["lane_width"]) if cycle[name] == "lane" else 0.0
        if parking[name]:
            extra += float(rules["parking"][parking[name]])
        track = float(rules["cycleways"]["track_width"]) if cycle[name] == "track" else 0.0
        if extra + track <= 0:
            continue
        # Contra una fachada no hay dónde: ese lado queda como estaba.
        strip = _band(w.line, sign * w.width / 2, sign * (w.width / 2 + extra + track))
        if strip.is_empty or (built is not None and len(built.query(strip, predicate="intersects"))):
            continue
        if cycle[name]:
            w.cycle[name] = cycle[name]
        if parking[name]:
            w.parking[name] = parking[name]
        if sign > 0:
            w.extra_left, w.track_left = extra, track
        else:
            w.extra_right, w.track_right = extra, track


NO_PARKING = {"no", "no_parking", "no_standing"}
NO_STOPPING = {"no_stopping"}


def parking_ban(tags: dict, side: str) -> str:
    """``no_parking``, ``no_stopping`` o ``""``: lo que OSM dice del estacionamiento a un lado de la vía."""
    keys = (f"parking:{side}", "parking:both", f"parking:{side}:restriction", "parking:both:restriction", f"parking:lane:{side}",
            "parking:lane:both", f"parking:condition:{side}", "parking:condition:both")  # fmt: skip
    values = {str(tags.get(k, "")).lower() for k in keys}
    if values & NO_STOPPING:
        return "no_stopping"
    return "no_parking" if values & NO_PARKING else ""


def more_signs(roads: list, crossings: list, junctions: dict, spot, free, right_side: float, offset: float) -> list:
    """Señales que salen de la forma de las calles: no entrar al final de una vía de sentido único, rotonda al llegar
    a una, cruce peatonal antes de un paso sin semáforo y no estacionar donde OSM lo prohíbe. Filas como las de
    ``Streets.signs``: (x, y, giro, tipo, texto)."""
    out: list = []
    placed: list = []

    def add(w: Way, at: float, direction: int, kind: str, text: str = "", spacing: float = 25.0) -> None:
        length = w.line.length
        if not 1.0 < at < length - 1.0:
            return
        side = right_side * direction
        x, y, tx, ty = spot(w, at, side * (w.edge(side) + offset), direction)
        if not free(x, y):
            return
        if any(k == kind and math.hypot(x - px, y - py) < spacing and tx * qx + ty * qy > 0 for px, py, qx, qy, k in placed):
            return
        placed.append((x, y, tx, ty, kind))
        out.append((x, y, math.atan2(ty, tx), kind, text))

    ring = set()
    for w in roads:
        if w.feature.tags.get("junction") in ("roundabout", "circular"):
            ring.update((round(x, 2), round(y, 2)) for x, y in w.line.coords)
    for w in roads:
        if w.unpaved or w.highway in ("track", "path", "footway"):
            continue
        tags, length = w.feature.tags, w.line.length
        ends = [(round(x, 2), round(y, 2)) for x, y in (w.line.coords[0], w.line.coords[-1])]
        on_ring = tags.get("junction") in ("roundabout", "circular")
        # No entrar: en la salida de una vía de sentido único que llega a un cruce, mirando a quien entraría.
        if w.oneway and not on_ring and "link" not in w.highway and w.highway not in ("motorway", "trunk") and length > 12.0:
            forward = -1 if tags.get("oneway") == "-1" else 1
            exit_end = ends[1] if forward > 0 else ends[0]
            if exit_end in junctions:
                add(w, length - 3.0 if forward > 0 else 3.0, -forward, "no_entry")
        # Rotonda: en cada vía que llega a una, antes de entrar.
        if not on_ring and ring and length > 25.0:
            for end, direction in ((ends[1], 1), (ends[0], -1)):
                if end in ring and (not w.oneway or direction == (-1 if tags.get("oneway") == "-1" else 1)):
                    add(w, length - 18.0 if direction > 0 else 18.0, direction, "roundabout", "" if right_side < 0 else "cw", 40.0)
        # No estacionar / no detenerse, al comienzo de la cuadra, del lado que dice OSM.
        if length > 30.0 and w.highway not in ("motorway", "trunk", "motorway_link", "trunk_link"):
            for name, sign in (("left", 1.0), ("right", -1.0)):
                ban = parking_ban(tags, name)
                if not ban:
                    continue
                direction = int(sign * right_side) if not w.oneway else (-1 if tags.get("oneway") == "-1" else 1)
                if not w.oneway and sign != right_side * direction:
                    continue
                add(w, 10.0 if direction > 0 else length - 10.0, direction, ban, "", 60.0)
    # Cruce peatonal: a unos 30 m antes de cada paso sin semáforo, en los dos sentidos.
    for w, at in crossings:
        if w.highway in ("residential", "living_street", "service"):
            continue
        for direction in (1,) if w.oneway else (1, -1):
            add(w, at - 30.0 * direction if w.line.length > 70.0 else at - 4.0 * direction, direction, "crossing", "", 60.0)
    return out


def crosswalk_style(tags: dict, marks: dict, style: dict, signalised: bool) -> str:
    """Estilo de un paso peatonal: lo que diga ``crossing:markings`` o, si no, la regla del país."""
    tagged = tags.get("crossing:markings", "")
    for prefix, kind in (("zebra", "zebra"), ("ladder", "ladder"), ("lines", "lines"), ("dashes", "dashes"), ("dots", "dashes")):
        if tagged.startswith(prefix):
            return kind
    if tagged in ("surface", "pictograms", "rainbow"):
        return "none"
    key = "crosswalk_style_signals" if signalised else "crosswalk_style"
    if marks.get(key, "auto") != "auto":
        return marks[key]
    return style.get("crosswalk_signals" if signalised else "crosswalk", "zebra")


def crosswalk(kind: str, width: float, depth: float, stripe: float, gap: float) -> list[Polygon]:
    """Pintura de un paso peatonal en el marco local: ``x`` a lo ancho de la calzada, ``y`` a lo largo."""
    shapes = []
    half = width / 2 - 0.2
    if kind in ("zebra", "ladder"):
        count = max(2, int((width - 0.4) // (stripe + gap)))
        span = count * (stripe + gap) - gap
        for k in range(count):
            across = -span / 2 + k * (stripe + gap)
            shapes.append(shapely.box(across, -depth / 2, across + stripe, depth / 2))
    if kind in ("lines", "ladder"):
        shapes += [shapely.box(-half, sign * depth / 2 - 0.15, half, sign * depth / 2 + 0.15) for sign in (-1.0, 1.0)]
    if kind == "dashes":
        for sign in (-1.0, 1.0):
            shapes += [shapely.box(x, sign * depth / 2 - 0.1, min(half, x + 0.5), sign * depth / 2 + 0.1) for x in np.arange(-half, half - 0.2, 1.0)]
    return shapes


def median_areas(roads: list[Way], carriage, max_width: float, built=None):
    """Bandejones centrales: el espacio entre dos calzadas de un sentido que corren paralelas y cerca.

    No depende de nombres ni de etiquetas: basta que las dos vías vayan lado a lado (en sentidos opuestos
    o en el mismo) con una separación entre bordes de hasta ``max_width`` metros.
    """
    ways = [
        w
        for w in roads
        if w.oneway and not w.unpaved and w.line is not None and "link" not in w.highway and w.highway not in ("service", "track")
        and w.feature.tags.get("junction") not in ("roundabout", "circular")
    ]  # fmt: skip
    if len(ways) < 2:
        return Polygon()
    tree = shapely.STRtree([w.line for w in ways])
    quads = []
    for i, a in enumerate(ways):
        xy = np.asarray(a.line.segmentize(6.0).coords)
        tangent = np.gradient(xy, axis=0)
        tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
        near = [j for j in tree.query(a.line.buffer(max_width + a.width + 12.0), predicate="intersects") if j != i]
        if not near:
            continue
        points = shapely.points(xy)
        hits: list[tuple[int, np.ndarray] | None] = [None] * len(xy)
        best = np.full(len(xy), np.inf)
        for j in near:
            b = ways[int(j)]
            along = shapely.line_locate_point(b.line, points)
            foot = shapely.get_coordinates(shapely.line_interpolate_point(b.line, along))
            reach = foot - xy
            distance = np.linalg.norm(reach, axis=1)
            gap = distance - a.width / 2 - b.width / 2
            for k in np.flatnonzero((gap >= 0.6) & (gap <= max_width) & (gap < best)):
                tb = _direction(b.line, float(along[k]))
                if abs(tangent[k, 0] * tb[0] + tangent[k, 1] * tb[1]) < 0.8:
                    continue
                if abs(reach[k] @ tangent[k]) > 0.35 * distance[k]:
                    continue  # el punto más cercano no está al frente: es la punta de la otra vía
                best[k] = gap[k]
                hits[k] = (int(j), foot[k])
        for k in range(len(xy) - 1):
            if hits[k] is None or hits[k + 1] is None or hits[k][0] != hits[k + 1][0]:
                continue
            quad = Polygon([xy[k], xy[k + 1], hits[k + 1][1], hits[k][1]])
            if quad.is_valid and quad.area > 0.5:
                quads.append(quad)
    if not quads:
        return Polygon()
    region = layers.robust_union(quads).buffer(0.6, quad_segs=2).buffer(-0.6, quad_segs=2).difference(carriage)
    region = region.buffer(-0.3, quad_segs=2).buffer(0.3, quad_segs=2)
    pieces = [p for p in layers.polygons_of(region) if p.area > 6.0 and not (built is not None and len(built.query(p, predicate="intersects")))]
    return unary_union(pieces) if pieces else Polygon()


def build_streets(
    features: list[Feature],
    hf: HeightField,
    area,
    rules: dict,
    footprints: list,
    water,
    cell: float,
    urban: bool = True,
    looks_unpaved=None,
    reserved=None,
    holes=None,
    sign_nodes=None,
    road_mask=None,
) -> Streets:
    """Calles completas. ``reserved`` es suelo que ocupa otra cosa (la faja del tranvía): ahí no va vereda ni bandejón.
    ``holes`` es suelo que se cava (la zanja de una boca de túnel): ahí no se pavimenta nada.
    ``sign_nodes`` son los nodos ``traffic_sign`` de OSM (ver ``signage.fetch_signs``)."""
    result = Streets()
    bounds = area.bounds
    style = country_style(rules)
    driving_right = rules.get("driving_side", "right") != "left"
    right_side = -1.0 if driving_right else 1.0  # lado por el que se conduce, como signo de la distancia al eje
    built_tree = shapely.STRtree(footprints) if footprints else None
    built_geom = unary_union(footprints) if footprints else Polygon()
    ways = [w for w in (classify_way(f, rules) for f in features if f.kind == "road") if w is not None]
    from .regional_trees import fit_estimated_widths
    roads = [w for w in ways if w.kind == "road"]
    fit_estimated_widths(roads, features)
    for w in roads:
        apply_context(w, urban, looks_unpaved)
        apply_lane_tags(w, rules, driving_right, built_tree)
    paths = [w for w in ways if w.kind == "path"]
    result.count = len(ways)
    curb = float(rules["sidewalk"]["curb_height"])
    # ---- puentes: salen de la lista de vías a nivel, junto con el tramo de calle que les sirve de rampa
    # Los túneles ya salvan el cruce por debajo. No elevar además la calle sobre ellos.
    rails = [f.geom for f in features if f.kind == "rail" and not bridges.is_bridge(f.tags)
             and f.tags.get("tunnel") in (None, "no") and f.tags.get("location") != "underground"]
    spans = bridges.plan(roads, paths, hf, area, rails, water, ROAD_OFFSET)
    on_span = {id(w) for span in spans for w in span.ways}
    roads = [w for w in roads if id(w) not in on_span and w.line is not None]
    paths = [w for w in paths if id(w) not in on_span and w.line is not None]
    street_curves.smooth(roads + paths, features, float(rules.get("curve_limit", .8)))
    result.ways = roads
    result.spans = spans
    result.decks = unary_union([span.footprint() for span in spans]) if spans else Polygon()
    sidewalk_top = ROAD_OFFSET + curb
    result._sidewalk_top = sidewalk_top
    marks = rules["markings"]

    def widened(group: list[Way]) -> list:
        return [_band(w.line, s * (w.width / 2 - 0.1), s * w.edge(s)) for w in group for s in (1.0, -1.0) if w.edge(s) > w.width / 2]

    carriage = layers.buffer_lines([(w.line, w.width) for w in roads], area)
    ramps = [span.footprint(approaches_only=True) for span in spans if span.kind == "road"]
    transitions, walk_transitions = street_curves.tapers(roads, features)
    if transitions:
        # Only the new fill must respect these exclusions. The tagged road
        # itself can legitimately run across a rail reservation or a ford.
        excluded = unary_union([g for g in (built_geom, water, reserved) if g is not None])
        if not excluded.is_empty:
            transitions = [p.difference(excluded) for p in transitions]
    more = transitions + [r for r in ramps if not r.is_empty] + widened(roads)
    if more:
        carriage = unary_union([carriage, *more]).intersection(area)
    result.carriage = carriage
    result._hf = hf
    if spans and not carriage.is_empty:
        result._near_ground = carriage.buffer(3.0, quad_segs=2)

    def free(x: float, y: float) -> bool:
        p = Point(x, y)
        return area.contains(p) and not carriage.contains(p) and not built_geom.contains(p)

    # ---- bandejones, ciclovías segregadas y veredas: franja a cada lado, menos la calzada, los edificios y el agua
    blocked = [carriage]
    if footprints:
        gap = float(rules["sidewalk"]["building_gap"])
        blocked.append(built_geom.buffer(gap) if gap > 0 else built_geom)
    if water is not None and not water.is_empty:
        blocked.append(water)
    if reserved is not None and not reserved.is_empty:
        blocked.append(reserved)
    blocked = unary_union(blocked)
    medians = Polygon()
    if rules["medians"]["enabled"]:
        medians = median_areas(roads, carriage, float(rules["medians"]["max_width"]), built_tree).intersection(area).difference(blocked)
    grass = medians.buffer(-float(rules["medians"]["grass_from"]) / 2, quad_segs=2).buffer(float(rules["medians"]["grass_from"]) / 2, quad_segs=2)
    grass = unary_union([p for p in layers.polygons_of(grass.intersection(medians)) if p.area > 4.0])
    result.medians = medians
    tracks = [_band(w.line, s * w.edge(s), s * (w.edge(s) + t)) for w in roads for s, t in ((1.0, w.track_left), (-1.0, w.track_right)) if t > 0]
    tracks = unary_union(tracks).intersection(area).difference(blocked) if tracks else Polygon()
    # Explicit OSM sidewalks coexist with rule-based sidewalks. Union once
    # before clipping so mapped paths aren't lost when sidewalk=separate.
    strips = walk_transitions
    mapped_walks = []
    for f in features:
        if (f.kind == "road" and f.tags.get("highway") == "footway" and f.tags.get("footway") == "sidewalk"
                and f.tags.get("surface") not in UNPAVED and not bridges.is_bridge(f.tags)
                and f.tags.get("layer", "0") == "0" and f.tags.get("tunnel", "no") == "no"
                and f.tags.get("covered") != "yes"):
            width = parse_length(f.tags.get("width")) or rules["paths"].get("footway", 2.)
            mapped_walks.append(Way(f, f.geom, "path", "footway", min(6., max(.8, width)), 0, False, 0., 0., {}))
    if mapped_walks:
        street_curves.smooth(mapped_walks, features, float(rules.get("curve_limit", .8)))
        strips.extend(street_finish.cycle_refuges(roads, paths, mapped_walks, urban))
        strips.extend(w.line.buffer(w.width / 2, quad_segs=6) for w in mapped_walks)
    for w in roads:
        if w.sidewalk_left > 0:
            strips.append(w.line.buffer(w.edge(1.0) + w.track_left + w.sidewalk_left, single_sided=True, join_style="round", quad_segs=3))
        if w.sidewalk_right > 0:
            strips.append(w.line.buffer(-(w.edge(-1.0) + w.track_right + w.sidewalk_right), single_sided=True, join_style="round", quad_segs=3))
    sidewalks = Polygon()
    if strips or not medians.is_empty:
        # Cerrar las rendijas entre tramos antes de recortar. El bandejón angosto y la solera del ancho son vereda.
        merged = unary_union(strips).buffer(0.4, quad_segs=2).buffer(-0.4, quad_segs=2) if strips else Polygon()
        # El alisado se hace con un metro de sobra y se recorta después: así no redondea las esquinas contra el borde
        # del mapa, y lo que se agregue más tarde al otro lado calza sin muescas.
        wide = area.buffer(1.0, join_style="mitre")
        sidewalks = unary_union([merged.intersection(wide).difference(blocked), medians]).difference(unary_union([grass, tracks]))
        sidewalks = unary_union([p for p in layers.polygons_of(sidewalks.buffer(-0.25).buffer(0.25, quad_segs=2)) if p.area > 3.0])
        if not sidewalks.is_empty:
            # El recorte puede dejar líneas sueltas en el borde: solo valen las superficies.
            sidewalks = unary_union(layers.polygons_of(sidewalks.intersection(area))).difference(unary_union([carriage, grass, tracks]))

    # ---- cruces y pasos peatonales
    junctions = junction_points(roads)
    clear = float(marks["junction_clearance"])
    crossings = [f for f in features if f.kind == "crossing" and f.tags.get("crossing") not in ("no", "unmarked") and f.tags.get("crossing:markings") != "no"]
    zones = [Point(x, y).buffer(width / 2 + clear, quad_segs=3) for (x, y), width in junctions.items()]
    tree = shapely.STRtree([w.line for w in roads]) if roads else None
    white, yellow = [], []  # pintura, por color
    tinted: dict[tuple, list] = {}  # pavimento de color (ciclovías, pistas de bus): color -> franjas a nivel de calzada
    depth = float(marks["crosswalk_depth"])
    stripe, stripe_gap = float(marks["crosswalk_stripe"]), float(marks["crosswalk_gap"])
    cross_at: dict[int, list[float]] = {}  # pasos peatonales de cada vía, en metros desde su inicio
    signalised = []  # pasos con semáforo: (nodo, vía)
    warned = []  # pasos sin semáforo: (vía, metros desde su inicio), llevan señal de cruce peatonal
    notches = result._drops
    ramp_rule = rules["kerb_ramps"]
    for node in crossings:
        if tree is None:
            break
        index = int(tree.nearest(node.geom))
        way = roads[index]
        if way.line.distance(node.geom) > 1.0 or way.unpaved or way.highway in ("motorway", "trunk", "service", "track"):
            continue
        with_signals = node.tags.get("crossing") == "traffic_signals" or node.tags.get("crossing:signals") == "yes"
        kind = crosswalk_style(node.tags, marks, style, with_signals)
        at = way.line.project(node.geom)
        dx, dy = _direction(way.line, at)
        centre = way.line.interpolate(at)
        if with_signals:
            signalised.append((node, way))
        if kind == "none":
            continue
        # El paso cubre toda la calzada, con sus franjas de estacionamiento o ciclovía.
        shift = (way.extra_left - way.extra_right) / 2
        cx, cy = centre.x - dy * shift, centre.y + dx * shift
        shapes = [roadmarks.place(s, cx, cy, dx, dy) for s in crosswalk(kind, way.edge(1.0) + way.edge(-1.0), depth, stripe, stripe_gap)]
        (yellow if style.get("crosswalk_colour") == "yellow" else white).extend(shapes)
        if area.contains(centre) and any(area.contains(shape) for shape in shapes):
            half_width = (way.edge(1.0) + way.edge(-1.0)) / 2
            ends = [(cx - dy * sign * half_width, cy + dx * sign * half_width) for sign in (1, -1)]
            result.crosswalks.append((int(way.feature.osm_id), centre.x, centre.y, cx, cy, ends,
                                      math.atan2(dy, dx), kind, depth, with_signals))
        cross_at.setdefault(id(way), []).append(at)
        if not with_signals:
            warned.append((way, at))
        zones.append(centre.buffer(depth / 2 + 1.0, quad_segs=3))
        if ramp_rule["enabled"] and node.tags.get("kerb") not in ("raised", "rolled"):
            half, deep = min(float(ramp_rule["width"]), depth) / 2, float(ramp_rule["depth"])
            for sign, walk, track in ((1.0, way.sidewalk_left, way.track_left), (-1.0, way.sidewalk_right, way.track_right)):
                if walk < deep + 0.3 or track > 0:
                    continue
                lx, ly, edge = -dy * sign, dx * sign, way.edge(sign)
                corner = lambda along, out: (centre.x + dx * along + lx * out, centre.y + dy * along + ly * out)
                if not sidewalks.contains(Point(corner(0.0, edge + deep * 0.6))):
                    continue
                # The central plane meets the carriage flush. Side wings
                # return to walk level without a vertical step across the ramp.
                if min(half, deep) <= 0:
                    continue
                a, b = corner(-half, edge), corner(half, edge)
                c, d = corner(half, edge + deep), corner(-half, edge + deep)
                flare = min(.65, deep / 2)
                for pts, grad in (
                    ([a, b, c, d], (lx / deep, ly / deep)),
                    ([a, d, corner(-half - flare, edge)], (-dx / flare, -dy / flare)),
                    ([b, c, corner(half + flare, edge)], (dx / flare, dy / flare)),
                ):
                    # On each wing height varies along both local axes.
                    if len(pts) == 3:
                        grad = (grad[0] + lx / deep, grad[1] + ly / deep)
                    zone = Polygon(pts).intersection(sidewalks)
                    if holes is not None and not holes.is_empty:
                        zone = zone.difference(holes)
                    if zone.area > 1e-5:
                        notches.append((zone, pts[0], grad))
    if notches:
        # Nearby or duplicate crossing nodes may request the same patch.
        tree_drops = shapely.STRtree([n[0] for n in notches])
        unique = []
        for i, (zone, anchor, gradient) in enumerate(notches):
            previous = [notches[j][0] for j in tree_drops.query(zone) if j < i]
            if previous:
                zone = zone.difference(unary_union(previous))
            if zone.area > 1e-5:
                unique.append((zone, anchor, gradient))
        notches = result._drops = unique
    drops = unary_union([n[0] for n in notches])
    if not drops.is_empty:
        sidewalks = sidewalks.difference(drops)
    result.sidewalks = sidewalks
    result._raised = unary_union([sidewalks, grass, tracks, drops])
    no_paint = unary_union(zones) if zones else Polygon()

    line_width = float(marks["line_width"])
    lane = float(rules["lane_width"])
    paint_yellow = [float(c) for c in marks["yellow"]]
    centre_yellow = (style.get("centre") if marks["centre_colour"] == "auto" else marks["centre_colour"]) == "yellow"

    def stroke(into: list, w: Way, distance: float, dash: float, gap: float, width: float) -> None:
        """Línea pintada paralela al eje de la vía, sin entrar a los cruces."""
        for part in _lines(w.line.intersection(area)):
            for shifted in _offset(part, distance):
                for visible in _lines(shifted.difference(no_paint) if not no_paint.is_empty else shifted):
                    into += stripe_pieces(visible, dash, gap, width, phase=1.0)

    def spot(w: Way, at: float, lateral: float, direction: int):
        """Punto a ``lateral`` metros a la izquierda del eje, con el rumbo de quien avanza en ``direction``."""
        dx, dy = _direction(w.line, at)
        p = w.line.interpolate(at)
        return p.x - dy * lateral, p.y + dx * lateral, dx * direction, dy * direction

    def paintable(x: float, y: float) -> bool:
        return area.contains(Point(x, y)) and not no_paint.contains(Point(x, y))

    # ---- líneas de detención: semáforos, PARE y CEDA EL PASO
    hold: dict[tuple[int, int], float] = {}  # (vía, sentido) -> dónde se detiene quien llega
    waits: list = []  # (vía, distancia, sentido, desde, hasta): donde esperan los autos (goteo y huellas, ``pavement``)
    stop_width, stop_back = float(marks["stop_line_width"]), float(marks["stop_line_setback"])
    sign_rule = rules["signs"]
    controls = [(f, None) for f in features if f.kind in ("traffic_signals", "stop", "give_way") and area.contains(f.geom)] + signalised
    if sign_rule["enabled"] and sign_rule.get("implied", "stop") not in (False, "none", "no"):
        controls += signage.implied_controls(roads, junctions, controls, sign_rule, stop_back)  # sin control en OSM: regla plausible
    for node, only in controls:
        if tree is None:
            break
        key = (round(node.geom.x, 2), round(node.geom.y, 2))
        here = [only] if only is not None else [roads[int(i)] for i in tree.query(node.geom.buffer(0.5), predicate="intersects")]
        here = [w for w in here if not w.unpaved and (w.highway not in ("service", "track") or len(here) == 1)]
        here = signage.minor_entries(node, here, key in junctions)  # PARE dibujado en el cruce: solo la entrada menor
        for w in here:
            length = w.line.length
            at = w.line.project(node.geom)
            ends = list(w.line.coords)
            if key in junctions:
                setback = max((o.width for o in here if o is not w), default=w.width) / 2 + stop_back
                arrivals = ([(1, at - setback)] if at > 0.5 else []) + ([(-1, at + setback)] if not w.oneway and at < length - 0.5 else [])
            else:
                want = node.tags.get("traffic_signals:direction") or node.tags.get("direction") or ""
                # Sin etiqueta, el control mira a quien va hacia el cruce más cercano.
                ahead = {1: length - at if (round(ends[-1][0], 2), round(ends[-1][1], 2)) in junctions else math.inf,
                         -1: at if (round(ends[0][0], 2), round(ends[0][1], 2)) in junctions else math.inf}  # fmt: skip
                if w.oneway:
                    directions = [1]
                elif want in ("forward", "backward"):
                    directions = [1 if want == "forward" else -1]
                elif min(ahead.values()) < 50.0:
                    directions = [min(ahead, key=ahead.get)]
                elif node.kind in ("stop", "give_way"):
                    directions = [1 if length - at <= at else -1]
                else:
                    directions = [1, -1]  # semáforo peatonal a mitad de cuadra: detiene a los dos sentidos
                arrivals = [(d, at) for d in directions]
            for direction, s in arrivals:
                for c in cross_at.get(id(w), []):
                    if -(depth / 2 + 2.0) <= (c - s) * direction <= depth / 2 + 6.0:
                        s = c - direction * (depth / 2 + stop_back)  # la línea va antes del paso peatonal
                if not 1.0 < s < length - 1.0 or (w.highway in ("motorway", "trunk") and node.kind != "traffic_signals"):
                    continue
                if abs(hold.get((id(w), direction), math.inf) - s) < 8.0:
                    continue  # ya hay una línea ahí (semáforo del cruce y de su paso peatonal)
                side = right_side * direction
                low, high = (-w.width / 2 + 0.15, w.width / 2 - 0.15) if w.oneway else sorted((side * 0.1, side * (w.width / 2 - 0.15)))
                x, y, dx, dy = spot(w, s, 0.0, 1)
                if node.kind == "give_way":
                    shapes = [shapely.box(-min(high, a + 0.5), -stop_width / 2, -a, stop_width / 2) for a in np.arange(low, high - 0.2, 1.0)]
                else:
                    shapes = [shapely.box(-high, -stop_width / 2, -low, stop_width / 2)]
                white.extend(roadmarks.place(shape, x, y, dx, dy) for shape in shapes)
                hold[(id(w), direction)] = s
                waits.append((w, s, direction, low, high))
                control = node.kind if node.kind in ("stop", "give_way") else "traffic_signals"
                result.stop_lines.append((int(w.feature.osm_id), control, x, y, dx * direction, dy * direction,
                                          node.geom.x, node.geom.y))
                if node.kind in ("stop", "give_way") and sign_rule["enabled"]:
                    px, py, tx, ty = spot(w, s, side * (w.edge(side) + float(sign_rule["offset"])), direction)
                    if area.contains(Point(px, py)) and not built_geom.contains(Point(px, py)):
                        result.signs.append((px, py, math.atan2(ty, tx), node.kind, ""))

    # ---- líneas de pista, franjas laterales y símbolos
    cycle_rule, bus_rule, park_rule = rules["cycleways"], rules["bus_lanes"], rules["parking"]

    def surface_colour(choice: str, fallback: str):
        name = fallback if choice == "auto" else choice
        return tuple(float(c) for c in cycle_rule["colours"][name]) if name in cycle_rule["colours"] else None

    cycle_colour = surface_colour(cycle_rule["colour"], style.get("cycle", "none"))
    bus_colour = surface_colour(bus_rule["colour"], style.get("bus", "none"))
    bike = roadmarks.bicycle(min(1.3, float(cycle_rule["lane_width"]) - 0.3))
    bus_text = roadmarks.text(str(bus_rule["text"]))
    for w in roads:
        if w.unpaved:
            continue
        length = w.line.length
        if bus_colour and w.highway == "busway":
            tinted.setdefault(bus_colour, []).append(w.line.buffer(w.width / 2, cap_style="flat", quad_segs=3))
        # Reserve each bus boundary once, even between adjacent designated
        # lanes. A continuous separator replaces the ordinary dashed stroke.
        bus_slots = []
        borders = set()
        for direction in (1,) if w.oneway else (1, -1):
            layout = lane_layout(w, direction, driving_right, lane)
            for index in sorted(set(roadmarks.bus_lanes(w.feature.tags, direction, w.oneway, len(layout), driving_right))):
                offset, wide = layout[index]
                bus_slots.append((direction, offset, wide))
                for border in (offset - wide / 2, offset + wide / 2):
                    if abs(abs(border) - w.width / 2) > 0.3 + 1e-6:
                        borders.add(round(border, 6))
        for distance, solid, centre in paint_lines(w, marks, lane):
            if round(distance, 6) in borders:
                if not centre:
                    continue
                borders.discard(round(distance, 6))
            into = yellow if centre_yellow and centre and not w.oneway else white
            stroke(into, w, distance, float(marks["dash"]), 0.0 if solid else float(marks["gap"]), line_width)
        for border in sorted(borders):
            stroke(white, w, border, 3.0, 0.0, float(bus_rule["line_width"]))
        for name, sign in (("left", 1.0), ("right", -1.0)):
            inner = w.width / 2
            direction = 1 if w.oneway or sign == right_side else -1
            if w.cycle.get(name) == "lane":
                wide = float(cycle_rule["lane_width"])
                stroke(white, w, sign * inner, 3.0, 0.0, line_width)
                if cycle_colour:
                    tinted.setdefault(cycle_colour, []).append(_band(w.line, sign * inner, sign * (inner + wide)))
                for at in np.arange(8.0, length - 4.0, float(cycle_rule["symbol_every"])):
                    x, y, tx, ty = spot(w, float(at) if direction > 0 else length - float(at), sign * (inner + wide / 2), direction)
                    if paintable(x, y):
                        white.append(roadmarks.place(bike, x, y, tx, ty))
                inner += wide
            if w.parking.get(name):
                kind = w.parking[name]
                deep = float(park_rule[kind])
                bay = float(park_rule["bay_parallel" if kind == "parallel" else "bay_other"])
                slant = deep * 0.6 if kind == "diagonal" else 0.0
                stroke(white, w, sign * inner, 1.0, 1.5, 0.1)
                for at in np.arange(6.0, length - 6.0 - slant, bay * (1.25 if slant else 1.0)):
                    ax, ay, _, _ = spot(w, float(at), sign * inner, 1)
                    bx, by, _, _ = spot(w, float(at) + slant, sign * (inner + deep - 0.15), 1)
                    if paintable(ax, ay) and area.contains(Point(bx, by)):
                        white.append(LineString([(ax, ay), (bx, by)]).buffer(0.05, cap_style="flat"))
                step = bay * (1.25 if slant else 1.0)
                for at in np.arange(6.0 + step / 2, length - 6.0 - slant - step / 2, step):
                    # Un auto por puesto: al medio de la franja, mirando como el tránsito de su lado (o hacia la vereda).
                    cx, cy, tx, ty = spot(w, float(at) + slant / 2, sign * (inner + deep / 2), direction)
                    if not paintable(cx, cy):
                        continue
                    yaw = float(np.arctan2(ty, tx))
                    if kind != "parallel":
                        yaw += sign * direction * (np.pi / 2 if kind == "perpendicular" else np.pi / 3)
                    result.parking_spots.append((float(cx), float(cy), yaw))
        for direction, offset, wide in bus_slots:
            if bus_colour:
                band = _band(w.line, offset - wide / 2 + 0.1, offset + wide / 2 - 0.1)
                tinted.setdefault(bus_colour, []).append(band)
            if not bus_text.is_empty:
                for at in np.arange(10.0, length - 6.0, float(bus_rule["text_every"])):
                    x, y, tx, ty = spot(w, float(at) if direction > 0 else length - float(at), offset, direction)
                    if paintable(x, y) and paintable(x + tx * 3.0, y + ty * 3.0):
                        white.append(roadmarks.place(bus_text, x, y, tx, ty))
    # ---- flechas de viraje, antes de la línea de detención o del cruce
    if marks["arrows"]:
        arrow_length, arrow_back = float(marks["arrow_length"]), float(marks["arrow_setback"])
        for w in roads:
            length = w.line.length
            if w.unpaved or length < 14.0:
                continue
            ends = list(w.line.coords)
            for direction in (1,) if w.oneway else (1, -1):
                moves = roadmarks.turn_lanes(w.feature.tags, direction, w.oneway)
                if not moves:
                    continue
                layout = lane_layout(w, direction, driving_right, lane, len(moves))
                stop = hold.get((id(w), direction))
                if stop is None:
                    end = ends[-1] if direction > 0 else ends[0]
                    back = junctions.get((round(end[0], 2), round(end[1], 2)), 0.0) / 2 + clear
                    stop = length - back if direction > 0 else back
                for repeat in range(2 if length > 70.0 else 1):
                    tail = stop - direction * (arrow_back + arrow_length + repeat * 30.0)
                    if not 1.0 < tail < length - 1.0:
                        break
                    for (offset, _), move in zip(layout, moves):
                        if move:
                            x, y, tx, ty = spot(w, tail, offset, direction)
                            if area.contains(Point(x, y)):
                                white.append(roadmarks.place(roadmarks.arrow(move, arrow_length), x, y, tx, ty))
            # Pista central de viraje: flechas de los dos sentidos, de a pares, cada 40 m.
            if centre_lane(w)[0] == "turn" and length > 40.0:
                shape = roadmarks.arrow({"left" if driving_right else "right"}, arrow_length)
                for at in np.arange(15.0, length - 15.0, 40.0):
                    for direction, shift in ((1, 1.0), (-1, -1.0)):  # espalda con espalda
                        x, y, tx, ty = spot(w, float(at) + shift, 0.0, direction)
                        if area.contains(Point(x, y)):
                            white.append(roadmarks.place(shape, x, y, tx, ty))

    # ---- mallas
    # A bench mask covers steep cuts only. Undulations elsewhere can
    # exceed the five-centimetre asphalt lift too.
    surface_mask = road_mask
    if np.ptp(hf.heights) > .025:
        surface_mask = np.broadcast_to(True, hf.heights.shape)

    def drape(mesh, geom, *args, **kwargs):
        if holes is not None and not holes.is_empty and not geom.is_empty:
            geom = geom.difference(holes)
        if mesh in (road_mesh, stone_mesh, slab_mesh, walk_mesh, median_mesh, gravel_mesh, colour_mesh, path_mesh):
            kwargs["conform"] = surface_mask
            kwargs["street"] = True
        layers.drape(mesh, geom, *args, **kwargs)

    road_mesh, walk_mesh, path_mesh, mark_mesh = MeshBuilder(), MeshBuilder(), MeshBuilder(), MeshBuilder()
    colour_mesh, median_mesh, gravel_mesh = MeshBuilder(), MeshBuilder(), MeshBuilder()
    stone_mesh, slab_mesh = MeshBuilder(), MeshBuilder()
    solid = [w for w in roads if not w.unpaved]
    paved = layers.buffer_lines([(w.line, w.width) for w in solid], area)
    extensions = transitions + widened(solid)
    if extensions:
        paved = unary_union([paved, *extensions]).intersection(area)
    asphalt = paved
    for colour, bands in tinted.items():
        zone = unary_union(bands).intersection(paved)
        if not zone.is_empty:
            paved = paved.difference(zone)
            drape(colour_mesh, zone, hf, bounds, cell, ROAD_OFFSET, 4.0, list(colour))
    stone, slabs, paved = street_finish.partitions(solid, paved, urban)
    drape(stone_mesh, stone, hf, bounds, cell, ROAD_OFFSET, 1.8, kind="paved")
    drape(slab_mesh, slabs, hf, bounds, cell, ROAD_OFFSET, 6., kind="paved")
    drape(road_mesh, paved, hf, bounds, cell, ROAD_OFFSET, 4.0, kind="paved")
    gravel = layers.buffer_lines([(w.line, w.width) for w in roads if w.unpaved], area)
    if not gravel.is_empty:
        drape(gravel_mesh, gravel.difference(asphalt) if not asphalt.is_empty else gravel, hf, bounds, cell, ROAD_OFFSET - 0.02, 3.0)
    if not sidewalks.is_empty:
        # Coping stones follow only the carriage-facing edge. Partition
        # the surface so the border does not fight the sidewalk for depth.
        coping = sidewalks.intersection(carriage.buffer(.19, quad_segs=2))
        drape(walk_mesh, sidewalks.difference(coping), hf, bounds, cell, sidewalk_top, 2.0, kind="paved")
        drape(walk_mesh, coping, hf, bounds, cell, sidewalk_top, 4., [.58, .56, .53], kind="paved")
        _add_curb(walk_mesh, sidewalks, hf, sidewalk_top, -0.15, cell)
    for zone, anchor, gradient in notches:
        for part in layers.polygons_of(zone, 1e-6):
            for piece in layers._surface_parts(part, hf, surface_mask):
                xy, idx = layers.triangulate(piece)
                if not len(idx):
                    continue
                t = np.clip((xy - anchor) @ gradient, 0., 1.)
                z = hf.sample(xy[:, 0], xy[:, 1]) + ROAD_OFFSET + curb * t
                walk_mesh.add(np.column_stack([xy, z]), layers.UP, idx, xy / 2., [.76, .72, .65])
    if not grass.is_empty:
        drape(median_mesh, grass, hf, bounds, cell, sidewalk_top, 3.0)
        _add_curb(walk_mesh, grass, hf, sidewalk_top, -0.15, cell)
    if not tracks.is_empty:
        drape(colour_mesh, tracks, hf, bounds, cell, sidewalk_top, 4.0, list(cycle_colour) if cycle_colour else [0.3, 0.3, 0.3])
        _add_curb(colour_mesh, tracks, hf, sidewalk_top, -0.15, cell)
    walkable = [w for w in paths if not (w.highway == "cycleway" and cycle_colour and cycle_rule["colour_paths"])]
    taken = unary_union([carriage, result._raised])
    # Senderos de tierra (ver ``mapgen.soil``): no van como baldosa; los dibuja ``scene`` con el suelo de tierra.
    earthen = [w for w in walkable if soil.is_trail(w.feature.tags, w.highway)] if rules.get("soil", {}).get("trails", True) else []
    trail_geom = layers.buffer_lines([(w.line, w.width * 0.8) for w in earthen], area).difference(taken) if earthen else Polygon()
    paths_geom = layers.buffer_lines([(w.line, w.width) for w in walkable if w not in earthen], area).difference(taken)
    plaza_mesh = MeshBuilder()
    plaza = plaza_areas(features, area).difference(unary_union([taken, built_geom]))
    if not plaza.is_empty:
        # Una plaza se pavimenta entera, no solo la franja de su contorno; y lleva guardas de otra piedra.
        paths_geom = unary_union([paths_geom, plaza])
        drape(plaza_mesh, plaza_bands(plaza), hf, bounds, cell, 0.095, 2.0, [0.62, 0.6, 0.57], kind="paved")
    drape(path_mesh, paths_geom, hf, bounds, cell, 0.09, 2.0, kind="paved")
    if len(walkable) < len(paths):
        riding = [w for w in paths if w not in walkable]
        path_paint: list = []
        cycle_geom = layers.buffer_lines([(w.line, w.width) for w in riding], area).difference(unary_union([taken, paths_geom]))
        paths_geom = unary_union([paths_geom, cycle_geom])
        # A mapped asphalt path need not be painted the country's default
        # colour. Explicit user colour overrides still win.
        plain = [(w.line, w.width) for w in riding if w.feature.tags.get("surface") == "asphalt"
                 and not w.feature.tags.get("colour") and cycle_rule["colour"] == "auto"]
        if plain:
            dark = cycle_geom.intersection(layers.buffer_lines(plain, area))
            drape(road_mesh, dark, hf, bounds, cell, .09, 4., kind="paved")
            coloured = cycle_geom.difference(dark)
        else:
            coloured = cycle_geom
        drape(colour_mesh, coloured, hf, bounds, cell, 0.09, 4.0, list(cycle_colour))
        for w in riding:
            # Eje segmentado en las ciclovías de doble sentido y un símbolo de bicicleta cada tanto.
            visible = _lines(w.line.intersection(area).difference(taken))
            if w.width >= 2.0 and w.feature.tags.get("oneway") != "yes":
                for part in visible:
                    path_paint += stripe_pieces(part, 1.0, 2.0, 0.08, phase=1.0)
            for at in np.arange(10.0, w.line.length - 4.0, float(cycle_rule["symbol_every"]) * 1.5):
                x, y, tx, ty = spot(w, float(at), right_side * w.width / 4 if w.width >= 2.0 else 0.0, 1)
                if area.contains(Point(x, y)) and not taken.contains(Point(x, y)):
                    path_paint.append(roadmarks.place(roadmarks.bicycle(min(1.0, w.width / 2 - 0.1)), x, y, tx, ty))
        _add_flat(mark_mesh, [paint_surface(path_paint, cycle_geom, holes)], hf, 0.11, conform=surface_mask)
    result.trails = trail_geom.difference(paths_geom) if not trail_geom.is_empty else trail_geom
    result.paths = unary_union([paths_geom, result.trails]) if not result.trails.is_empty else paths_geom
    yellow_geom = paint_surface(yellow, asphalt, holes)
    white_geom = paint_surface(white, asphalt, holes)
    if not yellow_geom.is_empty:
        white_geom = white_geom.difference(yellow_geom)
    _add_flat(mark_mesh, [white_geom], hf, ROAD_OFFSET + 0.02, conform=surface_mask)
    _add_flat(mark_mesh, [yellow_geom], hf, ROAD_OFFSET + 0.02, paint_yellow, conform=surface_mask)

    # ---- puentes: tablero, veredas, barandas, pilares y su pintura
    bridge_mesh = MeshBuilder()
    under = unary_union([w.line for w in roads] + rails) if roads or rails else None
    ramp_earth = MeshBuilder()
    others = [w.line.buffer(w.width / 2 + 0.5) for w in roads if w.line is not None and not w.line.is_empty]
    crowd = unary_union([*footprints, *others, *([water] if water is not None and not getattr(water, "is_empty", True) else [])]) if footprints or others else None
    bridges.build(spans, hf, curb, road_mesh, walk_mesh, bridge_mesh, under, ramp_earth, crowd)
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

    # ---- desgaste del pavimento: parches, zanjas, grietas, rodadas, tapas, sumideros y pintura gastada (``mapgen.pavement``)
    decal_mesh = MeshBuilder()
    if rules.get("decals", {}).get("enabled", True) and not carriage.is_empty:
        stops = [f.geom for f in features if f.kind == "bus_stop" and area.contains(f.geom)]
        lots = [(g.difference(built_geom) if footprints else g, f.tags, f.osm_id) for f in features
                if f.kind == "ground" and f.tags.get("amenity") == "parking" for g in getattr(f.geom, "geoms", [f.geom]) if g.geom_type == "Polygon"]
        wear = pavement.plan(roads, area, carriage, sidewalks, rules["decals"], white + yellow, no_paint, waits, stops, lots, driving_right)
        pavement.build(decal_mesh, wear, hf, ROAD_OFFSET, sidewalk_top)

    result.meshes = {
        "Decals": decal_mesh,
        "Roads": road_mesh, "RoadsUnpaved": gravel_mesh, "Sidewalks": walk_mesh, "Paths": path_mesh, "PlazaBands": plaza_mesh, "Markings": mark_mesh,
        "ColouredLanes": colour_mesh, "Medians": median_mesh, "Bridges": bridge_mesh, "RampEmbankments": ramp_earth,
    }  # fmt: skip

    for name, mesh in (("RoadsSetts", stone_mesh), ("RoadsSlabs", slab_mesh)):
        if not mesh.empty:
            result.meshes[name] = mesh

    # ---- mobiliario
    # Faroles de OSM con su forma, y los de la regla según la calle, su ancho y su barrio (ver ``mapgen.luminaires``).
    result.props["lamps"] = luminaires.plan(roads, paths, features, area, free, rules, medians, plaza, urban)

    street_trees = []
    tree_rule = rules["street_trees"]
    for w in roads:
        spacing = float(w.rule.get("trees", 0))
        if spacing > 0 and w.line.length > spacing:
            offset = w.width / 2 + float(tree_rule["offset"])
            street_trees += [p for p in _along(w, spacing, offset, alternate=False, phase=0.25) if free(p[0], p[1])]
    result.props["street_trees"] = street_trees[: int(tree_rule["max"])]

    signals = []
    light_nodes = [f for f in features if f.kind == "traffic_signals" and area.contains(f.geom)]
    # OSM also maps pedestrian lights as highway=crossing + crossing=traffic_signals.
    explicit = {(round(f.geom.x, 2), round(f.geom.y, 2)) for f in light_nodes}
    for node, way in signalised:
        key = (round(node.geom.x, 2), round(node.geom.y, 2))
        if key not in explicit and area.contains(node.geom):
            light_nodes.append(node)
            explicit.add(key)
    for node in light_nodes:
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
            # En una esquina el poste va antes del cruce, no en medio de la otra calle.
            setback = max((w.width for w in here if w is not way), default=0.0) / 2 + (1.5 if len(here) > 1 else 0.0)
            # Un poste por sentido que llega al nodo, al lado derecho de quien llega, con las luces de frente.
            arrivals = ([1.0] if at > 0.5 else []) + ([-1.0] if not way.oneway and at < way.line.length - 0.5 else [])
            for forward in arrivals:
                side = right_side * forward
                reach = way.edge(side) + 0.5
                x = node.geom.x - dy * reach * side - dx * forward * setback
                y = node.geom.y + dx * reach * side - dy * forward * setback
                if area.contains(Point(x, y)) and not built_geom.contains(Point(x, y)) and (len(here) > 1 or free(x, y)):
                    # Además del poste: el nodo del cruce y el rumbo de la calle, para agruparlos y darles fase.
                    # Flecha de viraje si alguna pista de quien llega solo dobla hacia el otro lado de la calzada.
                    far = "left" if driving_right else "right"
                    arrow = any(m == frozenset({far}) for m in roadmarks.turn_lanes(way.feature.tags, int(forward), way.oneway))
                    # Cabezal peatonal en los cruces de calles y donde hay un paso marcado cerca.
                    walk = len(here) > 1 or any(c.geom.distance(node.geom) < 15.0 for c in crossings)
                    signals.append((x, y, math.atan2(dy * forward, dx * forward), node.geom.x, node.geom.y, math.atan2(dy, dx), arrow, walk))
    result.props["traffic_lights"] = signals

    benches, shelters, bollards = [], [], []
    for f in features:
        if f.kind in ("hydrant", "planter"):
            x, y = f.geom.x, f.geom.y
            if free(x, y) and f.tags.get("location", "surface") == "surface":
                if f.kind == "hydrant":
                    key = "hydrant_aged" if f.tags.get("condition") == "poor" else "hydrant"
                else:
                    key = "planter_long" if (parse_length(f.tags.get("length")) or 0) >= 1.1 else "planter"
                yaw = math.radians(-float(parse_length(f.tags.get("direction")) or 0))
                result.props.setdefault(key, []).append((x, y, yaw))
            continue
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
                x, y = x - dy * (way.edge(right_side) + 1.2) * right_side, y + dx * (way.edge(right_side) + 1.2) * right_side
            # El frente del modelo (-y) mira a la calle.
            yaw = math.atan2(near.y - y, near.x - x) + math.pi / 2
        direction = parse_length(f.tags.get("direction")) if f.kind == "bench" else None
        if direction is not None:
            yaw = math.radians(-direction)
        if f.kind == "bench":
            benches.append((x, y, yaw))
        elif f.tags.get("shelter") != "no" and free(x, y):
            shelters.append((x, y, yaw))
        elif tree is not None and sign_rule["enabled"] and sign_rule.get("bus_stop_poles", True) and free(x, y):
            result.signs.append(signage.bus_pole(way, x, y, right_side))  # paradero sin refugio: poste con su placa
    result.props.update({"benches": benches, "bus_shelters": shelters, "bollards": bollards})

    # ---- velocidad máxima: una señal al entrar a cada tramo que la trae, sin repetir la misma de cerca
    if sign_rule["enabled"] and sign_rule["speed_limits"]:
        posted: list[tuple[float, float, float, float, str]] = []
        spacing = float(sign_rule["speed_spacing"])
        for w in sorted(roads, key=lambda w: -w.line.length):
            limit = roadmarks.max_speed(w.feature.tags)
            length = w.line.length
            if not limit or w.unpaved or length < 40.0 or "link" in w.highway or w.highway in ("service", "track", "living_street"):
                continue
            for direction in (1,) if w.oneway else (1, -1):
                side = right_side * direction
                x, y, tx, ty = spot(w, 12.0 if direction > 0 else length - 12.0, side * (w.edge(side) + float(sign_rule["offset"])), direction)
                # Una señal igual, cerca y mirando al mismo sentido, sobra.
                if not free(x, y) or any(text == limit and math.hypot(x - px, y - py) < spacing and tx * qx + ty * qy > 0 for px, py, qx, qy, text in posted):
                    continue
                posted.append((x, y, tx, ty, limit))
                result.signs.append((x, y, math.atan2(ty, tx), "speed", limit))
    if sign_rule["enabled"] and sign_rule.get("more", True):
        result.signs += more_signs(roads, warned, junctions, spot, free, right_side, float(sign_rule["offset"]))
    if sign_rule["enabled"]:
        offset = float(sign_rule["offset"])
        if sign_rule.get("one_way", True):
            result.signs += signage.one_way_signs(roads, junctions, spot, free, right_side, offset)
        if sign_nodes:
            from_osm = signage.osm_signs([n for n in sign_nodes if area.contains(n.geom)], roads, junctions, spot, free, right_side, offset)
            result.signs = from_osm + signage.without_repeats(result.signs, from_osm)  # lo de OSM manda y va primero
    result.signs = result.signs[: int(sign_rule["max"])]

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

    # ---- autos junto a la solera: fuera de esquinas, entradas y pasos; y donde no hay franja, según la regla
    result.parking_spots = curbside.street_spots(roads, features, junctions, rules, right_side, area, result.parking_spots)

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
