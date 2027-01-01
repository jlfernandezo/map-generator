"""Inspect exported GLB faces without relying on the generator's internal meshes."""

import json
from pathlib import Path
import struct

import numpy as np
import shapely

from mapgen.gltf import load_glb


def audit(path, road_box=None):
    with path.open("rb") as f:
        f.seek(12)
        n = struct.unpack("<I", f.read(4))[0]
        f.read(4)
        header = json.loads(f.read(n))
    stats = json.loads(path.with_suffix(".json").read_text())["stats"]
    report = dict(
        scene=path.stem,
        triangles=stats["triangles"],
        materials=len(header["materials"]),
        primitives=sum(len(mesh["primitives"]) for mesh in header["meshes"]),
        bytes=path.stat().st_size,
    )
    for mesh, mat in load_glb(str(path)):
        if mat.name not in ("Iconic", "IconicMetal", "Roads") and not mat.name.startswith("Survey_"):
            continue
        p, n, uv, _, idx = mesh.arrays()
        if mat.name == "Roads":
            if road_box is not None:
                x0, y0, x1, y1 = road_box
                x, y, z = p.T
                values = z[(x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)]
                if len(values):
                    report["road_z_local_m"] = [float(values.min()), float(values.max())]
            continue
        t = idx.reshape(-1, 3)
        assert t.max() < len(p) and np.isfinite(p).all() and np.isfinite(uv).all() and np.isfinite(n).all()
        a, b, c = p[t].astype(float).transpose(1, 0, 2)
        cross = np.cross(b - a, c - a)
        values = dict(
            triangles=len(t),
            collapsed=int((np.linalg.norm(cross, axis=1) < 1e-8).sum()),
            opposed_normals=int(((cross * n[t[:, 0]]).sum(axis=1) < -1e-8).sum()),
            max_z_local_m=float(p[:, 2].max()),
        )
        top = (np.ptp(p[t, 2], axis=1) < 1e-5) & (np.abs(a[:, 2] - p[:, 2].max()) < 1e-4)
        if top.any():
            polys = shapely.polygons(p[t[top], :2])
            area = shapely.union_all(polys).area
            values.update(
                top_union_m2=area,
                top_overlap_m2=float(shapely.area(polys).sum() - area),
                top_down_faces=int((cross[top, 2] < 0).sum()),
            )
        report[mat.name] = values
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glbs", nargs="+", type=Path)
    parser.add_argument("--road-box", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"))
    args = parser.parse_args()
    print(json.dumps([audit(p, args.road_box) for p in args.glbs], indent=2))
