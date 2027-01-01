"""Infer entrance positions from exterior pedestrian approaches, without geocoding by name."""

from dataclasses import dataclass, replace

import numpy as np
from shapely.geometry import Point

from . import streets
from .temple_grounds import Wall


@dataclass
class Access:
    way: int
    row: tuple
    offset: float
    width: float
    distance: float
    facing: float
    steps: bool
    node: bool = False

    @property
    def point(self):
        return self.row[3] + self.row[5] * self.offset

    def report(self):
        # Width and exact threshold position remain estimates even for a connected path.
        return dict(
            **({"node": self.way} if self.node else {"path": self.way}),
            position_m=np.round(self.point, 2).tolist(),
            gap_m=round(self.distance, 2),
            width_estimate_m=round(self.width, 2),
            azimuth=round(float(np.degrees(np.arctan2(*self.row[4]))) % 360, 1),
            source="osm_entrance" if self.node else "steps" if self.steps else "walkway",
            confidence="high" if self.distance < 0.2 and self.facing > 0.8 else "medium",
        )


def detect(poly, rows, context):
    """Only accept an endpoint, never the closest parallel sidewalk or a through path."""
    candidates = []
    for i in context.tree.query(poly, predicate="dwithin", distance=0.8):
        f = context.items[i]
        if f.kind != "road" or f.tags.get("highway") not in ("path", "footway", "steps", "pedestrian"):
            continue
        if f.tags.get("footway") == "crossing" or f.tags.get("bridge") == "yes":
            continue
        # A mapped sidewalk is suppressed for paving but may end directly at a doorway.
        approach = f
        if f.tags.get("footway") == "sidewalk":
            approach = replace(f, tags={k: v for k, v in f.tags.items() if k != "footway"})
        way = streets.classify_way(approach, context.rules)
        if way is None or way.line.length < 1 or way.line.is_ring:
            continue
        for line in (way.line, way.line.reverse()):
            start = np.array(line.coords[0])
            towards = np.array(line.interpolate(min(3, line.length)).coords[0]) - start
            if np.linalg.norm(towards) < 0.8 or poly.contains(Point(start + towards * 0.65)):
                continue
            towards /= np.linalg.norm(towards)
            for row in rows:
                _, _, length, mid, out, axis = row
                offset = float((start - mid) @ axis)
                gap = abs(float((start - mid) @ out))
                facing = float(out @ towards)
                room = length / 2 - abs(offset)
                if f.tags.get("footway") == "sidewalk" and (
                    gap > 0.15 or facing < 0.8 or poly.boundary.distance(Point(start)) > 0.15
                ):
                    continue
                if gap > 0.8 or facing < 0.55 or room < 0.72:
                    continue
                width = min(room * 1.6, 3.6, max(1.05, way.width * 0.82))
                candidates.append(Access(f.osm_id, row, offset, width, gap, facing, way.highway == "steps"))
    found = []
    for a in sorted(candidates, key=lambda a: (a.distance, -a.facing, a.way)):
        if all(np.linalg.norm(a.point - b.point) > (a.width + b.width) / 2 + 0.4 for b in found):
            found.append(a)
            if len(found) == 8:
                break
    return found


def decorate(p, accesses, ref, eave, family, context):
    """Preserve mapped step geometry from extras. Add a fitted threshold at the actual path end."""
    for a in accesses:
        w = Wall(p, a.row, ref)
        ground = float(context.hf.sample(*a.point))
        low = ground - ref
        high = min(eave - ref - 0.4, low + max(2.25, a.width * 1.8))
        if abs(low) > 1 or high - low < 1.95:
            continue
        if family in ("gothic", "romanesque"):
            w.arch(a.offset, a.width, low, high, "door")
        else:
            # Flat, reversible estimate where an arch or a particular style is unsupported.
            w.box(a.offset, 0.045, a.width + 0.21, 0.10, low, high + 0.13, [0.54, 0.49, 0.4])
            for sign in (-1, 1):
                x = a.offset + sign * a.width * 0.248
                w.box(x, 0.114, a.width * 0.487, 0.06, low, high, [0.12, 0.062, 0.028])
                w.box(x, 0.152, a.width * 0.39, 0.027, low + 0.25, high - 0.21, [0.064, 0.038, 0.02])
                w.box(a.offset + sign * 0.07, 0.19, 0.034, 0.05, low + 0.85, low + 1.24, [0.71, 0.55, 0.24])
            p.count("portals")
        w.box(a.offset, 0.13, a.width + 0.27, 0.30, low - 0.045, low + 0.08, [0.45, 0.42, 0.37])
        p.count("node_linked_portals" if a.node else "path_linked_portals")


def source_info(tags, accesses, photo, surveyed):
    """Indicators describe evidence, not a model-wide accuracy probability."""
    return {
        "facade": (
            "calibrated_photo"
            if surveyed
            else "projected_street_samples" if photo and photo.get("window_ratio") is not None else "procedural"
        ),
        "height": (
            "tag"
            if tags.get("height") or tags.get("building:height")
            else "levels" if tags.get("building:levels") else "not_in_osm"
        ),
        "roof": tags.get("roof:shape") or "estimated",
        "entrances": [a.report() for a in accesses],
        "entrance_source": (
            "calibrated_photo"
            if surveyed
            else (
                "osm_nodes_and_paths"
                if any(a.node for a in accesses)
                else "path_endpoints" if accesses else "unconfirmed"
            )
        ),
    }


