"""Test the exported street triangles against the visible GLB terrain, in metres."""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import shapely


def read(path):
    with path.open("rb") as f:
        f.seek(12)
        size, _ = struct.unpack("<II", f.read(8))
        doc = json.loads(f.read(size))
        f.seek(8, 1)
        raw = f.read()

    def values(index, width):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        dtype = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[acc["componentType"]]
        offset = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        assert "byteStride" not in view
        return np.frombuffer(raw, dtype, acc["count"] * width, offset=offset)

    for mesh in doc["meshes"]:
        name = mesh["name"].removesuffix("-col")
        if name.startswith("Terrain_") or name in ("Roads", "RoadsSetts", "RoadsSlabs", "Markings"):
            for prim in mesh["primitives"]:
                p = values(prim["attributes"]["POSITION"], 3).reshape(-1, 3)
                yield name, p[values(prim["indices"], 1).reshape(-1, 3)].astype(float)


def check(path):
    parts = list(read(path))
    ground = np.concatenate([t for name, t in parts if name.startswith("Terrain_")])
    index = shapely.STRtree(shapely.polygons(ground[:, :, [0, 2]]))
    for name, tris in parts:
        if name.startswith("Terrain_"):
            continue
        pts = tris.mean(axis=1)
        i, j = index.query(shapely.points(pts[:, 0], pts[:, 2]), predicate="intersects")
        a, b, c = ground[j].transpose(1, 0, 2)
        normal = np.cross(b - a, c - a)
        use = np.abs(normal[:, 1]) > 1e-8
        dz = ((pts[i] - a) * normal).sum(axis=1)[use] / normal[use, 1]
        print(path.stem, name, len(tris), "outside", len(tris) - len(np.unique(i[use])),
              "below", len(np.unique(i[use][dz < -.001])), "min", round(dz.min(), 4))


if __name__ == "__main__":
    before, after = map(Path, sys.argv[1:])
    for model in sorted(after.glob("*.glb")):
        graph = model.stem + "_grafo.json"
        assert (before / graph).read_bytes() == (after / graph).read_bytes(), graph
        check(model)
