"""Infer entrance positions from exterior pedestrian approaches, without geocoding by name."""

from dataclasses import dataclass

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

    @property
    def point(self):
        return self.row[3] + self.row[5] * self.offset

    def report(self):
        # Width and exact threshold position remain estimates even for a connected path.
        return dict(
            path=self.way,
            position_m=np.round(self.point, 2).tolist(),
            gap_m=round(self.distance, 2),
            width_estimate_m=round(self.width, 2),
            azimuth=round(float(np.degrees(np.arctan2(*self.row[4]))) % 360, 1),
            source="steps" if self.steps else "walkway",
            confidence="high" if self.distance < 0.2 and self.facing > 0.8 else "medium",
        )


def detect(poly, rows, context):
    """Only accept an endpoint, never the closest parallel sidewalk or a through path."""
    candidates = []
    for i in context.tree.query(poly, predicate="dwithin", distance=0.8):
        f = context.items[i]
        if f.kind != "road" or f.tags.get("highway") not in ("path", "footway", "steps", "pedestrian"):
            continue
        if f.tags.get("footway") in ("sidewalk", "crossing") or f.tags.get("bridge") == "yes":
            continue
        way = streets.classify_way(f, context.rules)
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
        p.count("path_linked_portals")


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
        "entrance_source": "calibrated_photo" if surveyed else "path_endpoints" if accesses else "unconfirmed",
    }
