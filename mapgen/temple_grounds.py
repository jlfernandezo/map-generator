"""Projection of measured openings, porches and approaches onto an existing OSM building."""

import math

import numpy as np
import shapely
from shapely.geometry import Point, Polygon

from . import iconic as ic, layers, props, streets

STONE = np.array([0.82, 0.75, 0.6])
GLASS = np.array([0.08, 0.15, 0.2])
IRON = np.array([0.04, 0.05, 0.055])
WOOD = np.array([0.16, 0.052, 0.021])
GOLD = np.array([0.88, 0.58, 0.18])


class Context:
    """Build once per scene, only when a temple requests an approach."""

    def __init__(self, features, rules, hf, area):
        self.hf, self.area = hf, area
        self.items = [
            f
            for f in features
            if f.kind in ("road", "barrier", "building", "building_part", "ground", "park", "water", "rail", "tree")
        ]
        self.tree = shapely.STRtree([f.geom for f in self.items])
        self.rules = rules

    def space(self, poly):
        hard, paths, landscape = [], [], []
        for i in self.tree.query(poly, predicate="dwithin", distance=25):
            f = self.items[i]
            if f.kind == "road":
                way = streets.classify_way(f, self.rules)
                if way is None or f.tags.get("bridge") == "yes":
                    continue
                path = f.geom.buffer(way.width / 2 + 0.12)
                (paths if way.kind == "path" else hard).append(path)
            elif f.kind in ("building", "building_part"):
                if not f.geom.buffer(0.25).covers(poly):
                    hard.append(f.geom.buffer(0.12))
            elif f.kind in ("rail", "barrier", "water", "tree"):
                hard.append(f.geom.buffer({"rail": 3, "tree": 0.6}.get(f.kind, 0.18)))
            elif f.tags.get("amenity") == "parking":
                hard.append(f.geom)
            elif f.kind == "park" or f.tags.get("landuse") in ("grass", "flowerbed"):
                landscape.append(f.geom)
        return (
            self.area.difference(shapely.union_all(hard + landscape)),
            shapely.union_all(paths),
            shapely.union_all(landscape),
        )


def _prop(mesh, model, pos, along, z):
    frame = np.array([[*along, 0], [-along[1], along[0], 0], [0, 0, 1]])
    for name, part in model.items():
        if name == "cards" or part.empty:
            continue
        xyz, normals, uv, colors, indices = part.arrays()
        tint = [0.26, 0.45, 0.15] if name == "leaves" else [1, 1, 1]
        mesh.add(xyz @ frame + [*pos, z], normals @ frame, indices, uv, colors * tint)


