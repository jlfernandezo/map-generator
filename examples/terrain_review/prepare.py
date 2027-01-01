"""Cache public OSM XML and Terrarium only, for offline CLI comparisons."""
import argparse
import json
from pathlib import Path

from street_context import context
from mapgen import terrain, osm
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

CASES = {
    "val": ("portxml", -33.029, -71.628, 550, "CL"),
    "lon": ("london", 51.5035, -.1245, 125, "GB"),
    "stgo": ("stgo", -33.4455, -70.6525, 125, "CL"),
    "metro": ("metroxml", -33.03975, -71.6255, 125, "CL"),
}

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("cache", type=Path)
parser.add_argument("--cases", nargs="+", choices=CASES, default=["val", "lon"])
args = parser.parse_args()
source, cache = args.source, args.cache
for case in args.cases:
    name, lat, lon, r, country = CASES[case]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-r, -r)
    n, e = proj.to_geo(r, r)
    data, _, _ = context(source / name, country, proj)
    query = osm.QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                             lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    fetch = Fetcher(cache)
    fetch._write_cache("overpass:" + query, json.dumps(data).encode())
    size = 2*r
    cells = -(-size // 512) * round(size / -(-size // 512) / 4)
    dem = terrain.fetch_heightfield(fetch, proj, -r, -r, cells+1, cells+1, size/cells, size/cells)
    assert not dem.missing_tiles
    print(name, len(data["elements"]), dem.heights.min(), dem.heights.max())
