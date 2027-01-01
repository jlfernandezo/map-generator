"""Buques civiles. Eslora, manga y calado en metros (referencias en docs/buques.md)."""

import numpy as np

from . import harbour_art as art
from . import waterscape
from .deck_gear import Deck
from .osm import parse_length

SPECS = {
    "container": (150.17, 21.80, 7.20),
    "bulk": (179.96, 30.0, 9.82),
    "tanker": (140.85, 16.70, 4.20),
    "tug": (27.59, 12.93, 5.8),
    "ferry": (23.2, 5.6, 1.0),
    "fishing": (26.45, 7.0, 3.45),
    "yacht": (12.67, 3.87, 0.94),
    "pilot": (15.4, 5.0, 1.3),
    "research": (36.0, 9.0, 3.6),
    "cargo": (89.8, 12.5, 5.0),
    "skiff": (7.2, 2.08, 0.43),
    "passenger": (10.8, 3.46, 0.78),
    "seiner": (15.8, 5.1, 1.9),
    "harbour_tug": (16.76, 5.94, 2.25),
    "flybridge": (16.9, 4.8, 1.31),
}

PROFILES = {
    "tug": [0.72, 0.98, 1.0, 1.0, 0.98, 0.75, 0.12],
    "harbour_tug": [0.53, 0.86, 1.0, 1.0, 0.9, 0.58, 0.16],
    "ferry": [0.3, 0.86, 1.0, 1.0, 0.95, 0.68, 0.3],
    "yacht": [0.83, 0.95, 1.0, 0.98, 0.78, 0.44, 0.02],
    "flybridge": [0.88, 0.98, 1.0, 0.99, 0.76, 0.42, 0.04],
    "skiff": [0.58, 0.8, 0.95, 1.0, 0.82, 0.45, 0.03],
    "pilot": [0.86, 0.95, 1.0, 1.0, 0.83, 0.56, 0.08],
    "research": [0.89, 0.99, 1.0, 1.0, 0.83, 0.47, 0.05],
    "passenger": [0.8, 0.92, 1.0, 0.99, 0.82, 0.53, 0.03],
    "seiner": [0.67, 0.9, 1.0, 0.98, 0.79, 0.41, 0.03],
    "fishing": [0.74, 0.92, 1.0, 1.0, 0.86, 0.55, 0.06],
}


def dimensions(kind, length):
    """Francobordo a media eslora y altura de la borda, en metros."""
    base = float(np.clip(length * 0.045, 0.8, 9))
    return {
        "skiff": (0.28, 0.42),
        "passenger": (0.54, 0.43),
        "yacht": (0.72, 0.34),
        "pilot": (0.85, 0.32),
        "tug": (1.85, 0.64),
    }.get(kind, (base, 1.1 if length >= 40 else 0.5))


def berth(tags):
    """Solo asignar carga o servicio por una indicación explícita del amarre."""
    for key in (
        "seamark:berth:category",
        "mooring",
        "seamark:harbour:category",
        "cargo",
        "harbour",
        "amenity",
    ):
        value = tags.get(key, "")
        if ";" in value:
            choices = {berth({key: v.strip()}) for v in value.split(";")} - {None}
            if len(choices) == 1:
                return choices.pop()
            continue
        if value in SPECS:
            return value
        kind = {
            "pilot_boat": "pilot",
            "research_vessel": "research",
            "general_cargo": "cargo",
            "water_taxi": "passenger",
            "purse_seiner": "seiner",
            "motor_yacht": "flybridge",
            "dinghy": "skiff",
            "containers": "container",
            "dry_bulk": "bulk",
            "liquid_bulk": "tanker",
            "oil": "tanker",
            "ferry_terminal": "ferry",
            "ferry": "ferry",
            "fishing_boat": "fishing",
            "tugboat": "tug",
            "pleasure": "yacht",
            "houseboat": "barge",
            "narrowboat": "barge",
        }.get(value)
        if kind:
            return kind
    return None


def allowed(tags, dimensions):
    length, beam, _, draft = dimensions
    for key, size in (
        ("maxlength", length),
        ("maxwidth", beam),
        ("maxdraft", draft),
        ("maxdraught", draft),
        ("depth", draft * 1.1),
        ("seamark:berth:minimum_depth", draft * 1.1),
    ):
        raw = (tags.get(key) or "").strip()
        limit = parse_length("0" + raw if raw.startswith((".", ",")) else raw)
        if limit is not None and size > limit:
            return False
    return True


