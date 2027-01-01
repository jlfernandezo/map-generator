"""Compose CLI render pairs and vector footprint diagrams, north up."""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mapgen.geo import Projection

root = Path(__file__).parent
page = Image.new("RGB", (1630, 1210), "#f7f8fa")
draw = ImageDraw.Draw(page)


def label(x, y, text, size=21):
    draw.text((x, y), text, fill="#15324c", font=ImageFont.truetype("DejaVuSans.ttf", size))


label(28, 18, "OSM · norte ↑", 24)
label(298, 18, "Antes · 4f2475f", 24)
label(965, 18, "Después · misma cámara y escala", 24)
for i, (key, title) in enumerate([("chile", "Providencia"), ("london", "Londres"), ("berlin", "Berlín")]):
    y = 60 + i * 370
    way, *nodes = json.loads((root / (key + ".json")).read_text())["elements"]
    label(28, y + 8, title, 23)
    label(28, y + 42, way["tags"]["name"], 18)
    label(28, y + 72, f"way/{way['id']}", 16)
    for j, folder in enumerate(sys.argv[1:3]):
        im = Image.open(Path(folder) / (key + ".png"))
        page.paste(im.resize((655, 343), Image.Resampling.LANCZOS), (298 + j * 667, y))
    meta = json.loads((Path(sys.argv[2]) / (key + ".json")).read_text())
    proj = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    ring = [proj.to_local(**g) for g in way["geometry"]]
    scale = 105 / max(abs(v) for pt in ring for v in pt)

    def pixel(pt, scale=scale, y=y):
        return (150 + pt[0] * scale, y + 221 - pt[1] * scale)

    draw.polygon([pixel(p) for p in ring], fill="#ccdee7", outline="#183954", width=2)
    for n in nodes:
        if n["tags"]["entrance"] == "main":
            draw.circle(pixel(proj.to_local(n["lat"], n["lon"])), 7, fill="#da4b16")
    for entry in meta["stats"]["supermarkets"][0]["accesses"]:
        draw.circle(pixel(entry["xy"]), 11, outline="#087668", width=3)
label(
    28,
    1172,
    "© colaboradores de OpenStreetMap · ODbL     |     Naranja = entrada OSM     Verde = acceso generado     |     Alturas estimadas",
    19,
)
page.save(root / "comparison.jpg", quality=93)
