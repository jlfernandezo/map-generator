"""Compile local Panoramax STAC images and an OSM extract to plain mapgen rules.

Requires mapgen[recognition]. Keep the second ranked camera as a consistency
check. The full-resolution photos never become textures.
"""

import argparse
import gzip
import json
from pathlib import Path
from uuid import UUID

import numpy as np
from PIL import Image
from shapely import STRtree
from shapely.geometry import LineString, Point

from . import osm, photos, supermarkets
from .geo import Projection
from .store_profiles import Profiles

PPM = 16
TOP = 8


def candidates(data, catalog):
    first = next((v for e in data["elements"] if e["type"] == "way" for v in e.get("geometry", []) if v), None)
    if first is None:
        return
    proj = Projection(first["lat"], first["lon"])
    features = osm.parse_osm(data, proj)
    records = [{"feat": f, "poly": f.geom.simplify(0.15)} for f in features if f.kind in ("building", "building_part")]
    context = supermarkets.Context(data, proj, features)
    shapes = STRtree([r["poly"] for r in records])
    cameras = []
    for row in catalog["features"]:
        p = row.get("properties") or {}
        coords = (row.get("geometry") or {}).get("coordinates") or []
        if (
            len(coords) < 2
            or not row.get("id")
            or not all(
                isinstance(v, (int, float)) and np.isfinite(v)
                for v in (*coords[:2], p.get("quality:horizontal_accuracy"), p.get("view:azimuth"))
            )
        ):
            continue
        if (
            p.get("license") not in ("etalab-2.0", "CC0-1.0")
            or not p.get("geovisio:producer")
            or not p.get("datetime")
            or (p.get("pers:interior_orientation") or {}).get("field_of_view") != 360
            or not 0 <= p.get("quality:horizontal_accuracy", 99) <= 4
        ):
            continue
        lon, lat = coords[:2]
        xy = np.array(proj.to_local(lat, lon))
        if not len(shapes.query(Point(xy), predicate="intersects")):
            cameras.append((xy, row))
    tree = STRtree([Point(xy) for xy, _ in cameras])
    way_ids = {e["id"] for e in data["elements"] if e["type"] == "way"} - {
        e["id"] for e in data["elements"] if e["type"] == "relation"
    }
    for index, walls in Profiles(records).walls.items():
        feat = records[index]["feat"]
        if feat.osm_id not in way_ids:
            continue
        doors = context.by_way.get(feat.osm_id, ())
        for wall in walls:
            a, u, n, length = wall
            if not 8 <= length <= 70:
                continue
            if not any(
                role in ("shop", "yes", "main") and 0 < (point - a) @ u < length and abs((point - a) @ n) < 0.3
                for role, point in doors
            ):
                continue
            bearing = float(np.degrees(np.arctan2(*n)) % 360)
            chosen = supermarkets.facing_wall(records[index]["poly"], bearing)
            if chosen is None or np.linalg.norm(chosen[0] - a) > 0.05:
                continue
            mid = a + u * length / 2
            hits = []
            for i in tree.query(Point(mid), predicate="dwithin", distance=42):
                xy, row = cameras[i]
                depth = (xy - mid) @ n
                offset = abs((xy - mid) @ u)
                if not max(5, length / 4) < depth < 30 or offset > depth:
                    continue
                if any(
                    len(shapes.query(LineString([xy, a + u * t * length + n * 0.08]), predicate="intersects"))
                    for t in np.linspace(0.04, 0.96, 11)
                ):
                    continue
                hits.append((offset / depth + abs(length / depth - 2) * 0.18, xy, row))
            selected = []
            for _, xy, row in sorted(hits, key=lambda v: (v[0], v[2]["id"])):
                if all(np.linalg.norm(xy - other) > 1.5 and row["id"] != prev["id"] for other, prev in selected):
                    selected.append((xy, row))
                if len(selected) == 6:
                    break
            if len(selected) >= 4:
                yield feat, wall, bearing, selected


def project(root, wall, xy, row):
    with Image.open(root / (str(UUID(row["id"])) + ".jpg"), formats=["JPEG"]) as im:
        if im.width != 2 * im.height or not 2048 <= im.width <= 8192:
            raise ValueError("expected equirectangular panorama")
        pixels = np.asarray(im.convert("RGB"))
    a, u, _, width = wall
    rays = a + u * np.linspace(0, width, round(width * PPM))[:, None] - xy
    azimuth = np.degrees(np.arctan2(*rays.T)) - row["properties"]["view:azimuth"]
    elevation = np.arctan2(
        np.arange(TOP * PPM, 0, -1)[:, None] / PPM - photos.CAMERA_HEIGHT, np.linalg.norm(rays, axis=1)
    )
    col = np.rint((0.5 + azimuth / 360) * pixels.shape[1]).astype(int) % pixels.shape[1]
    line = np.rint((0.5 - elevation / np.pi) * pixels.shape[0]).astype(int)
    return pixels[line, col]


