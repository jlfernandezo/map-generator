"""Rectify, cross-check and measure geolocated exterior views of worship buildings."""

import io
import json
import uuid
from pathlib import Path
import numpy as np
from PIL import Image
from shapely import STRtree, LineString
from . import photos, osm, temples
from .geo import Projection
from .fetch import Fetcher, FetchError
from .temple_access import node_rules


def url(row):
    key = str(uuid.UUID(row["id"]))
    parts = "/".join([key[i : i + 2] for i in range(0, 8, 2)] + [key[9:], "sd.jpg"])
    return "https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/" + parts


def cameras(catalog, proj):
    seen = set()
    for item in catalog["features"]:
        if not item.get("id") or item["id"] in seen:
            continue
        p = item.get("properties") or {}
        if (
            p.get("license") not in ("etalab-2.0", "CC0-1.0")
            or not p.get("geovisio:producer")
            or not p.get("datetime")
            or (p.get("pers:interior_orientation") or {}).get("field_of_view") != 360
        ):
            continue
        try:
            lon, lat = item["geometry"]["coordinates"][:2]
            if (
                not 0 <= p["quality:horizontal_accuracy"] <= 4
                or not 0 <= p["view:azimuth"] <= 360
                or item["assets"]["sd"]["href"] != url(item)
            ):
                continue
            xy = np.array(proj.to_local(lat, lon))
        except (TypeError, ValueError, KeyError):
            continue
        if np.isfinite(xy).all():
            seen.add(item["id"])
            yield item, xy


def groups(data, catalog):
    proj = Projection(*data["center"])
    buildings = [f for f in osm.parse_osm(data, proj) if f.kind in ("building", "building_part")]
    tree = STRtree([f.geom for f in buildings])
    cams = list(cameras(catalog, proj))
    ways = {e["id"] for e in data["elements"] if e["type"] == "way"}
    ways.difference_update(e["id"] for e in data["elements"] if e["type"] == "relation")
    for f in buildings:
        if (
            f.osm_id not in ways
            or f.kind != "building"
            or f.tags.get("building") not in ("church", "cathedral", "chapel", "mosque", "synagogue", "temple")
        ):
            continue
        for wall in temples.faces(f.geom.simplify(0.15), None, None):
            _, _, length, mid, out, u = wall
            if not 6 <= length <= 65:
                continue
            rows = []
            for item, xy in cams:
                depth = (xy - mid) @ out
                side = abs((xy - mid) @ u)
                if not (5 <= depth <= 32 and side < depth and length < 4 * depth):
                    continue
                if any(
                    tree.query(LineString([xy, mid + out * 0.06 + t * length * u]), predicate="intersects").size
                    for t in np.linspace(-0.44, 0.44, 13)
                ):
                    continue
                rows.append((side / depth + 0.02 * depth, item, xy))
            selected = []
            for score, item, xy in sorted(rows, key=lambda r: r[0]):
                if all(np.linalg.norm(xy - prev) > 1.7 for _, prev in selected):
                    selected.append((item, xy))
                    if len(selected) == 6:
                        break
            if len(selected) >= 3:
                yield f, wall, selected


def rectify(image, wall, xy, azimuth):
    _, _, length, mid, out, u = wall
    width = 0.8 * length
    rays = mid + u * np.linspace(-width / 2, width / 2, round(width * 18))[:, None] - xy
    yaw = np.arctan2(rays[:, 0], rays[:, 1]) - np.radians(azimuth)
    pitch = np.arctan2(np.linspace(8, 0.5, 136)[:, None] - photos.CAMERA_HEIGHT, np.linalg.norm(rays, axis=1))
    h, w = image.shape[:2]
    return image[((0.5 - pitch / np.pi) * h).astype(int), (((0.5 + yaw / (2 * np.pi)) % 1) * w).astype(int)]


