"""Comparar estimaciones con imágenes de una secuencia reservada en casas_validacion."""
import json
from pathlib import Path
import sys

import numpy as np
import shapely

from mapgen.casas_barrio import Front
from mapgen.casas_views import collect
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import parse_osm
from mapgen.photos import search_panoramax, thin


def panel_colour(path, front, floor):
    """Leer el tinte realmente exportado (GLB compacto de Map Generator, sin teselas)."""
    with path.open("rb") as source:
        source.seek(12)
        length = int.from_bytes(source.read(4), "little")
        source.read(4)
        doc = json.loads(source.read(length))
        source.read(8)
        binary = source.read()
    for node in doc["nodes"]:
        if not node.get("name", "").startswith("HouseFront_"):
            continue
        attrs = doc["meshes"][node["mesh"]]["primitives"][0]["attributes"]

        def field(key, dtype, width):
            accessor = doc["accessors"][attrs[key]]
            view = doc["bufferViews"][accessor["bufferView"]]
            return np.frombuffer(binary, dtype, accessor["count"] * width, view["byteOffset"]).reshape(-1, width)

        pos = field("POSITION", "<f4", 3)
        delta = pos[:, [0, 2]] * [1, -1] - front.centre
        bottom = (abs(pos[:, 1] - floor + .42) < .015) & (abs(delta @ front.out - .049) < .013)
        bottom &= abs(delta @ front.axis) <= front.width / 2 + .02
        if bottom.any():
            linear = field("COLOR_0", "u1", 4)[bottom, :3]
            return np.round(255 * (np.median(linear, axis=0) / 255) ** (1/2.2))
    raise ValueError("No se encontró el panel")


def reserved(root, scene_path, lat, lon, radius):
    proj = Projection(lat, lon)
    fetch = Fetcher(root / "test", offline=True)
    cameras = thin(search_panoramax(fetch, proj, *proj.to_geo(-radius, -radius), *proj.to_geo(radius, radius)), cell=4)
    scene = json.loads(scene_path.read_text())
    assert not set(c.id for c in cameras).intersection(p["id"] for p in scene["photos"])
    features = parse_osm(json.loads((root / "ways.json").read_text()), proj)
    tree = shapely.STRtree([f.geom for f in features if f.kind == "building"])
    fronts = []
    for h in scene["houses"]:
        x, y = h["axis_xy"]
        front = Front(np.array(h["front_xy"]), np.array([x, y]), np.array([y, -x]), h["front_m"], 0)
        fronts.append((front, h["wall_m"]))
    return scene, fronts, cameras, collect(fronts, tree, cameras, fetch)


def compare(root, scene_path, lat, lon, radius):
    scene, fronts, _, held = reserved(root, scene_path, lat, lon, radius)
    for i, h in enumerate(scene["houses"]):
        match = h["facade_match"]
        print(h["osm_id"], match["status"], len(held[i]))
        if not held[i]:
            continue
        rgb = np.stack([v.get("raw", v["rgb"]) for v in held[i]])
        print("Median sRGB", np.median(rgb, axis=0))
        front = fronts[i][0]
        for version in ("before", scene_path.parent.name):
            path = root / version / scene_path.with_suffix(".glb").name
            if path.exists():
                colour = panel_colour(path, front, h["floor_z"])
                print(version, "panel sRGB", colour, "MAE", np.mean(abs(rgb-colour)))
        best = min(held[i], key=lambda v: abs((v["xy"]-front.centre) @ front.axis))
        ray = front.centre - best["xy"]
        print("Camera", best["id"], best["xy"], "bearing", np.degrees(np.arctan2(*ray)) % 360)


if __name__ == "__main__":
    compare(Path(sys.argv[1]), Path(sys.argv[2]), *map(float, sys.argv[3:]))
