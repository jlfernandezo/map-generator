"""Carrocerías por secciones, en los mismos ejes y con la misma huella que la flota liviana."""

import itertools
import math

import numpy as np

from . import vehicles as v
from .gltf import MeshBuilder
from .harbour_art import beam


def panel(mesh, points, outward, colour):
    """Triangula incluso cuando las cuatro esquinas no son coplanares."""
    pts = np.asarray(points)
    normal = np.cross(pts[1] - pts[0], pts[2] - pts[0])
    v._face(mesh, pts, normal if normal @ outward > 0 else -normal, colour)


def wheel(rubber, alloy, x, side, w, r, count, steel=False):
    angles = np.arange(count + 1) * math.tau / count
    cs = np.column_stack((np.cos(angles), np.sin(angles)))

    def ring(scale, depth):
        return np.column_stack((x + cs[:, 0] * r * scale, np.full(count + 1, side * (w - depth)), r + cs[:, 1] * r * scale))

    rings = [ring(*p) for p in [(0.99, 0.23), (1, 0.055), (0.93, 0.023), (0.66, 0.019), (0.62, 0.03), (0.58, 0.077)]]
    for j, (a, b) in enumerate(itertools.pairwise(rings)):
        for i in range(count):
            outward = (cs[i, 0], 0, cs[i, 1]) if j == 0 else (0, side, 0)
            panel(
                rubber if j < 3 else alloy,
                [a[i], a[i + 1], b[i + 1], b[i]],
                outward,
                v.TYRE if j < 3 else (0.54, 0.56, 0.58),
            )
    if steel:
        # Disco prensado, orificios trapezoidales y tapa del cubo.
        v._face(alloy, rings[-1][:-1], (0, side, 0), v.RIM)
        inner, outer = ring(0.36, 0.069), ring(0.51, 0.069)
        for i in range(0, count, 2):
            panel(rubber, [inner[i], outer[i], outer[i + 1], inner[i + 1]], (0, side, 0), v.WELL)
        v._face(alloy, ring(0.26, 0.042)[:-1], (0, side, 0), (0.19, 0.21, 0.22))
        return
    v._face(rubber, rings[-1][:-1], (0, side, 0), v.TRIM)
    hub = ring(0.2, 0.018)
    v._face(alloy, hub[:-1], (0, side, 0), (0.18, 0.19, 0.2))
    for i in range(0, count, 4):
        panel(alloy, [hub[i], hub[i + 2], rings[4][i + 1], rings[4][i]], (0, side, 0), (0.44, 0.46, 0.48))


