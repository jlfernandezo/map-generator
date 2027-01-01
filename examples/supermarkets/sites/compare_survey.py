"""Render a perspective crop from the independent panorama in the GLB camera frame."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

base = Path(__file__).parent
root = base / "panoramas"
control = json.loads((base / "control.json").read_text())[0]["control"]
row = next(r for r in json.loads((root / "catalog.json").read_text())["features"] if r["id"] == control)
rgb = np.asarray(Image.open(root / (control + ".jpg")).convert("RGB"))
# Camera and 36 mm sensor as in render_sites.py. Preserve the full surroundings.
w, h = 920, 570
front = np.array([-16.7, -11.2, 3.6]) - [-32.34, -24.71, 1.8]
front /= np.linalg.norm(front)
right = np.cross(front, [0, 0, 1])
right /= np.linalg.norm(right)
up = np.cross(right, front)
y, x = np.indices((h, w))
rays = front * (26 * w / 36) + right * (x - w / 2)[..., None] - up * (y - h / 2)[..., None]
heading = np.degrees(np.arctan2(rays[:, :, 0], rays[:, :, 1])) - row["properties"]["view:azimuth"]
elev = np.arctan2(rays[:, :, 2], np.linalg.norm(rays[:, :, :2], axis=2))
photo = Image.fromarray(
    rgb[((0.5 - elev / np.pi) * rgb.shape[0]).astype(int), (((0.5 + heading / 360) % 1) * rgb.shape[1]).astype(int)]
)
out = Image.new("RGB", (w * 3 + 64, h + 132), "#112434")
draw = ImageDraw.Draw(out)
font = ImageFont.truetype("DejaVuSans.ttf", 28)
for i, (name, im) in enumerate(
    zip(
        ["Panoramax   /   Control", "OSM sin fotos", "OSM + cinco vistas"],
        [photo] + [Image.open(Path(p) / "caluire-ground.png") for p in sys.argv[1:]],
        strict=True,
    )
):
    offset = 16 + i * (w + 16)
    draw.text((offset, 16), name, font=font)
    out.paste(im, (offset, 62))
draw.text(
    (16, h + 78),
    "Caluire-et-Cuire   ·   Grand Lyon   ·   Panoramax, 05/08/2020   ·   Licence Ouverte 2.0   ·   © OpenStreetMap contributors",
    font=font,
)
out.save(base / "caluire.jpg", quality=93)
