"""Extrae solo vías náuticas de un PBF para repetir una comparación sin conexión.

No usar con la caché habitual. Requiere osmium y un directorio de salida nuevo.
"""

import argparse
import json
from pathlib import Path

import osmium

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY, MOORINGS_QUERY

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("pbf")
parser.add_argument("cache", type=Path)
parser.add_argument("lat", type=float)
parser.add_argument("lon", type=float)
parser.add_argument("--radius", type=float, default=185)
args = parser.parse_args()
args.cache.mkdir(parents=True, exist_ok=False)
cache = Fetcher(args.cache, offline=True)
proj = Projection(args.lat, args.lon)
s, w = proj.to_geo(-args.radius, -args.radius)
n, e = proj.to_geo(args.radius, args.radius)
bounds = dict(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}")
ways, berths = [], []
for way in osmium.FileProcessor(args.pbf).with_locations():
    if not way.is_way():
        continue
    tags = dict(way.tags)
    berth = "mooring" in tags or tags.get("leisure") == "marina" or tags.get("seamark:type") in ("berth", "mooring")
    if not (
        berth
        or tags.get("natural") in ("coastline", "water")
        or tags.get("man_made") in ("pier", "quay")
        or "waterway" in tags
    ):
        continue
    geometry = [dict(lat=p.lat, lon=p.lon) for p in way.nodes if p.location.valid()]
    if not any(
        float(bounds["s"]) <= p["lat"] <= float(bounds["n"]) and float(bounds["w"]) <= p["lon"] <= float(bounds["e"])
        for p in geometry
    ):
        continue
    entry = dict(type="way", id=way.id, tags=tags, geometry=geometry)
    ways.append(entry)
    if berth:
        berths.append(entry)
main = QUERY.format(**bounds, lat=f"{(s+n)/2:.6f}", lon=f"{(w+e)/2:.6f}")
for query, rows in [(main, ways), (MOORINGS_QUERY.format(**bounds), berths)]:
    cache._write_cache("overpass:" + query, json.dumps(dict(elements=rows)).encode())
