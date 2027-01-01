"""Illustrative aircraft occupancy, anchored only to mapped stands and jet bridges."""

import math
import zlib
from collections import defaultdict
from functools import cache

import numpy as np
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import nearest_points, unary_union

from .aircraft import CONTACTS, SIZES, model
from .airfield import width_of
from .gltf import Node, spatial_groups
from .osm import parse_length


@cache
def outline(kind):
    # Conservative convex footprint of both LODs, including nacelles, tail and tips.
    xy = np.vstack([model(kind, detail).arrays()[0][:, :2] for detail in (True, False)])
    return np.asarray(MultiPoint(xy).convex_hull.exterior.coords)


def envelope(kind, centre, axis):
    transform = np.array([axis, [-axis[1], axis[0]]])
    return Polygon(outline(kind) @ transform + centre).buffer(0.65)


def families(tags, depth, bridge, runway, h):
    """Rank plausible types; don't infer a cargo operator or service from an airport's size."""
    code = tags.get("mapgen:stand_code")
    limit = {"C": 36.0, "D": 52.0, "E": 65.0, "F": 80.0}.get(code, float("inf"))
    for key in ("maxwingspan", "max_wingspan", "maxwidth"):
        limit = min(limit, parse_length(tags.get(key)) or limit)
    cargo = tags.get("mapgen:cargo") == "yes" or tags.get("cargo") == "yes"
    if cargo:
        choices = ["freight"] if runway >= 1800 else []
    elif not bridge and (depth < 22 or 0 < runway < 1100):
        choices = ["light"]
    else:
        choices = []
        if runway >= 2400 and depth >= 65 and (code in ("E", "F") or (limit >= 60.1 and limit < 100)):
            choices.append("wide")
        if bridge or (depth >= 45 and runway >= 1600):
            choices += ["stretch", "jet"] if h % 3 == 0 else ["jet"]
        if not bridge:
            regionals = ["turboprop", "regional"] if h & 1 else ["regional", "turboprop"]
            choices = regionals + choices if h % 5 < 2 or depth < 45 else choices + regionals
    return [kind for kind in choices if SIZES[kind][1] <= limit and SIZES[kind][0] <= depth + 3]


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
    longest = max((f.geom.length for f in items if f.kind == "runway"), default=0)
    points = [f for f in items if f.kind == "parking_position" and f.geom.geom_type == "Point"]
    leads = [f.geom for f in items if f.kind == "parking_position" and f.geom.geom_type == "LineString"]
    ends = unary_union([Point(g.coords[k]) for g in leads for k in (0, -1)])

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
        # OSM often has a labelled stop node as well as a separate lead-in way.
        # A second lottery for the same position would bias density.
        if priority == 1 and not ends.is_empty and ends.distance(f.geom) < 5:
            continue
        if priority == 2 and not ends.is_empty and ends.distance(Point(stop)) < 15:
            continue
        tags = f.tags
        if priority == 0:
            tip = Point(stop)
            point = min(points, key=lambda p: (p.geom.distance(tip), p.osm_id), default=None)
            if point and point.geom.distance(Point(stop)) < 5:
                tags = {**point.tags, **tags}
        options = families(tags, line.length, at_bridge, longest, h)
        offsets = (0, 2, 4, 6, 8, 10) if at_bridge else (0,)
        for kind, offset in ((k, d) for k in options for d in offsets):
            length = SIZES[kind][0]
            centre = stop - axis * (length / 2 + offset)
            hull = envelope(kind, centre, axis)
            if not area.covers(hull) or blocked.intersects(hull):
                continue
            if not aprons.is_empty and not aprons.covers(Point(centre)) and (priority != 0 or kind != "light"):
                continue
            if any(hull.distance(other) < max(2.0, SIZES[kind][1] * 0.075, margin) for other, margin in occupied):
                continue
            # Fit a support plane at the three gear contacts, rather than at the fuselage.
            x, a, y = CONTACTS[kind]
            cross = np.array([-axis[1], axis[0]])
            delta = np.array([axis * x, axis * a + cross * y, axis * a - cross * y])
            z = hf.sample(*(centre + delta).T) + 0.04
            dx, dy, base = np.linalg.solve(np.column_stack([delta, np.ones(3)]), z)
            if math.hypot(dx, dy) > 0.045:
                continue
            occupied.append((hull, SIZES[kind][1] * 0.075))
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
