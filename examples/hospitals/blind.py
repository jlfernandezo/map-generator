"""Blind areas, with no object IDs, landmarks or per-building rules.

Fetch once, then use --cached to rerun the same inputs. Only aggregate measurements are published.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from shapely import STRtree
from shapely.geometry import Point

from mapgen import architecture, cli, hospital_campus, hospital_rhythm, layers, osm, photos
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from campus import extract

AREAS = {
    "nantes": (47.2107, -1.5528),
    "paris": (48.8548, 2.3488),
    "strasbourg": (48.575, 7.7447),
    "lyon": (45.7436, 4.8808),
}


def gather(root, name, offline):
    y, x = AREAS[name]
    folder = root / name
    fetch = Fetcher(folder, timeout=18, offline=offline)
    bbox = (y - 0.002, x - 0.003, y + 0.002, x + 0.003)
    url = "https://api.openstreetmap.org/api/0.6/map.json?bbox={1:.6f},{0:.6f},{3:.6f},{2:.6f}".format(*bbox)
    raw = json.loads(fetch.get(url))
    elements, main = extract(raw, "FR")
    projection = Projection(y, x)
    features = osm.parse_osm({"elements": elements}, projection)
    hosts = [f for f in features if f.kind == "building" and architecture.classify(f.tags).kind == "hospital"]
    images = photos.search_panoramax(fetch, projection, *bbox)
    tree = STRtree([f.geom for f in hosts])
    selected = [im for im in images if tree.query_nearest(Point(im.x, im.y), max_distance=39).size]
    candidates = photos.thin(selected, cell=8, limit=90)
    for im in candidates:
        if im.panorama_url:
            im.image_url = im.panorama_url
    fetch.get_many([im.image_url for im in candidates], workers=3, skip_errors=True, retries=1)
    available = [im for im in candidates if fetch._read_cache(im.image_url)]
    collection = json.loads(
        fetch.get(photos.PANORAMAX_URL.format(s=bbox[0], w=bbox[1], n=bbox[2], e=bbox[3], limit=1000))
    )
    return hosts, elements, main, available, projection, fetch, collection


def assess(root, name, offline, render):
    hosts, elements, main, available, projection, fetch, collection = gather(root, name, offline)
    records = []
    for f in layers.filter_building_parts(osm.parse_osm({"elements": elements}, projection)):
        height, low = layers.building_heights(f.tags, f.osm_id, f.geom.area)
        records.append(
            dict(
                feat=f,
                poly=f.geom.simplify(0.15),
                height=height,
                min_height=low,
                skip=False,
                architecture=architecture.classify(f.tags, f.geom),
            )
        )
    counts = Counter()
    readings = hospital_rhythm.collect(records, available, fetch, 90, counts=counts)
    counts["after_general_grid"] = len(photos.thin(available))
    counts["catalog"] = len(collection["features"])
    counts["kept_host_ids"] = len(
        {r["feat"].osm_id for r in records if r["feat"].kind == "building"} & {f.osm_id for f in hosts}
    )
    result = {
        "area": name,
        "analysis": dict(counts),
        "mapped_hosts": len(hosts),
        "available_images": len(available),
        "candidate_walls": len(readings),
        "accepted": [],
        "leave_one_out": [],
    }
    for (i, edge), views in readings.items():
        agreed = hospital_rhythm.agree(views)
        if agreed:
            result["accepted"].append(dict(osm_id=records[i]["feat"].osm_id, edge=edge, **agreed))
        # Never use the held-out image for either pitch or agreement in this fold.
        for j, (cam, measured, *_) in enumerate(views):
            fit = hospital_rhythm.agree(views[:j] + views[j + 1 :])
            if fit:
                result["leave_one_out"].append(
                    dict(
                        frame=cam.id,
                        estimate=fit["pitch_m"],
                        observed=round(measured, 2),
                        error_m=round(abs(fit["pitch_m"] - measured), 2),
                    )
                )
    if render:
        # Same photographed area, but an ordinary mapgen square. The normal CLI selects and thins images.
        radius = 206
        s, w = projection.to_geo(-radius, -radius)
        n, e = projection.to_geo(radius, radius)
        args = dict(
            s=f"{s:.6f}",
            w=f"{w:.6f}",
            n=f"{n:.6f}",
            e=f"{e:.6f}",
            lat=f"{(n+s)/2:.6f}",
            lon=f"{(w+e)/2:.6f}",
        )
        for template, rows in [
            (osm.QUERY, elements),
            (hospital_campus.MAIN_QUERY, main),
            (osm.STREET_ITEMS_QUERY, elements),
        ]:
            fetch._write_cache("overpass:" + template.format(**args), json.dumps({"elements": rows}).encode())
        ids = {im.id for im in available}
        subset = [f for f in collection["features"] if f["id"] in ids]
        key = photos.PANORAMAX_URL.format(s=s, w=w, n=n, e=e, limit=1000)
        fetch._write_cache(key, json.dumps({"features": subset}).encode())
        path = root / name / "auto.glb"
        if cli.main(
            [
                "generate",
                str(projection.lat0),
                str(projection.lon0),
                "-r",
                str(radius),
                "-o",
                str(path),
                "--cache-dir",
                str(root / name),
                "--offline",
                "--flat",
                "--no-landmarks",
                "--no-ml-buildings",
                "--no-download-textures",
                "--ground",
                "tiled",
                "--quiet",
            ]
        ):
            raise SystemExit(1)
        stats = json.loads(path.with_suffix(".json").read_text())["stats"]
        result["cli"] = stats.get("hospital_funnel", {})
        result["rendered"] = [r for r in stats.get("hospital_evidence", []) if r["walls"]]
    (root / name / "scores.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("areas", nargs="*")
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    for name in args.areas or AREAS:
        assess(args.root, name, args.cached, args.render)
