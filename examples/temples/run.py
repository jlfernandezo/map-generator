"""Run from either checkout with PYTHONPATH=. and a separate output directory."""
import json
import sys
from pathlib import Path

from mapgen.cli import main
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY

root = Path(__file__).parent
out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
cache = out / "cache"
for country, site in json.loads((root / "footprints.json").read_text()).items():
    lat, lon = site["lat"], site["lon"]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-65, -65)
    n, e = proj.to_geo(65, 65)
    query = QUERY.format(**{key: f"{value:.6f}" for key, value in
                           dict(s=s, w=w, n=n, e=e, lat=lat, lon=lon).items()})
    data = {"elements": [site["way"], {"type": "area", "tags": {"ISO3166-1": country}}]}
    Fetcher(cache)._write_cache("overpass:" + query, json.dumps(data).encode())
    args = ["generate", str(lat), str(lon), "-r", "65", "--cache-dir", str(cache),
            "--rules", str(root / "rules.json"), "-o", str(out / (country + ".glb")),
            "--offline", "--flat", "--no-photos", "--ground", "tiled", "--no-ml-buildings",
            "--no-download-textures", "--no-urban-details", "--texture-size", "256",
            "--no-clouds", "--no-haze", "--quiet"]
    if main(args + sys.argv[2:]):
        raise SystemExit(1)
