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
            idx += [a0, a1, b0, a1, b1, b0]  # en sentido antihorario visto desde fuera, como pide glTF
    mesh.add(np.vstack(positions), np.vstack(normals), idx, np.vstack(uvs), colour)
    if cap:
        top = positions[-1][:-1]
        mesh.add(np.vstack([top, path[-1]]), tangents[-1], [v for s in range(sides) for v in (s, (s + 1) % sides, sides)], None, colour)


def box_mesh(mesh: MeshBuilder, lo, hi, colour, *, atlas=None):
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
        uv = None
        if atlas is not None:
            # Cada cara de la banca usa metros locales antes de instanciarla o girarla.
            u, v = np.linalg.norm(np.subtract(b, a)), np.linalg.norm(np.subtract(d, a))
            uv = np.array([[0, 0], [u, 0], [u, v], [0, v]]) / 2 + atlas
        mesh.add([a, b, c, d], np.array(n, dtype=np.float32), [0, 1, 2, 0, 2, 3], uv, colour)


# --------------------------------------------------------------------- árboles
#
# Un árbol tiene tronco y ramas de verdad (``bark``), un relleno oscuro y opaco en el centro de la copa
# (``leaves``) y, alrededor, ramilletes de hojas caladas (``cards``): cada uno son dos láminas cruzadas con un
# dibujo de ``textures.leaf_cards``. Las normales de las hojas apuntan hacia afuera de la copa, así la luz
# la redondea como a un volumen y no delata las láminas.

BARK = (0.75, 0.70, 0.66)
CARD_CELLS = {"broad": (0.0, 0.0), "fine": (0.5, 0.0), "needles": (0.0, 0.5), "frond": (0.5, 0.5)}  # esquina de cada dibujo en la lámina


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / max(1e-9, float(np.linalg.norm(v)))


# Cuánto se separa la cara de atrás de una lámina de la de adelante, en metros: no se nota, pero así cada cara es una
# lámina suelta con borde. Si las dos caras comparten vértices, la malla parece cerrada y sin volumen, y el LOD
# automático de Godot (que se genera al importar si falta el ``.glb.import``) la borra entera sin "error":
# quedan troncos sin copa, palmeras sin hojas y el relleno poliédrico de la copa con las ramas al aire.
BACK_GAP = 0.004


def two_sided(mesh: MeshBuilder, pts, normals, idx, uv, colours) -> None:
    """Agrega una malla vista por los dos lados con la misma luz: la cara de atrás con vértices propios, apenas detrás."""
    pts = np.asarray(pts, dtype=np.float64)
    idx = np.asarray(idx, dtype=np.int64).reshape(-1, 3)
    tri = pts[idx]
    face = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    behind = np.zeros_like(pts)
    np.add.at(behind, idx.ravel(), np.repeat(face, 3, axis=0))
    behind /= np.maximum(1e-9, np.linalg.norm(behind, axis=1, keepdims=True))
    n = len(pts)
    normals = np.broadcast_to(np.asarray(normals, dtype=np.float64), pts.shape)
    colours = np.broadcast_to(np.asarray(colours, dtype=np.float64), (n, np.shape(colours)[-1]))
    uv = None if uv is None else np.vstack([uv, uv])
    mesh.add(np.vstack([pts, pts - behind * BACK_GAP]), np.vstack([normals, normals]),
             np.concatenate([idx.ravel(), (idx[:, ::-1] + n).ravel()]), uv, np.vstack([colours, colours]))


def card(mesh: MeshBuilder, corners, normals, colours, cell: str, flip_u: bool = False):
    """Una lámina de hojas, visible por los dos lados con la misma luz. ``corners``: abajo-izq, abajo-der, arriba-der, arriba-izq."""
    u0, v0 = CARD_CELLS[cell]
    pad = 0.004
    ua, ub = (u0 + 0.5 - pad, u0 + pad) if flip_u else (u0 + pad, u0 + 0.5 - pad)
    uv = [[ua, v0 + 0.5 - pad], [ub, v0 + 0.5 - pad], [ub, v0 + pad], [ua, v0 + pad]]
    two_sided(mesh, corners, normals, [0, 1, 2, 0, 2, 3], uv, colours)


