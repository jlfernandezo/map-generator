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


LEVELS = np.arange(3.5, 8.05, 0.05)


def boundary_pair(x):
    """Find two upward intensity transitions 35–115 cm apart across multiple rays.
    One needs a brighter, neutral/blue background at the upper boundary."""
    score = (x[:, 4:] - x[:, :-4]).mean(axis=2)
    sky = (x[:, 4:].mean(axis=2) > 146) & (x[:, 4:, 2] > x[:, 4:, 0] * 0.95)
    lo = np.arange(16, 64)
    best = 0
    result = None
    for span in range(7, 24):
        hi = lo + span
        joint = np.minimum(score[:, lo], score[:, hi]) * sky[:, hi]
        ranks = np.mean(np.clip(joint, 0, 40), axis=0)
        j = ranks.argmax()
        if ranks[j] > max(best, 8) and np.mean(joint[:, j] > 8) >= 0.30:
            best = ranks[j]
            rgb = x[:, lo[j] + 2 + span // 2, :].mean(axis=0)
            result = LEVELS[lo[j] + 2], LEVELS[hi[j] + 2], rgb
    return result


def shop_band(plan, photo, image):
    """Sample only an associated, mapped shop's upper display band in a panorama.
    A colour measurement is not evidence of text, entrances or pump locations."""
    if (
        not plan.shop
        or plan.shop[2]
        or photo.fov < 300
        or image.shape[0] < 700
        or abs(image.shape[1] / image.shape[0] - 2) > 0.08
    ):
        return None
    mid, axis, width = fuel_site.shop_face(plan)
    eye = np.array([photo.x, photo.y])
    distance = np.linalg.norm(eye - mid)
    if width < 4 or not 6 < distance < 36 or (eye - mid) @ -fuel_site.left(axis) < 0.65 * distance:
        return None
    rays = mid + np.linspace(-0.46, 0.46, 151)[:, None] * axis * width - eye
    angles = np.arctan2(rays[:, 0], rays[:, 1]) - np.radians(photo.heading)
    cols = image.shape[1] * ((0.5 + angles / (2 * np.pi)) % 1)
    z = np.linspace(3.55, 2.65, 12)[:, None] - photos.CAMERA_HEIGHT
    rows = image.shape[0] * (0.5 - np.arctan2(z, np.linalg.norm(rays, axis=1)) / np.pi)
    return image[rows.astype(int), cols.astype(int)]


class Strip:
    """The shared street-photo sampler calls this only for the nearest footprint on a ray."""

    def __init__(self, rec):
        self.rec = rec
        self.edges = list(fuel_site.faces(rec["poly"]))
        self.views = defaultdict(list)
        self.scans = defaultdict(list)
        self.shop_samples = {}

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
            key = (photo.source, photo.id, photo.x, photo.y)
            if key not in self.shop_samples and "fuel_site" in self.rec:
                chip = shop_band(self.rec["fuel_site"], photo, image)
                self.shop_samples[key] = np.median(chip, axis=(0, 1)) if chip is not None else None
            self.observe_edges(i, photo, image, distance, col)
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

    def observe_edges(self, i, photo, image, distance, col):
        """Scan for sky, fascia and shaded underside on the same visible plane."""
        if photo.fov < 300 or image.shape[0] < 700:
            return
        if not 6 <= distance <= 28:
            return
        rows = image.shape[0] * (0.5 - np.arctan2(LEVELS - photos.CAMERA_HEIGHT, distance) / np.pi)
        samples = image[rows.astype(int), int(col) % image.shape[1]]
        self.scans[i, photo.source, photo.id, photo.x, photo.y].append(samples.copy())

    def dimensions(self):
        rec = self.rec
        if rec["fuel"].height_source != "estimated" or rec["min_height"] >= fuel_site.layers.TRACK_CLEARANCE:
            return False
        if any(
            key in rec["feat"].tags
            for key in ("height", "building:height", "building:levels", "min_height", "building:min_level")
        ):
            return False
        observations = []
        for key, scans in self.scans.items():
            if len(scans) < 10:
                continue
            fit = boundary_pair(np.asarray(scans, dtype=float))
            if fit:
                observations.append((key, *fit))
        # Reject isolated edges (trees, shop walls) and repeat shots from a single location.
        groups = []
        for key, lower, upper, colour in observations:
            agreeing = [
                row
                for row in observations
                if row[0][0] == key[0]
                and abs(row[1] - lower) <= 0.32
                and abs(row[2] - upper) <= 0.32
                and np.linalg.norm(row[3] - colour) < 60
            ]
            if len({a[0][2] for a in agreeing}) >= 3 and any(
                np.linalg.norm(np.subtract(a[0][3:], key[3:])) >= 5 for a in agreeing
            ):
                groups.append(agreeing)
        if not groups:
            return False
        group = max(groups, key=len)
        low, high = np.median([(row[1], row[2]) for row in group], axis=0)
        rgb = np.median([row[3] for row in group], axis=0).astype(int)
        rec["height"], rec["min_height"] = float(high), float(low)
        rec["fuel"].height_source = "multiview_estimated"
        angle = np.degrees(np.arctan2(*self.edges[group[0][0][0]][1])) % 180
        rec["fuel"].tags = {
            **rec["fuel"].tags,
            "mapgen:strip_axis": str(angle),
            "mapgen:strip_ratio": str(1 - low / high),
            "mapgen:strip": "1,#{:02x}{:02x}{:02x}".format(*rgb),
        }
        rec["fuel_views"] = [list(row[0][1:3]) for row in group]
        rec["fuel_fit"] = {
            "low_m": round(float(low), 2),
            "high_m": round(float(high), 2),
            "observations_m": [[round(float(z), 2) for z in row[1:3]] for row in group],
        }
        return True

    def apply(self):
        samples = [(key, rgb) for key, rgb in self.shop_samples.items() if rgb is not None]
        if len(samples) >= 3:
            centre = np.median([rgb for _, rgb in samples], axis=0)
            good = [(key, rgb) for key, rgb in samples if np.linalg.norm(centre - rgb) < 40]
            if len(good) >= max(3, 0.6 * len(samples)) and any(
                np.linalg.norm(np.subtract(k[2:], good[0][0][2:])) >= 5 for k, _ in good
            ):
                tone = np.median([rgb for _, rgb in good], axis=0).astype(int)
                self.rec["fuel_site"].shop_colour = "#{:02x}{:02x}{:02x}".format(*tone)
                self.rec["shop_views"] = [list(k[:2]) for k, _ in good]
        if self.dimensions():
            return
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
        "mode": plan.mode,
        "shop_band": plan.shop_colour,
        "shop_views": rec.get("shop_views", []),
        "pump_count": len(plan.pumps) if plan.pumps else None,
        "pump_abstained": bool(plan.estimated.get("fuel_pumps_abstained")),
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
        "edge_fit": rec.get("fuel_fit"),
        "photo_ids": rec.get("fuel_views", []),
        "layout_confidence": "high"
        if mapped and pillars
        else "medium"
        if mapped or any(t for _, t in plan.columns)
        else "low",
    }
