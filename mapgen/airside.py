"""Geometría visual de aeropuertos. Sólo se construyen huellas y ejes observados en OSM."""
from __future__ import annotations

from collections import defaultdict
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from . import layers, streetlife
from .airfield import width_of, surface
from .harbour_art import quad
from .layers import add_oriented_box as box
from .osm import Feature, parse_length

ALUMINIUM = (.62, .66, .68)
FRAME = (.17, .21, .23)
GLASS = (.06, .16, .22)


def classify(tags):
    if tags.get("tower:type") == "aircraft_control" or tags.get("service") == "aircraft_control":
        return "tower"
    for key in ("aeroway", "building", "building:part"):
        if tags.get(key) in ("terminal", "hangar", "control_tower"):
            return "tower" if tags[key] == "control_tower" else tags[key]


def axes(features):
    """Reunir tramos contiguos de una misma pista antes de ubicar sus dos cabeceras."""
    groups = defaultdict(list)
    out = []
    for f in features:
        if f.kind == "road" and f.tags.get("aeroway") == "jet_bridge":
            out.append(Feature("jet_bridge", f.geom, f.tags, f.osm_id))
        elif f.kind == "runway" and f.tags.get("ref") and f.tags.get("runway") != "displaced_threshold":
            groups[f.tags["ref"], surface(f), parse_length(f.tags.get("width"))].append(f)
        elif f.kind in ("runway", "taxiway", "apron", "holding_position", "parking_position", "jet_bridge", "air_pavement"):
            out.append(f)
    for group in groups.values():
        if len(group) == 1:
            out.extend(group)
            continue
        merged = shapely.line_merge(shapely.MultiLineString([f.geom for f in group]))
        for part in shapely.get_parts(merged):
            f = next(f for f in group if part.covers(f.geom))
            out.append(Feature("runway", part, f.tags, f.osm_id))
    # El tramo desplazado comparte el ancho y firme de su pista contigua.
    runways = [f for f in out if f.kind == "runway" and f.tags.get("runway") != "displaced_threshold"]
    for i, f in enumerate(out):
        if f.kind == "runway" and f.tags.get("runway") == "displaced_threshold":
            for r in runways:
                if f.tags.get("ref") == r.tags.get("ref") and f.geom.touches(r.geom):
                    tags = {"width": str(width_of(r)), "surface": surface(r), **f.tags}
                    if not parse_length(f.tags.get("width")):
                        tags["mapgen:inherited_width"] = "yes"
                    out[i] = Feature("runway", f.geom, tags, f.osm_id)
                    break
    return out


def clearance(items):
    # Reserva visual conservadora, no determina distancias operativas.
    strips = []
    for f in items:
        if f.kind == "runway":
            margin = 75 if f.geom.length >= 1200 or width_of(f) >= 30 else 30
            strips.append(f.geom.buffer(max(width_of(f) / 2 + 15, margin)))
        elif f.kind == "air_pavement" and f.tags.get("aeroway") == "runway":
            strips.append(f.geom.buffer(30))
    return unary_union(strips)


def surfaces(items, area):
    """Prioridad de pavimento en cruces. Sin tapas redondas más allá de las cabeceras."""
    groups = defaultdict(list)
    for f in items:
        if f.kind in ("runway", "taxiway"):
            shape = f.geom.buffer(width_of(f) / 2, cap_style="flat" if f.kind == "runway" else "round",
                                  quad_segs=4)
        elif f.kind in ("apron", "air_pavement"):
            shape = f.geom
        else:
            continue
        groups[surface(f), f.kind].append(shape)
    used = Polygon()
    result = defaultdict(list)
    for natural in (False, True):
        for kind in ("runway", "taxiway", "air_pavement", "apron"):
            for (key, role), shapes in groups.items():
                if role != kind or (key in ("grass", "dirt")) != natural:
                    continue
                patch = unary_union(shapes).intersection(area).difference(used)
                if not patch.is_empty:
                    result[key].append(patch)
                    used = used.union(patch)
    return {key: unary_union(parts) for key, parts in result.items()}, used


