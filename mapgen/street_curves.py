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
            or w.feature.tags.get("junction") == "roundabout"
            or w.feature.tags.get("layer", "0") != "0"
            for w in (first, second)
        ):
            continue
        point = raw[i][j]
        if not np.array_equal(point, raw[r][s]):
            continue
        curve = bend(raw[i][k], point, raw[r][h], limit)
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
