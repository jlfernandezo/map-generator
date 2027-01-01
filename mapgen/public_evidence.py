"""Medición local de una hilera de ventanas. No exporta píxeles."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from shapely.geometry import Polygon

from .geo import Projection
from .public_facades import _walls


def opening_ratio(image, points):
    """Banda de vanos en orden superior izq., sup. der., inf. der., inf. izq."""
    q = np.asarray(points, dtype=float)
    if q.shape != (4, 2) or not ((q >= 0) & (q <= 1)).all() or not Polygon(q).is_valid:
        raise ValueError("Banda inválida")
    src = q * image.size
    rows = []
    for (x, y), (u, v) in zip(((0, 0), (512, 0), (512, 64), (0, 64)), src):
        rows.extend(([x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]))
    coeff = np.linalg.solve(rows, src.ravel())
    strip = image.convert("L").transform((512, 64), Image.Transform.PERSPECTIVE, coeff, Image.Resampling.BILINEAR)
    profile = np.median(np.asarray(strip), axis=0)
    dark, light = np.percentile(profile, [10, 90])
    if light - dark < 35:
        raise ValueError("Contraste insuficiente")
    mask = profile < dark + 0.48 * (light - dark)
    edges = np.diff(np.r_[0, mask, 0])
    widths = np.where(edges == -1)[0] - np.where(edges == 1)[0]
    widths = widths[widths >= 9]
    if len(widths) < 3:
        raise ValueError("Faltan vanos distinguibles")
    ratio = float(mask.mean())
    if not 0.2 <= ratio <= 0.8:
        raise ValueError("Fracción de huecos dudosa")
    return round(ratio, 3)


def measure(data, image):
    spec = data["evidence"]
    ways = [w for w in data["elements"] if w["type"] == "way" and w["id"] == spec["way"]]
    if len(ways) != 1:
        raise ValueError("Identidad OSM ambigua")
    way = ways[0]
    proj = Projection(*spec["anchor"])
    poly = Polygon([proj.to_local(**p) for p in way["geometry"]])
    if not poly.is_valid or np.hypot(*poly.centroid.coords[0]) > 5:
        raise ValueError("Centro incompatible con la referencia")
    # La orientación observada selecciona una sola cara de la huella.
    angle = np.radians(spec["bearing"])
    normal = np.array([np.sin(angle), np.cos(angle)])
    matches = [
        w
        for w in _walls(poly, None)
        if w[2] @ normal > 0.985 and not w[4] and abs(w[3] - spec["span"]) < 0.08 * w[3]
    ]
    if len(matches) != 1:
        raise ValueError("Frente ausente o ambiguo")
    wall = matches[0]
    return {
        "mapgen:front_azimuth": str(round(np.degrees(np.arctan2(*wall[2])) % 360, 2)),
        "mapgen:front_width": str(round(float(wall[3]), 2)),
        "mapgen:opening_fraction": str(opening_ratio(image, spec["strip"])),
    }


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    with Image.open(sys.argv[2]) as source:
        tags = measure(data, ImageOps.exif_transpose(source))
    key = "way/" + str(data["evidence"]["way"])
    print(json.dumps({"tags": {key: data["rules"]["tags"][key] | tags}}, indent=2))