def building(solid, detail, poly, kind, base, top, tags, apron):
    """Fachadas a lo largo de la planta real. Las puertas grandes miran a la plataforma."""
    height = top - base
    skin = layers.parse_colour(tags.get("building:colour"))
    if skin is None:
        skin = ALUMINIUM
    roof = layers.parse_colour(tags.get("roof:colour"))
    if roof is None:
        roof = (.49, .54, .56)
    roof_shape = tags.get("roof:shape", "flat")
    if roof_shape == "flat":
        layers.add_flat_roof(solid, poly, top, lambda xy: xy / 6, np.asarray(roof), wear=False)
    else:
        rise, profile = layers.roof_profile(poly, roof_shape, tags, height)
        top -= rise
        height -= rise
        faces = layers.roof_faces(poly, roof_shape, tags)
        layers.add_shaped_roof(solid, poly, profile, top, lambda xy: xy / 6, np.asarray(roof), 4., faces)
        layers.add_roof_gables(solid, poly, profile, top, skin, 4., faces)
    if detail is not None and kind != "tower" and poly.area > 100 and roof_shape == "flat":
        # Juntas de paneles en la dirección de la cubierta. Respetar patios y huecos.
        frame = np.asarray(poly.minimum_rotated_rectangle.exterior.coords)
        vectors = np.diff(frame, axis=0)
        lengths = np.linalg.norm(vectors, axis=1)
        axis = vectors[lengths.argmax()] / lengths.max()
        cross = np.array([-axis[1], axis[0]])
        centre = frame[:-1].mean(axis=0)
        bays = min(96, round(lengths.max() / 6))
        for i in range(1, bays):
            p = centre + axis * (i / bays - .5) * lengths.max()
            ray = LineString([p - cross * lengths.min(), p + cross * lengths.min()])
            for cut in shapely.get_parts(poly.intersection(ray)):
                if cut.geom_type == "LineString" and cut.length > 2:
                    box(detail, cut.centroid.coords[0], cross, cut.length / 2, .085, top - .05, top + .12, FRAME)
    shape = orient(poly)
    for ring in [shape.exterior, *shape.interiors]:
        pts = np.asarray(ring.coords)
        for a, b in zip(pts, pts[1:]):
            length = np.linalg.norm(b - a)
            if length < .001:
                continue
            axis = (b - a) / length
            normal = np.array([axis[1], -axis[0]])
            middle = (a + b) / 2
            if kind == "tower":
                low, high = top - min(4, height * .26), top - min(.85, height * .06)
            elif kind == "terminal":
                low, high = base + height * .18, top - height * .14
            else:
                low, high = base, top
            if kind != "hangar":
                quad(solid, a, b, base, low, skin)
                quad(solid, a, b, low, high, GLASS)
                quad(solid, a, b, high, top, skin)
            else:
                quad(solid, a, b, base, top, skin)
            if detail is None or length < 1.2:
                continue
            if kind == "hangar":
                if length < 10 or apron.is_empty or not apron.intersects(LineString([middle, middle + normal * 35])):
                    continue
                high = top - height * .16
                box(detail, middle, axis, length * .43, .14, low, high, FRAME)
                for i in range(6):
                    centre = middle + normal * .15 + axis * (i - 2.5) * length * .14
                    box(detail, centre, axis, length * .068, .05, low, high - .25, (.35, .42, .46))
                    box(detail, centre + normal * .06, axis, length * .063, .02, high - 1, high - .5, GLASS)
                continue
            if kind == "tower":
                box(detail, middle, axis, length / 2, .9, low - .45, low, FRAME, bottom=True)
                box(detail, middle + normal * .6, axis, length / 2, .12, low, high, GLASS)
            # Alero y montantes. Mantener un coste acotado aun en fachadas kilométricas.
            box(detail, middle, axis, length / 2, .65, high, high + .22, ALUMINIUM, bottom=True)
            box(detail, middle, axis, length / 2, .26, low - .2, low, FRAME)
            count = min(100, max(1, round(length / (2.4 if kind == "tower" else 4))))
            for i in range(count):
                p = a + axis * (i + .5) * length / count
                box(detail, p, axis, .085, .78 if kind == "tower" else .14, low, high, FRAME)
            levels = min(40, max(1, round((high - low) / 4)))
            for i in range(1, levels):
                z = low + i * (high - low) / levels
                box(detail, middle, axis, length / 2, .15, z, z + .28, ALUMINIUM)


def bridges(mesh, signs, items, hf, area, reserved, detailed):
    labels = []
    count = 0
    for f in items:
        if f.kind != "jet_bridge" or not area.covers(f.geom) or reserved.intersects(f.geom.buffer(3)):
            continue
        if f.geom.length < 1 or f.geom.is_ring:
            continue
        path = np.array(f.geom.coords)
        z = float(hf.sample(*path.T).max())
        floor = z + (parse_length(f.tags.get("min_height")) or 4.2)
        for a, b in zip(path, path[1:]):
            length = np.linalg.norm(b - a)
            if length < .1:
                continue
            axis = (b - a) / length
            middle = (a + b) / 2
            box(mesh, middle, axis, length / 2, 1.55, floor, floor + 2.8, ALUMINIUM, bottom=True)
            if detailed:
                box(mesh, middle, axis, length / 2, 1.58, floor + .95, floor + 2.15, GLASS)
                for i in range(1, math.ceil(length / 4)):
                    box(mesh, a + axis * i * 4, axis, .08, 1.63, floor, floor + 2.82, FRAME)
        ref = f.tags.get("ref")
        if detailed and ref and len(ref) <= 12:
            labels.append((ref, path[-1], floor))
        for p in (path[0], path[-1]):
            box(mesh, p, (1., 0.), 1.7, 1.7, floor - .3, floor + 3, FRAME, bottom=True)
            box(mesh, p, (1., 0.), .42, .42, float(hf.sample(*p)) - .1, floor, ALUMINIUM)
        count += 1
    if not labels:
        return count, None
    sheet, _ = streetlife.sign_atlas([s for s, _, _ in labels], [(1., .65, .015)] * len(labels))
    for i, (_, p, floor) in enumerate(labels):
        u, v, u1, v1 = streetlife.sign_uv(i, len(labels))
        for axis in (np.array([1., 0.]), np.array([0., 1.])):
            normal = np.array([axis[1], -axis[0]])
            for side in (-1, 1):
                centre = p + normal * 1.73 * side
                span = axis * 1.35 * side
                quad(signs, centre - span, centre + span, floor + 1.7, floor + 2.55,
                     (1., 1., 1.), (u, v1, u1, v))
    return count, sheet