def openings(img):
    import cv2

    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    # A recess must be dark relative to the surrounding masonry, not just the sky.
    threshold = min(55, np.median(gray) * 0.72, np.percentile(gray, 65) - 22)
    mask = (cv2.GaussianBlur(gray, (3, 3), 0) < threshold).astype("uint8")
    parts = []
    for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]:
        if (
            x < 3
            or x + w > gray.shape[1] - 3
            or y < 2
            or not (10 <= w <= 63 and 19 <= h <= 104 and 1.12 < h / w < 4 and area > 0.64 * w * h)
        ):
            continue
        low = (136 - y - h) / 18 + 0.5
        if low < 1 and (w < 16 or h < 34):
            continue
        side = gray[y + h // 4 : y + 3 * h // 4]
        if (
            min(np.median(side[:, max(0, x - 7) : x]), np.median(side[:, x + w : x + w + 7]))
            - np.median(side[:, x : x + w])
            < 18
        ):
            continue
        patch = mask[y : y + h, x : x + w]
        # Compare the spring to the crown, not the brightness of the whole window.
        top = patch[: max(2, w // 5)].mean()
        parts.append(
            tuple(round(float(a), 2) for a in ((x + w / 2 - gray.shape[1] / 2) / 18, low, w / 18, h / 18, top))
        )
    return parts


def match(a, b):
    x, z, w, h, _ = a
    return (
        abs(x - b[0]) < min(0.75, w * 0.7)
        and abs(z - b[1]) < 0.6
        and abs(w - b[2]) < 0.32 * w
        and abs(h - b[3]) < 0.25 * h
    )


def consensus(views):
    # An observation can vote only once for a given feature.
    found = []
    for parts in views:
        for anchor in parts:
            votes = []
            for candidates in views:
                compatible = [p for p in candidates if match(anchor, p)]
                if len(compatible) == 1:
                    votes.append(compatible[0])
            if len(votes) < max(2, len(views) * 0.6):
                continue
            part = np.median(votes, axis=0).round(3).tolist()
            if not any(match(part, v) for v in found):
                found.append(part)
    return sorted(found)


def extract(data, catalog, load, folder):
    proj = Projection(*data["center"])
    output = {}
    reports = []
    for f, w, rows in groups(data, catalog):
        _, _, length, mid, out, u = w
        record = {
            "way": f.osm_id,
            "name": f.tags.get("name"),
            "length": round(float(length), 2),
            "views": [],
            "result": "abstain",
        }
        reports.append(record)
        samples = []
        for item, xy in rows:
            try:
                with Image.open(io.BytesIO(load(item)), formats=["JPEG"]) as im:
                    if im.width != 2 * im.height or not 2048 <= im.width <= 8192:
                        continue
                    crop = rectify(np.asarray(im.convert("RGB")), w, xy, item["properties"]["view:azimuth"])
            except (OSError, ValueError, FetchError):
                continue
            record["views"].append(item["id"])
            samples.append(crop)
        if len(samples) < 3:
            record["reason"] = "insufficient_images"
            continue
        # Last camera never supplies positions, dimensions, colour or the arch classification.
        proposed = consensus([openings(im) for im in samples[:-1]])
        record["proposed"] = proposed
        if not proposed:
            record["reason"] = "no_consensus"
            continue
        held = openings(samples[-1])
        record["control"] = held
        accepted = []
        residuals = []
        for part in proposed:
            hits = [other for other in held if match(part, other)]
            if len(hits) != 1 or sum(match(p, hits[0]) for p in proposed) != 1:
                continue
            accepted.append(part)
            residuals.append(round(abs(part[0] - hits[0][0]), 3))
        if not accepted:
            record["reason"] = "control_disagrees"
            continue
        confidence = "moderate" if max(residuals) <= 0.4 and len(samples) >= 4 else "low"
        record.update(result="partial", accepted=accepted, horizontal_residual_m=residuals, confidence=confidence)
        stem = str(f.osm_id) + "-" + str(len(reports))
        for suffix, image in [("source", samples[0]), ("control", samples[-1])]:
            Image.fromarray(image).save(folder / (stem + "-" + suffix + ".png"))
        record["stem"] = stem
        lat, lon = proj.to_geo(*mid)
        output.setdefault("way/" + str(f.osm_id), []).append([lat, lon, length, *out, accepted])
    return {"tags": {k: {"mapgen:temple_views": json.dumps(v)} for k, v in output.items()}}, reports


def local_extract(center, fetcher):
    """Acquire building outlines, neighboring obstructions and explicitly mapped entrances."""
    proj = Projection(*center)
    s, w = proj.to_geo(-125, -125)
    n, e = proj.to_geo(125, 125)
    query = f'[out:json][timeout:45][bbox:{s:.6f},{w:.6f},{n:.6f},{e:.6f}];(way["building"];way["building:part"];node["entrance"];);out body geom;'
    return {
        "center": center,
        "elements": json.loads(
            fetcher.post_form(
                osm.OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query, rounds=1, check=osm._complete
            )
        )["elements"],
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract", type=Path, nargs="?")
    parser.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--nodes-only", action="store_true")
    parser.add_argument("--images", type=Path)
    args = parser.parse_args()
    if bool(args.center) == bool(args.extract):
        parser.error("Supply an extract or --center LAT LON")
    folder = args.directory
    folder.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(folder / "cache")
    if args.extract:
        data = json.loads(args.extract.read_text())
    else:
        data = local_extract(args.center, fetcher)
        (folder / "extract.json").write_text(json.dumps(data, ensure_ascii=False))
    if args.nodes_only:
        catalog = {"features": []}
    elif args.catalog:
        catalog = json.loads(args.catalog.read_text())
    else:
        proj = Projection(*data["center"])
        s, w = proj.to_geo(-120, -120)
        n, e = proj.to_geo(120, 120)
        try:
            catalog = json.loads(fetcher.get(photos.PANORAMAX_URL.format(w=w, s=s, e=e, n=n, limit=500)))
        except (FetchError, ValueError):
            catalog = {"features": []}

    def load(item):
        if args.images:
            return (args.images / (str(uuid.UUID(item["id"])) + ".jpg")).read_bytes()
        return fetcher.get(url(item), retries=1)

    rules, report = extract(data, catalog, load, folder)
    for key, tags in node_rules(data).items():
        rules["tags"].setdefault(key, {}).update(tags)
    if not report:
        report.append({"result": "abstain", "reason": "no_visible_triplet"})
    used = {key for r in report for key in r.get("views", [])}
    sources = {
        "features": [
            {
                "id": item["id"],
                "geometry": item["geometry"],
                "properties": {
                    k: item["properties"][k]
                    for k in (
                        "view:azimuth",
                        "quality:horizontal_accuracy",
                        "license",
                        "datetime",
                        "geovisio:producer",
                    )
                },
                "assets": {"sd": {"href": url(item)}},
            }
            for item in catalog["features"]
            if item["id"] in used
        ]
    }
    for r in sources["features"]:
        r["properties"]["pers:interior_orientation"] = {"field_of_view": 360}
    for name, value in [("rules", rules), ("report", report), ("sources", sources)]:
        (folder / (name + ".json")).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