def leaf_cluster(mesh: MeshBuilder, centre, size: float, crown_centre, crown_radii, rng: np.random.Generator, tint, cell: str = "broad", flat: float = 0.0):
    """Ramillete: dos láminas cruzadas en torno a ``centre``. ``flat`` (0 a 1) las acuesta, para copas en parasol."""
    centre = np.asarray(centre, dtype=np.float64)
    turn = rng.uniform(0, np.pi)
    tilt = rng.uniform(-0.5, 0.5) * (1.0 - flat)
    up = _unit([math.sin(tilt) * math.cos(turn), math.sin(tilt) * math.sin(turn), math.cos(tilt)])
    for k in range(2):
        ang = turn + k * np.pi / 2 + rng.uniform(-0.25, 0.25)
        across = _unit(np.cross(up, [math.cos(ang), math.sin(ang), 0.0]))
        rise = up if flat < 0.5 or k == 0 else _unit(np.cross(across, up) + up * 0.25)
        if flat >= 0.5 and k == 0:
            rise = _unit(np.cross(across, [0, 0, 1.0]) * 1.0 + np.array([0, 0, 0.2]))
        half = size / 2 * rng.uniform(0.85, 1.1)
        corners = np.array([centre - across * half - rise * half, centre + across * half - rise * half, centre + across * half + rise * half, centre - across * half + rise * half])
        outward = (corners - crown_centre) / np.asarray(crown_radii, dtype=np.float64)
        depth = np.clip(np.linalg.norm(outward, axis=1, keepdims=True), 0.0, 1.3)
        normals = outward / np.maximum(1e-6, np.linalg.norm(outward, axis=1, keepdims=True)) * 0.75 + [0, 0, 0.45]
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        height = np.clip((corners[:, 2:3] - crown_centre[2]) / crown_radii[2], -1.0, 1.0)
        shade = (0.55 + 0.25 * depth / 1.3 + 0.2 * (height + 1) / 2) * rng.uniform(0.9, 1.08)
        card(mesh, corners, normals, np.asarray(tint) * shade, cell, flip_u=bool(rng.integers(2)))


def branch(bark: MeshBuilder, start, end, r0: float, r1: float, rng: np.random.Generator, sides: int = 5, sag: float = 0.0, fine: bool = True) -> np.ndarray:
    """Rama curva de ``start`` a ``end``. Devuelve sus puntos, para colgar de ellos ramas menores u hojas."""
    start, end = np.asarray(start, dtype=np.float64), np.asarray(end, dtype=np.float64)
    length = float(np.linalg.norm(end - start))
    mid = (start + end) / 2 + rng.uniform(-0.08, 0.08, 3) * length + [0, 0, sag * length]
    if fine:
        path = np.array([start, (start + mid) / 2 + (mid - (start + end) / 2) * 0.6, mid, (mid + end) / 2 + (mid - (start + end) / 2) * 0.4, end])
    else:
        path = np.array([start, mid, end])
    tube(bark, path, np.linspace(r0, r1, len(path)), sides, BARK, uv_scale=0.4)
    return path


# Radio del tronco a la altura del pecho como fracción de la altura del árbol: un árbol de calle de 9 m tiene un
# tronco de unos 35 cm, una conífera de 12 m unos 40 cm, una palmera de 11 m unos 45 cm.
TRUNK_RATIO = {"broadleaf": 0.02, "conifer": 0.017, "palm": 0.021, "cypress": 0.014, "acacia": 0.024}


def _trunk(bark: MeshBuilder, height: float, base_r: float, lean, rng: np.random.Generator, sides: int = 8, top_r: float = 0.6) -> np.ndarray:
    """Tronco con raíces que se abren en la base y una leve curva."""
    ts = np.array([0.0, 0.06, 0.3, 0.65, 1.0])
    wobble = rng.uniform(-0.05, 0.05, (len(ts), 2)) * height * np.sin(np.pi * ts)[:, None]
    path = np.column_stack([lean[0] * ts**1.5 + wobble[:, 0], lean[1] * ts**1.5 + wobble[:, 1], -0.4 + (height + 0.4) * ts])
    radii = base_r * np.array([1.45, 1.12, 1.0, 0.84, top_r])  # raíces apenas abiertas: caben en un alcorque
    tube(bark, path, radii, sides, BARK, uv_scale=0.4)
    return path


# Porte de cada forma de copa de hoja ancha: (alto del tronco, radio de la copa en planta, alto de la copa), como
# fracción de la altura del árbol o (el último) de lo que queda sobre el tronco.
BROADLEAF_FORMS = {
    "round": ((0.3, 0.4), (0.3, 0.38), 0.56),  # arce, roble, fresno: copa redonda
    "oval": ((0.22, 0.3), (0.19, 0.24), 0.6),  # tilo, liquidámbar, peral: más alta que ancha
    "umbrella": ((0.25, 0.34), (0.60, 0.75), 0.37),  # Samanea
    "spreading": ((0.3, 0.38), (0.46, 0.54), 0.42),  # plátano, olmo, ficus, jacarandá: ancha y achatada
}


