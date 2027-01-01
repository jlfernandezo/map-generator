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
from mapgen import maritime
from mapgen.osm import fetch_shelter, fetch_osm, parse_osm, sea_polygons


def footprint(path, yard=False):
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
        if not node.get("name", "").startswith("PortEquipment" if yard else "Piers"):
            continue
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            if yard:
                mat = gltf["materials"][prim["material"]]
                if mat["name"] != "Container":
                    continue
                assert "normalTexture" in mat and "metallicRoughnessTexture" in mat["pbrMetallicRoughness"]
            pts = read(prim["attributes"]["POSITION"])
            triangles = read(prim["indices"])
            print(node["name"], "triangles", len(triangles), "local Y", [pts[:, 1].min(), pts[:, 1].max()])
            faces.extend(Polygon(t[:, [0, 2]] * [1, -1]) for t in pts[triangles] if np.ptp(t[:, 1]) < 1e-6)
    return unary_union(faces)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("cache", type=Path, help="Caché de la generación nueva")
    parser.add_argument("--yard", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.glb.with_suffix(".json").read_text(encoding="utf8"))
    origin = data["origin"]
    proj = Projection(origin["lat"], origin["lon"])
    r = data["size_m"] / 2
    bbox = (*proj.to_geo(-r, -r), *proj.to_geo(r, r))
    cache = Fetcher(args.cache, offline=True)
    source = fetch_shelter(cache, bbox, proj)
    if args.yard:
        layer = footprint(args.glb, yard=True)
        report = data["stats"].get("container_yard", {})
        assert abs(layer.area - report.get("occupied_m2", 0)) < .1
        fs = parse_osm(fetch_osm(cache, *bbox), proj)
        site = unary_union(maritime.terminals(fs + source)[0])
        rail = unary_union([f.geom for f in fs if f.kind == "rail"])
        sea = unary_union(sea_polygons(fs, box(-r, -r, r, r)))
        print("occupied m²", layer.area, "outside m²", layer.difference(site).area,
              "rail m", layer.distance(rail), "sea m", layer.distance(sea))
        assert layer.difference(site).area < .01 and layer.disjoint(rail) and layer.disjoint(sea)
        return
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
