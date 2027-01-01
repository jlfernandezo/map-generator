"""Revalidate surveyed strips against the actual clipped scene geometry."""

import base64
import io

import numpy as np
from PIL import Image
from shapely.geometry.polygon import orient
from . import layers


def panels(poly, proj, ref, eave, blind, specs):
    coords = np.asarray(orient(poly.simplify(0.15)).exterior.coords)
    for spec in specs:
        if not spec or not spec.get("credits"):
            continue
        try:
            center = proj.to_local(*spec["center"])
            length = spec["width"]
            h = spec["height"]
            if not (
                8 <= length <= 55 and 8 <= h <= 55 and 0.8 * h <= eave - ref <= h + 0.2
            ):
                continue
            matches = []
            for a, b in zip(coords, coords[1:]):
                d = np.linalg.norm(b - a)
                if (
                    abs(d - length) > 0.35
                    or np.linalg.norm((a + b) / 2 - center) > 0.45
                ):
                    continue
                u = (b - a) / d
                normal = np.array([u[1], -u[0]])
                if normal @ spec["wall_normal"] > 0.998 and not (blind and blind(a, b)):
                    matches.append((a, b, u, normal))
            if len(matches) != 1:
                continue
            a, b, u, n = matches[0]
            if len(spec["wall_png"]) > 3500000:
                continue
            png = base64.b64decode(spec["wall_png"], validate=True)
            with Image.open(io.BytesIO(png), formats=["PNG"]) as im:
                if im.mode != "RGB" or im.size != (
                    round(length * 16),
                    round(h * 16) - 44,
                ):
                    continue
                im.verify()
            a, b = a + 0.045 * n, b + 0.045 * n
            top = min(eave, ref + h)
            vertices = [[*a, ref + 2.75], [*b, ref + 2.75], [*b, top], [*a, top]]
            yield n, vertices, png, (h + ref - top) / (h - 2.75), spec, u
        except (TypeError, KeyError, ValueError, OSError, SyntaxError):
            continue


def relief(mesh, origin, u, n, ref, eave, spec):
    data = spec["features"]
    for box in data["openings"] + data["door_candidates"]:
        l, z, r, t = box
        if not (0 <= l < r <= spec["width"] and 0 <= z < t < eave - ref):
            continue
        mid = origin + u * ((l + r) / 2)

        def bar(point, width, height, thickness, shade):
            layers.add_oriented_box(
                mesh,
                point + n * 0.048,
                u,
                width / 2,
                0.05,
                ref + height,
                ref + height + thickness,
                np.full(3, shade),
                True,
            )

        if box in data["door_candidates"]:
            for edge in (l, r):
                bar(origin + u * edge, 0.09, 0, t, 0.24)
            bar(mid, r - l + 0.16, t, 0.09, 0.34)
        elif z > 2.87:
            bar(mid, r - l + 0.08, z - 0.09, 0.09, 0.49)
            if box in data["rail_candidates"] and z + 0.8 < t:
                bar(mid + n * 0.08, r - l, z + 0.73, 0.045, 0.065)
                for x in np.linspace(l, r, 5):
                    bar(origin + u * x + n * 0.08, 0.035, z, 0.73, 0.065)