def tree_broadleaf(seed: int, height: float = 9.0, form: str = "round") -> Model:
    """Árbol de hoja ancha: tronco, ramas que se abren y se dividen, y una copa de ramilletes.

    ``form``: ``round``, ``oval`` o ``spreading`` (ver ``BROADLEAF_FORMS``). Las ramas no salen de la copa: el
    relleno oscuro del centro queda siempre tapado por las hojas."""
    rng = np.random.default_rng(seed)
    leaves, bark, cards = MeshBuilder(), MeshBuilder(), MeshBuilder()
    trunk_f, spread_f, tall_f = BROADLEAF_FORMS.get(form, BROADLEAF_FORMS["round"])
    trunk_h = height * rng.uniform(*trunk_f)
    base_r = height * TRUNK_RATIO["broadleaf"]
    top = _trunk(bark, trunk_h, base_r, rng.uniform(-0.25, 0.25, 2), rng)[-1]
    spread = rng.uniform(*spread_f)  # cada variante tiene su porte: más ancha o más alta
    crown_r = np.array([height * spread, height * spread, (height - trunk_h) * tall_f])
    crown_c = top + [0, 0, (height - trunk_h) * 0.5]
    if form in ("umbrella", "spreading"):
        crown_r[1] *= rng.uniform(0.79, 0.96)
        crown_c[:2] += crown_r[:2] * rng.uniform(-0.11, 0.11, 2)
    tint = np.array([1.0, 1.0, 1.0]) * rng.uniform(0.88, 1.08)
    blob(leaves, crown_c, crown_r * 0.55, rng, tint * 0.42, lump=0.12, shade_from=0.8)

    def inside(p, limit: float = 0.86):
        """El punto, traído hacia el centro si queda fuera de la copa: así ninguna rama asoma entre las hojas."""
        rel = (np.asarray(p) - crown_c) / crown_r
        reach = float(np.linalg.norm(rel))
        return p if reach <= limit else crown_c + rel * (limit / reach) * crown_r

    tips = []
    limbs = 5 + seed % 2
    for k in range(limbs):
        ang = k * 2 * np.pi / limbs + rng.uniform(-0.4, 0.4)
        reach = rng.uniform(0.5, 0.75)
        end = crown_c + [math.cos(ang) * crown_r[0] * reach, math.sin(ang) * crown_r[1] * reach, crown_r[2] * rng.uniform(-0.35, 0.35)]
        path = branch(bark, top - [0, 0, trunk_h * rng.uniform(0.02, 0.2)], end, base_r * 0.62, base_r * 0.22, rng, 4, sag=-0.05)
        tips.append(end)
        for at in (2, 3):  # ramas menores
            out = _unit(rng.normal(0, 1, 3) + _unit(path[at] - crown_c) * 1.2 + [0, 0, 0.5])
            twig_end = inside(path[at] + out * crown_r[0] * rng.uniform(0.3, 0.5))
            branch(bark, path[at], twig_end, base_r * 0.25, base_r * 0.08, rng, 3, fine=False)
            tips.append(twig_end)
    leader = crown_c + [0, 0, crown_r[2] * 0.6]
    branch(bark, top, leader, base_r * 0.6, base_r * 0.15, rng, 4, fine=False)
    tips.append(leader)
    size = float(np.mean(crown_r)) * 0.72
    for tip in tips:
        leaf_cluster(cards, tip, size * rng.uniform(0.9, 1.25), crown_c, crown_r, rng, tint)
    shell = int(np.clip(26 * crown_r[0] * crown_r[1] / (0.34 * height) ** 2, 20, 40))
    for _ in range(shell):  # la cáscara de la copa
        d = _unit(rng.normal(0, 1, 3))
        d[2] = d[2] * 0.9 + 0.1
        leaf_cluster(cards, crown_c + d * crown_r * rng.uniform(0.72, 0.98), size * rng.uniform(0.8, 1.2), crown_c, crown_r, rng,
                     tint * rng.uniform(0.78, 1.1) * np.array([rng.uniform(0.9, 1.15), 1.0, rng.uniform(0.85, 1.05)]))  # unas ramas más amarillas, otras más oscuras
    return {"leaves": leaves, "bark": bark, "cards": cards}


