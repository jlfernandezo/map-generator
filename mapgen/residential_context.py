"""Evidence and uncertainty for unannotated apartment buildings, in local metres."""

import numpy as np
import shapely

from . import layers, residential


def dimensions(tags):
    height = layers.parse_length(tags.get("height")) or layers.parse_length(tags.get("building:height"))
    floors = layers.parse_length(tags.get("building:levels"))
    return height, floors


def whole(feature):
    t = feature.tags
    return (
        feature.kind == "building"
        and residential.eligible(t)
        and not any(t.get(k) for k in ("building:part", "min_height", "building:min_level", "mapgen:volume"))
    )


class Neighbours:
    """Infer height only from comparable, independently mapped buildings."""

    def __init__(self, features):
        self.donors = []
        for f in features:
            if not whole(f):
                continue
            h, n = dimensions(f.tags)
            if h and n and 3 <= n <= 120 and 2.4 <= (h - 0.6) / n <= 4.3:
                self.donors.append((f.geom, n, (h - 0.6) / n))
        self.index = shapely.STRtree([p.centroid for p, _, _ in self.donors])

    def estimate(self, poly, levels):
        if not levels or not 3 <= levels <= 120:
            return None
        candidates = []
        centre = poly.centroid
        for i in self.index.query(centre, predicate="dwithin", distance=500):
            other, n, pitch = self.donors[i]
            if abs(n - levels) > max(2, 0.35 * levels) or poly.intersection(other).area > 1:
                continue
            if not 0.25 <= other.area / max(poly.area, 1) <= 4:
                continue
            candidates.append((centre.distance(other.centroid) + 12 * abs(n - levels), pitch))
        if len(candidates) < 3:
            return None
        pitches = np.array([p for _, p in sorted(candidates)[:12]])
        middle = float(np.median(pitches))
        mad = float(np.median(abs(pitches - middle)))
        if mad > 0.28:
            return None
        weight = min(0.9, len(pitches) / 8) * max(0.25, 1 - mad / 0.4)
        pitch = weight * middle + (1 - weight) * layers.LEVEL_HEIGHT
        return dict(height=round(levels * pitch + 0.6, 2), neighbours=len(pitches), mad_m=round(mad, 3))


def footprint_bay(poly):
    """Regular, shallow rectangular offsets in the footprint suggest a facade module."""
    if len(poly.exterior.coords) < 13:
        return None
    pts = np.asarray(poly.simplify(0.1).exterior.coords)[:-1]
    vectors = np.roll(pts, -1, axis=0) - pts
    lengths = np.linalg.norm(vectors, axis=1)
    direction = vectors / np.maximum(lengths[:, None], 1e-8)
    before, after = np.roll(direction, 1, axis=0), np.roll(direction, -1, axis=0)
    short = np.roll(lengths, 1)
    valid = (
        (lengths >= 1.6)
        & (lengths <= 5.5)
        & (short >= 0.3)
        & (short <= 2.5)
        & (abs(np.roll(lengths, -1) - short) < 0.18)
        & ((before * after).sum(axis=1) < -0.97)
        & (abs((before * direction).sum(axis=1)) < 0.14)
    )
    groups = {}
    for d, length in zip(direction[valid], lengths[valid]):
        bearing = round(np.degrees(np.arctan2(*d)) / 10) % 36
        groups.setdefault(bearing, []).append(length)
    widths = max(groups.values(), key=len, default=[])
    if len(widths) >= 3 and np.ptp(widths) <= 0.18 * np.median(widths):
        return round(float(np.median(widths)), 2)
    return None


def prepare(records, features):
    local = None
    for rec in records:
        feat = rec["feat"]
        if not whole(feat) or rec.get("skip") or rec["min_height"] or rec.get("iconic") or rec.get("landmark"):
            continue
        height, levels = dimensions(feat.tags)
        if (levels or 0) < 3 and rec["height"] < 10:
            continue
        evidence = {
            "osm_id": feat.osm_id,
            "access_source": "unknown",
            "height_source": "tag" if height else "fallback",
            "levels_source": "tag" if levels else "fallback",
        }
        if not height and levels and not feat.tags.get("mapgen:floor_height"):
            if local is None:
                local = Neighbours(features)
            estimate = local.estimate(feat.geom, levels)
            if estimate:
                rec["height"] = estimate["height"]
                evidence.update(estimate, height_source="neighbours")
        if not feat.tags.get("mapgen:bay_width"):
            bay = footprint_bay(feat.geom)
            if bay:
                evidence["bay_from_plan_m"] = bay
        rec["residential_evidence"] = evidence


def report(rec, photo, gallery, pitch):
    row = rec.get("residential_evidence")
    if row is None:
        return None
    tags = rec["feat"].tags
    if photo:
        row["street_views"] = photo.get("street_views", 0)
        if photo.get("window_ratio") is not None:
            row["photo_window_ratio"] = photo["window_ratio"]
        if photo.get("level_height"):
            row["photo_pitch_m"] = photo["level_height"]
    row["height"] = round(rec["height"], 2)
    if (
        photo
        and photo.get("level_height")
        and row["levels_source"] == "fallback"
        and abs(pitch - photo["level_height"]) < 0.01
    ):
        row["levels_source"] = "photo_rhythm"
    row["facade_source"] = (
        "reference"
        if tags.get("mapgen:reference")
        else (
            "rule"
            if tags.get("mapgen:facade")
            else (
                "photo"
                if photo and (photo.get("window_ratio") is not None or photo.get("colour") is not None)
                else "plan" if row.get("bay_from_plan_m") else "fallback"
            )
        )
    )
    row["height_confidence"] = {"tag": "reported", "neighbours": "medium", "fallback": "low"}[row["height_source"]]
    row["facade_confidence"] = "medium" if row["facade_source"] in ("reference", "photo") else "low"
    if row["facade_source"] == "photo" and row.get("street_views", 0) < 2:
        row["facade_confidence"] = "low"
    row["gallery_source"] = (
        "off" if not gallery else "oriented_rule" if tags.get("mapgen:gallery_faces") else "estimated"
    )
    return row
