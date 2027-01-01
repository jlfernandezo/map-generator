"""Compile spatially matched open data and street panoramas to apartment rules."""

import argparse
import json
from pathlib import Path
import base64
import io
import uuid

import numpy as np
from PIL import Image
import shapely
from shapely.geometry import LineString, Point, shape
from shapely.geometry.polygon import orient

from . import layers, photos, residential
from .geo import Projection
from .osm import parse_osm


def buildings(raw, proj):
    kinds = {}
    for el in raw["elements"]:
        if el["type"] in ("way", "relation"):
            kinds.setdefault(el["id"], set()).add(el["type"])
    items = layers.filter_building_parts(parse_osm(raw, proj))
    seen = {}
    for f in items:
        seen[f.osm_id] = seen.get(f.osm_id, 0) + 1
    targets = {}
    for f in items:
        types = kinds.get(f.osm_id, set())
        if (
            len(types) == 1
            and seen[f.osm_id] == 1
            and f.kind == "building"
            and residential.eligible(f.tags)
        ):
            targets[f"{next(iter(types))}/{f.osm_id}"] = f
    return targets, shapely.STRtree([f.geom for f in items])


def match_heights(targets, geojson, proj, field="height", units=1.0):
    """One-to-one polygon matches only. Never transfer a tower height to a neighbouring wing."""
    shapes = []
    values = []
    for row in geojson["features"]:
        try:
            h = float(row["properties"][field]) * units
            poly = shapely.transform(
                shapely.force_2d(shape(row["geometry"])),
                lambda xy: np.column_stack(proj.to_local(xy[:, 1], xy[:, 0])),
            )
        except (
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            shapely.errors.GEOSException,
        ):
            continue
        if (
            not 2.5 <= h <= 500
            or poly.geom_type not in ("Polygon", "MultiPolygon")
            or not poly.is_valid
            or poly.area < 10
        ):
            continue
        shapes.append(poly)
        values.append(h)
    tree = shapely.STRtree(shapes)
    matches = {}
    for key, f in targets.items():
        poly = f.geom
        scores = []
        for i in tree.query(poly, predicate="intersects"):
            overlap = poly.intersection(shapes[i]).area
            scores.append((overlap / (poly.area + shapes[i].area - overlap), int(i)))
        scores.sort(reverse=True)
        if (
            not scores
            or scores[0][0] < 0.78
            or (len(scores) > 1 and scores[1][0] > 0.15)
        ):
            continue
        iou, i = scores[0]
        matches.setdefault(i, []).append(
            (key, {"height": round(values[i], 2), "iou": round(iou, 3)})
        )
    return dict(group[0] for group in matches.values() if len(group) == 1)


def cameras(catalog, proj, index):
    result = {}
    for item in catalog["features"]:
        props = item.get("properties", {})
        if (
            props.get("license") not in {"etalab-2.0", "CC0-1.0"}
            or (props.get("pers:interior_orientation") or {}).get("field_of_view")
            != 360
        ):
            continue
        try:
            lon, lat = item["geometry"]["coordinates"][:2]
            xy = np.asarray(proj.to_local(lat, lon))
            heading = float(props["view:azimuth"])
            error = float(props["quality:horizontal_accuracy"])
        except (TypeError, ValueError, KeyError):
            continue
        if not (
            0 <= error <= 3 and 0 <= heading <= 360 and np.isfinite(xy).all()
        ) or not props.get("geovisio:producer"):
            continue
        if len(index.query(Point(xy), predicate="intersects")) == 0:
            result[item["id"]] = (xy, heading, error, item)
    return result


