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


def facing(poly, tree, blocked=None, *, retail=False):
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
        if width < (5 if retail else 12) or (blocked is not None and blocked(a, b)):
            continue
        axis = (b - a) / width
        normal = np.array([axis[1], -axis[0]])
        c = (a + b) / 2
        ray = np.asarray(nearest_points(Point(c), near)[1].coords[0]) - c
        distance = np.linalg.norm(ray)
        if 4 <= distance <= 220 and normal @ ray >= 0.55 * distance:
            faces.append(Front(c, axis, normal, width, distance))
    faces.sort(key=lambda f: f.width / f.distance, reverse=True)
    if retail:
        # Conservar también los segmentos cortos de una fachada curva.
        return [f for f in faces if f.width >= 24][:4] + [f for f in faces if f.width < 24][:24]
    return faces[:4]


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
    accent = parse_colour(tags.get("building:facade:colour"))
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
            frame = tint if tint is not None else iconic.STEEL
            if face.width < 24:
                pane(0, 2 * half, base + 0.25, base + 4, 0.12)
                for x in np.linspace(-half, half, round(face.width / 3) + 1):
                    band(x, 0.18, base, base + 4, 0.32, iconic.STEEL)
                band(0, face.width, base + 4, base + 4.45, 1.35, frame)
                band(0, face.width, top - 0.6, top, 0.45, frame)
                p.count("retail_bays")
                continue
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
            if face.width >= 48:
                for side in (-1, 1):
                    x = side * (half + span / 2) / 2
                    w = min(7, (half - span / 2) * 0.6)
                    band(x, w, base, top + 1, 1.4, frame if accent is None else accent)
                    pane(x, w * 0.62, base + 2, top - 0.2, 1.41)
                    for level in range(1, floors):
                        z = base + step * level
                        band(x, w * 0.64, z, z + 0.22, 1.51, iconic.STEEL)
                    band(x, w + 0.35, top + 0.76, top + 1, 1.72, iconic.STEEL)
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
            tower = parse_length(tags.get("tower:height"))
            if face is faces[0] and tower and h + 4 <= tower <= h + 18:
                crown = base + tower
                radius = min(3.7, half * 0.48)
                add_oriented_box(p.solid, c, axis, radius, radius, base, crown, stone)
                band(0, radius * 2 + 0.5, crown - 0.52, crown, radius + 0.26, stone * 0.84)
                for side in (-1, 1):
                    band(side * (radius - 0.24), 0.54, base, crown + 0.38, radius + 0.43, stone)
                for x in (-0.45 * radius, 0, 0.45 * radius):
                    pane(x, radius * 0.28, crown - 4.5, crown - 0.85, radius + 0.04)
                    for z in np.arange(sill - 2, crown - 6, 2.6):
                        pane(x, radius * 0.24, z, z + 1.25, radius + 0.04)
                if sill > base + 3.5:
                    pane(0, radius, base + 1, sill - 2.3, radius + 0.04)
                p.count("campus_towers")
            p.count("campus_arcades")
        elif tags.get("building:facade:material") == "metal" and accent is not None:
            # Segunda piel suspendida sobre la planta baja acristalada.
            pane(0, 2 * half, base + 0.28, base + step, 0.14)
            band(0, 2 * half, base + step, top, 0.48, accent * 0.78)
            for x in np.linspace(-half, half, min(100, round(2 * half / 0.58))):
                band(x, 0.24, base + step, top, 0.61, accent * 1.25)
            for level in range(1, floors):
                z = base + step * level
                band(0, 2 * half, z, z + 0.12, 0.68, iconic.DARK)
            for x in (-half * 0.55, half * 0.55):
                pane(x, 1.65, top - step, top - 0.4, 0.7)
                band(x, 2, top - step, top - step + 0.16, 1.3, iconic.CONCRETE)
            band(0, 2 * half, top - 0.22, top, 0.86, iconic.STEEL)
            p.count("campus_louvres")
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
            pane(0, half * 2, base + 0.36, base + step - 0.15, 0.13)
            if brick and floors >= 3:
                for level in range(1, floors):
                    z = base + level * step
                    band(0, face.width - 0.5, z, z + 0.18, 0.72, iconic.CONCRETE)
                for x in (-half, half):
                    band(x, 0.75, top - step, top, 1.25, iconic.CONCRETE)
                band(0, 2 * half + 0.75, top - 0.36, top + 0.1, 1.32, frame)
            else:
                band(0, min(12, half), base + step - 0.3, base + step, 1.95, iconic.CONCRETE)
            p.count("campus_screens")
    return p
