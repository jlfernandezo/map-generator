"""Replay generated rules and the corresponding OSM geometry using the project CLI."""

import json
import sys
from pathlib import Path
from mapgen.cli import main
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY

root = Path(__file__).parent
out = Path(sys.argv[1]).resolve()
out.mkdir(exist_ok=True, parents=True)
features = (
    [Path(sys.argv[2]).resolve() / "extract.json"] if len(sys.argv) > 2 else sorted(root.glob("*/extract.json"))
)
for path in features:
    sample = json.loads(path.read_text())
    print(path, flush=True)
    lat, lon = sample["center"]
    key = path.parent.name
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
            "--rules",
            str(path.parent / "rules.json"),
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
    print(stats["iconic_buildings"], flush=True)
    tags = json.loads((path.parent / "rules.json").read_text())["tags"]
    for key, t in tags.items():
        for lat, lon, length, east, north, parts in json.loads(t.get("mapgen:temple_views", "[]")):
            x, y = proj.to_local(lat, lon)
            (out / (path.parent.name + ".camera")).write_text(json.dumps([x, y, length, east, north]))
