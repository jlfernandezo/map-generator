"""Numeric observations on visible canopy edges. No photo storage or independent image search."""

from collections import defaultdict

import numpy as np

from . import forecourts, fuel_site, photos


def colours(rows):
    # Approximate exposure compensation. Keep dark shadow bands distinct.
    rows = np.clip(rows * np.clip(220 / max(1.0, np.percentile(rows, 98)), 1.0, 1.65), 0, 255)
    groups = []
    for row in rows[::-1]:
        if not groups or np.linalg.norm(np.median(groups[-1], axis=0) - row) > 68:
            groups.append([])
        groups[-1].append(row)
    while len(groups) > 1 and (min(map(len, groups)) < 3 or len(groups) > 5):
        i = int(np.argmin(list(map(len, groups))))
        j = min(
            [j for j in (i - 1, i + 1) if 0 <= j < len(groups)],
            key=lambda j: np.linalg.norm(np.mean(groups[i], axis=0) - np.mean(groups[j], axis=0)),
        )
        groups[j].extend(groups.pop(i))
    return [[len(g), "#{:02x}{:02x}{:02x}".format(*tuple(np.median(g, axis=0).astype(int)))] for g in groups]


class Strip:
    """The shared street-photo sampler calls this only for the nearest footprint on a ray."""

    def __init__(self, rec):
        self.rec = rec
        self.edges = list(fuel_site.faces(rec["poly"]))
        self.views = defaultdict(list)

    def __call__(self, photo, image, distance, bearing, col):
        if not 4 <= distance <= 35 or not 0 < photo.fov <= 360:
            return
        direction = np.array([np.sin(bearing), np.cos(bearing)])
        hit = np.array([photo.x, photo.y]) + direction * distance
        h, w = image.shape[:2]
        low, high = self.rec["min_height"], self.rec["height"]
        if not 0.2 <= high - low <= 1.4:
            return
        for i, (mid, axis, length) in enumerate(self.edges):
            normal = fuel_site.left(axis)
            if length < 4 or direction @ normal < 0.6:
                continue
            if abs((hit - mid) @ normal) > 0.02 or abs((hit - mid) @ axis) > length / 2 - 0.35:
                continue
            z = np.linspace(high, low, 24) - photos.CAMERA_HEIGHT
            if photo.fov >= 300:
                rows = h * (0.5 - np.arctan2(z, distance) / np.pi)
            elif photo.fov < 180:
                depth = distance * np.cos(bearing - np.radians(photo.heading))
                rows = h / 2 - z * w / (2 * depth * np.tan(np.radians(photo.fov / 2)))
            else:
                return
            if rows[0] < 0 or rows[-1] >= h or rows[-1] - rows[0] < 6:
                return
            self.views[i, photo.source, photo.id, photo.x, photo.y].append(image[rows.astype(int), int(col) % w].copy())
            break

    def apply(self):
        candidates = []
        for key, samples in self.views.items():
            if len(samples) < 5:
                continue
            centre = np.median(samples, axis=0)
            # Discard heavily occluded edges and near-monochrome profiles.
            err = np.linalg.norm(np.asarray(samples) - centre, axis=2)
            if np.mean(err < 50) < 0.68 or len(colours(centre)) < 2:
                continue
            candidates.append((key, centre))
        for j, (a, first) in enumerate(candidates):
            for b, second in candidates[:j]:
                if a[0] != b[0] or a[1:3] == b[1:3] or np.linalg.norm(np.subtract(a[3:], b[3:])) < 3:
                    continue
                if np.mean(np.linalg.norm(first - second, axis=1) < 48) < 0.8:
                    continue
                runs = colours((first + second) / 2)
                if len(runs) < 2:
                    continue
                rec = self.rec
                angle = np.degrees(np.arctan2(*self.edges[a[0]][1])) % 180
                rec["fuel"].tags = {
                    **rec["fuel"].tags,
                    "mapgen:strip_axis": str(angle),
                    "mapgen:strip_ratio": str(1 - rec["min_height"] / rec["height"]),
                    "mapgen:strip": ";".join(f"{n},{c}" for n, c in runs),
                }
                rec["fuel_views"] = [list(a[1:3]), list(b[1:3])]
                return


def collectors(records):
    return {
        i: Strip(rec)
        for i, rec in enumerate(records)
        if "fuel_site" in rec
        and not any(rec["fuel"].tags.get(key) for key in ("mapgen:strip", "mapgen:fascia", "building:colour"))
    }


def report(rec):
    plan, canopy = rec["fuel_site"], rec["fuel"]
    mapped = sum(bool(t) for _, t in plan.pumps)
    pillars = sum(bool(t) and t.get("source") != "photo_estimate" for _, t in plan.columns)
    return {
        "osm_id": rec["feat"].osm_id,
        "association": canopy.source,
        "height": canopy.height_source,
        "pump_positions": "mapped" if mapped else "estimated" if plan.pumps else "missing",
        "support_positions": "mapped"
        if pillars
        else "photo"
        if any(t for _, t in plan.columns)
        else "estimated"
        if plan.columns
        else "missing",
        "fascia": "street_consensus"
        if rec.get("fuel_views")
        else "photo_rule"
        if forecourts._profile(canopy.tags)
        else "tagged"
        if canopy.tags.get("mapgen:fascia") or canopy.tags.get("building:colour")
        else "palette"
        if forecourts._brand(canopy.tags) in forecourts.PALETTES
        else "missing",
        "photo_ids": rec.get("fuel_views", []),
        "layout_confidence": "high"
        if mapped and pillars
        else "medium"
        if mapped or any(t for _, t in plan.columns)
        else "low",
    }