def measure(rgb):
    """A contrasting coloured panel between two less saturated wall returns."""
    import cv2

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue, sat, val = hsv.transpose(2, 0, 1).astype(int)
    y, x = np.indices(hue.shape)
    z = TOP - y / PPM
    above = (z >= 3.25) & (z <= 6.5)
    mask = above & (sat > 90) & (val > 38) & (val < 200)
    if mask.sum() < PPM**2:
        return None
    # Circular hue histogram tolerates wrap-around at red.
    hist = np.bincount(hue[mask], minlength=180)
    mode = sum(np.roll(hist, i) for i in range(-8, 9)).argmax()
    support = mask & (abs((hue - mode + 90) % 180 - 90) <= 14)
    density = support.sum(axis=0) / above.sum(axis=0)
    good = np.flatnonzero(density > 0.45)
    if not len(good):
        return None
    groups = np.split(good, np.flatnonzero(np.diff(good) > PPM * 0.45) + 1)
    group = max(groups, key=len)
    left, right = group[0], group[-1] + 1
    if not (PPM * 2 <= right - left < 0.84 * rgb.shape[1] and left > PPM and right < rgb.shape[1] - PPM):
        return None
    across = (x >= left) & (x < right)
    accent = np.median(rgb[across & support], axis=0)
    wide = (
        (np.linalg.norm(rgb - accent, axis=2) < 48)
        & (sat > 90)
        & (val > 38)
        & (val < 200)
        & (abs((hue - mode + 90) % 180 - 90) <= 14)
    )
    levels = np.flatnonzero((wide[:, left:right].mean(axis=1) > 0.58) & (z[:, 0] > 2.3))
    if not len(levels) or levels[0] == 0:
        return None
    if len(levels) < PPM * 0.72:
        return None
    top, bottom = levels[0], levels[-1] + 1
    outside = above & ((x < left - 4) | (x > right + 4)) & (val > 20) & (val < 170)
    if outside.sum() < PPM**2 or support[outside].mean() > 0.18:
        return None
    wall = np.median(rgb[outside], axis=0)
    if np.linalg.norm(wall - accent) < 28:
        return None
    # Estimate the text envelope from light strokes inside the colour panel.
    lettering = (
        across
        & (y > top + 0.18 * (bottom - top))
        & (y < bottom - 0.18 * (bottom - top))
        & (val > accent.max() + 18)
        & (sat < 95)
    )
    columns = np.flatnonzero(lettering.sum(axis=0) >= 3)
    if len(columns) < PPM * 0.6:
        return None
    lo, hi = np.percentile(columns, [4, 96])
    if hi - lo < PPM or hi - lo > 0.9 * (right - left):
        return None
    xyz = np.array([left, right, (lo + hi) / 2, hi - lo, TOP * PPM - top, TOP * PPM - bottom], float) / PPM
    return xyz, accent, wall, np.median(rgb[across & (z >= 1.4) & (z < 2.65)], axis=0)


def read_measurement(root, wall, xy, row):
    try:
        return measure(project(root, wall, xy, row))
    except (OSError, ValueError, KeyError):
        # Missing or invalid images lower coverage instead of stopping a city run.
        return None


def survey(data, catalog, root):
    tags = {}
    report = []
    for feat, wall, bearing, views in candidates(data, catalog):
        check = views.pop(1)
        rows = []
        for xy, row in views:
            value = read_measurement(root, wall, xy, row)
            if value is not None:
                rows.append((row["id"], value))
        if len(rows) < 3:
            continue
        mid = np.median([r[0] for _, r in rows], axis=0)
        group = [
            (k, r)
            for k, r in rows
            if abs(r[0] - mid).max() < 0.65 and np.linalg.norm(r[1] - np.median([q[1] for _, q in rows], axis=0)) < 45
        ]
        if len(group) < max(3, len(views) * 0.6):
            continue
        bounds, accent, wallrgb, glass = [np.median([r[i] for _, r in group], axis=0) for i in range(4)]
        left, right, centre, span, top, base = bounds
        if top - base < 0.8 or not left < centre < right:
            continue
        key = "way/" + str(feat.osm_id)
        if key in tags:
            continue

        def colour(c):
            return "#{:02x}{:02x}{:02x}".format(*np.round(c).astype(int))

        props = {
            "front": round(bearing, 3),
            "source": "https://panoramax.xyz/#pic=" + group[0][0],
            "band": "no",
            "method": "multiview",
            "views": len(group),
            "accent": colour(accent),
            "wall": colour(wallrgb),
            "glass": colour(glass),
            "canopy": round(base, 3),
            "panel_top": round(top, 3),
            "panel_left": round(left, 3),
            "panel_right": round(right, 3),
            "sign_x": round(centre, 3),
            "sign_width": round(span, 3),
        }
        tags[key] = {"mapgen:store:" + k: str(v) for k, v in props.items()}
        if not any(k in feat.tags for k in ("building:colour", "building:color")):
            tags[key]["building:colour"] = colour(wallrgb)
        # A failed holdout is reported, never used to choose the fit.
        independent = read_measurement(root, wall, *check)
        report.append(
            {
                "asset": key,
                "fit": [k for k, _ in group],
                "available": len(views) + 1,
                "control": check[1]["id"],
                "fields": ["panel_left", "panel_right", "sign_center", "sign_width", "panel_top", "panel_bottom"],
                "estimate_m": bounds.round(3).tolist(),
                "control_m": independent[0].round(3).tolist() if independent else None,
                "control_abs_error_m": abs(independent[0] - bounds).round(3).tolist() if independent else None,
            }
        )
    return {"tags": tags}, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("osm", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    raw = args.osm.read_bytes()
    data = json.loads(gzip.decompress(raw) if args.osm.suffix == ".gz" else raw)
    rules, report = survey(data, json.loads(args.catalog.read_text()), args.catalog.parent)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(rules, indent=2))


if __name__ == "__main__":
    main()
