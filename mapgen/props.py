"""Modelos para poblar el mapa: árboles por especie y mobiliario urbano.

Cada modelo se construye una sola vez, con la base en el origen y en metros, y luego
se repite con instanciado. Devuelven ``{clave de material: MeshBuilder}``; las claves
son ``leaves``, ``bark`` y ``props`` (este último solo usa color por vértice).
"""

from __future__ import annotations

import math

import numpy as np

from .gltf import MeshBuilder

Model = dict[str, MeshBuilder]


# ------------------------------------------------------------------ primitivas


def _icosphere(level: int = 1) -> tuple[np.ndarray, np.ndarray]:
    phi = (1 + 5**0.5) / 2
    verts = [[-1, phi, 0], [1, phi, 0], [-1, -phi, 0], [1, -phi, 0], [0, -1, phi], [0, 1, phi],
             [0, -1, -phi], [0, 1, -phi], [phi, 0, -1], [phi, 0, 1], [-phi, 0, -1], [-phi, 0, 1]]  # fmt: skip
    faces = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
             [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5],
             [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]]  # fmt: skip
    verts = [np.array(v, dtype=np.float64) / np.linalg.norm(v) for v in verts]
    for _ in range(level):
        cache: dict[tuple[int, int], int] = {}

        def midpoint(a: int, b: int) -> int:
            key = (min(a, b), max(a, b))
            if key not in cache:
                m = verts[a] + verts[b]
                verts.append(m / np.linalg.norm(m))
                cache[key] = len(verts) - 1
            return cache[key]

        split = []
        for a, b, c in faces:
            ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
            split += [[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]]
        faces = split
    return np.array(verts), np.array(faces)


_SPHERE = _icosphere(1)
_COARSE = _icosphere(0)  # 20 caras: para matorrales, que son muchos y chicos


def blob(mesh: MeshBuilder, centre, radii, rng: np.random.Generator, colour, lump: float = 0.22, shade_from: float = 0.55, sphere=None):
    """Masa de follaje: esfera deformada, más oscura por abajo, con UV para textura de hojas."""
    unit, faces = sphere or _SPHERE
    lumps = 1.0 + rng.uniform(-lump, lump, (len(unit), 1))
    pts = unit * lumps * np.asarray(radii, dtype=np.float64) + np.asarray(centre, dtype=np.float64)
    normals = unit / np.asarray(radii, dtype=np.float64)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    scale = float(np.mean(radii))
    uv = np.column_stack([np.arctan2(unit[:, 1], unit[:, 0]) / (2 * np.pi) * 3.0, unit[:, 2] * 0.75]) * max(1.0, scale / 1.5)
    shade = shade_from + (1 - shade_from) * (unit[:, 2:3] + 1) / 2
    mesh.add(pts, normals, faces.ravel(), uv + rng.uniform(0, 1, 2), np.asarray(colour) * shade)


