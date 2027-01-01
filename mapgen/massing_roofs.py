"""Independent roof observations. Heights are metres above local ground, never absolute Z."""

from dataclasses import dataclass

import numpy as np
import shapely
from shapely import Point

from . import layers


@dataclass
class Observations:
    source: str
    points: object
    heights: np.ndarray
    index: object


def observations(rows, projection):
    result = []
    for row in rows if isinstance(rows, list) else ():
        if (
            not isinstance(row, dict)
            or row.get("datum") != "roof_above_ground_m"
            or not isinstance(row.get("source"), str)
            or not row["source"].strip()
        ):
            continue
        try:
            data = np.asarray(row.get("samples"), float)
        except (ValueError, TypeError):
            continue
        if (
            data.ndim != 2
            or data.shape[1] != 3
            or len(data) < 8
            or not np.isfinite(data).all()
            or np.any(np.abs(data[:, :2]) > [90, 180])
            or np.any(data[:, 2] <= 0)
        ):
            continue
        points = shapely.points(*projection.to_local(*data[:, :2].T))
        result.append(Observations(row["source"], points, data[:, 2], shapely.STRtree(points)))
    return result


def roof_reading(region, survey):
    """Reject ambiguous, sparse or spatially concentrated hits near facade edges."""
    inner = region.buffer(-0.55)
    ids = survey.index.query(inner, predicate="contains")
    if len(ids) < 8:
        return None
    z = survey.heights[ids]
    median = np.median(z)
    good = np.abs(z - median) <= max(0.8, 0.018 * median)
    if good.mean() < 0.68:
        return None
    footprint = shapely.convex_hull(shapely.multipoints(survey.points[ids[good]]))
    if footprint.area < 0.4 * inner.area:
        return None
    return round(float(np.median(z[good])), 2)


def reconcile(solids, surveys, estimated=False):
    """One compatible source per building. Never stretch a whole shell by a roof/tip ratio."""
    from .massing import Solid

    original = max(s.top for s in solids)
    regions = [
        s.footprint.difference(shapely.union_all([q.footprint for q in solids if q.top > s.top]))
        for s in solids
    ]
    candidates = []
    for survey in surveys:
        hits = [roof_reading(r, survey) if r.area > 12 else None for r in regions]
        if sum(h is not None for h in hits) < 2:
            continue
        # Every topmost body needs corroboration. A lower observation cannot sever a support.
        if any(
            (s.top == original and h is None)
            or (
                h is not None
                and (
                    h > original
                    or abs(h - s.top) > max(2, 0.25 * s.top)
                    or h <= s.bottom + 0.5
                    or (h != s.top and any(q.bottom == s.top for q in solids))
                )
            )
            for s, h in zip(solids, hits)
        ):
            continue
        # Keep coherent roof planes together despite small laser noise.
        levels = {}
        for s, h in zip(solids, hits):
            if h is not None:
                levels.setdefault(s.top, []).append(h)
        if any(np.ptp(k) > max(2, 0.04 * np.median(k)) for k in levels.values()):
            continue
        updated = [
            Solid(s.footprint, s.bottom, round(float(np.median(levels[s.top])), 2) if h else s.top)
            for s, h in zip(solids, hits)
        ]
        interpolated = 0
        if estimated:
            knots = sorted(levels)
            for i, (s, h) in enumerate(zip(solids, hits)):
                if h is not None or not knots[0] < s.top < knots[-1] or s.bottom:
                    continue
                if any(q.bottom == s.top for q in solids):
                    continue
                # Interpolate an unmeasured level only between two corroborated planes.
                fit = float(np.interp(s.top, knots, [np.median(levels[k]) for k in knots]))
                if fit <= original and abs(fit - s.top) <= 0.25 * s.top:
                    updated[i] = Solid(s.footprint, s.bottom, round(fit, 2))
                    interpolated += 1
        if any(s.top <= s.bottom + 0.5 for s in updated):
            continue
        if any(
            a.top < b.top and c.top > d.top * 1.03
            for a, c in zip(solids, updated)
            for b, d in zip(solids, updated)
        ):
            continue
        candidates.append(
            (
                updated,
                dict(
                    source=survey.source,
                    interpolated=interpolated,
                    matched_parts=sum(h is not None for h in hits),
                    roof_agl_m=max(s.top for s in updated),
                ),
            )
        )
    return candidates[0] if len(candidates) == 1 else (solids, None)


def viewpoints(raw, projection):
    return [
        (Point(*projection.to_local(row["lat"], row["lon"])), layers.parse_length(row["tags"].get("level")))
        for row in raw.get("elements", ())
        if row.get("type") == "node"
        and "lat" in row
        and "lon" in row
        and row.get("tags", {}).get("tourism") == "viewpoint"
        and row["tags"].get("level")
    ]


def guardrail(mesh, poly, z):
    """Estimated open safety rail inset on a mapped rooftop lookout."""
    colour = (0.17, 0.18, 0.19)
    count = 0
    for inset in layers.polygons_of(poly.buffer(-0.65, join_style="mitre")):
        ring = np.asarray(inset.simplify(0.15).exterior.coords)
        for a, b in zip(ring, ring[1:]):
            span = np.linalg.norm(b - a)
            if span < 0.1 or count >= 140:
                continue
            u = (b - a) / span
            for h in (0.52, 1.08):
                layers.add_oriented_box(mesh, (a + b) / 2, u, span / 2, 0.038, z + h, z + h + 0.05, colour)
            for p in np.linspace(a, b, max(1, int(np.ceil(span / 2.4))), endpoint=False):
                layers.add_oriented_box(mesh, p, u, 0.038, 0.038, z, z + 1.08, colour)
                count += 1
                if count >= 140:
                    break
    return count