def draft(kind, length, beam):
    if kind not in SPECS:
        return 1.0
    l, b, d = SPECS[kind]
    return d * min(length / l, beam / b)


def outfit(mesh, kind, c, ax, L, B, z, paint, near):
    """Puentes con esquinas achaflanadas, parabrisas inclinados y aparejos de trabajo."""
    side = np.array([-ax[1], ax[0]])
    white, glass, rubber, orange, steel = [
        art.tint(col, paint)
        for col in (
            (0.94, 0.95, 0.93),
            (0.055, 0.18, 0.24),
            (0.09, 0.10, 0.12),
            (0.98, 0.43, 0.06),
            (0.52, 0.63, 0.65),
        )
    ]

    def pt(x, y, h):
        return np.r_[c + ax * (x * L) + side * (y * B), z + h]

    def rod(a, b, w=0.07, col=white):
        art.beam(mesh, pt(*a), pt(*b), w, col)

    def cabin(x, l, b, h, rise, rake):
        corners = np.array(
            [
                [-1, -0.78],
                [-0.85, -1],
                [0.74, -1],
                [1, -0.68],
                [1, 0.68],
                [0.74, 1],
                [-0.85, 1],
                [-1, 0.78],
            ]
        )

        def ring(t):
            return np.array(
                [
                    pt(
                        x + u * l - max(u, 0) * t * rake,
                        v * b * (1 - 0.13 * t),
                        h + t * rise,
                    )
                    for u, v in corners
                ]
            )

        for low, high, col in [(0, 0.34, white), (0.34, 0.86, glass), (0.86, 1, white)]:
            bottom, top = ring(low), ring(high)
            for i in range(8):
                q = np.array([bottom[i - 1], bottom[i], top[i], top[i - 1]])
                normal = np.cross(q[1] - q[0], q[3] - q[0])
                mesh.add(
                    q,
                    normal / np.linalg.norm(normal),
                    [0, 1, 2, 0, 2, 3],
                    q[:, :2] / 4,
                    col,
                )
                if near and col is glass:
                    n = max(1, round(np.linalg.norm(q[1] - q[0]) / 1.45))
                    for t in np.arange(n) / n:
                        art.beam(
                            mesh,
                            q[0] * (1 - t) + q[1] * t,
                            q[3] * (1 - t) + q[2] * t,
                            0.075,
                            white,
                        )
        roof = ring(1)
        if near:
            for i in range(8):
                art.beam(mesh, roof[i - 1], roof[i], 0.14, gear.white)
            if b * B > 1.3 and rise > 1.7:
                for sign in (-1, 1):
                    y = sign * b * 0.889
                    for j in range(5):
                        rod(
                            (x - 0.74 * l, y, h + 0.24 + j * 0.274),
                            (x - 0.51 * l, y, h + 0.24 + j * 0.274),
                            0.034,
                            steel,
                        )
                    for k in (0.51, 0.74):
                        rod((x - k * l, y, h + 0.05), (x - k * l, y, h + rise), 0.042, steel)
                    if kind in ("tug", "fishing", "harbour_tug", "research", "seiner"):
                        rod((x - 0.76 * l, y, h + rise + 0.36), (x + 0.56 * l, y, h + rise + 0.36), 0.036, steel)
                        for a in np.linspace(-0.76, 0.56, 5):
                            rod((x + a * l, y, h + rise), (x + a * l, y, h + rise + 0.36), 0.04, steel)
        mesh.add(
            roof,
            [0, 0, 1],
            np.array([[0, i, i + 1] for i in range(1, 7)]).ravel(),
            roof[:, :2] / 4,
            white,
        )

    h = min(2.6, L * 0.14)
    gear = Deck(mesh, c, ax, L, B, z, paint)
    if kind in ("tug", "harbour_tug", "pilot", "seiner", "passenger"):
        white = gear.gold if kind in ("tug", "passenger") else orange if kind == "pilot" else gear.blue
    if near and kind in PROFILES:
        for sign in (-1, 1):
            for x0 in (-0.32, 0.27):
                gear.drum((x0, 0.36 * sign, 0.245), min(0.11, 0.026 * B), 0.45, gear.black)
                gear.drum((x0, 0.36 * sign, 0.48), min(0.15, 0.031 * B), 0.06, gear.iron)
            if kind not in ("skiff", "yacht", "flybridge", "pilot"):
                for x0 in (-0.22, 0.085):
                    gear.tire((x0, 0.468 * sign, 0.61), 0.295, gear.red)
    if kind in ("passenger", "skiff"):
        # Espejo con motor fueraborda, bancos, regala y toldo de la lancha.
        rod((-0.453, 0, -0.4), (-0.456, 0, 0.79), 0.36, rubber)
        for x0 in np.linspace(-0.29, 0.26, 6 if kind == "passenger" else 3):
            rod((x0, -0.388, 0.36), (x0, 0.388, 0.36), 0.29, gear.gold)
        if kind == "passenger":
            for sign in (-1, 1):
                for x0 in (-0.34, 0, 0.28):
                    rod((x0, 0.39 * sign, 0), (x0, 0.39 * sign, 2.15), 0.07, steel)
                rod(
                    (-0.35, 0.39 * sign, 2.15),
                    (0.29, 0.39 * sign, 2.15),
                    0.11,
                    gear.blue,
                )
            art.box(
                mesh,
                c - ax * 0.03 * L,
                ax,
                0.324 * L,
                0.392 * B,
                z + 2.13,
                z + 2.2,
                gear.blue,
            )
            cabin(0.18, 0.075, 0.19, 0, 1.33, 0.052)
        if near:
            gear.drum((-0.456, 0, 0.83), 0.272, 0.41, rubber)
            for sign in (-1, 1):
                rod(
                    (-0.32, 0.38 * sign, 0.54),
                    (0.22, 0.363 * sign, 0.54),
                    0.052,
                    gear.iron,
                )
                gear.tire((-0.13, 0.33 * sign, 0.51), 0.24, gear.red)
            if kind == "skiff":
                for i in range(5):
                    gear.drum((-0.121, 0, 0.074 + i * 0.075), 0.29, 0.082, gear.blue)
                for x0 in np.linspace(-0.38, 0.26, 12):
                    rod((x0, -0.34, 0.015), (x0, 0.34, 0.015), 0.04, gear.iron)
        return
    if kind in ("pilot", "harbour_tug", "seiner", "research", "flybridge"):
        if kind == "pilot":
            cabin(0.025, 0.243, 0.327, 0, h, 0.022)
            for sign in (-1, 1):
                rod(
                    (-0.404, sign * 0.455, 0.03),
                    (0.192, sign * 0.455, 0.03),
                    0.34,
                    rubber,
                )
                rod(
                    (0.192, sign * 0.455, 0.03),
                    (0.406, sign * 0.255, 0.14),
                    0.28,
                    rubber,
                )
            if near:
                gear.signals(-0.07, h, 1.61)
                for sign in (-1, 1):
                    gear.drum((-0.317, sign * 0.24, 0.78), 0.24, 1.4, gear.white)
                    gear.tire((-0.158, sign * 0.33, 0.73), 0.29, gear.red)
        elif kind == "flybridge":
            cabin(-0.066, 0.301, 0.376, 0, h, 0.116)
            cabin(-0.059, 0.172, 0.282, h, 1.25, 0.073)
            for sign in (-1, 1):
                rod(
                    (-0.216, 0.23 * sign, h + 1.19),
                    (-0.131, 0.24 * sign, h + 2.41),
                    0.174,
                )
            rod((-0.131, -0.245, h + 2.41), (-0.131, 0.245, h + 2.41), 0.16)
            if near:
                gear.signals(-0.135, h + 2.46, 1.1)
                for i in range(8):
                    rod(
                        (-0.457 + i * 0.011, -0.31, i * 0.269),
                        (-0.457 + i * 0.011, -0.14, i * 0.269),
                        0.135,
                        gear.iron,
                    )
                for x0 in (0.23, 0.26, 0.29):
                    rod((x0, -0.21, 0.38), (x0, 0.21, 0.38), 0.39)
        elif kind == "harbour_tug":
            cabin(-0.016, 0.195, 0.299, 0, h, 0.028)
            cabin(0.093, 0.109, 0.25, h, 1.75, -0.024)
            rod((-0.18, 0, h), (-0.217, 0, h + 2.12), 0.74, rubber)
            if near:
                gear.signals(0.087, h + 1.75, 2.0)
                gear.winch(-0.312, 1.72, 0.59)
        else:
            cabin(0.138, 0.161, 0.364, 0, h, 0.014)
            if kind == "research":
                cabin(0.135, 0.132, 0.31, h, h, -0.026)
                for sign in (-1, 1):
                    rod(
                        (-0.467, sign * 0.39, 0),
                        (-0.446, sign * 0.294, 6.45),
                        0.36,
                        orange,
                    )
                rod((-0.446, -0.32, 6.45), (-0.446, 0.32, 6.45), 0.36, orange)
            else:
                rod((-0.08, 0, 0), (-0.08, 0, 6.7), 0.185, gear.gold)
                rod((-0.08, 0, 5.7), (-0.34, 0.32, 4.76), 0.145, gear.gold)
                rod((-0.08, 0, 6.7), (-0.34, 0.32, 4.76), 0.039, rubber)
            if near:
                gear.signals(0.1, h * (2 if kind == "research" else 1), 2.25)
                gear.winch(-0.18, B * 0.28, 0.73)
                if kind == "research":
                    gear.davit(-0.092, 0.32, 3.84, 0.201)
                    for i in range(7):
                        gear.drum((-0.314, 0.1 * (i - 3), 0.78), 0.263, 1.56, gear.blue)
                else:
                    # Pasteca suspendida y dos ramales del paño hasta la pila de red.
                    gear.tire((-0.34, 0.32, 4.29), 0.456, rubber)
                    rod((-0.34, 0.32, 4.76), (-0.34, 0.32, 4.55), 0.086, steel)
                    for sign in (-1, 1):
                        rod(
                            (-0.34 + sign * 0.022, 0.32, 4.25),
                            (-0.34 + sign * 0.037, 0.082, 1.15),
                            0.064,
                            gear.blue,
                        )
                        rod((-0.08, 0, 6.58), (-0.19, sign * 0.41, 0.49), 0.032, steel)
                    for i in range(9):
                        gear.drum(
                            (-0.339, 0, 0.115 + i * 0.13),
                            1.19 - i * 0.049,
                            0.163,
                            gear.blue if i % 2 else gear.iron,
                        )
                        gear.drum(
                            (-0.339 + 0.066 * np.cos(i), 0.195 * np.sin(i), 1.03),
                            0.157,
                            0.28,
                            orange,
                        )
    if near and kind in ("tug", "harbour_tug", "fishing", "research", "seiner"):
        radius = min(0.85, 0.091 * B)
        for sign in (-1, 1):
            for x0 in np.linspace(-0.29, 0.174, 6):
                gear.tire((x0, 0.478 * sign, -0.055), radius, gear.black)
                rod(
                    (x0 - 0.012, 0.469 * sign, 0.49),
                    (x0, 0.474 * sign, 0.07),
                    0.044,
                    gear.iron,
                )
    if near and kind == "tug":
        gear.winch(-0.297, 3.9, 1.26)
        gear.winch(0.283, 3.05, 0.94)
        for sign in (-1, 1):
            gear.drum((-0.198, 0.21 * sign, h * 2.62), 0.52, 1.37, rubber)
            rod(
                (0.019, sign * 0.16, 2 * h),
                (0.019, sign * 0.16, 2 * h + 0.74),
                0.19,
                gear.red,
            )
            rod(
                (0.019, sign * 0.16, 2 * h + 0.74),
                (0.061, sign * 0.16, 2 * h + 0.91),
                0.177,
                gear.red,
            )
    if near and kind == "fishing":
        gear.winch(-0.231, 3.44, 1.154)
        # Dos cables del tambor al pórtico, con roldanas a ambos lados y retorno recogido.
        for sign in (-1, 1):
            y = sign * 0.237
            gear.turn(
                (-0.39, y, 4.75),
                [(0.11, -0.085), (0.265, -0.085), (0.265, 0.085), (0.11, 0.085)],
                gear.iron,
                "y",
                10,
            )
            rod((-0.39, y, 5.0), (-0.39, y, 4.75), 0.076, steel)
            rod((-0.231, sign * 0.151, 2.23), (-0.39, y, 4.98), 0.054, rubber)
            rod((-0.399, y, 4.8), (-0.446, sign * 0.327, 0.46), 0.048, rubber)
            rod((-0.06, 0, 7.97), (0.255, sign * 0.348, 0.49), 0.035, steel)
        gear.davit(-0.066, 0.32, 3.87, 0.146)
        for i in range(13):
            gear.drum(
                (-0.42, 0.046 * (i - 6), 0.42 + 0.14 * np.sin(i)),
                0.147,
                0.32,
                gear.gold,
            )
    if near and kind == "ferry":
        for sign in (-1, 1):
            for x0 in (-0.28, -0.189, -0.098):
                gear.drum((x0, sign * 0.269, h + 0.31), 0.31, 1.64, gear.white, "x")
            for x0 in (-0.327, 0.236):
                rod(
                    (x0, sign * 0.425, 0),
                    (x0, sign * 0.425, h * 0.94),
                    0.193,
                    gear.blue,
                )

    if kind == "yacht":
        h *= 0.82
        cabin(-0.055, 0.29, 0.39, 0, h, 0.16)
        if near:
            # Solárium, banco de popa tapizado, escotilla y pórtico del radar.
            for x, l, b, base in (
                (0.26, 0.085, 0.265, 0.27),
                (-0.39, 0.048, 0.31, 0.38),
            ):
                art.box(mesh, c + ax * L * x, ax, L * l, B * b, z + 0.06, z + base, white)
                for s in (-1, 1):
                    art.box(
                        mesh,
                        c + ax * L * x + side * s * B * b * 0.5,
                        ax,
                        L * l,
                        B * b * 0.47,
                        z + base,
                        z + base + 0.09,
                        art.tint((0.86, 0.77, 0.64), paint),
                    )
            art.box(
                mesh,
                c - ax * 0.05 * L,
                ax,
                0.055 * L,
                0.21 * B,
                z + h,
                z + h + 0.034,
                glass,
            )
            for s in (-1, 1):
                rod((-0.24, s * 0.28, h), (-0.15, s * 0.23, h + 0.38), 0.1)
            rod((-0.15, -0.23, h + 0.38), (-0.15, 0.23, h + 0.38), 0.1)
        rod((-0.14, 0, h), (-0.19, 0, h + 0.68), 0.12)
        rod((-0.19, -0.13, h + 0.68), (-0.19, 0.13, h + 0.68), 0.13)
    elif kind == "ferry":
        cabin(-0.035, 0.36, 0.435, 0, h, 0.045)
        cabin(0.16, 0.095, 0.32, h, h * 0.74, -0.017)
        for s in (-1, 1):
            rod((-0.39, s * 0.46, 0.1), (0.28, s * 0.46, 0.1), 0.19, orange)
    elif kind == "tug":
        cabin(0.05, 0.19, 0.31, 0, h, 0.03)
        cabin(0.09, 0.13, 0.265, h, h, -0.022)
        for s in (-1, 1):
            rod((-0.12, s * 0.21, h), (-0.19, s * 0.21, h * 2.45), 0.78, orange)
            rod((-0.19, s * 0.21, h * 2.45), (-0.2, s * 0.21, h * 2.64), 0.73, rubber)
            rod((-0.41, s * 0.485, -0.1), (0.23, s * 0.485, -0.1), 0.46, rubber)
            if near:
                for x in np.linspace(-0.35, 0.19, 8):
                    rod((x, s * 0.48, -0.73), (x, s * 0.48, 0.35), 0.45, rubber)
        if not near:
            rod((-0.27, -0.12, 0.66), (-0.27, 0.12, 0.66), 1.15, steel)
    elif kind == "fishing":
        cabin(0.13, 0.16, 0.38, 0, h, 0.02)
        cabin(0.14, 0.115, 0.32, h, h * 0.86, -0.03)
        for s in (-1, 1):
            rod((-0.31, s * 0.39, 0), (-0.39, s * 0.33, 5), 0.23, orange)
            rod((-0.16, s * 0.39, 0), (-0.39, s * 0.33, 5), 0.12, steel)
            rod((-0.39, s * 0.33, 5), (-0.06, 0, 8), 0.046, rubber)
        rod((-0.39, -0.34, 5), (-0.39, 0.34, 5), 0.24, orange)
        rod((-0.06, 0, 0), (-0.06, 0, 8.1), 0.16)
        if not near:
            rod((-0.23, -0.24, 0.77), (-0.23, 0.24, 0.77), 1.45, steel)
    elif kind == "tanker" and near:
        for s in (-1, 1):
            for x in (-0.05, 0, 0.05):
                rod((x, 0, 1.23), (x, s * 0.39, 1.23), 0.3, steel)
                rod((x, s * 0.39, 0.92), (x, s * 0.39, 1.63), 0.46, orange)
            rod((-0.26, s * 0.12, 2.45), (0.32, s * 0.12, 2.45), 0.09)
            for x in np.linspace(-0.26, 0.32, 12):
                rod((x, s * 0.12, 0), (x, s * 0.12, 2.45), 0.1, white)
    if near and kind in ("tug", "ferry", "fishing"):
        x = {"tug": 0.09, "ferry": 0.16, "fishing": 0.14}[kind]
        gear.signals(x, h * {"ferry": 1.74, "tug": 2, "fishing": 1.86}[kind], 3)


