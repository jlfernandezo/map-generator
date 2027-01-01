"""Shared tangents at degree-two bends without changing source OSM geometry."""

import math
from collections import defaultdict

import numpy as np
from shapely.geometry import LineString

from . import bridges


def bend(a, p, b, limit):
    u, v = a - p, b - p
    left, right = np.linalg.norm(u), np.linalg.norm(v)
    if min(left, right) < 1:
        return None
    u, v = u / left, v / right
    angle = math.acos(float(np.clip(-u @ v, -1, 1)))
    if not math.radians(5) < angle < math.radians(110):
        return None
    # The midpoint of the central chord lies slightly farther from
    # the original vertex than the continuous quadratic at t=.5.
    count = 2 * math.ceil(angle / math.radians(22)) + 1
    limit /= 1 + 1 / count**2
    trim = min(0.43 * left, 0.43 * right, 8.0, 2 * limit / math.sin(angle / 2))
    if trim < 0.4:
        return None
    t = np.linspace(0, 1, count + 1)[:, None]
    return p + trim * ((1 - t) ** 2 * u + t**2 * v)


def smooth(ways, features, limit=0.8):
    """Split each sampled bend on its central chord, with a common tangent."""
    if limit <= 0:
        return
    locked = {
        (round(f.geom.x, 2), round(f.geom.y, 2))
        for f in features
        if f.kind in ("traffic_signals", "give_way", "stop", "crossing", "bus_stop")
        and f.geom.geom_type == "Point"
    }
    nodes = defaultdict(list)
    raw = [np.asarray(w.line.coords) for w in ways]
    for i, coords in enumerate(raw):
        for j, xy in enumerate(coords):
            key = (round(float(xy[0]), 2), round(float(xy[1]), 2))
            for k in (j - 1, j + 1):
                if 0 <= k < len(coords):
                    nodes[key].append((i, j, k))
    edits = defaultdict(dict)
    for key, links in nodes.items():
        if len(links) != 2 or key in locked:
            continue
        (i, j, k), (r, s, h) = links
        first, second = ways[i], ways[r]
        if (
            first.kind != second.kind
            or first.width != second.width
            or first.highway != second.highway
        ):
            continue
        if any(
            w.unpaved
            or bridges.is_bridge(w.feature.tags)
            or (w.feature.tags.get("junction") in ("roundabout", "circular") and not w.line.is_ring)
            or w.feature.tags.get("layer", "0") != "0"
            for w in (first, second)
        ):
            continue
        point = raw[i][j]
        if not np.array_equal(point, raw[r][s]):
            continue
        # Keep the island and access nodes. Only soften the unbranched
        # vertices of a complete ring, with a tighter displacement budget.
        ring = first.feature.tags.get("junction") in ("roundabout", "circular")
        curve = bend(raw[i][k], point, raw[r][h], min(limit, .18) if ring else limit)
        if curve is None:
            continue
        if i == r and j == s:
            edits[i][j] = curve
        else:
            mid = len(curve) // 2
            seam = (curve[mid - 1] + curve[mid]) / 2
            before = np.vstack((curve[:mid], seam))
            after = np.vstack((seam, curve[mid:]))
            edits[i][j] = before if j else before[::-1]
            edits[r][s] = after[::-1] if s else after
    for i, changes in edits.items():
        ways[i].line = LineString(
            np.vstack([changes.get(j, xy) for j, xy in enumerate(raw[i])])
        )


def tapers(roads, features):
    """Extra pavement and sidewalk envelopes at simple changes in width.

    Extend into the narrow approach only, at most 45% of its straight
    segment. Never infer connectivity from proximity or from a crossing.
    """
    from shapely.geometry import Polygon

    ends = defaultdict(list)
    locked = {f.geom.coords[0] for f in features if f.geom.geom_type == "Point"
              and f.kind in ("crossing", "traffic_signals", "stop", "give_way", "bus_stop")}
    for w in roads:
        coords = list(w.line.coords)
        locked.update(coords[1:-1])
        ends[coords[0]].append((w, 1, coords[1]))
        ends[coords[-1]].append((w, -1, coords[-2]))
    pavement, walks = [], []
    for node, pair in ends.items():
        if len(pair) != 2 or node in locked:
            continue
        (a, sa, p), (b, sb, q) = sorted(pair, key=lambda entry: entry[0].width)
        delta = (b.width - a.width) / 2
        if not 0.1 <= delta <= 3.5 or a.highway != b.highway or a.oneway != b.oneway:
            continue
        if a.oneway and sa == sb:
            continue
        if any(w.unpaved or w.extra_left or w.extra_right or w.track_left or w.track_right
               or w.feature.tags.get("junction") or bridges.is_bridge(w.feature.tags)
               or w.feature.tags.get("layer", "0") != "0" for w in (a, b)):
            continue
        origin = np.asarray(node)
        u, v = np.asarray(p) - origin, np.asarray(q) - origin
        length, other = np.linalg.norm(u), np.linalg.norm(v)
        run = min(0.45 * length, 12., max(4., 6 * delta))
        if run < max(2., 2 * delta) or other < 1:
            continue
        u, v = u / length, v / other
        if u @ v > -math.cos(math.radians(12)):
            continue
        normal = np.array([-u[1], u[0]])
        across = np.array([v[1], -v[0]])
        for side in (-1, 1):
            near = origin + side * across * b.width / 2
            far = origin + run * u + side * normal * a.width / 2
            end = origin + run * u
            pavement.append(Polygon([origin, near, far, end]))
            wa = a.sidewalk_left if side * sa > 0 else a.sidewalk_right
            wb = b.sidewalk_left if side * sb < 0 else b.sidewalk_right
            if wa and wb:
                walks.append(Polygon([origin, near + side * across * wb, far + side * normal * wa, end]))
    return pavement, walks