def tube(mesh: MeshBuilder, path, radii, sides: int = 6, colour=(1.0, 1.0, 1.0), cap: bool = False, uv_scale: float = 1.0):
    """Tubo a lo largo de una serie de puntos, con un radio por punto."""
    path = np.asarray(path, dtype=np.float64)
    radii = np.broadcast_to(np.asarray(radii, dtype=np.float64), (len(path),))
    tangents = np.gradient(path, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
    ang = np.arange(sides + 1) * 2 * np.pi / sides
    positions, normals, uvs = [], [], []
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    for p, r, t, d in zip(path, radii, tangents, along):
        ref = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        a = np.cross(t, ref)
        a /= np.linalg.norm(a)
        b = np.cross(t, a)
        ring = np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b
        positions.append(p + ring * r)
        normals.append(ring)
        uvs.append(np.column_stack([ang / (2 * np.pi) * 2.0, np.full(sides + 1, d * uv_scale)]))
    idx = []
    w = sides + 1
    for k in range(len(path) - 1):
        for s in range(sides):
            a0, a1, b0, b1 = k * w + s, k * w + s + 1, (k + 1) * w + s, (k + 1) * w + s + 1
            idx += [a0, b0, a1, a1, b0, b1]
    mesh.add(np.vstack(positions), np.vstack(normals), idx, np.vstack(uvs), colour)
    if cap:
        top = positions[-1][:-1]
        mesh.add(np.vstack([top, path[-1]]), tangents[-1], [v for s in range(sides) for v in (s, sides, (s + 1) % sides)], None, colour)


def box_mesh(mesh: MeshBuilder, lo, hi, colour):
    """Caja alineada a los ejes entre las esquinas ``lo`` y ``hi``."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    faces = [
        ([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [0, 0, 1]),
        ([x0, y1, z0], [x1, y1, z0], [x1, y0, z0], [x0, y0, z0], [0, 0, -1]),
        ([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [0, -1, 0]),
        ([x1, y1, z0], [x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [0, 1, 0]),
        ([x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1], [1, 0, 0]),
        ([x0, y1, z0], [x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [-1, 0, 0]),
    ]
    for a, b, c, d, n in faces:
        mesh.add([a, b, c, d], np.array(n, dtype=np.float32), [0, 1, 2, 0, 2, 3], None, colour)


# --------------------------------------------------------------------- árboles

BARK = (0.75, 0.70, 0.66)


def tree_broadleaf(seed: int, height: float = 9.0) -> Model:
    """Árbol de hoja ancha: tronco curvo, ramas y una copa hecha de varias masas."""
    rng = np.random.default_rng(seed)
    leaves, bark = MeshBuilder(), MeshBuilder()
    trunk_h = height * rng.uniform(0.3, 0.4)
    lean = rng.uniform(-0.25, 0.25, 2)
    path = [[0, 0, -0.4], [lean[0] * 0.2, lean[1] * 0.2, trunk_h * 0.5], [lean[0], lean[1], trunk_h]]
    base_r = height * 0.03
    tube(bark, path, [base_r * 1.5, base_r, base_r * 0.8], 7, BARK, uv_scale=0.4)
    top = np.array(path[-1])
    crown_r = height * rng.uniform(0.26, 0.33)
    crown_c = top + [0, 0, (height - trunk_h) * 0.5]
    tint = np.array([1.0, 1.0, 1.0]) * rng.uniform(0.85, 1.1)
    blob(leaves, crown_c, [crown_r * 0.85, crown_r * 0.85, (height - trunk_h) * 0.5], rng, tint)
    for k in range(5):
        ang = k * 2 * np.pi / 5 + rng.uniform(-0.4, 0.4)
        reach = crown_r * rng.uniform(0.55, 0.85)
        centre = crown_c + [math.cos(ang) * reach, math.sin(ang) * reach, rng.uniform(-0.3, 0.2) * crown_r]
        size = crown_r * rng.uniform(0.5, 0.7)
        blob(leaves, centre, [size, size, size * rng.uniform(0.75, 0.95)], rng, tint * rng.uniform(0.85, 1.12))
        tube(bark, [top - [0, 0, trunk_h * 0.15], (top + centre) / 2 + [0, 0, -0.15 * crown_r], centre], [base_r * 0.6, base_r * 0.4, base_r * 0.2], 5, BARK, uv_scale=0.4)
    return {"leaves": leaves, "bark": bark}


def tree_conifer(seed: int, height: float = 12.0) -> Model:
    """Conífera: faldas cónicas escalonadas con borde irregular."""
    rng = np.random.default_rng(seed)
    leaves, bark = MeshBuilder(), MeshBuilder()
    tube(bark, [[0, 0, -0.4], [0, 0, height * 0.9]], [height * 0.022, height * 0.004], 6, BARK, uv_scale=0.4)
    tiers, sides = 5, 9
    start = height * 0.16
    tint = np.array([0.72, 0.85, 0.78]) * rng.uniform(0.85, 1.05)
    for t in range(tiers):
        f = t / (tiers - 1)
        z0 = start + (height - start) * f * 0.8
        z1 = min(height, z0 + (height - start) * (0.42 - 0.12 * f))
        radius = height * 0.2 * (1 - 0.72 * f)
        ang = np.arange(sides + 1) * 2 * np.pi / sides + rng.uniform(0, 1)
        wobble = 1 + rng.uniform(-0.18, 0.18, sides + 1)
        wobble[-1] = wobble[0]
        droop = rng.uniform(-0.25, 0.05, sides + 1) * radius
        droop[-1] = droop[0]
        rim = np.column_stack([np.cos(ang) * radius * wobble, np.sin(ang) * radius * wobble, z0 + droop])
        apex = np.tile([0.0, 0.0, z1], (sides + 1, 1))
        slope = radius / max(0.1, z1 - z0)
        normals = np.column_stack([np.cos(ang), np.sin(ang), np.full(sides + 1, slope)])
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        uv_rim = np.column_stack([ang / (2 * np.pi) * 4, np.zeros(sides + 1)])
        uv_apex = np.column_stack([ang / (2 * np.pi) * 4, np.full(sides + 1, 1.2)])
        idx = [v for s in range(sides) for v in (s, s + 1, sides + 1 + s)]
        colours = np.vstack([np.tile(tint * 0.6, (sides + 1, 1)), np.tile(tint, (sides + 1, 1))])
        leaves.add(np.vstack([rim, apex]), np.vstack([normals, normals]), idx, np.vstack([uv_rim, uv_apex]), colours)
    return {"leaves": leaves, "bark": bark}


def tree_palm(seed: int, height: float = 11.0) -> Model:
    """Palmera: tronco delgado y curvo, con hojas arqueadas de dos caras."""
    rng = np.random.default_rng(seed)
    leaves, bark = MeshBuilder(), MeshBuilder()
    bend = rng.uniform(-0.6, 0.6, 2)
    steps = np.linspace(0, 1, 6)
    path = np.column_stack([bend[0] * steps**2, bend[1] * steps**2, -0.4 + (height * 0.86 + 0.4) * steps])
    tube(bark, path, np.linspace(height * 0.03, height * 0.02, 6), 7, (0.7, 0.66, 0.6), uv_scale=0.5)
    top = path[-1]
    fronds = 11
    tint = np.array([0.8, 0.95, 0.7])
    for k in range(fronds):
        ang = k * 2 * np.pi / fronds + rng.uniform(-0.2, 0.2)
        length = height * rng.uniform(0.26, 0.34)
        rise = rng.uniform(0.15, 0.75)
        out = np.array([math.cos(ang), math.sin(ang), 0.0])
        side = np.array([-math.sin(ang), math.cos(ang), 0.0])
        ts = np.linspace(0, 1, 6)
        spine = top + out * length * ts[:, None] + np.array([0, 0, 1.0]) * (length * (rise * ts - (0.6 + rise) * ts**2))[:, None]
        width = length * 0.2 * np.sin(np.pi * np.clip(ts * 0.92 + 0.08, 0, 1))
        left = spine + side * width[:, None] - [0, 0, 0.12 * length] * (width / width.max())[:, None]
        right = spine - side * width[:, None] - [0, 0, 0.12 * length] * (width / width.max())[:, None]
        pts = np.vstack([left, spine, right])
        n = len(ts)
        uv = np.vstack([np.column_stack([ts * 2, np.zeros(n)]), np.column_stack([ts * 2, np.full(n, 0.5)]), np.column_stack([ts * 2, np.ones(n)])])
        idx = []
        for i in range(n - 1):
            for a, b in ((0, n), (n, 2 * n)):
                idx += [a + i, b + i, a + i + 1, a + i + 1, b + i, b + i + 1]
        idx = np.array(idx)
        colours = np.tile(tint * rng.uniform(0.8, 1.1), (len(pts), 1)) * (0.65 + 0.35 * np.tile(ts, 3))[:, None]
        up = np.tile([0.0, 0.0, 1.0], (len(pts), 1))
        leaves.add(pts, up, idx, uv, colours)
        leaves.add(pts, -up, idx.reshape(-1, 3)[:, ::-1].ravel(), uv, colours * 0.7)  # cara de abajo
    return {"leaves": leaves, "bark": bark}


def tree_cypress(seed: int, height: float = 12.0) -> Model:
    """Árbol angosto y alto: ciprés, o álamo de hilera en la variante más ancha y clara."""
    rng = np.random.default_rng(seed)
    leaves, bark = MeshBuilder(), MeshBuilder()
    poplar = seed % 2 == 0
    trunk_h = height * (0.14 if poplar else 0.07)
    tube(bark, [[0, 0, -0.4], [0, 0, trunk_h + height * 0.2]], [height * 0.022, height * 0.014], 6, BARK, uv_scale=0.4)
    radius = height * (0.11 if poplar else 0.075)
    tint = (np.array([0.80, 0.95, 0.70]) if poplar else np.array([0.46, 0.62, 0.50])) * rng.uniform(0.9, 1.05)
    body = height - trunk_h
    # Dos masas alargadas, una sobre otra: la de arriba más fina, para que termine en punta.
    blob(leaves, [0, 0, trunk_h + body * 0.36], [radius, radius, body * 0.38], rng, tint, lump=0.12, shade_from=0.6)
    blob(leaves, [rng.uniform(-0.1, 0.1) * radius, rng.uniform(-0.1, 0.1) * radius, trunk_h + body * 0.68], [radius * 0.72, radius * 0.72, body * 0.33], rng, tint * 1.05, lump=0.12, shade_from=0.7)
    return {"leaves": leaves, "bark": bark}


def tree_acacia(seed: int, height: float = 7.0) -> Model:
    """Árbol de clima seco: tronco que se abre en ramas y copa ancha y plana (acacia, algarrobo, espino)."""
    rng = np.random.default_rng(seed)
    leaves, bark = MeshBuilder(), MeshBuilder()
    fork = height * rng.uniform(0.28, 0.4)
    lean = rng.uniform(-0.3, 0.3, 2)
    base_r = height * 0.035
    tube(bark, [[0, 0, -0.4], [lean[0] * 0.3, lean[1] * 0.3, fork * 0.6], [lean[0], lean[1], fork]], [base_r * 1.4, base_r, base_r * 0.85], 6, BARK, uv_scale=0.4)
    top = np.array([lean[0], lean[1], fork])
    spread = height * rng.uniform(0.46, 0.6)
    tint = np.array([0.98, 0.95, 0.52]) * rng.uniform(0.8, 1.0)
    branches = 3 + seed % 2
    for k in range(branches):
        ang = k * 2 * np.pi / branches + rng.uniform(-0.5, 0.5)
        reach = spread * rng.uniform(0.45, 0.7)
        tip = top + [math.cos(ang) * reach, math.sin(ang) * reach, (height - fork) * rng.uniform(0.72, 0.86)]
        tube(bark, [top - [0, 0, 0.1], (top + tip) / 2 + [0, 0, 0.08 * height], tip], [base_r * 0.7, base_r * 0.45, base_r * 0.25], 5, BARK, uv_scale=0.4)
        size = spread * rng.uniform(0.5, 0.68)
        blob(leaves, tip + [0, 0, height * 0.04], [size, size, height * rng.uniform(0.11, 0.15)], rng, tint * rng.uniform(0.88, 1.1), lump=0.2, shade_from=0.5)
    blob(leaves, top + [0, 0, (height - fork) * 0.9], [spread * 0.6, spread * 0.6, height * 0.13], rng, tint, lump=0.2, shade_from=0.5)
    return {"leaves": leaves, "bark": bark}


def shrub(seed: int, height: float = 1.5) -> Model:
    """Matorral bajo: dos o tres masas irregulares pegadas al suelo, de pocas caras."""
    rng = np.random.default_rng(seed)
    leaves = MeshBuilder()
    tint = np.array([0.80, 0.84, 0.62]) * rng.uniform(0.8, 1.05)
    for k in range(2 + seed % 2):
        ang = rng.uniform(0, 2 * np.pi)
        off = height * rng.uniform(0.0, 0.55) * (k > 0)
        size = height * rng.uniform(0.7, 0.85) * (1.0 if k == 0 else 0.7)
        blob(leaves, [math.cos(ang) * off, math.sin(ang) * off, size * 0.45], [size * 0.95, size * 0.95, size * 0.62], rng, tint * rng.uniform(0.85, 1.1), lump=0.25, shade_from=0.5, sphere=_COARSE)
    return {"leaves": leaves}


# ------------------------------------------------------------- mobiliario urbano

STEEL = (0.16, 0.17, 0.18)


def street_lamp(height: float = 8.5, arm: float = 1.6) -> Model:
    """Farol con brazo; el brazo apunta hacia +x (hacia la calzada al colocarlo)."""
    m = MeshBuilder()
    tube(m, [[0, 0, -0.3], [0, 0, 0.5], [0, 0, height]], [0.11, 0.08, 0.05], 8, STEEL)
    tube(m, [[0, 0, height - 0.05], [arm * 0.5, 0, height + 0.25], [arm, 0, height + 0.2]], [0.045, 0.04, 0.035], 6, STEEL)
    box_mesh(m, [arm - 0.1, -0.16, height + 0.08], [arm + 0.55, 0.16, height + 0.22], (0.22, 0.23, 0.24))
    glow = MeshBuilder()  # la pantalla va aparte: de noche es la única parte que brilla
    box_mesh(glow, [arm - 0.02, -0.12, height + 0.05], [arm + 0.47, 0.12, height + 0.08], (1.0, 0.95, 0.8))
    return {"props": m, "glow": glow}


LAMP_HEAD = 0.22  # la pantalla queda a esta distancia más allá del brazo


def traffic_light(height: float = 3.4) -> Model:
    """Semáforo de poste; las luces miran hacia -x."""
    m = MeshBuilder()
    tube(m, [[0, 0, -0.3], [0, 0, height]], [0.07, 0.06], 8, (0.12, 0.13, 0.12))
    box_mesh(m, [-0.16, -0.17, height - 1.05], [0.12, 0.17, height + 0.05], (0.05, 0.05, 0.05))
    lenses = {}  # cada luz va en su propia pieza: así un script puede encenderlas por separado
    for k, name in enumerate(SIGNAL_COLOURS):
        z = height - 0.15 - k * 0.33
        lenses[name] = MeshBuilder()
        box_mesh(lenses[name], [-0.19, -0.1, z - 0.1], [-0.16, 0.1, z + 0.1], (1.0, 1.0, 1.0))
    return {"props": m, **lenses}


SIGNAL_COLOURS = {"red": (0.95, 0.08, 0.05), "amber": (1.0, 0.62, 0.05), "green": (0.1, 0.85, 0.25)}


def kelvin_rgb(kelvin: float) -> tuple[float, float, float]:
    """Color de una luz según su temperatura (1000 a 12000 K), con la aproximación habitual de cuerpo negro."""
    t = min(12000.0, max(1000.0, float(kelvin))) / 100.0
    red = 255.0 if t <= 66 else 329.698727446 * (t - 60) ** -0.1332047592
    green = 99.4708025861 * np.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * (t - 60) ** -0.0755148492
    blue = 255.0 if t >= 66 else 0.0 if t <= 19 else 138.5177312231 * np.log(t - 10) - 305.0447927307
    srgb = np.clip([red, green, blue], 0.0, 255.0) / 255.0
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)  # glTF pide color lineal
    return tuple(round(float(c / linear.max()), 3) for c in linear)


def bench() -> Model:
    """Banca de madera con patas de metal; el respaldo queda hacia +y."""
    m = MeshBuilder()
    wood = (0.36, 0.22, 0.12)
    for k in range(3):
        box_mesh(m, [-0.85, -0.24 + k * 0.16, 0.42], [0.85, -0.24 + k * 0.16 + 0.13, 0.46], wood)
    for k in range(2):
        box_mesh(m, [-0.85, 0.24, 0.56 + k * 0.17], [0.85, 0.28, 0.56 + k * 0.17 + 0.13], wood)
    for x in (-0.7, 0.7):
        box_mesh(m, [x - 0.03, -0.22, 0.0], [x + 0.03, 0.26, 0.42], STEEL)
        box_mesh(m, [x - 0.03, 0.22, 0.42], [x + 0.03, 0.29, 0.9], STEEL)
    return {"props": m}


def bus_shelter() -> Model:
    """Paradero: techo, cuatro postes, panel trasero y banca. Abierto hacia -y."""
    m = MeshBuilder()
    for x in (-1.9, 1.9):
        for y in (-0.6, 0.6):
            tube(m, [[x, y, -0.2], [x, y, 2.5]], 0.04, 6, STEEL)
    box_mesh(m, [-2.1, -0.85, 2.5], [2.1, 0.75, 2.58], (0.2, 0.22, 0.24))
    box_mesh(m, [-1.9, 0.58, 0.35], [1.9, 0.62, 2.3], (0.32, 0.42, 0.46))
    box_mesh(m, [-1.2, 0.2, 0.42], [1.2, 0.5, 0.47], (0.3, 0.3, 0.32))
    box_mesh(m, [1.86, -0.6, 0.35], [1.9, 0.6, 2.3], (0.75, 0.2, 0.15))
    return {"props": m}


def bollard() -> Model:
    m = MeshBuilder()
    tube(m, [[0, 0, -0.2], [0, 0, 0.85], [0, 0, 0.95]], [0.07, 0.07, 0.04], 8, (0.2, 0.2, 0.21), cap=True)
    return {"props": m}


TREE_SPECIES = {
    "broadleaf": (tree_broadleaf, 9.0, 3),
    "conifer": (tree_conifer, 12.0, 2),
    "palm": (tree_palm, 11.0, 2),
    "cypress": (tree_cypress, 12.0, 2),
    "acacia": (tree_acacia, 7.0, 2),
    "shrub": (shrub, 1.5, 3),
}  # nombre -> (constructor, altura nominal, variantes)
PALM_WORDS = ("palm", "phoenix", "washingtonia", "jubaea", "syagrus", "arecaceae", "trachycarpus", "cocos", "roystonea", "sabal")
CYPRESS_WORDS = ("cupressus sempervirens", "cupressus", "ciprés", "cipres", "cypress", "populus nigra", "italica", "thuja", "juniperus")
CONIFER_WORDS = ("pinus", "araucaria", "cedrus", "abies", "picea", "sequoia", "pino", "larix", "pseudotsuga", "tsuga", "taxus")
ACACIA_WORDS = ("acacia", "vachellia", "senegalia", "prosopis", "espino", "algarrobo", "mesquite", "ziziphus", "tamarix")
SHRUB_WORDS = ("shrub", "bush", "arbusto", "matorral")


def tagged_species(tags: dict) -> str | None:
    """Especie que dicen las etiquetas de OSM, o ``None`` si no dicen nada. ``mixed`` = bosque mixto."""
    text = " ".join(str(tags.get(k, "")) for k in ("species", "genus", "taxon", "species:es", "species:en", "name")).lower()
    leaf = tags.get("leaf_type")
    if any(word in text for word in PALM_WORDS) or leaf == "palm":
        return "palm"
    if any(word in text for word in CYPRESS_WORDS):
        return "cypress"
    if leaf == "needleleaved" or any(word in text for word in CONIFER_WORDS):
        return "conifer"
    if any(word in text for word in ACACIA_WORDS):
        return "acacia"
    if any(word in text for word in SHRUB_WORDS) or tags.get("natural") in ("shrub", "scrub", "heath"):
        return "shrub"
    if leaf == "mixed":
        return "mixed"
    if text.strip() or leaf == "broadleaved":
        return "broadleaf"
    return None


def species_for(tags: dict, pick: float, lat: float | None = None, mix: dict | None = None) -> str:
    """Especie según las etiquetas de OSM; si no dicen nada, la mezcla del clima (``mix``) o una que depende de la latitud."""
    tagged = tagged_species(tags)
    if tagged == "mixed":
        return "conifer" if pick < 0.5 else "broadleaf"
    if tagged:
        return tagged
    if mix:
        run, total = 0.0, sum(mix.values()) or 1.0
        for species, weight in sorted(mix.items()):
            run += weight / total
            if pick < run:
                return species
        return max(mix, key=mix.get)
    # Sin datos: palmeras solo en zonas cálidas; más coníferas mientras más lejos del ecuador.
    away = abs(lat) if lat is not None else 30.0
    palms = 0.05 if away < 36 else 0.0
    conifers = 0.09 if away < 40 else 0.3 if away < 55 else 0.6
    return "broadleaf" if pick < 1 - palms - conifers else "conifer" if pick < 1 - palms else "palm"
