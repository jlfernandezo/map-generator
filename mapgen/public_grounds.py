"""Entorno próximo y relieve de frentes públicos a partir de observaciones."""

import numpy as np
from shapely import STRtree, union_all
from shapely.geometry import Point, Polygon

from . import iconic, layers

STONE = [0.76, 0.68, 0.53]
DARK = [0.045, 0.055, 0.065]
BRONZE = [0.21, 0.16, 0.105]


def number(tags, key, limit):
    try:
        value = float(tags.get("mapgen:" + key, 0))
    except (ValueError, TypeError):
        return 0
    return value if 0 < value <= limit else 0


def relief(p, face, count, entry, tags, ref, top, levels, free):
    a, u, v, length, _ = face
    pitch = length / count
    step = (top - ref) / levels

    def block(x, y, w, d, bottom, h, colour=STONE):
        layers.add_oriented_box(
            p.trim, a + x * u + y * v, u, w / 2, d / 2, bottom, bottom + h, colour, bottom=True
        )

    def post(x, y, radius, low, high):
        layers.add_cylinder(p.trim, a + x * u + y * v, radius, low, high, STONE, sides=10)
        for z in (low, high - 0.2):
            block(x, y, radius * 2.7, radius * 2.7, z, 0.2)

    plinth = number(tags, "plinth", 1.4)
    columns = tags.get("mapgen:columns") == "yes"
    if plinth:
        block(length / 2, 0.09, length, 0.18, ref, plinth, [0.36, 0.32, 0.27])
        block(length / 2, 0.145, length, 0.29, ref + plinth, 0.13)
    if columns:
        for j in range(1, count):
            post(j * pitch, 0.29, 0.205, top - step + 0.08, top - 0.28)
        for z in np.arange(ref + 0.6, ref + step, 0.5):
            block(length / 2, 0.016, length, 0.032, z, 0.032, BRONZE)
        p.count("public_colonnade")
    if tags.get("mapgen:pediment") == "yes":
        mid = a + u * length / 2
        width = min(length * 0.38, 5 * pitch)
        for sign in (-1, 1):
            base = mid + v * (0.31 if sign > 0 else -0.6)
            tri = [base - sign * u * width / 2, base + sign * u * width / 2, base]
            p.trim.add(
                [[*tri[0], top], [*tri[1], top], [*tri[2], top + 1.6]], [*(v * sign), 0], [0, 1, 2], None, STONE
            )
            end = mid + sign * u * width / 2
            iconic.quad(
                p.trim,
                [
                    [*(end + 0.31 * v), top],
                    [*(end - 0.6 * v), top],
                    [*(mid - 0.6 * v), top + 1.6],
                    [*(mid + 0.31 * v), top + 1.6],
                ],
                DARK,
                both=True,
            )
        block(length / 2, 0.16, width + 0.6, 0.68, top - 0.28, 0.28)
        p.count("public_pediment")
    if not entry:
        return
    x = (entry - 0.5) * pitch
    side = int(number(tags, "side_bay", count))
    if tags.get("mapgen:portal_towers") == "yes" and 1 < entry < count:
        for sign in (-1, 1):
            cx = x + sign * pitch
            block(cx, -0.92, pitch * 0.86, 3, top - 0.1, 3.15, [0.64, 0.39, 0.23])
            block(cx, -0.92, pitch, 3.8, top + 3, 0.24, BRONZE)
            block(cx, 0.32, 0.95, 0.58, ref + step, top - ref - step + 2.8, BRONZE)
            for k in (-1, 1):
                block(cx + k * pitch * 0.29, 0.6, 0.78, 0.12, top + 0.55, 1.55, DARK)
        p.count("public_portal_towers", 2)
    if tags.get("mapgen:railings") == "yes":
        for j in range(count):
            if j + 1 in (entry, side):
                continue
            cx = (j + 0.5) * pitch
            if not free(*(a + cx * u + 1.35 * v)):
                continue
            for h in (0.23, 1.12):
                block(cx, 1.3, pitch, 0.055, ref + h, 0.06, DARK)
            for k in range(16):
                block((j + (k + 0.5) / 16) * pitch, 1.3, 0.026, 0.026, ref, 1.24, DARK)
            p.count("public_railing_bays")
    for j in {entry, side} - {0}:
        cx = (j - 0.5) * pitch
        if not all(free(*(a + (cx + t) * u + 1.85 * v)) for t in (-1, 0, 1)):
            continue
        if plinth:
            steps = int(np.ceil(plinth / 0.16))
            for k in range(steps):
                block(
                    cx,
                    0.18 * (k + 1),
                    min(3.1, pitch - 0.1),
                    0.36 * (k + 1),
                    ref - 0.02,
                    0.02 + plinth * (steps - k) / steps,
                )
        if j == entry and tags.get("mapgen:porch") == "yes":
            for sign in (-1, 1):
                post(cx + 1.22 * sign, 1.16, 0.17, ref + plinth, ref + step - 0.42)
            block(cx, 0.8, 3.32, 1.65, ref + step - 0.45, 0.42)
            block(cx, 0.83, 3.55, 1.74, ref + step - 0.06, 0.13, BRONZE)
        if j == entry and tags.get("mapgen:canopy") == "yes" and 1 < j < count:
            block(cx, 1.58, pitch * 1.9, 3.2, ref + step - 0.35, 0.21, DARK)
            for sign in (-1, 1):
                block(cx + sign * pitch * 0.86, 2.86, 0.12, 0.12, ref, step - 0.35, DARK)
            p.count("public_canopy")


