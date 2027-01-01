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


def height_origin(tags):
    """A metric height alone is not evidence of a field measurement."""
    source = str(tags.get("height:source") or tags.get("source:height") or "").lower()
    if not (tags.get("height") or tags.get("building:height")):
        return "levels_estimate"
    if any(t in source for t in ("estimat", "approx", "level")):
        return "estimated"
    if any(t in source for t in ("survey", "measured", "lidar", "laser", "photogram")):
        return "measured"
    return "metric_unknown"


def boundary_width(edge, ids, survey, low, high):
    """Bracket a displaced roof break between returns of the two known planes."""
    points = survey.points[ids]
    along = shapely.line_locate_point(edge, points)
    distance = shapely.distance(edge, points)
    use = (along > 0) & (along < edge.length) & (distance <= 4)
    z = survey.heights[ids][use]
    d = distance[use]
    near = abs(z - high) <= max(1.0, 0.025 * high)
    far = abs(z - low) <= max(1.0, 0.025 * low)
    if near.sum() < 5 or far.sum() < 3 or np.ptp(along[use][near]) < 0.45 * edge.length:
        return None
    outer = d[near].max()
    inner = d[far].min()
    if not 0.8 <= outer <= 2.5 or not -0.25 <= inner - outer <= 1.0:
        return None
    width = round(float((outer + inner) / 2), 2)
    if width > 2.5 or near[d <= width].mean() < 0.7:
        return None
    return width


def align_breaks(solids, hits, survey, protected):
    """Transfer strips only between directly adjacent, ground-supported bodies."""
    from .massing import Solid

    adjusted = list(solids)
    shifts = []
    for i, low in enumerate(solids):
        if low.bottom or not hits[i] or protected[i] or low.footprint.geom_type != "Polygon":
            continue
        ids = survey.index.query(low.footprint, predicate="contains")
        for j, high in enumerate(solids):
            if (
                high.bottom
                or not hits[j]
                or protected[j]
                or high.top - low.top < 8
                or high.footprint.geom_type != "Polygon"
            ):
                continue
            edge = low.footprint.intersection(high.footprint)
            if edge.geom_type != "LineString" or edge.length < 6 or len(edge.coords) != 2:
                continue
            width = boundary_width(edge, ids, survey, low.top, high.top)
            if not width:
                continue
            a, b = np.array(edge.coords)
            axis = (b - a) / edge.length
            normal = np.array([-axis[1], axis[0]])
            if not low.footprint.contains(Point((a + b) / 2 + normal * 0.1)):
                normal *= -1
            # Taper the ends slightly to avoid crossing another interior seam.
            strip = shapely.Polygon([a, b, b + normal * width - axis * 0.1, a + normal * width + axis * 0.1])
            if (
                not adjusted[i].footprint.covers(strip)
                or adjusted[i].footprint.area - strip.area < 0.6 * low.footprint.area
                or any(
                    strip.intersection(s.footprint).area > 0.001
                    for k, s in enumerate(solids)
                    if k not in (i, j)
                )
            ):
                continue
            rest = adjusted[i].footprint.difference(strip)
            raised = adjusted[j].footprint.union(strip)
            if any(not g.is_valid or g.geom_type != "Polygon" for g in (rest, raised)):
                continue
            adjusted[i] = Solid(rest, 0, low.top)
            adjusted[j] = Solid(raised, 0, high.top)
            shifts.append(dict(lower=i, upper=j, width_m=width, area_m2=round(strip.area, 2)))
    return adjusted, shifts


def reconcile(solids, surveys, estimated=False, origins=None, uncapped=False, linked=()):
    """One compatible source per building. Never stretch a whole shell by a roof/tip ratio."""
    from .massing import Solid

    origins = origins or ["metric_unknown"] * len(solids)
    protected = [v == "measured" for v in origins]
    original = max(s.top for s in solids)
    regions = [
        s.footprint.difference(shapely.union_all([q.footprint for q in solids if q.top > s.top]))
        for s in solids
    ]
    candidates = []
    for survey in surveys:
        hits = [roof_reading(r, survey) if r.area > 12 else None for r in regions]
        # An inferred floor count is not a surveyed height cap. Reject individual
        # incompatible returns there, without discarding other well-observed roofs.
        partial = estimated and uncapped
        rejected = False
        for i, (s, h, lock) in enumerate(zip(solids, hits, protected)):
            if h is None:
                continue
            tolerance = max(2, 0.25 * s.top)
            if partial and s.top == layers.LEVEL_HEIGHT:
                tolerance = 6 - layers.LEVEL_HEIGHT
            if (
                h <= s.bottom + 0.5
                or abs(h - s.top) > tolerance
                or (h > original and not partial)
                or (lock and abs(h - s.top) > 0.5)
                or (
                    h != s.top
                    and any(q.bottom == s.top and (i, j) not in linked for j, q in enumerate(solids))
                )
            ):
                hits[i] = None
                rejected |= not partial
        if rejected or sum(h is not None for h in hits) < 2:
            continue
        if not partial and any(s.top == original and h is None for s, h in zip(solids, hits)):
            continue
        # Keep explicit elevations within the relative inlier tolerance of the
        # observed plane. A median roof return need not capture a parapet.
        keep = [
            lock or (h is not None and origin == "metric_unknown" and abs(s.top - h) <= 0.018 * h)
            for lock, h, s, origin in zip(protected, hits, solids, origins)
        ]
        # Equal nominal levels need not share an actual elevation.
        levels = {}
        for s, h in zip(solids, hits):
            if h is not None:
                levels.setdefault(s.top, []).append(h)
        updated = [
            Solid(s.footprint, s.bottom, h) if h and not lock else s for s, h, lock in zip(solids, hits, keep)
        ]
        # Only move an inferred support plane with its directly attached upper body.
        # Explicit clearances and overhangs are immutable.
        for i, j in linked:
            if updated[i].top != solids[i].top:
                if not hits[j] or not hits[i]:
                    rejected = True
                    break
                upper = updated[j]
                updated[j] = Solid(upper.footprint, updated[i].top, upper.top)
        if rejected:
            continue
        interpolated = 0
        if estimated and not partial:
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
        updated, shifts = align_breaks(updated, hits, survey, protected)
        if not shifts and all(a.top == b.top and a.bottom == b.bottom for a, b in zip(solids, updated)):
            continue
        candidates.append(
            (
                updated,
                dict(
                    source=survey.source,
                    boundary_estimates=shifts,
                    parts=[
                        dict(origin=o, original_m=s.top, reading_m=h, roof_m=t.top, bottom_m=t.bottom)
                        for o, s, h, t in zip(origins, solids, hits, updated)
                    ],
                    interpolated=interpolated,
                    matched_parts=sum(h is not None for h in hits),
                    upper_verified=all(
                        h is not None for s, h in zip(updated, hits) if s.top == max(q.top for q in updated)
                    ),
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
