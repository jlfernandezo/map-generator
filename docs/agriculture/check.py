"""Verify the exported GLB against the parcel reports and the cached OSM geometries."""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely as sh

from mapgen.agriculture import classify, greenhouse, read
from mapgen.geo import Projection
from mapgen.gltf import load_glb
from mapgen.osm import parse_osm


def audit(base):
    src = base[:2]
    d = json.loads(Path(base + ".json").read_text())
    projection = Projection(d["origin"]["lat"], d["origin"]["lon"])
    r = d["size_m"] / 2
    bbox = sh.box(-r, -r, r, r)
    data = next(p.read_bytes() for p in Path(src + "-cache").glob("*/*") if p.read_bytes().startswith(b"{"))
    fs = parse_osm(json.loads(data), projection)
    if d["options"].get("agriculture"):
        fs += read(src + ".json", projection, bbox)
    sources = defaultdict(list)
    for f in fs:
        kind = "greenhouse" if greenhouse(f) else classify(f.tags)
        if kind:
            sources[kind].append(f.geom)
    rows = d["stats"]["agriculture"]
    result = {}
    by_class = defaultdict(list)
    for mesh, mat in load_glb(base + ".glb"):
        if not mat.name.startswith(("Parcel_", "Cover_")):
            continue
        kind = "greenhouse" if mat.name.startswith("Cover_") else mat.name.removeprefix("Parcel_")
        pos, _, _, _, idx = mesh.arrays()
        triangles = sh.polygons(pos[idx.reshape(-1, 3), :2].astype(np.float64))
        if kind == "soil":
            kind = "farmland"
        by_class[kind].append(sh.union_all(triangles[sh.area(triangles) > 1e-8]))
    for kind, parts in by_class.items():
        g = sh.union_all(parts)
        src_geom = sh.union_all(sources[kind]).intersection(bbox)
        expected = sum(r["area_m2"] for r in rows if r["kind"] == kind)
        assert abs(g.area - expected) < 0.1, (kind, g.area, expected)
        outside = g.difference(src_geom).area
        assert outside < 0.1, (kind, outside)
        result[kind] = {
            "glb_m2": round(g.area, 3),
            "source_m2": round(src_geom.area, 3),
            "outside_m2": round(outside, 5),
            "centroid_en_m": np.round(g.centroid.coords[0], 2).tolist(),
        }
    assert set(result) == {r["kind"] for r in rows}
    return {"origin": d["origin"], "classes": result, "parcels": rows}


print(json.dumps({base: audit(base) for base in sys.argv[1:]}, indent=2, ensure_ascii=False))
