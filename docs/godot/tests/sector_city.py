"""Run the corridor CLI against a local OSM map.json extract (© OpenStreetMap contributors, ODbL)."""
import json
import struct
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
from shapely.geometry import LineString
from shapely.ops import substring

from mapgen import cli, osm
from mapgen.geo import Projection

ROUTES = {"valparaiso": ("metro_valparaiso", 100), "santiago": ("metro_l5", 3500)}


def features(source):
    elements = json.loads(source.read_bytes())["elements"]
    points = {n["id"]: {"lat": n["lat"], "lon": n["lon"]} for n in elements if n["type"] == "node"}
    ways = {}
    for way in elements:
        if way["type"] == "way":
            ways[way["id"]] = way["geometry"] = [points[i] for i in way["nodes"]]
    for relation in elements:
        for member in relation.get("members", []):
            if member["type"] == "way" and member["ref"] in ways:
                member["geometry"] = ways[member["ref"]]
    elements.append({"type": "area", "tags": {"ISO3166-1": "CL"}})
    return {"elements": elements}


def build(city, source, folder):
    name, start = ROUTES[city]
    route = Path(__file__).parents[2] / "ejemplos" / (name + ".geojson")
    lon, lat = np.array(json.loads(route.read_bytes())["geometry"]["coordinates"]).T
    proj = Projection(lat[0], lon[0])
    line = LineString(np.column_stack(proj.to_local(lat, lon)))
    segment = substring(line, start, start + 360)
    lat, lon = proj.to_geo(*np.array(segment.coords).T)
    if not source.exists():
        print(f"https://api.openstreetmap.org/api/0.6/map.json?bbox={lon.min()-.0015:.6f},{lat.min()-.0013:.6f},"
              f"{lon.max()+.0015:.6f},{lat.max()+.0013:.6f}")
        return
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "track.geojson"
    path.write_text(json.dumps({"type": "LineString", "coordinates": np.column_stack([lon, lat]).tolist()}))
    with patch.object(osm, "_query", return_value=features(source)):
        status = cli.main(["corridor", "--path", str(path), "--output", str(folder),
                           "--cache-dir", str(folder / "cache"), "--instancing", "--flat", "--offline",
                           "--no-download-textures", "--no-photos", "--no-ml-buildings", "--resolution", "1",
                           "--texture-size", "128", "--backdrop", "0", "--far-buildings", "0",
                           "--chunk-along", "1000", "--corridor-width", "100"])
    if status:
        raise SystemExit(status)
    piece = json.loads((folder / "corredor.json").read_bytes())["pieces"][0]
    x, _, z = piece["offset"]
    local = LineString(np.column_stack(Projection(lat[0], lon[0]).to_local(lat, lon)))
    camera = [list(local.interpolate(i / 100, normalized=True).coords[0]) for i in range(101)]
    (folder / "camera.json").write_text(json.dumps((np.array(camera) - [x, -z]).tolist()))


def contents(folder, filename):
    """Resolve mesh indices and ignore only the shared resource names."""
    data = (folder / filename).read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    meshes = doc.pop("meshes")
    for node in doc["nodes"]:
        if "mesh" in node:
            mesh = meshes[node["mesh"]]
            node["mesh"] = {k: v for k, v in mesh.items() if k != "name"}
    return doc, data[20 + size:]


def compare(before, after):
    for filename in ("parte_000.glb", "parte_000_lod.glb"):
        if contents(before, filename) != contents(after, filename):
            raise SystemExit(f"Geometry, materials or node data changed in {filename}")
    for folder in (before, after):
        if not (folder / "textures").is_dir():
            raise SystemExit(f"Missing textures in {folder}")
    for item in [before / "camera.json", *(before / "textures").iterdir()]:
        if item.is_file() and item.read_bytes() != (after / item.relative_to(before)).read_bytes():
            raise SystemExit(f"Different content for {item}")
    print("Matched GLB geometry, materials, transforms, textures, camera and far LOD")


if __name__ == "__main__":
    if sys.argv[1] == "--compare":
        compare(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        build(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