# La malla de agua sube 12 cm para evitar z-fighting con el terreno.
RENDER_OFFSET = getattr(waterscape, "RENDER_OFFSET", 0.12)


def float_nodes(name, near, far, pose, dimensions, surfaces, terrain, shore):
    """Pivote en la línea de flotación. La pendiente se mide antes de aplicar el offset visual."""
    import shapely

    from .gltf import Node

    x, y, yaw = pose
    length, beam, depth = dimensions
    for profile, body in surfaces:
        if not shapely.intersects_xy(body["geom"], x, y):
            continue
        slope = [0.0, 0.0]
        if "level" in body:
            level = float(body["level"])
        else:
            dx, dy = np.cos(yaw) * length * 0.35, np.sin(yaw) * length * 0.35
            ex, ey = -np.sin(yaw) * beam * 0.35, np.cos(yaw) * beam * 0.35
            level, bow, stern, left, right = terrain.sample(
                np.array([x, x + dx, x - dx, x + ex, x - ex]),
                np.array([y, y + dy, y - dy, y + ey, y - ey]),
            )
            slope = [
                float((bow - stern) / (0.7 * length)),
                float((left - right) / (0.7 * beam)),
            ]
        if not np.isfinite([level, *slope]).all():
            return
        data = {
            "length": length,
            "beam": beam,
            "draft": depth,
            "profile": profile,
            "level": level,
            "render_offset": RENDER_OFFSET,
            "slope": slope,
            "shore": shore,
        }
        switch = max(65.0, length * 6)
        end = max(700.0, length * 20)
        for suffix, mesh, start, stop in [
            ("near", near, 0, switch if far else end),
            ("far", far, switch, end),
        ]:
            if mesh:
                extras = {"mapgen_vessel": data, "mapgen_range": stop, "mapgen_margin": 0.0}
                if start:
                    extras.update(mapgen_range_begin=start, mapgen_shadow=False)
                yield Node(
                    name + "_" + suffix,
                    mesh,
                    placement=(x, y, level + RENDER_OFFSET, yaw),
                    extras=extras,
                )
        return


