"""Intersección de las caras superiores del GLB de mapgen con huellas OSM del mismo recorte."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import fetch_shelter


def footprint(path):
    with path.open("rb") as file:
        file.seek(12)
        size, kind = struct.unpack("<I4s", file.read(8))
        assert kind == b"JSON"
        gltf = json.loads(file.read(size))
        file.read(8)
        raw = file.read()

    def read(index):
        accessor = gltf["accessors"][index]
        view = gltf["bufferViews"][accessor["bufferView"]]
        dtype = {5126: "<f4", 5123: "<u2", 5125: "<u4"}[accessor["componentType"]]
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        count = accessor["count"] * (3 if accessor["type"] == "VEC3" else 1)
        return np.frombuffer(raw, dtype=dtype, offset=offset, count=count).reshape(-1, 3)

    faces = []
    for node in gltf["nodes"]:
        if not node.get("name", "").startswith("Piers"):
            continue
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            pts = read(prim["attributes"]["POSITION"])
            triangles = read(prim["indices"])
            print(node["name"], "triangles", len(triangles), "local Y", np.unique(pts[:, 1]))
            faces.extend(Polygon(t[:, [0, 2]] * [1, -1]) for t in pts[triangles] if np.ptp(t[:, 1]) < 1e-6)
    return unary_union(faces)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("cache", type=Path, help="Caché de la generación nueva")
    args = parser.parse_args()
    data = json.loads(args.glb.with_suffix(".json").read_text(encoding="utf8"))
    origin = data["origin"]
    proj = Projection(origin["lat"], origin["lon"])
    r = data["size_m"] / 2
    bbox = (*proj.to_geo(-r, -r), *proj.to_geo(r, r))
    source = fetch_shelter(Fetcher(args.cache, offline=True), bbox, proj)
    if not source:
        parser.error("Faltan datos náuticos para este recorte")
    mesh = footprint(args.glb)
    for feature in source:
        if feature.tags.get("man_made") in ("pier", "breakwater"):
            poly = feature.geom.intersection(box(-r, -r, r, r))
            if poly.area:
                print(feature.osm_id, "OSM m²", poly.area, "covered m²", mesh.intersection(poly).area)


if __name__ == "__main__":
    main()
