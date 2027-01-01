"""Familias de reparto, carga y dos ruedas. Metros, +X hacia delante."""

import math

import numpy as np

from . import vehicles as v
from .coachwork import panel, wheel
from .gltf import MeshBuilder


def tube(mesh, path, radii, sides, colour, cap=False):
    """Mantiene el marco incluso donde la tangente cruza la vertical."""
    points = np.array(path, float)
    closed = np.allclose(points[0], points[-1])
    if closed:
        points = points[:-1]
    tangents = np.roll(points, -1, axis=0) - np.roll(points, 1, axis=0) if closed else np.gradient(points, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1)[:, None]
    angles = np.arange(sides) * math.tau / sides
    a = np.eye(3)[np.argmin(np.abs(tangents[0]))] if not closed else np.cross(tangents[0], tangents[1])
    positions, normals, idx = [], [], []
    for i, (p, t, r) in enumerate(zip(points, tangents, np.broadcast_to(radii, (len(points),)))):
        a = a - (a @ t) * t
        a /= np.linalg.norm(a)
        ring = np.outer(np.cos(angles), a) + np.outer(np.sin(angles), np.cross(t, a))
        positions.append(p + r * ring)
        normals.append(ring)
        if closed or i + 1 < len(points):
            first = i * sides
            nxt = ((i + 1) % len(points)) * sides
            for j in range(sides):
                k = (j + 1) % sides
                idx.extend([first + j, first + k, nxt + j, first + k, nxt + k, nxt + j])
    mesh.add(np.vstack(positions), np.vstack(normals), idx, None, colour)
    if cap:
        v._face(mesh, positions[0], -tangents[0], colour)
        v._face(mesh, positions[-1], tangents[-1], colour)


def span(side, a, b):
    return sorted((side * a, side * b))


def distant_semi(paint, cargo, low):
    body, glass = MeshBuilder(), MeshBuilder()
    v._prism(body, [(5.65, 1.06), (8.2, 1.06), (8.2, 2), (7.95, 3.5), (7.5, 3.85), (5.65, 3.85)], -1.22, 1.22, paint)
    v._box(body, -8.2, 5.25, -1.275, 1.275, 1.32, 4, cargo)
    v._box(body, -8, 8, -0.61, 0.61, 0.68, 1.32, v.TRIM)
    v._edge_panel(glass, (8.2, 2), (7.95, 3.5), 0.04, 0.78, -1.1, 1.1, v.GLASS)
    for s in (-1, 1):
        v._side(glass, [(6.67, 2.08), (8.1, 2.08), (7.91, 3.17), (6.67, 3.17)], s * 1.225, s, v.GLASS)
        v._end(glass, 8.21, *span(s, 0.68, 1.13), 1.15, 1.4, 1, v.HEADLIGHT)
        v._end(glass, -8.21, *span(s, 0.78, 1.19), 1.4, 1.58, -1, v.TAILLIGHT)
    # Un perfil transversal por eje, el interior queda bajo el bastidor.
    for x in SEMI_AXLES:
        n = 6 if low else 8
        profile = [(x + 0.5 * math.cos(t), 0.5 + 0.5 * math.sin(t)) for t in np.arange(n) * math.tau / n - math.pi / 2]
        v._prism(body, profile, -1.19, 1.19, v.TYRE)
        if not low:
            for s in (-1, 1):
                v._side(body, [(x + 0.6 * (a - x), 0.5 + 0.6 * (z - 0.5)) for a, z in profile], s * 1.2, s, v.RIM)
    return {"paint": body, "glass": glass}


SEMI_AXLES = (6.9, 3.3, -4.15, -5.48, -6.81)


