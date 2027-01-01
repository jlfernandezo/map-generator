"""Experimental spherical stereo. No changes to scene generation or input poses.

Use ENU metres. A fixes the reference frame. Its absolute orientation and the
metric length of the baseline are priors, not observable from one matched pair.
"""
from __future__ import annotations

import math

import numpy as np
import shapely

PX = 2048 / (2 * math.pi)


def bearings(uv, width, height, heading):
    """Unit vectors for a nominally level panorama, clockwise heading from north."""
    u, v = np.asarray(uv).T
    angle = (u / width - .5) * 2 * np.pi + np.radians(heading)
    pitch = (.5 - v / height) * np.pi
    return np.column_stack((np.sin(angle) * np.cos(pitch), np.cos(angle) * np.cos(pitch), np.sin(pitch)))


def _unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def residual(a, b, baseline):
    """Signed, symmetric first-order angular distance to the epipolar constraint."""
    t = _unit(baseline)
    na, nb = np.cross(a, t), np.cross(b, t)
    scale = np.sqrt(np.sum(na**2 + nb**2, axis=1))
    return PX * np.sum(b * na, axis=1) / np.maximum(scale, 1e-9)


def triangulate(a, b, baseline):
    """Midpoint of closest approach, relative to A. Keep validity separate."""
    cosine = np.sum(a * b, axis=1)
    denominator = np.maximum(1 - cosine**2, 1e-12)
    da = (a @ baseline - cosine * (b @ baseline)) / denominator
    db = (cosine * (a @ baseline) - b @ baseline) / denominator
    xyz = (da[:, None] * a + baseline + db[:, None] * b) / 2
    valid = (da > 0) & (db > 0) & (abs(cosine) < math.cos(math.radians(3)))
    return xyz, valid


def solve_pair(a, b, gps, sigma_m):
    """Fit three rotation and two baseline-direction parameters with GPS priors."""
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation

    length = np.linalg.norm(gps)
    sectors = np.floor((np.arctan2(a[:, 0], a[:, 1]) + np.pi) * 4 / np.pi).astype(int) % 8
    info = dict(pairs=len(a), sectors=len(set(sectors)))
    if length < 1 or len(a) < 24 or info["sectors"] < 4:
        return None, dict(info, rejection="insufficient_baseline_or_support")
    # Orthonormal tangent basis. Translation along the baseline is unobservable.
    tangent = np.linalg.svd(gps[None, :])[2][1:]

    def pose(params):
        rotation = Rotation.from_rotvec(params[:3])
        translation = length * _unit(gps + params[3:] @ tangent)
        return rotation, translation

    def objective(params):
        rotation, translation = pose(params)
        errors = residual(a, rotation.apply(b), translation)
        # Regularise motion in world axes, imposing a stronger camera-height prior.
        prior = (translation - gps) / [max(sigma_m, .1), max(sigma_m, .1), .5]
        return np.r_[errors, prior, params[:3] / np.radians(5)]

    fit = least_squares(objective, np.zeros(5), loss="soft_l1", f_scale=1.5, max_nfev=120)
    rotation, translation = pose(fit.x)
    rays = rotation.apply(b)
    xyz, valid = triangulate(a, rays, translation)
    good = valid & (np.abs(residual(a, rays, translation)) <= 3)
    # Inspect only the inlier data Jacobian. Priors must not supply missing rank.
    jac = fit.jac[:len(a)][good] * np.array([1, 1, 1, length, length])
    singular = np.linalg.svd(jac, compute_uv=False)
    info.update(inliers=int(good.sum()), rotation_enu_deg=rotation.as_euler("xyz", degrees=True).tolist(),
                baseline_m=translation.tolist(), inlier_sectors=len(set(sectors[good])))
    if (not fit.success or good.mean() < .6 or info["inlier_sectors"] < 4 or
            len(singular) < 5 or singular[-1] < 1e-3 * singular[0] or singular[0] <= 0):
        return None, dict(info, rejection="weak_or_degenerate_pair")
    return (rotation, translation, xyz[good]), info


def map_matches(points, polygons):
    """Candidate projections to exterior segments. Preserve second-building margin."""
    if not len(points) or not len(polygons):
        return []
    walls = [poly.exterior for poly in polygons]
    distances = shapely.distance(shapely.points(points[:, :2])[:, None], np.asarray(walls)[None, :])
    matches = []
    for i, row in enumerate(distances):
        if not 1 <= points[i, 2] <= 25:
            continue
        order = np.argsort(row)
        j = int(order[0])
        if row[j] > 3 or (len(order) > 1 and row[order[1]] - row[j] < 2):
            continue
        vertices = np.asarray(walls[j].coords)
        edge = np.diff(vertices, axis=0)
        length = np.linalg.norm(edge, axis=1)
        direction = _unit(edge)
        along = np.sum((points[i, :2] - vertices[:-1]) * direction, axis=1)
        normals = direction[:, ::-1] * [-1, 1]
        offsets = np.sum((points[i, :2] - vertices[:-1]) * normals, axis=1)
        candidates = np.flatnonzero((along > .5) & (along < length - .5) & (abs(offsets) <= row[j] + 1e-6))
        if len(candidates) == 1:
            k = candidates[0]
            matches.append((i, j, normals[k], offsets[k]))
    return matches


def align_map(points, polygons):
    """Robust shared horizontal translation, not a correction to the source map."""
    from scipy.optimize import least_squares

    matches = map_matches(points, polygons)
    buildings = {m[1] for m in matches}
    info = dict(anchors=len(matches), buildings=len(buildings))
    if len(matches) < 30 or len(buildings) < 3:
        return None, dict(info, rejection="insufficient_map_support")
    normals = np.stack([m[2] for m in matches])
    offsets = np.array([m[3] for m in matches])
    if np.linalg.cond(normals) > 10:
        return None, dict(info, rejection="parallel_walls")
    fit = least_squares(lambda delta: normals @ delta + offsets, np.zeros(2), loss="soft_l1", f_scale=.4)
    if not fit.success or np.linalg.norm(fit.x) > 3:
        return None, dict(info, rejection="unstable_translation")
    return np.r_[fit.x, 0.], dict(info, shift_m=fit.x.tolist())
