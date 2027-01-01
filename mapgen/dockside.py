"""Detalles de terminal y casco. Coordenadas locales en metros, Z hacia arriba."""

import itertools

import numpy as np
import shapely

from . import harbour_art as art


def shell(mesh, a, b, level, boot, hull, u0, u1, ultra, draft=1., wear=None):
    # Cada extremo se describe por centro de sección, semimanga, altura y estación.
    bands = [(-draft, 0.69), (0.0, 0.83), (0.4, 0.87), (0.65, 0.96), (1.0, 1.0)]
    if ultra:
        bands.insert(3, (0.33, 0.92))

    def skin(section):
        center, offset, height, station = section
        # Menos abanico en el tramo paralelo. La sección superior calza con la cubierta.
        taper = 0.25 + 0.75 * abs(2 * station - 1) ** 2
        return [
            np.r_[center + offset * (1 - (1 - width) * taper), level + t if i < 3 else level + 0.4 + t * (height - level - 0.4)]
            for i, (t, width) in enumerate(bands)
        ]

    left, right = skin(a), skin(b)
    for i in range(len(left) - 1):
        pts = np.array([left[i], right[i], right[i + 1], left[i + 1]])
        n = np.cross(pts[1] - pts[0], pts[3] - pts[0])
        n /= max(1e-10, np.linalg.norm(n))
        uv = np.column_stack(([u0, u1, u1, u0], pts[:, 2] / art.PAINT_TILE_M))
        shade = [0.74, 0.88, 0.91, 0.96, 1.0, 1.0]
        colours = np.asarray(boot if i < 2 else hull) * np.array([shade[i]] * 2 + [shade[i + 1]] * 2)[:, None]
        if wear is not None and i >= 2:
            # Desconchones en la salida de los cabos y banda de roce de las defensas.
            # Los extremos se comparten entre paneles. Solo cambia COLOR_0 en obra muerta.
            rub, runoff = wear
            t = np.array([0. if i == 2 else bands[i][0]] * 2 + [bands[i+1][0]] * 2)
            colours *= 1. - (.54 * rub * (4. * t * (1.-t)))[:, None]
            oxide = (runoff * t**2)[:, None]
            colours = colours * (1. - oxide) + oxide * np.array([.22, .054, .014])
        mesh.add(pts, n, [0, 1, 2, 0, 2, 3], uv, colours)


def bridge_windows(mesh, center, ax, half_l, half_w, base, floors, colour):
    side = np.array([-ax[1], ax[0]])
    for n in range(floors + 1):
        bridge = n == floors
        l, w = (half_l * 0.55, half_w * 0.9) if bridge else (half_l, half_w)
        mid = center + ax * half_l * 0.35 if bridge else center
        z = base + n * 2.8
        for s in (-1, 1):
            for direction, normal, reach, depth in ((ax, side, l, w), (side, ax, w, l)):
                for d in np.linspace(-reach, reach, max(3, int(reach * 1.1) + 1)):
                    p = mid + direction * d + s * normal * (depth + 0.06)
                    art.box(mesh, p, direction, 0.095 if bridge else 0.28, 0.036, z + 0.95, z + 2.25, colour)


