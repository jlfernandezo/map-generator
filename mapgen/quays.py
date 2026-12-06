"""Muelles: donde el agua de una ciudad toca suelo duro, la orilla es un muro vertical.

La grilla del terreno es gruesa (4 m) y el nivelado del agua deja a nivel toda celda que la toca: sin más, la
orilla de un canal es una rampa de varios metros que baja desde la vereda hasta el agua. En una ciudad, donde al
lado del agua hay calle, vereda, plaza o edificios, la orilla real es un muro de piedra o ladrillo.

Regla, igual en cualquier parte:

* un tramo de orilla es muelle si el mapa es urbano, el agua es ancha (no una zanja) y a pocos metros tierra
  adentro hay suelo duro (calle, edificio, plaza, ``man_made=quay``) y no suelo blando (parque, pasto, playa,
  bosque, humedal);
* un tramo de orilla a pocos metros de un ``man_made=quay`` es muelle aunque tierra adentro haya pasto o árboles;
* el muro es del material que dice el muelle o el muro mapeado junto a él (``material`` o ``wall:material``):
  ladrillo, piedra, hormigón, madera o tablestaca de acero; sin dato, el de la ciudad (ladrillo si la mayoría de
  sus edificios lo son, sillería si no);
* el borde del muelle queda a la altura del suelo de alrededor, entre 0,8 y 3 m sobre el agua;
* las celdas del terreno que cruzan la orilla se recortan justo en ella: tierra plana arriba, fondo abajo y entre
  ambos el muro.

``Quays.field`` reemplaza a la grilla de alturas: fuera del agua, junto al muelle, da la altura del borde (así
calles, veredas, árboles y bancos llegan planos hasta el muro); dentro del agua, la de siempre.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from .gltf import MeshBuilder
from .terrain import HeightField

MIN_FREEBOARD = 0.8  # el borde de un muelle queda al menos esto sobre el agua
MAX_FREEBOARD = 3.0
DEFAULT_FREEBOARD = 1.2  # si no hay suelo firme cerca para medir
PROBE = 3.0  # a esta distancia tierra adentro se mira qué suelo hay
INLAND = 9.0  # y a esta, qué altura tiene
SAMPLE = 2.0  # distancia entre puntos de la orilla
MIN_RUN = 8.0  # un muelle más corto que esto no es muelle
GAP = 5.0  # un tramo blando más corto que esto entre dos muelles es parte del muelle (una escalera, un árbol)
MIN_WATER_WIDTH = 4.0  # agua más angosta que esto es una zanja: orilla natural
FLOOR_BELOW = 0.4  # junto al muro, el fondo queda esto bajo el agua
COPING_WIDTH, COPING_HEIGHT = 0.35, 0.06  # piedra de remate sobre el muro
TAPER = 6.0  # en los extremos de un tramo el muelle baja hasta el agua en esta distancia, donde sigue la orilla natural
EDGE_MARGIN = 1.0  # lo que está a menos de esto del muelle va arriba, aunque caiga sobre el agua (un muro que corre por el borde)
WET_BAND = 0.7  # franja oscura y verdosa sobre el agua, donde el muro se moja
QUAY_STRIP = 3.0  # un muro de OSM a menos de esto de un muelle es el mismo muelle
MAPPED_REACH = 4.0  # la orilla a menos de esto de un ``man_made=quay`` es muelle, haya lo que haya detrás
MATERIALS = {
    "brick": "brick", "bricks": "brick", "clinker": "brick",
    "stone": "stone", "granite": "stone", "sandstone": "stone", "limestone": "stone", "basalt": "stone", "masonry": "stone",
    "concrete": "concrete", "reinforced_concrete": "concrete", "concrete_block": "concrete", "gabion": "stone",
    "wood": "wood", "timber": "wood",
    "steel": "steel", "metal": "steel", "sheet_piling": "steel", "sheet_pile": "steel",
}  # fmt: skip


def material_of(tags: dict) -> str:
    """Material del muro según ``material`` o ``wall:material`` (o "" si no dice o no se conoce)."""
    for key in ("material", "wall:material", "quay:material"):
        value = str(tags.get(key, "")).lower().strip()
        if value in MATERIALS:
            return MATERIALS[value]
    return ""


def mapped(features: list) -> tuple[object, list]:
    """Los muelles dibujados en OSM: (zona a ``MAPPED_REACH`` de alguno, [(zona, material)] de los que lo dicen).

    El material también se lee de los muros mapeados (``barrier=wall|retaining_wall``) que corren por la orilla."""
    near, tagged = [], []
    for f in features:
        tags = f.tags
        is_quay = f.kind == "quay" or tags.get("man_made") == "quay"
        is_wall = tags.get("barrier") in ("wall", "retaining_wall")
        if not (is_quay or is_wall):
            continue
        edge = f.geom.boundary if f.geom.geom_type in ("Polygon", "MultiPolygon") else f.geom
        if is_quay:
            near.append(edge.buffer(MAPPED_REACH))
        mat = material_of(tags)
        if mat:
            tagged.append((edge.buffer(QUAY_STRIP), mat))
    return (unary_union(near) if near else None), tagged


def _run_material(points: np.ndarray, tagged: list) -> str:
    """El material que más puntos del tramo tienen cerca, si alguno."""
    best, count = "", 0
    for zone, mat in tagged:
        n = int(shapely.contains_xy(zone, points[:, 0], points[:, 1]).sum())
        if n > count:
            best, count = mat, n
    return best if count * 3 >= len(points) else ""  # al menos un tercio del tramo


@dataclass
class Run:
    """Un tramo continuo de muelle: puntos de la orilla, hacia dónde queda la tierra, nivel del agua y altura del borde."""

    points: np.ndarray  # (N, 2)
    land: np.ndarray  # (N, 2) normal unitaria hacia tierra
    level: np.ndarray  # (N,)
    top: np.ndarray  # (N,)
    material: str = ""  # "brick", "stone", "concrete", "wood", "steel" o "" (el de la ciudad)

    @property
    def length(self) -> float:
        return float(np.linalg.norm(np.diff(self.points, axis=0), axis=1).sum()) if len(self.points) > 1 else 0.0


@dataclass
class Quays:
    runs: list[Run]
    water: object  # toda el agua (para recortar las celdas)
    cells: np.ndarray  # (ny-1, nx-1): celdas del terreno que cruzan un muelle
    touched: np.ndarray  # (ny-1, nx-1): celdas con algún vértice subido (las cortadas y sus vecinas)
    top: HeightField  # alturas con todos los vértices de esas celdas al borde del muelle
    below: HeightField  # alturas de antes (bajo el agua, el nivel del agua)
    field: HeightField = field(default=None)  # la grilla que usa todo lo demás (ver QuayField)

    @property
    def length(self) -> float:
        return sum(run.length for run in self.runs)


class QuayField(HeightField):
    """Grilla de alturas que conoce los muelles: en las celdas cortadas por un muelle, fuera del agua da la altura
    del borde (plana hasta el muro) y dentro, la del agua."""

    def __init__(self, base: HeightField, quays: Quays):
        super().__init__(base.x0, base.y0, base.dx, base.dy, base.heights)
        self.quays = quays
        shapely.prepare(quays.water)
        self.edge = unary_union([LineString(run.points) for run in quays.runs]).buffer(EDGE_MARGIN)
        shapely.prepare(self.edge)

    def sample(self, x, y) -> np.ndarray:
        z = super().sample(x, y)
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        shape = np.broadcast(x, y).shape
        xf, yf = np.broadcast_to(x, shape).ravel(), np.broadcast_to(y, shape).ravel()
        i = np.clip(((xf - self.x0) / self.dx).astype(np.int64), 0, self.nx - 2)
        j = np.clip(((yf - self.y0) / self.dy).astype(np.int64), 0, self.ny - 2)
        near = self.quays.touched[j, i]
        if not near.any():
            return z
        z = np.array(np.broadcast_to(z, shape), dtype=np.float64).ravel()
        k = np.nonzero(near)[0]
        cut = self.quays.cells[j[k], i[k]]
        wet = shapely.contains_xy(self.quays.water, xf[k], yf[k])
        wet[cut] &= ~shapely.contains_xy(self.edge, xf[k[cut]], yf[k[cut]])
        dry = k[~wet & cut]
        z[dry] = self.quays.top.sample(xf[dry], yf[dry])
        z[k[wet]] = self.quays.below.sample(xf[k[wet]], yf[k[wet]])  # el agua junto al muelle sigue a su nivel
        return z.reshape(shape) if shape else z[0]


def _runs_on_ring(flags: np.ndarray, closed: bool) -> list[tuple[int, int]]:
    """Tramos [a, b] de índices consecutivos en True; en un anillo, el último puede seguir en el primero."""
    n = len(flags)
    if not flags.any():
        return []
    if flags.all():
        return [(0, n - 1)]
    start = int(np.argmin(flags)) if closed else 0  # en un anillo se parte desde un punto que no es muelle
    order = np.roll(np.arange(n), -start)
    out, a = [], None
    for k, idx in enumerate(order):
        if flags[idx] and a is None:
            a = k
        if not flags[idx] and a is not None:
            out.append((a, k - 1))
            a = None
    if a is not None:
        out.append((a, n - 1))
    return [(int(order[a]), int(order[b])) for a, b in out]


def _fill_gaps(flags: np.ndarray, gap: int, closed: bool) -> np.ndarray:
    """Cierra los huecos cortos entre dos tramos en True."""
    flags = flags.copy()
    holes = _runs_on_ring(~flags, closed)
    n = len(flags)
    for a, b in holes:
        size = (b - a) % n + 1
        bounded = closed or (a > 0 and b < n - 1)
        if size <= gap and bounded and size < n:
            for k in range(size):
                flags[(a + k) % n] = True
    return flags


def _land_heights(hf: HeightField, wet: np.ndarray, radius: int = 3) -> np.ndarray:
    """Altura media de la tierra firme alrededor de cada vértice (sin contar los que tocan agua); nan si no hay."""
    h = np.where(wet, 0.0, hf.heights)
    w = (~wet).astype(np.float64)

    def box_sum(a):
        p = np.pad(a, radius)
        c = p.cumsum(0).cumsum(1)
        c = np.pad(c, ((1, 0), (1, 0)))
        k = 2 * radius + 1
        return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]

    total, count = box_sum(h), box_sum(w)
    return np.where(count > 0, total / np.maximum(count, 1e-9), np.nan)


def plan(levels, hf: HeightField, area, hard, soft, step: float, features: list | None = None) -> Quays | None:
    """Encuentra los muelles y deja listas las alturas. ``hard`` y ``soft`` son geometrías de suelo duro y blando;
    ``features``, si se dan, aportan los ``man_made=quay`` dibujados y el material de los muros."""
    forced, tagged = mapped(features or [])
    if forced is not None:
        shapely.prepare(forced)
    from .water import _touched_vertices

    water = levels.geom
    if water.is_empty:
        return None
    shapely.prepare(water)
    if hard is not None:
        shapely.prepare(hard)
    if soft is not None:
        shapely.prepare(soft)
    edge_of_map = area.boundary.buffer(0.75)
    wet = _touched_vertices(water, hf)
    land_mean = _land_heights(hf, wet)
    runs: list[Run] = []
    polys = [water] if isinstance(water, Polygon) else list(getattr(water, "geoms", []))
    for poly in polys:
        if not isinstance(poly, Polygon) or poly.buffer(-MIN_WATER_WIDTH / 2).is_empty:
            continue  # una zanja o un estero angosto: orilla natural
        for ring in [poly.exterior, *poly.interiors]:
            line = LineString(ring.coords).segmentize(SAMPLE)
            pts = np.asarray(line.coords)[:-1, :2]
            n = len(pts)
            if n < 4:
                continue
            nxt, prv = np.roll(pts, -1, axis=0), np.roll(pts, 1, axis=0)
            tangent = nxt - prv
            tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
            normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
            # Hacia tierra: el lado que no es agua.
            into_water = shapely.contains_xy(water, pts[:, 0] + normal[:, 0] * 0.6, pts[:, 1] + normal[:, 1] * 0.6)
            normal[into_water] *= -1
            probe = pts + normal * PROBE
            ok = shapely.contains_xy(area, probe[:, 0], probe[:, 1]) & ~shapely.contains_xy(water, probe[:, 0], probe[:, 1])
            ok &= ~shapely.intersects_xy(edge_of_map, pts[:, 0], pts[:, 1])  # el borde del mapa no es orilla
            is_hard = shapely.contains_xy(hard, probe[:, 0], probe[:, 1]) if hard is not None else np.zeros(n, bool)
            is_soft = shapely.contains_xy(soft, probe[:, 0], probe[:, 1]) if soft is not None else np.zeros(n, bool)
            is_mapped = shapely.contains_xy(forced, pts[:, 0], pts[:, 1]) if forced is not None else np.zeros(n, bool)
            flags = _fill_gaps(ok & ((is_hard & ~is_soft) | is_mapped), int(GAP / SAMPLE), closed=True) & ok
            for a, b in _runs_on_ring(flags, closed=True):
                idx = np.arange(a, a + (b - a) % n + 1) % n
                if len(idx) < 2 or (len(idx) - 1) * SAMPLE < MIN_RUN:
                    continue
                p, nl = pts[idx], normal[idx]
                inside = p - nl * 1.0
                level = levels.surface(inside[:, 0], inside[:, 1])
                level = np.where(np.isfinite(level), level, hf.sample(p[:, 0], p[:, 1]))
                far = p + nl * INLAND
                fi = np.clip(np.rint((far[:, 0] - hf.x0) / hf.dx).astype(int), 0, hf.nx - 1)
                fj = np.clip(np.rint((far[:, 1] - hf.y0) / hf.dy).astype(int), 0, hf.ny - 1)
                ground = land_mean[fj, fi]
                ground = np.where(np.isfinite(ground), ground, level + DEFAULT_FREEBOARD)
                top = np.clip(ground, level + MIN_FREEBOARD, level + MAX_FREEBOARD)
                if len(top) >= 5:  # sin escalones de un punto a otro
                    kernel = np.ones(5) / 5
                    top = np.convolve(np.pad(top, 2, mode="edge"), kernel, mode="valid")
                if len(idx) < n:  # un anillo entero de muelle (un estanque con borde de piedra) no tiene extremos
                    # Donde sigue la orilla natural, el muelle baja hasta el agua: sin escalón con la orilla de al lado.
                    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
                    # Donde el muelle llega al borde del mapa sigue más allá: ese extremo no baja.
                    at_edge = area.boundary.distance(Point(p[0])) < 3.0, area.boundary.distance(Point(p[-1])) < 3.0
                    start = np.full(len(along), np.inf) if at_edge[0] else along
                    finish = np.full(len(along), np.inf) if at_edge[1] else along[-1] - along
                    end = np.minimum(start, finish) / TAPER
                    ease = np.clip(end, 0.0, 1.0) ** 2 * (3 - 2 * np.clip(end, 0.0, 1.0))
                    top = level + 0.1 + (top - level - 0.1) * ease
                runs.append(Run(p, nl, level, top, _run_material(p, tagged)))
    if not runs:
        return None

    # Celdas que cruza algún muelle, y la altura del borde en cada uno de sus vértices.
    cells = np.zeros((hf.ny - 1, hf.nx - 1), dtype=bool)
    all_pts, all_top = [], []
    for run in runs:
        dense = np.asarray(LineString(run.points).segmentize(step / 4).coords)
        i = np.clip(((dense[:, 0] - hf.x0) / hf.dx).astype(int), 0, hf.nx - 2)
        j = np.clip(((dense[:, 1] - hf.y0) / hf.dy).astype(int), 0, hf.ny - 2)
        cells[j, i] = True
        all_pts.append(run.points)
        all_top.append(run.top)
    pts, tops = np.concatenate(all_pts), np.concatenate(all_top)
    verts = np.zeros((hf.ny, hf.nx), dtype=bool)
    verts[:-1, :-1] |= cells
    verts[1:, :-1] |= cells
    verts[:-1, 1:] |= cells
    verts[1:, 1:] |= cells
    jj, ii = np.nonzero(verts)
    vx, vy = hf.x0 + ii * hf.dx, hf.y0 + jj * hf.dy
    tree = shapely.STRtree(shapely.points(pts))
    nearest = tree.query_nearest(shapely.points(vx, vy), return_distance=False, all_matches=False)[1]
    height = tops[nearest]
    below = HeightField(hf.x0, hf.y0, hf.dx, hf.dy, hf.heights.copy())
    top_h = hf.heights.copy()
    dry = ~shapely.contains_xy(water, vx, vy)
    # Un vértice en tierra que también es esquina de una celda sin cortar con agua no sube: esa celda lo uniría con el
    # fondo y haría una rampa desde lo alto del muelle hasta el agua (donde el muelle termina o dobla).
    gx, gy = np.meshgrid(hf.x0 + np.arange(hf.nx) * hf.dx, hf.y0 + np.arange(hf.ny) * hf.dy)
    wet_v = shapely.contains_xy(water, gx, gy)
    wet_cell = wet_v[:-1, :-1] | wet_v[1:, :-1] | wet_v[:-1, 1:] | wet_v[1:, 1:]
    open_cell = wet_cell & ~cells
    held = np.zeros((hf.ny, hf.nx), dtype=bool)
    held[:-1, :-1] |= open_cell
    held[1:, :-1] |= open_cell
    held[:-1, 1:] |= open_cell
    held[1:, 1:] |= open_cell
    keep = dry & held[jj, ii]
    top_h[jj, ii] = np.where(dry, np.maximum(hf.heights[jj, ii], height), height)
    top_h[jj[keep], ii[keep]] = hf.heights[jj[keep], ii[keep]]
    dry &= ~keep
    raised = np.zeros((hf.ny, hf.nx), dtype=bool)
    raised[jj[dry], ii[dry]] = True
    touched = raised[:-1, :-1] | raised[1:, :-1] | raised[:-1, 1:] | raised[1:, 1:]
    quays = Quays(runs, water, cells, touched, HeightField(hf.x0, hf.y0, hf.dx, hf.dy, top_h), below)
    # La grilla común: los vértices en tierra de esas celdas suben al borde; los del agua quedan donde estaban.
    hf.heights[jj[dry], ii[dry]] = top_h[jj[dry], ii[dry]]
    quays.field = QuayField(hf, quays)
    return quays


def cut_cell_pieces(quays: Quays, i: int, j: int):
    """Las dos partes de una celda cortada por un muelle: (tierra, agua), cada una lista de polígonos."""
    from .layers import polygons_of

    hf = quays.top
    x0, y0 = hf.x0 + i * hf.dx, hf.y0 + j * hf.dy
    cell = shapely.box(x0, y0, x0 + hf.dx, y0 + hf.dy)
    return polygons_of(cell.difference(quays.water)), polygons_of(cell.intersection(quays.water))


def walls(quays: Quays, tile_m: float, material: str | None = None) -> tuple[MeshBuilder, MeshBuilder]:
    """El muro de cada muelle, desde el borde hasta bajo el agua, y la piedra de remate encima.

    Con ``material``, solo los tramos de ese material (ver ``Run.material``)."""
    wall, coping = MeshBuilder(), MeshBuilder()
    for run in quays.runs:
        if material is not None and run.material != material:
            continue
        p, nl, level, _ = run.points, run.land, run.level, run.top
        top = quays.field.sample(p[:, 0] + nl[:, 0] * 0.05, p[:, 1] + nl[:, 1] * 0.05)
        bottom = level - FLOOR_BELOW - 0.3
        dist = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        # Filas: borde, comienzo de la franja mojada, agua, fondo.
        rows = [top, np.minimum(top, level + WET_BAND), np.minimum(top, level + WET_BAND * 0.6), np.minimum(top, level + 0.12), bottom]
        shade = [(1.0, 1.0, 1.0), (0.82, 0.82, 0.78), (0.42, 0.46, 0.36), (0.3, 0.34, 0.27), (0.25, 0.28, 0.22)]
        n = len(p)
        pos = np.concatenate([np.column_stack([p, z]) for z in rows])
        col = np.concatenate([np.tile(c, (n, 1)) for c in shade])
        uv = np.concatenate([np.column_stack([dist / tile_m, -z / tile_m]) for z in rows])
        nrm = np.tile(np.column_stack([-nl, np.zeros(n)]), (len(rows), 1))
        idx = []
        for r in range(len(rows) - 1):
            a = r * n + np.arange(n - 1)
            b, c, d = a + 1, a + n + 1, a + n
            idx.append(np.stack([a, d, c, a, c, b], axis=1))  # visto desde el agua
        wall.add(pos, nrm, np.concatenate(idx).ravel(), uv, col)
        # Remate: una losa angosta sobre el borde, apenas más alta que el suelo.
        inner = p + nl * COPING_WIDTH
        outer = p - nl * 0.04
        z = top + COPING_HEIGHT
        cpos = np.concatenate([np.column_stack([outer, z]), np.column_stack([inner, z]), np.column_stack([outer, z - COPING_HEIGHT - 0.1])])
        cnrm = np.concatenate([np.tile([0.0, 0.0, 1.0], (n, 1)), np.tile([0.0, 0.0, 1.0], (n, 1)), np.column_stack([-nl, np.zeros(n)])])
        cuv = np.concatenate([np.column_stack([dist / 2.0, np.zeros(n)]), np.column_stack([dist / 2.0, np.full(n, COPING_WIDTH / 2.0)]),
                              np.column_stack([dist / 2.0, np.full(n, -0.08)])])  # fmt: skip
        a = np.arange(n - 1)
        top_faces = np.stack([a, a + 1, n + a + 1, a, n + a + 1, n + a], axis=1)
        front = np.stack([2 * n + a, 2 * n + a + 1, a + 1, 2 * n + a, a + 1, a], axis=1)
        coping.add(cpos, cnrm, np.concatenate([top_faces, front]).ravel(), cuv, np.ones((3 * n, 3)))
    return wall, coping


def hard_and_soft(features: list, records: list, ground_class) -> tuple[object, object]:
    """Suelo duro (calles, edificios, plazas, muelles dibujados) y blando (parques, pasto, playa, bosque) según OSM."""
    hard, soft = [], []
    roads = [f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString"]
    if roads:
        hard.append(unary_union(roads).buffer(7.0))
    for rec in records:
        hard.append(rec["poly"].buffer(3.0))
    for f in features:
        tags = f.tags
        if tags.get("man_made") in ("quay", "embankment") or tags.get("place") == "square" or tags.get("area:highway") or (
            tags.get("highway") in ("pedestrian", "footway") and tags.get("area") == "yes"
        ):
            hard.append(f.geom.buffer(2.0) if f.geom.geom_type == "LineString" else f.geom)
        elif f.kind in ("park", "wood") or tags.get("natural") in ("beach", "wetland", "sand", "scrub", "grassland", "shingle"):
            soft.append(f.geom)
        elif f.kind == "ground" and f.geom.geom_type in ("Polygon", "MultiPolygon"):
            name = ground_class(tags)
            if name in ("grass", "forest", "scrub", "farmland", "sand", "dirt"):
                soft.append(f.geom)
    hard_geom = unary_union([g for g in hard if not g.is_empty]) if hard else None
    soft_geom = unary_union([g for g in soft if g.geom_type in ("Polygon", "MultiPolygon")]) if soft else None
    return hard_geom, soft_geom


def keep_out(quays: Quays | None) -> tuple[object, object]:
    """Zonas vedadas a los cierres de OSM: el agua (ningún muro se levanta dentro de ella) y la franja de cada
    muelle, donde un muro o muro de contención mapeado repetiría el que ya se dibujó."""
    if quays is None:
        return None, None
    lines = unary_union([LineString(run.points) for run in quays.runs])
    return quays.water.buffer(-EDGE_MARGIN), lines.buffer(QUAY_STRIP)


def summary(quays: Quays | None) -> dict:
    if quays is None:
        return {"quays_m": 0}
    return {"quays_m": round(quays.length, 1), "quay_runs": len(quays.runs)}


__all__ = ["QuayField", "Quays", "cut_cell_pieces", "hard_and_soft", "keep_out", "plan", "summary", "walls"]
