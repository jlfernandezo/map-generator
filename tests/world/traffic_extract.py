"""Seed a dedicated offline CLI cache from a small local OSM XML extract."""
import json
import subprocess
import sys
import xml.etree.ElementTree as ET

from mapgen.fetch import Fetcher, is_image
from mapgen.geo import Projection
from mapgen.osm import QUERY
from mapgen.terrain import fetch_heightfield


def elements(root, country):
    points = {}
    ways = {}
    yield {"type": "area", "tags": {"ISO3166-1": country}}
    for kind in ("node", "way", "relation"):
        for obj in root.findall(kind):
            key = int(obj.get("id"))
            row = dict(type=kind, id=key, tags={t.get("k"): t.get("v") for t in obj.findall("tag")})
            if kind == "node":
                points[key] = dict(lat=float(obj.get("lat")), lon=float(obj.get("lon")))
                row.update(points[key])
            elif kind == "way":
                ids = [int(n.get("ref")) for n in obj.findall("nd")]
                if not all(i in points for i in ids):
                    continue
                ways[key] = [points[i] for i in ids]
                row.update(nodes=ids, geometry=ways[key])
            else:
                members = []
                for m in obj.findall("member"):
                    ref = int(m.get("ref"))
                    if m.get("type") == "way" and ref in ways:
                        members.append(dict(type="way", ref=ref, role=m.get("role"), geometry=ways[ref]))
                if not members or row["tags"].get("type") != "multipolygon":
                    continue
                row.update(members=members)
            yield row


class ElevationCache(Fetcher):
    def get_many(self, urls, **kwargs):
        result = []
        for url in urls:
            data = self._read_cache(url, is_image)
            if not data:
                data = subprocess.check_output(["curl", "--fail", "-sSL", "--retry", "2", url])
                if not is_image(data):
                    raise ValueError(url)
                self._write_cache(url, data)
            result.append(data)
        return result


def seed(xml, country, lat, lon, radius, cache):
    p = Projection(float(lat), float(lon))
    r = float(radius)
    s, w = p.to_geo(-r, -r)
    n, e = p.to_geo(r, r)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{p.lat0:.6f}", lon=f"{p.lon0:.6f}")
    store = ElevationCache(cache)
    data = list(elements(ET.parse(xml), country))
    store._write_cache("overpass:" + query, json.dumps({"elements": data}).encode())
    hf = fetch_heightfield(store, p, -r, -r, int(r)+1, int(r)+1, 2, 2)
    print("relief", hf.heights.max() - hf.heights.min())


if __name__ == "__main__":
    seed(*sys.argv[1:])
