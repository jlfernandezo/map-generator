"""Trincheras y terraplenes: el terreno se excava o se rellena bajo las vías que OSM marca así.

La elevación abierta tiene unos 30 m de detalle: no ve la zanja por la que corre una vía en trinchera
(``cutting=*``) ni el terraplén sobre el que va otra (``embankment=*``). Donde OSM los anota, en cualquier país:

* la faja de la vía (su ancho, con banquinas) baja ``cutting_depth`` o sube ``embankment_height`` metros
  respecto del terreno;
* a cada lado, un talud de tierra (``slope``: metros de base por metro de alto) une la faja con el terreno;
* en los extremos del tramo marcado la diferencia se reduce hasta cero, con la pendiente de la vía;
* ``cutting=left|right`` o ``embankment=left|right`` (solo un lado) dejan la mitad de la diferencia;
* nada cambia bajo los edificios ni bajo el agua, ni en puentes y túneles.

El terreno modificado es el mismo que leen las calles, las vías y todo lo demás, así que caen solos en la zanja.
"""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import LineString

from .terrain import HeightField

SIDES = {"yes": 1.0, "both": 1.0, "left": 0.5, "right": 0.5}


def _side(value) -> float:
    return SIDES.get(str(value or "").lower(), 0.0)


def _half_width(f, rules: dict) -> float:
    """Media faja de la vía: calzada y veredas, o las vías del tren con su balasto."""
    tags = f.tags
    if f.kind == "rail":
        try:
            tracks = max(1, int(float(tags.get("tracks", "1"))))
        except ValueError:
            tracks = 1
        return 2.2 + (tracks - 1) * float(rules["rails"]["track_spacing"]) / 2
    from .streets import classify_way

    way = classify_way(f, rules)
    if way is None:
        return 0.0
    return way.width / 2 + max(way.sidewalk_left, way.sidewalk_right) + 0.5


def _skip(tags: dict) -> bool:
    if tags.get("bridge") not in (None, "no") or tags.get("tunnel") not in (None, "no") or tags.get("covered") == "yes":
        return True
    try:
        return float(tags.get("layer", "0")) < 0
    except ValueError:
        return False


def works(features: list) -> list:
    """Las vías marcadas como trinchera o terraplén: (feature, signo, fracción). Signo -1 excava, +1 rellena."""
    out = []
    for f in features:
        if f.kind not in ("road", "rail") or not isinstance(f.geom, LineString) or _skip(f.tags):
            continue
        cut, fill = _side(f.tags.get("cutting")), _side(f.tags.get("embankment"))
        if cut:
            out.append((f, -1.0, cut))
        elif fill:
            out.append((f, 1.0, fill))
    return out


def apply(hf: HeightField, features: list, rules: dict, keep_out=None) -> dict:
    """Excava y rellena ``hf`` en su lugar. ``keep_out``: geometría donde el terreno no se toca (edificios, agua).

    Devuelve cuántos tramos de cada tipo se hicieron y cuánto se movió el suelo como máximo."""
    rule = rules["earthworks"]
    stats = {"cuttings": 0, "embankments": 0, "max_change": 0.0}
    items = works(features)
    if not rule.get("enabled", True) or not items:
        return stats
    slope = float(rule["slope"])
    grades = {"rail": float(rule["rail_grade"]), "road": float(rule["road_grade"])}
    xs = hf.x0 + np.arange(hf.nx) * hf.dx
    ys = hf.y0 + np.arange(hf.ny) * hf.dy
    base = hf.heights.copy()
    lowest = np.zeros_like(base)  # cuánto baja cada nodo (lo más hondo manda)
    highest = np.zeros_like(base)  # cuánto sube (lo más alto manda)
    blocked = None
    if keep_out is not None and not keep_out.is_empty:
        shapely.prepare(keep_out)
    for f, sign, share in items:
        half = _half_width(f, rules)
        if half <= 0:
            continue
        line = f.geom
        depth = float(rule["cutting_depth" if sign < 0 else "embankment_height"]) * share
        if f.kind == "road":
            depth *= float(rule["road_share"])
        ramp = depth / grades[f.kind]
        reach = half + depth * slope + hf.dx
        x0, y0, x1, y1 = line.buffer(reach).bounds
        i0, i1 = np.searchsorted(xs, x0), np.searchsorted(xs, x1, side="right")
        j0, j1 = np.searchsorted(ys, y0), np.searchsorted(ys, y1, side="right")
        if i1 <= i0 or j1 <= j0:
            continue
        gx, gy = np.meshgrid(xs[i0:i1], ys[j0:j1])
        pts = shapely.points(gx.ravel(), gy.ravel())
        lateral = shapely.distance(line, pts).reshape(gx.shape)
        along = shapely.line_locate_point(line, pts).reshape(gx.shape)
        # Hacia los extremos del tramo la diferencia se reduce, con la pendiente de la vía.
        taper = np.clip(np.minimum(along, line.length - along) / max(ramp, 1e-6), 0.0, 1.0)
        change = depth * taper * taper * (3.0 - 2.0 * taper)
        # Faja completa hasta ``half``; desde ahí el talud, que llega al terreno a ``change * slope`` metros.
        run = np.maximum(change * slope, 1e-6)
        weight = np.clip(1.0 - (lateral - half) / run, 0.0, 1.0)
        delta = change * weight
        if keep_out is not None and not keep_out.is_empty:
            blocked = shapely.contains_xy(keep_out, gx, gy)
            delta[blocked] = 0.0
        view = (slice(j0, j1), slice(i0, i1))
        if sign < 0:
            lowest[view] = np.maximum(lowest[view], delta)
            stats["cuttings"] += 1
        else:
            highest[view] = np.maximum(highest[view], delta)
            stats["embankments"] += 1
    hf.heights[:] = base - lowest + highest
    stats["max_change"] = float(max(lowest.max(), highest.max()))
    return stats


