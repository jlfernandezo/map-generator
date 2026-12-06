"""Costa baja: el terreno junto al mar no queda varios metros sobre el agua por error de la elevación.

La elevación abierta es gruesa y, junto al mar, poco fiable: sobre el agua interpola entre la tierra y el fondo, y
en la franja costera suele leer la explanada de un puerto, un malecón o una playa varios metros (a veces más de
diez) sobre su altura real. Cuando el mar se pone a su nivel, ese error queda como un acantilado que no existe.

Regla, igual en cualquier costa:

* se mira la tierra cada pocos metros a lo largo de la orilla del mar, a ``probe_m`` metros tierra adentro (la
  altura es la más baja de tres sondas, a 0,8, 1,6 y 2,4 veces esa distancia: un galpón o una pila de
  contenedores que la elevación cuenta como suelo no la engaña);
* si ahí OSM dice que el suelo es construido o de playa (a menos de 30 m de una calle, una vía férrea o un
  edificio, o dentro de un puerto, una zona industrial, un muelle, un rompeolas o la arena; o si la orilla
  corre recta 60 m o más con calles o edificios a menos de 150 m: un malecón o la explanada de un puerto que
  OSM no dibuja), el exceso sobre ``freeboard_m`` metros por encima del mar se resta del terreno;
* la resta es completa en la orilla y se desvanece suavemente hasta ``band_m`` metros tierra adentro, así el
  relieve de más atrás (los cerros) queda como estaba;
* un tramo de menos de 100 m sin bajar entre dos que bajan (una punta, el cabezo de un muelle) baja también;
* donde la tierra a esa distancia ya está más de ``max_drop_m`` sobre ese borde, es un acantilado o una ladera
  de verdad y no se toca; tampoco una costa natural sin esas marcas.
"""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import LineString
from shapely.ops import unary_union

from .terrain import HeightField

SAMPLE = 8.0  # distancia entre puntos de la orilla
LOW_LANDUSE = {"harbour", "port", "industrial", "commercial", "retail", "railway"}
LOW_NATURAL = {"beach", "sand", "shingle"}
LOW_MAN_MADE = {"quay", "breakwater", "pier", "groyne"}
NEAR_BUILT = 30.0  # a menos de esto de una calle, una vía o un edificio, el suelo es construido
PROBES = (0.8, 1.6, 2.4)  # sondas tierra adentro, en múltiplos de ``probe_m``
STRAIGHT_RUN = 60.0  # una orilla recta en este largo es obra (malecón, muelle, explanada)
STRAIGHTNESS = 0.985  # cuerda / recorrido para llamarla recta
NEAR_TOWN = 150.0  # ...si hay calles o edificios a menos de esto
GAP = 100.0  # un tramo sin bajar más corto que esto entre dos que bajan, baja también (una punta, el cabezo de un muelle)


def _bridge_gaps(drop: np.ndarray, gap: int) -> np.ndarray:
    """En un anillo, los tramos en cero de hasta ``gap`` puntos entre dos que bajan se rellenan interpolando."""
    n = len(drop)
    on = drop > 0.05
    if on.all() or not on.any():
        return drop
    out = drop.copy()
    start = int(np.argmax(on))  # se recorre desde un punto que baja
    k = 0
    while k < n:
        i = (start + k) % n
        if on[i]:
            k += 1
            continue
        j = k
        while j < n and not on[(start + j) % n]:
            j += 1
        length = j - k
        if length <= gap:
            a, b = drop[(start + k - 1) % n], drop[(start + j) % n]
            for m in range(length):
                out[(start + k + m) % n] = a + (b - a) * (m + 1) / (length + 1)
        k = j
    return out