def tree_conifer(seed: int, height: float = 12.0) -> Model:
    """Conífera: tronco recto y pisos de ramas que caen un poco, cada una con sus agujas."""
    rng = np.random.default_rng(seed)
    leaves, bark, cards = MeshBuilder(), MeshBuilder(), MeshBuilder()
    tube(bark, [[0, 0, -0.4], [0, 0, height * 0.5], [0, 0, height * 0.96]], [height * TRUNK_RATIO["conifer"], height * TRUNK_RATIO["conifer"] * 0.6, height * 0.003], 7, BARK, uv_scale=0.4)
    start = height * rng.uniform(0.14, 0.22)
    tint = np.array([0.72, 0.85, 0.78]) * rng.uniform(0.85, 1.05)
    widest = height * rng.uniform(0.19, 0.24)
    # Cono interior oscuro: tapa el tronco y da cuerpo entre las ramas.
    sides = 7
    ang = np.arange(sides + 1) * 2 * np.pi / sides
    rim = np.column_stack([np.cos(ang) * widest * 0.5, np.sin(ang) * widest * 0.5, np.full(sides + 1, start + height * 0.04)])
    apex = np.tile([0.0, 0.0, height * 0.97], (sides + 1, 1))
    cone_n = np.column_stack([np.cos(ang), np.sin(ang), np.full(sides + 1, 0.3)])
    cone_n /= np.linalg.norm(cone_n, axis=1, keepdims=True)
    leaves.add(np.vstack([rim, apex]), np.vstack([cone_n, cone_n]), [v for s in range(sides) for v in (s, s + 1, sides + 1 + s)],
               np.vstack([np.column_stack([ang, np.zeros(sides + 1)]), np.column_stack([ang, np.ones(sides + 1)])]), np.tile(tint * 0.4, (2 * sides + 2, 1)))  # fmt: skip
    tiers = 9
    for t in range(tiers):
        f = t / (tiers - 1)
        z = start + (height * 0.93 - start) * f**0.9
        reach = widest * (1.0 - 0.86 * f) * rng.uniform(0.9, 1.08)
        count = 7 - int(3 * f)
        for k in range(count):
            a = k * 2 * np.pi / count + t * 0.9 + rng.uniform(-0.2, 0.2)
            out = np.array([math.cos(a), math.sin(a), 0.0])
            side = np.array([-math.sin(a), math.cos(a), 0.0])
            droop = reach * rng.uniform(0.18, 0.4) * (1.0 - 0.8 * f)
            base, tip = np.array([0, 0, z]), np.array([0, 0, z]) + out * reach - [0, 0, droop]
            half = reach * 0.34
            shade = tint * rng.uniform(0.85, 1.1)
            colours = np.array([shade * 0.6, shade, shade, shade * 0.6])
            lift = _unit(tip - base)
            normal_low, normal_high = _unit(out * 0.3 + [0, 0, 0.9]), _unit(out * 0.8 + [0, 0, 0.6])
            # Lámina acostada (la rama vista desde arriba) y otra de canto (vista de lado).
            card(cards, [base - side * half, tip - side * half, tip + side * half, base + side * half], [normal_low, normal_high, normal_high, normal_low], colours[[0, 1, 2, 3]], "needles")
            up = _unit(np.cross(side, lift))
            card(cards, [base - up * half * 0.7, tip - up * half * 0.7, tip + up * half * 0.7, base + up * half * 0.7], [normal_low, normal_high, normal_high, normal_low], colours * 0.9, "needles")
    return {"leaves": leaves, "bark": bark, "cards": cards}


def _card_along(mesh: MeshBuilder, a, b, c, d, normals, colours, cell: str):
    """Lámina cuyo dibujo corre de la base (a–d) a la punta (b–c)."""
    card(mesh, [a, b, c, d], normals, colours, cell)


