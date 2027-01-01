"""Render a level perspective check from an audited panorama and matching GLB renders.

Supply a locally licensed SD asset and two renders with the same pose and optics.
No network use. Output is a derivative, check attribution before distribution.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def panel(frame, image, azimuth, size):
    width, height = size
    if list(image.size) != frame["size"] or frame["fov"] != 360 or frame.get("rejection"):
        raise ValueError("Expected the audited equirectangular panorama")
    focal = width / 2  # 90° horizontal
    x = np.arange(width) + .5 - width / 2
    y = height / 2 - .5 - np.arange(height)[:, None]
    yaw = np.arctan2(x, focal)
    pitch = np.arctan2(y, np.hypot(focal, x))
    u = ((np.degrees(yaw) + azimuth - frame["heading"]) / 360 + .5) % 1
    v = .5 - pitch / np.pi
    pixels = np.asarray(image.convert("RGB"))
    rectified = Image.fromarray(pixels[(v * image.height).astype(int), (u * image.width).astype(int)])
    draw = ImageDraw.Draw(rectified)
    for face in frame["faces"]:
        if "ray" not in face:
            continue
        ray = face["ray"]
        angle = np.radians((ray["column"] / image.width - .5) * 360 + frame["heading"] - azimuth)
        if np.cos(angle) <= 0:
            continue
        screen_x = width / 2 + focal * np.tan(angle)
        elevations = np.pi * (.5 - np.array(ray["rows"]) / image.height)
        top, bottom = height / 2 - focal * np.tan(elevations) / np.cos(angle)
        colour = "#ff7844" if face.get("rejection") else "#00ffff"
        draw.line((screen_x, top, screen_x, bottom), fill=colour, width=3)
        draw.ellipse((screen_x-3, top-3, screen_x+3, top+3), outline=colour)
    return rectified


def main():
    parser = argparse.ArgumentParser()
    for name in ("metadata", "photo_id", "sd", "before", "after", "output"):
        parser.add_argument(name)
    parser.add_argument("--azimuth", type=float, default=0)
    args = parser.parse_args()
    frames = json.loads(Path(args.metadata).read_text())["photo_evidence"]["frames"]
    frame = next(f for f in frames if f["id"] == args.photo_id)
    with Image.open(args.before) as before, Image.open(args.after) as after, Image.open(args.sd) as photo:
        if before.size != after.size:
            raise ValueError("Render size mismatch")
        sheet = Image.new("RGB", (before.width, 3 * before.height))
        sheet.paste(panel(frame, photo, args.azimuth, before.size))
        sheet.paste(before, (0, before.height))
        sheet.paste(after, (0, before.height * 2))
        sheet.save(args.output, quality=93)


if __name__ == "__main__":
    main()
