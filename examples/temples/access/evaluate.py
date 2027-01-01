"""No --rules, no entrance annotations. Score only after all GLBs have been written."""

import json
import sys
from pathlib import Path
from math import dist
from mapgen.cli import main
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY

root = Path(__file__).parent
out = Path(sys.argv[1]).resolve()
out.mkdir(exist_ok=True, parents=True)
features = json.loads((root / "samples.json").read_text())
predictions = {}
for sample in features:
    lat, lon = sample["center"]
    way = sample["elements"][0]
    key = str(way["id"])
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-150, -150)
    n, e = proj.to_geo(150, 150)
    query = QUERY.format(**{k: f"{v:.6f}" for k, v in dict(s=s, w=w, n=n, e=e, lat=lat, lon=lon).items()})
    cache = out / "cache"
    Fetcher(cache)._write_cache("overpass:" + query, json.dumps({"elements": sample["elements"]}).encode())
    if main(
        [
            "generate",
            str(lat),
            str(lon),
            "-r",
            "150",
            "--cache-dir",
            str(cache),
            "-o",
            str(out / (key + ".glb")),
            "--offline",
            "--flat",
            "--no-photos",
            "--no-furniture",
            "--ground",
            "tiled",
            "--no-ml-buildings",
            "--no-download-textures",
            "--no-trees",
            "--no-urban-details",
            "--texture-size",
            "256",
            "--no-clouds",
            "--no-haze",
            "--quiet",
        ]
    ):
        raise SystemExit(1)
    stats = json.loads((out / (key + ".json")).read_text())["stats"]
    mark = next((item for item in stats["iconic_buildings"] if item["osm_id"] == way["id"]), {})
    evidence = mark.get("evidence", {})
    predictions[key] = dict(
        area=sample["area"],
        paths=evidence.get("entrances", []),
        rendered=stats["building_details"].get("path_linked_portals", 0),
    )

checks = json.loads((root / "checks.json").read_text())
for sample in features:
    proj = Projection(*sample["center"])
    key = str(sample["elements"][0]["id"])
    truth = [proj.to_local(*pt) for pt in checks[key]]
    result = predictions[key]
    result["references"] = len(truth)
    matches = []
    for i, path in enumerate(result["paths"]):
        for j, point in enumerate(truth):
            matches.append((dist(point, path["position_m"]), i, j))
    used = set()
    matched = set()
    for error, i, j in sorted(matches):
        if error <= 1 and i not in used and j not in matched:
            result["paths"][i]["distance_to_reference_m"] = round(error, 3)
            used.add(i)
            matched.add(j)
    result["matches"] = len(used)
(root / "predictions.json").write_text(json.dumps(predictions, ensure_ascii=False, indent=2) + "\n")
