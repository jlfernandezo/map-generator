"""Estimate a specific wall's bay spacing from the street frames already cached by mapgen.photos.

No pixels leave this stage. Reject occluded or oblique walls and require independent camera
positions to agree in metres before changing the mesh. Confidence is repeatability, not accuracy.
"""

import io
import math
from collections import Counter, defaultdict

import numpy as np
from PIL import Image
from shapely import STRtree
from shapely.geometry import Point, LineString

from . import civic, photos

STEP = 0.2


def rhythm(rectified):
    """Horizontal autocorrelation of high-pass intensity. Refuse flat or irregular walls."""
    pixels = rectified.astype(float)
    if min(pixels.shape) < 8 or pixels.shape[1] < 35:
        return None
    avg = np.pad(pixels, ((0, 0), (8, 8)), mode="edge")
    signal = pixels - np.lib.stride_tricks.sliding_window_view(avg, 17, axis=1).mean(axis=-1)
    contrast = signal.std(axis=1)
    signal = signal[contrast > 7]
    if len(signal) < 6:
        return None
    lags = range(7, min(31, signal.shape[1] // 3 + 1))
    scores = []
    for lag in lags:
        a, b = signal[:, :-lag], signal[:, lag:]
        scores.append(np.mean(a * b) / (np.sqrt(np.mean(a * a) * np.mean(b * b)) + 1e-6))
    peaks = [
        i
        for i in range(1, len(scores) - 1)
        if scores[i] > 0.30 and scores[i - 1] < scores[i] >= scores[i + 1]
    ]
    if not peaks:
        return None
    best = next(i for i in peaks if scores[i] >= 0.88 * max(scores[j] for j in peaks))
    lag = lags[best]
    profile = np.array([signal[:, i::lag].mean() for i in range(lag)])
    if np.ptp(profile) < 10:
        return None
    return lag * STEP, float(scores[best]), float(np.mean(profile < -0.12 * np.ptp(profile)))


def visible(face, camera, height, tree, counts):
    counts["pairs"] += 1
    a, b, axis, normal, length = face
    eye = np.array([camera.x, camera.y])
    distance = (eye - a) @ normal
    if length < 9 or not 5 < distance < 36 or height < 5.5:
        counts["short_low_or_wrong_side"] += 1
        return None
    along = (eye - a) @ axis
    low, high = max(0.2, along - distance), min(length - 0.2, along + distance)
    if high - low < 8:
        counts["narrow_strip"] += 1
        return None
    # Require an unobstructed strip, including on concave footprints.
    for s in np.linspace(low, high, 9):
        ray = LineString([eye, a + axis * s + normal * 0.08])
        if len(tree.query(ray, predicate="intersects")):
            counts["occluded"] += 1
            return None
    counts["clear"] += 1
    return low, high, distance


def measure(face, camera, image, height, tree, counts=None):
    counts = Counter() if counts is None else counts
    strip = visible(face, camera, height, tree, counts)
    if strip is None:
        return None
    low, high, distance = strip
    a, b, axis, normal, length = face
    eye = np.array([camera.x, camera.y])
    x = np.arange(low, high, STEP)
    delta = a + x[:, None] * axis - eye
    angles = (np.arctan2(delta[:, 0], delta[:, 1]) - math.radians(camera.heading) + np.pi) % (
        2 * np.pi
    ) - np.pi
    z = np.arange(3.0, min(height - 0.25, photos.CAMERA_HEIGHT + distance * 0.82), STEP)
    if not len(z):
        return None
    h, w = image.shape
    if camera.fov >= 300:
        col = w * (0.5 + angles / (2 * np.pi))
        row = h * (0.5 - np.arctan2(z[:, None] - photos.CAMERA_HEIGHT, np.linalg.norm(delta, axis=1)) / np.pi)
    elif 20 <= camera.fov <= 135:
        focal = w / (2 * math.tan(math.radians(camera.fov / 2)))
        depth = np.linalg.norm(delta, axis=1) * np.cos(angles)
        if np.min(depth) < 2:
            return None
        col = w / 2 + focal * np.tan(angles)
        row = h / 2 - focal * (z[:, None] - photos.CAMERA_HEIGHT) / depth
    else:
        return None
    valid = (col >= 0) & (col < w)
    if valid.sum() < 40 or len(np.unique(col[valid].astype(int))) < 28:
        return None
    row = row[:, valid]
    row = row[(row.min(axis=1) >= 0) & (row.max(axis=1) < h)]
    if len(row) < 8:
        return None
    counts["projected"] += 1
    return rhythm(image[row.astype(int), col[valid].astype(int)])


def supplement(records, candidates, selected, remaining):
    """Recover stations removed by the general 12 m grid, only for clear SD views.

    Keep all generic picks and use spare slots only. Never count a recovered station
    as evidence until it passes the same image and independent-view tests.
    """
    if remaining <= 0:
        return []
    hosts = [
        r
        for r in records
        if r.get("architecture")
        and r["architecture"].kind == "hospital"
        and not (r["skip"] or r["min_height"] or r.get("hospital_survey"))
    ]
    if not hosts:
        return []
    sites = STRtree([r["poly"] for r in hosts])
    tree = STRtree([r["poly"] for r in records])
    faces = [list(civic.faces(r["poly"])) for r in hosts]
    picked = {p.id for p in selected}
    spare = []
    counts = Counter()
    for cam in photos.thin(candidates, cell=4, limit=len(candidates)):
        if cam.id in picked or not cam.panorama_url:
            continue
        near = sites.query(Point(cam.x, cam.y), predicate="dwithin", distance=36)
        if any(visible(face, cam, hosts[i]["height"], tree, counts) for i in near for face in faces[i]):
            spare.append(cam)
            if len(spare) >= remaining:
                break
    return spare


def collect(records, used, fetcher, limit=72, counts=None):
    """Key by scene record and exact exterior edge, never by place name or building class alone."""
    counts = Counter() if counts is None else counts
    readings = defaultdict(list)
    if not used or not hasattr(fetcher, "_read_cache"):
        return readings
    hosts = [
        i
        for i, r in enumerate(records)
        if r.get("architecture")
        and r["architecture"].kind == "hospital"
        and not r["skip"]
        and not r["min_height"]
        and not r.get("hospital_survey")
    ]
    if not hosts:
        return readings
    counts["eligible_hosts"] = len(hosts)
    sites = STRtree([records[i]["poly"] for i in hosts])
    tree = STRtree([r["poly"] for r in records])
    faces = {}
    covered = set()
    for cam in used:
        near = sites.query(Point(cam.x, cam.y), predicate="dwithin", distance=36)
        if not len(near):
            continue
        if limit <= 0:
            break
        counts["near_frames"] += 1
        if (
            cam.source == "panoramax"
            and cam.fov >= 300
            and (not cam.panorama_url or cam.image_url != cam.panorama_url)
        ):
            counts["thumbnail"] += 1
            continue
        limit -= 1
        raw = fetcher._read_cache(cam.image_url)
        if not raw or not np.isfinite([cam.x, cam.y, cam.heading, cam.fov]).all():
            continue
        try:
            with Image.open(io.BytesIO(raw)) as im:
                if cam.fov >= 300 and abs(im.width / im.height - 2) > 0.03:
                    counts["bad_ratio"] += 1
                    continue
                image = np.asarray(im.convert("L"))
        except OSError:
            continue
        counts["sd" if cam.panorama_url else "other"] += 1
        covered.update(near)
        for j in near:
            i = hosts[int(j)]
            if i not in faces:
                faces[i] = list(civic.faces(records[i]["poly"]))
            for edge, face in enumerate(faces[i]):
                value = measure(face, cam, image, records[i]["height"], tree, counts)
                if value:
                    counts["signals"] += 1
                    readings[i, edge].append((cam, *value))
    counts["near_hosts"] = len(covered)
    counts["candidate_walls"] = len(readings)
    counts["multi_frame_walls"] = sum(len(v) > 1 for v in readings.values())
    return readings


def agree(values):
    """Require agreement between different stations, without averaging incompatible rhythms."""
    if len(values) < 2:
        return None
    groups = []
    for item in values:
        group = [item]
        for candidate in values:
            cam, pitch = candidate[:2]
            if abs(pitch - item[1]) <= 0.12 * item[1] and all(
                cam.id != other.id and math.hypot(cam.x - other.x, cam.y - other.y) >= 4
                for other, *_ in group
            ):
                group.append(candidate)
        groups.append(group)
    group = max(groups, key=len)
    if len(group) < 2 or len(group) <= len(values) / 2:
        return None
    return {
        "pitch_m": round(float(np.median([v[1] for v in group])), 2),
        "opening_share": round(float(np.median([v[3] for v in group])), 2),
        "agreement": round(len(group) / len(values), 2),
        "views": len(group),
        "confidence": "medium" if len(group) >= 3 else "low",
    }


def assign(records, used, fetcher):
    counts = Counter()
    for (index, edge), values in collect(records, used, fetcher, counts=counts).items():
        result = agree(values)
        if result:
            records[index].setdefault("wall_rhythm", {})[edge] = result
            counts["agreed"] += 1
    return dict(counts)


def decorate(pieces, rec, ref, eave, blind, colour):
    """Only replace the measured sides. Unknown storeys, window sill and frame depths are estimates."""
    from . import iconic

    if not rec.get("wall_rhythm"):
        return
    height = eave - ref
    tags = rec["feat"].tags
    if tags.get("window") == "no" or tags.get("mapgen:facade") or height < 5:
        return
    info = rec.get("photo") or {}
    storey = info.get("level_height", 3.4)
    try:
        floors = int(tags["building:levels"])
    except (KeyError, ValueError, TypeError):
        floors = round(height / storey)
    if not 1 <= floors <= 30 or not 2.3 <= height / floors <= 5.5:
        return
    step = height / floors
    budget = 480
    for edge, (a, b, u, n, length) in enumerate(civic.faces(rec["poly"])):
        result = rec["wall_rhythm"].get(edge)
        if not result or blind and blind(a, b):
            continue
        bays = max(1, round(length / result["pitch_m"]))
        if bays * floors > budget or abs(length / bays / result["pitch_m"] - 1) > 0.14:
            continue
        budget -= bays * floors

        def strip(mesh, left, right, lo, hi, tone):
            iconic.quad(mesh, [[*left, lo], [*right, lo], [*right, hi], [*left, hi]], tone)

        strip(pieces.trim, a + n * 0.04, b + n * 0.04, ref, eave, colour)
        width = np.clip(result["opening_share"], 0.2, 0.89) * length / bays
        for j in range(floors):
            z = ref + j * step
            for i in range(bays):
                mid = a + u * length * (i + 0.5) / bays + n * 0.075
                left, right = mid - u * width / 2, mid + u * width / 2
                strip(pieces.glass, left, right, z + 0.24 * step, z + 0.78 * step, [0.068, 0.135, 0.18])
                strip(
                    pieces.trim,
                    mid - 0.035 * u + 0.01 * n,
                    mid + 0.035 * u + 0.01 * n,
                    z + 0.24 * step,
                    z + 0.78 * step,
                    [0.51, 0.55, 0.54],
                )
                iconic.quad(
                    pieces.trim,
                    [
                        [*pt, z + 0.235 * step]
                        for pt in (
                            left - 0.045 * n,
                            left + 0.12 * n,
                            right + 0.12 * n,
                            right - 0.045 * n,
                        )
                    ],
                    [0.54, 0.54, 0.53],
                )
        result["rendered_bays"] = bays
        pieces.count("street_observed_walls")


def sampled_pattern(rec):
    """A radiometric fraction is an estimate, never a count of openings."""
    info = rec.get("photo") or {}
    ratio = info.get("window_ratio")
    tags = rec["feat"].tags
    if (
        ratio is None
        or not 0.08 <= ratio <= 0.72
        or info.get("samples", 0) < 48
        or any(tags.get("mapgen:" + t) for t in ("facade", "floor_height", "ward_windows", "bay_width"))
    ):
        return None
    return "sampled_" + str(min((15, 25, 35, 45), key=lambda v: abs(v - 100 * ratio)))


def report(records):
    """Do not equate an estimated facade or a mapped footprint with a photo match."""
    rows = []
    for r in records:
        if not r.get("architecture") or r["architecture"].kind != "hospital" or r["skip"]:
            continue
        f = r["feat"]
        rhythm = [dict(edge=i, **v) for i, v in r.get("wall_rhythm", {}).items() if "rendered_bays" in v]
        measured = bool(f.tags.get("height") or f.tags.get("building:height"))
        survey = bool(r.get("survey_credits"))
        rows.append(
            dict(
                osm_id=f.osm_id,
                height=(
                    "mapped"
                    if measured
                    else ("photo_estimate" if r.get("height_from_image") else "estimated")
                ),
                facade=(
                    "assisted"
                    if survey
                    else (
                        "multiview"
                        if rhythm
                        else (
                            "observed_elevation"
                            if r.get("observed_hospital")
                            else "street_sample" if r.get("photo") else "estimated"
                        )
                    )
                ),
                confidence="medium" if survey or r.get("observed_hospital") else "low",
                sampled_ratio=r.get("sampled_ratio"),
                walls=rhythm,
                public_nodes=len(r.get("public_exterior", [])),
                mapped_covers=len(r.get("covers", [])),
            )
        )
    return rows