def candidates(targets, index, cams, heights):
    if not cams:
        return
    positions = np.array([v[0] for v in cams.values()])
    ids = list(cams)
    for key, f in targets.items():
        tags = f.tags
        h = layers.parse_length(
            tags.get("height") or tags.get("building:height")
        ) or heights.get(key, {}).get("height")
        levels = layers.parse_length(tags.get("building:levels"))
        if not h or not 8 <= h <= 55 or (levels and levels < 3):
            continue
        coords = np.array(orient(f.geom.simplify(0.15)).exterior.coords)
        for a, b in zip(coords, coords[1:]):
            length = np.linalg.norm(b - a)
            if not 8 <= length <= 55:
                continue
            u = (b - a) / length
            out = np.array([u[1], -u[0]])
            middle = (a + b) * 0.5
            depth = (positions - middle) @ out
            offset = abs((positions - middle) @ u)
            ok = (
                (depth >= max(5, length * 0.32, h * 0.32))
                & (depth <= 29)
                & (offset <= depth * 0.87)
            )
            ranking = []
            for i in np.flatnonzero(ok):
                score = (
                    offset[i] / depth[i]
                    + 0.1 * cams[ids[i]][2]
                    + 0.12 * abs(length / depth[i] - 1.6)
                )
                ranking.append((score, ids[i]))
            chosen = []
            for score, identifier in sorted(ranking):
                xy = cams[identifier][0]
                if any(np.linalg.norm(xy - cams[other][0]) < 1.8 for other in chosen):
                    continue
                # The entire observed strip must be clear, including the outer bays.
                rays = [
                    LineString([xy, a + (b - a) * t + out * 0.2])
                    for t in np.linspace(0.04, 0.96, 13)
                ]
                if index.query(rays, predicate="intersects").size:
                    continue
                chosen.append(identifier)
                if len(chosen) == 4:
                    break
            if len(chosen) >= 3:
                yield key, (a, u, out, length, h), chosen


def rectify(rgb, wall, cam):
    a, u, out, width, height = wall
    xy, heading = cam[:2]
    columns = np.linspace(0.01, 0.99, round(width * 16))[:, None]
    rays = a + columns * width * u - xy
    az = np.arctan2(rays[:, 0], rays[:, 1]) / (2 * np.pi) - heading / 360
    z = np.linspace(height, 0.05, round(height * 16))[:, None] - photos.CAMERA_HEIGHT
    alt = np.arctan2(z, np.linalg.norm(rays, axis=1)) / np.pi
    x = ((az + 0.5) % 1 * rgb.shape[1]).astype(int)
    y = ((0.5 - alt) * rgb.shape[0]).astype(int)
    return rgb[y, x]


