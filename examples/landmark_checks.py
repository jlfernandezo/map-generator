"""GLB cross-checks for landmark_replay. Use original OSM intervals, not building metadata heights."""

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
import shapely

from mapgen import layers, osm
from mapgen.gltf import load_glb
from mapgen.geo import Projection
from landmark_districts import SITES, neighbourhood
from landmark_panoramas import WINDOWS
from audit_landmark_surfaces import audit

sys.path.insert(0, str(Path(__file__).resolve().parent / "qa"))
from audit import geometry


def check(path, cache):
    site = path.stem
    if site in WINDOWS:
        lat, lon, code = WINDOWS[site]
        SITES[site] = (lat, lon, 85, "", code)
    meta = json.loads(path.with_suffix(".json").read_text())
    proj = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    features = osm.parse_osm(dict(elements=neighbourhood(cache, site)), proj)
    shells = [
        f
        for f in features
        if f.kind == "building"
        and f.tags.get("wikidata")
        and (f.tags.get("building") in ("city_gate", "gate", "stadium") or f.tags.get("historic") == "yes")
    ]
    owner = max(shells, key=lambda f: f.geom.area)
    c, u, v, w, d = layers._rectangle_axes(owner.geom)
    report = audit(path, (-52, 8, -33, 15) if site == "mtp" else None)
    report.update(
        osm=owner.osm_id,
        pbr=geometry(path)[1],
        trees=len(meta["trees"]),
        tagged_height=osm.parse_length(owner.tags.get("height")),
        terrain=meta["terrain"],
    )
    report["tree_centres_in_footprint"] = sum(
        owner.geom.contains(shapely.Point(x, -z)) for x, _, z, *_ in meta["trees"]
    )
    state = json.loads((path.with_suffix(".qa") / "state.json").read_text())
    report.update(frames=state["frames"], hits=state["hits"], renderer=state["renderer"], device=state["device"])
    if owner.tags.get("building") == "stadium":
        report["bowl"] = next(
            (e for e in meta["stats"].get("landmark_evidence", []) if e["osm_id"] == owner.osm_id), None
        )
        return report

    # A 5 cm parallel projection. Ignore the basement, roof sculpture and free-standing furnishings.
    parts = []
    for f in features:
        if f.kind != "building_part" or not owner.geom.buffer(1).covers(f.geom):
            continue
        top = osm.parse_length(f.tags.get("height"))
        bottom = osm.parse_length(f.tags.get("min_height")) or 0
        if top and top > bottom:
            x = (np.array(f.geom.exterior.coords) - c) @ u
            parts.append((x.min(), bottom, x.max(), top))
    if not parts:
        return report
    h = max(p[-1] for p in parts)
    ref = Image.new("1", (round(40 * w), round(20 * (h + 2))))
    model = Image.new("1", ref.size)
    for a, b, r, t in parts:
        ImageDraw.Draw(ref).rectangle((20 * (a + w), 20 * b, 20 * (r + w), 20 * t), 1)
    pen = ImageDraw.Draw(model)
    peak = 0
    for mesh, mat in load_glb(str(path)):
        if not mat.name.startswith(("Facade_", "Roof_", "Iconic", "BuildingTrim", "VolumeConcrete", "Survey_")):
            continue
        pos, *_, idx = mesh.arrays()
        xy = pos[:, :2] - c
        x, y = xy @ u, xy @ v
        z = pos[:, 2]
        faces = idx.reshape(-1, 3)
        inside = (abs(x) <= w + 1) & (abs(y) <= d + 1.3) & (z <= h + 2)
        faces = faces[inside[faces].all(axis=1)]
        if not len(faces):
            continue
        peak = max(peak, float(z[faces].max()))
        for tri in (20 * np.column_stack((x + w, z)))[faces]:
            pen.polygon([tuple(p) for p in tri], 1)
    a, b = np.asarray(ref), np.asarray(model)
    report.update(
        parts=len(parts),
        mapped_top=h,
        peak_local_m=round(peak, 3),
        elevation_iou=round(float((a & b).sum() / (a | b).sum()), 4),
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("models", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([check(model, args.cache) for model in args.models], indent=2))
