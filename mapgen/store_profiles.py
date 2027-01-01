"""Estimate a shop fascia from independent vertical street-image profiles."""

from collections import defaultdict
from itertools import pairwise

import numpy as np
from shapely.geometry.polygon import orient

from . import supermarkets


class Profiles:
    def __init__(self, records):
        self.walls = {}
        self.rows = defaultdict(list)
        for i, rec in enumerate(records):
            poly = rec["poly"]
            if not supermarkets.applies(rec["feat"].tags, poly.area) or rec["feat"].tags.get("mapgen:store:source"):
                continue
            for a, b in pairwise(np.asarray(orient(poly, 1).exterior.coords)):
                length = np.linalg.norm(b - a)
                if length >= 5:
                    u = (b - a) / length
                    self.walls.setdefault(i, []).append((a, u, np.array([u[1], -u[0]]), length))

    def sample(self, index, photo, point, z, rgb):
        # The shared street-photo raycaster already rejected intervening buildings.
        if index not in self.walls:
            return
        for j, (a, u, n, length) in enumerate(self.walls[index]):
            local = point - a
            if abs(local @ n) > 0.05 or not 0.25 < local @ u < length - 0.25:
                continue
            view = np.array([photo.x, photo.y]) - point
            if view @ n < 0.5 * np.linalg.norm(view):
                return
            band = (z >= 2.7) & (z <= 4.8)
            low = (z >= 1.15) & (z <= 2.35)
            if band.sum() < 8 or low.sum() < 6:
                return
            colour = rgb[band].astype(float)
            saturated = (colour.max(axis=1) > 75) & (np.ptp(colour, axis=1) > colour.max(axis=1) * 0.45)
            # A coherent coloured strip above a darker storefront.
            indices = np.flatnonzero(saturated)
            groups = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
            run = max(groups, key=len)
            if len(run) < 4:
                return
            accent = np.median(colour[run], axis=0)
            glass = np.median(rgb[low], axis=0)
            if np.linalg.norm(glass - accent) < 65 or np.ptp(glass) > 85:
                return
            self.rows[index, j].append(
                (photo.page_url or photo.image_url, float(local @ u), float(z[band][run[0]]), accent, glass)
            )
            return

    def infer(self, index, poly, doors):
        candidates = []
        for j, (a, u, n, length) in enumerate(self.walls.get(index, ())):
            rows = self.rows.get((index, j), [])
            if len(rows) < 3:
                continue
            mapped = [np.array(p) - a for role, p in doors if role in ("main", "shop", "yes")]
            if mapped and not any(abs(v @ n) < 0.3 and 0 <= v @ u <= length for v in mapped):
                continue
            ref = np.median([r[3] for r in rows], axis=0)
            level = np.median([r[2] for r in rows])
            group = [r for r in rows if abs(r[2] - level) <= 0.3 and np.linalg.norm(ref - r[3]) < 55]
            if len(group) < 3 or np.ptp([r[1] for r in group]) < 2:
                continue
            bearing = float(np.degrees(np.arctan2(*n)) % 360)
            wall = supermarkets.facing_wall(poly, bearing)
            if wall is None or np.linalg.norm(wall[0] - a) > 0.05:
                continue

            def colour(i, group=group):
                return "#{:02x}{:02x}{:02x}".format(*np.median([r[i] for r in group], axis=0).astype(int))

            urls = sorted({r[0] for r in group if r[0]})
            if not urls:
                continue
            data = {
                "source": urls[0],
                "front": bearing,
                "canopy": round(float(level), 2),
                "accent": colour(3),
                "glass": colour(4),
                "door": round(float(np.median([r[1] for r in group]) / length), 3),
            }
            candidates.append(
                (
                    {"mapgen:store:" + k: str(v) for k, v in data.items()},
                    {
                        "method": "street_profiles",
                        "confidence": "medium" if len(urls) > 1 and mapped else "low",
                        "profiles": len(group),
                        "views": urls,
                    },
                )
            )
        return candidates[0] if len(candidates) == 1 else ({}, {})
