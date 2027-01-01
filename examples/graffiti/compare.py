"""Prepare a private replay cache from OSM API extracts and run the installed CLI."""
import gzip
import json
import subprocess
import sys
from pathlib import Path

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY

SITES = {"cl": (-33.4632, -70.6793), "gb": (51.503, -0.081),
         "de": (52.505, 13.445), "jp": (35.6975, 139.773)}


def snapshot(code, folder):
    if code == "cl":
        return gzip.decompress((Path(__file__).parents[1] / "qa/sites/scl.json.gz").read_bytes())
    data = json.loads((folder / code).read_bytes())["elements"]
    nodes = {e["id"]: dict(lat=e["lat"], lon=e["lon"]) for e in data if e["type"] == "node"}
    items = [{"type": "area", "tags": {"ISO3166-1": code.upper()}}]
    for e in data:
        if e["type"] == "way" and all(n in nodes for n in e["nodes"]):
            e["geometry"] = [nodes[n] for n in e["nodes"]]
            items.append(e)
        if e["type"] == "node" and e.get("tags"):
            items.append(e)
    return json.dumps({"elements": items}).encode()


def main(code, folder, dest):
    lat, lon = SITES[code]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-150, -150)
    n, e = proj.to_geo(150, 150)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{(s+n)/2:.6f}", lon=f"{(w+e)/2:.6f}")
    cache = Path(dest) / code
    Fetcher(cache)._write_cache("overpass:" + query, snapshot(code, Path(folder)))
    subprocess.run(["mapgen", "generate", str(lat), str(lon), "-r", "150", "--offline", "--flat",
                    "--no-photos", "--no-ml-buildings", "--no-landmarks", "--no-download-textures",
                    "--texture-size", "256", "--cache-dir", str(cache), "-o", str(cache / "map.glb")], check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
