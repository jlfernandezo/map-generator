"""Prepare small reproducible offline inputs from osmium export -a id,type -f geojsonseq."""

import json
import subprocess
import sys

import shapely
from shapely.geometry import shape

from mapgen.fetch import Fetcher, is_image
from mapgen.geo import Projection
from mapgen.osm import QUERY
from mapgen.terrain import fetch_heightfield

src, lat, lon, *radius = sys.argv[1:]
r = int(radius[0]) if radius else 160
lat, lon = float(lat), float(lon)
p = Projection(lat, lon)
s, w = p.to_geo(-r, -r)
n, e = p.to_geo(r, r)
area = shapely.box(w, s, e, n)
elements = {}
with open(src + ".seq") as stream:
    for line in stream:
        obj = json.loads(line.lstrip("\x1e"))
        tags = obj["properties"]
        kind, key = tags.pop("@type"), tags.pop("@id")
        if not tags or kind == "node":
            continue
        geom = shape(obj["geometry"])
        if not area.intersects(geom):
            continue

        def coords(ring):
            return [{"lon": x, "lat": y} for x, y in ring.coords]

        elem = {"type": kind, "id": key, "tags": tags}
        if geom.geom_type == "LineString":
            elem["geometry"] = coords(geom)
        elif geom.geom_type in ("Polygon", "MultiPolygon"):
            parts = list(shapely.get_parts(geom))
            if kind == "way" and len(parts) == 1 and not parts[0].interiors:
                elem["geometry"] = coords(parts[0].exterior)
            else:
                elem.update(
                    type="relation",
                    members=[
                        {"type": "way", "role": "outer" if i == 0 else "inner", "geometry": coords(ring)}
                        for part in parts
                        for i, ring in enumerate([part.exterior, *part.interiors])
                    ],
                )
        else:
            continue
        elements[kind, key] = elem
cache = Fetcher(src + "-cache")
query = QUERY.format(**{k: f"{v:.6f}" for k, v in zip(("s", "w", "n", "e", "lat", "lon"), (s, w, n, e, lat, lon))})
cache._write_cache("overpass:" + query, json.dumps({"elements": list(elements.values())}).encode())
print(src, len(elements))
if src != "li":

    def download(urls, **kwargs):
        for url in urls:
            data = subprocess.check_output(["curl", "-fsSL", "--retry", "2", url])
            assert is_image(data)
            cache._write_cache(url, data)
            yield data

    cache.get_many = lambda urls, **kw: list(download(urls))
    fetch_heightfield(cache, p, -r, -r, r // 2 + 1, r // 2 + 1, 4, 4, 15, {})