class Wall:
    def __init__(self, pieces, row, ref):
        self.p = pieces
        _, _, self.length, self.mid, self.out, self.axis = row
        self.ref = ref

    def at(self, x, d):
        return self.mid + self.axis * x + self.out * d

    def box(self, x, d, width, depth, bottom, top, colour, solid=False):
        if top <= bottom or min(width, depth) <= 0:
            return
        layers.add_oriented_box(
            self.p.solid if solid else self.p.trim,
            self.at(x, d),
            self.axis,
            width / 2,
            depth / 2,
            self.ref + bottom,
            self.ref + top,
            colour,
            bottom=solid,
        )

    def radial(self, x, z, r, clock):
        """Spokes and clock marks live in the actual wall plane."""
        c = self.at(x, 0.11)
        for d, radius, color in ((0, r + 0.15, STONE), (0.04, r, IRON if clock else GLASS)):
            ic.disc(self.p.trim, c + self.out * d, self.out, self.axis, self.ref + z, radius, color, 24)
        for angle in np.arange(12) * math.pi / 6:
            co, si = math.cos(angle), math.sin(angle)
            vertices = [
                [*self.at(x + r * (u * co - v * si), 0.25), self.ref + z + r * (u * si + v * co)]
                for u, v in (
                    (0.74 if clock else 0.1, -0.032),
                    (0.95, -0.032),
                    (0.95, 0.032),
                    (0.74 if clock else 0.1, 0.032),
                )
            ]
            ic.quad(self.p.trim, vertices, GOLD if clock else STONE)
        if clock:
            self.box(x, 0.27, 0.048, 0.035, z, z + r * 0.65, GOLD)
            self.box(x + r * 0.2, 0.27, r * 0.46, 0.035, z - 0.026, z + 0.026, GOLD)
        else:
            ic.disc(self.p.trim, c + self.out * 0.1, self.out, self.axis, self.ref + z, r * 0.2, STONE, 12)
        self.p.count("temple_clocks" if clock else "rose_windows")

    def arch(self, x, w, low, high, role, depth=0.16):
        """Raised arch ring with intrados, recessed glazing or timber leaves and side jambs."""
        door = role == "door"
        thick = min(w * 0.105, 0.24 if door else 0.15)
        rise = min((high - low) * 0.45, w * {"segment": 0.18, "lancet": 0.86}.get(role, 0.5))
        spring = high - rise
        paint = STONE
        back = 0.045
        for s in (-1, 1):
            self.box(x + s * (w + thick) / 2, depth / 2, thick, depth, low, spring, paint)
            if door:
                self.box(
                    x + s * (w + thick) / 2,
                    depth / 2,
                    thick + 0.16,
                    depth + 0.16,
                    spring - 0.15,
                    spring + 0.04,
                    paint,
                )

        def arc(t, r, d):
            y = (1 - abs(math.cos(t))) ** 0.72 if role == "lancet" else math.sin(t)
            return [*self.at(x + (w * 0.5 + r) * math.cos(t), d), self.ref + spring + (rise + r) * y]

        angles = np.linspace(0, math.pi, 11 if door or w > 2 else 7)
        for a, b in zip(angles, angles[1:]):
            ic.quad(
                self.p.trim, [arc(a, 0, depth), arc(a, thick, depth), arc(b, thick, depth), arc(b, 0, depth)], paint
            )
            ic.quad(
                self.p.trim,
                [arc(a, 0, back), arc(a, 0, depth), arc(b, 0, depth), arc(b, 0, back)],
                paint * 0.65,
                True,
            )
            ic.quad(
                self.p.trim,
                [
                    arc(a, 0, back),
                    arc(b, 0, back),
                    [*self.at(x + w * 0.5 * math.cos(b), back), self.ref + spring - 0.02],
                    [*self.at(x + w * 0.5 * math.cos(a), back), self.ref + spring - 0.02],
                ],
                IRON if door else GLASS,
            )
        left, right = self.at(x - w / 2, back), self.at(x + w / 2, back)
        ic.quad(
            self.p.trim if door else self.p.glass,
            [
                [*left, self.ref + low],
                [*right, self.ref + low],
                [*right, self.ref + spring],
                [*left, self.ref + spring],
            ],
            IRON if door else GLASS,
        )
        if door:
            for s in (-1, 1):
                h = min(spring - low, 3)
                self.box(x + s * w * 0.21, 0.08, w * 0.407, 0.06, low, low + h, WOOD)
                for z in (0.24, 0.72):
                    self.box(
                        x + s * w * 0.21,
                        0.12,
                        w * 0.31,
                        0.04,
                        low + h * (z - 0.18),
                        low + h * (z + 0.18),
                        WOOD * 0.63,
                    )
                self.box(x + s * 0.08, 0.155, 0.044, 0.04, low + h * 0.42, low + h * 0.53, GOLD)
            self.p.count("portals")
        else:
            self.box(x, 0.12, w + 0.36, 0.31, low - 0.11, low, STONE)
            for u in (-0.26, 0, 0.26) if w > 1.6 else (0,):
                self.box(x + w * u, 0.081, 0.045, 0.055, low, spring + rise * (1 - abs(2 * u)) * 0.96, IRON)
            for z in np.linspace(low, spring, 5)[1:]:
                self.box(x, 0.085, w, 0.04, z - 0.019, z + 0.019, IRON)
            self.p.count("temple_windows")