def tree_palm(seed: int, height: float = 11.0, *, stout: bool = False) -> Model:
    """Palmera: tronco delgado y curvo, con hojas arqueadas hechas de folíolos."""
    rng = np.random.default_rng(seed)
    bark, cards = MeshBuilder(), MeshBuilder()
    bend = rng.uniform(-0.6, 0.6, 2)
    if stout:
        bend *= 0.12
    steps = np.linspace(0, 1, 7)
    path = np.column_stack([bend[0] * steps**2, bend[1] * steps**2, -0.4 + (height * 0.86 + 0.4) * steps])
    radii = height * TRUNK_RATIO["palm"] * np.array([1.4, 1.1, 0.95, 0.88, 0.85, 0.88, 1.1])  # se ensancha en la base y bajo las hojas
    if stout:  # Jubaea: fuste ceniciento, casi recto, copa densa
        radii = height * np.array([0.057, 0.046, 0.045, 0.044, 0.043, 0.039, 0.033])
    tube(bark, path, radii, 8, (0.9, 0.94, 1.0) if stout else (0.7, 0.66, 0.6), uv_scale=0.5)
    top = path[-1]
    fronds = (21 if stout else 15) + seed % 3
    tint = np.array([0.62, 0.79, 0.63] if stout else [0.8, 0.95, 0.7])
    u0, v0 = CARD_CELLS["frond"]
    for k in range(fronds):
        ang = k * 2.399963 + rng.uniform(-0.2, 0.2)  # ángulo áureo: no se tapan unas a otras
        old = k < 4  # las de más abajo cuelgan
        length = height * (rng.uniform(0.22, 0.30) if stout else rng.uniform(0.3, 0.38))
        rise = rng.uniform(-0.25, 0.1) if old else rng.uniform(0.2, 0.95)
        out = np.array([math.cos(ang), math.sin(ang), 0.0])
        side = np.array([-math.sin(ang), math.cos(ang), 0.0])
        ts = np.linspace(0, 1, 6)
        spine = top + out * length * (ts * (0.6 if old else 1.0))[:, None] + np.array([0, 0, 1.0]) * (length * (rise * ts - (0.55 + max(rise, 0.0)) * ts**2))[:, None]
        if stout:
            # Espiral continua de edades: pinna central erguida, raquis exterior péndulo.
            age = 1.0 - k / (fronds - 1)
            angle = rng.uniform(1.18, 1.51) - age * rng.uniform(1.12, 1.65)
            curve = age * rng.uniform(0.51, 0.97) + 0.19
            s = ts[:, None]
            spine = top + length * (out * (np.cos(angle) * s + 0.15 * s**2)
                                    + [0, 0, 1] * (np.sin(angle) * s - curve * s**2)
                                    + side * (rng.uniform(-0.15, 0.15) * s**2))
        width = length * (rng.uniform(0.15, 0.24) if stout else 0.24)
        sink = np.array([0, 0, 0.3 * width])
        left, right = spine + side * width - sink, spine - side * width - sink
        pts = np.vstack([left, spine, right])
        n = len(ts)
        us = u0 + 0.004 + ts * 0.492
        uv = np.vstack([np.column_stack([us, np.full(n, v0 + 0.004)]), np.column_stack([us, np.full(n, v0 + 0.25)]), np.column_stack([us, np.full(n, v0 + 0.496)])])
        idx = []
        for i in range(n - 1):
            for a, b in ((0, n), (n, 2 * n)):
                idx += [a + i, b + i, a + i + 1, a + i + 1, b + i, b + i + 1]
        idx = np.array(idx)
        shade = tint * rng.uniform(0.8, 1.1) * (0.7 if old else 1.0)
        colours = np.tile(shade, (len(pts), 1)) * (0.7 + 0.3 * np.tile(ts, 3))[:, None]
        normals = np.tile(_unit(out * 0.35 + [0, 0, 1.0]), (len(pts), 1))
        two_sided(cards, pts, normals, idx, uv, colours)
    return {"bark": bark, "cards": cards}


def tree_cypress(seed: int, height: float = 12.0) -> Model:
    """Árbol angosto y alto: ciprés, o álamo de hilera en la variante más ancha y clara."""
    rng = np.random.default_rng(seed)
    leaves, bark, cards = MeshBuilder(), MeshBuilder(), MeshBuilder()
    poplar = seed % 2 == 0
    trunk_h = height * (0.14 if poplar else 0.07)
    tube(bark, [[0, 0, -0.4], [0, 0, trunk_h + height * 0.2]], [height * TRUNK_RATIO["cypress"], height * TRUNK_RATIO["cypress"] * 0.6], 6, BARK, uv_scale=0.4)
    radius = height * (0.11 if poplar else 0.075)
    tint = (np.array([0.80, 0.95, 0.70]) if poplar else np.array([0.46, 0.62, 0.50])) * rng.uniform(0.9, 1.05)
    body = height - trunk_h
    centre = np.array([0.0, 0.0, trunk_h + body * 0.5])
    radii = np.array([radius, radius, body * 0.5])
    # Cuerpo oscuro y, encima, ramilletes que rompen el contorno liso.
    blob(leaves, [0, 0, trunk_h + body * 0.36], [radius * 0.8, radius * 0.8, body * 0.36], rng, tint * 0.8, lump=0.12, shade_from=0.6)
    blob(leaves, [0, 0, trunk_h + body * 0.68], [radius * 0.55, radius * 0.55, body * 0.3], rng, tint * 0.85, lump=0.12, shade_from=0.7)
    for k in range(30):
        f = (k + rng.uniform(0, 1)) / 30
        ang = k * 2.399963
        wide = radius * (0.25 + 0.75 * math.sin(np.pi * min(1.0, 0.12 + 0.85 * (1 - f) ** 0.8))) * 0.7
        spot = np.array([math.cos(ang) * wide, math.sin(ang) * wide, trunk_h + body * (0.04 + 0.94 * f)])
        leaf_cluster(cards, spot, radius * rng.uniform(0.9, 1.2), centre, radii, rng, tint * rng.uniform(0.9, 1.1), "broad" if poplar else "needles")
    return {"leaves": leaves, "bark": bark, "cards": cards}


