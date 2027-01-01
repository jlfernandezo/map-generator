"""Cache public OSM XML and Terrarium only, for offline CLI comparisons."""
import json
import sys
from pathlib import Path

from street_context import context
from mapgen import terrain, osm
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

source, cache = map(Path, sys.argv[1:])
for name, lat, lon, r, country in [('portxml', -33.029, -71.628, 550, 'CL'), ('london', 51.5035, -.1245, 125, 'GB')]:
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
