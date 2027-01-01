"""Offline CLI comparison. Run from either checkout with PYTHONPATH=. and an output directory."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY


def export(path, out):
    data = json.loads(path.read_text())
    lat, lon = data["lat"], data["lon"]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-40, -40)
    n, e = proj.to_geo(40, 40)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    with TemporaryDirectory() as cache:
        Fetcher(cache)._write_cache("overpass:" + query, path.read_bytes())
        hints = path.parent / "photo" / path.name
        subprocess.run([sys.executable, "-m", "mapgen", "generate", str(lat), str(lon),
                        "-r", "40", "--cache-dir", cache, "--offline", "--flat", "--no-photos",
                        "--no-ml-buildings", "--no-download-textures", "--no-urban-details",
                        "--no-furniture", "--no-quality", "--ground", "tiled", "--quiet",
                        *(["--rules", str(hints)] if hints.exists() else []), "-o", str(out / (path.stem + ".glb"))], check=True)


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=True)
    for fixture in sorted(Path(__file__).parent.glob("*.json")):
        export(fixture, dest)
