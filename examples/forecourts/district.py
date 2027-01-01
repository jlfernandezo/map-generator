"""CLI replay with neighbouring blocks and Terrarium elevation. Never modifies the normal mapgen cache."""

import json
import subprocess
import sys
from pathlib import Path

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY
from mapgen.terrain import fetch_heightfield


def export(name, out, cache, reduced=False):
    here = Path(__file__).parent
    path = here / "context" / (name + ".json")
    data = json.loads(path.read_text())
    lat, lon = data["lat"], data["lon"]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-95, -95)
    n, e = proj.to_geo(95, 95)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}", lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    fetcher = Fetcher(cache)
    fetch_heightfield(fetcher, proj, -95, -95, 49, 49, 190 / 48, 190 / 48)
    fetcher._write_cache("overpass:" + query, path.read_bytes())
    rules = Path("examples/forecourts/photo") / path.name
    cmd = [
        sys.executable,
        "-m",
        "mapgen",
        "generate",
        str(lat),
        str(lon),
        "-r",
        "95",
        "--cache-dir",
        cache,
        "--offline",
        "--no-photos",
        "--no-ml-buildings",
        "--no-download-textures",
        "--traffic",
        "--parked-cars",
        "--pedestrians",
        "--ground",
        "tiled",
        "--quiet",
        "-o",
        str(out / (name + ".glb")),
    ]
    if reduced:
        cmd += ["--no-facade-details"]
    if rules.exists():
        cmd += ["--rules", str(rules)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    meta = json.loads((out / (name + ".json")).read_text())
    assert not any("salió plano" in note for note in meta.get("notes", []))
    print(
        name,
        meta["terrain"],
        {k: v for k, v in meta["stats"]["building_details"].items() if k.startswith("fuel_")},
        flush=True,
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    for code in [arg for arg in sys.argv[3:] if arg != "--reduced"] or ["scl", "lon", "rio", "uk"]:
        export(code, root, sys.argv[2], "--reduced" in sys.argv[3:])
