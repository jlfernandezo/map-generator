"""Lateral pedestrian routes at observed trees. All planning is in projected metres."""

import itertools
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from . import colliders

# 60 cm per side plus a guard for the two-decimal route and compact mesh.
HALF = 0.625
RESERVE = 0.72


def axis(row):
    return LineString([(x, -z) for x, _, z in row["points"]])


def pavement(nodes, blocked):
    """Union the actual walkable triangles, keeping holes, rail and street exclusions."""
    parts = []
    solids = [blocked]
    for node in nodes:
        walk = node.name.startswith("Paths")
        if node.instances is not None or not (
            walk
            or node.name.startswith(
                ("Barriers", "FrontFences_", "HouseFront_", "CityDetails")
            )
        ):
            continue
        for mesh, _ in node.primitives:
            if mesh.empty:
                continue
            pos, _, _, _, idx = mesh.arrays()
            tri = pos[idx.reshape(-1, 3)]
            if walk:
                flat = tri[np.ptp(tri[:, :, 2], axis=1) < 0.04]
                parts.extend(shapely.polygons(flat[:, :, :2]))
            else:
                solids.extend(shapely.convex_hull(shapely.multipoints(tri[:, :, :2])))
    for x, y, _, _, a, b, _ in colliders.boxes(nodes):
        solids.append(Point(x, y).buffer(math.hypot(a, b)))
    result = shapely.union_all(parts, grid_size=0.001).difference(
        shapely.union_all(solids)
    )
    shapely.prepare(result)
    return result


def _splice(row, route):
    """Replace the interior only. Retain the original endpoints, heights and map evidence."""
    line = axis(row)
    points = row["points"]
    chain = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(line.coords, axis=0), axis=1))]
    start, end = (line.project(Point(p)) for p in (route[0], route[-1]))
    if end < start:
        start, end = end, start
        route = route[::-1]
    if start < 0.01 or end > line.length - 0.01 or end - start < 1:
        return None
    if max(line.distance(Point(p)) for p in (route[0], route[-1])) > 0.05:
        return None
    h = [p[1] for p in points]
    mid = [
        [
            round(float(x), 2),
            round(float(np.interp(line.project(Point(x, y)), chain, h)), 2),
            round(float(-y), 2),
        ]
        for x, y in route
    ]
    if np.ptp([p[1] for p in mid]) > 0.06:
        return None
    return (
        [p for d, p in zip(chain, points) if d < start]
        + mid
        + [p for d, p in zip(chain, points) if d > end]
    )


def bypass(row, edge, site, surface, radius, other_sites, doors):
    """Try either side. Never change the tree or the drawn pavement."""
    line = axis(row)
    at = line.project(site)
    available = float(row["width"]) / 2 - HALF
    b, c = (np.asarray(line.interpolate(at + d).coords[0]) for d in (-0.60, 0.60))
    dx, dy = c - b
    if math.hypot(dx, dy) < 1.15:
        return "bend_or_end"
    normal = np.array([-dy, dx]) / math.hypot(dx, dy)
    if np.dot(site.coords[0] - b, normal) > 0:
        normal *= -1
    for run in (2.6, 2.2, 1.8):
        if min(at, line.length - at) < run + HALF:
            continue
        a, d = (line.interpolate(at + s).coords[0] for s in (-run, run))
        for shift in (
            min(available - 0.02, 1.55),
            min(available - 0.02, 1.8),
            1.2,
            0.9,
        ):
            if not 0 < shift < available:
                continue
            for offset in (shift, -shift):
                route = np.round([a, b + normal * offset, c + normal * offset, d], 2)
                path = LineString(route)
                if path.distance(site) < radius + HALF or not path.is_simple:
                    continue
                swept = path.buffer(HALF, quad_segs=16)
                if not surface.covers(swept) or not line.buffer(
                    row["width"] / 2
                ).covers(swept):
                    continue
                if any(path.distance(p) < radius + HALF for p in other_sites) or any(
                    swept.intersects(p) for p in doors
                ):
                    continue
                changes = [(r, _splice(r, route)) for r in (row, edge)]
                if any(
                    not pts or axis({"points": pts}).distance(site) < radius + HALF
                    for _, pts in changes
                ):
                    continue
                for r, pts in changes:
                    r.setdefault("mapped_points", r["points"])
                    r["points"] = pts
                edge["length"] = round(
                    sum(math.dist(p, q) for p, q in itertools.pairwise(edge["points"])),
                    2,
                )
                return None
    return "no_clear_route"


def reserve(entries, doors, rows, blocked, nodes, graph_factory, trunk_radius, audit):
    """Keep hard exclusions at doors, crossings and unverified surfaces."""
    lines = [axis(r) for r in rows]
    index = shapely.STRtree([*lines, *doors])
    if not len(index) or not entries:
        return entries, index if len(index) else None, 0
    points = shapely.points([p[:2] for p in entries])
    hits = {}
    for i, j in zip(*index.query(points, predicate="dwithin", distance=RESERVE)):
        hits.setdefault(int(i), []).append(int(j))
    excluded = set(hits)
    surface = edges = nearby = None
    for i, refs in hits.items():
        entry = entries[i]
        if entry[3] != "tree":
            continue
        site = points[i]
        item = {
            "position": [float(site.x), float(-site.y)],
            "id": entry[2].get("_record", {}).get("id", entry[5]),
        }
        audit.append(item)
        if any(j >= len(rows) for j in refs):
            item["reason"] = "door_or_gate"
            continue
        if len(refs) != 1 or blocked.intersects(site):
            item["reason"] = "crossing_or_exclusion"
            continue
        j = refs[0]
        row = rows[j]
        item.update(
            way=row["id"],
            width=row["width"],
            distance=round(site.distance(lines[j]), 3),
        )
        radius = trunk_radius(entry)
        if row["width"] / 2 + site.distance(lines[j]) < radius + 2 * HALF:
            item["reason"] = "insufficient_width"
            continue
        if surface is None:
            surface = pavement(nodes, blocked)
            edges = graph_factory()["edges"]
            nearby = shapely.STRtree(points)
        matches = [
            e
            for e in edges
            if e["osm_id"] == row["id"]
            and e["kind"] == "path"
            and e["foot"]
            and not e["car"]
            and not e["bridge"]
            and not e["tunnel"]
            and axis(e).distance(site) <= RESERVE + 0.05
        ]
        if len(matches) != 1:
            item["reason"] = "ambiguous_graph"
            continue
        others = [
            points[k]
            for k in nearby.query(site, predicate="dwithin", distance=6)
            if k != i and entries[k][3] == "tree"
        ]
        reason = bypass(row, matches[0], site, surface, radius, others, doors)
        if reason:
            item["reason"] = reason
            continue
        excluded.remove(i)
        item.update(reason="lateral_route", edge=matches[0]["id"], clear_width=1.2)
    return (
        [p for i, p in enumerate(entries) if i not in excluded],
        shapely.STRtree([*(axis(r) for r in rows), *doors]),
        len(excluded),
    )
