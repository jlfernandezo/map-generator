"""Isolated OpenStreetMap case studies. Run with PYTHONPATH=. from the checkout."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import requests

from mapgen import extras, osm
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

CASES = {
    "cl": (-33.4644748, -70.6106323, 185, "-70.612,-33.466,-70.608,-33.462", 8647176),
    "par": (48.8737782, 2.2950354, 48, "2.2939,48.8726,2.2962,48.8749", 226413508),
    "ber": (52.5162749, 13.37770245, 48, "13.376,52.5155,13.379,52.5175", 518071791),
}


def extract(path, case):
    lat, lon, r, bbox, target = CASES[case]
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        response = requests.get("https://api.openstreetmap.org/api/0.6/map.json", params={"bbox": bbox}, timeout=60)
        response.raise_for_status()
        path.write_bytes(response.content)
    items = json.loads(path.read_bytes())["elements"]
    nodes = {e["id"]: {k: e[k] for k in ("lat", "lon")} for e in items if e["type"] == "node"}
    ways = {e["id"]: [nodes[n] for n in e["nodes"]] for e in items if e["type"] == "way"}
    proj = Projection(lat, lon)
    selected = []
    for item in items:
        tags = item.get("tags", {})
        if item["id"] != target and not (
            "building:part" in tags
            or tags.get("leisure") in ("pitch", "track")
            or tags.get("tower:type") == "lighting"
            or tags.get("man_made") == "video_wall"
        ):
            continue
        if item["type"] == "way":
            item["geometry"] = ways[item["id"]]
        elif item["type"] == "relation":
            for member in item["members"]:
                member["geometry"] = ways.get(member["ref"], [])
        selected.append(item)
    features = osm.parse_osm({"elements": selected}, proj)
    outline = next(f.geom for f in features if f.osm_id == target)
    ids = {
        f.osm_id
        for f in features
        if outline.covers(f.geom.representative_point()) or (f.tags.get("leisure") and outline.envelope.covers(f.geom))
    }
    return [e for e in selected if e["id"] in ids or e["type"] == "node" or e.get("tags", {}).get("leisure") == "track"]


def generate(case, directory, path):
    lat, lon, r, _, _ = CASES[case]
    proj = Projection(lat, lon)
    elements = extract(path, case)
    s, w = proj.to_geo(-r, -r)
    n, e = proj.to_geo(r, r)
    args = {k: f"{v:.6f}" for k, v in dict(s=s, w=w, n=n, e=e, lat=lat, lon=lon).items()}
    with TemporaryDirectory() as cache:
        fetch = Fetcher(cache)
        for query in (osm.QUERY, extras.DETAILS_QUERY):
            fetch._write_cache("overpass:" + query.format(**args), json.dumps({"elements": elements}).encode())
        subprocess.run(
            [
                sys.executable,
                "-m",
                "mapgen",
                "generate",
                str(lat),
                str(lon),
                "-r",
                str(r),
                "-o",
                str(directory / f"{case}.glb"),
                "--cache-dir",
                cache,
                "--offline",
                "--flat",
                "--no-photos",
                "--no-ml-buildings",
                "--no-download-textures",
                "--no-trees",
                "--no-roads",
                "--resolution",
                "2",
                "--rules",
                str(Path(__file__).with_name("landmark_reference.json")),
            ],
            check=True,
        )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=True, parents=True)
    for name in CASES:
        generate(name, root, Path(sys.argv[2]) / name)