def build(kind, paint, roof, sign, ultra, curb_side, touring=False):
    length, width, bottom, r, front, rear, hood, cowl, belt, tail, top, rf, rr, back = v.CAR_SPECS[kind]
    h, w = length / 2, width / 2
    body, glass, rubber, alloy, lights, rear_lights = (MeshBuilder() for _ in range(6))
    estate = kind in ("suv", "wagon")
    utility = kind in ("suv", "pickup")
    # Cinco radios en compactos, seis en utilitarios y cuatro en el nivel alto.
    count = (24 if utility else 20) if ultra else 16
    # Intercalar estaciones en los arcos para que el guardabarros rodee la rueda.
    xs = [-h, -h + 0.07, -h + 0.22, back, cowl, h - 0.24, h - 0.08, h]
    for axle in (rear, front):
        xs.extend(axle + (r + 0.045) * np.cos(np.linspace(0, math.pi, count // 2 + 1)))
        xs.extend([axle - r - 0.06, axle + r + 0.06])
    xs = sorted({round(x, 5) for x in xs})

    def section(x):
        d = min(abs(x - rear), abs(x - front))
        low = r + math.sqrt(max(0, (r + 0.045) ** 2 - d * d)) if d < r + 0.046 else bottom
        z = np.interp(x, [-h, back, cowl, h - 0.22, h], [tail - 0.045, tail, belt, hood + 0.07, hood])
        y = w - 0.13 * max(0, 1 - (h - abs(x)) / 0.25) ** 2
        return [
            (y - 0.21, low),
            (y - 0.035, low),
            (y, low + 0.32 * (z - low)),
            (y - 0.008, z - 0.085),
            (y - 0.047, z - 0.029),
            (y - 0.14, z),
            (0, z + 0.018),
        ]

    for s in (-1, 1):
        prev = None
        for x in xs:
            row = [(x, s * y, z) for y, z in section(x)]
            if prev:
                for i in range(6):
                    panel(
                        rubber if i == 0 else body,
                        [prev[i], row[i], row[i + 1], prev[i + 1]],
                        (0, s, -1 if i == 0 else 1),
                        v.WELL if i == 0 else paint,
                    )
            prev = row
        for axle in (rear, front):
            wheel(rubber, alloy, axle, s, w, r, count, steel=touring)
            if utility:
                # Moldura que sigue la curva real del paso de rueda.
                def lip(t, offset, s=s, axle=axle):
                    x = axle + (r + offset) * math.cos(t)
                    return x, s * (w + 0.005), r + (r + offset) * math.sin(t)

                for a, b in itertools.pairwise(np.linspace(0, math.pi, 13)):
                    panel(rubber, [lip(a, 0.045), lip(b, 0.045), lip(b, 0.096), lip(a, 0.096)], (0, s, 0), v.TRIM)
        if estate:
            y = s * (w - 0.31)
            tube_path = [
                (rr + 0.09, y, top + 0.008),
                (rr + 0.24, y, top + 0.057),
                (rf - 0.22, y, top + 0.057),
                (rf - 0.09, y, top + 0.008),
            ]
            for a, b in itertools.pairwise(tube_path):
                beam(alloy, a, b, 0.038, v.RIM if kind == "wagon" else v.TRIM)
        if kind == "pickup":
            v._box(
                rubber,
                rear + r + 0.08,
                front - r - 0.08,
                *sorted((s * (w - 0.08), s * (w + 0.045))),
                bottom - 0.02,
                bottom + 0.065,
                v.TRIM,
            )

        # Cabina estrecha hacia el techo. Pilares y cristales comparten los bordes.
        def window(u, t, s=s):
            bow = t * (1 - t)
            left = back + (rr - back) * t - (0.16 if estate else 0.32) * bow
            right = cowl + (rf - cowl) * t + (0.13 if utility else 0.26) * bow
            return (
                left + (right - left) * u,
                s * (w - 0.094 - 0.14 * t + 0.025 * math.sin(math.pi * t)),
                ((1 - u) * tail + u * belt - 0.045) * (1 - t) + top * t,
            )

        cuts = [0, 0.07, 0.24, 0.28, 0.55, 0.595, 0.94, 1] if estate else [0, 0.075, 0.46, 0.515, 0.94, 1]
        for index, (a, b) in enumerate(itertools.pairwise(cuts)):
            for t, q in ((0, 0.12), (0.12, 0.59), (0.59, 0.94), (0.94, 1)):
                pane = index % 2 == 1 and t in (0.12, 0.59)
                panel(
                    glass if pane else body,
                    [window(a, t), window(b, t), window(b, q), window(a, q)],
                    (0, s, 0.2),
                    v.GLASS if pane else paint,
                )
        for u, facing in ((0, -1), (1, 1)):

            def wind(t, f, u=u, facing=facing):
                x, y, z = window(u, t)
                return x + facing * 0.055 * (1 - f * f), y * f, z + 0.025 * (1 - f * f)

            for a, b in ((0, 0.12), (0.12, 0.59), (0.59, 0.94), (0.94, 1)):
                for j in range(5):
                    pane = a in (0.12, 0.59) and j < 4
                    panel(
                        glass if pane else body,
                        [wind(a, j / 5), wind(a, (j + 1) / 5), wind(b, (j + 1) / 5), wind(b, j / 5)],
                        (facing, 0, 1),
                        v.GLASS if pane else paint,
                    )
        for j in range(5):

            def cap(end, f):
                x, y, z = window(end, 1)
                return x + (2 * end - 1) * 0.055 * (1 - f * f), y * f, z + 0.025 * (1 - f * f)

            panel(body, [cap(0, j / 5), cap(1, j / 5), cap(1, (j + 1) / 5), cap(0, (j + 1) / 5)], (0, 0, 1), roof or paint)
        ya, yb = sorted((s * (w - 0.13), s * (w + 0.048)))
        v._box(body, cowl - 0.31, cowl - 0.11, ya, yb, belt + 0.025, belt + 0.13, paint)
        v._box(
            rubber,
            rear + r + 0.06,
            front - r - 0.06,
            *sorted((s * (w - 0.07), s * (w - 0.013))),
            bottom,
            bottom + 0.075,
            v.TRIM,
        )
        if touring:
            v._end(lights, cowl - 0.106, ya + 0.02, yb - 0.02, belt + 0.057, belt + 0.079, 1, v.SIGN_AMBER)
        v._end(alloy, cowl - 0.314, ya + 0.015, yb - 0.015, belt + 0.04, belt + 0.118, -1, (0.32, 0.39, 0.45))
        for u in (0.31, 0.62) if estate else (0.12, 0.57):
            x = back + (cowl - back) * u
            v._box(
                alloy,
                x,
                x + 0.15,
                *sorted((s * (w - 0.024), s * (w + 0.009))),
                belt - 0.145,
                belt - 0.117,
                (0.29, 0.31, 0.32),
            )
        if ultra:
            x = back + (cowl - back) * (0.57 if estate else 0.49)
            v._box(
                rubber, x - 0.005, x + 0.005, *sorted((s * (w - 0.04), s * (w + 0.002))), bottom + 0.09, belt - 0.085, v.TRIM
            )
    v._box(rubber, -h + 0.02, h - 0.02, -w + 0.20, w - 0.20, bottom, bottom + 0.34, v.WELL)
    for s, z in ((-1, tail - 0.045), (1, hood)):
        edge = section(s * h)[1:]
        pts = [(s * h, y, t) for y, t in edge] + [(s * h, -y, t) for y, t in reversed(edge[:-1])]
        v._face(body, pts, (s, 0, 0), paint)
        v._box(
            rubber, *sorted((s * (h - 0.12), s * (h + 0.012))), -w + 0.15, w - 0.15, bottom + 0.025, bottom + 0.13, v.TRIM
        )
        if s == 1:
            if utility:
                v._end(rubber, h + 0.004, -0.36, 0.36, z - 0.41, z - 0.052, 1, v.WELL)
                for y in np.linspace(-0.31, 0.31, 8):
                    v._end(alloy, h + 0.008, y - 0.013, y + 0.013, z - 0.39, z - 0.069, 1, v.RIM)
            else:
                inset = 0.09 if kind == "hatch" else -0.045
                v._face(
                    rubber,
                    [
                        (h + 0.003, y, t)
                        for y, t in (
                            (-0.36 + inset, z - 0.31),
                            (0.36 - inset, z - 0.31),
                            (0.36, z - 0.075),
                            (-0.36, z - 0.075),
                        )
                    ],
                    (1, 0, 0),
                    v.WELL,
                )
            for k in range(1 if utility else 3):
                v._end(alloy, h + 0.006, -0.34, 0.34, z - 0.25 + k * 0.055, z - 0.24 + k * 0.055, 1, (0.24, 0.25, 0.26))
        plate_z = bottom + 0.135
        v._end(alloy, s * (h + 0.009), -0.21, 0.21, plate_z, plate_z + 0.105, s, (0.8, 0.81, 0.76))
        for i in range(6):
            y = -0.163 + i * 0.057
            v._end(rubber, s * (h + 0.012), y, y + 0.029, plate_z + 0.019, plate_z + 0.083, s, v.TRIM)
        for a in (-1, 1):
            y0, y1 = sorted((a * 0.39, a * (w - 0.22)))
            v._end(rubber, s * (h + 0.007), y0, y1, bottom + 0.133, bottom + 0.202, s, v.TRIM)
        for a in (-1, 1):
            y0, y1 = sorted((a * 0.37, a * (w - 0.19)))
            v._end(rubber, s * (h + 0.004), y0, y1, z - 0.216, z - 0.058, s, v.TRIM)
            optic = lights if s == 1 else rear_lights
            colour = v.HEADLIGHT if s == 1 else v.TAILLIGHT
            if not utility:
                # Ópticas envolventes sobre las esquinas redondeadas.
                for u, t in itertools.pairwise([0.0, 0.07, 0.22, 0.34]):

                    def lamp(d, dz, s=s, a=a, z=z):
                        x = s * (h - d)
                        return x, a * (section(x)[2][0] + 0.006), z + dz + d * 0.16

                    panel(optic, [lamp(u, -0.16), lamp(t, -0.16), lamp(t, -0.085), lamp(u, -0.085)], (s, a, 0), colour)
            for j in range(2):
                y = y0 + (y1 - y0) * j * 0.5
                v._end(optic, s * (h + 0.008), y + 0.014, y + (y1 - y0) * 0.5 - 0.01, z - 0.188, z - 0.115, s, colour)
            v._end(optic, s * (h + 0.008), y0 + 0.012, y1 - 0.012, z - 0.103, z - 0.078, s, colour)
        if s == 1 and utility:
            for a in (-1, 1):
                v._end(lights, h + 0.009, *sorted((a * 0.51, a * 0.65)), bottom + 0.155, bottom + 0.184, 1, v.HEADLIGHT)
        if s == -1 and kind == "pickup":
            v._end(rubber, -h - 0.007, -0.14, 0.14, tail - 0.18, tail - 0.114, -1, v.TRIM)
    if estate or kind == "hatch":
        v._box(body, rr - 0.14, rr + 0.1, -w + 0.21, w - 0.21, top - 0.024, top + 0.018, paint)
        v._end(rear_lights, rr - 0.143, -0.18, 0.18, top - 0.018, top + 0.009, -1, v.TAILLIGHT)
    if kind == "pickup":
        v._box(body, -h + 0.04, -h + 0.15, -w + 0.12, w - 0.12, tail - 0.05, tail + 0.105, paint)
        for y in np.linspace(-w + 0.19, w - 0.19, 11):
            v._box(rubber, -h + 0.15, back - 0.08, y - 0.021, y + 0.021, tail + 0.03, tail + 0.049, v.TRIM)
        v._box(rubber, -h + 0.15, back - 0.08, -w + 0.12, w - 0.12, tail + 0.021, tail + 0.03, v.WELL)
        for a in (-1, 1):
            v._box(body, -h + 0.07, back, *sorted((a * (w - 0.14), a * (w - 0.05))), tail - 0.05, tail + 0.105, paint)
    if touring and kind == "pickup":
        # Barra deportiva anclada a los costados de la caja.
        for s in (-1, 1):
            y = s * (w - 0.105)
            beam(alloy, (back - 0.16, y, tail + 0.10), (back - 0.24, y, top - 0.09), 0.064, v.RIM)
            beam(alloy, (back - 0.91, y, tail + 0.10), (back - 0.24, y, top - 0.09), 0.064, v.RIM)
        beam(alloy, (back - 0.24, 0.105 - w, top - 0.09), (back - 0.24, w - 0.105, top - 0.09), 0.064, v.RIM)
    if touring and estate:
        for x in (rr + 0.36, rf - 0.34):
            beam(rubber, (x, 0.26 - w, top + 0.05), (x, w - 0.26, top + 0.05), 0.04, v.TRIM)
    if sign:
        mid = (rf + rr) / 2
        v._box(body, mid - 0.23, mid + 0.23, -0.27, 0.27, top + 0.01, top + 0.22, sign)
    result = {"paint": body, "rubber": rubber, "alloy": alloy, "headlights": lights, "taillights": rear_lights}
    if ultra:
        for s in (-1, 1):
            y = s * 0.36
            v._box(rubber, rf - 0.38, rf - 0.18, y - 0.23, y + 0.23, belt - 0.08, top - 0.24, (0.045, 0.048, 0.057))
            v._box(rubber, rf - 0.38, rf - 0.23, y - 0.13, y + 0.13, top - 0.24, top - 0.105, (0.058, 0.062, 0.069))
            if kind != "pickup":
                x = max(rr + 0.15, rf - 1.23)
                v._box(rubber, x - 0.08, x + 0.08, y - 0.24, y + 0.24, tail - 0.05, top - 0.25, v.TRIM)
                v._box(rubber, x - 0.055, x + 0.055, y - 0.115, y + 0.115, top - 0.25, top - 0.145, v.TYRE)
        v._box(rubber, cowl - 0.33, cowl - 0.055, -w + 0.13, w - 0.13, belt - 0.09, belt + 0.046, v.WELL)

        # El puesto de conducción va al lado opuesto a la vereda.
        def rim(a):
            return (cowl - 0.39, -curb_side * 0.36 + 0.165 * math.cos(a), belt + 0.055 + 0.165 * math.sin(a))

        for t in np.linspace(0, math.tau, 16, endpoint=False):
            beam(rubber, rim(t), rim(t + math.pi / 8), 0.026, v.TRIM)
        result["tinted"] = glass
    else:
        result["glass"] = glass
    return result