def crane(mesh, p, sea, along, gauge, span, z, boom, trolley, dark, white, yellow, ultra):
    # Rieles y bogies, pasarela con baranda, cables de izaje y spreader.
    for a in (0.0, gauge):
        foot = p - sea * a
        art.box(mesh, foot, along, span + 5.0, 0.13, z + 0.01, z + 0.11, dark)
        for b in (-span, span):
            for k in (-2.35, -0.8, 0.8, 2.35):
                art.box(mesh, foot + along * (b + k), along, 0.5, 1.08, z + 0.12, z + 0.82, dark)
    for s in (-1, 1):
        for t in (-1, 1):
            q = trolley + along * s * 1.1
            art.beam(mesh, [*(q + sea * t * 2.5), boom - 1], [*(q + sea * t * 5.45), boom - 13], 0.079, dark)
    art.box(mesh, trolley, sea, 6.03, 1.19, boom - 13.65, boom - 13, yellow)
    art.box(mesh, trolley, sea, 2.1, 0.72, boom - 13, boom - 12.68, dark)
    # Celosía entre las vigas de la pluma y balizas de contraste en ambos extremos.
    for side in (-1, 1):
        line = p + along * side * 4.08
        for j in range(12):
            a, b = line + sea * (j*7.8 - 44), line + sea * ((j+1)*7.8 - 44)
            rise = 1.05 if j % 2 else -1.05
            art.beam(mesh, [*a, boom + 1.2 - rise], [*b, boom + 1.2 + rise], .16, white)
        for d in (-42., 48.):
            art.box(mesh, line + sea * d, sea, .8, .12, boom + .25, boom + 2.1, yellow)
    walkway = p + along * 4.55
    art.box(mesh, walkway, sea, 48.0, 0.56, boom + 0.58, boom + 0.74, white)
    art.box(mesh, walkway + along * 0.49, sea, 48.0, 0.055, boom + 1.76, boom + 1.86, yellow)
    for d in np.linspace(-48, 48, 33 if ultra else 17):
        art.box(mesh, walkway + along * 0.49 + sea * d, sea, 0.045, 0.045, boom + 0.73, boom + 1.8, yellow)
    if ultra:
        ladder = p - along * (span + 0.92)
        for off in (-0.38, 0.38):
            art.box(mesh, ladder + sea * off, sea, 0.055, 0.055, z + 1.5, boom, white)
        for h in np.arange(z + 1.7, boom, 0.42):
            art.box(mesh, ladder, sea, 0.39, 0.055, h, h + 0.055, white)


def berth(mesh, edge, sea, z, water, paint, ground=None, area=None, blocked=None):
    """Sólo en el frente de atraque, con defensas a la cota local de agua."""
    tangent = np.array([-sea[1], sea[0]])
    black = art.tint((0.09, 0.10, 0.11), paint)
    yellow = art.tint((0.96, 0.68, 0.13), paint)
    for d in range(-40, 41, 10):
        q = edge + tangent * d
        if not shapely.contains_xy(water, *(q + sea * 0.5)) or shapely.contains_xy(water, *(q - sea * 1.4)):
            continue
        if area is not None and not shapely.contains_xy(area, *q):
            continue
        if blocked is not None and blocked.intersects(footprint(q - sea * .87, tangent, .84, .64)):
            continue
        if ground is not None:
            z = float(ground((q - sea * 1.25)[None, :])[0])
        art.box(mesh, q + sea * 0.23, tangent, 1.1, 0.29, z - 1.85, z - 0.12, black)
        art.box(mesh, q - sea * 0.87, tangent, 0.42, 0.32, z, z + 0.14, black)
        art.box(mesh, q - sea * 0.87, tangent, 0.18, 0.19, z + 0.14, z + 0.59, yellow)
        art.box(mesh, q - sea * 0.87, tangent, 0.32, 0.22, z + 0.59, z + 0.7, yellow)


def refine_cranes(cranes, image, rect, water, terminals):
    """Busca dos vigas paralelas claras o de color sobre el agua. Sin contraste conserva el eje OSM."""
    if image is None or not cranes:
        return cranes
    x0, y0, x1, y1 = rect
    h, w = image.shape[:2]
    out = []
    for at, seaward in cranes:
        sea = np.asarray(seaward)
        along = np.array([-sea[1], sea[0]])
        shifts = np.arange(-19.0, 20.0)
        across = shifts[:, None, None] + np.array([-8.0, -3.0, 0.0, 3.0, 8.0])[None, :, None]
        ahead = np.arange(12.0, 44.0, 2.0)[None, None, :]
        coords = np.asarray(at) + across[..., None] * along + ahead[..., None] * sea
        x = ((coords[..., 0] - x0) * w / (x1 - x0)).astype(int)
        y = ((y1 - coords[..., 1]) * h / (y1 - y0)).astype(int)
        valid = ((x >= 0) & (y >= 0) & (x < w) & (y < h)).all(axis=(1, 2))
        samples = image[y.clip(0, h - 1), x.clip(0, w - 1), :3].astype(float)
        # Dos franjas longitudinales distintas tanto del centro como de los costados.
        background = samples[:, [0, 2, 4]].mean(axis=1)
        contrast = np.linalg.norm(samples[:, [1, 3]] - background[:, None], axis=-1)
        score = np.minimum(contrast[:, 0], contrast[:, 1])
        for k in np.argsort(-np.median(score, axis=1)):
            if not valid[k] or np.median(score[k]) < 58 or (score[k] > 45).mean() < 0.7:
                continue
            q = np.asarray(at) + along * shifts[k]
            if shapely.contains_xy(water, *(q + sea * 15)) and any(
                shapely.contains_xy(t, *(q - sea * 4)) and shapely.contains_xy(t, *(q - sea * 33)) for t in terminals
            ):
                at = tuple(q)
                break
        out.append((at, seaward))
    return out