def contextual_moorings(rows, features, piers):
    """Usar el uso del pantalán o de la dársena solo sobre amarres cartografiados."""
    zones = [(f.geom, berth(f.tags)) for f in features if f.geom.area and berth(f.tags)]
    result = []
    for kind, geom, tags in rows:
        if tags.get("mooring") == "no":
            continue
        if kind != "marina" and not berth(tags):
            matches = {service for zone, service in zones if zone.covers(geom.representative_point())}
            if len(matches) == 1:
                tags = {**tags, "seamark:harbour:category": matches.pop()}
        result.append((kind, geom, tags))
    # En OSM un ferry puede estar etiquetado en el propio muelle, sin mooring=*.
    for f, mask in piers:
        if not berth(f.tags) or f.tags.get("mooring") == "no" or mask.geom_type != "Polygon":
            continue
        if not any(g.equals(mask.exterior) and k == "line" for k, g, _ in rows):
            result.append(("line", mask.exterior, f.tags))
    return result


def enamel():
    """Esmalte con desgaste fino y escurrimientos. Un solo juego de mapas por GLB."""
    from PIL import Image

    from . import catalog as material_catalog

    rng = np.random.default_rng(92)

    def noise(w, h):
        return np.asarray(
            Image.fromarray(rng.normal(size=(h, w)).astype("f")).resize((512, 512), Image.Resampling.BICUBIC)
        )

    marks = noise(137, 17)
    runoff = np.maximum(marks + 0.32 * noise(512, 128) - 1.12, 0)
    grain = noise(512, 512)
    dirt = np.maximum(noise(32, 24) + grain * 0.47, 0)
    albedo = 247 + grain[:, :, None] * 6 - dirt[:, :, None] * 14 - runoff[:, :, None] * np.array([24, 45, 57])
    rough = np.clip(132 + dirt * 36 + runoff * 27 + grain * 13, 40, 245)
    return {
        "image": art._jpeg(albedo, 92),
        "repeat": True,
        "normal_image": material_catalog.normal_from_height(128.0 + grain * 1.1 - dirt * 1.8, 0.6),
        "orm_image": art._jpeg(np.stack([255.0 - dirt * 7, rough, np.full_like(dirt, 27.0)], axis=-1)),
        "metallic": 1.0,
        "roughness": 1.0,
    }
