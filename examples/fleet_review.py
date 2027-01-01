"""Produce mapas de control con el CLI real, sin red. PYTHONPATH=. python examples/fleet_review.py DIR"""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from mapgen import osm, vehicles
from mapgen.fetch import Fetcher
from mapgen.geo import Projection


def generate(folder, country, highway, landuse):
    proj = Projection(0, 0)

    def point(x, y):
        lat, lon = proj.to_geo(x, y)
        return {"lat": float(lat), "lon": float(lon)}

    ways = [
        {
            "type": "way",
            "id": 100 + k,
            "tags": {"highway": highway, "lanes": "4"},
            "geometry": [point(x, y) for x in (-260, 260)],
        }
        for k, y in enumerate(range(-160, 161, 40))
    ]
    ways += [
        {"type": "area", "id": 500, "tags": {"ISO3166-1": country}},
        {
            "type": "way",
            "id": 501,
            "tags": {"landuse": landuse},
            "geometry": [point(x, y) for x, y in [(-240, -240), (240, -240), (240, 240), (-240, 240), (-240, -240)]],
        },
    ]
    racks = [
        dict(type="node", id=800 + k, tags={"amenity": "bicycle_parking", "capacity": "3"}, **point(x, 12))
        for k, x in enumerate(range(-50, 51, 20))
    ]
    with TemporaryDirectory() as cache:
        fetcher = Fetcher(cache)
        bounds = [*proj.to_geo(-220, -220), *proj.to_geo(220, 220)]
        params = dict(zip("swne", [f"{a:.6f}" for a in bounds]))
        for query, rows in ((osm.QUERY, ways), (osm.STREET_ITEMS_QUERY, racks)):
            key = "overpass:" + query.format(**params, lat="0.000000", lon="0.000000")
            fetcher._write_cache(key, json.dumps({"elements": rows}).encode())
        rules = Path(cache) / "rules.json"
        opts = {"traffic": {"scale": 2.0, "bus_share": {"primary": 0, "secondary": 0}}}
        if "semi" in vehicles.KINDS:
            opts["vehicles"] = {"semi_share": {"motorway": {"industrial": 0.55}}}
        rules.write_text(json.dumps(opts))
        path = folder / f"{country}.glb"
        subprocess.run(
            [
                "mapgen",
                "generate",
                "0",
                "0",
                "-r",
                "220",
                "--offline",
                "--cache-dir",
                cache,
                "--flat",
                "--no-buildings",
                "--no-trees",
                "--no-download-textures",
                "--texture-size",
                "128",
                "--resolution",
                "3",
                "--traffic",
                "--instancing",
                "--visual",
                "ultra",
                "--rules",
                str(rules),
                "-o",
                str(path),
                "--quiet",
            ],
            check=True,
        )
        data = json.loads(path.with_suffix(".json").read_text())
        print(
            country,
            Counter(r["kind"] for r in data["furniture"]["traffic"]),
            len(data["furniture"].get("bicycle_parkings", [])),
        )


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for context in [("US", "motorway", "industrial"), ("GB", "primary", "commercial"), ("VN", "secondary", "residential")]:
        generate(folder, *context)
