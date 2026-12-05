"""Cierres: rejas, muros, setos y defensas camineras (``barrier=*`` en OpenStreetMap)."""

from __future__ import annotations

import numpy as np
from shapely.geometry import LineString
from shapely.ops import unary_union

from .gltf import MeshBuilder
from .layers import parse_colour, polygons_of
from .osm import Feature, parse_length
from .terrain import HeightField

# tipo -> (alto, espesor, malla). Espesor 0: una lámina calada que se ve por ambos lados.
KINDS = {
    "fence": (1.6, 0.0, "Fences"),
    "handrail": (1.0, 0.0, "Fences"),
    "wall": (2.0, 0.3, "Walls"),
    "retaining_wall": (1.5, 0.4, "Walls"),
    "city_wall": (6.0, 1.6, "Walls"),
    "jersey_barrier": (0.8, 0.5, "Walls"),
    "guard_rail": (0.75, 0.12, "Walls"),
    "hedge": (1.4, 0.9, "Hedges"),
}
QUERY_VALUES = "|".join(KINDS)
COLOURS = {"Walls": [0.80, 0.77, 0.72], "Hedges": [0.62, 0.86, 0.50], "Fences": [0.42, 0.44, 0.42]}
STEP = 3.0


def _lines(geom) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom] if geom.length > 0.5 else []
    if geom.geom_type == "Polygon":
        return [LineString(ring.coords) for ring in (geom.exterior, *geom.interiors)]
    return [line for part in getattr(geom, "geoms", []) for line in _lines(part)]


def _wall(mesh: MeshBuilder, a: np.ndarray, b: np.ndarray, normal: np.ndarray, colour, height: float) -> None:
    """Cara entre los bordes ``a`` (abajo) y ``b`` (arriba), tramo a tramo."""
    n = len(a) - 1
    quads = np.stack([a[:-1], a[1:], b[1:], b[:-1]], axis=1).reshape(-1, 3)
    run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1))])
    low, high = np.zeros(n), np.full(n, height)
    uv = np.stack([np.column_stack([run[:-1], low]), np.column_stack([run[1:], low]), np.column_stack([run[1:], high]), np.column_stack([run[:-1], high])], axis=1)
    base = np.arange(n) * 4
    idx = np.stack([base, base + 1, base + 2, base, base + 2, base + 3], axis=1).ravel()
    mesh.add(quads, np.repeat(normal, 4, axis=0), idx, uv.reshape(-1, 2) / 2.0, colour)


def build(features: list[Feature], hf: HeightField, area, blocked=None, quay_strip=None) -> tuple[dict[str, MeshBuilder], int]:
    """Devuelve las mallas (``Walls``, ``Hedges``, ``Fences``) y cuántos cierres se dibujaron. Los muros dentro de
    ``quay_strip`` se omiten: ese borde ya lo dibuja el muelle (las barandas sí se dejan)."""
    meshes = {name: MeshBuilder() for name in COLOURS}
    count = 0
    keep_out = blocked.buffer(0.3) if blocked is not None and not blocked.is_empty else None
    for feature in features:
        kind = feature.tags.get("barrier")
        if kind not in KINDS or feature.geom.geom_type == "Point":
            continue
        height, thickness, target = KINDS[kind]
        tagged = parse_length(feature.tags.get("height"))
        if tagged and 0.3 <= tagged <= 15.0:
            height = tagged
        colour = COLOURS[target]
        own = parse_colour(feature.tags.get("colour") or feature.tags.get("color"))
        if own is not None and target != "Hedges":
            colour = own
        if kind == "guard_rail":
            colour = [0.62, 0.64, 0.66]
        out = keep_out
        if quay_strip is not None and kind in ("wall", "retaining_wall"):
            out = quay_strip if out is None else out.union(quay_strip)
        drawn = False
        for line in _lines(unary_union(_lines(feature.geom)).intersection(area)):
            for part in _lines(line.difference(out) if out is not None else line):
                xy = np.asarray(part.segmentize(STEP).coords, dtype=np.float64)
                if len(xy) < 2:
                    continue
                tangent = np.gradient(xy, axis=0)
                tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
                left = np.column_stack([-tangent[:, 1], tangent[:, 0]])
                ground = hf.sample(xy[:, 0], xy[:, 1])
                seg = np.diff(xy, axis=0)
                seg /= np.maximum(np.linalg.norm(seg, axis=1, keepdims=True), 1e-9)
                side = np.column_stack([-seg[:, 1], seg[:, 0], np.zeros(len(seg))])  # hacia la izquierda, por tramo
                foot = 0.35 if kind == "guard_rail" else -0.15  # la defensa va sobre postes: se dibuja solo la banda
                mesh = meshes[target]
                if thickness == 0.0:
                    _wall(mesh, np.column_stack([xy, ground + foot]), np.column_stack([xy, ground + height]), -side, colour, height)
                else:
                    half = thickness / 2
                    lo_l, lo_r = xy + left * half, xy - left * half
                    top = ground + height
                    _wall(mesh, np.column_stack([lo_r, ground + foot]), np.column_stack([lo_r, top]), -side, colour, height)
                    _wall(mesh, np.column_stack([lo_l, ground + foot])[::-1], np.column_stack([lo_l, top])[::-1], side[::-1], colour, height)
                    _wall(mesh, np.column_stack([lo_r, top]), np.column_stack([lo_l, top]), np.tile([0.0, 0.0, 1.0], (len(seg), 1)), colour, thickness)
                    for end, direction in ((0, -1.0), (-1, 1.0)):  # tapas en los extremos
                        a, b = (lo_l[end], lo_r[end]) if direction < 0 else (lo_r[end], lo_l[end])
                        quad = np.array([[*a, ground[end] + foot], [*b, ground[end] + foot], [*b, top[end]], [*a, top[end]]])
                        normal = np.array([*(tangent[end] * direction), 0.0])
                        mesh.add(quad, np.tile(normal, (4, 1)), np.array([0, 1, 2, 0, 2, 3]), np.array([[0, 0], [thickness, 0], [thickness, height], [0, height]]) / 2.0, colour)
                drawn = True
        count += drawn
    return meshes, count
