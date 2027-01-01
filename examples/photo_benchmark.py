"""Compare two checkouts on the same public OSM extract and disjoint collections.

Run once under each checkout. Use the current observer for the held-out control.
Only run with trusted catalogs. Images stay in the local Fetcher cache.
"""
import argparse
import inspect
import json
from pathlib import Path

import numpy as np

from mapgen import layers, osm, photos
from mapgen.fetch import Fetcher
from mapgen.geo import Projection


class Catalog(Fetcher):
    def __init__(self, cache, rows):
        super().__init__(cache)
        self.rows = rows
        self.payload = 0
        self.failures = 0

    def get(self, url, **opts):
        if url.startswith(photos.PANORAMAX_URL.split("?")[0] + "?"):
            return json.dumps({"features": self.rows}).encode()
        return super().get(url, **opts)

    def get_many(self, urls, **opts):
        blobs = super().get_many(urls, **opts)
        self.payload += sum(len(blob or b"") for blob in blobs)
        self.failures += blobs.count(None)
        return blobs


def main():
    parser = argparse.ArgumentParser()
    for key in ("context", "train", "control", "cache", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("--limit", type=int, default=48)
    parser.add_argument("--parts", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.context.read_text())
    proj = Projection(data["lat"], data["lon"])
    kinds = {"building", "building_part"} if args.parts else {"building"}
    buildings = [f for f in osm.parse_osm(data, proj) if f.kind in kinds and f.geom.geom_type == "Polygon"]
    polys = [f.geom for f in buildings]
    heights, bases = zip(*(layers.building_heights(f.tags, f.osm_id, f.geom.area) for f in buildings))
    roofs = {i for i, f in enumerate(buildings) if f.tags.get("building") in ("roof", "carport", "canopy")
             or f.tags.get("wall") == "no"}
    train, control = (json.loads(p.read_text())["features"] for p in (args.train, args.control))

    def sequence(row):
        if row.get("collection"):
            return row["collection"]
        url = next(link["href"] for link in row["links"] if link["rel"] == "self")
        return url.split("/collections/")[1].split("/")[0]

    sequences = {sequence(t) for t in train}
    control = [r for r in control if sequence(r) not in sequences]
    opts = dict(bases=bases, wallless=roofs) if "wallless" in inspect.signature(photos.colours_from_photos).parameters else {}

    def measure(rows, limit=48):
        fetch = Catalog(args.cache, rows)
        if args.coverage and rows is train:
            opts_for_run = dict(opts, coverage=True)
        else:
            opts_for_run = opts
        found, used, notes = photos.colours_from_photos(fetch, proj, (0, 0, 0, 0), polys, heights, max_photos=limit, **opts_for_run)
        rgb = {str(i): (v["colour"] ** (1 / 2.2) * 255).tolist()
               for i, v in found.items() if v.get("colour") is not None}
        return dict(rgb=rgb, covered=len(rgb), total=len(polys), photos=len(used), bytes=fetch.payload,
                    failed=fetch.failures, requests=fetch.stats, wallless=len(roofs.intersection(map(int, rgb))), notes=notes)

    result = measure(train, args.limit)
    result["footprints"] = [f.geom.wkb_hex for f in buildings]
    result["osm_ids"] = [f.osm_id for f in buildings]
    if args.baseline:
        old = json.loads(args.baseline.read_text())
        if result["footprints"] != old["footprints"]:
            raise ValueError("Different footprint set or order")
        reference = measure(control)
        result["control"] = reference
        common = sorted(old["rgb"].keys() & result["rgb"].keys() & reference["rgb"].keys())
        result["common"] = common
        result["mae"] = [float(np.mean([np.abs(np.subtract(reference["rgb"][i], run["rgb"][i]))
                                        for i in common])) if common else None for run in (old, result)]
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
