"""Reproducir recortes aislados con la CLI. Ejecutar con PYTHONPATH del checkout a evaluar."""
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen
import xml.etree.ElementTree as ET

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY

# Solo el contorno principal y sus nodos. No redistribuye fotos ni descarga logos.
CASES = {
    "marina": ("CL", "way", 27633392),
    "costanera": ("CL", "way", 159707319),
    "america": ("US", "relation", 2240382),
}


def tags(el):
    return {item.get("k"): item.get("v") for item in el.findall("tag")}


def generate(name, directory, xml):
    country, kind, ident = CASES[name]
    root = ET.parse(xml)
    feature = root.find(f'{kind}[@id="{ident}"]')
    nodes = {el.get("id"): el for el in root.findall("node")}
    element = {"type": kind, "id": ident, "tags": tags(feature)}
    elements = [{"type": "area", "tags": {"ISO3166-1": country}}, element]
    coords = {}

    def geometry(way):
        points = []
        for nd in way.findall("nd"):
            key = nd.get("ref")
            node = nodes[key]
            coords[key] = {k: float(node.get(k)) for k in ("lat", "lon")}
            points.append(coords[key])
        return points

    if kind == "way":
        element["geometry"] = geometry(feature)
    else:
        element["members"] = [
            dict(type="way", ref=int(m.get("ref")), role=m.get("role"),
                 geometry=geometry(root.find(f'way[@id="{m.get("ref")}"]')))
            for m in feature.findall('member[@type="way"]')
        ]
    for key, point in coords.items():
        if "entrance" in tags(nodes[key]):
            elements.append(dict(type="node", id=int(key), tags=tags(nodes[key]), **point))

    def middle(k):
        values = [p[k] for p in coords.values()]
        return (min(values) + max(values)) / 2

    lat, lon = middle("lat"), middle("lon")
    projection = Projection(lat, lon)
    radius = 310
    s, w = projection.to_geo(-radius, -radius)
    n, e = projection.to_geo(radius, radius)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    cache = directory / name
    Fetcher(cache)._write_cache("overpass:" + query, json.dumps({"elements": elements}).encode())
    subprocess.run([sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", str(radius),
                    "--cache-dir", str(cache), "--offline", "--flat", "--no-photos", "--no-ml-buildings",
                    "--no-download-textures", "--texture-size", "256", "--no-clouds", "--no-haze",
                    "-o", str(directory / (name + ".glb")), "--quiet"], check=True)


if __name__ == "__main__":
    directory, sources = map(Path, sys.argv[1:])
    sources.mkdir(parents=True, exist_ok=True)
    for name, (_, kind, ident) in CASES.items():
        xml = sources / (name + ".xml")
        if not xml.exists():
            with urlopen(f"https://api.openstreetmap.org/api/0.6/{kind}/{ident}/full", timeout=60) as response:
                xml.write_bytes(response.read())
        generate(name, directory, xml)
