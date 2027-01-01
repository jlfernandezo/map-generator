"""Torres de plantas rectangulares variables sobre la envolvente orientada de la huella."""

import base64
import io
from itertools import pairwise

import numpy as np
from PIL import Image

from .gltf import MeshBuilder


def panel():
    """Textura compartida de un vano, con antepecho, travesaño y montante."""
    pixels = np.full((128, 128, 3), [170, 190, 195], dtype=np.uint8)
    pixels[9:91] = [101, 125, 135]
    pixels[91:94] = [40, 52, 56]
    pixels[94:122] = [174, 190, 190]
    pixels[:, 63:65] = [58, 71, 72]
    pixels[:, [0, 1, 126, 127]] = 55
    data = io.BytesIO()
    Image.fromarray(pixels).save(data, "PNG")
    return data.getvalue()


def _pair(values, *, counts=False):
    a = np.asarray(values, dtype=float)
    if a.shape != (2,) or not np.isfinite(a).all() or min(a) <= 0:
        raise ValueError("Se esperan dos dimensiones positivas")
    if counts and (max(a) > 64 or np.any(a != a.astype(int))):
        raise ValueError("Cantidad de vanos inválida")
    return a.astype(int) if counts else a


def frame(poly):
    """Marco ortonormal y dimensiones del rectángulo envolvente."""
    if poly.interiors:
        raise ValueError("No se admiten patios en una torre rectangular")
    rect = poly.minimum_rotated_rectangle
    if poly.area < 0.90 * rect.area:
        raise ValueError("La huella debe ser aproximadamente rectangular")
    edges = np.diff(np.asarray(rect.exterior.coords), axis=0)[:2]
    lengths = np.linalg.norm(edges, axis=1)
    # Primer eje paralelo al lado largo. En cuadrados preferir el eje más cercano al este.
    i = np.argmax(abs(edges[:, 0])) if np.isclose(*lengths) else np.argmax(lengths)
    u = edges[i] / lengths[i]
    axes = np.array([u, [-u[1], u[0]]])
    origin = np.array(rect.centroid.coords[0])
    size = lengths[[i, 1 - i]]
    return origin, axes, size


def build(poly, base, top, spec, *, palette=None):
    origin, axes, size = frame(poly)
    bays = _pair(spec["bays"], counts=True)
    stem, transfer, depth, column, slab = (
        float(spec.get(k, default))
        for k, default in (
            ("stem", 0),
            ("transfer", 0),
            ("recess", 0.6),
            ("column", 0.35),
            ("slab", 0.32),
        )
    )
    if not (
        0 <= stem < top - base
        and 0 <= transfer < top - base
        and 0 < depth < min(size) / 2
        and 0 < column < min(size)
        and 0 < slab < top - base
    ):
        raise ValueError("Dimensiones inválidas")
    sections = spec["sections"]
    if not 2 <= len(sections) <= 32:
        raise ValueError("Se requieren entre 2 y 32 secciones")
    widths = [_pair(s["size"]) * size for s in sections]
    counts = [s["floors"] for s in sections[1:]]
    if not all(type(n) is int and n > 0 for n in counts) or sum(counts) > 200:
        raise ValueError("Cantidad de pisos inválida")
    pitch = (top - base - stem - transfer - slab) / sum(counts)
    if pitch <= slab or any(
        np.any(w > size) or np.any(w <= (depth + column) * bays) for w in widths
    ):
        raise ValueError("Los vanos no caben en el volumen")
    structure, glazing = MeshBuilder(), MeshBuilder()
    concrete = np.array([0.63, 0.57, 0.49])
    glass = np.array([0.22, 0.39, 0.39])

    if palette is not None:
        concrete, glass = palette

    def quad(mesh, points, colour):
        p = np.asarray(points, dtype=float)
        p[:, :2] = p[:, :2] @ axes + origin
        normal = np.cross(p[1] - p[0], p[2] - p[0])
        uv = [(0, 1), (1, 1), (1, 0), (0, 0)] if mesh is glazing else None
        mesh.add(p, normal / np.linalg.norm(normal), (0, 1, 2, 0, 2, 3), uv, colour)

    def box(a, b, z, h, colour, caps=True):
        # Prismas incluso oblicuos, con normales planas y tapas opcionales.
        lo, hi = (
            np.array([[x0, y0, k], [x1, y0, k], [x1, y1, k], [x0, y1, k]])
            for (x0, y0, x1, y1), k in ((a, z), (b, h))
        )
        for j in range(4):
            quad(structure, [lo[j - 1], lo[j], hi[j], hi[j - 1]], colour)
        if caps:
            quad(structure, lo[::-1], colour * 0.72)
            quad(structure, hi, colour)

    def bounds(w):
        return np.r_[-w / 2, w / 2]

    def face(side, w, t, inset):
        # Recorrido antihorario de los cuatro frentes.
        j = side % 2
        x = (t - 0.5) * w[j]
        y = inset - w[1 - j] / 2
        return np.array(((x, y), (-y, x), (-x, -y), (y, -x))[side])

    def post(side, a, b, t, s, z, h, thick):
        def footprint(w, f):
            centre = face(side, w, f, depth / 2)
            half = np.array([thick, depth] if side % 2 == 0 else [depth, thick]) / 2
            return np.r_[centre - half, centre + half]

        box(footprint(a, t), footprint(b, s), z, h, concrete, False)

    z = base + stem + transfer
    if stem or transfer:
        core = _pair(spec["core"])
        if np.any(core > widths[0]) or min(core) < max(3, 2 * depth):
            raise ValueError("Núcleo mayor que la base")
        box(bounds(core), bounds(core), base, z, concrete * 0.77, False)
        if stem >= 3.5 and spec.get("entrances"):
            for side in range(4):

                def door(t, h, side=side):
                    return (
                        *face(side, core, 0.5 + t / core[side % 2], -0.025),
                        base + h,
                    )

                for k in (-1, 0, 1):
                    left, right = (k - 0.48) * 0.9, (k + 0.48) * 0.9
                    quad(
                        glazing,
                        [
                            door(left, 0),
                            door(right, 0),
                            door(right, 3.45),
                            door(left, 3.45),
                        ],
                        glass * 0.4,
                    )
        if transfer:
            for side in range(4):
                n = bays[side % 2]
                for k in range(1, n):
                    post(
                        side,
                        core,
                        widths[0],
                        0.12 if k <= n / 2 else 0.88,
                        k / n,
                        base + stem,
                        z,
                        column * 1.25,
                    )

    box(bounds(widths[0]), bounds(widths[0]), z, z + slab, concrete)
    a = widths[0]
    level = 0
    for start, end, floors in zip(widths, widths[1:], counts):
        for floor in range(1, floors + 1):
            b = start + (end - start) * (floor / floors)
            box(bounds(b), bounds(b), z + pitch, z + pitch + slab, concrete)
            for side in range(4):
                n = bays[side % 2]
                for k in range(1, n):
                    post(side, a, b, k / n, k / n, z + slab, z + pitch, column)
                for k in range(n):
                    # El vidrio se cierra en la esquina interior del alero.
                    def point(w, index, height, side=side, n=n):
                        t = np.clip(
                            index / n, depth / w[side % 2], 1 - depth / w[side % 2]
                        )
                        return (*face(side, w, t, depth), height)

                    tint = 0.68 + 0.052 * (
                        (k * 11 + level * 7 + side * 17 + k * level) % 13
                    )
                    quad(
                        glazing,
                        [
                            point(a, k, z + slab),
                            point(a, k + 1, z + slab),
                            point(b, k + 1, z + pitch),
                            point(b, k, z + pitch),
                        ],
                        glass * tint,
                    )
            z += pitch
            a = b
            level += 1
    return structure, glazing


