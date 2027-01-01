"""Compare the same local OSM extracts through the generate CLI. See docs/asset-library."""
import json
from pathlib import Path
import argparse
from unittest.mock import patch

from street_context import context
from mapgen import cli, scene
from mapgen.geo import Projection


CASES = {"ES": ("ES", 40.415, -3.6885), "CL": ("CL", -33.4375, -70.65055),
         "central": ("CL", -33.4514, -70.6791), "reading": ("GB", 51.45926, -.97355)}


def compare(directory, sites, version):
    for site in sites:
        country, lat, lon = CASES[site]
        data, signs, items = context(directory / f"{site}.osm", country, Projection(lat, lon))
        for enabled, label in ([(True, version)] if version else [(False, "before"), (True, "after")]):
            out = directory / f"{site}-{label}.glb"
            rules = directory / f"{site}-{label}.rules.json"
            rules.write_text(json.dumps({"asset_library": enabled}))
            with (patch.object(scene, "fetch_osm", return_value=data),
                  patch.object(scene, "fetch_street_items", return_value=items),
                  patch.object(scene.road_signage, "fetch_signs", return_value=signs)):
                code = cli.main(["generate", str(lat), str(lon), "-r", "100", "-o", str(out),
                                 "--offline", "--flat", "--visual", "high", "--no-download-textures",
                                 "--no-photos", "--no-landmarks", "--texture-size", "128", "--no-clouds",
                                 "--no-haze", "--rules", str(rules), "--cache-dir", str(directory / "cache"),
                                 *(["--instancing"] if version else [])])
                if code:
                    raise SystemExit(code)
            stats = json.loads(out.with_suffix(".json").read_text(encoding="utf8"))["stats"]
            if bool(stats.get("asset_library")) != enabled:
                raise ValueError(f"Unexpected selection for {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--sites", choices=CASES, nargs="+", default=["ES", "CL"])
    parser.add_argument("--sectors", choices=["old", "final", "standalone"])
    args = parser.parse_args()
    compare(args.directory, args.sites, args.sectors)
