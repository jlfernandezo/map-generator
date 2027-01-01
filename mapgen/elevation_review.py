"""Orthographic inspection of the exported GLBs in photo coordinates."""

import io

import numpy as np
from PIL import Image

from .gltf import load_glb


def render(path, report, size, *, azimuth=0):
    # Orthographic orbit about Z for the axis-aligned convex preview.
    # The visible faces have disjoint interiors along every scan line.
    if not 0 <= azimuth <= 90:
        raise ValueError("Only the two observed sides are supported")
    angle = np.deg2rad(azimuth)
    right = np.array([np.cos(angle), np.sin(angle)])
    toward_camera = np.array([np.sin(angle), -np.cos(angle)])
    w, h = size
    pixels = np.zeros((h, w, 4), dtype=np.uint8)
    pieces = load_glb(str(path))
    triangles = 0
    for mesh, mat in pieces:
        pos, normals, uv, _, idx = mesh.arrays()
        triangles += mesh.triangle_count
        coords = (
            np.column_stack([pos[:, :2] @ right, pos[:, 2]])
            * (report["height"] * h / 320)
            * [1, -1]
        )
        coords += [
            report["centre"] * w / 320,
            (report["top"] + report["height"]) * h / 320,
        ]
        texture = Image.open(io.BytesIO(mat.image)) if mat.image else None
        if texture:
            tex = np.asarray(texture)
        for face in idx.reshape(-1, 3):
            if normals[face[0], :2] @ toward_camera <= 1e-6:
                continue
            a, b, c = coords[face]
            x, y = np.maximum(np.floor(coords[face].min(0)).astype(int), 0)
            r, t = np.minimum(np.ceil(coords[face].max(0)).astype(int), size)
            yy, xx = np.mgrid[y:t, x:r]
            points = np.stack([xx.ravel(), yy.ravel()])
            u, v = np.linalg.inv(np.stack([b - a, c - a], axis=1)) @ (
                points + 0.5 - a[:, None]
            )
            inside = (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1.0000001)
            col = (np.array(mat.color[:3]) ** (1 / 2.2) * 255).astype("uint8")
            if texture:
                st = uv[face].T @ np.stack([1 - u - v, u, v])[:, inside]
                i, j = np.clip(
                    st * np.array(texture.size)[:, None],
                    0,
                    np.array(texture.size)[:, None] - 1,
                ).astype(int)
                col = tex[j, i]
            px, py = points[:, inside]
            pixels[py, px, :3] = col
            pixels[py, px, 3] = 255
    return Image.fromarray(pixels), triangles, len(pieces)


def iou(a, b):
    return float(np.logical_and(a, b).sum() / max(1, np.logical_or(a, b).sum()))


def compare(folder, photo):
    """Re-open the actual raster results, keeping a single frame for all panels."""
    from PIL import ImageDraw, ImageFont, ImageOps

    with (
        Image.open(folder / "before.png") as before,
        Image.open(folder / "after.png") as after,
        Image.open(photo) as src,
    ):
        w, h = before.size
        sheet = Image.new("RGB", (3 * w + 16, h + 52), "#112434")
        draw = ImageDraw.Draw(sheet)
        source = ImageOps.exif_transpose(src).convert("RGB").resize((w, h))
        for i, (label, view) in enumerate(
            (("Antes", before), ("GLB", after), ("Foto", source))
        ):
            x = 4 + i * (w + 4)
            draw.text((x + 6, 10), label, font=ImageFont.load_default(), fill="white")
            draw.rectangle((x, 38, x + w - 1, 38 + h - 1), fill="#cad7df")
            sheet.paste(view, (x, 38), view if i < 2 else None)
        sheet.save(folder / "comparison.png")