def _paving(wall, area, hf, depth, half):
    # Keep joints in the close-range mesh and clip all courses to actual site obstacles.
    for j in range(math.ceil(depth / 0.94)):
        y = j * 0.94
        for i in range(math.ceil(half * 2 / 1.35)):
            x = -half + i * 1.35
            tile = Polygon(
                [wall.at(u, v) for u, v in ((x, y), (x, y + 0.929), (x + 1.338, y + 0.929), (x + 1.338, y))]
            )
            for patch in layers.polygons_of(tile.intersection(area)):
                if patch.area < 0.025:
                    continue
                xy, idx = layers.triangulate(patch)
                z = hf.sample(xy[:, 0], xy[:, 1]) + 0.062
                wall.p.trim.add(
                    np.column_stack([xy, z]),
                    [0, 0, 1],
                    idx,
                    None,
                    np.array([0.41, 0.38, 0.34]) * (0.94 + 0.025 * ((i * 17 + j * 7) % 5)),
                )
                wall.p.count("court_pavers")


def approach(wall, poly, tags, marks, context, details):
    """Return supported step height and available projection. Never assume an empty parcel."""
    if context is None:
        return 0, 0.13
    free, paths, _ = context.space(poly)
    if details:
        garden(wall, poly, context, tags)
    m = wall.length / 2
    mode = tags.get("mapgen:forecourt")
    half = min(m, 10)
    depth = {"court": 10, "garden": 7, "apron": 3}.get(mode, 2)

    def strip(x, w, lo, hi):
        return Polygon([wall.at(u, v) for u, v in ((x - w, lo), (x + w, lo), (x + w, hi), (x - w, hi))])

    court = strip(0, half, 0, depth).intersection(free).difference(poly)
    connected = [
        g for g in layers.polygons_of(court) if g.distance(Point(wall.mid)) < 0.25 or g.distance(poly) < 0.05
    ]
    court = shapely.union_all(connected)
    clear = free.difference(paths)
    if details and mode and court.area > 1:
        _paving(wall, court, context.hf, depth, half)

    def ground(c):
        return float(context.hf.sample(*c))

    if details and tags.get("mapgen:benches") == "yes":
        for sign in (-1, 1):
            spot = wall.at(sign * m * 0.74, 0.74)
            if clear.covers(strip(sign * m * 0.74, 0.94, 0.35, 1.13)):
                _prop(wall.p.trim, props.bench(), spot, wall.axis, ground(spot) + 0.065)
                wall.p.count("court_benches")
    if details:
        for j, (role, u, v, a, b) in enumerate(marks):
            if role != "cypress":
                continue
            x = (u + v - 1) * m
            for distance in (1.5, 2.5, 3.65, 4.5):
                spot = wall.at(x, distance)
                bed = Point(spot).buffer(0.51)
                if clear.covers(bed) and not poly.intersects(bed):
                    z = ground(spot)
                    _prop(
                        wall.p.trim, props.tree_cypress(j * 2 + 1, min(9, 5.6 * (b - a))), spot, wall.axis, z + 0.13
                    )
                    ic.lathe(wall.p.trim, spot, z - 0.15, [(0, 0.49), (0.42, 0.49)], 10, STONE)
                    ic.lathe(wall.p.trim, spot, z + 0.275, [(0, 0.43), (0.02, 0.43)], 10, [0.14, 0.12, 0.055])
                    rng = np.random.default_rng(j)
                    for side in (-1, 1):
                        shrub = spot + wall.axis * side * 0.83
                        bulb = Point(shrub).buffer(0.46)
                        if clear.covers(bulb) and not poly.intersects(bulb):
                            props.blob(wall.p.trim, [*shrub, z + 0.46], [0.46, 0.46, 0.53], rng, [0.13, 0.23, 0.04])
                    wall.p.count("court_cypresses")
                    break
    reach = next((d for d in (1.4, 1, 0.6, 0.3) if clear.covers(strip(0, half, 0.01, d))), 0.13)
    steps = int(tags.get("mapgen:steps", "0")) if tags.get("mapgen:steps") in ("1", "2", "3", "4", "5") else 0
    wide = half * 0.96 if tags.get("mapgen:porch") == "arcade" else min(half * 0.64, 2.65)
    rise = 0
    if steps:
        for d in (reach, 0.35, 0.12):
            pad = strip(0, wide, 0.01, d + steps * 0.32)
            if not clear.covers(pad):
                continue
            levels = [ground(np.asarray(v)) - wall.ref for v in pad.exterior.coords]
            if max(levels) - min(levels) > 0.25 or abs(max(levels)) > 0.35:
                continue
            rise = max(0.08, max(levels) + 0.055) + steps * 0.155
            for j in range(steps):
                run = d + (steps - j) * 0.32
                wall.box(
                    0,
                    run / 2,
                    wide * 2,
                    run,
                    min(levels) - 0.14,
                    rise - (steps - 1 - j) * 0.155,
                    STONE * (0.67 + j * 0.05),
                    True,
                )
            wall.p.count("temple_steps", steps)
            reach = d
            break
    return rise, reach


