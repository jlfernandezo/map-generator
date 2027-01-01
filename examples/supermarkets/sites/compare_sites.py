"""Lay out the original references and the two GLB renders, using identical extents."""

import gzip
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from mapgen.geo import Projection
from mapgen.osm import parse_osm

base = Path(__file__).parent
old, new = map(Path, sys.argv[1:])
W, H = 920, 570
font = ImageFont.truetype("DejaVuSans.ttf", 27)
bold = ImageFont.truetype("DejaVuSans-Bold.ttf", 32)


def plan(key, way, air, scale):
    origin = json.loads((new / (key + ".json")).read_text())["origin"]
    data = json.loads(gzip.decompress((base / (key + ".json.gz")).read_bytes()))
    proj = Projection(origin["lat"], origin["lon"])
    features = parse_osm(data, proj)
    img = Image.new("RGB", (W, H), "#e7e5dd")
    draw = ImageDraw.Draw(img)
    view = np.array([0, 0, 1]) - air
    right = np.cross(view, [0, 0, 1])
    right = right / np.linalg.norm(right)
    up = np.cross(right, view / np.linalg.norm(view))

    def xy(coord):
        v = np.array([*coord, -1])
        return W / 2 + v @ right * W / scale, H / 2 - v @ up * W / scale

    for f in sorted(features, key=lambda f: (f.osm_id == way, f.kind == "building", f.kind == "road")):
        p = f.geom
        if p.geom_type == "Polygon":
            c = (
                "#ce5a29"
                if f.osm_id == way
                else "#77889a"
                if f.kind == "building"
                else "#c0cbd3"
                if f.tags.get("amenity") == "parking"
                else "#b2c8a4"
                if f.tags.get("landuse") or f.tags.get("leisure")
                else None
            )
            if c:
                draw.polygon(list(map(xy, p.exterior.coords)), c, outline="white", width=2)
        elif f.kind == "road" and p.geom_type == "LineString":
            draw.line(list(map(xy, p.coords)), "white", width=14)
    return img


for view in ["ground", "air"]:
    out = Image.new("RGB", (W * 3 + 80, 3 * (H + 105) + 89), "#112434")
    d = ImageDraw.Draw(out)
    for j, label in enumerate(
        [
            "Foto de referencia" if view == "ground" else "Huella OSM en naranja",
            "Antes   /   408210f",
            "Después   /   PR 38",
        ]
    ):
        d.text((20 + j * (W + 20), 25), label, font=bold)
    for i, (key, way, title, air, scale, credit) in enumerate(
        [
            (
                "nunoa",
                1078932563,
                "Express de Lider   ·   Ñuñoa",
                (-76, 72, 74),
                132,
                "Walmart Chile, 2019   ·   CC BY-SA 4.0",
            ),
            ("kreuz", 43945102, "Lidl   ·   Kreuzberg", (-54, -104, 93), 156, "Carl Ha, 2024   ·   CC BY-SA 4.0"),
            (
                "clapham",
                23081461,
                "Sainsbury’s   ·   Clapham",
                (-67, 112, 110),
                198,
                "John Salmon, Geograph, 2008   ·   CC BY-SA 2.0",
            ),
        ]
    ):
        y = 90 + i * (H + 105)
        d.text((20, y), title, font=bold, fill="#f2bb80")
        ref = Image.open(base / (key + ".jpg")) if view == "ground" else plan(key, way, air, scale)
        for j, image in enumerate([ref] + [Image.open(p / (key + "-" + view + ".png")) for p in (old, new)]):
            img = ImageOps.contain(image, (W, H))
            out.paste(img, (20 + j * (W + 20) + (W - img.width) // 2, y + 47 + (H - img.height) // 2))
        d.text(
            (20, y + H + 52),
            credit if view == "ground" else f"© OpenStreetMap contributors   ·   ODbL   ·   way/{way}",
            font=font,
        )
    out.save(base / (view + ".jpg"), quality=92)
