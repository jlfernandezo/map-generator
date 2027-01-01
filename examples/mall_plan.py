"""Plano del recorte aislado. PYTHONPATH=. python examples/mall_plan.py /tmp/despues"""
import json
from pathlib import Path
import sys

from shapely.geometry import LineString, Point
from shapely.geometry.polygon import orient

from mapgen.geo import Projection
from mapgen.osm import parse_osm


def diagram(folder, name):
    meta = json.loads((folder / (name + ".json")).read_text())
    projection = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    ids = meta["stats"]["iconic_buildings"][0]["entrance_nodes"]
    data = json.loads(next((folder / name).glob("*/*")).read_text())
    footprint = next(f.geom for f in parse_osm(data, projection) if f.kind == "building")
    ring = orient(footprint.simplify(.15), 1).exterior
    # Base 4f2475f. Sin calles en los recortes, el candidato era la mitad del paño más largo.
    segments = [LineString([a, b]) for a, b in zip(ring.coords[:-1], ring.coords[1:])]
    old = max(segments, key=lambda segment: segment.length).interpolate(.5, normalized=True)
    left, bottom, right, top = footprint.bounds
    scale = min(270 / (right - left), 195 / (top - bottom))

    def screen(x, y):
        return 160 + (x - (left + right) / 2) * scale, 115 - (y - (top + bottom) / 2) * scale

    contour = " ".join("%.1f,%.1f" % screen(x, y) for x, y in footprint.exterior.coords)
    x, y = screen(old.x, old.y)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="320" height="230">',
           '<rect width="320" height="230" fill="#f4f7fa"/>',
           f'<polygon points="{contour}" fill="#d9e5ed" stroke="#344a5c"/>',
           f'<rect x="{x-5:.1f}" y="{y-5:.1f}" width="10" height="10" fill="#d34821"/>']
    for node in data["elements"]:
        if node["type"] == "node" and node["id"] in ids:
            point = Point(projection.to_local(node["lat"], node["lon"]))
            x, y = screen(point.x, point.y)
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.6" fill="#00796b" stroke="white"/>')
            print(name, node["id"], round(point.distance(old), 2), round(point.distance(ring), 2))
    svg.append("</svg>")
    (folder / (name + ".svg")).write_text("\n".join(svg) + "\n")


if __name__ == "__main__":
    for site in ("marina", "costanera", "america"):
        diagram(Path(sys.argv[1]), site)
