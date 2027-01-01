"""Escena de control de flotación con un muelle fijo y dos esloras. Requiere #45."""

import io
import sys
import numpy as np
from PIL import Image
from shapely.geometry import box

from mapgen import boats, vessels, waterscape
from mapgen.gltf import Material, MeshBuilder, Node, write_glb
from mapgen.props import box_mesh

# Rejilla de agua a nivel físico 0. El borde y = 0 es la cara del muelle.
sea = box(-120, 0, 120, 100)
mesh, surface, quay = MeshBuilder(), MeshBuilder(), MeshBuilder()
for x in np.arange(-120, 120, 2.5):
    for y in np.arange(0, 100, 2.5):
        p = np.array([[x, y, 0.12], [x + 2.5, y, 0.12], [x + 2.5, y + 2.5, 0.12], [x, y + 2.5, 0.12]])
        mesh.add(p, [0, 0, 1], [0, 1, 2, 0, 2, 3], p[:, :2] / 24)
waterscape.append_waves(surface, mesh, sea, "ultra")
box_mesh(quay, (-120, -8, -2), (120, 0, 1.3), (0.4, 0.42, 0.43))
nodes = [Node("Water", [(surface, 0)]), Node("Quay", [(quay, 1)])]
for shape, x in [("motor", -69), ("container", 22)]:
    length, beam, _, draft = boats.SHAPES[shape]
    y = beam * 0.5 + 0.85
    parts = [(m, 1) for m in boats.boat(shape, 0, True).values()]
    nodes.extend(
        vessels.float_nodes(
            "Boats_" + shape,
            parts,
            None,
            (x, y, 0.0),
            (length, beam, draft),
            [("WaterSea", dict(geom=sea, level=0.0))],
            None,
            y,
        )
    )
buf = io.BytesIO()
Image.new("RGB", (8, 8), (128, 128, 255)).save(buf, "JPEG")
write_glb(
    sys.argv[1],
    nodes,
    [Material("WaterSea", color=(0.01, 0.04, 0.1, 1.0), normal_image=buf.getvalue()), Material("Props")],
)