def crowns(wall, poly, marks, eave, top, cap, colour, tags, muslim, context):
    towers = [r for r in marks if r[0] == "tower"]
    tips = [r for r in marks if r[0] == "finial"]
    h = layers.parse_length(tags.get("tower:height"))
    if not (h and top - wall.ref + 2 < h <= 300) or len(tips) != len(towers):
        return
    for (_, u, v, a, b), tip in zip(towers[:2], tips):
        if tip[4] <= 0 or tip[4] <= b * 0.85:
            continue
        half = min(5, (v - u) * wall.length / 2)
        if half < 0.48:
            continue
        offset = np.clip(
            (u + v - 1) * wall.length / 2, -wall.length / 2 + half + 0.05, wall.length / 2 - half - 0.05
        )
        shoulder = wall.ref + np.clip(h * b / tip[4], top - wall.ref + 1, h - 1.6)
        z = wall.ref + h
        p = wall.p
        if muslim:
            spot = wall.at(offset, -half)
            if context:
                free, paths, _ = context.space(poly)
                for d in (2.7, 1.6):
                    target = wall.at((u + v - 1) * wall.length / 2, d)
                    if free.difference(paths).covers(Point(target).buffer(half)):
                        spot = target
                        break
            ic.lathe(
                p.solid,
                spot,
                wall.ref - 0.28,
                [(0, half * 0.83), (shoulder - wall.ref + 0.28, half * 0.83)],
                8,
                colour,
            )
            ic.lathe(p.solid, spot, shoulder, [(0, half), (1, half), (z - shoulder, 0.02)], 10, cap)
            p.count("minarets")
        else:
            centre = wall.at(offset, -half)
            footprint = ic.square(centre, wall.axis, half)
            if not poly.buffer(0.02).covers(footprint):
                continue
            p.towers.append((footprint, eave, shoulder))
            ic.flat_cap(p.solid, footprint, shoulder, cap)
            for level in [eave + 0.25, shoulder - 0.1]:
                ic.ledge(p.trim, footprint, level, 0.16, 0.24, STONE)
            ic.openings(
                p.trim,
                footprint,
                shoulder - min(half * 1.75, shoulder - eave - 0.45),
                shoulder - 0.55,
                ic.DARK,
                per_side=2,
            )
            shaft = z - shoulder - 1.5
            if shaft > 1:
                ic.lathe(
                    p.solid,
                    centre,
                    shoulder,
                    [
                        (0, half),
                        (0.55 * shaft, half * 0.58),
                        (0.75 * shaft, half * 0.58),
                        (0.77 * shaft, half * 0.68),
                        (shaft, 0.02),
                    ],
                    8,
                    cap,
                )
                ic.cross(p.metal, centre, z - 1.5, 1.5, IRON, wall.axis)
                for k in range(8):
                    n = np.array([math.cos((k + 0.5) * math.pi / 4), math.sin((k + 0.5) * math.pi / 4)])
                    ic.arch_opening(
                        p.trim,
                        centre + n * (half * 0.58 * math.cos(math.pi / 8)),
                        n,
                        [-n[1], n[0]],
                        shoulder + 0.56 * shaft,
                        0.58,
                        0.17 * shaft,
                        IRON,
                    )
                for s in (-1, 1):
                    for t in (-1, 1):
                        q = centre + (s * wall.axis + t * wall.out) * (half - 0.28)
                        ic.lathe(p.trim, q, shoulder, [(0, 0.29), (1.65, 0.02)], 5, cap)
            p.count("bell_towers")


