"""Measure each GLB. Project the mapped ground onto the exact aerial camera for comparison."""

import ast
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import box

from mapgen import layers, osm, rules, streets
from mapgen.geo import Projection

root = Path(__file__).parent
shots = ast.literal_eval(
    next(
        n.value
        for n in ast.parse((root / "render.py").read_text()).body
        if isinstance(n, ast.Assign) and n.targets[0].id == "shots"
    )
)
sources = json.loads((root.parent / "footprints.json").read_text())


def plan(code, site):
    eye, target, lens = shots[code][1]
    forward = np.subtract(target, eye).astype(float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)

    def project(xy):
        v = np.array([*xy, 0]) - eye
        k = 840 * lens / 36 / (v @ forward)
        return (420 + k * (v @ right), 315 - k * (v @ up))

    elements = json.loads((root / (code + ".json")).read_text())
    items = osm.parse_osm({"elements": elements}, Projection(site["lat"], site["lon"]))
    im = Image.new("RGB", (840, 630), "#f5f2e9")
    draw = ImageDraw.Draw(im)
    priority = ["park", "ground", "road", "building", "building_part", "barrier", "tree"]
    extent = box(-80, -80, 80, 80)
    for f in sorted([item for item in items if item.kind in priority], key=lambda item: priority.index(item.kind)):
        shade = "#bbc7cd"
        geom = f.geom
        if f.kind == "road":
            route = streets.classify_way(f, rules.DEFAULT_RULES)
            if not route:
                continue
            geom = geom.buffer(route.width * 0.5)
            shade = "#d8d1bc" if route.kind == "path" else "#9e9e9e"
        elif f.kind in ("park", "ground"):
            shade = "#a7ca95" if f.tags.get("landuse") == "grass" or f.kind == "park" else "#e6ddc9"
        elif f.kind == "barrier":
            geom = geom.buffer(0.11)
            shade = "#413738"
        elif f.kind == "tree":
            geom = geom.buffer(1.1)
            shade = "#528856"
        elif f.osm_id == site["way"]["id"]:
            shade = "#cb5d38"
        for part in layers.polygons_of(geom.intersection(extent)):
            draw.polygon([project(p) for p in part.exterior.coords], fill=shade, outline="#647582")
    draw.rectangle((0, 590, 840, 630), fill="#173649")
    draw.text(
        (16, 598),
        "Planta OSM · © colaboradores de OpenStreetMap · ODbL",
        font=ImageFont.truetype("DejaVuSans.ttf", 19),
        fill="white",
    )
    im.save(root / (code + "-plan.png"))


def measure(folder, code):
    data = json.loads((folder / (code + ".json")).read_text())
    with (folder / (code + ".glb")).open("rb") as stream:
        stream.seek(12)
        length, header = struct.unpack("<I4s", stream.read(8))
        assert header == b"JSON"
        d = json.loads(stream.read(length))
    stats = data["stats"]
    assert stats["iconic_buildings"][0]["osm_id"] == sources[code]["way"]["id"]
    metrics = {name: stats[name] for name in ("triangles", "buildings", "trees", "roads", "barriers", "file_mb")}
    metrics.update(
        materials=len(d["materials"]),
        surfaces=sum(len(d["meshes"][node["mesh"]]["primitives"]) for node in d["nodes"] if "mesh" in node),
        warnings=data["quality"]["counts"],
        details_triangles=0,
    )
    for n in d["nodes"]:
        if n["name"].startswith("Details_"):
            metrics["range_m"] = n.get("extras", {}).get("mapgen_range")
            metrics["details_triangles"] += sum(
                d["accessors"][p["indices"]]["count"] // 3 for p in d["meshes"][n["mesh"]]["primitives"]
            )
    return metrics


out = {}
for code, site in sources.items():
    plan(code, site)
    out[code] = {}
    for version, folder in zip(("before", "after", "low"), sys.argv[1:], strict=True):
        out[code][version] = measure(Path(folder), code)
        if version != "low":
            for view in ("street", "air"):
                image = Image.open(Path(folder) / (code + "-" + view + ".png")).convert("RGB")
                image.save(root / (code + "-" + version + "-" + view + ".jpg"), quality=92)
(root / "metrics.json").write_text(json.dumps(out, indent=2) + "\n")
