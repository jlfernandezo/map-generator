"""Muestrario de siluetas, sin pretender que sean posiciones observadas."""

import sys
from pathlib import Path

from mapgen import boats, vessels
from mapgen.gltf import Material, MeshBuilder, Node, write_glb

out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
for kind, (length, _, _) in vessels.SPECS.items():
    parts = boats.boat(kind, 0, True)
    floor = MeshBuilder()
    r = length * 4
    floor.add(
        [[-r, -r, 0], [r, -r, 0], [r, r, 0], [-r, r, 0]], [0, 0, 1], [0, 1, 2, 0, 2, 3], colors=[0.016, 0.075, 0.103]
    )
    nodes = [Node("Water", [(floor, 1)]), Node("Sample", [(m, 0) for m in parts.values()])]
    write_glb(str(out / f"fleet_{kind}.glb"), nodes, [Material("Hull", **vessels.enamel()), Material("Water")])
