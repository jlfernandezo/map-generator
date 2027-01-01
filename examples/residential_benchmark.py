"""Blind evaluation of residential predictions on unannotated OSM neighbourhoods."""

import json
from pathlib import Path
import sys

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

from mapgen.geo import Projection
from mapgen.osm import parse_osm
from mapgen import layers
from mapgen.residential_context import Neighbours, dimensions, whole, footprint_bay
from mapgen.residential_sites import Sites
from residential_sites import extract

AREAS = {
    "tokyo": "139.793,35.636,139.810,35.649",
    "nyc": "-73.975,40.769,-73.960,40.780",
    "paris": "2.364,48.839,2.380,48.849",
    "toronto": "-79.393,43.640,-79.377,43.653",
    "london": "-0.102,51.516,-0.088,51.526",
    "helsinki": "24.930,60.157,24.952,60.169",
    "lyon": "4.840,45.754,4.855,45.765",
    "vienna": "16.342,48.197,16.357,48.207",
    "zurich": "8.516,47.370,8.529,47.379",
    "oslo": "10.734,59.913,10.753,59.924",
}


def evaluate(path, bbox):
    w, s, e, n = map(float, bbox.split(","))
    proj = Projection((s + n) / 2, (w + e) / 2)
    raw = json.loads(extract(path, bbox))
    fs = parse_osm(raw, proj)
    buildings = [f for f in fs if whole(f) and (dimensions(f.tags)[1] or 0) >= 3]
    truth = STRtree(
        [
            Point(*proj.to_local(el["lat"], el["lon"]))
            for el in raw["elements"]
            if el["type"] == "node" and el["tags"].get("entrance") in ("yes", "main", "staircase")
        ]
    )
    # Keep streets and paths, hide all entrance nodes during prediction.
    sites = Sites(fs, {}, proj, STRtree([]))
    errors, doors = [], []
    available = changed = bays = 0
    for f in buildings:
        h, levels = dimensions(f.tags)
        bays += int(footprint_bay(f.geom) is not None)
        if h:
            # Exclude every polygon from the same feature, including multipart records.
            local = Neighbours([b for b in buildings if b.osm_id != f.osm_id])
            estimate = local.estimate(f.geom, levels)
            previous = levels * layers.LEVEL_HEIGHT + 0.6
            predicted = estimate["height"] if estimate else previous
            errors.append((abs(previous - h), abs(predicted - h)))
            changed += int(estimate is not None)
        candidates = truth.query(f.geom.exterior, predicate="dwithin", distance=0.7)
        if len(candidates):
            available += 1
            found = sites.entrance(f.geom, False)
            if found:
                doors.append(min(Point(found[2]).distance(truth.geometries[i]) for i in candidates))
    return dict(
        buildings=len(buildings),
        plan_bays=bays,
        height_tests=len(errors),
        local=changed,
        mean_error_m=np.mean(errors, axis=0).round(3).tolist() if errors else None,
        doors=available,
        linked=len(doors),
        within5m=sum(d <= 5 for d in doors),
        median_door_error_m=round(float(np.median(doors)), 2) if doors else None,
    )


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(exist_ok=True, parents=True)
    for name, bbox in AREAS.items():
        print(name, json.dumps(evaluate(folder / name, bbox)), flush=True)