def commercial(kind, paint, cargo, detail, curb, touring=False):
    if detail in ("low", "full"):
        return distant_semi(paint, cargo, detail == "low")
    ultra = detail == "ultra"
    van, semi = kind == "van", kind == "semi"
    h, w = (a / 2 for a in v.SIZES[kind])
    body, glass, dark, metal, front, rear = (MeshBuilder() for _ in range(6))
    # Pie de parabrisas, marco superior, mampara, eje y radio.
    if van:
        nose, belt, top, back, r, axles = 1.94, 1.16, 2.4, 0.32, 0.34, (1.65, -1.55)
    elif semi:
        nose, belt, top, back, r, axles = h, 2.0, 3.88, 5.65, 0.5, SEMI_AXLES
    else:
        nose, belt, top, back, r, axles = h, 1.55, 2.79, 1.65, 0.42, (2.4, -1.5)
    c = w if van else w - 0.06
    base = 0.22 if van else 0.5
    start = -h if van else back
    lower = [(start, base), (h - 0.08, base), (h, base + 0.18)]
    if van:
        lower.extend([(h, 0.87), (h - 0.22, 1.07)])
    lower.extend([(nose, belt), (start, belt)])
    v._arched_body(body, lower, -c, c, paint, axles if van else axles[:1], r, base)
    brow = nose - (0.71 if van else 0.17)
    lintel = top - (0.53 if semi else 0.19)

    # Cabina hueca con montantes solidarios a la luna.
    def corner(t, s):
        return (nose + (brow - nose) * t, s * (c - 0.07 * t), belt + (lintel - belt) * t)

    for s in (-1, 1):
        for a, b in ((0, 0.08), (0.08, 0.92), (0.92, 1)):
            pane = a == 0.08

            def side_point(t, u, s=s):
                x, y, z = corner(t, s)
                return back + (x - back) * u, y, z

            for i, j in ((0, 0.16), (0.16, 0.93), (0.93, 1)):
                clear = pane and i == 0.16
                panel(
                    glass if clear else body,
                    [side_point(a, i), side_point(a, j), side_point(b, j), side_point(b, i)],
                    (0, s, 0),
                    v.GLASS if clear else paint,
                )
            for inner, outer in ((0, 0.9), (0.9, 1)):
                clear = pane and inner == 0
                panel(
                    glass if clear else body,
                    [corner(a, s * inner), corner(a, s * outer), corner(b, s * outer), corner(b, s * inner)],
                    (1, 0, 0.3),
                    v.GLASS if clear else paint,
                )

        # Limpiaparabrisas y visera.
        def wiper(t, f, s=s):
            x, y, z = corner(t, s * f)
            return x + 0.012, y, z

        tube(dark, [wiper(0.04, 0.1), wiper(0.14, 0.36), wiper(0.18, 0.84)], 0.014, 4, v.TRIM)
        if not van:
            v._box(dark, brow - 0.06, brow + 0.13, *span(s, 0, c - 0.08), lintel - 0.065, lintel + 0.015, v.TRIM)
        v._box(dark, brow - 0.33, brow - 0.22, *span(s, c - 0.12, w + 0.045), belt + 0.16, belt + 0.51, v.TRIM)
        v._end(metal, brow - 0.334, *span(s, c - 0.09, w + 0.025), belt + 0.19, belt + 0.48, -1, v.RIM)
        if touring:
            # Espejo auxiliar gran angular y luz de gálibo.
            v._box(dark, brow - 0.31, brow - 0.22, *span(s, c - 0.11, w + 0.045), belt + 0.51, belt + 0.67, v.TRIM)
            v._end(metal, brow - 0.314, *span(s, c - 0.093, w + 0.026), belt + 0.53, belt + 0.65, -1, v.RIM)
            v._box(
                front, brow - 0.165, brow - 0.079, *span(s, c - 0.28, c - 0.16), lintel + 0.04, lintel + 0.083, v.SIGN_AMBER
            )
        v._box(dark, back + 0.09, back + 0.28, *span(s, c - 0.025, c + 0.014), belt - 0.14, belt - 0.1, v.TRIM)
        v._end(dark, h + 0.003, *span(s, c - 0.45, c - 0.048), base + 0.28, base + 0.55, 1, v.TRIM)
        v._end(front, h + 0.006, *span(s, c - 0.43, c - 0.07), base + 0.36, base + 0.51, 1, v.HEADLIGHT)
        v._end(front, h + 0.007, *span(s, c - 0.145, c - 0.07), base + 0.31, base + 0.35, 1, v.SIGN_AMBER)
        if not van:
            # Estribos, intermitente lateral y junta de puerta.
            for z in np.arange(0.52, belt - 0.5, 0.22):
                v._box(metal, h - 0.51, h - 0.1, *span(s, c - 0.08, c + 0.021), z, z + 0.045, v.RIM)
            v._side(
                front,
                [(h - 0.24, belt - 0.23), (h - 0.08, belt - 0.23), (h - 0.08, belt - 0.185), (h - 0.24, belt - 0.185)],
                s * (c + 0.004),
                s,
                v.SIGN_AMBER,
            )
            v._box(dark, back + 0.04, back + 0.06, *span(s, c - 0.08, c + 0.003), 2 * r + 0.085, belt, v.TRIM)
        if ultra:
            y = s * 0.44
            v._box(dark, back + 0.18, back + 0.39, y - 0.23, y + 0.23, belt - 0.1, belt + 0.43, v.TRIM)
            v._box(dark, back + 0.21, back + 0.36, y - 0.14, y + 0.14, belt + 0.43, belt + 0.61, v.TYRE)
    v._box(dark, back, back + 0.04, -c + 0.07, c - 0.07, belt, lintel, v.TRIM)
    v._prism(
        body,
        [(start, lintel), (brow, lintel), (brow - 0.19, top - 0.04), (brow - 0.48, top), (start, top)],
        -c + 0.07,
        c - 0.07,
        paint,
    )
    if ultra:
        v._box(dark, nose - 0.36, nose - 0.08, -c + 0.1, c - 0.1, belt - 0.1, belt + 0.06, v.TRIM)
        tube(
            dark,
            [
                (nose - 0.44, -curb * 0.44 + 0.18 * math.cos(t), belt + 0.1 + 0.18 * math.sin(t))
                for t in np.linspace(0, math.tau, 13)
            ],
            0.016,
            4,
            v.TYRE,
        )
    v._box(dark, h - 0.12, h + 0.025, -c, c, base + 0.01, base + 0.22, v.TRIM)
    grille = 0.49 if van else c - 0.46
    v._end(dark, h + 0.005, -grille, grille, base + 0.24, belt - (0.32 if van else 0.12), 1, v.WELL)
    for z in np.arange(base + 0.29, belt - (0.37 if van else 0.16), 0.114):
        v._end(metal, h + 0.009, -grille, grille, z, z + 0.021, 1, v.RIM)
    v._end(metal, h + 0.028, -0.23, 0.23, base + 0.045, base + 0.17, 1, (0.8, 0.8, 0.75))
    if van:
        v._prism(body, [(-h, belt), (back, belt), (back, lintel), (-h, lintel)], -c + 0.07, c - 0.07, paint)
        for s in (-1, 1):
            panel(
                body,
                [(-h, s * c, belt), (back, s * c, belt), (back, s * (c - 0.07), lintel), (-h, s * (c - 0.07), lintel)],
                (0, s, 0),
                paint,
            )
            v._side(dark, [(-2.24, 1.08), (0.13, 1.08), (0.13, 1.115), (-2.24, 1.115)], s * 1.004, s, v.TRIM)
            v._box(dark, 0.16, 0.178, *span(s, 0.93, 1.004), 0.29, 2.16, v.TRIM)
            # Panel estampado y guía de la puerta corredera.
            for left, right in ((-2.31, -1.43), (-1.37, 0.075)):

                def inset(x, z, depth, s=s):
                    return x, s * (1 - 0.07 * (z - belt) / (lintel - belt) + depth), z

                corners = [(left, 1.28), (right, 1.28), (right, 2.07), (left, 2.07)]
                outside = [inset(x, z, 0.005) for x, z in corners]
                inside = [
                    inset(x + 0.05 * dx, z + 0.045 * dz, 0.024)
                    for (x, z), (dx, dz) in zip(corners, [(1, 1), (-1, 1), (-1, -1), (1, -1)])
                ]
                if touring and right > 0:
                    # Cristal de segunda fila sobre el panel de la puerta corredera.
                    panel(dark, inside, (0, s, 0), v.GLASS)
                else:
                    panel(body, inside, (0, s, 0), paint)
                for i in range(4):
                    panel(body, [inside[i - 1], inside[i], outside[i], outside[i - 1]], (0, s, 0), paint)
            v._box(dark, -1.365, -1.345, *span(s, 0.94, 1.003), 0.82, 2.12, v.TRIM)
            v._box(dark, -1.16, 1.24, *span(s, 0.96, 1.013), 0.39, 0.47, v.TRIM)
            v._end(glass, -h - 0.006, *span(s, 0.055, 0.78), 1.34, 2.02, -1, v.GLASS)
    else:
        end = back - 0.4 if semi else back - 0.11
        floor = 1.32 if semi else 1.08
        high = v.HEIGHTS[kind]
        v._box(body, -h, end, -w, w, floor, high, cargo)
        if semi:
            # Quinta rueda bajo el piso del semirremolque.
            tube(dark, [(3.46, 0, 0.98), (3.46, 0, 1.32)], 0.39, 12, v.WELL, True)
        v._box(dark, -h + 0.18, end, -0.52, 0.52, floor - 0.24, floor, v.TRIM)
        v._box(dark, axles[1] - 0.65, h - 0.36, -0.54, 0.54, 0.53, 1.04, v.TRIM)
        for s in (-1, 1):
            # Perfiles verticales de cierre y juntas de paños.
            for x in np.linspace(-h + 0.05, end - 0.05, 10 if semi else 5):
                v._box(
                    metal,
                    x - 0.018,
                    x + 0.018,
                    *span(s, w - 0.012, w + 0.019),
                    floor + 0.08,
                    high - 0.08,
                    (0.32, 0.35, 0.37),
                )
            for z in (floor, high - 0.08):
                v._box(metal, -h, end, *span(s, w - 0.035, w + 0.01), z, z + 0.08, v.RIM)
            for x in np.arange(-h + 0.16, end - 0.1, 0.83):
                v._side(
                    front,
                    [(x, floor + 0.1), (x + 0.13, floor + 0.1), (x + 0.13, floor + 0.14), (x, floor + 0.14)],
                    s * (w + 0.01),
                    s,
                    v.SIGN_AMBER,
                )
            v._box(metal, axles[1] + 0.64, axles[0] - 0.66, *span(s, 0.55, w - 0.13), 0.48, 0.99, (0.24, 0.26, 0.28))
            if semi:
                for z in (0.5, 0.76):
                    v._box(metal, -3.45, 2.43, *span(s, w - 0.15, w - 0.06), z, z + 0.13, v.RIM)
                v._box(dark, 1.42, 1.55, *span(s, 0.81, 0.97), 0.36, 1.3, v.TRIM)
            for x in axles[1:]:
                v._box(dark, x - 0.17, x + 0.17, *span(s, 0.42, w - 0.15), r - 0.14, floor, v.WELL)
                v._box(dark, x - 0.61, x - 0.565, *span(s, w - 0.43, w - 0.045), 0.17, floor, v.TYRE)
    height = v.HEIGHTS[kind]
    if not van:
        v._box(dark, -h + 0.06, -h + 0.17, -w + 0.07, w - 0.07, 0.62, floor, v.TRIM)
    v._end(dark, -h - 0.007, -0.016, 0.016, 0.53 if van else floor, height - 0.09, -1, v.TRIM)
    v._box(dark, -h - 0.021, -h + 0.1, -w + 0.05, w - 0.05, base, base + 0.16, v.TRIM)
    for s in (-1, 1):
        v._end(rear, -h - 0.024, *span(s, w - 0.21, w - 0.08), base + 0.22, 1.23 if van else base + 0.4, -1, v.TAILLIGHT)
        if not van:
            v._box(metal, -h - 0.034, -h, *span(s, 0.35, 0.39), floor + 0.04, height - 0.04, (0.25, 0.26, 0.27))
            for z in (floor + 0.21, height - 0.27):
                v._end(dark, -h - 0.01, *span(s, w - 0.25, w - 0.02), z, z + 0.064, -1, v.TRIM)
        for i, x in enumerate(axles):
            wheel(dark, metal, x, s, c if i == 0 else w, r, 16 if ultra and (not semi or i == 0) else 12, steel=touring)
            if not van and i > 0:
                # Neumático gemelo interior, sin duplicar el detalle de la llanta.
                profile = [(x + r * math.cos(t), r + r * math.sin(t)) for t in np.arange(12) * math.tau / 12]
                v._prism(dark, profile, *span(s, w - 0.455, w - 0.245), v.TYRE, caps=False)
    return {
        "paint": body,
        "tinted" if ultra else "glass": glass,
        "rubber": dark,
        "alloy": metal,
        "headlights": front,
        "taillights": rear,
    }


