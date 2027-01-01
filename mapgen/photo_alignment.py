"""Experimental heading check against mapped verticals. Never a visibility proof."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import shapely


def corner_columns(photo, polygons, tree, width, distance_limit):
    """Project unique exterior corners with a clear approach in plan view."""
    origin = np.array([photo.x, photo.y])
    indices = tree.query(shapely.Point(origin), predicate="dwithin", distance=distance_limit)
    rings = [np.asarray(polygons[i].exterior.coords)[:-1, :2] for i in indices]
    if not rings:
        return np.array([])
    delta = np.vstack(rings) - origin
    distance = np.linalg.norm(delta, axis=1)
    valid = (distance >= 4) & (distance <= distance_limit)
    delta = delta[valid]
    if not len(delta):
        return np.array([])
    ends = origin + delta * (1 - .25 / distance[valid, None])
    rays = shapely.linestrings(np.stack([np.broadcast_to(origin, ends.shape), ends], axis=1))
    blocked, _ = tree.query(rays, predicate="intersects")
    delta = np.delete(delta, np.unique(blocked), axis=0)
    bearing = np.degrees(np.arctan2(delta[:, 0], delta[:, 1]))
    columns, _ = photo.project((bearing - photo.heading) % 360, 0, width, width // 2)
    return np.unique(np.rint(columns).astype(int) % width)


def heading_trial(photo, image, polygons, tree, distance_limit):
    """Estimate yaw only. Return None when corners or the correlation peak are weak.

    Split the search and the check across alternating sorted corners. Use the
    same image for both, so even a successful fit remains an internal diagnostic.
    """
    h, w = image.shape[:2]
    if photo.fov != 360 or photo.reject(w, h) or w < 720:
        return None, {"rejection": "projection_or_resolution"}
    cols = corner_columns(photo, polygons, tree, w, distance_limit)
    # One vote per angular cluster, including the seam.
    if len(cols):
        cols = cols[(cols - np.roll(cols, 1)) % w > w / 60]
    audit = {"corners": len(cols)}
    if len(cols) < 6:
        return None, dict(audit, rejection="insufficient_corners")
    # Subsample rows only. Keep the full horizontal resolution for angular precision.
    grey = image[h * 3 // 8:h // 2:4].mean(axis=2, dtype=np.float32)
    contrast = np.abs(np.roll(grey, 1, axis=1) - np.roll(grey, -1, axis=1))
    strength = np.median(np.minimum(contrast, 80), axis=0)
    strength = np.maximum.reduce([np.roll(strength, k) for k in (-1, 0, 1)])
    search = int(w * 8 / 360)
    shifts = np.arange(-search, search + 1)
    evidence = strength[(cols[:, None] + shifts) % w]
    peaks = []
    for subset in (evidence[::2], evidence[1::2]):
        score = subset.mean(axis=0)
        best = int(np.argmax(score))
        winners = np.sum(subset[:, best] >= 12)
        if winners < 2 or score[best] < np.median(score) + 6 or abs(shifts[best]) == search:
            return None, dict(audit, rejection="weak_edges_or_boundary")
        peaks.append(int(shifts[best]))
    audit["split_offsets_px"] = peaks
    if abs(peaks[0] - peaks[1]) > w / 360:
        return None, dict(audit, rejection="conflicting_edges")
    change = float(-np.mean(peaks) * 360 / w)
    return replace(photo, heading=(photo.heading + change) % 360), dict(audit, delta_deg=change)


def vertical_mask(image):
    """Thin contrasting runs in a level panorama, including at the seam.

    A foreground pole and a structural support can produce the same response.
    Return candidate pixels only. Never classify equipment from this mask.
    """
    height, width = image.shape[:2]
    # Half resolution in both axes for the diagnostic, independently of SD sampling.
    gray = image[::2, ::2].mean(axis=2, dtype=np.float32)
    step = max(2, width // 256)
    left = gray - np.roll(gray, step, axis=1)
    right = gray - np.roll(gray, -step, axis=1)
    ridge = (left * right > 0) & (np.minimum(abs(left), abs(right)) > 24)
    radius = max(2, height // 48)
    padded = np.pad(ridge, ((radius + 1, radius), (0, 0)))
    cumulative = np.cumsum(padded, axis=0, dtype=np.int32)
    length = 2 * radius + 1
    mask = (cumulative[length:] - cumulative[:-length]) > length * .45
    return mask.repeat(2, axis=0).repeat(2, axis=1)[:height, :width]
