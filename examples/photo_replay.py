"""Stage trusted local OSM/Panoramax metadata in an isolated cache, replay normal CLI offline."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from mapgen.fetch import Fetcher, is_image
from mapgen.geo import Projection
from mapgen.osm import QUERY
from mapgen.photos import PANORAMAX_URL, search_panoramax


def main():
    parser = argparse.ArgumentParser()
    for key in ("context", "catalog", "cache", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--radius", type=float, default=95)
    args = parser.parse_args()
    data = json.loads(args.context.read_text())
    lat, lon = data["lat"], data["lon"]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-args.radius, -args.radius)
    n, e = proj.to_geo(args.radius, args.radius)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    cache = Fetcher(args.cache)
    cache._write_cache("overpass:" + query, args.context.read_bytes())
    cache._write_cache(PANORAMAX_URL.format(w=w, s=s, e=e, n=n, limit=1000), args.catalog.read_bytes())
    frames = search_panoramax(cache, proj, s, w, n, e)
    cache.get_many([f.image_url for f in frames], check=is_image)
    subprocess.run([sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", str(args.radius),
                    "--cache-dir", str(args.cache), "--offline", "--flat", "--no-ml-buildings",
                    "--no-download-textures", "--ground", "tiled", "--quiet", "-o", str(args.output)], check=True)
    meta = json.loads(args.output.with_suffix(".json").read_text())
    if not meta["stats"]["photos"]:
        raise RuntimeError(meta["notes"])


if __name__ == "__main__":
    main()