def frontage(wall, marks, tags, height, rise, reach, colour, cap):
    """Opening measurements on the photographed plane. Fittings and depths are estimates."""
    length = wall.length
    porch = tags.get("mapgen:porch")
    doors = [(u, v) for role, u, v, a, b in marks if role == "door"]
    for role, u, v, a, b in marks:
        x, width = (u + v - 1) * length / 2, (v - u) * length
        low, high = max(0, a) * height, min(b, 1) * height
        if role in ("tower", "finial", "cypress") or width < 0.24 or high - low < 0.3 or not 0 <= u < v <= 1:
            continue
        if role in ("clock", "rose"):
            wall.radial(x, (high + low) * 0.5, min(width, high - low) * 0.5, role == "clock")
        elif role == "door":
            if high < rise + 0.9:
                continue
            wall.arch(x, width, rise, high, role, reach)
            if porch == "pediment":
                wall.box(x, 0.3, width + 0.85, 0.62, high - 0.15, high + 0.13, STONE)
                ic.arch_opening(
                    wall.p.trim,
                    wall.at(x, 0.21),
                    wall.out,
                    wall.axis,
                    wall.ref + high - 0.03,
                    width + 0.35,
                    width * 0.39,
                    STONE,
                )
                wall.box(x, 0.68, 0.07, 1.36, high + 0.06, high + 0.13, IRON)
                ic.lathe(
                    wall.p.trim,
                    wall.at(x, 1.3),
                    wall.ref + high - 0.67,
                    [(0, 0.04), (0.11, 0.17), (0.54, 0.21), (0.69, 0.025)],
                    6,
                    IRON,
                )
        else:
            wall.arch(x, width, low, high, role)
    if porch in ("arcade", "loggia") and doors:
        tint = colour if porch == "arcade" else [0.42, 0.132, 0.06]
        edge = 0.5 if porch == "arcade" else 0.36
        for left, right in zip([0.5 - edge] + [v for u, v in doors], [u for u, v in doors] + [0.5 + edge]):
            if right - left > 0.022:
                x = ((left + right) / 2 - 0.5) * length
                w = (right - left) * length - 0.12
                wall.box(x, reach * 0.46, w, reach * 0.92, 0, height * 0.47, tint, True)
                wall.box(
                    x, reach * 0.47, w + 0.05, reach * 0.95, 0, height * 0.065, cap if porch == "arcade" else STONE
                )
        if porch == "arcade":
            wall.box(0, reach * 0.43, length * 2 * edge, 0.86 * reach, height * 0.47, height * 0.49, STONE)
        if porch == "loggia":
            wall.box(0, 0.01, length * 0.72, 0.024, 0, height * 0.83, tint)
            wall.box(0, reach * 0.5, length * 0.75, reach, height * 0.81, height * 0.86, STONE, True)
    if porch == "arcade":
        # Vertical trim follows the masonry between the openings.
        for s in (-1, 1):
            wall.box(s * length * 0.177, 0.23, 0.29, 0.47, 0.12, height, STONE)
        for x in (-0.49, -0.325, -0.175, 0.175, 0.325, 0.49):
            wall.box(x * length, 0.14, 0.35, 0.34, 0, height, colour)
            ic.lathe(wall.p.trim, wall.at(x * length, 0.1), wall.ref + height, [(0, 0.32), (1.8, 0.03)], 6, cap)
    wall.p.count("surveyed_fronts")


