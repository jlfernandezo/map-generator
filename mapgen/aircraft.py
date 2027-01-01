"""Original civil aircraft meshes, metres, nose along +X. No operator or registration."""

from __future__ import annotations

import numpy as np

from .gltf import MeshBuilder
from .props import box_mesh, tube

# Overall dimensions (length, span, height). See examples/airports for sources.
SIZES = {"jet": (37.57, 35.80, 11.76), "stretch": (44.51, 35.80, 11.76), "light": (8.3, 11.0, 2.7)}
CHALK = (0.86, 0.89, 0.92)
ALLOY = (0.45, 0.50, 0.56)
GLASS = (0.023, 0.06, 0.092)
RUBBER = (0.018, 0.021, 0.024)
PAINT = {"jet": (0.028, 0.22, 0.31), "stretch": (0.14, 0.21, 0.43), "light": (0.65, 0.12, 0.038)}


def face(mesh, points, colour, outward):
    pts = np.asarray(points)
    n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
    if n @ outward < 0:
        pts = pts[::-1]
        n = -n
    mesh.add(pts, n / max(np.linalg.norm(n), 1e-8), [0, 1, 2, 0, 2, 3], None, colour)


def foil(mesh, root, tip, colour, vertical=False):
    """Two tapered sections with a raised spar, thin trailing edge and closed end."""

    def section(x, y, z, chord, thick):
        points = [(x + chord * u, y, z + thick * v) for u, v in ((0.5, 0), (0.25, 0.55), (-0.5, 0.03), (0.25, -0.45))]
        return np.array(points)[:, [0, 2, 1]] if vertical else np.array(points)

    a, b = section(*root), section(*tip)
    centre = (a.mean(0) + b.mean(0)) / 2
    for i in range(4):
        pts = np.array([a[i - 1], b[i - 1], b[i], a[i]])
        face(mesh, pts, colour, pts.mean(0) - centre)
    face(mesh, b, colour, b.mean(0) - centre)


def gear(mesh, x, y, radius, height, detailed):
    tube(mesh, [(x, y, radius), (x, y, height)], radius * 0.21, 6, ALLOY)
    for sign in (-1, 1):
        end = y + sign * radius * 0.65
        tube(mesh, [(x, y, radius), (x, end, radius)], radius, 10, RUBBER, cap=True)
        if detailed:
            tube(mesh, [(x, end, radius), (x, end + sign * radius * 0.04, radius)], radius * 0.53, 8, ALLOY, cap=True)


SIZES.update(
    wide=(62.8, 60.1, 17.0), freight=(54.9, 47.6, 15.8), regional=(29.87, 20.04, 6.75), turboprop=(27.17, 27.05, 7.65)
)
PAINT.update(
    wide=(0.05, 0.29, 0.48), freight=(0.58, 0.15, 0.04), regional=(0.26, 0.09, 0.37), turboprop=(0.04, 0.36, 0.24)
)


