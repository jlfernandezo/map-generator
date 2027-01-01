"""Prepare a public, live development extract. Use a fresh output directory."""
import argparse
import json
from collections import Counter
from pathlib import Path

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.photos import PANORAMAX_URL


def prepare(lat, lon, radius, out):
    out.mkdir()
    source = Fetcher(out / "metadata")
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-radius, -radius)
    n, e = proj.to_geo(radius, radius)
    features = json.loads(source.get(PANORAMAX_URL.format(s=s, w=w, n=n, e=e, limit=1000)))["features"]
    sequences = Counter(row["collection"] for row in features if row.get("collection"))
    if len(sequences) < 2:
        raise ValueError("Need at least two collections")
    held = sequences.most_common(1)[0][0]
    for key in ("train", "control"):
        rows = [row for row in features if row.get("collection") and (row["collection"] == held) == (key == "control")]
        (out / (key + ".geojson")).write_text(json.dumps(dict(features=rows)))
    margin = radius + 30
    s, w = proj.to_geo(-margin, -margin)
    n, e = proj.to_geo(margin, margin)
    url = f"https://api.openstreetmap.org/api/0.6/map.json?bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}"
    data = json.loads(source.get(url))["elements"]
    nodes = {f["id"]: dict(lat=f["lat"], lon=f["lon"]) for f in data if f["type"] == "node"}
    ways = [dict(type="way", id=f["id"], tags=f["tags"], geometry=[nodes[k] for k in f["nodes"]])
            for f in data if f["type"] == "way" and "tags" in f]
    (out / "context.json").write_text(json.dumps(dict(lat=lat, lon=lon, elements=ways)))
    print("Reserved collection", held, sequences[held])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("lat", "lon", "radius"):
        parser.add_argument(name, type=float)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    prepare(args.lat, args.lon, args.radius, args.out)
