"""Buques civiles. Eslora, manga y calado en metros (referencias en docs/buques.md)."""

import numpy as np
from . import harbour_art as art, waterscape
from .osm import parse_length

SPECS = {
    "container": (150.17, 21.80, 7.20),
    "bulk": (180.0, 30.0, 10.0),
    "tanker": (140.85, 16.70, 4.20),
    "tug": (27.59, 12.93, 5.5),
    "ferry": (23.2, 5.6, 1.4),
    "fishing": (26.45, 7.0, 3.45),
    "yacht": (12.67, 3.87, 1.0),
}


def berth(tags):
    """Solo asignar carga o servicio por una indicación explícita del amarre."""
    for key in ("seamark:berth:category", "mooring", "cargo", "harbour", "seamark:harbour:category", "amenity"):
        value = tags.get(key, "")
        if ";" in value:
            choices = {berth({key: v.strip()}) for v in value.split(";")} - {None}
            if len(choices) == 1:
                return choices.pop()
            continue
        if value in SPECS:
            return value
        kind = {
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
        limit = parse_length(tags.get(key))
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
            [[-1, -0.78], [-0.85, -1], [0.74, -1], [1, -0.68], [1, 0.68], [0.74, 1], [-0.85, 1], [-1, 0.78]]
        )

        def ring(t):
            return np.array(
                [pt(x + u * l - max(u, 0) * t * rake, v * b * (1 - 0.13 * t), h + t * rise) for u, v in corners]
            )

        for low, high, col in [(0, 0.34, white), (0.34, 0.86, glass), (0.86, 1, white)]:
            bottom, top = ring(low), ring(high)
            for i in range(8):
                q = np.array([bottom[i - 1], bottom[i], top[i], top[i - 1]])
                normal = np.cross(q[1] - q[0], q[3] - q[0])
                mesh.add(q, normal / np.linalg.norm(normal), [0, 1, 2, 0, 2, 3], q[:, :2] / 4, col)
                if near and col is glass:
                    n = max(1, round(np.linalg.norm(q[1] - q[0]) / 1.45))
                    for t in np.arange(n) / n:
                        art.beam(mesh, q[0] * (1 - t) + q[1] * t, q[3] * (1 - t) + q[2] * t, 0.075, white)
        roof = ring(1)
        mesh.add(roof, [0, 0, 1], np.array([[0, i, i + 1] for i in range(1, 7)]).ravel(), roof[:, :2] / 4, white)

    h = min(2.6, L * 0.14)
    if kind == "yacht":
        h *= 0.82
        cabin(-0.055, 0.29, 0.39, 0, h, 0.16)
        if near:
            # Solárium, banco de popa tapizado, escotilla y pórtico del radar.
            for x, l, b, base in ((0.26, 0.085, 0.265, 0.27), (-0.39, 0.048, 0.31, 0.38)):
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
            art.box(mesh, c - ax * 0.05 * L, ax, 0.055 * L, 0.21 * B, z + h, z + h + 0.034, glass)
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
        rod((x, 0, 1.7 * h), (x, 0, 2 * h + 3), 0.12)
        rod((x, -0.16, 2 * h + 2), (x, 0.16, 2 * h + 2), 0.12)


# La malla de agua sube 12 cm para evitar z-fighting con el terreno.
RENDER_OFFSET = getattr(waterscape, "RENDER_OFFSET", 0.12)


def float_nodes(name, near, far, pose, dimensions, surfaces, terrain, shore):
    """Pivote en la línea de flotación. La pendiente se mide antes de aplicar el offset visual."""
    from .gltf import Node
    import shapely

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
                np.array([x, x + dx, x - dx, x + ex, x - ex]), np.array([y, y + dy, y - dy, y + ey, y - ey])
            )
            slope = [float((bow - stern) / (0.7 * length)), float((left - right) / (0.7 * beam))]
        if not np.isfinite([level, *slope]).all():
            return
        data = dict(
            length=length,
            beam=beam,
            draft=depth,
            profile=profile,
            level=level,
            render_offset=RENDER_OFFSET,
            slope=slope,
            shore=shore,
        )
        switch = max(65.0, length * 6)
        end = max(700.0, length * 20)
        for suffix, mesh, start, stop in [("near", near, 0, switch if far else end), ("far", far, switch, end)]:
            if mesh:
                extras = dict(mapgen_vessel=data, mapgen_range=stop, mapgen_margin=0.0)
                if start:
                    extras.update(mapgen_range_begin=start, mapgen_shadow=False)
                yield Node(name + "_" + suffix, mesh, placement=(x, y, level + RENDER_OFFSET, yaw), extras=extras)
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
                tags = {**tags, "seamark:berth:category": matches.pop()}
        result.append((kind, geom, tags))
    # En OSM un ferry puede estar etiquetado en el propio muelle, sin mooring=*.
    for f, mask in piers:
        if not berth(f.tags) or f.tags.get("mooring") == "no" or mask.geom_type != "Polygon":
            continue
        if not any(g.equals(mask.exterior) and k == "line" for k, g, _ in rows):
            result.append(("line", mask.exterior, f.tags))
    return result