def model(kind, detailed=True):
    if kind in ("wide", "freight", "regional", "turboprop"):
        return _transport(kind, detailed)
    mesh = MeshBuilder()
    length, span, height = SIZES[kind]
    nose = length / 2
    light = kind == "light"
    accent = PAINT[kind]
    if light:
        tube(
            mesh,
            [(-4.15, 0, 1.47), (-1.0, 0, 1.36), (0.9, 0, 1.36), (2.45, 0, 1.22), (3.7, 0, 1.22), (4.15, 0, 1.22)],
            [0.06, 0.41, 0.62, 0.43, 0.33, 0.02],
            12,
            CHALK,
        )
        foil(mesh, (-3.25, 1.38, 0, 1.65, 0.17), (-3.84, height, 0, 0.56, 0.08), accent, True)
        gear(mesh, 2.9, 0, 0.18, 1.26, detailed)
        for side in (-1, 1):
            foil(mesh, (0.88, 0, 2.14, 1.76, 0.21), (0.7, side * span / 2, 2.33, 1.04, 0.09), CHALK)
            foil(mesh, (-3.37, 0, 1.45, 1.23, 0.12), (-3.54, 1.85 * side, 1.5, 0.66, 0.06), CHALK)
            tube(mesh, [(1.0, side * 0.29, 1.0), (1.0, side * 3.48, 2.23)], 0.044, 5, ALLOY)
            tube(mesh, [(0.44, side * 0.93, 0.24), (0.65, 0, 1.1)], 0.063, 6, ALLOY)
            gear(mesh, 0.44, side * 0.93, 0.22, 0.33, detailed)
            blade = [(3.84, side * t * 0.52, 1.22 + side * t * 0.83) for t in (0.1, 0.45, 0.89, 1.0)]
            tube(mesh, blade, [0.047, 0.087, 0.057, 0.025], 5, RUBBER, cap=True)
            tube(mesh, blade[-2:], [0.06, 0.033], 5, CHALK, cap=True)
            face(
                mesh,
                [
                    (-0.94, side * 0.42, 1.53),
                    (1.96, side * 0.49, 1.53),
                    (1.37, side * 0.47, 2.16),
                    (-0.35, side * 0.44, 2.16),
                ],
                GLASS,
                [0, side, 0],
            )
            tube(
                mesh, [(-3.7, side * 0.13, 1.47), (0.8, side * 0.62, 1.35), (3.6, side * 0.35, 1.22)], 0.053, 5, accent
            )
            if detailed:
                tube(mesh, [(0.62, side * 0.5, 1.52), (0.62, side * 0.5, 2.15)], 0.037, 5, CHALK)
        face(mesh, [(1.96, -0.49, 1.53), (1.96, 0.49, 1.53), (1.37, 0.47, 2.16), (1.37, -0.47, 2.16)], GLASS, [1, 0, 0])
        face(
            mesh,
            [(-0.94, -0.42, 1.53), (-0.94, 0.42, 1.53), (-0.35, 0.44, 2.16), (-0.35, -0.44, 2.16)],
            GLASS,
            [-1, 0, 0],
        )
        return mesh

    body = [
        (-nose, 0, 5.16),
        (6 - nose, 0, 4.53),
        (10 - nose, 0, 3.96),
        (nose - 6, 0, 3.96),
        (nose - 3.65, 0, 3.84),
        (nose - 2.13, 0, 3.47),
        (nose - 0.75, 0, 3.34),
        (nose - 0.17, 0, 3.32),
        (nose, 0, 3.32),
    ]
    tube(mesh, body, [0.16, 1.43, 1.98, 1.98, 1.84, 1.34, 0.86, 0.43, 0.01], 20, CHALK, cap=True)
    foil(mesh, (5 - nose, 5.3, 0, 7.0, 0.68), (1.6 - nose, height, 0, 2.55, 0.15), accent, True)
    gear(mesh, nose - 5.1, 0, 0.39, 2.57, detailed)
    for side in (-1, 1):
        foil(mesh, (0, 0, 2.75, 7.4, 0.92), (-6.1, side * 17.2, 4.22, 1.8, 0.16), ALLOY)
        foil(mesh, (-6.1, side * 17.2, 4.22, 1.8, 0.16), (-6.88, side * span / 2, 6.17, 0.58, 0.09), accent)
        foil(mesh, (4.7 - nose, 0, 4.98, 4.8, 0.44), (1.1 - nose, side * 6.15, 5.67, 1.55, 0.14), ALLOY)
        gear(mesh, -1.8, side * 3.8, 0.57, 3.04, detailed)
        # Suspended nacelle, intake lip, fan hub and exhaust.
        y = side * 5.82
        box_mesh(mesh, (-1.75, y - 0.24, 2.16), (1.85, y + 0.24, 3.42), ALLOY)
        tube(mesh, [(x, y, 1.95) for x in (-2.4, -1.22, -0.48, 1.53, 2.39)], [0.57, 0.91, 1.29, 1.34, 1.23], 16, accent)
        tube(mesh, [(2.39, y, 1.95), (2.5, y, 1.95)], [1.23, 1.19], 16, ALLOY, cap=True)
        tube(mesh, [(2.5, y, 1.95), (2.52, y, 1.95)], 1.08, 16, RUBBER, cap=True)
        tube(mesh, [(2.52, y, 1.95), (2.87, y, 1.95)], [0.33, 0.04], 10, ALLOY)
        if detailed:
            for t in np.arange(16) * np.pi / 8:
                tube(
                    mesh,
                    [
                        (2.54, y + 0.28 * np.cos(t), 1.95 + 0.28 * np.sin(t)),
                        (2.54, y + np.cos(t + 0.28), 1.95 + np.sin(t + 0.28)),
                    ],
                    0.043,
                    3,
                    ALLOY,
                )
            for x in np.arange(10.6 - nose, nose - 6.35, 0.66):
                box_mesh(mesh, (x - 0.135, side * 1.939 - 0.024, 4.21), (x + 0.135, side * 1.939 + 0.024, 4.56), GLASS)
            for x in (9.65 - nose, nose - 5.92):
                box_mesh(mesh, (x - 0.42, side * 1.98 - 0.03, 3.25), (x + 0.42, side * 1.98 + 0.03, 5.02), ALLOY)
                box_mesh(mesh, (x - 0.35, side * 1.99 - 0.04, 3.32), (x + 0.35, side * 1.99 + 0.04, 4.95), CHALK)
        # Wrap glazing around the actual loft, including its tilted nose sections.
        tangent = np.gradient(np.asarray(body), axis=0)
        tangent /= np.linalg.norm(tangent, axis=1)[:, None]

        def windshield(i, angle, tangent=tangent, side=side):
            radial = np.array([-tangent[i, 2] * np.sin(angle), side * np.cos(angle), tangent[i, 0] * np.sin(angle)])
            return np.array(body[i]) + radial * ({3: 1.98, 4: 1.84, 5: 1.34}[i] + 0.049)

        def panel(v, angle):
            return (1 - v) * windshield(4, angle) + v * windshield(5, angle)

        # A narrow frame between panes follows the same continuous edge on each side.
        def edge(angle, upper):
            t = (angle - 0.19) / 1.36
            return panel(0.07 + 0.51 * t + (0.37 if upper else 0), angle)

        for a, b in ((0.19, 0.54), (0.57, 0.86), (0.89, 1.22), (1.25, 1.55)):
            face(mesh, [edge(a, False), edge(a, True), edge(b, True), edge(b, False)], GLASS, [1, side, 1])
        if detailed:
            for y in (7.6, 10.5, 13.3):
                x = -6.1 * y / 17.2 - 3.7 + 2.8 * y / 17.2
                z = 2.75 + 1.47 * y / 17.2 - 0.18
                tube(
                    mesh,
                    [(x - 0.65, side * y, z), (x + 0.4, side * y, z), (x + 1.6, side * y, z)],
                    [0.025, 0.15, 0.08],
                    6,
                    ALLOY,
                )
    return mesh


