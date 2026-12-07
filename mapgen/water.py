"""Nivel del agua: lagos y mar planos, ríos que bajan parejo.

La elevación abierta trae ruido sobre el agua y en las orillas. Si el agua se apoya tal cual,
los lagos quedan inclinados y los ríos suben y bajan. Aquí se decide un nivel para cada cuerpo
de agua y se corrige la grilla de alturas bajo él:

* mar, lagos, embalses y estanques: un solo nivel por cuerpo, sacado de la elevación en la orilla;
* ríos, esteros y canales: un perfil que solo baja a lo largo del cauce (regresión monótona);
* toda celda del terreno que toca agua queda a ese nivel, así la orilla calza con el agua
  sin huecos y el agua nunca trepa una ladera.

Después de esto la grilla ``hf`` sigue significando lo mismo que antes («la superficie sobre la
que se apoya todo»): bajo el agua, es la superficie del agua. ``WaterLevels.surface`` la entrega
de forma explícita a quien la necesite.
"""

from __future__ import annotations

import numpy as np
import shapely
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from .terrain import HeightField

# Un canal es agua quieta: entre esclusas está a nivel.
FLOWING = {"river", "stream", "rapids", "drain", "ditch", "tidal_channel", "stream_pool"}
STREAM_WIDTHS = {"river": 14.0, "canal": 6.0}
# Ancho máximo creíble de un cauce dibujado como línea (los anchos de verdad van como área): más que esto es un
# error de unidades en OSM (``width=3000`` en milímetros) y se usa el ancho típico.
STREAM_MAX_WIDTHS = {"river": 1500.0, "canal": 120.0}
STREAM_MAX_WIDTH = 30.0  # arroyos, acequias, desagües
SEA_TOLERANCE = 3.0  # si la costa se lee a menos de esto de 0, el mar va a 0
# Pendiente máxima creíble según el ancho del cauce: un río ancho casi no tiene pendiente, y un escalón
# chico en su perfil es ruido de la elevación (un puente, un muelle). (ancho mínimo en metros, pendiente)
MAX_SLOPE = ((60.0, 0.001), (25.0, 0.004), (10.0, 0.02))
REAL_DROP = 3.0  # un desnivel mayor que esto sobre lo creíble es un salto de verdad y se respeta
POOL_DIFFERENCE = 2.5  # aguas quietas comunicadas cuyos niveles difieren menos que esto comparten uno solo
FLAT_NETWORK = 0.75  # un cauce cuyo perfil varía menos que esto se trata como agua quieta


def _polygons(geom) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 0.05 else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(_polygons(g))
    return out


def _lines(geom) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, LineString):
        return [geom] if geom.length > 0.5 else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(_lines(g))
    return out


def monotone_fit(values: np.ndarray, weights: np.ndarray | None = None) -> np.ndarray:
    """La secuencia que nunca sube más parecida a ``values`` (mínimos cuadrados con pesos)."""
    values = np.asarray(values, dtype=np.float64)
    weights = np.ones(len(values)) if weights is None else np.asarray(weights, dtype=np.float64)
    means: list[float] = []
    mass: list[float] = []
    count: list[int] = []
    for v, w in zip(values, weights):
        means.append(float(v))
        mass.append(float(w))
        count.append(1)
        # Dos tramos seguidos que suben se funden en su promedio.
        while len(means) > 1 and means[-2] < means[-1]:
            m1, w1, c1 = means.pop(), mass.pop(), count.pop()
            means[-1] = (means[-1] * mass[-1] + m1 * w1) / (mass[-1] + w1)
            mass[-1] += w1
            count[-1] += c1
    return np.repeat(means, count)


def limit_slope(levels: np.ndarray, spacing: float, width: float) -> np.ndarray:
    """Baja las puntas de un perfil (que ya no sube) hasta la pendiente creíble para ese ancho de cauce."""
    slope = next((s for w, s in MAX_SLOPE if width >= w), None)
    if slope is None or len(levels) < 2:
        return levels
    lowered = levels.copy()
    for k in range(len(lowered) - 2, -1, -1):  # desde aguas abajo: cada punto, a lo más un poco sobre el siguiente
        lowered[k] = min(lowered[k], lowered[k + 1] + slope * spacing)
    return np.where(levels - lowered > REAL_DROP, levels, lowered)


def stream_width(tags: dict) -> float:
    from .osm import parse_length

    kind = tags.get("waterway", "")
    width = parse_length(tags.get("width"))
    if width is None or width <= 0 or width > STREAM_MAX_WIDTHS.get(kind, STREAM_MAX_WIDTH):
        return STREAM_WIDTHS.get(kind, 2.5)
    return width