def alignment(base, other):
    """Compare high-pass detail after a small translation. No perspective fitting to the control."""
    from scipy.ndimage import gaussian_filter
    from scipy.signal import correlate

    def detail(rgb):
        y = rgb.astype(float) @ [0.299, 0.587, 0.114]
        return np.clip(gaussian_filter(y, 0.8) - gaussian_filter(y, 5), -38, 38)

    a, b = map(detail, (base, other))
    if min(a.std(), b.std()) < 6:
        return 0.0, (0, 0)
    dy, dx = [min(20, n // 9) for n in a.shape]
    cut = a[dy:-dy, dx:-dx]
    correlation = correlate(b, cut, mode="valid", method="fft")
    y, x = np.unravel_index(np.argmax(correlation), correlation.shape)
    aligned = b[y : y + cut.shape[0], x : x + cut.shape[1]]
    score = np.corrcoef(cut.ravel(), aligned.ravel())[0, 1]
    return (round(float(score), 4) if np.isfinite(score) else 0.0), (
        int(y - dy),
        int(x - dx),
    )


def move(other, shift):
    return other[
        np.clip(np.arange(len(other)) + shift[0], 0, len(other) - 1)[:, None],
        np.clip(np.arange(other.shape[1]) + shift[1], 0, other.shape[1] - 1),
    ]


def segments(mask):
    borders = np.flatnonzero(np.diff(np.r_[0, mask, 0]))
    return list(zip(borders[::2], borders[1::2]))


def measure(base, second):
    """Dark openings common to two viewpoints. Repeated sill edges are railing candidates."""
    from scipy.ndimage import gaussian_filter, gaussian_filter1d, maximum_filter
    from scipy.signal import find_peaks

    Y = np.stack([im.astype(float) @ [0.299, 0.587, 0.114] for im in (base, second)])[
        :, ::-1, :
    ]
    h, w = Y.shape[1:]
    sm = gaussian_filter(Y, (0, 1.6, 1.6))
    drop = maximum_filter(sm, size=(1, 26, 26)) - sm
    dark = np.all(
        (drop > 24) & (sm < np.percentile(sm, 70, axis=(1, 2))[:, None, None] * 0.91),
        axis=0,
    )
    profile = gaussian_filter1d(dark.mean(1), 4)
    peaks = find_peaks(profile, distance=36, prominence=0.055, height=0.10)[0]
    rows = []
    openings = []
    doors = []
    rails = []
    for y in peaks:
        if y < 10 or y > h - 8:
            continue
        # Collect adjacent rows and columns, without inventing equally spaced peaks.
        low = high = int(y)
        while low > 1 and profile[low - 1] > 0.53 * profile[y] and low > y - 22:
            low -= 1
        while high < h - 1 and profile[high + 1] > 0.53 * profile[y] and high < y + 22:
            high += 1
        if high - low < 10:
            continue
        spans = segments(gaussian_filter1d(dark[low:high].mean(0), 1.4) > 0.4)
        count = 0
        for l, r in spans:
            if not 8 <= r - l <= 44 or l < 3 or r > w - 3:
                continue
            box = [round(float(v) / 16, 2) for v in (l, low, r, high)]
            if low <= 9 and 26 <= high <= 55 and 11 <= r - l <= 32:
                doors.append(box)
            elif low > 9:
                openings.append(box)
                count += 1
                # A distinct horizontal sill and several fine vertical bars above it.
                band = Y[:, max(low - 5, 0) : low + 11, l:r]
                edges = np.abs(np.diff(band, axis=2)).mean(1)
                repeated = np.all(
                    [
                        len(find_peaks(edge, prominence=8, distance=2)[0]) >= 3
                        for edge in edges
                    ]
                )
                if (
                    low >= 38
                    and repeated
                    and np.all(np.abs(np.diff(band.mean(2), axis=1)).max(1) > 14)
                ):
                    rails.append(box)
        if count >= 2:
            rows.append(round(float(y) / 16, 2))
    gaps = np.diff(rows)
    regular = gaps[(gaps >= 2.4) & (gaps <= 4.6)]
    return dict(
        rows=rows,
        pitch=round(float(np.median(regular)), 2) if len(regular) >= 2 else None,
        openings=openings[:110],
        door_candidates=doors[:5],
        rail_candidates=rails[:32],
    )


def assess(images):
    from itertools import combinations

    best = None
    for i, j in combinations(range(len(images)), 2):
        a, b = images[i], images[j]
        agreement, shift = alignment(a, b)
        if agreement < 0.48:
            continue
        aligned = move(b, shift)
        features = measure(a, aligned)
        if len(features["openings"]) < 3 or not features["rows"]:
            continue
        if best is None or agreement > best[0]:
            best = (agreement, i, j, features, aligned)
    return best


def compile_rules(
    raw, proj, geojson, catalog, folder, field="height", units=1.0, fetch=None
):
    """Return mapgen rules and a separate audit, reserving the last viewpoint before fitting."""

    targets, index = buildings(raw, proj)
    heights = match_heights(targets, geojson, proj, field, units)
    cams = cameras(catalog, proj, index)
    tags = {}
    specs = {}
    audit = {}
    for key, f in targets.items():
        h = layers.parse_length(f.tags.get("height") or f.tags.get("building:height"))
        source = "osm" if h else "missing"
        if not h and key in heights and not f.tags.get("height"):
            h = heights[key]["height"]
            source = "external"
            tags[key] = {
                "height": str(h),
                "mapgen:height_iou": str(heights[key]["iou"]),
            }
        audit[key] = dict(
            height_m=h or None,
            height_source=source,
            external=heights.get(key),
            height_confidence={
                "osm": "reported",
                "external": "matched",
                "missing": "none",
            }[source],
            facade_confidence="none",
            views=[],
            facade="fallback",
        )
    for key, wall, ids in candidates(targets, index, cams, heights):
        row = audit[key]
        credits = []
        images = []
        for id_ in ids:
            cam = cams[id_]
            item = cam[-1]
            props = item["properties"]
            credits.append(
                dict(
                    id=id_,
                    producer=props["geovisio:producer"],
                    license=props["license"],
                    date=props.get("datetime"),
                    accuracy_m=cam[2],
                    collection=item.get("collection"),
                )
            )
            try:
                path = folder / (str(uuid.UUID(id_)) + ".jpg")
                if not path.exists() and fetch:
                    fetch(item, path)
                with Image.open(path, formats=["JPEG"]) as im:
                    if im.width != 2 * im.height or im.width > 8192:
                        break
                    images.append(rectify(np.asarray(im.convert("RGB")), wall, cam))
            except (ValueError, OSError):
                break
        view = dict(images=credits, status="incomplete")
        row["views"].append(view)
        if len(images) != len(ids):
            continue
        best = assess(images[:-1])
        if best is None:
            view["status"] = "insufficient_agreement"
            continue
        score, i, j, features, aligned = best
        a, u, out, length, h = wall
        name = f"res_{key.replace('/','_')}_{len(row['views'])}"
        # Retain only the upper facade, excluding pedestrians and parked vehicles.
        # Keep the near-normal image intact. Restore only clipped highlights from the other exposure.
        rgb = images[i].copy()
        bad = (rgb.min(axis=2) > 247) & (aligned.max(axis=2) < 240)
        rgb[bad] = aligned[bad]
        buf = io.BytesIO()
        Image.fromarray(rgb[:-44]).save(buf, format="PNG")
        spec = dict(
            center=proj.to_geo(*(a + u * length / 2)),
            wall_normal=out.tolist(),
            width=length,
            height=h,
            wall_png=base64.b64encode(buf.getvalue()).decode(),
            features=features,
            credits=[credits[i], credits[j]],
        )
        specs[name] = spec
        patch = tags.setdefault(key, {})
        patch["mapgen:residential_views"] = ",".join(
            filter(None, [patch.get("mapgen:residential_views"), name])
        )
        row["facade"] = "partial"
        row["facade_confidence"] = "medium"
        view.update(
            status="fit",
            key=name,
            training=[i, j],
            agreement=score,
            features=features,
            control=alignment(images[i], images[-1])[0],
        )
    return {"tags": tags, "buildings": {"volumes": specs}}, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("osm", type=Path, help="Overpass JSON with geometry")
    parser.add_argument(
        "folder", type=Path, help="local STAC UUID.jpg files and destination"
    )
    parser.add_argument(
        "--center", nargs=2, type=float, required=True, metavar=("LAT", "LON")
    )
    parser.add_argument("--heights", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--field", default="height")
    parser.add_argument(
        "--units", default=1.0, type=float, help="metres per source unit"
    )
    args = parser.parse_args()

    def collection(path):
        return json.loads(path.read_bytes()) if path else {"features": []}

    args.folder.mkdir(parents=True, exist_ok=True)
    rules, audit = compile_rules(
        json.loads(args.osm.read_bytes()),
        Projection(*args.center),
        collection(args.heights),
        collection(args.catalog),
        args.folder,
        args.field,
        args.units,
    )
    for name, data in [("rules", rules), ("audit", audit)]:
        (args.folder / (name + ".json")).write_text(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