# Wheelbase, main axle and half track in the same coordinates as the mesh.
CONTACTS = {
    "light": (2.9, 0.44, 0.93),
    "jet": (13.685, -1.8, 3.8),
    "stretch": (17.155, -1.8, 3.8),
    "wide": (25.5, -1.95, 5.9),
    "freight": (22.25, -1.75, 4.65),
    "regional": (10.75, -2.8, 2.05),
    "turboprop": (9.1, -1.65, 2.05),
}


def _fan(mesh, x, y, z, r, colour, detailed):
    def at(offset):
        return (x + offset * r, y, z)

    tube(mesh, [at(i) for i in (-2.7, -1.9, -1.4, 0.1, 0.75)], np.array([0.36, 0.62, 0.91, 1, 0.95]) * r, 16, colour)
    tube(mesh, [at(0.75), at(0.87)], [0.95 * r, 0.91 * r], 16, ALLOY, cap=True)
    tube(mesh, [at(0.87), at(0.88)], 0.81 * r, 16, RUBBER, cap=True)
    tube(mesh, [at(0.9), at(1.15)], [0.25 * r, 0.02 * r], 8, ALLOY)
    tube(mesh, [at(-2.64), at(-2.72)], 0.33 * r, 10, RUBBER, cap=True)
    if detailed:
        for t in np.arange(14) * np.pi / 7:
            tube(
                mesh,
                [
                    (x + 0.9 * r, y + 0.22 * r * np.cos(t), z + 0.22 * r * np.sin(t)),
                    (x + 0.9 * r, y + 0.78 * r * np.cos(t + 0.29), z + 0.78 * r * np.sin(t + 0.29)),
                ],
                0.029 * r,
                3,
                ALLOY,
            )


