"""Independent masked evaluation. All pump positions are withheld before geometry generation."""

import json
from pathlib import Path

import numpy as np
from shapely.geometry import Point, box

from mapgen import forecourts, fuel_evidence, fuel_site, layers, osm
from mapgen.geo import Projection
from mapgen.rules import load_rules


def evaluate(path, hide=True):
    data = json.loads(path.read_text())
    survey = [e for e in data["elements"] if e["tags"].get("man_made") == "fuel_pump"]
    if hide:
        data["elements"] = [e for e in data["elements"] if e not in survey]
    origin = next(e["geometry"][0] for e in data["elements"] if e["tags"].get("building") == "roof")
    proj = Projection(origin["lat"], origin["lon"])
    reference = [Point(*proj.to_local(e["lat"], e["lon"])) for e in survey]
    area = box(-100000, -100000, 100000, 100000)
    features = osm.parse_osm(data, proj)
    records = []
    for f in features:
        if f.kind == "building":
            h, low = layers.building_heights(f.tags, f.osm_id, f.geom.area)
            records.append({"feat": f, "poly": f.geom, "height": h, "min_height": low})
    forecourts.associate(records, data, proj, area)
    fuel_site.prepare(records, features, data, proj, area, load_rules())
    sites = [r for r in records if "fuel_site" in r]
    positions = [Point(*xy) for rec in sites for xy, _ in rec["fuel_site"].pumps]
    covered = [pt for pt in reference if any(rec["poly"].contains(pt) for rec in sites)]
    distances = [min((pt.distance(q) for q in positions), default=np.inf) for pt in covered]
    return {
        "survey": len(reference),
        "covered": len(covered),
        "stations": len(sites),
        "predicted": len(positions),
        "within_2m": sum(d <= 2 for d in distances),
        "exact": sum(d < 1e-6 for d in distances),
        "confidence": [fuel_evidence.report(r)["layout_confidence"] for r in sites],
    }


if __name__ == "__main__":
    for path in sorted(Path(__file__).with_name("holdout").glob("*.json")):
        print(path.stem, "masked", evaluate(path), "mapped", evaluate(path, False))
