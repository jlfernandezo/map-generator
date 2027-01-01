"""Illustrative aircraft occupancy, anchored only to mapped stands and jet bridges."""

import math
import zlib
from collections import defaultdict

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union

from .aircraft import SIZES, model
from .airfield import width_of
from .gltf import Node, spatial_groups


def envelope(kind, centre, axis):
    length = SIZES[kind][0]
    side = np.array([-axis[1], axis[0]])
    if kind == "light":
        outline = [(-4.3, 2), (-0.6, 5.6), (2, 5.6), (4.3, 1)]
    else:
        outline = [(-length / 2 - 0.2, 6.3), (-7.6, 18.1), (-4.75, 18.1), (3.9, 7.6), (length / 2 + 0.2, 2.2)]
    ring = outline + [(x, -y) for x, y in reversed(outline)]
    return Polygon([centre + x * axis + y * side for x, y in ring]).buffer(0.65)


def candidates(items, taxi, terminals):
    """Prefer drawn lead-ins over coincident nodes. Bridge-only fallback faces the terminal."""
    for f in items:
        if f.kind == "parking_position":
            if f.geom.geom_type == "LineString":
                line = f.geom
                if not taxi.is_empty and taxi.distance(Point(line.coords[-1])) + 1 < taxi.distance(
                    Point(line.coords[0])
                ):
                    line = line.reverse()
                yield 0, f, line
            elif not taxi.is_empty:
                start = nearest_points(taxi, f.geom)[0]
                if 5 < start.distance(f.geom) < 125:
                    yield 1, f, LineString([start, f.geom])
        elif f.kind == "jet_bridge" and not terminals.is_empty:
            ends = sorted([Point(f.geom.coords[k]) for k in (0, -1)], key=terminals.distance)
            if terminals.distance(ends[0]) < 5 and terminals.distance(ends[1]) > 10:
                axis = np.subtract(ends[0].coords[0], ends[1].coords[0])
                if np.linalg.norm(axis) < 1:
                    continue
                axis /= np.linalg.norm(axis)
                tip = np.array(ends[1].coords[0])
                yield 2, f, LineString([tip - axis * 60, tip])


def plan(items, buildings, area, reserved, aprons, hf, seed, obstacles=None):
    taxi = unary_union(
        [f.geom.buffer(width_of(f) / 2, quad_segs=4) for f in items if f.kind == "taxiway"]
        + [f.geom for f in items if f.kind == "air_pavement" and f.tags.get("aeroway") == "taxiway"]
    )
    bridges = unary_union([f.geom.buffer(2.5) for f in items if f.kind == "jet_bridge"])
    blocked = unary_union([taxi, reserved, buildings, bridges, obstacles])
    occupied, planes = [], []

    def rank(row):
        priority, f, _ = row
        return priority, zlib.crc32(f"{seed}:{f.osm_id}".encode()), f.osm_id

    for priority, f, line in sorted(candidates(items, taxi, buildings), key=rank):
        h = rank((priority, f, line))[1]
        if h % 100 >= 62 or line.length < 3 or f.tags.get("access") == "no":
            continue
        stop = np.array(line.coords[-1])
        axis = stop - np.array(line.interpolate(max(0, line.length - 10)).coords[0])
        if np.linalg.norm(axis) < 1:
            continue
        axis /= np.linalg.norm(axis)
        at_bridge = not bridges.is_empty and bridges.distance(Point(stop)) < 22
        commercial = at_bridge or (line.length > 48 and not aprons.is_empty and aprons.covers(Point(stop)))
        kind = ("stretch" if h % 3 == 0 else "jet") if commercial else "light"
        length = SIZES[kind][0]
        # Stop short of a mapped bridge if its resting position crosses the lead-in.
        for offset in (0, 2, 4, 6, 8, 10) if at_bridge else (0,):
            centre = stop - axis * (length / 2 + offset)
            hull = envelope(kind, centre, axis)
            if not area.covers(hull) or blocked.intersects(hull):
                continue
            if not aprons.is_empty and not aprons.covers(Point(centre)) and priority != 0:
                continue
            if any(hull.distance(other) < 2 for other in occupied):
                continue
            # Fit a support plane at the three gear contacts, rather than at the fuselage.
            x, a, y = (2.9, 0.44, 0.93) if kind == "light" else (length / 2 - 5.1, -1.8, 3.8)
            cross = np.array([-axis[1], axis[0]])
            delta = np.array([axis * x, axis * a + cross * y, axis * a - cross * y])
            z = hf.sample(*(centre + delta).T) + 0.04
            dx, dy, base = np.linalg.solve(np.column_stack([delta, np.ones(3)]), z)
            if math.hypot(dx, dy) > 0.045:
                continue
            occupied.append(hull)
            planes.append((kind, [*centre, base, math.atan2(axis[1], axis[0]), 1.0, 1.0, dx, dy], f.osm_id))
            break
    return planes


def nodes(planes, material, detailed, instancing):
    groups = defaultdict(list)
    for kind, transform, _ in planes:
        groups[kind].append(transform)
    for kind, transforms in groups.items():
        full = model(kind, detailed)
        simple = model(kind, False) if detailed and instancing else None
        for index, group in enumerate(spatial_groups(np.asarray(transforms), len(transforms), span=150)):
            label = f"Aircraft_{kind}_{index}"
            if simple is None:
                yield Node(label, [(full, material)], group)
            else:
                distance = 110 if kind == "light" else 240
                yield Node(label + "_near", [(full, material)], group, extras={"mapgen_range": distance})
                yield Node(
                    label + "_far",
                    [(simple, material)],
                    group,
                    extras={"mapgen_range_begin": distance, "mapgen_range": 1600, "mapgen_shadow": False},
                )