def is_flowing(tags: dict) -> bool | None:
    """¿Agua que corre? ``None`` si las etiquetas no lo dicen."""
    if tags.get("waterway") == "riverbank" or tags.get("water") in FLOWING:
        return True
    if tags.get("water") or tags.get("landuse") in ("reservoir", "basin"):
        return False
    return None


class WaterLevels:
    """Resultado: la geometría de cada clase de agua y el nivel de cada cuerpo."""

    def __init__(self, hf: HeightField):
        self.hf = hf
        self.still = Polygon()  # mar, lagos, estanques: planos
        self.flowing = Polygon()  # ríos, esteros, canales: bajan a lo largo del cauce
        self.bodies: list[dict] = []  # {"kind", "geom", "level" | ("min", "max")}
        self.changed_cells = 0

    @property
    def geom(self):
        return unary_union([self.still, self.flowing])

    def shift(self, dz: float) -> None:
        """Mueve los niveles guardados junto con la grilla (cuando el origen pasa a altura 0)."""
        for body in self.bodies:
            for key in ("level", "min", "max"):
                if key in body:
                    body[key] += dz

    def surface(self, x, y) -> np.ndarray:
        """Altura de la superficie del agua en cada punto; ``nan`` donde no hay agua."""
        x, y = np.atleast_1d(np.asarray(x, dtype=np.float64)), np.atleast_1d(np.asarray(y, dtype=np.float64))
        out = np.full(x.shape, np.nan)
        geom = self.geom
        if not geom.is_empty:
            wet = shapely.contains_xy(geom, x, y)
            out[wet] = self.hf.sample(x[wet], y[wet])
        return out

    def summary(self) -> dict:
        rows = []
        for body in sorted(self.bodies, key=lambda b: -b["geom"].area)[:12]:
            row = {"kind": body["kind"], "area_m2": round(float(body["geom"].area))}
            if "level" in body:
                row["level_m"] = round(float(body["level"]), 2)
            else:
                row["level_m"] = [round(float(body["max"]), 2), round(float(body["min"]), 2)]  # de aguas arriba a aguas abajo
            rows.append(row)
        return {"bodies": len(self.bodies), "levelled_terrain_cells": int(self.changed_cells), "largest": rows}


def _still_level(poly: Polygon, hf: HeightField, step: float, area) -> float:
    """Nivel de un cuerpo de agua quieta: la parte baja de lo que se lee en su orilla.

    Si el interior viene plano en la elevación (muchas fuentes ya aplanan los lagos) y calza con
    la orilla, vale ese valor; si viene con fondo marino o ruido, manda la orilla.
    """
    shore = poly.boundary
    if area is not None:
        inner = shore.difference(area.boundary.buffer(step * 0.5))  # el borde del mapa no es orilla
        shore = inner if not inner.is_empty and inner.length > 4 * step else shore
    pts = np.array([c for line in _lines(shore) for c in line.segmentize(step).coords])
    if not len(pts):
        pts = np.asarray(poly.exterior.coords)
    edge = float(np.percentile(hf.sample(pts[:, 0], pts[:, 1]), 10))
    x0, y0, x1, y1 = poly.bounds
    xs = np.arange(np.ceil((x0 - hf.x0) / hf.dx), np.floor((x1 - hf.x0) / hf.dx) + 1) * hf.dx + hf.x0
    ys = np.arange(np.ceil((y0 - hf.y0) / hf.dy), np.floor((y1 - hf.y0) / hf.dy) + 1) * hf.dy + hf.y0
    if len(xs) and len(ys) and len(xs) * len(ys) < 4_000_000:
        gx, gy = np.meshgrid(xs, ys)
        core = poly.buffer(-2.0 * step)
        if not core.is_empty:
            keep = shapely.contains_xy(core, gx, gy)
            if keep.sum() >= 12:
                inside = hf.sample(gx[keep], gy[keep])
                low, mid, high = np.percentile(inside, [10, 50, 90])
                if high - low < 0.5 and abs(mid - edge) < 2.0:
                    return float(mid)
    return edge


