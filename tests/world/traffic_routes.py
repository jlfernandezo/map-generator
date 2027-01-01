"""Overlay two simulated vehicle traces on the source OSM ways. Output SVG to stdout."""
import csv
import json
import math
import sys
from xml.etree import ElementTree

from mapgen.geo import Projection
from traffic_extract import elements


def points(path):
    return " ".join(f"{x:.2f},{z:.2f}" for x, z in path)


def trace(path, vehicle):
    previous = None
    with open(path) as f:
        for row in csv.reader(f):
            if row[1] != vehicle:
                continue
            p = float(row[3]), float(row[5])
            if previous:
                if math.dist(previous, p) > 3:
                    break  # stop at recycling
                if math.dist(previous, p) < .7:
                    continue
            yield p
            previous = p


def draw(xml, metadata, before, after, vehicle):
    with open(metadata) as f:
        origin = json.load(f)["origin"]
    projection = Projection(origin["lat"], origin["lon"])
    print('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-120 -120 240 240" width="600" height="600">')
    print('<rect x="-120" y="-120" width="240" height="240" fill="#f1f4ee"/>')
    for way in elements(ElementTree.parse(xml).getroot(), ""):
        tags = way["tags"]
        if way["type"] != "way" or not ("building" in tags or "highway" in tags):
            continue
        xy = [projection.to_local(**p) for p in way["geometry"]]
        if not any(abs(x) <= 140 and abs(y) <= 140 for x, y in xy):
            continue
        coords = points((x, -y) for x, y in xy)
        if "building" in tags:
            print(f'<polygon points="{coords}" fill="#cad0d6" stroke="#889397" stroke-width=".35"/>')
        else:
            width = 1.4 if tags["highway"] in ("primary", "secondary", "trunk") else .6
            print(f'<polyline points="{coords}" fill="none" stroke="#858a81" stroke-width="{width}"/>')
    for path, color, dash in [(before, "#aa4116", "3 1"), (after, "#005e9f", "none")]:
        route = list(trace(path, vehicle))
        print(f'<polyline points="{points(route)}" fill="none" stroke="{color}" stroke-width="1.8" stroke-dasharray="{dash}"/>')
        for x, z in route[::10]:
            print(f'<circle cx="{x}" cy="{z}" r="1.45" fill="{color}"/>')
    print('<rect x="-120" y="108" width="240" height="12" fill="white"/>')
    print('<text x="-116" y="116" font-family="sans-serif" font-size="5">© OpenStreetMap contributors · ODbL    |    N ↑    |    240 m</text></svg>')


if __name__ == "__main__":
    draw(*sys.argv[1:])
