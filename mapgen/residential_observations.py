"""Convert a locally supplied, identified facade into numeric observations, never an image asset."""

import numpy as np
from PIL import Image, ImageOps
from shapely.geometry import Point, Polygon

from .geo import Projection


def observe(element, spec, path):
    """Require both a stable OSM identity and a point inside the matching ring."""
    if spec["osm"] != f'{element["type"]}/{element["id"]}' or element["type"] != "way":
        raise ValueError("OSM identity mismatch")
    proj = Projection(*spec["inside"])
    footprint = Polygon([proj.to_local(pt["lat"], pt["lon"]) for pt in element["geometry"]])
    if not footprint.is_valid or not footprint.contains(Point(0, 0)):
        raise ValueError("Reference falls outside footprint")
    rows, columns = spec["rows"], spec["columns"]
    if not (1 <= rows <= 100 and 2 <= columns <= 80):
        raise ValueError("Invalid grid")
    with Image.open(path) as src:
        image = ImageOps.exif_transpose(src).convert("RGB")
        quad = np.array(spec["quad"], dtype=float)
        if quad.shape != (4, 2) or not np.all((0 <= quad) & (quad <= 1)):
            raise ValueError("Use normalized TL, BL, BR, TR points")
        patch = image.transform(
            (columns * 16, rows * 16),
            Image.Transform.QUAD,
            tuple((quad * image.size).flat),
            resample=Image.Resampling.BILINEAR,
        )
    rgb = np.asarray(patch, dtype=float).reshape(rows, 16, columns, 16, 3).transpose(0, 2, 1, 3, 4)
    # Estimate concrete from bright neutral samples, independent of high-chroma panels.
    neutral = rgb[(np.ptp(rgb, axis=-1) < 32) & (rgb.mean(axis=-1) > 115)]
    if len(neutral) < rows * columns:
        raise ValueError("Not enough neutral wall samples")
    colour = np.percentile(neutral, 82, axis=0).astype(int)
    mask = (np.ptp(rgb, axis=-1) > 52) & (rgb.max(axis=-1) > 80)
    panels = []
    for i in range(rows):
        row = []
        for j in range(columns):
            sample = rgb[i, j][mask[i, j]]
            if len(sample) < 8:
                row.append(".")
                continue
            r, g, b = np.median(sample, axis=0)
            row.append("Y" if min(r, g) > b + 35 and abs(r - g) < 60 else "RGB"[int(np.argmax([r, g, b]))])
        panels.append("".join(row))
    return {
        "building:colour": "#%02x%02x%02x" % tuple(colour),
        "mapgen:observed_face": str(spec["bearing"]),
        "mapgen:panel_grid": "/".join(panels[::-1]),
        "mapgen:panel_span": ",".join(map(str, spec["span"])),
        "mapgen:reference": spec["source"],
    }
