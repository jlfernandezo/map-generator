"""Conservative 3D bounds check of graffiti triangles in the baked (non-instanced) review GLBs."""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from mapgen.gltf import load_glb
from mapgen.grime import ATLAS, CELLS


def audit(path):
    marks = []
    obstacles = []
    for mesh, material in load_glb(str(path)):
        name = material.name
        if name == "Grime":
            pos, normals, uv, _, idx = mesh.arrays()
            triangles = idx.reshape(-1, 3)
            paint = triangles[uv[triangles[:, 0], 1] < CELLS["streak"][0][1] / ATLAS]
            points = pos[paint]
            n = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
            assert (np.sum(n * normals[paint[:, 0]], axis=1) > 0).all()
            assert (abs(normals[paint, 2]) < .001).all()
            marks.extend(points)
        elif name.startswith(("Roads", "RailSteel", "GarageDoors", "Shopfront")) or "Sign" in name:
            pos, _, _, _, idx = mesh.arrays()
            obstacles.append((name, pos[idx.reshape(-1, 3)]))
    assert len(marks) == json.loads(path.with_suffix(".json").read_text())["stats"]["grime"]["graffiti"] * 2
    hits = Counter()
    for name, triangles in obstacles:
        low, high = triangles.min(axis=1), triangles.max(axis=1)
        for tri in marks:
            if np.any(np.all((low <= tri.max(axis=0)) & (high >= tri.min(axis=0)), axis=1)):
                hits[name] += 1
    print(path, len(marks), "paint triangles, bounds candidates", dict(hits))


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        audit(Path(arg))
