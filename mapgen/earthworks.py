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
