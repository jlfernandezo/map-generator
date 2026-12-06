"""Bocas de túnel: donde una vía de OSM entra bajo tierra, una zanja que baja hasta una boca oscura.

OpenStreetMap dibuja el túnel (``tunnel=yes``) y, pegada a él, la vía a cielo abierto que llega. La rampa real
suele estar en esa vía: el tramo descubierto que baja hasta la boca. Aquí se hace eso mismo, en cualquier país:

* la zanja sigue a la vía que llega (o, si no hay espacio, al túnel mismo) desde la superficie hasta la boca;
* los autos bajan por una rampa (12 % en estacionamientos y calles de servicio, 6 % en las demás) y los peatones
  por una escalera; la boca queda donde el suelo ya tapa la altura libre;
* muros de hormigón a los lados, la boca oscura al fondo y baranda donde se puede caer una persona;
* el terreno, el pavimento y los parches de suelo se recortan sobre la zanja (``Plan.hole``, ``Plan.cells``).

Si un edificio corta la zanja antes de tiempo, la boca va en su fachada (un portón oscuro). Si no hay lugar ni
para eso, la vía queda como estaba.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import substring, unary_union

from .gltf import MeshBuilder
from .osm import Feature, parse_length
from .terrain import HeightField

WALL = 0.3  # grosor de los muros de la zanja
COPING = 0.12  # el canto del muro asoma sobre el suelo
COVER = 0.5  # losa sobre la boca: el suelo tiene que tapar la altura libre más esto
INSIDE = 10.0  # cuánto se ve hacia adentro del túnel (oscuro)
RAILING = 1.0  # alto de la baranda junto a una escalera
STEP_RISE, STEP_RUN = 0.16, 0.3
PED_WAYS = {"footway", "path", "steps", "pedestrian", "cycleway", "bridleway"}
SKIP_WAYS = {"corridor", "elevator", "proposed", "construction", "platform"}
FAST_WAYS = {"motorway", "trunk", "primary", "secondary", "tertiary", "motorway_link", "trunk_link", "primary_link",
             "secondary_link", "tertiary_link"}  # fmt: skip
MAX_PORTALS = 80


@dataclass
class Portal:
    kind: str  # "ramp" | "stairs" | "door"
    axis: np.ndarray  # eje (N, 2) desde la superficie hasta la boca
    floor: np.ndarray  # altura del piso en cada punto del eje
    ground: np.ndarray  # altura del terreno en cada punto del eje
    width: float  # ancho libre entre muros
    clearance: float  # altura libre de la boca
    hole: Polygon = field(default_factory=Polygon)  # lo que se recorta del suelo (con los muros)
    maxheight: float | None = None  # ``maxheight`` del túnel en OSM, si lo trae: va en la señal de la entrada

    @property
    def depth(self) -> float:
        return float(self.ground[-1] - self.floor[-1])


@dataclass
class Plan:
    portals: list
    hole: object  # unión de los recortes
    cells: np.ndarray  # (ny-1, nx-1): celdas del terreno que cruza un recorte


def _is_tunnel(tags: dict) -> bool:
    return tags.get("tunnel") not in (None, "no", "building_passage", "culvert") and tags.get("covered") != "yes"


def _profile(tags: dict) -> tuple[str, float, float, float]:
    """(tipo, ancho libre, altura libre, pendiente) de la boca de una vía."""
    highway = tags.get("highway", "")
    if highway in PED_WAYS:
        width = 3.0 if highway in ("pedestrian", "steps") else 2.4
        return "stairs", width, 2.5, STEP_RISE / STEP_RUN
    lanes = 2
    try:
        lanes = max(1, int(float(str(tags.get("lanes", "")).split(";")[0])))
    except ValueError:
        lanes = 1 if highway == "service" or tags.get("oneway") == "yes" else 2
    width = 3.4 * lanes + 0.6
    if highway in FAST_WAYS:
        return "ramp", width + 1.0, 4.6, 0.06
    if highway == "service":
        return "ramp", max(3.6, min(width, 7.0)), 2.4, 0.12
    return "ramp", width, 4.2, 0.08


def _along(line: LineString, start, length: float) -> LineString | None:
    """El tramo de ``line`` de ``length`` metros que parte en su extremo ``start``."""
    coords = np.asarray(line.coords)
    if np.linalg.norm(coords[-1] - start) < np.linalg.norm(coords[0] - start):
        line = LineString(coords[::-1])
    length = min(length, line.length)
    if length < 0.5:
        return None
    return substring(line, 0.0, length)


def _sample_axis(line: LineString, step: float = 0.5) -> np.ndarray:
    n = max(2, int(np.ceil(line.length / step)) + 1)
    return shapely.get_coordinates(shapely.line_interpolate_point(line, np.linspace(0.0, line.length, n)))


def _strip(line: LineString, half: float) -> Polygon:
    return line.buffer(half, cap_style="flat", join_style="mitre", mitre_limit=3.0)


def plan(features: list[Feature], hf: HeightField, area, footprints: list, blocked=None, cut_cells=None, rules: dict | None = None) -> Plan | None:
    """Las bocas de los túneles del área. ``blocked``: agua y otras cosas donde no se cava; ``cut_cells``: celdas
    del terreno que ya recorta otra cosa (los muelles); ``rules``: para el ancho de cada calle (sin ellas, uno típico)."""
    roads = [f for f in features if f.kind == "road" and f.geom.geom_type == "LineString"]
    tunnels = [f for f in roads if _is_tunnel(f.tags) and f.tags.get("highway") not in SKIP_WAYS and f.tags.get("indoor") != "yes"]
    if not tunnels:
        return None
    open_ways = [f for f in roads if not _is_tunnel(f.tags) and f.tags.get("highway") not in SKIP_WAYS]
    by_node: dict[tuple, list] = {}
    for f in open_ways:
        for c in f.geom.coords:
            by_node.setdefault((round(c[0], 2), round(c[1], 2)), []).append(f)
    buildings = unary_union(footprints) if footprints else Polygon()
    reach = {id(f): _half_width(f, rules) for f in open_ways}
    inner_area = area.buffer(-2.0)
    portals: list[Portal] = []
    taken = []
    for tunnel in tunnels:
        coords = np.asarray(tunnel.geom.coords)
        for end in (coords[0], coords[-1]):
            key = (round(float(end[0]), 2), round(float(end[1]), 2))
            approach = by_node.get(key, [])
            if not approach or not inner_area.contains(Point(*end)):
                continue
            if any(np.linalg.norm(end - t) < 6.0 for t in taken) or buildings.contains(Point(*end)):
                continue
            kind, width, clearance, slope = _profile(tunnel.tags)
            if tunnel.tags.get("highway") in PED_WAYS and any(a.tags.get("highway") not in PED_WAYS for a in approach):
                continue  # una senda bajo tierra que sale a una calle: es el cruce bajo nivel de la calle misma
            inward = _along(tunnel.geom, end, 3.0)
            if inward is None:
                continue
            d_in = np.asarray(inward.coords)[-1] - end
            d_in /= max(1e-6, np.linalg.norm(d_in))
            # La vía que llega más derecha al túnel es la rampa; las otras que se juntan ahí son obstáculos.
            best = None
            for a in approach:
                out = _along(a.geom, end, 3.0)
                if out is None:
                    continue
                d_out = np.asarray(out.coords)[-1] - end
                d_out /= max(1e-6, np.linalg.norm(d_out))
                score = -float(d_out @ d_in)
                if best is None or score > best[0]:
                    best = (score, a)
            others = [f for f in open_ways if best is None or f is not best[1]]
            obstacles = [buildings]
            near = Point(*end).buffer(width / 2 + 2.0)
            for f in others:
                if f.geom.distance(Point(*end)) < 60.0:
                    obstacles.append(f.geom.buffer(reach[id(f)]).difference(near))
            if blocked is not None:
                obstacles.append(blocked)
            wall = unary_union([g for g in obstacles if not g.is_empty])
            found = None
            candidates = []
            if best is not None and best[0] > 0.3:
                candidates.append(("out", best[1].geom))
            candidates.append(("in", tunnel.geom))
            for side, line in candidates:
                found = _dig(side, line, end, kind, width, clearance, slope, hf, wall, buildings, inner_area)
                if found is not None:
                    break
            if found is None:
                continue
            if cut_cells is not None and cut_cells.any() and _cells(hf, found.hole)[cut_cells].any():
                continue
            if any(found.hole.intersects(p.hole) for p in portals):
                continue
            found.maxheight = parse_length(str(tunnel.tags.get("maxheight", "")).split(";")[0]) or None
            if found.maxheight is not None and not 1.5 <= found.maxheight <= 8.0:
                found.maxheight = None
            portals.append(found)
            taken.append(end)
            if len(portals) >= MAX_PORTALS:
                break
        if len(portals) >= MAX_PORTALS:
            break
    if not portals:
        return None
    holes = [p.hole for p in portals if not p.hole.is_empty]
    hole = unary_union(holes) if holes else Polygon()
    cells = _cells(hf, hole) if not hole.is_empty else np.zeros((hf.ny - 1, hf.nx - 1), bool)
    return Plan(portals, hole, cells)


def _half_width(f: Feature, rules: dict | None) -> float:
    """Media calle de ``f`` con algo de margen: la zanja no la toca."""
    if rules is not None:
        from .streets import classify_way

        way = classify_way(f, rules)
        if way is not None:
            return max(way.edge(1.0), way.edge(-1.0)) + 0.5
    return 1.5 if f.tags.get("highway") in PED_WAYS else 3.5


def _cells(hf: HeightField, geom) -> np.ndarray:
    mask = np.zeros((hf.ny - 1, hf.nx - 1), bool)
    if geom.is_empty:
        return mask
    x0, y0, x1, y1 = geom.bounds
    i0, i1 = max(0, int((x0 - hf.x0) // hf.dx)), min(hf.nx - 2, int((x1 - hf.x0) // hf.dx))
    j0, j1 = max(0, int((y0 - hf.y0) // hf.dy)), min(hf.ny - 2, int((y1 - hf.y0) // hf.dy))
    for j in range(j0, j1 + 1):
        for i in range(i0, i1 + 1):
            cell = box(hf.x0 + i * hf.dx, hf.y0 + j * hf.dy, hf.x0 + (i + 1) * hf.dx, hf.y0 + (j + 1) * hf.dy)
            if cell.intersection(geom).area > 1e-4:
                mask[j, i] = True
    return mask


def _dig(side: str, line: LineString, end, kind, width, clearance, slope, hf, wall, buildings, inner_area) -> Portal | None:
    """La zanja a lo largo de ``line`` desde ``end``: ``out`` sube por la vía que llega, ``in`` baja por el túnel."""
    half = width / 2 + WALL
    reach = (clearance + COVER) / slope * 1.6 + 6.0
    path = _along(line, end, reach)
    if path is None:
        return None
    pts = _sample_axis(path, 0.5)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    # Hasta dónde se puede cavar sin tocar un edificio, otra calle, el agua o el borde del mapa.
    limit = len(pts) - 1
    for k in range(1, len(pts)):
        piece = _strip(LineString(pts[: k + 1]), half)
        if piece.intersects(wall) or not inner_area.contains(piece):
            limit = k - 1
            break
    if limit < 2:
        return _door(pts, end, kind, width, clearance, hf, buildings, side) if side == "in" else None
    pts, s = pts[: limit + 1], s[: limit + 1]
    ground = hf.sample(pts[:, 0], pts[:, 1])
    if side == "out":
        # La boca en el extremo del túnel; la zanja sube por la vía que llega: se recorre al revés.
        pts, ground = pts[::-1], ground[::-1]
        s = s[-1] - s[::-1]
        mouth_ground = ground[-1]
        floor = np.minimum(ground, mouth_ground - (clearance + COVER) + slope * (s[-1] - s))
        start = int(np.argmax(floor < ground - 0.05)) if np.any(floor < ground - 0.05) else len(s) - 1
        start = max(0, start - 1)
        pts, ground, floor, s = pts[start:], ground[start:], floor[start:], s[start:] - s[start]
        if floor[0] < ground[0] - 0.05:
            floor = np.minimum(ground, ground[0] - slope * s)  # no alcanza a llegar arriba: la boca queda menos honda
        if s[-1] < 1.5:
            return None
    else:
        floor = ground[0] - slope * s
        deep = np.nonzero(ground - floor >= clearance + COVER)[0]
        stop = int(deep[0]) if len(deep) else len(s) - 1
        pts, ground, floor, s = pts[: stop + 1], ground[: stop + 1], floor[: stop + 1], s[: stop + 1]
        if s[-1] < 1.5:
            return None
    depth = float(ground[-1] - floor[-1])
    if depth < clearance + 0.3:
        return None  # la boca no cabe bajo el suelo: un cajón de hormigón asomado se ve peor que la vía como estaba
    if np.any(ground - floor < -0.05):
        return None  # el suelo baja más rápido que la rampa: no es una boca sino una calle en pendiente
    axis = LineString(pts)
    ahead = np.asarray(pts[-1]) - np.asarray(pts[-2])
    ahead /= max(1e-6, np.linalg.norm(ahead))
    hole = _strip(LineString([*pts[:-1], pts[-1] + ahead * WALL]), half).intersection(inner_area)
    if hole.is_empty or not axis.is_valid:
        return None
    return Portal(kind, np.asarray(pts), np.asarray(floor), np.asarray(ground), width, clearance, hole)


def _door(pts, end, kind, width, clearance, hf, buildings, side) -> Portal | None:
    """Un túnel que entra de inmediato a un edificio: un portón oscuro en su fachada, a ras de suelo."""
    if kind == "stairs" or buildings.is_empty:
        return None
    ray = LineString([pts[0], pts[0] + (pts[-1] - pts[0]) / max(1e-6, np.linalg.norm(pts[-1] - pts[0])) * 4.0])
    if not ray.intersects(buildings):
        return None
    hit = ray.intersection(buildings.boundary)
    if hit.is_empty:
        return None
    at = shapely.get_coordinates(hit)
    at = at[np.argmin(np.linalg.norm(at - pts[0], axis=1))]
    z = float(hf.sample(np.array([at[0]]), np.array([at[1]]))[0])
    axis = np.array([pts[0], at])
    return Portal("door", axis, np.array([z, z]), np.array([z, z]), min(width, 6.0), min(clearance, 3.0))


# ------------------------------------------------------------------------------------------------- mallas


def _quad(mesh: MeshBuilder, a, b, c, d, colour, scale: float = 2.0, flip: bool = False) -> None:
    """Un cuadrilátero a-b-c-d (en sentido antihorario visto desde su cara; ``flip`` lo da vuelta)."""
    p = np.array([d, c, b, a] if flip else [a, b, c, d], dtype=np.float64)
    n = np.cross(p[1] - p[0], p[3] - p[0])
    if np.linalg.norm(n) < 1e-9:
        n = np.cross(p[2] - p[1], p[3] - p[1])
    if np.linalg.norm(n) < 1e-9:
        return
    n /= np.linalg.norm(n)
    # UV en metros según el plano dominante, para que el hormigón no se estire.
    if abs(n[2]) > 0.7:
        uv = p[:, :2] / scale
    else:
        along = p[1] - p[0]
        along[2] = 0.0
        if np.linalg.norm(along) < 1e-9:
            along = p[2] - p[3]
            along[2] = 0.0
        along /= max(1e-9, np.linalg.norm(along))
        uv = np.column_stack([p[:, :2] @ along[:2], p[:, 2]]) / scale
    mesh.add(p, n, [0, 1, 2, 0, 2, 3], uv, colour)


CONCRETE = (0.66, 0.65, 0.62)
FLOOR = (0.36, 0.36, 0.37)
DARK = (0.03, 0.03, 0.035)
RAIL = (0.22, 0.25, 0.24)
STRIPE_YELLOW = (0.88, 0.7, 0.08)
STRIPE_BLACK = (0.08, 0.08, 0.08)
STRIPE = 0.45  # alto de la franja de advertencia sobre la boca de un túnel de autos
LAMP = (1.0, 0.72, 0.3)
FRAME = (0.58, 0.57, 0.55)


def build(plan: Plan, hf: HeightField) -> dict[str, MeshBuilder]:
    """Mallas de las bocas: ``concrete`` (muros, piso, escalones), ``dark`` (el interior del túnel), ``rail``, ``stripes``
    (franjas amarillas y negras sobre la boca de un túnel de autos), ``lamps`` (sus luces, en el cielo del túnel) y
    ``wall_lamps`` (los focos sobre el marco de la boca)."""
    concrete, dark, rail, stripes, lamps, wall_lamps = (MeshBuilder() for _ in range(6))
    for p in plan.portals:
        if p.kind == "door":
            _build_door(p, concrete, dark)
        else:
            _build_trench(p, hf, concrete, dark, rail)
            if p.kind == "ramp" and p.width >= 4.0:
                _warn(p, stripes, lamps)
                _frame_mouth(p, concrete, wall_lamps)
    return {"concrete": concrete, "dark": dark, "rail": rail, "stripes": stripes, "lamps": lamps, "wall_lamps": wall_lamps}


def _warn(p: Portal, stripes: MeshBuilder, lamps: MeshBuilder) -> None:
    """Franja de advertencia al pie del muro sobre la boca y una hilera de luces hacia adentro."""
    d, n = _frames(p.axis)
    end, ahead, left = p.axis[-1], d[-1], n[-1]
    lid = float(p.floor[-1]) + p.clearance
    half = p.width / 2
    front = end - ahead * 0.02
    count = max(2, int(round(p.width / 0.6)))
    edges = np.linspace(-half, half, count + 1)
    for k in range(count):
        a, b = front + left * edges[k], front + left * edges[k + 1]
        colour = STRIPE_YELLOW if k % 2 == 0 else STRIPE_BLACK
        # Franjas sesgadas: cada una corre medio paso a lo ancho entre abajo y arriba.
        shift = left * (edges[1] - edges[0]) * 0.5
        _quad(stripes, [*a, lid], [*b, lid], [*(b + shift), lid + STRIPE], [*(a + shift), lid + STRIPE], colour, flip=True)
    for at in np.arange(1.5, INSIDE, 3.0):
        c = end + ahead * at
        for side in (-1.0, 1.0):
            q = c + left * side * (half - 0.6)
            z = lid - 0.03
            corners = [q - ahead * 0.5 - left * 0.08, q + ahead * 0.5 - left * 0.08, q + ahead * 0.5 + left * 0.08, q - ahead * 0.5 + left * 0.08]
            _quad(lamps, *[[*c, z] for c in corners], LAMP, flip=True)  # mira hacia abajo


def _frame_mouth(p: Portal, concrete: MeshBuilder, lamps: MeshBuilder) -> None:
    """Marco de la boca: pilastras a los lados y dintel que sobresalen del muro, y un foco a cada lado arriba."""
    from .layers import add_oriented_box

    d, n = _frames(p.axis)
    end, ahead, left = p.axis[-1], d[-1], n[-1]
    z0, lid, half = float(p.floor[-1]), float(p.floor[-1]) + p.clearance, p.width / 2
    top = min(lid + 0.6, float(p.ground[-1]) + COPING)  # el marco no asoma sobre el suelo
    out = 0.35  # cuánto sobresale el marco hacia la zanja
    face = end - ahead * out / 2
    for side in (-1.0, 1.0):
        add_oriented_box(concrete, face + left * side * (half - 0.2), left, 0.25, out / 2, z0, top, FRAME)
        add_oriented_box(lamps, face + left * side * (half - 0.6) - ahead * (out / 2 + 0.05), left, 0.15, 0.05, lid - 0.35, lid - 0.15, LAMP)
    if top > lid + 0.05:
        add_oriented_box(concrete, face, left, half + 0.05, out / 2, lid, top, FRAME)


def height_signs(plan: Plan, right_hand: bool, offset: float = 0.8) -> list:
    """Señal de altura máxima a la entrada de cada rampa de autos: filas (x, y, giro, "max_height", texto)."""
    rows = []
    for p in plan.portals if plan is not None else []:
        if p.kind != "ramp" or len(p.axis) < 2:
            continue
        start, nxt = np.asarray(p.axis[0]), np.asarray(p.axis[min(4, len(p.axis) - 1)])
        toward = nxt - start
        toward /= max(1e-6, np.linalg.norm(toward))
        right = np.array([toward[1], -toward[0]])
        spot = start + (right if right_hand else -right) * (p.width / 2 + WALL + offset)
        limit = p.maxheight or round(p.clearance - 0.2, 1)
        rows.append((float(spot[0]), float(spot[1]), math.atan2(toward[1], toward[0]), "max_height", f"{limit:.1f} m".replace(".0 m", " m")))
    return rows


def _frames(axis: np.ndarray):
    """Dirección y normal (a la izquierda) en cada punto del eje."""
    d = np.gradient(axis, axis=0)
    d /= np.maximum(1e-9, np.linalg.norm(d, axis=1, keepdims=True))
    return d, np.column_stack([-d[:, 1], d[:, 0]])


def _build_trench(p: Portal, hf: HeightField, concrete: MeshBuilder, dark: MeshBuilder, rail: MeshBuilder) -> None:
    axis, floor = p.axis, p.floor
    d, n = _frames(axis)
    half = p.width / 2
    n_pts = len(axis)
    # Piso: rampa lisa o escalones.
    if p.kind == "stairs":
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(axis, axis=0), axis=1))])
        drop = floor[0] - floor[-1]
        count = max(1, int(np.ceil(drop / STEP_RISE)))
        edges = np.linspace(0.0, s[-1], count + 1)
        heights = np.interp(edges, s, floor)
        for k in range(count):
            for ta, tb in ((edges[k], edges[k + 1]),):
                pa = np.array([np.interp(ta, s, axis[:, 0]), np.interp(ta, s, axis[:, 1])])
                pb = np.array([np.interp(tb, s, axis[:, 0]), np.interp(tb, s, axis[:, 1])])
                na = np.array([np.interp(ta, s, n[:, 0]), np.interp(ta, s, n[:, 1])])
                nb = np.array([np.interp(tb, s, n[:, 0]), np.interp(tb, s, n[:, 1])])
                z = heights[k]
                # pisada
                _quad(concrete, [*(pa - na * half), z], [*(pb - nb * half), z], [*(pb + nb * half), z], [*(pa + na * half), z], CONCRETE)
                # contrahuella al final de la pisada, hasta el escalón siguiente
                z2 = heights[k + 1]
                _quad(concrete, [*(pb - nb * half), z], [*(pb + nb * half), z], [*(pb + nb * half), z2], [*(pb - nb * half), z2], CONCRETE, flip=True)
    else:
        for k in range(n_pts - 1):
            a, b = axis[k], axis[k + 1]
            _quad(concrete, [*(a - n[k] * half), floor[k]], [*(b - n[k + 1] * half), floor[k + 1]],
                  [*(b + n[k + 1] * half), floor[k + 1]], [*(a + n[k] * half), floor[k]], FLOOR)  # fmt: skip
    # Muros a los lados: cara de adentro, canto y la puntita que asoma afuera.
    for sign in (1.0, -1.0):
        inner = axis + n * half * sign
        outer = axis + n * (half + WALL) * sign
        top_in = hf.sample(inner[:, 0], inner[:, 1]) + COPING
        top_out = hf.sample(outer[:, 0], outer[:, 1]) + COPING
        ground_out = top_out - COPING
        base = floor - 0.02 if p.kind == "ramp" else np.minimum.accumulate(floor) - 0.2
        for k in range(n_pts - 1):
            a_in, b_in, a_out, b_out = inner[k], inner[k + 1], outer[k], outer[k + 1]
            face = [[*a_in, base[k]], [*b_in, base[k + 1]], [*b_in, top_in[k + 1]], [*a_in, top_in[k]]]
            if sign < 0:
                face = face[::-1]
            _quad(concrete, *face, CONCRETE)
            top = [[*a_in, top_in[k]], [*b_in, top_in[k + 1]], [*b_out, top_out[k + 1]], [*a_out, top_out[k]]]
            if sign < 0:
                top = top[::-1]
            _quad(concrete, *top, CONCRETE)
            edge = [[*a_out, ground_out[k]], [*a_out, top_out[k]], [*b_out, top_out[k + 1]], [*b_out, ground_out[k + 1]]]
            if sign < 0:
                edge = edge[::-1]
            _quad(concrete, *edge, CONCRETE)
        if p.kind == "stairs":
            _railing(rail, outer - n * sign * WALL / 2, top_out)
    # Boca: el muro del fondo con el hueco oscuro, y el túnel que sigue hacia adentro.
    end, ahead, left = axis[-1], d[-1], n[-1]
    z0, z_top = floor[-1], float(p.ground[-1]) + COPING
    lid = z0 + p.clearance
    wall_top = max(z_top, lid + COVER)
    outer_half = half + WALL
    if wall_top > lid:
        _quad(concrete, [*(end - left * outer_half), lid], [*(end + left * outer_half), lid],
              [*(end + left * outer_half), wall_top], [*(end - left * outer_half), wall_top], CONCRETE, flip=True)  # fmt: skip
        back = end + ahead * WALL
        _quad(concrete, [*(end - left * outer_half), wall_top], [*(end + left * outer_half), wall_top],
              [*(back + left * outer_half), wall_top], [*(back - left * outer_half), wall_top], CONCRETE, flip=True)  # fmt: skip
    if p.kind == "stairs":
        _railing(rail, np.array([end + ahead * WALL / 2 - left * outer_half, end + ahead * WALL / 2 + left * outer_half]),
                 np.full(2, wall_top))  # fmt: skip
    far = end + ahead * INSIDE
    lo_a, lo_b = end - left * half, end + left * half
    hi_a, hi_b = far - left * half, far + left * half
    _quad(dark, [*lo_a, z0], [*hi_a, z0], [*hi_b, z0], [*lo_b, z0], DARK)  # piso
    _quad(dark, [*lo_a, lid], [*lo_b, lid], [*hi_b, lid], [*hi_a, lid], DARK)  # cielo
    _quad(dark, [*lo_a, z0], [*lo_a, lid], [*hi_a, lid], [*hi_a, z0], DARK)  # muro derecho
    _quad(dark, [*lo_b, z0], [*hi_b, z0], [*hi_b, lid], [*lo_b, lid], DARK)  # muro izquierdo
    _quad(dark, [*hi_a, z0], [*hi_a, lid], [*hi_b, lid], [*hi_b, z0], DARK)  # fondo
    # Si la boca asoma sobre el suelo (poca tapada), el túnel lleva techo y costados de hormigón por fuera.
    if lid + COVER > z_top - COPING + 0.05:
        roof = lid + COVER
        oa, ob = end - left * outer_half, end + left * outer_half
        fa, fb = far - left * outer_half, far + left * outer_half
        _quad(concrete, [*oa, roof], [*ob, roof], [*fb, roof], [*fa, roof], CONCRETE, flip=True)
        ground_a = float(hf.sample(np.array([oa[0]]), np.array([oa[1]]))[0])
        ground_b = float(hf.sample(np.array([ob[0]]), np.array([ob[1]]))[0])
        _quad(concrete, [*oa, ground_a - 0.3], [*fa, ground_a - 0.3], [*fa, roof], [*oa, roof], CONCRETE)
        _quad(concrete, [*ob, ground_b - 0.3], [*ob, roof], [*fb, roof], [*fb, ground_b - 0.3], CONCRETE)
        _quad(concrete, [*fa, ground_a - 0.3], [*fb, ground_b - 0.3], [*fb, roof], [*fa, roof], CONCRETE)


def _railing(mesh: MeshBuilder, line: np.ndarray, base: np.ndarray) -> None:
    """Baranda de caño: pasamanos a ``RAILING`` m y parantes cada 1,5 m."""
    t = 0.05
    line = np.asarray(line, dtype=np.float64)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    if s[-1] < 0.5:
        return
    for k in range(len(line) - 1):
        a, b = line[k], line[k + 1]
        za, zb = base[k] + RAILING, base[k + 1] + RAILING
        _box_bar(mesh, np.array([*a, za]), np.array([*b, zb]), t)
    for at in np.arange(0.0, s[-1] + 1e-6, 1.5):
        x, y = np.interp(at, s, line[:, 0]), np.interp(at, s, line[:, 1])
        z = float(np.interp(at, s, base))
        _box_bar(mesh, np.array([x, y, z]), np.array([x, y, z + RAILING]), t)


def _box_bar(mesh: MeshBuilder, a: np.ndarray, b: np.ndarray, t: float) -> None:
    """Una barra de sección cuadrada de ``t`` m entre ``a`` y ``b``."""
    d = b - a
    length = np.linalg.norm(d)
    if length < 1e-6:
        return
    d /= length
    up = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(d, up)
    u /= np.linalg.norm(u)
    v = np.cross(u, d)
    ring = [u * t / 2 + v * t / 2, -u * t / 2 + v * t / 2, -u * t / 2 - v * t / 2, u * t / 2 - v * t / 2]
    for k in range(4):
        p0, p1 = ring[k], ring[(k + 1) % 4]
        _quad(mesh, a + p0, a + p1, b + p1, b + p0, RAIL, scale=1.0, flip=True)


def _build_door(p: Portal, concrete: MeshBuilder, dark: MeshBuilder) -> None:
    """Portón oscuro en la fachada, con un marco de hormigón."""
    a, b = p.axis[0], p.axis[1]
    ahead = b - a
    ahead /= max(1e-9, np.linalg.norm(ahead))
    left = np.array([-ahead[1], ahead[0]])
    at = b - ahead * 0.04  # apenas delante de la fachada
    z0 = float(p.floor[-1])
    half, lid = p.width / 2, z0 + p.clearance
    pa, pb = at - left * half, at + left * half
    _quad(dark, [*pa, z0 - 0.05], [*pb, z0 - 0.05], [*pb, lid], [*pa, lid], DARK, flip=True)
    frame = 0.25
    fa, fb = at - left * (half + frame) - ahead * 0.02, at + left * (half + frame) - ahead * 0.02
    _quad(concrete, [*fa, lid], [*fb, lid], [*fb, lid + frame], [*fa, lid + frame], CONCRETE, flip=True)
    for side, inner in ((fa, pa - ahead * 0.02), (pb - ahead * 0.02, fb)):
        _quad(concrete, [*side, z0 - 0.05], [*inner, z0 - 0.05], [*inner, lid], [*side, lid], CONCRETE, flip=True)


def cut_pieces(plan: Plan, hf: HeightField, i: int, j: int) -> list:
    """Lo que queda de la celda (i, j) del terreno fuera de los recortes."""
    cell = box(hf.x0 + i * hf.dx, hf.y0 + j * hf.dy, hf.x0 + (i + 1) * hf.dx, hf.y0 + (j + 1) * hf.dy)
    rest = cell.difference(plan.hole)
    return [g for g in getattr(rest, "geoms", [rest]) if g.geom_type == "Polygon" and g.area > 1e-6]


class Field:
    """El terreno con las zanjas: sobre una boca de túnel, la altura es la del piso de la rampa o la escalera.

    Para lo que sigue el suelo por donde se camina o se maneja (el grafo de calles), no para el terreno mismo."""

    def __init__(self, hf: HeightField, plan: Plan):
        self.hf, self.plan = hf, plan
        self._axes = [LineString(p.axis) for p in plan.portals]
        self._s = [np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p.axis, axis=0), axis=1))]) for p in plan.portals]

    def sample(self, x, y) -> np.ndarray:
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        z = np.asarray(self.hf.sample(x, y), dtype=np.float64)
        if self.plan.hole.is_empty or z.size == 0:
            return z
        flat_x, flat_y, flat_z = np.atleast_1d(x).ravel(), np.atleast_1d(y).ravel(), np.atleast_1d(z).ravel().copy()
        inside = np.flatnonzero(shapely.contains_xy(self.plan.hole, flat_x, flat_y))
        for k in inside:
            pt = Point(flat_x[k], flat_y[k])
            for p, axis, s in zip(self.plan.portals, self._axes, self._s):
                if p.hole.contains(pt):
                    flat_z[k] = float(np.interp(axis.project(pt), s, p.floor))
                    break
        return flat_z.reshape(np.shape(z))
