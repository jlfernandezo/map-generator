"""Compile approved, annotated photographs to per-object rules. No network or file access."""

import base64
import io

import numpy as np
from PIL import Image, ImageOps


def rectify(image, frame, quad):
    """Inverse homography from a normalized rectangular patch into the photo."""
    src = np.array(quad, dtype=float) * np.array(image.size) / frame
    if src.shape != (4, 2) or not np.isfinite(src).all() or (src < 0).any() or (src > image.size).any():
        raise ValueError("Invalid facade crop")
    a = []
    for (x, y), (u, v) in zip(((0, 0), (512, 0), (512, 256), (0, 256)), src):
        a.extend(([x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]))
    coeffs = np.linalg.solve(a, src.ravel())
    return image.transform((512, 256), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)


def compile_rules(rows, photos):
    """The caller supplies images cleared for redistribution. The GLB inherits their attribution."""
    rules = {"tags": {}, "buildings": {"volumes": {}}}
    for row in rows:
        ref = row["object"]
        key = "survey-" + ref.replace("/", "-")
        spec = {k: row[k] for k in ("wall_latlon", "bearing", "span")}
        for detail in ("barrel", "hedges"):
            if row.get(detail):
                spec[detail] = True
        spec["panels"] = row.get("panels", [])
        spec["osm_id"] = int(ref.split("/")[1])
        spec["patches"], spec["sources"] = {}, []
        atlas = Image.new("RGB", (1024, 1024))
        for source in [row] + ([row["secondary"]] if "secondary" in row else []):
            if not source.get("license") or not source.get("credit"):
                raise ValueError("Missing image license")
            name = source["source"]
            spec["sources"].append("Recorte rectificado · " + source["credit"])
            image = ImageOps.exif_transpose(photos[name]).convert("RGB")
            for name, quad in source["patches"].items():
                slot = len(spec["patches"])
                if slot >= 8 or name in spec["patches"]:
                    raise ValueError("Too many or duplicate facade patches")
                rect = rectify(image, source["pixel_frame"], quad)
                atlas.paste(rect, ((slot % 2) * 512, (slot // 2) * 256))
                spec["patches"][name] = slot
                if name in ("bay", "pier"):
                    # Infer the number of repeated dark window runs from the straightened sample.
                    light = np.asarray(rect.convert("L"), dtype=float).mean(axis=0)
                    smooth = np.convolve(np.pad(light, 5, mode="edge"), np.ones(11) / 11, mode="valid")
                    cut = np.mean(np.percentile(smooth, [15, 85]))
                    starts = np.flatnonzero(np.diff(np.r_[False, smooth < cut, False].astype(int)))
                    spec["openings"] = sum(int(b - a > 14) for a, b in starts.reshape(-1, 2))
        lengths = {k: abs(a - b) for k, (a, b) in row.get("dimensions", {}).items()}
        spec["ratios"] = {k: v / lengths["front"] for k, v in lengths.items()}
        buf = io.BytesIO()
        atlas.save(buf, "JPEG", quality=94)
        spec["atlas"] = base64.b64encode(buf.getvalue()).decode()
        rules["buildings"]["volumes"][key] = spec
        rules["tags"][ref] = {"mapgen:hospital_ref": key, **row.get("tags", {})}
    return rules