def tree_acacia(seed: int, height: float = 7.0) -> Model:
    """Árbol de clima seco: tronco que se abre en ramas y copa ancha y plana (acacia, algarrobo, espino)."""
    rng = np.random.default_rng(seed)
    bark, cards = MeshBuilder(), MeshBuilder()
    fork = height * rng.uniform(0.28, 0.4)
    base_r = height * TRUNK_RATIO["acacia"]
    top = _trunk(bark, fork, base_r, rng.uniform(-0.3, 0.3, 2), rng, 7, top_r=0.8)[-1]
    spread = height * rng.uniform(0.46, 0.6)
    tint = np.array([0.98, 0.95, 0.52]) * rng.uniform(0.8, 1.0)
    crown_c = top + [0, 0, (height - fork) * 0.8]
    crown_r = np.array([spread, spread, height * 0.16])
    limbs = 4 + seed % 2
    for k in range(limbs):
        ang = k * 2 * np.pi / limbs + rng.uniform(-0.5, 0.5)
        reach = spread * rng.uniform(0.5, 0.8)
        tip = top + [math.cos(ang) * reach, math.sin(ang) * reach, (height - fork) * rng.uniform(0.7, 0.85)]
        path = branch(bark, top - [0, 0, 0.1], tip, base_r * 0.7, base_r * 0.22, rng, 4, sag=0.08)
        ends = [tip]
        for at in (2, 3):
            out = _unit(rng.normal(0, 1, 3) * [1, 1, 0.2] + _unit(path[at] - top) * [1, 1, 0])
            twig_end = path[at] + out * spread * rng.uniform(0.3, 0.45) + [0, 0, (tip[2] - path[at][2]) * 0.9]
            branch(bark, path[at], twig_end, base_r * 0.28, base_r * 0.1, rng, 3, fine=False)
            ends.append(twig_end)
        for end in ends:
            for _ in range(3):
                spot = end + rng.uniform(-1, 1, 3) * [spread * 0.25, spread * 0.25, height * 0.03] + [0, 0, height * 0.04]
                leaf_cluster(cards, spot, spread * rng.uniform(0.55, 0.75), crown_c, crown_r, rng, tint * rng.uniform(0.88, 1.1), "fine", flat=0.8)
    return {"bark": bark, "cards": cards}


def shrub(seed: int, height: float = 1.5) -> Model:
    """Matorral bajo: dos o tres masas pegadas al suelo, cada una con un relleno oscuro y ramilletes de hojas
    caladas por encima, como la copa de un árbol en chico: de cerca tiene contorno de hojas, no de caras."""
    rng = np.random.default_rng(seed)
    leaves, cards = MeshBuilder(), MeshBuilder()
    tint = np.array([0.80, 0.84, 0.62]) * rng.uniform(0.8, 1.05)
    for k in range(2 + seed % 2):
        ang = rng.uniform(0, 2 * np.pi)
        off = height * rng.uniform(0.0, 0.55) * (k > 0)
        size = height * rng.uniform(0.7, 0.85) * (1.0 if k == 0 else 0.7)
        centre = np.array([math.cos(ang) * off, math.sin(ang) * off, size * 0.45])
        radii = np.array([size * 0.95, size * 0.95, size * 0.62])
        blob(leaves, centre, radii * 0.72, rng, tint * 0.66 * rng.uniform(0.85, 1.1), lump=0.25, shade_from=0.5, sphere=_COARSE)
        for _ in range(5):
            d = _unit(rng.normal(0, 1, 3) * [1.0, 1.0, 0.6] + [0, 0, 0.45])
            leaf_cluster(cards, centre + d * radii * rng.uniform(0.6, 0.85), size * rng.uniform(0.75, 1.0), centre, radii, rng,
                         tint * rng.uniform(0.9, 1.1), "broad")  # fmt: skip
    return {"leaves": leaves, "cards": cards}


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


