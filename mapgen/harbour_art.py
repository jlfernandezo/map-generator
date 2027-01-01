"""Texturas y piezas de los barcos, contenedores y grúas del puerto.

* **Contenedores**: un atlas de 1024×1024 con los cuatro tipos de cara de un contenedor de 40 pies (costado,
  techo, puertas y frente), hecho con la textura de acero corrugado de ambientCG (``CorrugatedSteel005``,
  CC0): costillas verticales a 28 cm, como las de un contenedor real. Encima van los rieles, los postes y
  las cantoneras de esquina y, en las puertas, sus dos hojas con cuatro barras de cierre y manillas. El
  atlas es casi blanco: el color de cada caja va por vértice.
* **Barcos y grúas**: metal pintado de ambientCG (``PaintedMetal012``, CC0) con el desgaste suavizado,
  también casi blanco y teñido por vértice.

Sin red, o con ``--no-download-textures``, el corrugado y la pintura se generan por código.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageFilter

from . import catalog as material_catalog
from .gltf import MeshBuilder

BOX_L, BOX_W, BOX_H = 12.19, 2.44, 2.59  # contenedor de 40 pies (alto estándar), en metros
ATLAS = 1024
PX_M = ATLAS / BOX_L  # píxeles por metro en el atlas
RIB_TILE_M = 2.8  # la textura de corrugado trae 10 costillas: 2,8 m de costado
# Regiones del atlas (x0, y0, x1, y1) en píxeles, con un margen entre ellas para que no se mezclen.
SIDE = (0, 0, ATLAS, int(round(BOX_H * PX_M)))
ROOF = (0, SIDE[3] + 6, ATLAS, SIDE[3] + 6 + int(round(BOX_W * PX_M)))
DOOR = (0, ROOF[3] + 6, int(round(BOX_W * PX_M)), ROOF[3] + 6 + int(round(BOX_H * PX_M)))
FRONT = (DOOR[2] + 6, DOOR[1], DOOR[2] + 6 + int(round(BOX_W * PX_M)), DOOR[3])
WORN = (0, FRONT[3] + 8, ATLAS, FRONT[3] + 8 + SIDE[3])
PAINT_TILE_M = 2.5  # metros que cubre una repetición de la pintura de barcos y grúas

# Colores de contenedor (sRGB 0-255): los de las grandes navieras y los de alquiler, sin marcas.
PALETTE = [
    (150, 40, 35), (172, 72, 44), (214, 110, 32), (212, 168, 42), (198, 184, 150), (44, 112, 62), (30, 76, 52),
    (32, 110, 122), (96, 160, 200), (34, 72, 150), (26, 42, 86), (128, 134, 134), (224, 224, 218), (166, 40, 108),
    (112, 72, 46),
]  # fmt: skip


def lin(rgb) -> np.ndarray:
    """sRGB (0..1) a lineal: los colores por vértice de glTF son lineales."""
    c = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def tint(rgb, mean) -> np.ndarray:
    """Color por vértice que lleva una textura de color medio ``mean`` (sRGB 0..255) al color ``rgb`` (sRGB 0..1)."""
    return np.clip(lin(rgb) / np.maximum(lin(np.asarray(mean, dtype=np.float32) / 255.0), 1e-3), 0.0, 1.0).astype(np.float32)


def _decode(data: bytes | None, size: int) -> np.ndarray | None:
    if data is None:
        return None
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB").resize((size, size), Image.LANCZOS), dtype=np.float32)


def _jpeg(arr: np.ndarray, quality: int = 86) -> bytes:
    out = io.BytesIO()
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB").save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _tile(src: np.ndarray, w: int, h: int, offset: int = 0) -> np.ndarray:
    reps_x, reps_y = w // src.shape[1] + 2, h // src.shape[0] + 2
    big = np.tile(src, (reps_y, reps_x, 1))
    return big[offset % src.shape[0] : offset % src.shape[0] + h, :w]


def _procedural_corrugation(size: int, seed: int = 7) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Corrugado trapezoidal de 10 costillas, sin red: (color, normal, orm) como arreglos 0..255."""
    rng = np.random.default_rng(seed)
    x = (np.arange(size) + 0.5) / size * 10.0
    profile = np.clip(1.8 * np.sin(2 * np.pi * x), -1.0, 1.0)
    slope = np.gradient(profile) * size / 10.0 * 0.06
    nx = np.tile(-slope, (size, 1))
    n = np.stack([nx, np.zeros_like(nx), np.ones_like(nx)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    grime = np.asarray(Image.fromarray((rng.random((32, 32)) * 255).astype(np.uint8)).resize((size, size), Image.BICUBIC), dtype=np.float32)
    colour = np.repeat((205.0 + (grime - 128.0) * 0.12)[..., None], 3, axis=-1)
    colour += np.tile(profile * 6.0, (size, 1))[..., None]
    orm = np.stack([np.full((size, size), 235.0) + np.tile(profile * 12.0, (size, 1)), np.full((size, size), 165.0), np.zeros((size, size))], axis=-1)
    return colour, (n * 0.5 + 0.5) * 255.0, orm


def _flatten(normal: np.ndarray, keep: float) -> np.ndarray:
    n = normal / 127.5 - 1.0
    n[..., :2] *= keep
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
    return (n * 0.5 + 0.5) * 255.0


def container_atlas(texture: material_catalog.Texture | None) -> dict:
    """Atlas de contenedor: imagen, mapa de normales y ORM (JPEG) más el color medio del costado (sRGB 0..255)."""
    tile = int(round(RIB_TILE_M * PX_M))
    if texture is not None:
        colour = _decode(texture.color, tile)
        normal = _decode(texture.normal, tile) if texture.normal else None
        orm = _decode(texture.orm, tile) if texture.orm else None
        if normal is None or orm is None:
            _, gen_n, gen_o = _procedural_corrugation(tile)
            normal = gen_n if normal is None else normal
            orm = gen_o if orm is None else orm
        # Pintura limpia: se deja la mitad de las manchas y se lleva a un blanco algo sucio.
        colour = colour.mean(axis=-1, keepdims=True).repeat(3, axis=-1)
        colour = 214.0 + (colour - colour.mean()) * 0.5
        orm[..., 2] = 0.0  # pintura, no metal desnudo
        orm[..., 1] = np.clip(orm[..., 1], 140.0, 220.0)
    else:
        colour, normal, orm = _procedural_corrugation(tile)
    img = np.full((ATLAS, ATLAS, 3), 200.0, np.float32)
    nrm = np.zeros((ATLAS, ATLAS, 3), np.float32)
    nrm[...] = (127.5, 127.5, 255.0)
    ao = np.zeros((ATLAS, ATLAS, 3), np.float32)
    ao[...] = (255.0, 180.0, 0.0)

    def fill(region, strength, offset=0):
        x0, y0, x1, y1 = region
        w, h = x1 - x0, y1 - y0
        img[y0:y1, x0:x1] = _tile(colour, w, h, offset)
        nrm[y0:y1, x0:x1] = _flatten(_tile(normal, w, h, offset), strength)
        # Las costillas se leen también de lejos, donde el mapa de normales ya no alcanza: luz horneada suave.
        img[y0:y1, x0:x1] *= 1.0 + 0.16 * (nrm[y0:y1, x0:x1, :1] / 127.5 - 1.0)
        ao[y0:y1, x0:x1] = _tile(orm, w, h, offset)

    def frame(region, rail_m, post_m, shade=0.86):
        x0, y0, x1, y1 = region
        r, p = max(2, int(rail_m * PX_M)), max(2, int(post_m * PX_M))
        for ys, xs in ((slice(y0, y0 + r), slice(x0, x1)), (slice(y1 - r, y1), slice(x0, x1)),
                       (slice(y0, y1), slice(x0, x0 + p)), (slice(y0, y1), slice(x1 - p, x1))):  # fmt: skip
            img[ys, xs] = img[ys, xs].mean(axis=(0, 1)) * shade
            nrm[ys, xs] = (127.5, 127.5, 255.0)
        # bisel: una línea de sombra donde el riel se junta con el corrugado
        img[y0 + r : y0 + r + 2, x0 + p : x1 - p] *= 0.7
        img[y1 - r - 2 : y1 - r, x0 + p : x1 - p] *= 0.8
        img[y0:y1, x0 + p : x0 + p + 2] *= 0.75
        img[y0:y1, x1 - p - 2 : x1 - p] *= 0.75
        c = max(3, int(0.16 * PX_M))  # cantoneras de esquina: fundición oscura
        for ys in (slice(y0, y0 + c), slice(y1 - c, y1)):
            for xs in (slice(x0, x0 + c), slice(x1 - c, x1)):
                img[ys, xs] *= 0.5
                ao[ys, xs, 1] = 230.0

    fill(SIDE, 1.0)
    frame(SIDE, 0.17, 0.2)
    fill(ROOF, 0.45, 37)
    frame(ROOF, 0.1, 0.1, 0.9)
    fill(FRONT, 1.0, 11)
    frame(FRONT, 0.2, 0.2)
    fill(DOOR, 0.55, 23)
    frame(DOOR, 0.22, 0.2)
    x0, y0, x1, y1 = DOOR
    mid = (x0 + x1) // 2
    img[y0:y1, mid - 1 : mid + 2] *= 0.35  # la junta entre las dos hojas
    inner = (x0 + int(0.2 * PX_M), x1 - int(0.2 * PX_M))
    bar_r = max(2, int(0.035 * PX_M))
    top, bottom = y0 + int(0.22 * PX_M), y1 - int(0.22 * PX_M)
    for f in (0.14, 0.38, 0.62, 0.86):  # cuatro barras de cierre, redondas y en relieve
        xc = int(inner[0] + (inner[1] - inner[0]) * f)
        xs = np.arange(xc - bar_r, xc + bar_r + 1)
        t = (xs - xc) / (bar_r + 0.5)
        n = np.stack([t, np.zeros_like(t), np.sqrt(np.clip(1 - t * t, 0.05, 1.0))], axis=-1)
        nrm[top:bottom, xs] = (n * 0.5 + 0.5) * 255.0
        img[top:bottom, xs] = np.clip(img[top:bottom, xs] * (1.08 + 0.1 * (1 - np.abs(t)))[None, :, None], 0, 255)
        for yc in (top + 6, bottom - 6):  # guías arriba y abajo
            img[yc - 3 : yc + 3, xc - 2 * bar_r : xc + 2 * bar_r] *= 0.6
        handle = (top + bottom) // 2 + int(0.25 * PX_M) * (1 if f < 0.5 else -1)
        hx = np.arange(xc, xc + int(0.32 * PX_M) * (1 if f in (0.14, 0.62) else -1), 1 if f in (0.14, 0.62) else -1)
        img[handle - 2 : handle + 3, hx] *= 0.55
        nrm[handle - 2 : handle, hx] = (127.5, 190.0, 220.0)
        nrm[handle + 1 : handle + 3, hx] = (127.5, 65.0, 220.0)
    for ys in (top + int(0.4 * PX_M), bottom - int(0.4 * PX_M)):  # bisagras
        for xs in (slice(x0 + int(0.2 * PX_M), x0 + int(0.32 * PX_M)), slice(x1 - int(0.32 * PX_M), x1 - int(0.2 * PX_M))):
            img[ys - 6 : ys + 6, xs] *= 0.55
    # Variante de patio en la banda libre del atlas. Escurrimientos bajo el marco y pintura mate.
    fill(WORN, .95, 71)
    frame(WORN, .17, .2, .75)
    strip = slice(WORN[1], WORN[3])
    rng = np.random.default_rng(82)
    stain = rng.random((1, ATLAS, 1)) ** 8 * np.exp(-np.arange(SIDE[3])[:, None, None] / 70)
    img[strip] *= .92 - stain * [.22, .39, .48]
    ao[strip, :, 1] = np.minimum(245, ao[strip, :, 1] + 42)
    mean = img[SIDE[1] : SIDE[3], SIDE[0] : SIDE[2]].reshape(-1, 3).mean(axis=0)
    return {"image": _jpeg(img), "normal_image": _jpeg(nrm, 90), "orm_image": _jpeg(ao, 84), "mean": mean}


def paint_material(texture: material_catalog.Texture | None) -> dict:
    """Pintura de barcos y grúas: imagen, normales y ORM (JPEG), metros por repetición y color medio."""
    if texture is not None:
        colour = _decode(texture.color, 512)
        grey = colour.mean(axis=-1, keepdims=True)
        # Un barco en servicio: apenas una sombra de las manchas y del relieve de la pintura gastada.
        colour = 222.0 + (np.repeat(grey, 3, axis=-1) - grey.mean()) * 0.18
        normal = _decode(texture.normal, 512) if texture.normal else None
        orm = None
        if texture.orm:  # sin la oclusión de las manchas: rugosidad pareja de pintura, nada de metal desnudo
            rough = Image.fromarray(_decode(texture.orm, 512)[..., 1].astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
            g = 150.0 + (np.asarray(rough, dtype=np.float32) - 128.0) * 0.2
            orm = _jpeg(np.stack([np.full_like(g, 255.0), g, np.zeros_like(g)], axis=-1), 84)
        out = {"image": _jpeg(colour), "normal_image": _jpeg(_flatten(normal, 0.3), 90) if normal is not None else None, "orm_image": orm}
    else:
        rng = np.random.default_rng(11)
        grime = np.asarray(Image.fromarray((rng.random((24, 24)) * 255).astype(np.uint8)).resize((512, 512), Image.BICUBIC), dtype=np.float32)
        colour = np.repeat((220.0 + (grime - 128.0) * 0.08)[..., None], 3, axis=-1)
        out = {"image": _jpeg(colour), "normal_image": material_catalog.normal_from_height(grime * 0.15 + 120.0, 1.0), "orm_image": None}
    out["mean"] = colour.reshape(-1, 3).mean(axis=0)
    out["size_m"] = PAINT_TILE_M
    return out


# ---- piezas con coordenadas de textura


def quad(mesh: MeshBuilder, p0, p1, z0: float, z1: float, colour, uv=(0.0, 1.0, 1.0, 0.0), top1: float | None = None, bottom1: float | None = None) -> None:
    """Pared vertical de ``p0`` a ``p1`` (afuera a la derecha). ``uv``: (u en p0, v abajo, u en p1, v arriba).
    ``top1``: alto distinto en ``p1`` (una borda que sube hacia la proa)."""
    p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1e-6:
        return
    normal = np.array([d[1] / length, -d[0] / length, 0.0], np.float32)
    z1b = z1 if top1 is None else top1
    u0, vb, u1, vt = uv
    mesh.add([[*p0, z0], [*p1, z0 if bottom1 is None else bottom1], [*p1, z1b], [*p0, z1]], normal, [0, 1, 2, 0, 2, 3], [[u0, vb], [u1, vb], [u1, vt], [u0, vt]], colour)


def box(mesh: MeshBuilder, centre, axis, half_u: float, half_v: float, z0: float, z1: float, colour, scale: float = PAINT_TILE_M) -> None:
    """Caja con la pintura repetida cada ``scale`` metros (costados y techo)."""
    ax = np.asarray(axis, np.float64)
    side = np.array([-ax[1], ax[0]])
    c = np.asarray(centre, np.float64)
    corners = [c - ax * half_u - side * half_v, c + ax * half_u - side * half_v, c + ax * half_u + side * half_v, c - ax * half_u + side * half_v]
    run = 0.0
    for k in range(4):
        p0, p1 = corners[k], corners[(k + 1) % 4]
        length = float(np.linalg.norm(p1 - p0))
        quad(mesh, p0, p1, z0, z1, colour, (run / scale, z0 / scale, (run + length) / scale, z1 / scale))
        run += length
    uv = [[float(p[0]) / scale, float(p[1]) / scale] for p in corners]
    mesh.add([[*p, z1] for p in corners], np.array([0.0, 0.0, 1.0], np.float32), [0, 1, 2, 0, 2, 3], uv, colour)


def _region_uv(region, flip: bool = False):
    x0, y0, x1, y1 = (v / ATLAS for v in region)
    return (x1, y1, x0, y0) if flip else (x0, y1, x1, y0)


def container(mesh: MeshBuilder, centre, axis, z0: float, colour, doors_back: bool = True, *, length=BOX_L, height=BOX_H, width=BOX_W, side_region=SIDE) -> None:
    """Un contenedor de 40 pies con las caras del atlas: costados, techo, puertas en un extremo y frente en el otro."""
    ax = np.asarray(axis, np.float64)
    side = np.array([-ax[1], ax[0]])
    c = np.asarray(centre, np.float64)
    hl, hw = length / 2, width / 2
    z1 = z0 + height
    a0, a1 = c - ax * hl - side * hw, c + ax * hl - side * hw  # costado derecho
    b1, b0 = c + ax * hl + side * hw, c - ax * hl + side * hw  # costado izquierdo
    quad(mesh, a0, a1, z0, z1, colour, _region_uv(side_region))
    quad(mesh, b1, b0, z0, z1, colour, _region_uv(side_region))
    back, front = (DOOR, FRONT) if doors_back else (FRONT, DOOR)
    quad(mesh, a1, b1, z0, z1, colour, _region_uv(front))
    quad(mesh, b0, a0, z0, z1, colour, _region_uv(back))
    x0, y0, x1, y1 = (v / ATLAS for v in ROOF)
    mesh.add([[*a0, z1], [*a1, z1], [*b1, z1], [*b0, z1]], np.array([0.0, 0.0, 1.0], np.float32), [0, 1, 2, 0, 2, 3],
             [[x0, y1], [x1, y1], [x1, y0], [x0, y0]], colour)  # fmt: skip


def beam(mesh: MeshBuilder, p, q, width: float, colour, scale: float = PAINT_TILE_M) -> None:
    """Viga de sección cuadrada entre dos puntos 3D cualesquiera (tirantes, patas inclinadas)."""
    p, q = np.asarray(p, np.float64), np.asarray(q, np.float64)
    d = q - p
    length = float(np.linalg.norm(d))
    if length < 1e-6:
        return
    d /= length
    ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = np.cross(d, ref)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(e1, d)
    h = width / 2
    offsets = [e1 * h + e2 * h, -e1 * h + e2 * h, -e1 * h - e2 * h, e1 * h - e2 * h]
    for k in range(4):
        o0, o1 = offsets[k], offsets[(k + 1) % 4]
        normal = (o0 + o1) / np.linalg.norm(o0 + o1)
        verts = [p + o0, p + o1, q + o1, q + o0]
        # sentido: que la cara mire hacia ``normal``
        tri = np.cross(verts[1] - verts[0], verts[2] - verts[0])
        idx = [0, 1, 2, 0, 2, 3] if float(tri @ normal) > 0 else [0, 2, 1, 0, 3, 2]
        mesh.add(verts, normal.astype(np.float32), idx, [[0.0, 0.0], [width / scale, 0.0], [width / scale, length / scale], [0.0, length / scale]], colour)