def bind_views(tags, proj, rows):
    """Bind to the measured wall again after centering, clipping and simplification."""
    import json

    result = []
    try:
        for lat, lon, length, east, north, parts in json.loads(tags.get("mapgen:temple_views", "[]"))[:16]:
            mid = np.array(proj.to_local(lat, lon))
            matches = [
                r
                for r in rows
                if abs(r[2] - length) < 0.3
                and np.linalg.norm(mid - r[3]) < 0.25
                and np.linalg.norm(r[4] - [east, north]) < 0.02
            ]
            if len(matches) != 1:
                continue
            for x, z, w, h, crown in parts[:16]:
                if (
                    abs(x) + w / 2 + 0.15 < length / 2
                    and 0.45 <= z < 8
                    and 0.5 < w < 3.6
                    and 1 < h < 6
                    and 0 <= crown <= 1
                ):
                    result.append((matches[0], x, z, w, h, crown))
    except (TypeError, ValueError, KeyError, OverflowError):
        return []
    return result


def recesses(p, views, ref, eave, accesses):
    for row, x, z, w, h, crown in views:
        if z + h + 0.18 > eave - ref:
            continue
        wall = Wall(p, row, ref)
        if any(np.linalg.norm(a.point - wall.at(x, 0)) < (a.width + w) / 2 and z < 4 for a in accesses):
            continue
        # Pixel support is evidence for a dark recess, never proof of entry or glazing.
        if crown < 0.62 and z > 1.3:
            wall.arch(x, w, z, z + h, "round")
        else:
            wall.box(x, 0.04, w + 0.18, 0.09, z - 0.09, z + h + 0.09, [0.46, 0.41, 0.33])
            wall.box(x, 0.10, w, 0.04, z, z + h, [0.038, 0.032, 0.026])
        p.count("multiview_recesses")


def node_rules(data):
    """Require an explicit OSM entrance and unique membership of a closed building way."""
    from collections import defaultdict
    import json

    owners = defaultdict(set)
    ways = {}
    for w in data["elements"]:
        if w.get("type") != "way" or not w.get("tags", {}).get("building"):
            continue
        ids = w.get("nodes", [])
        if len(ids) < 4 or ids[0] != ids[-1]:
            continue
        ways[w["id"]] = w
        for key in ids:
            owners[key].add(w["id"])
    result = defaultdict(list)
    for n in data["elements"]:
        t = n.get("tags", {})
        if n.get("type") != "node" or t.get("entrance") not in ("yes", "main", "secondary", "staircase"):
            continue
        if t.get("access") in ("no", "private") or t.get("level", "0") != "0" or len(owners[n["id"]]) != 1:
            continue
        way = ways[next(iter(owners[n["id"]]))]
        if way["tags"]["building"] not in (
            "church",
            "chapel",
            "cathedral",
            "temple",
            "synagogue",
            "mosque",
            "basilica",
        ):
            continue
        result["way/" + str(way["id"])].append([n["id"], n["lat"], n["lon"]])
    return {key: {"mapgen:temple_nodes": json.dumps(v)} for key, v in result.items()}


def bind_nodes(tags, proj, rows, paths):
    import json

    found = []
    try:
        for key, lat, lon in json.loads(tags.get("mapgen:temple_nodes", "[]"))[:32]:
            xy = np.array(proj.to_local(lat, lon))
            options = []
            for row in rows:
                _, _, length, mid, out, axis = row
                gap = abs(float((xy - mid) @ out))
                offset = float((xy - mid) @ axis)
                if gap <= 0.17 and length / 2 - abs(offset) > 0.79:
                    options.append(Access(int(key), row, offset, 1.3, gap, 1.0, False, True))
            if len(options) == 1 and all(np.linalg.norm(xy - p.point) > 1.45 for p in found):
                found.append(options[0])
    except (TypeError, ValueError, KeyError, OverflowError):
        return paths
    return found + [
        a for a in paths if all(np.linalg.norm(a.point - b.point) > (a.width + b.width) / 2 + 0.4 for b in found)
    ]


def part_nodes(features, records, proj):
    """When OSM parts replace the outline, transfer only uniquely aligned ground-level doors."""
    from .temples import faces
    from shapely import STRtree

    owners = [f for f in features if f.kind == "building" and f.tags.get("mapgen:temple_nodes")]
    if not owners:
        return {}
    live = {r["feat"].osm_id for r in records if not r.get("skip") and r["feat"].kind == "building"}
    parts = [
        (i, r["poly"])
        for i, r in enumerate(records)
        if not r.get("skip") and r["min_height"] == 0 and r["feat"].kind == "building_part"
    ]
    if not parts:
        return {}
    tree = STRtree([poly for _, poly in parts])
    assigned = {}
    for f in owners:
        if f.osm_id in live:
            continue
        outer = bind_nodes(f.tags, proj, faces(f.geom.simplify(0.15), None, None), [])
        for access in outer:
            candidates = []
            for index in tree.query(Point(access.point), predicate="dwithin", distance=0.35):
                i, poly = parts[index]
                if not f.geom.buffer(0.3).covers(poly.representative_point()):
                    continue
                # The tagged node may split one straight face into two short segments.
                aligned = poly.simplify(0.005)
                for door in bind_nodes(f.tags, proj, faces(aligned, None, None), []):
                    if door.way == access.way and door.row[4] @ access.row[4] > 0.94:
                        candidates.append((i, door))
            if len(candidates) == 1:
                i, door = candidates[0]
                assigned.setdefault(i, []).append(door)
    return assigned