def traffic_light(height: float = 3.4, arrow: bool = False, walk: bool = False, across: float = 1.0) -> Model:
    """Semáforo de poste; las luces miran hacia -x.

    ``arrow`` agrega la flecha verde de viraje al lado del cabezal; ``walk``, el cabezal peatonal (rojo arriba, verde
    abajo) a media altura, mirando a quien cruza la calle: hacia +y con ``across`` = 1 (la calzada queda a la
    izquierda de quien llega) o hacia -y con -1."""
    m = MeshBuilder()
    tube(m, [[0, 0, -0.3], [0, 0, height]], [0.07, 0.06], 8, (0.12, 0.13, 0.12))
    box_mesh(m, [-0.16, -0.17, height - 1.05], [0.12, 0.17, height + 0.05], (0.05, 0.05, 0.05))
    lenses = {}  # cada luz va en su propia pieza: así un script puede encenderlas por separado
    for k, name in enumerate(SIGNAL_COLOURS):
        z = height - 0.15 - k * 0.33
        lenses[name] = MeshBuilder()
        box_mesh(lenses[name], [-0.19, -0.1, z - 0.1], [-0.16, 0.1, z + 0.1], (1.0, 1.0, 1.0))
    if arrow:
        # Cabezal chico pegado al costado de la calzada, con la flecha a la altura de la luz verde.
        side = across
        y0, y1 = sorted((side * 0.17, side * 0.45))
        z = height - 0.15 - 2 * 0.33
        box_mesh(m, [-0.16, y0, z - 0.17], [0.12, y1, z + 0.17], (0.05, 0.05, 0.05))
        lenses["arrow"] = MeshBuilder()
        mid = side * 0.31
        box_mesh(lenses["arrow"], [-0.19, mid - 0.09, z - 0.02], [-0.16, mid + 0.09, z + 0.02], (1.0, 1.0, 1.0))
        tip = side * 0.09
        lenses["arrow"].add([[-0.19, mid + tip + side * 0.06, z], [-0.19, mid + tip - side * 0.02, z - 0.07], [-0.19, mid + tip - side * 0.02, z + 0.07]],
                            [-1.0, 0.0, 0.0], [0, 1, 2] if side < 0 else [0, 2, 1], None, (1.0, 1.0, 1.0))  # fmt: skip
    if walk:
        # Cabezal peatonal: mira a la vereda de enfrente, a lo largo del paso.
        y0, y1 = sorted((across * 0.07, across * 0.19))
        box_mesh(m, [-0.13, y0, 1.9], [0.13, y1, 2.62], (0.05, 0.05, 0.05))
        for k, name in enumerate(("walk_red", "walk_green")):
            z = 2.43 - k * 0.34
            lenses[name] = MeshBuilder()
            l0, l1 = sorted((across * 0.19, across * 0.215))
            box_mesh(lenses[name], [-0.1, l0, z - 0.13], [0.1, l1, z + 0.13], (1.0, 1.0, 1.0))
    return {"props": m, **lenses}


SIGNAL_COLOURS = {"red": (0.95, 0.08, 0.05), "amber": (1.0, 0.62, 0.05), "green": (0.1, 0.85, 0.25)}
EXTRA_LENSES = {"arrow": (0.1, 0.85, 0.25), "walk_red": (0.95, 0.12, 0.05), "walk_green": (0.95, 0.95, 0.9)}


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
        box_mesh(m, [-0.85, -0.24 + k * 0.16, 0.42], [0.85, -0.24 + k * 0.16 + 0.13, 0.46], wood, atlas=(.075, .05 + .08 * k))
    for k in range(2):
        box_mesh(m, [-0.85, 0.24, 0.56 + k * 0.17], [0.85, 0.28, 0.56 + k * 0.17 + 0.13], wood, atlas=(.075, .05 + .08 * k))
    for x in (-0.7, 0.7):
        box_mesh(m, [x - 0.03, -0.22, 0.0], [x + 0.03, 0.26, 0.42], STEEL, atlas=(.1, .6))
        box_mesh(m, [x - 0.03, 0.22, 0.42], [x + 0.03, 0.29, 0.9], STEEL, atlas=(.1, .6))
    return {"props": m}


def utility_prop(key: str) -> Model:
    """Respaldo para los nodos explícitos de hidrantes y jardineras."""
    m = MeshBuilder()
    if key.startswith("hydrant"):
        red = (.58, .06, .025)
        tube(m, [[0, 0, 0], [0, 0, .68], [0, 0, .8]], [.12, .12, .05], 8, red, cap=True)
        tube(m, [[-.16, 0, .5], [.16, 0, .5]], [.07, .07], 8, red, cap=True)
    else:
        half = .62 if key == "planter_long" else .46
        box_mesh(m, [-half, -.21, 0], [half, .21, .43], (.39, .29, .21))
        box_mesh(m, [-half+.04, -.17, .43], [half-.04, .17, .44], (.12, .08, .04))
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


