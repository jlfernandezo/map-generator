"""Exercise the optional georeferenced survey on raw OSM and Panoramax, then call the standard CLI."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
import mapgen
from mapgen import landmark_views, photos
from mapgen.geo import Projection
from mapgen.fetch import Fetcher
from landmark_districts import SITES, generate, neighbourhood

# These are search windows, not target IDs or camera annotations.
WINDOWS = {
    "mtp": (43.61104, 3.87278, "FR"),
    "den": (48.86977, 2.35266, "FR"),
    "mart": (48.8689, 2.35555, "FR"),
    "ny": (40.73123, -73.9971, "US"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--public-views-root", type=Path, help="Trusted checkout providing mapgen.public_views")
    parser.add_argument("--window", nargs=3, metavar=("LAT", "LON", "COUNTRY"))
    parser.add_argument("--measure-only", action="store_true")
    args = parser.parse_args()
    if args.public_views_root:
        mapgen.__path__.append(str(args.public_views_root.resolve() / "mapgen"))
    from mapgen import public_views

    windows = WINDOWS
    if args.window:
        lat, lon, code = args.window
        windows = {f"gate-{float(lat):.7f}-{float(lon):.7f}": (float(lat), float(lon), code)}
    args.cache.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(args.cache / "views")
    for site, (lat, lon, country) in windows.items():

        def review(key, one, two, valid, patch, info):
            name = site + "-" + key.replace("/", "-")
            Image.fromarray(np.hstack([one, two, one * valid[:, :, None], patch])).save(args.out / (name + ".png"))

        bbox = f"{lon-.00145:.6f},{lat-.0011:.6f},{lon+.00145:.6f},{lat+.0011:.6f}"
        SITES[site] = (lat, lon, 85, bbox, country)
        data = {"elements": neighbourhood(args.cache, site)}
        proj = Projection(lat, lon)
        url = photos.PANORAMAX_URL.format(w=lon - 0.001, s=lat - 0.0007, e=lon + 0.001, n=lat + 0.0007, limit=500)
        catalog = json.loads(fetcher.get(url))
        rules, report = landmark_views.survey(data, proj, catalog, fetcher, public_views, review=review)
        (args.out / (site + "-report.json")).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        (args.out / (site + ".rules.json")).write_text(json.dumps(rules))
        if args.measure_only or not rules["tags"]:
            continue
        for label, config in [("before", {}), ("after", rules)]:
            folder = args.out / label
            folder.mkdir(exist_ok=True)
            generate(site, folder, args.cache, overrides=config)


if __name__ == "__main__":
    main()