def context(features):
    items = [
        f
        for f in features
        if f.kind
        in ("building", "building_part", "precinct", "road", "tree", "barrier", "park", "ground", "water")
    ]
    return items, STRtree([f.geom for f in items])


def grounds(p, poly, walls, front, door, tags, index, hf, area, trees):
    """Recortar la explanada contra obstáculos reales. Nunca rellenar la parcela entera."""
    items, tree = index
    nearby = [items[i] for i in tree.query(poly.buffer(45))]
    school = next(
        (
            f.geom
            for f in nearby
            if f.kind == "precinct"
            and f.tags.get("amenity") == "school"
            and f.geom.covers(poly.representative_point())
        ),
        None,
    )
    obstacles = []
    for f in nearby:
        if f.kind == "precinct":
            continue
        if f.kind == "road":
            if f.tags.get("highway") in ("footway", "path", "pedestrian", "steps"):
                continue
            obstacles.append(f.geom.buffer(3.8))
        else:
            obstacles.append(f.geom.buffer(0.65 if f.kind == "tree" else 0.06))
    blocked = union_all(obstacles)
    if school is not None:
        yard = school.intersection(poly.convex_hull).intersection(area).difference(blocked)
        if yard.area > 24:
            layers.drape(p.trim, yard, hf, yard.bounds, 5, 0.052, 1, [0.46, 0.42, 0.35])
            p.count("public_yard_estimated")
            if tags.get("mapgen:gallery") == "yes":
                budget = 42
                for a, u, v, length, _ in sorted(walls, key=lambda w: -w[3]):
                    if not 6 <= length <= budget:
                        continue
                    strip = Polygon(
                        [
                            a + x * u + y * v
                            for x, y in ((0.3, 0.18), (length - 0.3, 0.18), (length - 0.3, 2.3), (0.3, 2.3))
                        ]
                    )
                    if not yard.covers(strip):
                        continue
                    ends = np.array([a + 0.4 * u + 2 * v, a + (length - 0.4) * u + 2 * v])
                    z = hf.sample(*ends.T)
                    if np.ptp(z) > 0.45:
                        continue
                    roof = max(z) + 2.8
                    layers.add_oriented_box(
                        p.trim,
                        a + length * u / 2 + 1.18 * v,
                        u,
                        length / 2 - 0.3,
                        1.07,
                        roof,
                        roof + 0.14,
                        [0.22, 0.32, 0.31],
                        bottom=True,
                    )
                    for mid in np.linspace(*ends, int(length / 4) + 2):
                        layers.add_cylinder(p.trim, mid, 0.065, float(hf.sample(*mid)), roof, DARK, sides=6)
                    p.count("public_gallery_estimated")
                    yard = yard.difference(strip)
                    budget -= length
    if not front or not door:
        return
    i, x, _ = door
    if front[0] != i:
        return
    a, u, v, length, _ = walls[i]
    mid = a + x * u
    if tags.get("mapgen:street_trees") == "yes":
        for k in (0.13, 0.9):
            spot = a + u * length * k + v * 3.45
            if area.contains(Point(spot)) and blocked.distance(Point(spot)) > 0.4:
                trees.append((*spot, {}, "row", 0))
                p.count("public_tree_estimated")
    depth = number(tags, "apron_depth", 40)
    width = number(tags, "apron_width", length)
    if not depth or not width:
        return
    half = min(width / 2, x, length - x)

    def rect(left, right, start, end):
        return Polygon(
            [mid + u * s + v * t for s, t in ((left, start), (right, start), (right, end), (left, end))]
        )

    apron = rect(-half, half, 0.08, depth).intersection(area).difference(blocked)
    if apron.area < 12:
        return
    layers.drape(p.trim, apron, hf, apron.bounds, 5, 0.055, 1, [0.58, 0.45, 0.34])
    for d in np.arange(1, depth, 1.6):
        stripe = rect(-half, half, d - 0.026, d).intersection(apron)
        layers.drape(p.trim, stripe, hf, apron.bounds, 5, 0.065, 1, [0.26, 0.22, 0.19])
    for sign in (-1, 1):
        for dist in (6, 12):
            cx = sign * dist
            if not apron.covers(rect(cx - 2.55, cx + 2.55, 3.8, 5.2)):
                continue
            centre = mid + cx * u + 4.5 * v
            base = float(hf.sample(*centre))
            for dz, w, h, c in (
                (0, 5, 0.47, STONE),
                (0.47, 5.1, 0.09, BRONZE),
                (0.56, 4.7, 0.29, [0.13, 0.23, 0.075]),
            ):
                layers.add_oriented_box(p.trim, centre, u, w / 2, 0.6, base + dz, base + dz + h, c)
            p.count("public_planters_estimated")
    p.count("public_apron")
