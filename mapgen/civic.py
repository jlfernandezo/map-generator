"""Observed elevations and last-resort facade details for public buildings."""

import base64
import io
from itertools import pairwise

import numpy as np
from PIL import Image
from shapely.geometry.polygon import orient

from . import iconic, layers


def faces(poly):
    ring = np.asarray(orient(poly, 1).exterior.coords)
    for a, b in pairwise(ring):
        length = np.linalg.norm(b - a)
        if length > 0.01:
            axis = (b - a) / length
            yield a, b, axis, np.array([axis[1], -axis[0]]), length


def match(poly, normal, ratio, height):
    if (
        height <= 0
        or poly.interiors
        or poly.area < 0.98 * poly.minimum_rotated_rectangle.area
    ):
        return None
    hits = [
        face
        for face in faces(poly)
        if face[3] @ normal > 0.985 and abs(face[4] / height - ratio) <= 0.08 * ratio
    ]
    return hits[0] if len(hits) == 1 else None


def observed(poly, ref, eave, specs, blind):
    """Reject ambiguous matches. A photo never extrudes or reshapes a footprint."""
    result = []
    for spec in specs:
        if not spec or "wall_normal" not in spec:
            continue
        face = match(poly, spec["wall_normal"], spec["aspect"], eave - ref)
        if face is None:
            continue
        a, b, _, normal, _ = face
        if blind and blind(a, b):
            continue
        try:
            texture = base64.b64decode(spec["wall_png"], validate=True)
            with Image.open(io.BytesIO(texture), formats=["PNG"]) as image:
                if image.mode != "RGB" or max(image.size) > 1024:
                    continue
                image.verify()
        except (KeyError, ValueError, OSError, SyntaxError):
            continue
        a, b = a + 0.035 * normal, b + 0.035 * normal
        result.append(
            (
                normal,
                [[*a, ref], [*b, ref], [*b, eave], [*a, eave]],
                texture,
            )
        )
    return result


def bays(kind, poly, ref, top, floors, blind, seed):
    """Differentiate classrooms and wards without changing the mapped mass."""
    p = iconic.Pieces()
    school = kind == "school"
    step = (top - ref) / floors
    if not 2.35 <= step <= 6 or floors > 12 or poly.length * floors > 2400:
        return p
    variant = int(seed) % 2
    accent = (
        ([0.68, 0.23, 0.085] if variant else [0.14, 0.38, 0.34])
        if school
        else ([0.055, 0.26, 0.37] if variant else [0.18, 0.38, 0.49])
    )
    for a, b, axis, normal, length in faces(poly):
        if length < 3 or (blind and blind(a, b)):
            continue
        count = max(
            1,
            round(
                length
                / ((6 if variant else 7.2) if school else (3.6 if variant else 4.2))
            ),
        )
        pitch = length / count

        def bar(mid, width, depth, z, h, color, normal=normal, axis=axis):
            layers.add_oriented_box(
                p.trim,
                mid + normal * (depth / 2),
                axis,
                width / 2,
                depth / 2,
                z,
                z + h,
                color,
                bottom=True,
            )

        for floor in range(floors):
            z = ref + step * floor
            low = z + step * (0.26 if school else 0.23)
            high = z + step * (0.81 if school else 0.78)
            if not school:
                bar(
                    (a + b) / 2,
                    length,
                    0.14,
                    high + 0.045,
                    0.16 if variant else 0.28,
                    accent,
                )
            for j in range(count):
                mid = a + axis * pitch * (j + 0.5)
                width = pitch * (0.76 if school else (0.93 if variant else 0.68))
                left = mid - axis * width / 2 + normal * 0.03
                right = left + axis * width
                iconic.quad(
                    p.glass,
                    [[*left, low], [*right, low], [*right, high], [*left, high]],
                    [0.066, 0.15, 0.21],
                )
                if school:
                    bar(
                        mid, width + 0.34, 0.49 if variant else 0.27, high, 0.13, accent
                    )
                    bar(mid, width + 0.13, 0.16, low - 0.14, 0.14, iconic.STONE)
                    for side in (-1, 1):
                        bar(
                            mid + side * axis * (width / 2 + 0.07),
                            0.14,
                            0.26,
                            low,
                            high - low,
                            accent,
                        )
                for k in [-0.25, 0, 0.25] if school else [0]:
                    pillar = mid + axis * width * k + normal * 0.055
                    u, v = pillar - axis * 0.04, pillar + axis * 0.04
                    iconic.quad(
                        p.trim,
                        [[*u, low], [*v, low], [*v, high], [*u, high]],
                        iconic.STEEL,
                    )
                p.count("classroom_bays" if school else "ward_bays")
    return p
