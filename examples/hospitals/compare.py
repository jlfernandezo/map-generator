"""Run with PYTHONPATH pointing at either checkout. Only replay the isolated footprint."""
import json
import sys
from pathlib import Path

from mapgen import cli, osm
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

root = Path(sys.argv[1]).resolve()
for path in sorted(Path(__file__).parent.glob("*.osm.json")):
    if len(sys.argv) > 2 and path.name.split(".")[0] != sys.argv[2]:
        continue
    data = json.loads(path.read_text())
    element = data["elements"][0]
    points = [point for member in element.get("members", [element]) for point in member["geometry"]]
    lat, lon = [(min(values) + max(values)) / 2 for values in
                ([point[key] for point in points] for key in ("lat", "lon"))]
    projection = Projection(lat, lon)
    poly = osm.parse_osm(data, projection)[0].geom
    radius = int(max(map(abs, poly.bounds))) + 15
    s, w = projection.to_geo(-radius, -radius)
    n, e = projection.to_geo(radius, radius)
    query = osm.QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                             lat=f"{(s+n)/2:.6f}", lon=f"{(w+e)/2:.6f}")
    dest = root / path.name.split(".")[0]
    cache = dest / "cache"
    Fetcher(cache)._write_cache("overpass:" + query, path.read_bytes())
    print(path.name, poly.area, poly.bounds, len(poly.interiors), flush=True)
    args = ["generate", str(lat), str(lon), "-r", str(radius), "-o", str(dest / "model.glb"),
            "--cache-dir", str(cache), "--offline", "--flat", "--no-photos", "--no-landmarks",
            "--no-ml-buildings", "--no-roof-details", "--no-download-textures",
            "--no-trees", "--no-urban-details", "--ground", "tiled", "--quiet"]
    rules = path.with_name(path.name.replace(".osm.", ".rules."))
    if rules.exists():
        args.extend(["--rules", str(rules)])
    if cli.main(args):
        raise SystemExit(1)