def returns(p, rows, ref, height, tags, colour, cap, clear):
    """Extrapolate secondary elevations only on unobstructed edges."""
    style = tags.get("mapgen:porch")
    for row in rows[:9]:
        wall = Wall(p, row, ref)
        length = wall.length
        if style == "pediment":
            if row is not rows[0]:
                wall.box(0, 0.075, length, 0.15, 0.1, 0.38, WOOD)
            for y in (0.38, 0.87):
                wall.box(0, 0.08, length, 0.2, height * y, height * y + 0.16, STONE)
        wall.box(0, 0.085, length, 0.22, height - 0.13, height, IRON if style == "loggia" else STONE)
        if row is rows[0] or length < 4:
            continue
        count = min(9, max(1, round(length / 5.2)))
        for j in range(count):
            x = length * ((j + 0.5) / count - 0.5)
            if clear is not None and not clear.covers(Point(wall.at(x, 0.3))):
                continue
            if style == "pediment":
                wall.arch(x, 1.65, height * 0.15, height * 0.32, "segment")
                wall.arch(x, 1.75, height * 0.46, height * 0.81, "arched")
            elif style == "arcade":
                wall.arch(x, 1.55, height * 0.58, height * 0.88, "arched")
                wall.arch(x, 1.35, height * 0.17, height * 0.39, "arched")
                wall.box(x, 0.31, length / count, 0.65, height * 0.47, height * 0.49, cap)
                edge = x - length / count * 0.44
                for h0, h1 in ((0.08, 0.46), (0.54, 0.90)):
                    wall.box(edge, 0.16, 0.29, 0.32, height * h0, height * h1, colour)
                    wall.box(edge, 0.18, 0.38, 0.36, height * h1, height * h1 + 0.13, STONE)
                wall.box(x - length / count * 0.44, 0.21, 0.33, 0.46, 0, height * 0.46, colour)
            elif style == "loggia" and row[4] @ rows[0][4] < 0.45:
                wall.box(x, 0.04, 0.95, 0.11, height * 0.48, height * 0.71, GLASS)
                wall.box(x, 0.1, 1, 0.16, height * 0.46, height * 0.48, STONE)
            p.count("estimated_side_bays")


def garden(wall, poly, context, tags):
    """A surveyed adjoining lawn. Keep railings on the mapped edge facing the same street."""
    lawn_id = tags.get("mapgen:lawn_way")
    if not lawn_id:
        return
    for i in context.tree.query(poly, predicate="dwithin", distance=0.6):
        f = context.items[i]
        if str(f.osm_id) != lawn_id or f.tags.get("landuse") != "grass" or f.geom.geom_type != "Polygon":
            continue
        from .temples import faces

        edges = faces(f.geom, wall.out, None)
        if not edges:
            continue
        _, _, length, mid, out, axis = edges[0]
        if length > 55 or length < 5 or out @ wall.out < 0.9:
            continue
        block = []
        for j in context.tree.query(f.geom, predicate="dwithin", distance=2):
            other = context.items[j]
            if other.kind in ("road", "building", "barrier", "tree", "water", "rail"):
                block.append(other.geom.buffer(1.6 if other.kind in ("road", "rail") else 0.28))
        room = f.geom.intersection(context.area).difference(shapely.union_all(block))
        start = mid - out * 0.28 - axis * length / 2
        n = math.ceil(length / 2.6)
        for j in range(n):
            width = length / n
            c = start + axis * (j + 0.5) * width
            if not room.covers(ic.square(c, axis, width / 2 - 0.04, 0.11)):
                continue
            z = float(context.hf.sample(*c))
            layers.add_oriented_box(wall.p.trim, c, axis, width / 2, 0.09, z - 0.18, z + 0.26, STONE)
            for high in (0.32, 1.18):
                layers.add_oriented_box(wall.p.trim, c, axis, width / 2, 0.04, z + high, z + high + 0.06, IRON)
            for k in range(10):
                a = c + axis * (k / 10 - 0.5) * width
                l, r = a - axis * 0.025, a + axis * 0.025
                ic.quad(wall.p.trim, [[*l, z + 0.24], [*r, z + 0.24], [*r, z + 1.27], [*l, z + 1.27]], IRON, True)
            wall.p.count("garden_railings")
        for j in range(3):
            c = mid + axis * length * (j - 1) * 0.26 - out * (6 + j % 2 * 4)
            if room.covers(Point(c).buffer(2)):
                z = float(context.hf.sample(*c))
                rng = np.random.default_rng(j)
                props.tube(wall.p.trim, [[*c, z - 0.15], [*c, z + 3]], [0.15, 0.105], 6, props.BARK)
                for k in range(5):
                    offset = np.array([math.cos(k * 1.6), math.sin(k * 1.6)]) if k else np.zeros(2)
                    props.blob(
                        wall.p.trim,
                        [*(c + offset), z + (3.6 if k else 4.95)],
                        [1.42, 1.35, 1.64],
                        rng,
                        [0.1, 0.23, 0.054],
                        lump=0.21,
                        sphere=props._icosphere(0),
                    )
                wall.p.count("garden_trees")
