"""Puentes y pasos sobre nivel: tablero elevado, rampas de acceso, barandas y pilares.

Una vía con ``bridge=*`` no se apoya en el terreno. Su altura sale de tres cosas:

* los extremos, que quedan a nivel del suelo;
* el relieve: sobre una quebrada o un río encajonado el tablero va recto de orilla a orilla;
* lo que cruza por debajo: sobre otra calle o una vía férrea sube 5,5 m por nivel (``layer``),
  y sobre agua al menos 2 m.

La subida se reparte en una rampa de 7 % de pendiente. Si la calle que llega al puente no tiene
cruces cerca, la rampa empieza en ella (terraplén con muros); lo que falte se resuelve dentro del puente.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, substring, unary_union

from .gltf import MeshBuilder
from .terrain import HeightField

CLEARANCE = 5.5  # altura libre sobre una calle o vía férrea, por nivel
WATER_CLEARANCE = 2.0
WATER_MARGIN = 1.3  # mínimo sobre el agua en cualquier punto del puente
GRADE = 0.07  # pendiente de las rampas
SLOPE = 1.5  # talud de tierra de un acceso: metros hacia afuera por metro de alto
EARTH_MAX = 4.0  # más alto que esto, el acceso va entre muros
THICKNESS = 0.9  # espesor del tablero
PARAPET = 1.0  # alto de la baranda
LEDGE = 0.25  # ancho de la baranda
STEP = 4.0  # metros entre cortes del tablero
PILLAR_EVERY = 28.0
CONCRETE = [0.96, 0.95, 0.93]


@dataclass
class Span:
    """Un puente completo con sus accesos, muestreado a lo largo de su eje."""

    line: LineString
    kind: str  # road | path
    s: np.ndarray  # distancia a lo largo del eje
    xy: np.ndarray
    left: np.ndarray  # dirección hacia la izquierda del avance, por muestra
    z: np.ndarray  # altura de la calzada
    ground: np.ndarray  # terreno bajo el tablero
    lift: np.ndarray  # cuánto sube sobre el terreno por diseño
    on_bridge: np.ndarray  # True sobre el puente, False en los accesos
    half: np.ndarray  # medio ancho de la calzada
    walk_left: np.ndarray
    walk_right: np.ndarray
    inside: np.ndarray  # tramos (entre muestras consecutivas) dentro del área
    ways: list = field(default_factory=list)  # vías de puente que lo forman
    rise: float = 0.0
    # Tramos sin baranda por un lado (True por muestra): ahí sigue otro tablero pegado, como en un viaducto de varias vías.
    open_left: np.ndarray | None = None
    open_right: np.ndarray | None = None

    def height(self, x, y) -> np.ndarray:
        """Altura de la calzada en puntos cercanos al eje."""
        at = shapely.line_locate_point(self.line, shapely.points(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)))
        return np.interp(at, self.s, self.z)

    def footprint(self, bridge_only: bool = False, approaches_only: bool = False):
        reach = float((self.half + np.maximum(self.walk_left, self.walk_right)).max()) + LEDGE
        if not bridge_only and not approaches_only:
            return self.line.buffer(reach, cap_style="flat", quad_segs=3)
        on = np.flatnonzero(self.on_bridge)
        start, end = float(self.s[on[0]]), float(self.s[on[-1]])
        if bridge_only:
            return substring(self.line, start, end).buffer(reach, cap_style="flat", quad_segs=3)
        parts = [substring(self.line, a, b).buffer(reach, cap_style="flat", quad_segs=3) for a, b in ((0.0, start), (end, float(self.s[-1]))) if b - a > 0.5]
        return unary_union(parts) if parts else shapely.Polygon()


def is_bridge(tags: dict) -> bool:
    return tags.get("bridge") not in (None, "no")


def _key(point) -> tuple[float, float]:
    return (round(point[0], 2), round(point[1], 2))


def _layer(tags: dict) -> int:
    try:
        return int(min(3, max(1, float(tags.get("layer", "1")))))
    except ValueError:
        return 1


def _smooth(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _approach(end: tuple[float, float], ground: list, degree: dict, used: set, want: float):
    """Tramo de la calle que llega al extremo del puente y sirve de rampa: (vía, coordenadas desde el puente hacia afuera)."""
    if degree.get(_key(end), 0) != 2:
        return None
    for way in ground:
        if id(way) in used or way.kind != "road" or way.line is None:
            continue
        coords = list(way.line.coords)
        if _key(coords[0]) == _key(end):
            outward = coords
        elif _key(coords[-1]) == _key(end):
            outward = coords[::-1]
        else:
            continue
        # La rampa termina antes del primer cruce: ahí la calle tiene que estar a nivel.
        reach = 0.0
        for a, b in zip(outward[:-1], outward[1:]):
            reach += float(np.hypot(b[0] - a[0], b[1] - a[1]))
            if degree.get(_key(b), 0) >= 3 or reach >= want:
                break
        reach = min(reach, want)
        if reach < 8.0:
            return None
        full = LineString(outward)
        piece = substring(full, 0.0, reach)
        rest = substring(full, reach, full.length) if full.length - reach > 0.5 else None
        if rest is not None and outward is not coords:
            rest = LineString(list(rest.coords)[::-1])  # se conserva el sentido original de la vía
        used.add(id(way))
        way.line = rest
        return way, list(piece.coords)
    return None


def plan(roads: list, paths: list, hf: HeightField, area, beneath: list, water, base_offset: float) -> list[Span]:
    """Arma los puentes. Acorta (o anula, ``line = None``) las vías a nivel que pasan a ser rampa de acceso."""
    spans: list[Span] = []
    every = [w for w in roads + paths if w.line is not None]
    lifted = [w for w in every if is_bridge(w.feature.tags)]
    if not lifted:
        return spans
    ground = [w for w in every if not is_bridge(w.feature.tags)]
    degree: dict[tuple[float, float], int] = {}
    for way in every:
        coords = list(way.line.coords)
        for index, point in enumerate(coords):
            degree[_key(point)] = degree.get(_key(point), 0) + (1 if index in (0, len(coords) - 1) else 2)
    under = [w.line for w in ground if w.kind == "road"] + list(beneath)
    under_geom = unary_union(under) if under else None
    used: set[int] = set()

    groups: dict[tuple[str, int], list] = {}
    for way in lifted:
        groups.setdefault((way.kind, _layer(way.feature.tags)), []).append(way)
    for (kind, layer), members in groups.items():
        merged = linemerge([w.line for w in members]) if len(members) > 1 else members[0].line
        chains = [merged] if isinstance(merged, LineString) else list(getattr(merged, "geoms", []))
        for chain in chains:
            if chain.length < 2.0 or not chain.intersects(area):
                continue
            parts = [w for w in members if w.line.distance(chain) < 0.01 and chain.buffer(0.05).contains(w.line)]
            if not parts:
                continue
            length = chain.length
            # ---- cuánto hay que subir
            rise = 0.0
            lower = [w.line for w in lifted if w.kind == "road" and _layer(w.feature.tags) < layer]
            for other in ([under_geom] if under_geom is not None else []) + lower:
                crossing = chain.intersection(other)
                if crossing.is_empty:
                    continue
                points = [p for p in getattr(crossing, "geoms", [crossing]) if p.geom_type == "Point"]
                if any(3.0 < chain.project(p) < length - 3.0 for p in points):
                    rise = CLEARANCE * layer
                    break
            if rise == 0.0 and water is not None and not water.is_empty and chain.intersects(water):
                rise = WATER_CLEARANCE
            # ---- accesos
            start, end = chain.coords[0], chain.coords[-1]
            want = rise / GRADE
            before = after = None
            if kind == "road" and rise > 0:
                before = _approach(start, ground, degree, used, want)
                after = _approach(end, ground, degree, used, want)
            coords = ([*before[1][::-1][:-1]] if before else []) + list(chain.coords) + ([*after[1][1:]] if after else [])
            line = LineString(coords).segmentize(STEP)
            xy = np.asarray(line.coords, dtype=np.float64)
            seg = np.linalg.norm(np.diff(xy, axis=0), axis=1)
            s = np.concatenate([[0.0], np.cumsum(seg)])
            total = float(s[-1])
            a0 = LineString(before[1]).length if before else 0.0
            a1 = LineString(after[1]).length if after else 0.0
            on_bridge = (s >= a0 - 1e-6) & (s <= total - a1 + 1e-6)
            tangent = np.gradient(xy, axis=0)
            tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
            left = np.column_stack([-tangent[:, 1], tangent[:, 0]])
            # ---- ancho y veredas: los de la vía de puente más cercana a cada muestra
            nearest = np.argmin(np.stack([shapely.distance(w.line, shapely.points(xy)) for w in parts]), axis=0) if len(parts) > 1 else np.zeros(len(xy), int)
            half = np.array([parts[i].width / 2 for i in nearest])
            walk_left = np.array([parts[i].sidewalk_left for i in nearest])
            walk_right = np.array([parts[i].sidewalk_right for i in nearest])
            # ---- perfil
            edge = (half + np.maximum(walk_left, walk_right))[:, None] * left
            terrain = np.max([hf.sample(xy[:, 0] + k * edge[:, 0], xy[:, 1] + k * edge[:, 1]) for k in (-1.0, 0.0, 1.0)], axis=0)
            lift = np.full(len(s), rise)
            if rise > 0:
                for along, approach, far in ((s, a0, Point(start)), (total - s, a1, Point(end))):
                    if not area.contains(far):
                        continue  # el puente sigue fuera del mapa: no baja
                    ramp = approach + min(max(want - approach, 0.0), 0.45 * length)
                    lift = lift * _smooth(along / max(ramp, 1e-6))
            i0, i1 = int(np.argmax(on_bridge)), len(s) - 1 - int(np.argmax(on_bridge[::-1]))
            straight = np.interp(s, [s[i0], s[i1]], [terrain[i0], terrain[i1]])
            z = np.where(on_bridge, np.maximum(straight + lift, terrain), terrain + lift) + base_offset + 0.01
            if water is not None and not water.is_empty:
                # Sobre el agua el tablero nunca queda a ras: se asegura un mínimo y se suaviza hacia las orillas.
                wet = on_bridge & shapely.contains_xy(water, xy[:, 0], xy[:, 1])
                if wet.any():
                    need = np.where(wet, terrain + WATER_MARGIN, -np.inf)
                    reach = need[None, :] - 2 * GRADE * np.abs(s[:, None] - s[None, :])
                    z = np.maximum(z, np.where(on_bridge, reach.max(axis=1), -np.inf))
            keep = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
            inside = keep[:-1] & keep[1:]
            if not inside.any():
                continue
            spans.append(Span(line, kind, s, xy, left, z, terrain, lift, on_bridge, half, walk_left, walk_right, inside, parts, rise))
    return spans


def _band(mesh: MeshBuilder, a: np.ndarray, b: np.ndarray, keep: np.ndarray, facing: np.ndarray, uv: str, colour=None, scale: float = 4.0) -> None:
    """Banda de cuadriláteros entre dos rieles ``a`` y ``b`` (n × 3), visible desde el lado al que apunta ``facing``."""
    index = np.flatnonzero(keep)
    if not len(index):
        return
    p0, p1, p2, p3 = a[index], a[index + 1], b[index + 1], b[index]
    normal = np.cross(p1 - p0, p3 - p0)
    size = np.linalg.norm(normal, axis=1)
    good = size > 1e-7
    if not good.any():
        return
    p0, p1, p2, p3, normal, index = p0[good], p1[good], p2[good], p3[good], normal[good] / size[good, None], index[good]
    hint = facing[index] if facing.ndim == 2 else np.broadcast_to(facing, normal.shape)
    flip = np.einsum("ij,ij->i", normal, hint) < 0
    p1f, p3f = np.where(flip[:, None], p3, p1), np.where(flip[:, None], p1, p3)
    normal = np.where(flip[:, None], -normal, normal)
    quads = np.stack([p0, p1f, p2, p3f], axis=1).reshape(-1, 3)
    if uv == "plan":
        coords = quads[:, :2] / scale
    else:  # caras verticales: avance y altura
        run = np.repeat(np.cumsum(np.linalg.norm(p1 - p0, axis=1)), 4)
        coords = np.column_stack([run + np.linalg.norm(quads[:, :2] - np.repeat(p0[:, :2], 4, axis=0), axis=1), quads[:, 2]]) / scale
    base = np.arange(len(p0)) * 4
    idx = np.stack([base, base + 1, base + 2, base, base + 2, base + 3], axis=1).ravel()
    mesh.add(quads, np.repeat(normal, 4, axis=0), idx, coords, colour)


def _rail(span: Span, across: np.ndarray, z: np.ndarray) -> np.ndarray:
    return np.column_stack([span.xy + across[:, None] * span.left, z])


def _earth_sides(span: Span, hf: HeightField, side: float, outer: np.ndarray, crowd) -> np.ndarray:
    """Muestras del acceso donde cabe un talud de tierra (1:1,5) en vez de muro: rampa baja y nada en el pie."""
    lift = np.maximum(0.0, span.z - span.ground)
    ok = ~span.on_bridge & (lift > 0.05) & (lift < EARTH_MAX)
    if crowd is None or not ok.any():
        return ok
    foot = span.xy + (outer + side * (lift * SLOPE + 0.5))[:, None] * span.left
    mid = span.xy + (outer + side * (lift * SLOPE * 0.5 + 0.3))[:, None] * span.left
    clear = (shapely.distance(crowd, shapely.points(foot)) > 0.3) & (shapely.distance(crowd, shapely.points(mid)) > 0.3)
    ok &= clear
    # Ni muro ni talud a saltos: lo que queda solo entre muros pasa a muro.
    keep = ok.copy()
    keep[1:-1] = ok[1:-1] & (ok[:-2] | ok[2:])
    return keep


def build(spans: list[Span], hf: HeightField, curb: float, deck: MeshBuilder, walk: MeshBuilder, structure: MeshBuilder, avoid=None,
          earth: MeshBuilder | None = None, crowd=None) -> None:  # fmt: skip
    """Agrega la geometría de cada puente: calzada a ``deck``, veredas a ``walk`` y hormigón a ``structure``.

    Con ``earth``, el acceso de una calle va sobre un talud de pasto donde cabe (sin ``crowd``, edificios u otras vías,
    al pie), y con muros solo donde no; las barandas siguen solo sobre el puente y los muros."""
    up, down = np.array([0.0, 0.0, 1.0]), np.array([0.0, 0.0, -1.0])
    for span in spans:
        keep = span.inside
        left3 = np.column_stack([span.left, np.zeros(len(span.s))])
        surface = deck if span.kind == "road" else walk
        _band(surface, _rail(span, -span.half, span.z), _rail(span, span.half, span.z), keep, up, "plan", scale=4.0 if span.kind == "road" else 2.0)
        bottom_bridge = span.z - THICKNESS
        for side, width in ((1.0, span.walk_left), (-1.0, span.walk_right)):
            top = span.z + np.where(width > 0, curb, 0.0)
            inner, outer = side * span.half, side * (span.half + width)
            if (width > 0).any():
                has = keep & (width[:-1] > 0) & (width[1:] > 0)
                _band(walk, _rail(span, inner, top), _rail(span, outer, top), has, up, "plan", scale=2.0)
                _band(walk, _rail(span, inner, span.z), _rail(span, inner, top), has, -side * left3, "side", [0.78, 0.78, 0.78], scale=2.0)
            # Baranda: aparece cuando la rampa ya levantó del suelo, y siempre sobre el puente.
            rail_height = PARAPET * np.where(span.on_bridge, 1.0, np.clip((span.lift - 0.3) / 0.5, 0.0, 1.0))
            ledge = side * (span.half + width + LEDGE)
            edge_xy = span.xy + ledge[:, None] * span.left
            below = np.where(span.on_bridge, bottom_bridge, np.minimum(hf.sample(edge_xy[:, 0], edge_xy[:, 1]), span.ground) - 0.3)
            raised = keep & ((span.on_bridge[:-1] | span.on_bridge[1:]) | (span.lift[:-1] > 0.05) | (span.lift[1:] > 0.05))
            open_side = span.open_left if side > 0 else span.open_right
            if open_side is not None:
                raised = raised & ~(open_side[:-1] & open_side[1:])
            if earth is not None and span.kind == "road":
                soft = _earth_sides(span, hf, side, outer, crowd)
                slope = keep & soft[:-1] & soft[1:]
                if slope.any():
                    lift = np.maximum(0.0, top - span.ground)
                    reach = outer + side * lift * SLOPE
                    foot_xy = span.xy + reach[:, None] * span.left
                    foot = np.minimum(hf.sample(foot_xy[:, 0], foot_xy[:, 1]), span.ground) - 0.15
                    facing = np.column_stack([side * span.left * 0.55, np.full(len(span.s), 0.83)])
                    _band(earth, _rail(span, outer, top), _rail(span, reach, foot), slope, facing, "plan", scale=3.0)
                    raised = raised & ~slope
                    rail_height = np.where(soft, 0.0, rail_height)
            crown = top + rail_height
            _band(structure, _rail(span, outer, top), _rail(span, outer, crown), raised, -side * left3, "side", CONCRETE)
            _band(structure, _rail(span, outer, crown), _rail(span, ledge, crown), raised, up, "plan", CONCRETE)
            _band(structure, _rail(span, ledge, crown), _rail(span, ledge, below), raised, side * left3, "side", CONCRETE)
        edge = span.half + np.maximum(span.walk_left, span.walk_right) + LEDGE
        under = keep & span.on_bridge[:-1] & span.on_bridge[1:]
        _band(structure, _rail(span, -edge, bottom_bridge), _rail(span, edge, bottom_bridge), under, down, "plan", CONCRETE)
        # ---- pilares donde el tablero queda alto, sin pisar lo que cruza por debajo
        last = -PILLAR_EVERY
        for i in np.flatnonzero(span.on_bridge & (bottom_bridge - span.ground > 2.5)):
            if span.s[i] - last < PILLAR_EVERY or not (keep[min(i, len(keep) - 1)] and keep[max(i - 1, 0)]):
                continue
            if avoid is not None and avoid.distance(Point(span.xy[i])) < 7.0:
                continue
            last = span.s[i]
            _pillar(structure, span.xy[i], span.left[i], max(0.6, span.half[i] * 0.6), 0.6, float(span.ground[i]) - 0.5, float(bottom_bridge[i]))


def _pillar(mesh: MeshBuilder, centre, left, half_across: float, half_along: float, z0: float, z1: float) -> None:
    forward = np.array([left[1], -left[0]])
    corners = [centre + sa * half_along * forward + sb * half_across * left for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        normal = np.array([b[1] - a[1], -(b[0] - a[0]), 0.0])
        normal /= np.linalg.norm(normal)
        quad = np.array([[*a, z0], [*b, z0], [*b, z1], [*a, z1]])
        width = float(np.hypot(*(b - a)))
        uv = np.array([[0, z0], [width, z0], [width, z1], [0, z1]]) / 4.0
        mesh.add(quad, np.tile(normal, (4, 1)), np.array([0, 1, 2, 0, 2, 3]), uv, CONCRETE)