def built_near(features: list, records: list) -> object | None:
    """Zona a ``NEAR_TOWN`` metros de alguna calle o edificio."""
    shapes = [f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString"] + [rec["poly"] for rec in records]
    return unary_union(shapes).buffer(NEAR_TOWN, quad_segs=2) if shapes else None


def straight(pts: np.ndarray, closed: bool = True) -> np.ndarray:
    """Para cada punto de la orilla (separados ``SAMPLE`` metros): ¿la orilla corre recta en ``STRAIGHT_RUN`` metros a su alrededor?"""
    n = len(pts)
    k = max(2, int(round(STRAIGHT_RUN / SAMPLE / 2)))
    if n < 2 * k + 1:
        return np.zeros(n, bool)
    ext = np.concatenate([pts[-k:], pts, pts[:k]]) if closed else np.pad(pts, ((k, k), (0, 0)), mode="edge")
    step = np.linalg.norm(np.diff(ext, axis=0), axis=1)
    run = np.concatenate([[0.0], np.cumsum(step)])
    arc = run[2 * k :] - run[: -2 * k]
    chord = np.linalg.norm(ext[2 * k :] - ext[: -2 * k], axis=1)
    return (arc > 0.8 * STRAIGHT_RUN) & (chord >= STRAIGHTNESS * np.maximum(arc, 1e-9))


def low_ground(features: list, records: list) -> object | None:
    """Suelo que OSM muestra bajo y construido (o playa): donde la orilla real está a pocos metros del agua."""
    shapes = []
    roads = [f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString"]
    if roads:
        shapes.append(unary_union(roads).buffer(NEAR_BUILT))
    shapes += [rec["poly"].buffer(NEAR_BUILT) for rec in records]
    for f in features:
        tags = f.tags
        if (
            tags.get("landuse") in LOW_LANDUSE
            or tags.get("industrial") == "port"
            or tags.get("natural") in LOW_NATURAL
            or tags.get("man_made") in LOW_MAN_MADE
            or f.kind in ("rail", "pier", "quay", "platform")
        ):
            g = f.geom
            shapes.append(g.buffer(NEAR_BUILT) if g.geom_type in ("LineString", "MultiLineString", "Point") else g)
    shapes = [s for s in shapes if not s.is_empty]
    return unary_union(shapes) if shapes else None


def ease(hf: HeightField, seas: list[tuple[object, float]], area, low, rule: dict, town=None) -> dict:
    """Baja la franja costera de ``hf`` en su lugar. ``seas``: [(geometría, nivel)]. Devuelve estadísticas."""
    stats = {"coast_lowered_m": 0.0, "coast_max_drop": 0.0}
    if not rule.get("enabled", True) or (low is None and town is None) or not seas:
        return stats
    band, probe = float(rule["band_m"]), float(rule["probe_m"])
    freeboard, max_drop = float(rule["freeboard_m"]), float(rule["max_drop_m"])
    for g in (low, town):
        if g is not None:
            shapely.prepare(g)
    edge_of_map = area.boundary.buffer(hf.dx)
    sea_union = unary_union([g for g, _ in seas])
    shapely.prepare(sea_union)
    pts_all, drop_all = [], []
    for geom, level in seas:
        for poly in getattr(geom, "geoms", [geom]):
            if poly.geom_type != "Polygon":
                continue
            for ring in [poly.exterior, *poly.interiors]:
                line = LineString(ring.coords).segmentize(SAMPLE)
                pts = np.asarray(line.coords)[:-1, :2]
                n = len(pts)
                if n < 3:
                    continue
                tangent = np.roll(pts, -1, axis=0) - np.roll(pts, 1, axis=0)
                tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
                normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
                wet = shapely.contains_xy(sea_union, pts[:, 0] + normal[:, 0] * 2, pts[:, 1] + normal[:, 1] * 2)
                normal[wet] *= -1  # hacia tierra
                inland = pts + normal * probe
                ok = shapely.contains_xy(area, inland[:, 0], inland[:, 1]) & ~shapely.contains_xy(sea_union, inland[:, 0], inland[:, 1])
                ok &= ~shapely.intersects_xy(edge_of_map, pts[:, 0], pts[:, 1])  # el borde del mapa no es costa
                built = shapely.contains_xy(low, inland[:, 0], inland[:, 1]) if low is not None else np.zeros(n, bool)
                if town is not None:  # una orilla recta junto a la ciudad es obra, aunque OSM no dibuje la explanada
                    built |= straight(pts) & shapely.contains_xy(town, inland[:, 0], inland[:, 1])
                ok &= built
                # El mínimo de tres sondas: una pila de contenedores o un galpón que la elevación cuenta como suelo no
                # hace pasar un muelle por acantilado.
                heights = np.min([hf.sample(pts[:, 0] + normal[:, 0] * probe * k, pts[:, 1] + normal[:, 1] * probe * k) for k in PROBES], axis=0)
                excess = heights - (level + freeboard)
                excess = np.where(ok & (excess > 0) & (excess <= max_drop), excess, 0.0)
                excess = _bridge_gaps(excess, int(GAP / SAMPLE))
                if n >= 5:  # sin saltos de un punto a otro
                    excess = np.convolve(np.pad(excess, 2, mode="wrap"), np.ones(5) / 5, mode="valid")
                pts_all.append(pts)
                drop_all.append(excess)
    if not pts_all:
        return stats
    pts, drops = np.concatenate(pts_all), np.concatenate(drop_all)
    if not (drops > 0.05).any():
        return stats
    gx, gy = np.meshgrid(hf.x0 + np.arange(hf.nx) * hf.dx, hf.y0 + np.arange(hf.ny) * hf.dy)
    gp = shapely.points(gx.ravel(), gy.ravel())
    near = shapely.dwithin(sea_union, gp, band) & ~shapely.contains_xy(sea_union, gx.ravel(), gy.ravel())
    idx = np.nonzero(near)[0]
    if not len(idx):
        return stats
    tree = shapely.STRtree(shapely.points(pts))
    _, nearest = tree.query_nearest(gp[idx], return_distance=False, all_matches=False)
    dist = shapely.distance(sea_union, gp[idx])
    t = np.clip(dist / band, 0.0, 1.0)
    fade = 1.0 - t * t * (3.0 - 2.0 * t)
    drop = drops[nearest] * fade
    flat = hf.heights.ravel()
    floor = np.minimum(flat[idx], min(level for _, level in seas))  # nunca bajo el mar
    flat[idx] = np.maximum(flat[idx] - drop, floor)
    hf.heights[:] = flat.reshape(hf.heights.shape)
    coast_len = float((drops > 0.05).sum()) * SAMPLE
    stats.update(coast_lowered_m=round(coast_len, 1), coast_max_drop=round(float(drops.max()), 2))
    return stats