def yard_gear(mesh, stacks, terminals, blocked, ground, paint, reservations=None):
    """Reserva la huella completa antes de agregar maquinaria en los pasillos del patio."""
    from shapely.geometry import Polygon

    def footprint(c, u, v, a, b):
        return Polygon([c + u * x + v * y for x, y in ((-a, -b), (a, -b), (a, b), (-a, b))])

    def vec(axis):
        return np.asarray(axis), np.array([-axis[1], axis[0]])

    if not terminals or not stacks:
        return {}
    occupied = shapely.STRtree([footprint(np.array(c), *vec(axis), 6.15, 1.26) for c, axis, _, _ in stacks])
    placed = [] if reservations is None else reservations
    counts = {}
    yellow, dark, white, glass = [
        art.tint(rgb, paint) for rgb in ((0.94, 0.59, 0.06), (0.11, 0.12, 0.13), (0.87, 0.87, 0.84), (0.16, 0.25, 0.32))
    ]
    for center, axis, _, _ in stacks[:: max(1, len(stacks) // 180)]:
        if len(placed) >= min(18, 1 + len(stacks) // 16):
            break
        u, v = vec(axis)
        c = np.asarray(center) + v * 4.5
        kind = ("tractor", "tower", "forklift")[len(placed) % 3]
        length = {"tractor": 8.6, "tower": 1.45, "forklift": 3.8}[kind]
        area = footprint(c, u, v, length, 1.65)
        if (
            not any(t.covers(area) for t in terminals)
            or blocked.intersects(area)
            or len(occupied.query(area, predicate="intersects"))
            or any(a.distance(area) < 12 for a in placed)
        ):
            continue
        heights = ground(np.asarray(area.exterior.coords))
        if np.ptp(heights) > 0.35:
            continue
        z = float(ground(c[None, :])[0])
        placed.append(area)
        counts[kind] = counts.get(kind, 0) + 1

        def box(x, y, l, w, lo, hi, col, c=c, u=u, v=v, z=z):
            art.box(mesh, c + u * x + v * y, u, l, w, z + lo, z + hi, col)

        if kind == "tower":
            box(0, 0, 0.59, 0.59, 0, 0.9, dark)
            box(0, 0, 0.18, 0.18, 0.9, 24, white)
            box(0, 0, 1.3, 1.3, 23.5, 24, dark)
            for j in (-1, 0, 1):
                for s in (-1, 1):
                    box(j * 0.88, s * 1.1, 0.39, 0.28, 23.2, 23.62, white)
            continue
        truck = kind == "tractor"
        cab = 6.4 if truck else -0.65
        box(0, 0, 7.9 if truck else 1.95, 1.12, 0.68, 1.18, dark if truck else yellow)
        box(cab, 0, 1.29, 1.13, 1.18, 2.12, white if truck else yellow)
        box(cab, 0, 1.18, 1.06, 2.12, 3.17, glass)
        box(cab, 0, 1.24, 1.11, 3.17, 3.31, white if truck else yellow)
        for x in (-6.8, -5.5, 3.6, 6.8) if truck else (-1.22, 1.18):
            for s in (-1, 1):
                for r, b, colour in ((0.53, 1.13, dark), (0.28, 1.32, white)):
                    angles = np.linspace(0, np.pi * 2, 13)
                    rim = [np.r_[c + u * (x + r * np.cos(t)) + v * s * b, z + 0.53 + r * np.sin(t)] for t in angles]
                    for a, d in itertools.pairwise(rim):
                        off = np.r_[v * s * 0.21, 0]
                        mesh.add(
                            [a, d, d - off, a - off],
                            (a + d - 2 * np.r_[c + u * x + v * s * b, z + 0.53]) / (2 * r),
                            [0, 1, 2, 0, 2, 3] if s > 0 else [0, 2, 1, 0, 3, 2],
                            colors=colour,
                        )
                    mesh.add(
                        rim[:-1],
                        np.r_[v * s, 0],
                        [n for i in range(1, 11) for n in ((0, i, i + 1) if s < 0 else (0, i + 1, i))],
                        colors=colour,
                    )
        if truck:
            for s in (-1, 1):
                box(-1.5, s * 0.98, 6.25, 0.12, 1.18, 1.31, yellow)
        else:
            for s in (-1, 1):
                box(2, s * 0.74, 0.11, 0.1, 0.19, 4.25, dark)
                box(2.85, s * 0.74, 0.85, 0.095, 0.18, 0.28, dark)
    return counts


def footprint(centre, axis, length, width):
    """Rectángulo orientado con dimensiones completas en metros."""
    along = np.asarray(axis) * (length / 2)
    across = np.array([-axis[1], axis[0]]) * (width / 2)
    return shapely.Polygon([np.asarray(centre) + i * along + j * across
                            for i, j in ((1, 1), (-1, 1), (-1, -1), (1, -1))])


def crane_supports(at, seaward):
    sea = np.asarray(seaward)
    along = np.array([-sea[1], sea[0]])
    return [footprint(np.asarray(at) - d * sea + b * along, along, 6.4, 2.0)
            for d in (3, 33) for b in (-9, 9)]


def inside_map(cranes, area, water):
    """La pluma puede volar sobre el agua. Los cuatro carros deben quedar en tierra."""
    return [(p, u) for p, u in cranes
            if area.covers(footprint(p, u, 98, 25))
            and all(water.disjoint(g) for g in crane_supports(p, u))]


def vessel_kind(kind, length, beam, colours):
    """Variantes de silueta según proporciones y homogeneidad de cubierta. No identifica naves."""
    if kind not in ("small", "bulk", "cargo"):
        return kind
    bright = np.mean(colours.min(axis=1) > 0.69)
    slender = length / max(beam, 1.0)
    if kind == "small":
        if bright > 0.5 and length >= 11:
            return "yacht"
        if slender < 3.0 and length >= 14:
            return "tug"
        if length > 18:
            return "fishing"
    if kind == "bulk" and length > 150 and bright > 0.58 and slender > 4:
        return "cruise"
    if kind == "bulk" and length > 110 and slender < 6.5:
        red = (colours[:, 0] > colours[:, 1] * 1.42) & (colours[:, 0] > colours[:, 2] * 1.4)
        if red.mean() > 0.63:
            return "tanker"
    return kind


def passenger(mesh, c, ax, length, beam, z, paint, cruise):
    side = np.array([-ax[1], ax[0]])
    white, glass, orange = [art.tint(col, paint) for col in ((0.93, 0.93, 0.92), (0.09, 0.16, 0.21), (0.94, 0.39, 0.07))]
    floors, rise = (7, 2.85) if cruise else (2, 1.85)
    for i in range(floors):
        l = length * ((0.36 - 0.014 * i) if cruise else (0.245 - 0.072 * i))
        w = beam * (0.38 - 0.018 * i)
        center = c - ax * length * 0.055
        deck = z + i * rise
        art.box(mesh, center, ax, l, w, deck, deck + rise, white)
        art.box(mesh, center, ax, l + 0.04, w + 0.04, deck + rise * 0.38, deck + rise * 0.84, glass)
        art.box(mesh, center, ax, l + 0.14, w + 0.16, deck + rise * 0.92, deck + rise, white)
        for s in (-1, 1):
            for d in np.linspace(-l, l, max(3, int(l * 0.65))):
                art.box(
                    mesh, center + ax * d + side * s * (w + 0.05), ax, 0.09, 0.05, deck + rise * 0.35, deck + rise * 0.86, white
                )
            if cruise and i == 1:
                for d in np.linspace(-l * 0.8, l * 0.8, 8):
                    art.box(
                        mesh,
                        center + ax * d + side * s * beam * 0.42,
                        ax,
                        min(4.0, l / 12),
                        beam * 0.04,
                        deck,
                        deck + 1.85,
                        orange,
                    )
    top = z + floors * rise
    art.box(mesh, c, ax, 0.13, 0.13, top, top + 3.5, white)
    art.box(mesh, c, ax, 0.14, 0.86, top + 3.3, top + 3.6, glass)
    if cruise:
        art.box(mesh, c - ax * length * 0.19, ax, 4, beam * 0.12, top, top + 5, orange)


def pipes(mesh, c, ax, start, end, z, beam, paint):
    side = np.array([-ax[1], ax[0]])
    steel = art.tint((0.72, 0.74, 0.74), paint)
    for k in (-2, -1, 0, 1, 2):
        a, b = (c + ax * d + side * k * 0.51 for d in (start, end))
        art.beam(mesh, [*a, z + 1.2], [*b, z + 1.2], 0.32, steel)
    for d in np.arange(start, end, 7.5):
        art.box(mesh, c + ax * d, ax, 0.14, 1.4, z, z + 1.05, steel)
        for s in (-1, 1):
            art.box(mesh, c + ax * d + side * s * beam * 0.24, ax, 0.74, 0.64, z, z + 0.61, steel)


def yard_gantry(mesh, stacks, yards, blocked, ground, paint):
    """Pórticos de patio sólo si hay dos franjas libres a ambos lados de las pilas."""
    from shapely.geometry import Polygon

    if len(stacks) < 6:
        return 0
    red, black, white = [art.tint(c, paint) for c in ((0.73, 0.16, 0.08), (0.14, 0.14, 0.15), (0.91, 0.91, 0.85))]
    centers = np.array([c for c, *_ in stacks])
    placed = []
    for c, axis, _, _ in stacks[:: max(1, len(stacks) // 240)]:
        u, v = np.asarray(axis), np.array([-axis[1], axis[0]])
        dx, dy = (centers - c) @ u, (centers - c) @ v
        if np.count_nonzero((abs(dx) < 6) & (abs(dy) < 10)) < 4:
            continue
        for shift in (-1.4, 1.4, 0.0):
            mid = np.asarray(c) + shift * v
            rect = Polygon([mid + u * x + v * y for x, y in ((-6, -12), (6, -12), (6, 12), (-6, 12))])
            if (
                any(prev.distance(rect) < 32 for prev in placed)
                or blocked.intersects(rect)
                or not any(t.covers(rect) for t in yards)
            ):
                continue
            if ((abs(dx) < 12.3) & (abs(abs(dy - shift) - 11) < 2.25)).any():
                continue
            z = ground(np.array(rect.exterior.coords))
            if np.ptp(z) > 0.45:
                continue
            base = float(np.mean(z))
            for sign in (-1, 1):
                rail = mid + v * sign * 11
                art.box(mesh, rail, u, 5.9, 0.72, base, base + 1.4, black)
                for a in (-4.5, 4.5):
                    art.box(mesh, rail + a * u, u, 0.56, 0.58, base + 1.4, base + 16, red)
                    art.box(mesh, mid + a * u, u, 0.64, 11.9, base + 16, base + 17.3, red)
            art.box(mesh, mid, u, 5, 1.4, base + 17.3, base + 18.7, white)
            for a in (-4, 4):
                art.box(mesh, mid + a * u, u, 0.06, 0.06, base + 13.6, base + 17.3, black)
            art.box(mesh, mid, u, 5.9, 1.1, base + 13, base + 13.6, red)
            placed.append(rect)
            break
        if len(placed) >= 8:
            break
    return len(placed)


def distant_crane(mesh, at, seaward, z, colour):
    """Silueta STS con la misma trocha, alcance y altura que el modelo detallado."""
    sea = np.asarray(seaward)
    along = np.array([-sea[1], sea[0]])
    p = np.asarray(at) - 3 * sea
    apex = [*(p - sea * 13.5), z + 64]
    for a in (0., 30.):
        center = p - a * sea
        for b in (-9., 9.):
            art.box(mesh, center + along*b, sea, 1, 1, z, z + 40, colour)
        art.box(mesh, center, along, 10, 1, z + 38, z + 40, colour)
        art.beam(mesh, [*center, z + 40], apex, 1.4, colour)
    art.box(mesh, p + 3 * sea, sea, 47, 4, z + 40, z + 43, colour)
    art.beam(mesh, apex, [*(p + 49 * sea), z + 43], .5, colour)