def _breakpoints(widths, tolerance):
    """Keep both axis profiles within tolerance of piecewise linear segments."""
    keep = {0, len(widths) - 1}
    stack = [(0, len(widths) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        interpolated = np.linspace(widths[a], widths[b], b - a + 1)
        error = np.abs(widths[a : b + 1] - interpolated).max(axis=1)
        k = int(error.argmax())
        if error[k] > tolerance:
            keep.add(a + k)
            stack.extend([(a, a + k), (a + k, b)])
    return sorted(keep)


def envelope(poly, base, top, spec):
    """Centred visual hull from elevation widths. UV samples only observed sides."""
    origin, axes, size = frame(poly)
    if spec.get("reverse"):
        axes = -axes
    for length, ratio in zip(size, spec.get("ratios", [])):
        if ratio is not None and (
            top <= base or not 0.8 <= length / (top - base) / ratio <= 1.2
        ):
            raise ValueError("La proporción de la foto no coincide con la huella")
    widths = np.asarray(spec["envelope"], dtype=float)
    if (
        widths.ndim != 2
        or widths.shape[1] != 2
        or not 2 <= len(widths) <= 201
        or not np.all((widths > 0) & (widths <= 1))
        or not top > base
    ):
        raise ValueError("Secciones fotográficas inválidas")
    mesh = MeshBuilder()
    corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    knots = _breakpoints(widths, 0.005)
    rings = (corners * widths[knots, None, :] * size / 2) @ axes + origin
    levels = np.linspace(base, top, len(widths))[knots]

    def add(points, uv=None):
        a, b, c, _ = points
        normal = np.cross(b - a, c - a)
        mesh.add(
            points,
            normal / np.linalg.norm(normal),
            [0, 1, 2, 0, 2, 3],
            uv if uv is not None else [(0.9, 0.5)] * 4,
        )

    rings = np.dstack((rings, np.repeat(levels[:, None], 4, axis=1)))
    add(rings[0, ::-1])
    add(rings[-1])
    for i, (low, high) in enumerate(pairwise(rings)):
        v = 1 - knots[i] / (len(widths) - 1)
        t = 1 - knots[i + 1] / (len(widths) - 1)
        for j in range(4):
            k = (j + 1) % 4
            uv = None
            if j < 2:
                l, r = (j + 0.01) / 3, (j + 0.99) / 3
                uv = [(l, v), (r, v), (r, t), (l, t)]
            add(np.array([low[j], low[k], high[k], high[j]]), uv)
    return mesh


def atlas(spec):
    """Only a low-resolution colour sample, no photo path or EXIF."""
    data = base64.b64decode(spec["atlas"], validate=True)
    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        if image.size != (384, 256) or image.mode != "RGB":
            raise ValueError("Atlas fotográfico inválido")
        image.verify()
    return data