def motorcycle(paint, black, detail, touring=False):
    dark, frame, metal, glass = (MeshBuilder() for _ in range(4))
    count = 24 if detail == "ultra" else 16
    for x in (-0.72, 0.72):
        ring = [(x + 0.253 * math.cos(t), 0, 0.31 + 0.253 * math.sin(t)) for t in np.linspace(0, math.tau, count + 1)]
        tube(dark, ring, 0.057, 8, v.TYRE)
        tube(metal, ring, 0.023, 4, v.RIM)
        for i in range(0, count, 4):
            tube(metal, [(x, 0, 0.31), ring[i]], (0.03, 0.013), 5, v.RIM)
        tube(metal, [(x, -0.088, 0.31), (x, 0.088, 0.31)], 0.068, 10, v.TRIM, cap=True)
    v._prism(frame, [(-0.18, 0.74), (0.19, 0.62), (0.49, 0.85), (0.31, 1.02), (0.08, 1.01)], -0.16, 0.16, paint)
    v._prism(dark, [(-0.83, 0.81), (-0.23, 0.7), (0.08, 0.74), (-0.06, 0.84), (-0.79, 0.91)], -0.15, 0.15, v.TRIM)
    v._box(metal, -0.21, 0.29, -0.15, 0.15, 0.31, 0.66, (0.12, 0.13, 0.14))
    for z in np.arange(0.39, 0.64, 0.06):
        v._box(metal, -0.15, 0.23, -0.17, 0.17, z, z + 0.018, v.RIM)
    tube(dark, [(0.47, -0.37, 1.04), (0.47, 0.37, 1.04)], 0.025, 6, v.TRIM, cap=True)
    tube(metal, [(0.58, 0, 0.88), (0.698, 0, 0.91)], 0.115, 12, v.TRIM)
    tube(glass, [(0.698, 0, 0.91), (0.704, 0, 0.913)], 0.099, 12, v.HEADLIGHT, cap=True)
    v._end(glass, -0.838, -0.095, 0.095, 0.81, 0.88, -1, v.TAILLIGHT)
    tube(
        metal,
        [(0.21, -0.13, 0.48), (0.06, -0.18, 0.24), (-0.43, -0.18, 0.29), (-0.86, -0.18, 0.51)],
        [0.034, 0.032, 0.07, 0.085],
        8,
        v.RIM,
        cap=True,
    )
    if touring:
        # Maleta posterior, base y reflectante.
        v._box(metal, -0.92, -0.57, -0.17, 0.17, 0.904, 0.945, v.TRIM)
        v._prism(
            dark,
            [(-0.99, 0.945), (-0.59, 0.945), (-0.59, 1.18), (-0.65, 1.24), (-0.96, 1.24), (-0.99, 1.19)],
            -0.205,
            0.205,
            v.TYRE,
        )
        v._end(glass, -0.994, -0.19, 0.19, 1.102, 1.156, -1, v.TAILLIGHT)
    denim = (0.035, 0.056, 0.10)
    jacket = (0.054, 0.055, 0.064)
    for s in (-1, 1):
        tube(metal, [(0.72, s * 0.083, 0.31), (0.47, s * 0.083, 1.04)], 0.033, 6, v.RIM)
        tube(metal, [(-0.72, s * 0.093, 0.31), (-0.11, s * 0.093, 0.46)], 0.038, 6, v.TRIM)
        tube(dark, [(0.47, s * 0.28, 1.04), (0.49, s * 0.34, 1.23)], 0.011, 4, v.TRIM)
        v._box(dark, 0.455, 0.51, *span(s, 0.285, 0.386), 1.2, 1.27, v.TRIM)
        tube(
            dark,
            [(-0.23, s * 0.09, 0.9), (0.17, s * 0.22, 0.73), (-0.07, s * 0.2, 0.39)],
            [0.113, 0.094, 0.07],
            8,
            denim,
            cap=True,
        )
        tube(dark, [(-0.12, s * 0.2, 0.36), (0.075, s * 0.2, 0.36)], 0.066, 6, v.TYRE, cap=True)
        tube(
            dark,
            [(0.012, s * 0.13, 1.3), (0.16, s * 0.27, 1.09), (0.475, s * 0.29, 1.055)],
            [0.091, 0.075, 0.048],
            8,
            jacket,
            cap=True,
        )
    tube(
        dark,
        [(-0.24, 0, 0.85), (-0.12, 0, 1.12), (0.027, 0, 1.33), (0.083, 0, 1.48)],
        [0.165, 0.178, 0.207, 0.087],
        10,
        jacket,
        cap=True,
    )

    # Casco integral facetado con visor ahumado.
    def point(t, a):
        return (0.126 + 0.165 * math.cos(a) * math.cos(t), 0.146 * math.sin(a) * math.cos(t), 1.576 + 0.15 * math.sin(t))

    for a in np.arange(-6, 6) * math.pi / 6:
        for t, u in zip([-1.42, -0.63, -0.14, 0.41, 1.0], [-0.63, -0.14, 0.41, 1.0, 1.5]):
            visor = t == -0.14 and abs(a + math.pi / 12) < 1.15
            panel(
                glass if visor else frame,
                [point(t, a), point(t, a + math.pi / 6), point(u, a + math.pi / 6), point(u, a)],
                (math.cos(a), math.sin(a), math.sin(t)),
                (0.06, 0.14, 0.18) if visor else v.TYRE if black else (0.8, 0.8, 0.77),
            )
    return {"paint": frame, "rubber": dark, "glass": glass, "alloy": metal}


