"""Superficie de triángulos en la prueba de Santiago, con copias horneadas y sin GLB externos."""

from pathlib import Path
import sys

import numpy as np

from mapgen.gltf import load_glb


# Comparar las mismas familias aunque cambien de material. Las partes mixtas sin
# semántica se cuentan como pendientes para obtener una cota inferior conservadora.
MIXED = {"Props", "BuildingTrim", "CityDetails"}
DETAIL = {"MineralDetail", "Awnings", "BenchWoodSteel"}
TEXTURED = {"GarageDoors", "Bark", "Concrete", "Roads", "RoadsSetts", "Sidewalks"}


def audit(path):
    counts = {}
    for mesh, mat in load_glb(str(path)):
        if not mat.opaque:
            continue
        name = mat.name
        if name not in MIXED | DETAIL | TEXTURED and not name.startswith(("Facade_", "Roof_", "Ground_")):
            continue
        pos, _, uv, _, idx = mesh.arrays()
        a, b, c = pos[idx].reshape(-1, 3, 3).astype(np.float64).transpose(1, 0, 2)
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        u, v, w = uv[idx].reshape(-1, 3, 2).astype(np.float64).transpose(1, 0, 2)
        valid = np.abs(np.linalg.det(np.stack((v - u, w - u), axis=-1))) > 1e-10
        mapped = area[valid].sum() if mat.normal_image and mat.mr_image and mat.ao_image else 0
        counts.setdefault(name, np.zeros(2))[:] += (mapped, area.sum())
    return counts


if __name__ == "__main__":
    for file in sys.argv[1:]:
        values = audit(Path(file))
        print(file)
        for label, group in (("conjunto", values), ("mixtos", MIXED), ("acabados", DETAIL)):
            covered, total = sum((values[k] for k in group if k in values), np.zeros(2))
            if total:
                print(f"{label}   {covered:.2f} / {total:.2f} m²   {100 * covered / total:.3f}%")