def road_bench(hf: HeightField, features, rules, rail_index, protected=None):
    """Atenúa el peralte espurio de avenidas sobre ladera cerca del tren.

    El modelo de elevación mezcla calzada y talud. Difundir las alturas solo
    dentro de la faja vial une los dos sentidos sin arrastrar la ladera.
    La pendiente longitudinal por sí sola no activa la corrección.
    """
    from .streets import classify_way
    from .terrain import _gaussian_blur, _slide

    cell = max(hf.dx, hf.dy)
    if rail_index is None or cell > 6 or min(hf.heights.shape) < 3:
        return
    roads = []
    for f in features:
        if f.kind != "road" or not isinstance(f.geom, LineString) or _skip(f.tags):
            continue
        if f.tags.get("highway") not in ("motorway", "trunk", "primary", "secondary"):
            continue
        if any(f.tags.get(k, "no") != "no" for k in ("cutting", "embankment", "incline")):
            continue
        way = classify_way(f, rules)
        if way and way.width >= 6 and f.geom.length >= cell and len(rail_index.query(f.geom, predicate="dwithin", distance=220)):
            roads.append((f.geom, way.width / 2))
    if not roads:
        return

    lanes = np.zeros_like(hf.heights)
    steep = np.zeros_like(lanes)
    xs = hf.x0 + np.arange(hf.nx) * hf.dx
    ys = hf.y0 + np.arange(hf.ny) * hf.dy
    for line, half in roads:
        x0, y0, x1, y1 = line.bounds
        reach = half + cell * 2.5
        i, end_i = np.searchsorted(xs, [x0 - reach, x1 + reach])
        j, end_j = np.searchsorted(ys, [y0 - reach, y1 + reach])
        if i == end_i or j == end_j:
            continue
        # Limitar la memoria para avenidas que cruzan todo un mapa en diagonal.
        for start in range(j, end_j, 64):
            gx, gy = np.meshgrid(xs[i:end_i], ys[start:min(start + 64, end_j)])
            pts = shapely.points(gx, gy)
            dist = shapely.distance(line, pts)
            ix = np.where(dist < reach)
            if not len(ix[0]):
                continue
            at = shapely.line_locate_point(line, pts[ix])
            a = shapely.get_coordinates(shapely.line_interpolate_point(line, np.maximum(0, at - 3)))
            b = shapely.get_coordinates(shapely.line_interpolate_point(line, at + 3))
            dx, dy = ((b - a) / np.maximum(1e-6, np.linalg.norm(b - a, axis=1))[:, None]).T
            x, y = shapely.get_coordinates(shapely.line_interpolate_point(line, at)).T
            cross = abs(hf.sample(x - dy * half, y + dx * half) - hf.sample(x + dy * half, y - dx * half)) / (2 * half)
            row, col = ix[0] + start, ix[1] + i
            weight = np.clip((reach - dist[ix]) / (1.5 * cell), 0, 1)
            lanes[row, col] = np.maximum(lanes[row, col], weight)
            steep[row, col] = np.maximum(steep[row, col], np.clip((cross - 0.055) / 0.065, 0, 1))
    if not steep.any():
        return
    y, x = np.where(lanes > 0)
    points = shapely.points(xs[x], ys[y])
    near = rail_index.query(points, predicate="dwithin", distance=220)[0]
    keep = np.zeros(len(points), dtype=bool)
    keep[near] = True
    keep[rail_index.query(points, predicate="dwithin", distance=cell * 1.42)[0]] = False
    if protected:
        keep[shapely.STRtree(protected).query(points, predicate="intersects")[0]] = False
    lanes[y[~keep], x[~keep]] = 0
    # Promedio normalizado entre muestras de la misma faja. Un camino sin
    # conexión al otro lado de una quebrada no participa en el promedio.
    mask = (lanes >= 0.96).astype(float)
    if not mask.any():
        return
    strength = _gaussian_blur(_slide(steep, 5, np.max), 1.3)
    row, col = np.where(mask)
    offsets = np.array([[0, 1], [1, 0], [-1, 0], [0, -1]])
    yy = np.clip(row[:, None] + offsets[:, 0], 0, hf.ny - 1)
    xx = np.clip(col[:, None] + offsets[:, 1], 0, hf.nx - 1)
    ix = np.zeros(mask.shape, dtype=int)
    ix[row, col] = np.arange(len(row))
    adjacent = np.where(mask[yy, xx], ix[yy, xx], np.arange(len(row))[:, None])
    source = hf.heights[row, col]
    z = source
    for _ in range(min(110, max(6, round(1100 / cell**2)))):
        # En una ladera se prefiere desmontar la parte alta a elevar la carretera
        # sobre el borde bajo. Acotar el relleno y el corte en ambas direcciones.
        z = np.clip(z[adjacent].mean(axis=1), source - 8, source + 0.65)
    delta = np.zeros_like(lanes)
    delta[row, col] = z - source
    # Desvanecer el desnivel hasta la primera fila fuera de la calzada.
    border = (lanes > 0) & (mask == 0)
    delta[border] = (_gaussian_blur(delta, 1) / np.maximum(0.05, _gaussian_blur(mask, 1)))[border]
    hf.heights += lanes * strength * np.clip(delta, -8, 0.65)
    return (strength > 0.12) & (lanes > 0)
