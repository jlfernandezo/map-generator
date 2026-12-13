"""Paños de recintos visibles desde trenes de superficie y viaductos."""

from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import Point
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points

from . import iconic
from .layers import add_oriented_box, parse_colour, parse_length


@dataclass
class Front:
    centre: np.ndarray
    along: np.ndarray
    out: np.ndarray
    width: float
    distance: float


def routes(features):
    lines = [f.geom for f in features if f.kind == "rail" and f.tags.get("railway") in ("subway", "rail", "light_rail", "tram")
             and f.tags.get("tunnel", "no") == "no" and f.tags.get("location") != "underground"
             and f.tags.get("covered") != "yes" and not f.tags.get("service")]
    return shapely.STRtree(lines) if lines else None


def facing(poly, tree, blocked=None):
    """Elegir frentes largos, próximos y orientados al trazado. Excluir medianeros."""
    if tree is None:
        return []
    hits = tree.query(poly, predicate="dwithin", distance=220)
    if not len(hits):
        return []
    near = shapely.union_all(tree.geometries[hits])
    ring = np.asarray(orient(poly, 1).exterior.coords)
    faces = []
    for a, b in zip(ring[:-1], ring[1:]):
        width = np.linalg.norm(b - a)
        if width < 12 or (blocked is not None and blocked(a, b)):
            continue
        axis = (b - a) / width
        normal = np.array([axis[1], -axis[0]])
        c = (a + b) / 2
        ray = np.asarray(nearest_points(Point(c), near)[1].coords[0]) - c
        distance = np.linalg.norm(ray)
        if 4 <= distance <= 220 and normal @ ray >= 0.55 * distance:
            faces.append(Front(c, axis, normal, width, distance))
    return sorted(faces, key=lambda f: f.width / f.distance, reverse=True)[:4]


def decorate(faces, tags, style, base, top, mall):
    """Volúmenes y vanos en las mallas compartidas del edificio, sin materiales por local."""
    p = iconic.Pieces()
    h = top - base
    if h < 7 or h > 45:
        return p
    gothic = iconic.style_family(tags) == "gothic"
    brick = style == "brick"
    floor_count = parse_length(tags.get("building:levels")) or round(h / 3.4)
    floors = max(2, min(round(floor_count), int(h / 2.5)))
    step = h / floors
    tint = parse_colour(tags.get("building:colour"))
    stone = np.array([0.60, 0.51, 0.39])
    glass = [0.055, 0.115, 0.15]
    for face in faces:
        c, axis, out = face.centre, face.along, face.out
        half = face.width / 2 - 0.45

        def band(x, width, low, high, depth, colour):
            add_oriented_box(p.trim, c + axis * x + out * (depth / 2 - 0.02), axis,
                             width / 2, depth / 2, low, high, colour, bottom=True)

        def pane(x, width, low, high, offset):
            mid = c + axis * x + out * offset
            a, b = mid - axis * width / 2, mid + axis * width / 2
            iconic.quad(p.trim, [[*a, low], [*b, low], [*b, high], [*a, high]], glass)

        if mall:
            # Interrumpir los paneles ciegos con un módulo acristalado y dos machones.
            if face.width < 24:
                continue
            frame = tint if tint is not None else iconic.STEEL
            span = min(24, half * 1.2)
            pane(0, span, base + 0.2, top - 0.2, 0.43)
            n = round(span / 2.8)
            for i in range(n + 1):
                edge = i in (0, n)
                band(span * (i / n - 0.5), 1.15 if edge else 0.14, base, top + (0.9 if edge else 0),
                     1.1 if edge else 0.54, frame)
            band(0, span + 1.2, top - 0.55, top + 0.9, 1.12, frame)
            band(0, span + 1.5, base + 4.0, base + 4.38, 1.6, iconic.STEEL)
            for i in range(1, floors):
                band(0, span, base + step * i, base + step * i + 0.16, 0.56, iconic.STEEL)
            p.count("mall_glazing")
        elif gothic:
            band(0, half * 2, base, top, 0.12, stone)
            n = max(1, round(half * 2 / 4.4))
            sill = top - min(6.5, h * 0.65)
            for i in range(n):
                x = half * ((2 * i + 1) / n - 1)
                opening = min(2.8, half * 1.4 / n)
                iconic.arch_opening(p.trim, c + x * axis + 0.12 * out, out, axis, sill,
                                    opening, top - sill - 0.7, glass, pointed=True)
                band(x, 0.12, sill, top - 0.7, 0.24, stone)
                rows = max(1, round((sill - base) / 3.5))
                spacing = (sill - base) / rows
                for j in range(rows):
                    low = base + j * spacing
                    for side in (-1, 1):
                        pane(x + side * opening * 0.24, opening * 0.39, low + 0.75, low + spacing - 0.5, 0.16)
            band(0, half * 2, sill - 0.38, sill, 0.35, stone)
            for x in np.linspace(-half, half, n + 1):
                band(x, 0.54, base, top + 0.55, 0.72, stone * 0.82)
            band(0, half * 2, top - 0.55, top, 0.48, stone)
            p.count("campus_arcades")
        elif style in ("brick", "concrete", "office"):
            # Paños oscuros detrás de quiebrasoles de ladrillo o marcos de hormigón.
            frame = np.array([0.62, 0.33, 0.15]) if brick else iconic.CONCRETE
            # Reservar machones macizos en los extremos de una barra de ladrillo.
            if brick:
                half *= 0.78
            for i in range(1, floors):
                z = base + i * step
                pane(0, half * 2, z + 0.35, z + step - 0.28, 0.12)
                band(0, half * 2, z, z + (0.68 if brick else 0.42), 0.62, frame)
            n = min(64, round(half * 2 / (1.6 if brick else 4.2)))
            for x in np.linspace(-half, half, n + 1):
                band(x, 0.36 if brick else 0.48, base + step, top - (step if brick and floors > 2 else 0.2), 0.58, frame)
            band(0, half * 2, top - 0.28, top, 0.85, iconic.CONCRETE)
            p.count("campus_screens")
    return p
