"""Check all world-space faces read back from Godot against the Melbourne tram network."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import numpy as np
import shapely
from mapgen.geo import Projection


def axes(xml):
    root = ET.parse(xml)
    proj = Projection(-37.812, 144.974)
    pts = {n.get("id"): proj.to_local(float(n.get("lat")), float(n.get("lon"))) for n in root.findall("node")}
    area = shapely.box(-165, -165, 165, 165)
    lines = []
    for way in root.findall("way"):
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        if tags.get("railway") != "tram" or tags.get("tunnel") == "yes":
            continue
        line = shapely.LineString([pts[n.get("ref")] for n in way.findall("nd")])
        inside = line.intersection(area)
        if inside.length:
            lines.append(inside)
    assert lines
    return lines


if __name__ == "__main__":
    lines = axes(sys.argv[1])
    print("tram ways", len(lines), "length", round(sum(line.length for line in lines), 2))
    index = shapely.STRtree(lines)
    for path in sys.argv[2:]:
        faces = np.fromfile(Path(path), dtype="<f4").reshape(-1, 3, 3)
        assert len(faces) and np.isfinite(faces).all()
        # For degenerate projections (vertical faces) take the convex hull, including edges.
        geometry = shapely.convex_hull(shapely.multipoints(faces[:, :, [0, 2]] * [1, -1]))
        gaps = shapely.distance(geometry, index.geometries[index.nearest(geometry)])
        print(path, "faces", len(faces), "min_m", round(float(gaps.min()), 4), "violations", sum(gaps < 3.5))
        assert gaps.min() >= 3.5