def cycle(mesh, x, paint, step_through):
    """Bicicletas de ciudad y ruta en el eje +Y del bicicletero."""
    for y in (-0.52, 0.52):
        rim = [(x, y + 0.326 * math.sin(t), 0.346 + 0.326 * math.cos(t)) for t in np.linspace(0, math.tau, 21)]
        tube(mesh, rim, 0.02, 6, v.TYRE)
        for end in rim[:10]:
            tube(mesh, [(x, 2 * y - end[1], 0.692 - end[2]), end], 0.004, 3, v.RIM)
        tube(mesh, [(x - 0.05, y, 0.346), (x + 0.05, y, 0.346)], 0.027, 6, v.RIM, True)
    pedal = (x, -0.065, 0.302)
    seat = (x, -0.20, 0.896)
    neck = (x, 0.32, 0.84)
    handle = (x, 0.38, 1.044 if step_through else 0.93)
    for path in ([pedal, seat], [pedal, neck, handle], [(x, -0.18, 0.54 if step_through else 0.82), neck]):
        tube(mesh, path, 0.019, 6, paint)
    tube(mesh, [(x, -0.32, 0.906), (x, -0.20, 0.915), (x, -0.11, 0.896)], [0.031, 0.048, 0.018], 6, v.TRIM, True)
    tube(mesh, [(x - 0.215, *handle[1:]), (x + 0.215, *handle[1:])], 0.014, 6, v.RIM, True)
    for side in (-1, 1):
        hub = x + side * 0.042
        tube(mesh, [seat, (hub, -0.52, 0.346), pedal], 0.012, 5, paint)
        tube(mesh, [neck, (hub, 0.52, 0.346)], 0.015, 5, paint)
        y = 0.24 if step_through else 0.46
        tube(mesh, [(x + side * 0.215, *handle[1:]), (x + side * 0.215, y, handle[2] - 0.055)], 0.022, 5, v.TRIM, True)
        z = 0.302 + side * 0.145
        tube(mesh, [(hub, -0.065, 0.302), (hub, -0.065, z), (x + side * 0.135, -0.065, z)], 0.015, 4, v.TRIM, True)
    for z in (0.25, 0.354):
        tube(mesh, [(x + 0.043, -0.52, 0.346), (x + 0.043, -0.065, z)], 0.006, 4, v.TRIM)
    if step_through:
        v._box(mesh, x - 0.073, x + 0.073, -0.78, -0.4, 0.72, 0.745, v.TRIM)
        tube(mesh, [(x + 0.045, -0.52, 0.346), (x + 0.045, -0.68, 0.72)], 0.012, 5, v.TRIM)
