"""Held-out photo/plan audit. Labels are consumed only after blind inference."""
import argparse
import csv
import io
import json
import math
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import shapely
from PIL import Image

from mapgen import layers, photos
from mapgen.fetch import Fetcher, is_image
from mapgen.geo import Projection
from mapgen.photo_alignment import heading_trial

ROOT = Path(__file__).parent


def variants(p):
    yield "nominal", p
    for attr, amount in (("heading", 5), ("x", 2), ("y", 2), ("measured_height_m", .5)):
        base = p.height if attr == "measured_height_m" else getattr(p, attr)
        for sign in (-1, 1):
            yield f"{attr}{sign*amount:+}", replace(p, **{attr: base + sign * amount})


def infer(camera, image, polygons, heights, tree):
    trace = []
    pixels = photos.sample_photo(camera, image, polygons, heights, tree, by_face=True, trace=trace)
    return trace, pixels


def score(labels, camera, image, ids, polygons, observation):
    trace, pixels = observation
    height, width = image.shape[:2]
    faces, corners = [], {}
    for ident, edges, vertex, u, v, x, y in labels:
        idx = ids.index(ident)
        east, north = polygons[idx].exterior.coords[vertex]
        dx, dy = east - camera.x, north - camera.y
        azimuth = math.degrees(math.atan2(dx, dy))
        elevation = math.degrees(math.atan2(-camera.height, math.hypot(dx, dy)))
        pu, pv = camera.project(azimuth - camera.heading, elevation, width, height)
        corners[f"{ident}/{vertex}"] = [float(abs((pu - u + width / 2) % width - width / 2)),
                                         None if v is None else float(abs(pv - v))]
        row = {"building": ident, "edges": edges, "match": "abstain"}
        faces.append(row)
        if not trace:
            continue
        distance = lambda r: abs((r[0] - x + width / 2) % width - width / 2)
        ray = min(trace, key=distance)
        if distance(ray) > width * 1.5 / 360 + 1:
            continue
        _, target, edge = ray
        row["predicted"] = [ids[target], edge]
        if target != idx:
            row["match"] = "neighbour"
        elif edge not in edges:
            row["match"] = "other_face"
        else:
            row["match"] = "correct"
            colour = photos.facade_colours({0: [pixels[target, edge]]}).get(0)
            if colour:
                patch = np.median(image[y-2:y+3, x-2:x+3], axis=(0, 1))
                row["mae"] = float(np.abs(colour["colour"] ** (1/2.2) * 255 - patch).mean())
    return dict(faces=faces, corners=corners)


def evaluate(site, cache):
    context = json.loads((ROOT / (site + ".json")).read_text())
    proj = Projection(context["lat"], context["lon"])
    fetch = Fetcher(cache)
    buildings = context["buildings"]
    ids = [b["id"] for b in buildings]
    polygons = [shapely.Polygon(b["outline"][0], b["outline"][1:]) for b in buildings]
    tree = shapely.STRtree(polygons)
    heights = [layers.building_heights(b["tags"], b["id"], poly.area)[0] for b, poly in zip(buildings, polygons)]
    controls = json.loads((ROOT / "labels.json").read_text())
    results = {}
    for feature in json.loads((ROOT / (site + ".geojson")).read_text())["features"]:
        photo = photos._panoramax(feature, proj)
        image = np.asarray(Image.open(io.BytesIO(fetch.get(photo.image_url, check=is_image))).convert("RGB"))
        for key, raw in variants(photo):
            trial, info = heading_trial(raw, image, polygons, tree, photos.MAX_DISTANCE)
            base = infer(raw, image, polygons, heights, tree)
            corrected = infer(trial, image, polygons, heights, tree) if trial else None
            labels = controls[photo.id[:8]]
            report = dict(id=photo.id, fit=info, nominal=score(labels, raw, image, ids, polygons, base))
            if corrected:
                report["trial"] = score(labels, trial, image, ids, polygons, corrected)
            results.setdefault(key, []).append(report)
    return results


def summary(reports, mode):
    counts, horizontal, vertical, common = Counter(), [], [], []
    for entry in reports:
        if mode not in entry:
            counts["abstain"] += len(entry["nominal"]["faces"])
            continue
        result = entry[mode]
        for u, v in result["corners"].values():
            horizontal.append(u)
            if v is not None:
                vertical.append(v)
        for before, face in zip(entry["nominal"]["faces"], result["faces"]):
            counts[face["match"]] += 1
            if "mae" in face and "mae" in before:
                common.append([before["mae"], face["mae"]])
    return dict(counts=counts, u=round(float(np.median(horizontal)), 2) if horizontal else None,
                v=round(float(np.median(vertical)), 2) if vertical else None,
                common=len(common), mae=np.mean(common, axis=0).round(2).tolist() if common else None)


def export(output, path):
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["site", "variant", "image", "fit_result", "method", "osm", "expected_edges",
                         "match", "assigned_osm", "assigned_edge", "abs_u_px", "abs_v_px", "rgb_mae"])
        for site, trials in output.items():
            for variant, reports in trials.items():
                for report in reports:
                    fit = report["fit"]
                    for mode in ("nominal", "trial"):
                        if mode not in report:
                            continue
                        data = report[mode]
                        remaining = dict(data["corners"])
                        for row in data["faces"]:
                            # Count a shared corner once even if both incident faces are labelled.
                            key = next((k for k in remaining if k.startswith(str(row["building"]) + "/")), None)
                            err = remaining.pop(key, [None, None])
                            writer.writerow([site, variant, report["id"], fit.get("rejection", fit.get("delta_deg")),
                                             mode, row["building"], " ".join(map(str, row["edges"])), row["match"],
                                             *row.get("predicted", [None, None]),
                                             *[None if x is None else round(x, 3) for x in (*err, row.get("mae"))]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = {}
    for name in ("brussels", "lyon"):
        output[name] = evaluate(name, args.cache)
        for variant, rows in output[name].items():
            print(name, variant, summary(rows, "nominal"), summary(rows, "trial"))
    export(output, args.output)
