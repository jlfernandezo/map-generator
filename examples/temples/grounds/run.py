"""Replay real surroundings through generate. Cache only DEM tiles and the local OSM extract."""

import json
import sys
from pathlib import Path

from mapgen.cli import main
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY
from mapgen.terrain import fetch_heightfield

root = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve()
out.mkdir(exist_ok=True, parents=True)
cache = out.parent / "ground-cache"
for country, site in json.loads((root.parent / "footprints.json").read_text()).items():
    lat, lon = site["lat"], site["lon"]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-80, -80)
    n, e = proj.to_geo(80, 80)
    query = QUERY.format(
        **{key: f"{value:.6f}" for key, value in dict(s=s, w=w, n=n, e=e, lat=lat, lon=lon).items()}
    )
    data = json.loads((root / (country + ".json")).read_text())
    data.append({"type": "area", "tags": {"ISO3166-1": country}})
    fetcher = Fetcher(cache)
    fetcher._write_cache("overpass:" + query, json.dumps({"elements": data}).encode())
    fetch_heightfield(fetcher, proj, -80, -80, 41, 41, 4, 4)
    args = [
        "generate",
        str(lat),
        str(lon),
        "-r",
        "80",
        "--cache-dir",
        str(cache),
        "--rules",
        str(root / "rules.json"),
        "-o",
        str(out / (country + ".glb")),
        "--offline",
        "--no-photos",
        "--ground",
        "tiled",
        "--no-ml-buildings",
        "--no-download-textures",
        "--texture-size",
        "256",
        "--parked-cars",
        "--no-clouds",
        "--no-haze",
        "--quiet",
    ]
    if main(args + sys.argv[2:]):
        raise SystemExit(1)
