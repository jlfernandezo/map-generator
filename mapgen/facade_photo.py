"""Rectify an observed planar facade from one or more local photographs or video frames."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


def _quad(points, width, height):
    p = np.asarray(points, dtype=float)
    if p.shape != (4, 2) or not np.isfinite(p).all():
        raise ValueError("expected four finite image coordinates")
    if (p < 0).any() or (p > [width, height]).any():
        raise ValueError("corner outside the image")
    edges = np.roll(p, -1, axis=0) - p
    lengths = np.linalg.norm(edges, axis=1)
    if lengths.min() < 24:
        raise ValueError("edge shorter than 24 px")
    unit = edges / lengths[:, None]
    angles = unit[:, 0] * np.roll(unit[:, 1], -1) - unit[:, 1] * np.roll(unit[:, 0], -1)
    if angles.min() < 0.17:
        raise ValueError("nonconvex, reversed or excessively oblique view")
    if np.max(lengths / np.roll(lengths, 2)) > 5:
        raise ValueError("excessive perspective compression")
    return p, lengths


def _inverse_map(points, size):
    # Pillow samples the source for each destination pixel. Solve on a unit
    # square first, then rescale the coefficients to destination pixels.
    matrix = []
    for (u, v), (x, y) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), points):
        matrix.extend(((u, v, 1, 0, 0, 0, -u*x, -v*x),
                       (0, 0, 0, u, v, 1, -u*y, -v*y)))
    coefficients = np.linalg.solve(matrix, points.ravel())
    w, h = size
    return tuple(coefficients / [w, h, 1, w, h, 1, w, h])


def rectify(image, corners, width_m, height_m, max_size=2048):
    """Return an RGB texture and view metrics. All four points refer to the EXIF-oriented image."""
    if not all(math.isfinite(v) and v > 0 for v in (width_m, height_m)):
        raise ValueError("dimensions must be positive and finite")
    if not 32 <= max_size <= 4096:
        raise ValueError("max_size must be between 32 and 4096")
    oriented = ImageOps.exif_transpose(image)
    points, lengths = _quad(corners, *oriented.size)
    density = min(lengths[::2].min() / width_m, lengths[1::2].min() / height_m)
    scale = min(density, max_size / max(width_m, height_m))
    size = (round(width_m * scale), round(height_m * scale))
    if min(size) < 24:
        raise ValueError("insufficient usable resolution")
    texture = oriented.convert("RGB").transform(size, Image.Transform.PERSPECTIVE,
                                                _inverse_map(points, size), Image.Resampling.BICUBIC)
    gray = np.asarray(texture.convert("L"), dtype=np.float32)
    if np.mean((gray <= 3) | (gray >= 252)) > 0.85:
        raise ValueError("mostly clipped highlights or shadows")
    lap = (4 * gray[1:-1, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:]
           - gray[:-2, 1:-1] - gray[2:, 1:-1])
    sharpness = float(lap.std())
    if sharpness < 3.0:
        raise ValueError("insufficient sharpness or texture")
    return texture, {"size_px": size, "source_px_per_m": float(density),
                     "sharpness": sharpness, "score": float(scale * min(sharpness, 30))}


def _measurements(spec, width, height):
    tags = {}
    for key, extent, tag, low, high in (("bays", width, "mapgen:bay_width", 0.8, 12),
                                         ("floors", height, "mapgen:floor_height", 2, 8)):
        if key in spec:
            count = spec[key]
            if type(count) is not int or count <= 0 or not low <= extent / count <= high:
                raise ValueError(f"invalid {key} or spacing outside [{low}, {high}] m")
            tags[tag] = round(extent / count, 4)
    return tags


def build(manifest: Path, output: Path, max_size=2048):
    """Select the best usable frame. A failed selection does not write files."""
    spec = json.loads(manifest.read_text(encoding="utf-8"))
    width, height = float(spec["width_m"]), float(spec["height_m"])
    tags = _measurements(spec, width, height)
    report = {"width_m": width, "height_m": height, "views": [], "measurements": tags}
    if tags and spec.get("feature"):
        report["rules"] = {"tags": {spec["feature"]: tags}}
    best = None
    for view in spec["views"]:
        row = {"file": view["file"]}
        report["views"].append(row)
        try:
            with Image.open(manifest.parent / view["file"]) as image:
                texture, metrics = rectify(image, view["corners"], width, height, max_size)
        except (OSError, ValueError, np.linalg.LinAlgError) as exc:
            row["rejected"] = str(exc)
            continue
        row.update(metrics)
        if best is None or row["score"] > best[0]:
            best = row["score"], texture
            report["selected"] = len(report["views"]) - 1
    if best is None:
        raise ValueError("no usable view: " + json.dumps(report["views"], ensure_ascii=False))
    output.mkdir(parents=True, exist_ok=True)
    # Exclusive creation protects the input photo and prior results on reruns.
    png, metadata = output / "facade.png", output / "facade.json"
    if metadata.exists():
        raise FileExistsError(metadata)
    with png.open("xb") as target:
        best[1].save(target, format="PNG")
    with metadata.open("x", encoding="utf-8") as target:
        json.dump(report, target, ensure_ascii=False, indent=2, allow_nan=False)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--max-size", type=int, default=2048)
    args = parser.parse_args(argv)
    try:
        report = build(args.manifest, args.output, args.max_size)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(report["views"][report["selected"]]["file"])


if __name__ == "__main__":
    main()