def tree_pit(grate: bool = False) -> Model:
    """Alcorque de 1 m de lado (se escala a su medida): tierra, o rejilla de fierro, rodeada de un borde de piedra.
    La tierra queda 2 cm bajo el borde, que asoma 3 cm sobre la vereda."""
    ground, rim = MeshBuilder(), MeshBuilder()
    inner = 0.43
    if grate:
        box_mesh(ground, (-inner, -inner, -0.01), (inner, inner, 0.0), (0.16, 0.16, 0.17))
        for k in np.linspace(-inner + 0.06, inner - 0.06, 7):  # barras
            box_mesh(rim, (k - 0.012, -inner, 0.0), (k + 0.012, inner, 0.012), (0.22, 0.22, 0.23))
    else:
        box_mesh(ground, (-inner, -inner, -0.03), (inner, inner, -0.02), (0.30, 0.22, 0.15))
    stone = (0.62, 0.61, 0.58)
    for lo, hi in (((-0.5, -0.5), (0.5, -inner)), ((-0.5, inner), (0.5, 0.5)), ((-0.5, -inner), (-inner, inner)), ((inner, -inner), (0.5, inner))):
        box_mesh(rim, (lo[0], lo[1], -0.05), (hi[0], hi[1], 0.03), stone)
    return {"soil": ground, "props": rim}


TREE_SPECIES = {
    "broadleaf": (tree_broadleaf, 9.0, 3),
    "conifer": (tree_conifer, 12.0, 2),
    "palm": (tree_palm, 11.0, 2),
    "cypress": (tree_cypress, 12.0, 2),
    "acacia": (tree_acacia, 7.0, 2),
    "shrub": (shrub, 1.5, 3),
}  # nombre -> (constructor, altura nominal, variantes)
PALM_WORDS = ("palm", "phoenix", "washingtonia", "jubaea", "syagrus", "arecaceae", "trachycarpus", "chamaerops", "cocos", "roystonea", "sabal")
CYPRESS_WORDS = ("cupressus sempervirens", "cupressus", "ciprés", "cipres", "cypress", "populus nigra", "italica", "thuja", "juniperus")
CONIFER_WORDS = ("pinus", "araucaria", "cedrus", "abies", "picea", "sequoia", "pino", "larix", "pseudotsuga", "tsuga", "taxus", "taxodium")
ACACIA_WORDS = ("acacia", "vachellia", "senegalia", "prosopis", "espino", "algarrobo", "mesquite", "ziziphus", "tamarix")
SHRUB_WORDS = ("shrub", "bush", "arbusto", "matorral")


def tagged_species(tags: dict) -> str | None:
    """Especie que dicen las etiquetas de OSM, o ``None`` si no dicen nada. ``mixed`` = bosque mixto."""
    text = " ".join(str(tags.get(k, "")) for k in ("species", "genus", "taxon", "species:es", "species:en", "name")).lower()
    leaf = tags.get("leaf_type")
    if any(word in text.split() for word in (*PALM_WORDS, "palmera", "palma", "palmier")) or leaf == "palm":
        return "palm"
    if any(word in text for word in CYPRESS_WORDS):
        return "cypress"
    from .trees import GENERA, genus_of

    if genus_of(tags) in GENERA and leaf != "needleleaved":  # «Carpinus» no es un pino ni «Robinia pseudoacacia» una acacia
        return "broadleaf"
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


# --------------------------------------------------------------------- pasto

GRASS_SIZES = {"lawn": (0.75, 0.3), "wild": (0.9, 0.6), "flowers": (0.6, 0.45)}  # ancho y alto de una mata, en metros


def grass_tuft(kind: str, colour) -> Model:
    """Mata de pasto: dos láminas cruzadas con su base en el suelo. Las normales miran hacia arriba, como el suelo,
    para que la mata tome la misma luz que el pasto que la rodea y no se recorte contra él."""
    from .textures import GRASS_CELL_W, GRASS_CELLS

    width, height = GRASS_SIZES[kind]
    u0 = GRASS_CELLS[kind]
    m = MeshBuilder()
    up = np.tile([0.0, 0.0, 1.0], (4, 1)).astype(np.float32)
    shade = np.asarray(colour, dtype=np.float32)
    colours = np.clip(np.array([shade * 0.85, shade * 0.85, shade * 1.1, shade * 1.1]), 0.0, 1.0)  # más oscuro abajo, entre las hojas
    for ang in (0.3, 0.3 + np.pi / 2):
        dx, dy = math.cos(ang) * width / 2, math.sin(ang) * width / 2
        corners = [[-dx, -dy, -0.02], [dx, dy, -0.02], [dx, dy, height], [-dx, -dy, height]]
        u1 = u0 + GRASS_CELL_W - 0.004
        uv = [[u0 + 0.004, 0.996], [u1, 0.996], [u1, 0.004], [u0 + 0.004, 0.004]]
        two_sided(m, corners, up, [0, 1, 2, 0, 2, 3], uv, colours)
    return {"grass": m}
