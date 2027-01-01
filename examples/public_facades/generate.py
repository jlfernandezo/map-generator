"""Desde el checkout a evaluar: python /ruta/a/generate.py /tmp/despues"""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely.geometry import Polygon

sys.path.insert(0, str(Path.cwd()))
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY


def generate(path, folder, survey=None, coarse=False):
    data = json.loads(path.read_text())
    context = path.parent.name == "context"
    geom = data["elements"][0]["geometry"]
    poly = Polygon([(p["lon"], p["lat"]) for p in geom])
    lon, lat = poly.centroid.coords[0]
    proj = Projection(lat, lon)
    radius = 90
    south, west = proj.to_geo(-radius, -radius)
    north, east = proj.to_geo(radius, radius)
    query = QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}",
                         e=f"{east:.6f}", lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    with TemporaryDirectory() as cache:
        Fetcher(cache)._write_cache("overpass:" + query, path.read_bytes())
        args = [sys.executable, "-m", "mapgen", "generate", str(lat), str(lon),
                "-r", str(radius), "--offline", "--cache-dir", cache, "--flat",
                "--no-download-textures", "--no-ml-buildings", "--no-photos",
                "--no-roads", "--no-trees", "--no-furniture", "--no-clouds",
                "--no-haze", "--no-collision", "--texture-size", "256", "--resolution", "2",
                "-o", str(folder / (path.stem + ".glb")), "--quiet"]
        if context:
            for flag in ("--no-roads", "--no-trees", "--no-furniture"):
                args.remove(flag)
            args.extend(["--parked-cars"])
        if coarse:
            args.append("--no-facade-details")
        if survey:
            data["rules"] = json.loads((survey / path.stem / "rules.json").read_text())
        if "rules" in data:
            rules = Path(cache) / "rules.json"
            rules.write_text(json.dumps(data["rules"]))
            args.extend(["--rules", str(rules)])
        subprocess.run(args, check=True)


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir(exist_ok=True, parents=True)
    root = Path(__file__).parent
    survey = None
    if "--survey" in sys.argv:
        root /= "survey/context"
        if "--before" not in sys.argv:
            survey = out / "evidence"
            for path in sorted(root.glob("*.json")):
                subprocess.run([sys.executable, "-m", "mapgen.public_views", str(path),
                                str(survey / path.stem), "--catalog", str(root.parent / path.name)], check=True)
    elif "--context" in sys.argv:
        root /= "context"
    for path in sorted(root.glob("*.json")):
        generate(path, out, survey, "--coarse" in sys.argv)
