"""Independent masked evaluation. All pump positions are withheld before geometry generation."""

import json
from pathlib import Path

from shapely.geometry import Point, box

from mapgen import forecourts, fuel_evidence, fuel_site, layers, osm
from mapgen.geo import Projection
from mapgen.rules import load_rules


def matches(reference, predicted, tolerance):
    """Maximum-cardinality bipartite matching within a fixed distance gate."""
    edges = [[i for i, p in enumerate(predicted) if point.distance(p) <= tolerance] for point in reference]
    owner = {}

    def assign(j, seen):
        for i in edges[j]:
            if i in seen:
                continue
            seen.add(i)
            if i not in owner or assign(owner[i], seen):
                owner[i] = j
                return True
        return False

    return sum(assign(j, set()) for j in range(len(reference)))


def evaluate(path, hide=True, mode="evidence"):
    data = json.loads(path.read_text(encoding="utf8"))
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
    fuel_site.prepare(records, features, data, proj, area, load_rules(), mode=mode)
    sites = [r for r in records if "fuel_site" in r]
    positions = [Point(*xy) for rec in sites for xy, _ in rec["fuel_site"].pumps]
    standalone = fuel_site.detached(records, data, proj, area)
    covered = [pt for pt in reference if any(rec["poly"].contains(pt) for rec in sites)]
    isolated = [Point(xy) for _, xy, _ in standalone]
    all_positions = positions + isolated
    true = matches(reference, all_positions, 2)
    exact = matches(reference, all_positions, 1e-6)
    return {
        "standalone_exact": exact - matches(reference, positions, 1e-6),
        "survey": len(reference),
        "covered": len(covered),
        "stations": len(sites),
        "predicted": len(all_positions),
        "within_2m": true,
        "unmatched_predictions": len(all_positions) - true,
        "unmatched_references": len(reference) - true,
        "exact": matches(reference, positions, 1e-6),
        "confidence": [fuel_evidence.report(r)["layout_confidence"] for r in sites],
    }


if __name__ == "__main__":
    for path in sorted(Path(__file__).with_name("holdout").glob("*.json")):
        for mode in ("evidence", "illustrative"):
            print(path.stem, mode, "masked", evaluate(path, mode=mode), "mapped", evaluate(path, False, mode))
