"""Check isolated, flat-roof exports against their original OSM footprints."""
import json
import struct
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from mapgen import osm
from mapgen.geo import Projection


def inspect(path):
    meta = json.loads(path.with_suffix(".json").read_text())
    projection = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    fixture = Path(__file__).with_name(path.parent.name + ".osm.json")
    reference = osm.parse_osm(json.loads(fixture.read_text()), projection)[0].geom
    blob = path.read_bytes()
    size = struct.unpack_from("<I", blob, 12)[0]
    doc = json.loads(blob[20:20 + size])

    def read(index):
        accessor = doc["accessors"][index]
        view = doc["bufferViews"][accessor["bufferView"]]
        dtype = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[accessor["componentType"]]
        offset = 28 + size + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        width = {"SCALAR": 1, "VEC3": 3}[accessor["type"]]
        return np.frombuffer(blob, dtype, accessor["count"] * width, offset)

    materials, patches = set(), []
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            material = primitive["material"]
            materials.add(material)
            if not doc["materials"][material]["name"].startswith("Roof_"):
                continue
            vertices = read(primitive["attributes"]["POSITION"]).reshape(-1, 3)
            plan = vertices[:, (0, 2)] * [1, -1]
            for triangle in read(primitive["indices"]).reshape(-1, 3):
                patch = Polygon(plan[triangle])
                if patch.area > 0:
                    patches.append(patch)
    roof = unary_union(patches)
    iou = reference.intersection(roof).area / reference.union(roof).area
    print(path, f"roof IoU {iou:.6f}", "materials used/total", len(materials), len(doc["materials"]))
    assert iou > .99
    return roof


for city in ("berlin", "london", "santiago"):
    old, new = (inspect(Path(root) / city / "model.glb") for root in sys.argv[1:])
    assert old.symmetric_difference(new).area < .01