def _pool_levels(fixed: list, n_sea: int, lines: list, step: float) -> list:
    """Aguas quietas comunicadas (por un cauce, o separadas solo por un puente) comparten nivel.

    Una diferencia chica entre ellas es ruido de la elevación; una grande (una esclusa, una presa) se respeta.
    Los primeros ``n_sea`` cuerpos son mar y su nivel no se toca.
    """
    if len(fixed) < 2:
        return fixed
    geoms = [g for g, _ in fixed]
    tree = shapely.STRtree(geoms)
    pairs = set()
    a, b = tree.query(geoms, predicate="dwithin", distance=2.0 * step)
    pairs.update((int(i), int(j)) for i, j in zip(a, b) if i < j)
    for line in lines:
        touched = sorted(int(i) for i in tree.query(line, predicate="intersects"))
        pairs.update((i, j) for k, i in enumerate(touched[:40]) for j in touched[k + 1 : 40])
    group = list(range(len(fixed)))

    def find(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    def level_of(members: list[int]) -> float:
        seas = [m for m in members if m < n_sea]
        if seas:
            return fixed[seas[0]][1]
        order = sorted(members, key=lambda m: fixed[m][1])
        areas = np.cumsum([geoms[m].area for m in order])
        return fixed[order[int(np.searchsorted(areas, areas[-1] / 2.0))]][1]  # mediana ponderada por superficie

    members = {i: [i] for i in range(len(fixed))}
    levels = {i: fixed[i][1] for i in range(len(fixed))}
    # De la pareja más parecida a la menos: así un cuerpo no arrastra a otro lejano de a poco.
    merged = True
    while merged:
        merged = False
        for i, j in sorted(pairs, key=lambda p: abs(levels[find(p[0])] - levels[find(p[1])])):
            ri, rj = find(i), find(j)
            if ri == rj or abs(levels[ri] - levels[rj]) > POOL_DIFFERENCE:
                continue
            if any(m < n_sea for m in members[ri]) and any(m < n_sea for m in members[rj]) and levels[ri] != levels[rj]:
                continue
            group[rj] = ri
            members[ri] += members.pop(rj)
            levels[ri] = level_of(members[ri])
            merged = True
    return [(g, float(levels[find(i)])) for i, (g, _) in enumerate(fixed)]


def _touched_vertices(geom, hf: HeightField) -> np.ndarray:
    """Vértices de la grilla que son esquina de alguna celda que toca ``geom``."""
    cells_x, cells_y = hf.nx - 1, hf.ny - 1
    sub = 4 if max(cells_x, cells_y) <= 1500 else 2 if max(cells_x, cells_y) <= 4000 else 1
    image = Image.new("L", (cells_x * sub, cells_y * sub), 0)
    draw = ImageDraw.Draw(image)

    def px(coords):
        pts = np.asarray(coords, dtype=float)[:, :2]
        return list(zip(((pts[:, 0] - hf.x0) / hf.dx * sub).tolist(), ((pts[:, 1] - hf.y0) / hf.dy * sub).tolist()))

    polys = _polygons(geom)
    for poly in polys:
        draw.polygon(px(poly.exterior.coords), fill=1, outline=1)
    for poly in polys:
        for hole in poly.interiors:
            if Polygon(hole).area > (2.0 * hf.dx) ** 2:  # las islas chicas quedan al nivel del agua
                draw.polygon(px(hole.coords), fill=0, outline=1)
    mask = np.asarray(image, dtype=bool)
    cells = mask.reshape(cells_y, sub, cells_x, sub).any(axis=(1, 3))
    verts = np.zeros((hf.ny, hf.nx), dtype=bool)
    verts[:-1, :-1] |= cells
    verts[1:, :-1] |= cells
    verts[:-1, 1:] |= cells
    verts[1:, 1:] |= cells
    return verts


def level_water(features: list, sea, hf: HeightField, area, step: float) -> WaterLevels:
    """Decide el nivel de cada cuerpo de agua y deja la grilla ``hf`` a ese nivel bajo el agua (la modifica)."""
    result = WaterLevels(hf)
    raw = HeightField(hf.x0, hf.y0, hf.dx, hf.dy, hf.heights.copy())
    water_polys = [f for f in features if f.kind == "water" and f.geom.geom_type in ("Polygon", "MultiPolygon")]
    streams = [f for f in features if f.kind == "waterway" and f.tags.get("tunnel") not in ("yes", "culvert") and f.geom.geom_type == "LineString"]
    stream_lines = [(f, line) for f in streams for line in _lines(f.geom.intersection(area))]

    # ---- qué es agua quieta y qué corre
    still_parts, flowing_parts = [], []
    for f in water_polys:
        geom = f.geom.intersection(area)
        if geom.is_empty:
            continue
        flows = is_flowing(f.tags)
        if flows is None:
            # Sin etiqueta: corre si un cauce la recorre y su orilla tiene desnivel de verdad.
            flows = False
            corners = np.asarray(geom.minimum_rotated_rectangle.exterior.coords)
            long_side = float(max(np.linalg.norm(corners[1] - corners[0]), np.linalg.norm(corners[2] - corners[1])))
            through = sum(line.intersection(geom).length for _, line in stream_lines if line.intersects(geom))
            if through > max(30.0, 0.5 * long_side):
                pts = np.array([c for line in _lines(geom.boundary) for c in line.segmentize(step).coords])
                low, high = np.percentile(raw.sample(pts[:, 0], pts[:, 1]), [10, 90])
                flows = bool(high - low > 3.0)
        (flowing_parts if flows else still_parts).append(geom)

    fixed: list[tuple[object, float]] = []  # cuerpos de nivel único: (geometría, nivel)
    for poly in _polygons(sea):
        coast = poly.boundary.difference(area.boundary.buffer(step * 0.5))
        level = 0.0
        if not coast.is_empty:
            pts = np.array([c for line in _lines(coast) for c in line.segmentize(step).coords])
            if len(pts):
                seen = float(np.percentile(raw.sample(pts[:, 0], pts[:, 1]), 10))
                # Un «mar» interior (Caspio, mar Muerto) no está a nivel 0: ahí manda la orilla.
                level = seen if abs(seen) > SEA_TOLERANCE else 0.0
        fixed.append((poly, level))
        result.bodies.append({"kind": "sea", "geom": poly, "level": level})
    sea_union = unary_union([g for g, _ in fixed]) if fixed else Polygon()
    still_union = unary_union(still_parts).difference(sea_union) if still_parts else Polygon()
    for poly in _polygons(still_union):
        level = _still_level(poly, raw, step, area)
        fixed.append((poly, level))
        result.bodies.append({"kind": "still", "geom": poly, "level": level})
    # Lo que comunica: cada red de cauces (líneas y polígonos de río que se tocan) es un solo enlace.
    network = unary_union([line.buffer(0.5) for _, line in stream_lines] + [poly.buffer(2.0 * step) for poly in flowing_parts])
    links = _polygons(network)
    fixed = _pool_levels(fixed, len(_polygons(sea)), links, step)
    for body, (_, level) in zip(result.bodies, fixed):
        body["level"] = level
    result.still = unary_union([g for g, _ in fixed]) if fixed else Polygon()
    fixed_tree = shapely.STRtree([g for g, _ in fixed]) if fixed else None

    # ---- cauces: polígonos de río y líneas ensanchadas
    from .layers import buffer_lines

    flowing = list(flowing_parts)
    if streams:
        flowing.append(buffer_lines([(f.geom, stream_width(f.tags)) for f in streams], area))
    flowing_geom = unary_union(flowing).intersection(area).difference(result.still) if flowing else Polygon()
    result.flowing = flowing_geom

    # Un polígono de río sin línea de cauce recibe un eje propio, a lo largo de su lado mayor.
    profile_lines: list[tuple[int, LineString, float]] = []  # (prioridad, línea, ancho del cauce)
    river_polys = _polygons(unary_union(flowing_parts)) if flowing_parts else []
    for f, line in stream_lines:
        width = stream_width(f.tags)
        for poly in river_polys:
            if line.intersects(poly):
                # Dentro de un polígono de río el ancho real es el del polígono: superficie / largo de cauce.
                inside = sum(other.intersection(poly).length for _, other in stream_lines if other.intersects(poly))
                width = max(width, poly.area / max(inside, 1.0))
        if f.tags.get("waterway") == "canal":
            width = max(width, MAX_SLOPE[0][0])  # un canal no tiene pendiente, sea del ancho que sea
        profile_lines.append((0 if f.tags.get("waterway") in ("river", "canal") else 1, line, width))
    for poly in river_polys:
        if any(line.intersects(poly) for _, line, _ in profile_lines):
            continue
        corners = np.asarray(poly.minimum_rotated_rectangle.exterior.coords)[:4]
        a, b = corners[1] - corners[0], corners[2] - corners[1]
        if np.linalg.norm(a) < np.linalg.norm(b):
            a, b = b, a
        mid0 = corners.mean(axis=0) - a / 2
        profile_lines.append((2, LineString([mid0, mid0 + a]), float(np.linalg.norm(b))))

    sample_xy: list[np.ndarray] = []
    sample_z: list[np.ndarray] = []
    sample_pin: list[np.ndarray] = []  # nivel del lago o mar por el que pasa cada punto (nan si ninguno)
    spacing = max(1.0, step / 2.0)
    profile_lines.sort(key=lambda item: (item[0], -item[1].length))
    for _, line, width in profile_lines:
        count = max(2, int(np.ceil(line.length / spacing)) + 1)
        pts = np.array([line.interpolate(d).coords[0] for d in np.linspace(0.0, line.length, count)])
        z = raw.sample(pts[:, 0], pts[:, 1])
        if len(z) >= 3:  # mediana de tres: quita puntas sueltas (un puente, una grúa)
            z = z.copy()
            z[1:-1] = np.median(np.stack([z[:-2], z[1:-1], z[2:]]), axis=0)
        weight = np.ones(len(z))
        # Donde el cauce pasa por un lago o llega al mar, su nivel es el de ese cuerpo.
        if fixed_tree is not None:
            hit_pt, hit_body = fixed_tree.query(shapely.points(pts), predicate="intersects")
            for p, b in zip(hit_pt, hit_body):
                z[p], weight[p] = fixed[int(b)][1], 1000.0
        pinned = np.where(weight >= 1000.0, z, np.nan)
        # Y donde se junta con un cauce ya resuelto, el de ese cauce.
        if sample_xy:
            known_xy, known_z = np.concatenate(sample_xy), np.concatenate(sample_z)
            known = shapely.STRtree(shapely.points(known_xy))
            near_pt, near_known = known.query_nearest(shapely.points(pts), max_distance=1.5 * step)
            for p, k in zip(near_pt, near_known):
                if weight[p] < 1000.0:
                    z[p], weight[p] = known_z[k], 200.0
        down = monotone_fit(z, weight)
        up = monotone_fit(z[::-1], weight[::-1])[::-1]
        # OSM dibuja los cauces aguas abajo; solo se invierte si la elevación lo contradice con claridad.
        err_down, err_up = float((weight * (down - z) ** 2).sum()), float((weight * (up - z) ** 2).sum())
        gap = line.length / (count - 1)
        fit = limit_slope(up[::-1], gap, width)[::-1] if err_up < 0.5 * err_down - 1e-9 else limit_slope(down, gap, width)
        sample_xy.append(pts)
        sample_z.append(fit)
        sample_pin.append(pinned)

    if not flowing_geom.is_empty and sample_xy:
        all_xy, all_z, all_pin = np.concatenate(sample_xy), np.concatenate(sample_z), np.concatenate(sample_pin)
        tree = shapely.STRtree(shapely.points(all_xy))
        for poly in _polygons(flowing_geom):
            near = tree.query(poly.buffer(1.5 * step), predicate="intersects")
            if not len(near):
                near = np.array([tree.nearest(poly.representative_point())])
            low, high = float(all_z[near].min()), float(all_z[near].max())
            if high - low < FLAT_NETWORK:
                # Canales y ríos de llanura: un solo nivel para toda la red, sin escalones en las uniones.
                pins = all_pin[near][np.isfinite(all_pin[near])]
                all_z[near] = float(np.median(pins)) if len(pins) else float(np.median(all_z[near]))
                result.bodies.append({"kind": "flowing", "geom": poly, "level": float(all_z[near][0])})
            else:
                result.bodies.append({"kind": "flowing", "geom": poly, "min": low, "max": high})
    else:
        all_xy, all_z, tree = np.zeros((0, 2)), np.zeros(0), None

    # ---- la grilla bajo el agua: cada celda que toca agua queda al nivel de su cuerpo
    everything = result.geom
    if everything.is_empty:
        return result
    wet = _touched_vertices(everything, hf)
    jj, ii = np.nonzero(wet)
    if not len(jj):
        return result
    vx, vy = hf.x0 + ii * hf.dx, hf.y0 + jj * hf.dy
    points = shapely.points(vx, vy)
    level = np.full(len(jj), np.nan)
    reach = np.full(len(jj), np.inf)
    if fixed_tree is not None:
        idx_pt, idx_body = fixed_tree.query_nearest(points, max_distance=3.0 * step, return_distance=False, all_matches=False)
        dist = shapely.distance(points[idx_pt], np.array([g for g, _ in fixed], dtype=object)[idx_body])
        level[idx_pt], reach[idx_pt] = np.array([lv for _, lv in fixed])[idx_body], dist
    if tree is not None and not flowing_geom.is_empty:
        idx_pt, idx_s = tree.query_nearest(points, return_distance=False, all_matches=False)
        shapely.prepare(flowing_geom)
        dist = shapely.distance(points[idx_pt], flowing_geom)
        closer = dist < reach[idx_pt]
        level[idx_pt[closer]] = all_z[idx_s[closer]]
    ok = np.isfinite(level)
    before = hf.heights[jj[ok], ii[ok]].copy()
    hf.heights[jj[ok], ii[ok]] = level[ok]
    result.changed_cells = int((np.abs(before - level[ok]) > 0.02).sum())
    return result