def _prop(mesh, y, accent, detailed):
    # High wing with a long nacelle, reduction gearbox, six swept blades and tip paint.
    tube(mesh, [(x, y, 3.0) for x in (-2.45, -1.5, 1.6, 2.6, 3.05)], [0.15, 0.55, 0.67, 0.56, 0.34], 12, CHALK)
    tube(mesh, [(3.05, y, 3.0), (3.68, y, 3.0)], [0.34, 0.02], 10, accent)
    for angle in np.arange(6) * np.pi / 3:
        u = np.array([0, np.cos(angle), np.sin(angle)])
        v = np.array([0, -np.sin(angle), np.cos(angle)])
        start = np.array([3.23, y, 3.0])
        for a, b, w0, w1, colour in ((0.2, 1.72, 0.08, 0.135, RUBBER), (1.72, 1.965, 0.135, 0.055, accent)):
            if not detailed and a > 1:
                continue
            p = start + u * a + v * 0.06 * a * a
            q = start + u * b + v * 0.06 * b * b
            for s in (-1, 1):
                face(mesh, [p - v * w0, q - v * w1, q + v * w1, p + v * w0], colour, [s, 0, 0])


def _transport(kind, detailed):
    """Common loft with independently located engines, wings, empennage and bogies."""
    mesh = MeshBuilder()
    length, span, height = SIZES[kind]
    prop, regional, cargo = kind == "turboprop", kind == "regional", kind == "freight"
    large = not (prop or regional)
    # Radius, body centre height, sweep setback, root chord, tip chord and rise.
    r, z, sweep, chord, tip, lift = {
        "wide": (2.885, 5.52, 12.65, 12.0, 1.45, 3.6),
        "freight": (2.515, 5.12, 9.6, 10.8, 2.2, 2.55),
        "turboprop": (1.43, 2.39, 1.08, 3.33, 1.05, 0.5),
        "regional": (1.14, 2.26, 3.93, 4.15, 1.47, 0.92),
    }[kind]
    nose = length / 2
    accent = PAINT[kind]
    stations = [
        (-nose, z + 0.66 * r, 0.005),
        (-nose + 1.3 * r, z + 0.5 * r, 0.49),
        (-nose + 4 * r, z, 1),
        (nose - 3 * r, z, 1),
        (nose - 1.85 * r, z - 0.055 * r, 0.925),
        (nose - r, z - 0.25 * r, 0.65),
        (nose - 0.35 * r, z - 0.29 * r, 0.42),
        (nose - 0.008, z - 0.31 * r, 0.005),
    ]
    tube(mesh, [(x, 0, h) for x, h, _ in stations], [r * w for _, _, w in stations], 20 if detailed else 12, CHALK)
    tail_z = height if large else height - 0.085 * r
    foil(
        mesh,
        (2.4 * r - nose, z + 0.63 * r, 0, 3.1 * r, 0.37 * r),
        (0.85 * r - nose, tail_z, 0, 1.35 * r, 0.09 * r),
        accent,
        True,
    )
    front, main, track = CONTACTS[kind]
    gear(mesh, front, 0, 0.44 if large else 0.27, z - 0.48 * r, detailed)
    for side in (-1, 1):
        y = side * span / 2
        wing_z = z + r * (0.86 if prop else -0.63)
        root_x = -1.65 if regional else 0.3
        # Long flexed tips on the widebody, straight taper on the freighter.
        if kind == "wide":
            outer = (-sweep * 0.73, y * 0.83, wing_z + lift * 0.55, 3.8, 0.35)
            foil(mesh, (root_x, 0, wing_z, chord, 1.1), outer, ALLOY)
            foil(mesh, outer, (-sweep, y, wing_z + lift, tip, 0.1), ALLOY)
        else:
            foil(mesh, (root_x, 0, wing_z, chord, 0.34 * r), (root_x - sweep, y, wing_z + lift, tip, 0.07), ALLOY)
        stab = z + 0.54 * r if large else tail_z
        foil(
            mesh,
            (1.62 * r - nose if large else 1.15 * r - nose, 0, stab, 2.36 * r, 0.18 * r),
            (0.59 * r - nose, 0.33 * y, stab + (0.25 * r if large else 0), 0.91 * r, 0.07 * r),
            CHALK,
        )
        if large:
            for shift in (-0.79, 0.79):
                gear(mesh, main + shift, side * track, 0.63, wing_z, detailed)
            ey = side * (9.7 if not cargo else 8.2)
            box_mesh(mesh, (-2.1, ey - 0.3, 2.6), (2.3, ey + 0.3, wing_z + 0.65), ALLOY)
            _fan(mesh, 2.4, ey, 2.62 if not cargo else 2.33, 1.88 if not cargo else 1.48, accent, detailed)
        else:
            gear(mesh, main, side * track, 0.39, z - 0.25 * r, detailed)
            tube(mesh, [(main, side * track, 0.66), (main, side * 0.65, z - 0.3)], 0.095, 6, ALLOY)
            if prop:
                _prop(mesh, side * 4.1, accent, detailed)
                tube(
                    mesh,
                    [(main - 1.5, side * 1.2, 1.57), (main, side * 1.6, 1.57), (main + 2, side * 1.25, 1.57)],
                    [0.09, 0.64, 0.1],
                    8,
                    ALLOY,
                )
            else:
                box_mesh(mesh, (-10, min(0, side * 1.97), 2.74), (-8, max(0, side * 1.97), 3.09), ALLOY)
                _fan(mesh, -8.24, side * 1.96, 2.95, 0.71, accent, detailed)
        # Pane corners follow adjacent tilted fuselage rings instead of a plane through the nose.
        tangents = np.gradient(np.array([[x, 0, h] for x, h, _ in stations]), axis=0)
        tangents /= np.linalg.norm(tangents, axis=1)[:, None]

        def pane(angle, edge, side=side, tangents=tangents):
            ends = []
            for i in (4, 5):
                x, h, w = stations[i]
                radial = np.array(
                    [-tangents[i, 2] * np.sin(angle), side * np.cos(angle), tangents[i, 0] * np.sin(angle)]
                )
                ends.append(np.array([x, 0, h]) + r * (w + 0.03) * radial)
            t = 0.05 + 0.34 * angle + 0.35 * edge
            return ends[0] * (1 - t) + ends[1] * t

        for a, b in ((0.18, 0.53), (0.56, 0.88), (0.91, 1.21), (1.24, 1.55)):
            face(mesh, [pane(a, 0), pane(b, 0), pane(b, 1), pane(a, 1)], GLASS, [1, side, 1])
        if cargo:
            # Windowless main deck and outlined port cargo door.
            if side == 1:
                for depth, w, h, c in ((0.02, 1.75, 1.34, GLASS), (0.05, 1.68, 1.27, CHALK)):
                    box_mesh(mesh, (nose - 10 - w, r - 0.05, z - h), (nose - 10 + w, r + depth, z + h), c)
        elif detailed:
            door_gap = kind == "wide"
            for x in np.arange(-nose + 4 * r + 0.4, nose - 3 * r - 0.4, 0.80):
                if door_gap and abs(x) < 1.1:
                    continue
                center = side * 0.98 * r
                box_mesh(
                    mesh,
                    (x - 0.127, center - 0.045, z + 0.12 * r),
                    (x + 0.127, center + 0.045, z + 0.12 * r + 0.32),
                    GLASS,
                )
        if detailed:
            for x in (-nose + 4 * r, nose - 3 * r):
                center = side * r
                box_mesh(mesh, (x - 0.38, center - 0.034, z - 0.76), (x + 0.38, center + 0.034, z + 0.86), ALLOY)
    return mesh
