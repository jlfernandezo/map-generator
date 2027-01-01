"""Intersección de las caras superiores del GLB de mapgen con huellas OSM del mismo recorte."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen import dockside, maritime, yard_photo
from mapgen.osm import fetch_shelter, fetch_osm, parse_osm, sea_polygons


def footprint(path, yard=False, access=None):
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
    prefix = access or ("PortEquipment" if yard else "Piers")
    for node in gltf["nodes"]:
        if not node.get("name", "").startswith(prefix):
            continue
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            if yard:
                mat = gltf["materials"][prim["material"]]
                if mat["name"] not in {"Container", "YardContainer"}:
                    continue
                assert "normalTexture" in mat and "metallicRoughnessTexture" in mat["pbrMetallicRoughness"]
            pts = read(prim["attributes"]["POSITION"])
            triangles = read(prim["indices"])
            print(node["name"], "triangles", len(triangles), "local Y", [pts[:, 1].min(), pts[:, 1].max()])
            if access:
                projected = shapely.polygons(pts[triangles][:, :, [0, 2]] * [1, -1])
                faces.extend(projected[shapely.area(projected) > 1e-7])
            else:
                faces.extend(Polygon(t[:, [0, 2]] * [1, -1]) for t in pts[triangles] if np.ptp(t[:, 1]) < 1e-6)
    return shapely.STRtree(faces) if access else unary_union(faces)


def contrast(manifest, proj, r, site, layer):
    """Control agregado de localización. La cromaticidad también puede incluir otros objetos."""
    image, (x0, y0, x1, y1), _ = yard_photo.load(manifest, proj, (-r, -r, r, r))
    h, w = image.shape[:2]
    # Un punto por metro. Comparar proporciones en celdas de 25 m interiores al recinto.
    side = int(2*r // 25)
    t = np.arange(side*25) + .5 - r
    x, y = np.meshgrid(t, t)
    rgb = image[((y1-y)*h/(y1-y0)).astype(int), ((x-x0)*w/(x1-x0)).astype(int)]

    def aggregate(mask):
        return mask.reshape(side, 25, side, 25).mean(axis=(1, 3))

    cells = aggregate(shapely.contains_xy(site, x, y)) == 1
    colour = aggregate(np.ptp(rgb, axis=2) >= 45)[cells]
    occupied = aggregate(shapely.contains_xy(layer, x, y))[cells]
    print("25 m cells", len(colour), "Pearson r", np.corrcoef(colour, occupied)[0, 1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("cache", type=Path, help="Caché de la generación nueva")
    parser.add_argument("--ortho", type=Path)
    parser.add_argument("--access", action="store_true", help="Cruce en planta de losas con aceras y calzadas")
    parser.add_argument("--yard", action="store_true")
    args = parser.parse_args()
    if args.access:
        deck = footprint(args.glb)
        for prefix in ("Roads", "Sidewalks"):
            index = footprint(args.glb, access=prefix)
            indices = index.query(deck, predicate="intersects")
            overlap = unary_union(index.geometries[indices]).intersection(deck)
            print(prefix, "projected overlap m²", round(overlap.area, 4))
        return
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
        if args.ortho:
            contrast(args.ortho, proj, r, site, layer)
        rail = unary_union([f.geom for f in fs if f.kind == "rail"])
        sea = unary_union([*sea_polygons(fs, box(-r, -r, r, r)),
                           *(f.geom for f in fs if f.kind == "water")])
        feet = unary_union([g for crane in data["stats"].get("port_crane_positions", [])
                            for g in dockside.crane_supports(crane["edge_xy"], crane["seaward"])])
        roads = unary_union([
            LineString([(x, -z) for x, _, z in road["points"]]).buffer(road["width"]/2)
            for road in data["roads"] if len(road["points"]) >= 2
        ])
        buildings = unary_union([f.geom for f in fs if f.kind == "building"])
        if not feet.is_empty:
            obstacles = unary_union([roads, rail.buffer(2.5), buildings, sea])
            print("STS feet outside m²", feet.difference(site).area,
                  "intersection m²", feet.intersection(obstacles).area)
            assert feet.difference(site).area < .01 and feet.disjoint(obstacles)
        for label, obstacle in [("crane feet", feet), ("roads", roads), ("buildings", buildings), ("piers", footprint(args.glb))]:
            if not obstacle.is_empty:
                print(label, "clearance m", layer.distance(obstacle), "intersection m²", layer.intersection(obstacle).area)
                assert layer.disjoint(obstacle)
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
