"""Grafitis y manchas de uso: calcomanías apenas despegadas de muros, pilares y cierres.

Una ciudad real no está recién pintada. Esto agrega, en cualquier lugar del mundo y con reglas generales:

* **grafitis**: firmas (*tags*), letras infladas (*throw-ups*) y piezas abstractas de colores, todas dibujadas
  por código con trazos al azar: no forman palabras, marcas ni nombres. Van a la altura que alcanza una
  persona en la parte baja de los muros ciegos, galpones, muros de cierre, muros de viaductos y rampas de
  puentes y pilares; en un medianero, sobre el techo del vecino bajo (desde donde se sube a pintar).
  La densidad depende del lugar: mucha junto a las vías férreas, bajo los puentes y en zonas industriales;
  nada en edificios emblemáticos, templos, fachadas de oficinas o de vidrio.
* **manchas**: chorreo de agua y hollín bajo la cornisa y en lo alto de los medianeros, escurrimiento bajo
  los alféizares, tierra salpicada al pie de los muros y hollín en pilares y frentes de puentes.

Todo sale de un solo atlas (``atlas``) con variantes por región y va en un solo material semitransparente: un
cuadrilátero por calcomanía, separado ``PAINT_LIFT`` o ``LIFT`` metros del muro. La suerte de cada muro sale de su osm_id (o
de sus coordenadas, en las estructuras sin id), así que el mismo mapa da siempre lo mismo.
"""

from __future__ import annotations

import functools
import io
import zlib

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .gltf import MeshBuilder, Node, split_node

LIFT = 0.03  # metros entre el muro y la calcomanía: lo justo para que no parpadee
PAINT_LIFT = .006  # la pintura transmite el acabado del soporte, por debajo de la suciedad
ATLAS = 1024
REACH = 2.4  # hasta qué altura sobre el suelo pinta una persona de pie
# Rectángulos del atlas en píxeles (x, y, ancho, alto), por tipo. Cada uno deja un borde transparente.
CELLS = {
    "piece": [(i % 4 * 256, i // 4 * 112, 256, 112) for i in range(12)],
    "throw": [(i % 6 * 170, 336 + i // 6 * 88, 170, 88) for i in range(12)],
    "tag": [(i % 8 * 128, 512 + i // 8 * 64, 128, 64) for i in range(16)],
    "streak": [(256 * k, 640, 256, 256) for k in range(4)],
    "drip": [(64 * k, 896, 64, 128) for k in range(4)],
    "splash": [(256, 896, 384, 128), (640, 896, 384, 128)],
}
SIZES = {"piece": (2.65, 5.6), "throw": (1.55, 2.95), "tag": (0.58, 1.52)}  # ancho en metros, mínimo y máximo
# Pintura de las firmas: el atlas las trae blancas y el color de vértice las tiñe.
TAG_INKS = [(0.08, 0.08, 0.09), (0.08, 0.08, 0.09), (0.75, 0.76, 0.78), (0.80, 0.14, 0.12), (0.12, 0.30, 0.75), (0.95, 0.95, 0.93),
            (0.10, 0.45, 0.22), (0.85, 0.55, 0.10)]  # fmt: skip
# Estilos de fachada y cuánto grafiti reciben en su parte baja (0: nada).
STYLE_GRAFFITI = {"industrial": 1.0, "concrete": 0.9, "metal": 0.8, "brick": 0.7, "residential": 0.35, "retail": 0.3, "wood": 0.3,
                  "institutional": 0.12, "monumental": 0.0, "office": 0.0}  # fmt: skip
# Estructuras: grafiti en la parte baja, hollín y chorreo arriba (por cara de malla).
SURFACES = {"track": (0.68, 0.2), "bridge": (0.55, 0.45), "rail": (0.7, 0.4), "wall": (0.35, 0.25)}
WORSHIP = {"church", "cathedral", "chapel", "mosque", "temple", "synagogue", "shrine", "monastery", "basilica"}


def _seed(*parts) -> int:
    return zlib.crc32(":".join(str(p) for p in parts).encode()) & 0x7FFFFFFF


# ------------------------------------------------------------------ atlas


def _smooth(points: np.ndarray, per: int = 8) -> np.ndarray:
    """Curva suave (Catmull-Rom) por los puntos dados."""
    if len(points) < 3:
        return points
    p = np.vstack([points[:1], points, points[-1:]])
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for t in np.linspace(0.0, 1.0, per, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(p[-2])
    return np.asarray(out)


def _expand(mask, size):
    """Dilatación cuadrada de una máscara binaria en dos pasadas lineales."""
    a = np.asarray(mask) != 0
    for _ in range(2):
        prefix = np.pad(a.T, ((0, 0), (size // 2 + 1, size // 2))).cumsum(axis=1, dtype=np.int32)
        a = prefix[:, size:] != prefix[:, :-size]
    return Image.fromarray(a.astype(np.uint8) * 255)


# Esqueletos inventados, no un alfabeto. Coordenadas en una caja de 10 × 16.
# Las bifurcaciones se trazan por separado para variar el grosor y las uniones.
STROKES = (
    (((0, 3), (10, 0), (4, 8), (11, 14), (0, 16)), ((1, 10), (9, 7))),
    (((1, 16), (4, 0), (10, 4), (1, 12), (10, 15)),),
    (((1, 2), (8, 0), (10, 6), (1, 9), (3, 16), (10, 13)), ((5, 1), (4, 10))),
    (((10, 1), (0, 5), (7, 7), (1, 15), (10, 11)),),
    (((1, 0), (0, 12), (9, 6), (9, 15)), ((4, 10), (6, 1))),
    (((1, 15), (2, 1), (10, 5), (3, 9), (9, 14)), ((6, 8), (11, 7))),
    (((0, 6), (8, 0), (10, 10), (3, 16), (0, 11), (6, 8)),),
    (((0, 2), (4, 14), (9, 0)), ((1, 8), (10, 6), (9, 16))),
    (((0, 0), (10, 4), (1, 14), (9, 16)), ((0, 7), (10, 10))),
    (((1, 16), (6, 0), (10, 12), (0, 8)),),
    (((0, 0), (2, 10), (9, 2), (8, 15), (1, 14)),),
    (((0, 14), (1, 1), (6, 9), (10, 0), (8, 15)),),
)

# Fondo, extrusión, relleno superior e inferior, filete de contraste.
PALETTES = (
    ("#142639", "#186179", "#fff982", "#27d5ba", "#ef476f"),
    ("#241535", "#ab2251", "#ffdd52", "#ff7043", "#73eeef"),
    ("#171a27", "#565076", "#f8f7ec", "#9caebe", "#ff5633"),
    ("#24143f", "#4857ae", "#76effd", "#cd71f0", "#ffed99"),
    ("#37221b", "#d05142", "#fff8e1", "#faa572", "#83dba5"),
    ("#17212b", "#267175", "#d8ffac", "#87be29", "#ffe94a"),
    ("#281b39", "#632748", "#ffc7ef", "#e32c5d", "#68f6d0"),
    ("#091c36", "#157acf", "#fcffee", "#86dfff", "#ffab35"),
)


def _paths(rng, count, w, h, curve, spread):
    """Diferentes ritmos, sesgos y ascendentes, con los trazos ajustados al paño."""
    slant = rng.uniform(-.15, .52)
    picked = rng.choice(len(STROKES), count, replace=False)
    paths = []
    for i, key in enumerate(picked):
        scale = rng.uniform(.72, 1.14)
        dy = rng.uniform(-1.6, 1.6)
        mirror = rng.choice([-1, 1])
        glyph = []
        for skeleton in STROKES[key]:
            line = np.array(skeleton, dtype=float) + rng.uniform(-.8, .8, (len(skeleton), 2))
            line[:, 1] = (line[:, 1] - 8) * scale + dy
            line[:, 0] = (line[:, 0] - 5) * mirror + spread * i - line[:, 1] * slant
            glyph.append(_smooth(line, 5) if curve else line)
        paths.append(glyph)
    all_points = np.vstack([p for glyph in paths for p in glyph])
    centre = (all_points.max(0) + all_points.min(0)) / 2
    factor = np.array([w, h]) / np.ptp(all_points, axis=0)
    return [[(p - centre) * factor for p in glyph] for glyph in paths]


def _stroke(draw, points, width, colour, rounded=False):
    """Trazo a presión variable y punta de rotulador o de aerosol."""
    for i, (a, b) in enumerate(zip(points, points[1:])):
        d = b - a
        n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), .001)
        r, s = width[i:i + 2] * .5
        draw.polygon([tuple(v) for v in (a - n*r, a + n*r, b + n*s, b - n*s)], colour)
    for i, ((x, y), r) in enumerate(zip(points, width * .5)):
        if rounded or 0 < i < len(points) - 1:
            draw.ellipse((x-r, y-r, x+r, y+r), colour)


def _tag(rng, w, h):
    img = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    white = (255, 255, 255, 255)
    count = int(rng.integers(3, 7))
    paths = _paths(rng, count, w*.83, h*.69, rng.random() < .65, rng.uniform(6, 11))
    pen = h * rng.uniform(.046, .10)
    for glyph in paths:
        for line in glyph:
            width = pen * np.interp(np.linspace(0, 1, len(line)), [0, .29, .7, 1], [.22, 1.15, .92, .1])
            _stroke(draw, line + (w*.5, h*.46), width, white)
    if rng.random() < .74:
        line = _smooth(np.array([[.06, .91], [.85, .73], [.95, .78], [.61, .93]]) * (w, h))
        _stroke(draw, line, pen * np.linspace(.95, .08, len(line)), white)
    for _ in range(int(rng.integers(1, 5))):
        x, y = rng.uniform(.05, .95) * w, rng.uniform(.05, .3) * h
        draw.line((x, y, x+h*.05, y-h*.05), white, width=max(2, int(.55*pen)))
    return img


def _piece(rng, w, h, k, bubble):
    """Pintura en capas, sin imágenes externas ni polígonos superpuestos."""
    from PIL import ImageColor

    palette = 2 if bubble and k % 3 == 0 else (k + int(rng.integers(3))) % len(PALETTES)
    ink, shade, light, dark, rim = [ImageColor.getrgb(c) for c in PALETTES[palette]]
    count = int(rng.integers(2, 5) if bubble else rng.integers(4, 7))
    paths = _paths(rng, count, w * (.72 if bubble else .8), h * (.49 if bubble else .58),
                   bubble or k % 4 == 0, rng.uniform(10, 14))
    masks = []
    for glyph in paths:
        mask = Image.new("L", (w, h))
        draw = ImageDraw.Draw(mask)
        for line in glyph:
            p = line + (w*.485, h*.465)
            if bubble:
                width = h * np.interp(np.linspace(0, 1, len(p)), [0, .45, 1], rng.uniform(.145, .233, 3))
            else:
                width = h * rng.uniform(.08, .18, len(p))
            _stroke(draw, p, width, 255, bubble)
        masks.append(mask)
    silhouette = Image.fromarray(np.maximum.reduce([np.asarray(m) for m in masks]))
    outline = _expand(silhouette, 2 * round(h * .024) + 1)
    img = Image.new("RGBA", (w, h))
    if k % 3 != 1:
        ghost = _tag(rng, w, h)
        img.paste((*shade, 113), (0, 0, w, h), ghost.getchannel("A"))
    draw = ImageDraw.Draw(img)
    # Nubes, puntos de dispersión, gotas y pequeñas salpicaduras en el borde.
    for _ in range(38 if not bubble else 14):
        x, y = rng.uniform(.07, .93)*w, rng.uniform(.16, .82)*h
        r = min(rng.exponential(.041), .12)*h
        draw.ellipse((x-r, y-r, x+r, y+r), (*rim, int(rng.integers(90, 238))))
    halo = outline.filter(ImageFilter.GaussianBlur(h*.036))
    img.alpha_composite(Image.composite(Image.new("RGBA", img.size, (*ink, 130)), Image.new("RGBA", img.size), halo))
    for x in rng.integers(w//8, w*7//8, size=int(rng.integers(3, 12))):
        col = np.flatnonzero(np.asarray(outline)[:, x])
        if len(col):
            y = int(col[-1])
            end = min(h-3, y + rng.uniform(.04, .19)*h)
            draw.line((x, y, x, end), (*ink, 220), max(1, h//105))
            draw.ellipse((x-2, end-2, x+2, end+2), ink)
    depth = round(h * (.039 if bubble else .067))
    dx = rng.choice([-1, 1])
    edge = _expand(outline, 2 * round(h * .017) + 1)
    for d in range(depth, -1, -2):
        img.paste(rim, (int(dx*d), d), edge)
    for d in range(depth, 0, -1):
        img.paste(shade if not bubble else ink, (int(dx*d), d), outline)
    # Degradado con una línea de corte irregular y brillos en el lado de la luz.
    y, x = np.mgrid[:h, :w]
    t = y / h + .045 * np.sin(x / w * rng.uniform(4, 12))
    if k % 2:
        t = t*.45 + .52*(t > .49)
    t = np.clip(t + rng.normal(0, .028, t.shape), 0, 1)[..., None]
    fill = Image.fromarray((np.array(light)*(1-t) + np.array(dark)*t).astype(np.uint8))
    fd = ImageDraw.Draw(fill)
    for _ in range(32):
        x0, y0 = rng.integers(w), rng.integers(h)
        r = rng.uniform(.006, .036)*h
        fd.ellipse((x0-r, y0-r, x0+r, y0+r), light if y0 > h*.5 else dark)
    for mask in masks:
        img.paste(ink, (0, 0, w, h), _expand(mask, 2 * round(h*.019) + 1))
        img.paste(fill, (0, 0), mask)
        inner = np.asarray(mask)
        highlight = np.maximum(inner.astype(int) - np.roll(inner, (h//52, h//68), (0, 1)), 0)
        img.paste((255, 251, 229), (0, 0, w, h), Image.fromarray(highlight.astype(np.uint8)))
        # Contraformas a pincel. Cortes curvos para burbujas, facetas para piezas.
        yy, xx = np.where(inner)
        cx, cy = np.median(xx), np.median(yy)
        arc = rng.choice([-1, 1])
        if bubble:
            shape = rng.choice(4)
            if shape == 0:
                theta = np.linspace(0, 2*np.pi, 17)
                cut = np.column_stack([.037*np.cos(theta), .064*np.sin(theta)])
                sizes = .022 + .009*np.cos(theta)
            else:
                # El corte se abre hacia el exterior de la letra.
                cut = _smooth(np.array([
                    [[-.22, .07], [-.05, -.035], [.008, -.024], [.02, .053]],
                    [[.09, .29], [-.024, .05], [-.012, -.07], [.017, -.11]],
                    [[-.12, -.26], [.025, -.05], [.004, .014], [-.05, .042]]
                ])[shape-1])
                sizes = np.linspace(.053, .006, len(cut))
        elif rng.random() < .38:
            continue
        else:
            cut = np.array([[-.16, -.10], [.038, -.025], [-.034, .028]])
            sizes = np.array([.014, .042, .0])
        cut = cut * (arc*h*rng.uniform(.76, 1.17), h*rng.uniform(.72, 1.14)) + (cx, cy)
        accents = Image.new("L", img.size)
        _stroke(ImageDraw.Draw(accents), cut, sizes*h, 255)
        img.paste(ink, (0, 0, w, h), Image.fromarray(np.minimum(inner, np.asarray(accents))))
    draw = ImageDraw.Draw(img)
    if not bubble and k % 2 == 0:
        for _ in range(3):
            x, y = rng.uniform(.12, .88)*w, rng.uniform(.16, .73)*h
            r = rng.uniform(.036, .085)*h
            draw.polygon([(x-r, y), (x-1, y-1), (x, y-r), (x+2, y-1),
                          (x+r, y), (x+1, y+1), (x, y+r), (x-2, y+1)], (255, 255, 243))
    return img


def _fade_x(w: int, share: float = 0.12) -> np.ndarray:
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)
    e = np.clip(np.minimum(x, 1 - x) / share, 0.0, 1.0)
    return e * e * (3 - 2 * e)


def _noise1(rng, n: int, cells: int) -> np.ndarray:
    grid = rng.random(cells + 1)
    return np.interp(np.linspace(0, cells, n), np.arange(cells + 1), grid)


def _streak(rng, w: int, h: int) -> Image.Image:
    """Chorreo bajo una cornisa: franja de hollín arriba y hilos verticales que se desvanecen hacia abajo."""
    cols = np.clip(_noise1(rng, w, 9) * 0.6 + _noise1(rng, w, 31) * 0.7 - 0.45, 0.0, 1.0)
    reach = 0.35 + 0.65 * _noise1(rng, w, 13)  # cada hilo baja distinto
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    run = np.clip(1.0 - y / reach[None, :], 0.0, 1.0) ** 1.3 * cols[None, :]
    band = np.clip(1.0 - y / 0.18, 0.0, 1.0) ** 1.5 * (0.5 + 0.3 * _noise1(rng, w, 17))[None, :]
    alpha = np.maximum(run, band) * _fade_x(w)[None, :] * (0.85 + 0.3 * rng.random((h, w)))
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (38, 36, 33)
    return Image.fromarray(np.dstack([rgb, np.clip(alpha * 0.78 * 255, 0, 255)]).astype(np.uint8), "RGBA")


def _drip(rng, w: int, h: int) -> Image.Image:
    """Escurrimiento bajo un alféizar: angosto arriba, se ensancha y se apaga al bajar."""
    x = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    wiggle = 0.12 * np.sin(y * rng.uniform(4, 9) + rng.uniform(0, 6))
    spread = 0.35 + 0.5 * y
    core = np.exp(-(((x - wiggle) / spread) ** 2) * 2.0)
    alpha = np.maximum(core, 0.35 * np.exp(-(((x - wiggle) / (spread * 1.8)) ** 2))) * (1.0 - y) ** 1.1
    alpha *= 0.8 + 0.4 * rng.random((h, w))
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (58, 54, 47)
    return Image.fromarray(np.dstack([rgb, np.clip(alpha * 0.72 * 255, 0, 255)]).astype(np.uint8), "RGBA")


def _splash(rng, w: int, h: int) -> Image.Image:
    """Tierra salpicada al pie del muro: fuerte abajo, borde de arriba irregular y gotas sueltas."""
    edge = 0.35 + 0.35 * _noise1(rng, w, 11) + 0.15 * _noise1(rng, w, 47)
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]  # 1 abajo
    alpha = np.clip((y - (1.0 - edge[None, :])) / np.maximum(edge[None, :], 0.05), 0.0, 1.0) ** 0.8
    dots = (rng.random((h, w)) < 0.025 * y) * rng.uniform(0.3, 0.8, (h, w))
    alpha = np.maximum(alpha, dots) * _fade_x(w)[None, :]
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (92, 76, 57)
    return Image.fromarray(np.dstack([rgb, np.clip(alpha * 0.6 * 255, 0, 255)]).astype(np.uint8), "RGBA")


@functools.lru_cache(maxsize=4)
def atlas(region: str = "") -> bytes:
    """Atlas compartido de todas las calcomanías (PNG con transparencia), siempre igual."""
    rng = np.random.default_rng(1111)
    sheet = Image.new("RGBA", (ATLAS, ATLAS), (0, 0, 0, 0))
    scale, margin = 2, 6
    for kind, rects in CELLS.items():
        for k, (x, y, w, h) in enumerate(rects):
            iw, ih = (w - 2 * margin) * scale, (h - 2 * margin) * scale
            if kind in SIZES:
                brush = np.random.default_rng(_seed(region, k, kind))
                tile = _tag(brush, iw, ih) if kind == "tag" else _piece(brush, iw, ih, k, kind == "throw")
            elif kind == "streak":
                tile = _streak(rng, iw, ih)
            elif kind == "drip":
                tile = _drip(rng, iw, ih)
            else:
                tile = _splash(rng, iw, ih)
            if kind in SIZES:
                # Pintura vieja debajo, pérdida de pigmento a dos escalas. Componer
                # aquí evita polígonos transparentes coincidentes sobre el muro.
                wear = np.random.default_rng(_seed(kind, k, "wear"))
                grain = wear.random((ih, iw), dtype=np.float32)
                field = Image.fromarray(wear.integers(0, 256, (16, 32), dtype=np.uint8)).resize((iw, ih), Image.BILINEAR)
                age = (.09, .21, .12, .32)[k % 4]
                opacity = (.985 if kind == "tag" else .89) - age * (grain + np.asarray(field) / 255.)
                tile.putalpha(Image.fromarray((np.asarray(tile.getchannel("A")) * opacity).astype(np.uint8)))
            sheet.paste(tile.resize((w - 2 * margin, h - 2 * margin), Image.LANCZOS), (x + margin, y + margin))
    # Bajo lo transparente, el color vecino: así el filtrado y los mipmaps no dejan bordes negros.
    arr = np.asarray(sheet).copy()
    rgb = Image.fromarray(arr[..., :3]).filter(ImageFilter.MaxFilter(5))
    clear = arr[..., 3] < 8
    arr[..., :3][clear] = np.asarray(rgb)[clear]
    out = io.BytesIO()
    Image.fromarray(arr, "RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue()


def nodes(mesh: MeshBuilder, material: int) -> list[Node]:
    """Reúne grupos próximos partidos por la cuadrícula sin agrandar el límite de descarte."""
    tile = 128.0
    parts = split_node(Node("Grime", [(mesh, material)]), tile)
    if len(parts) <= 1:
        return parts
    # Solo comparar celdas contiguas. La clave inicial sigue siendo válida al añadir
    # fragmentos porque el grupo conserva sus vértices y nunca supera una celda.
    groups = {}
    for node in parts:
        piece = node.primitives[0][0]
        pos, normal, uv, colour, indices = piece.arrays()
        low, high = pos[:, :2].min(axis=0), pos[:, :2].max(axis=0)
        x, y = np.floor((low + high) / (2 * tile)).astype(int)
        best = None
        for i in range(x - 1, x + 2):
            for j in range(y - 1, y + 2):
                for group in groups.get((i, j), ()):
                    other, lower, upper = group
                    # Evitar que un lote denso o separado obligue a dibujar demasiadas
                    # caras ocultas. El presupuesto solo se aplica al juntar piezas.
                    if other.primitives[0][0].triangle_count + piece.triangle_count > 128:
                        continue
                    if np.maximum(low - upper, lower - high).max() > tile / 4:
                        continue
                    lo, hi = np.minimum(lower, low), np.maximum(upper, high)
                    size = hi - lo
                    if size.max() <= tile:
                        score = float(size @ size)
                        if best is None or score < best[0]:
                            best = score, group, lo, hi
        if best is None:
            groups.setdefault((x, y), []).append([node, low, high])
        else:
            _, group, lo, hi = best
            group[1:] = lo, hi
            target = group[0].primitives[0][0]
            target.add(pos, normal, indices, uv, colour, piece.attributes())
    return [group[0] for cell in groups.values() for group in cell]


def material_spec(region: str = "") -> dict:
    """Argumentos del único material de las calcomanías: semitransparente (un poco menos de alfa 1 pide mezcla)."""
    return dict(image=atlas(region), image_mime="image/png", color=(1.0, 1.0, 1.0, 0.99), roughness=0.92)


def _uv(kind: str, k: int) -> tuple[float, float, float, float]:
    x, y, w, h = CELLS[kind][k % len(CELLS[kind])]
    m = 6
    return (x + m) / ATLAS, (y + m) / ATLAS, (x + w - m) / ATLAS, (y + h - m) / ATLAS


def _aspect(kind: str) -> float:
    _, _, w, h = CELLS[kind][0]
    return (w - 12) / (h - 12)


# ------------------------------------------------------------------ lugar


def _protected(tags):
    return (any(tags.get(k) not in (None, "no") for k in ("heritage", "historic", "listed_status", "protected"))
            or tags.get("barrier") == "city_wall" or tags.get("wall") in ("historic", "dry_stone", "gabion")
            or tags.get("artwork_type") == "mural" or tags.get("graffiti") == "no"
            or tags.get("location") == "underground" or tags.get("indoor") == "yes"
            or str(tags.get("level", "")).startswith("-") or tags.get("building") == "bunker"
            or tags.get("building:material", tags.get("material")) in ("glass", "mirror", "mesh", "wire")
            or tags.get("amenity") in ("place_of_worship", "school", "hospital", "kindergarten")
            or tags.get("building") in WORSHIP)


class Site:
    """Contexto de la escena (vías, puentes, zonas industriales) y la malla donde se juntan las calcomanías."""

    def __init__(self, features: list, hf, rules: dict, urban: bool = True, seed: int = 1):
        from .streets import classify_way

        rule = rules.get("grime", {})
        self.hf = hf
        self.seed = seed
        self.region = str(rules.get("country") or "").upper()
        self.exclude = set(map(int, rule.get("exclude_ids", [])))
        # Un punto OSM no identifica una cara ni da licencia para reproducir la obra.
        # Las obras se conservan libres y solo orientan el contexto del barrio.
        art = [f.geom for f in features if f.tags.get("artwork_type") in ("graffiti", "mural")]
        self.art = shapely.STRtree(art)
        self.audit = {"mapped_art": len(art), "estimated": 0, "types": {}, "surfaces": {}}
        avoid = []
        buildings = []
        for f in features:
            if f.kind in ("building", "building_part"):
                buildings.append(f.geom)
            if _protected(f.tags) or f.osm_id in self.exclude:
                avoid.append(f.geom.buffer(12 if f.tags.get("bridge") not in (None, "no") else .55))
            elif f.kind in ("entrance", "parking_entrance"):
                avoid.append(f.geom.buffer(1.35))
            elif f.kind in ("traffic_signals", "stop", "give_way", "street_lamp", "bollard"):
                avoid.append(f.geom.buffer(.6))
            elif f.kind in ("road", "rail") and f.tags.get("bridge") in (None, "no") and f.tags.get("tunnel") in (None, "no"):
                way = classify_way(f, rules) if f.kind == "road" and "roads" in rules else None
                radius = way.width / 2 if way else (1.6 if f.kind == "rail" else 1.)
                avoid.append(f.geom.buffer(radius))
        self.obstacles = shapely.STRtree(avoid)
        self.buildings = shapely.STRtree(buildings)
        self.graffiti = float(rule.get("graffiti", 1.0))
        self.stains = float(rule.get("stains", 1.0))
        self.max_decals = int(rule.get("max_decals", 8000))
        self.base = 0.18 if urban else 0.05
        self.mesh = MeshBuilder()
        self.recent = {kind: [] for kind in SIZES}
        self.openings = []
        self.counts = {"graffiti": 0, "stains": 0}
        # El tranvía va por la calle: no cuenta como el borde de una vía férrea.
        rails = [f.geom for f in features if f.kind == "rail" and f.tags.get("tunnel") not in ("yes", "building_passage")
                 and f.tags.get("railway") not in ("abandoned", "razed", "proposed", "tram")]  # fmt: skip
        bridges_ = [f.geom for f in features if f.kind in ("road", "rail") and f.tags.get("bridge") not in (None, "no")]
        industry = [f.geom for f in features if f.kind in ("landuse", "ground") and f.tags.get("landuse") in ("industrial", "railway", "brownfield")]
        self.rails = unary_union(rails) if rails else None
        self.bridges = unary_union(bridges_) if bridges_ else None
        self.industry = unary_union([g for g in industry if g.geom_type in ("Polygon", "MultiPolygon")]) if industry else None
        for g in (self.rails, self.bridges, self.industry):
            if g is not None and not g.is_empty:
                shapely.prepare(g)

    @property
    def full(self) -> bool:
        return sum(self.counts.values()) >= self.max_decals

    def pressure(self, x: float, y: float) -> float:
        """Cuánto se pinta en ese punto, entre 0 y 1: más junto a las vías, bajo los puentes y en la industria."""
        p, point = self.base, Point(x, y)
        if self.rails is not None and not self.rails.is_empty:
            d = self.rails.distance(point)
            p += 0.85 * float(np.clip((150.0 - d) / 125.0, 0.0, 1.0))
        if self.bridges is not None and not self.bridges.is_empty:
            d = self.bridges.distance(point)
            p += 0.6 * float(np.clip((60.0 - d) / 40.0, 0.0, 1.0))
        if self.industry is not None and not self.industry.is_empty and self.industry.intersects(point.buffer(15.0)):
            p += 0.5
        return float(min(1.0, p))

    def context(self, p0, p1, party=False) -> float:
        """Rechazo geométrico y peso local, sin asumir una tasa por nacionalidad."""
        edge = LineString([p0, p1])
        if any(edge.distance(door) < .35 for door in self.openings):
            return 0
        if self.obstacles.query(edge, predicate="dwithin", distance=.06).size:
            return 0
        if self.art.query(edge, predicate="dwithin", distance=4).size:
            return 0
        dx, dy = p1 - p0
        normal = np.array([dy, -dx]) / edge.length
        if not party:
            strip = Polygon([p0 + .02 * normal, p1 + .02 * normal, p1 + .8 * normal, p0 + .8 * normal])
            if self.buildings.query(strip, predicate="intersects").size:
                return 0
        weight = 1.25 if self.art.query(edge, predicate="dwithin", distance=100).size else 1.
        if self.rails is not None and edge.distance(self.rails) < 35:
            mid = (p0 + p1) / 2
            if Point(mid + normal).distance(self.rails) > Point(mid).distance(self.rails):
                weight *= .35
        return weight

    # -------------------------------------------------------------- piezas

    def quad(self, p0, p1, z0, z1, kind: str, k: int, colour=(1.0, 1.0, 1.0), top=None) -> None:
        """Calcomanía entre ``p0`` y ``p1`` (de izquierda a derecha, vista desde afuera), de ``z0`` a ``z1``.

        ``z0`` y ``z1`` pueden ser pares (una altura por extremo) para seguir el suelo en pendiente."""
        if self.full:
            return
        p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
        d = p1 - p0
        length = float(np.hypot(*d))
        if length < 0.05:
            return
        n = np.array([d[1] / length, -d[0] / length])
        lift = PAINT_LIFT if kind in SIZES else LIFT
        a, b = p0 + n * lift, p1 + n * lift
        za0, zb0 = (z0, z0) if np.ndim(z0) == 0 else z0
        za1, zb1 = (z1, z1) if np.ndim(z1) == 0 else z1
        u0, v0, u1, v1 = _uv(kind, k)
        self.mesh.add([[a[0], a[1], za0], [b[0], b[1], zb0], [b[0], b[1], zb1], [a[0], a[1], za1]],
                      np.array([n[0], n[1], 0.0], np.float32), [0, 1, 2, 0, 2, 3],
                      [[u0, v1], [u1, v1], [u1, v0], [u0, v0]], colour)  # fmt: skip
        self.counts["graffiti" if kind in SIZES else "stains"] += 1

    def graffito(self, rng, p0, p1, bottom: float, room: float, big: bool = True, surface="building") -> bool:
        """Un grafiti sobre el tramo ``p0``–``p1`` del muro, con ``room`` metros de alto disponibles sobre ``bottom``."""
        length = float(np.hypot(*(np.asarray(p1) - np.asarray(p0))))
        if self.full or room < .4:
            return False
        choices = ["tag", "tag", "throw"]
        if big:
            choices += ["piece"] * (3 if surface in ("track", "rail", "bridge") else 1)
            if self.art.query(LineString([p0, p1]), predicate="dwithin", distance=100).size:
                choices += ["piece", "piece"]
        kind = choices[int(rng.integers(len(choices)))]
        lo, hi = SIZES[kind]
        width = min(rng.uniform(lo, hi), length - 0.3, (room - 0.05) * _aspect(kind))
        if width < lo * 0.7:
            if kind == "tag":
                return False
            kind = "tag"
            lo, hi = SIZES[kind]
            width = min(rng.uniform(lo, hi), length - 0.3, (room - 0.05) * _aspect(kind))
            if width < lo * 0.7:
                return False
        # Mezcla trazos compactos con otros más tendidos sin alterar la secuencia de ubicación.
        shape = np.random.default_rng(_seed(self.seed, kind, *np.round(p0, 2)))
        tall = min(room - .05, width / _aspect(kind) * shape.uniform(.83, 1.22))
        t0 = rng.uniform(0.15, max(0.16, length - width - 0.15)) / length
        p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
        a = p0 + (p1 - p0) * t0
        b = a + (p1 - p0) * (width / length)
        z = bottom + rng.uniform(0.0, max(0.0, room - tall) * (.91 if kind == "tag" else .65))
        # El terreno puede subir entre los extremos de una cara larga.
        sample = np.linspace(a, b, max(3, int(width / .4) + 1))
        ground = self.hf.sample(sample[:, 0], sample[:, 1])
        if z < float(max(ground)) + .06 or (surface != "party" and z + tall > float(min(ground)) + REACH + .2):
            return False
        # Semilla regional para la paleta, sin cambiar el soporte.
        tint = np.random.default_rng(_seed(self.region, kind, int(rng.integers(6))))
        colour = TAG_INKS[int(tint.integers(len(TAG_INKS)))] if kind == "tag" else tint.uniform(.55, 1., 3)
        self.audit["estimated"] += 1
        for key, value in (("types", kind), ("surfaces", surface)):
            counts = self.audit[key]
            counts[value] = counts.get(value, 0) + 1
        # Evitar repetir la misma silueta en una secuencia de caras próximas.
        recently = self.recent[kind]
        variants = [k for k in range(len(CELLS[kind])) if k not in recently]
        variant = int(rng.choice(variants))
        recently.append(variant)
        del recently[:-8]
        self.quad(a, b, z, z + tall, kind, variant, colour)
        return True

    def band(self, rng, p0, p1, z0, z1, kind: str, piece: tuple[float, float] = (2.0, 4.5), colour=(1.0, 1.0, 1.0)) -> None:
        """Franja de manchas a lo largo de un muro, en trozos de ``piece`` metros con variantes al azar."""
        p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
        length = float(np.hypot(*(p1 - p0)))
        if length < 0.8:
            return
        at = 0.0
        while at < length - 0.4:
            w = min(rng.uniform(*piece), length - at)
            if w < 0.6:
                break
            ta, tb = at / length, (at + w) / length
            a, b = p0 + (p1 - p0) * ta, p0 + (p1 - p0) * tb
            za0 = z0(ta) if callable(z0) else z0
            zb0 = z0(tb) if callable(z0) else z0
            za1 = z1(ta) if callable(z1) else z1
            zb1 = z1(tb) if callable(z1) else z1
            self.quad(a, b, (za0, zb0), (za1, zb1), kind, int(rng.integers(len(CELLS[kind]))), colour)
            at += w * rng.uniform(0.75, 1.15)  # algo de traslape o de hueco entre trozos

    # -------------------------------------------------------------- edificios

    def building(self, poly: Polygon, ref: float, eave: float, osm_id: int, style: str, tags: dict, *, special: bool = False,
                 glass: bool = False, blind=None, shop: bool = False, variant: int = 0, level_height: float = 3.2,
                 bay_width: float = 3.4, wall_base: float | None = None, windows: bool = False, neighbours: list | None = None,
                 wear=None) -> int:  # fmt: skip
        """Calcomanías de un edificio. ``special``: emblemático, icónico o templo (casi nada de grafiti);
        ``blind(p0, p1)``: prueba de medianero; ``neighbours``: (polígono, alto) de los vecinos, para saber desde
        dónde asoma un medianero; ``windows``: la fachada es la de ventanas por módulo de ``mapgen.facades``;
        ``wear``: desgaste según edad y clima (``mapgen.weathering.Wear``); sin él, la suciedad es al azar.
        Devuelve cuántas calcomanías agregó."""
        if self.full or eave - ref < 2.5:
            return 0
        before = sum(self.counts.values())
        rng = np.random.default_rng(_seed(osm_id, "grime"))
        c = poly.centroid
        pressure = self.pressure(c.x, c.y)
        protected = _protected(tags) or osm_id in self.exclude
        paint = 0.0 if (special or protected or glass) else STYLE_GRAFFITI.get(style, 0.3)
        paint *= self.graffiti * pressure
        if wear is None:
            age = self.stains * (0.35 if special or glass else 1.0) * rng.uniform(0.5, 1.0)  # unos están más sucios que otros
            if style == "office" and glass:
                age *= 0.2
            # Probabilidades de cada mancha por muro y alto de la salpicadura (sin edad conocida).
            odds = {"party": 0.75 * age, "streak": 0.55 * age, "splash": 0.6 * age, "drip": 0.16 * age, "damp": 0.0}
            splash_h, splash_tint, damp_tint, run = (0.35, 0.7), (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), 1.0
        else:
            # Edad y clima mandan; el azar solo reparte (un edificio algo más sucio que su gemelo).
            jitter = self.stains * rng.uniform(0.8, 1.0)
            odds = {"party": 0.9 * wear.streaks * jitter, "streak": 0.85 * wear.streaks * jitter, "splash": 1.1 * wear.splash * jitter,
                    "drip": 0.3 * wear.drips * jitter, "damp": 0.9 * wear.damp * jitter}  # fmt: skip
            splash_h = (0.8 * wear.splash_height, 1.1 * wear.splash_height)
            splash_tint, damp_tint, run = wear.splash_colour, wear.damp_colour, 0.7 + 0.8 * wear.rain
        wall_base = ref if wall_base is None else wall_base
        tall = eave - ref
        poly = orient(poly, 1.0)
        ring = np.asarray(poly.exterior.coords)[:-1]
        if len(ring) < 3:
            return 0
        nxt = np.roll(ring, -1, axis=0)
        lengths = np.linalg.norm(nxt - ring, axis=1)
        flags = [bool(blind(ring[i], nxt[i])) if blind is not None else False for i in range(len(ring))]
        ground = self.hf.sample(ring[:, 0], ring[:, 1])
        ground_n = np.roll(ground, -1)
        for i in range(len(ring)):
            length = float(lengths[i])
            if length < 1.5:
                continue
            p0, p1 = ring[i], nxt[i]
            g0, g1 = float(ground[i]), float(ground_n[i])
            if flags[i]:
                # Medianero: asoma sobre el vecino. Chorreo de agua y hollín desde arriba; grafiti si se llega desde su techo.
                mid = (p0 + p1) / 2
                n = np.array([p1[1] - p0[1], p0[0] - p1[0]]) / length
                probe = Point(*(mid + n * 0.8))
                beside = max([h for g, h in (neighbours or []) if g.intersects(probe)], default=0.0)
                exposed = ref + beside
                if eave - exposed < 1.5:
                    continue
                if rng.random() < odds["party"]:
                    drop = min(eave - exposed, rng.uniform(2.0, 6.0) * run)
                    self.band(rng, p0, p1, eave - drop, eave, "streak", (3.0, 6.0))
                ink = np.random.default_rng(_seed(osm_id, self.seed, i, "paint"))
                if 0 < beside < 9 and paint > 0 and ink.random() < paint * self.context(p0, p1, party=True):
                    # Si el vecino cambia a mitad de tramo, usar el más alto.
                    strip = LineString([p0 + n * .25, p1 + n * .25])
                    beside = max([h for g, h in (neighbours or []) if g.intersects(strip)], default=beside)
                    if beside >= 9:
                        continue
                    exposed = ref + beside
                    low = max(exposed, g0, g1, wall_base) + .25
                    self.graffito(ink, p0, p1, low, min(REACH, eave - low - .08), surface="party")
                continue
            # Muro a la vista: chorreo bajo la cornisa.
            if tall >= (5.0 if wear is None else 3.5) and rng.random() < odds["streak"]:
                drop = min(tall * 0.4 * min(1.25, run), rng.uniform(1.0, 2.8) * run)
                self.band(rng, p0, p1, eave - drop, eave - 0.05, "streak")
            # Tierra salpicada al pie (no frente a vitrinas).
            if not shop and rng.random() < odds["splash"]:
                h = rng.uniform(*splash_h)
                self.band(rng, p0, p1, lambda t, a=g0, b=g1: a + (b - a) * t - 0.05, lambda t, a=g0, b=g1, h=h: a + (b - a) * t + h, "splash", (2.0, 4.0),
                          splash_tint)  # fmt: skip
            # Humedad que sube del suelo: mancha más alta y pareja, verdín donde llueve mucho.
            if not shop and odds["damp"] > 0 and rng.random() < odds["damp"]:
                h = min(tall * 0.3, rng.uniform(0.5, 1.3) * (0.6 + 0.6 * wear.rain))
                self.band(rng, p0, p1, lambda t, a=g0, b=g1: a + (b - a) * t - 0.05, lambda t, a=g0, b=g1, h=h: a + (b - a) * t + h, "splash", (3.0, 6.0),
                          damp_tint)  # fmt: skip
            # Solo la chapa industrial carece de huecos en todos los módulos.
            if paint > 0 and style == "industrial" and not (shop or windows) and length >= 1.6:
                ink = np.random.default_rng(_seed(osm_id, self.seed, i, "paint"))
                slots = max(1, int(length / 5))
                cuts = np.linspace(0., 1., slots+1)
                if slots > 2:
                    gaps = np.random.default_rng(_seed(osm_id, self.seed, i, "spacing"))
                    cuts[1:-1] += gaps.uniform(-.28, .28, slots-1) / slots
                for j in range(slots):
                    if self.full:
                        break
                    a, b = (p0 + (p1 - p0) * t for t in cuts[j:j+2])
                    if ink.random() < min(.8, paint * self.context(a, b)):
                        low = max(g0, g1, ref, wall_base) + .15
                        self.graffito(ink, a, b, low, min(REACH, eave - low - .08))
        # Escurrimiento bajo los alféizares: las ventanas van donde las pone ``layers.add_walls``.
        if windows and style == "residential" and odds["drip"] > 0:
            self._window_drips(rng, ring, nxt, lengths, flags, ref, eave, wall_base, variant, level_height, bay_width, odds["drip"])
        return sum(self.counts.values()) - before

    def _window_drips(self, rng, ring, nxt, lengths, flags, ref, eave, wall_base, variant, level_height, bay_width, rate) -> None:
        from .layers import _split_runs, _wall_runs

        floors = max(1, round((eave - ref) / level_height))
        fh = (eave - ref) / floors
        sill = {0: 0.72, 1: 0.93, 2: 0.68}.get(variant, 0.72)  # fondo de la ventana, en fracción del piso (desde arriba)
        half = {0: 0.23, 1: 0.26, 2: 0.38}.get(variant, 0.23)  # medio ancho de la ventana, en fracción del módulo
        runs = _split_runs(_wall_runs(ring), {i: f for i, f in enumerate(flags)})
        for run in runs:
            total = float(lengths[run].sum())
            if total < 2.4:
                continue
            bays = max(1, round(total / bay_width))
            bay = total / bays
            starts = np.concatenate([[0.0], np.cumsum(lengths[run])])
            for k in range(bays):
                centre = (k + 0.5) * bay
                j = int(np.searchsorted(starts, centre, side="right") - 1)
                j = min(max(j, 0), len(run) - 1)
                i = run[j]
                t = (centre - starts[j]) / max(float(lengths[i]), 1e-6)
                p0, p1 = ring[i], nxt[i]
                d = (p1 - p0) / max(float(lengths[i]), 1e-6)
                for f in range(floors):
                    z = eave - f * fh - sill * fh  # bajo el alféizar
                    if z < wall_base + 0.4 or rng.random() > rate:
                        continue
                    w = bay * half * rng.uniform(0.6, 1.2)
                    mid = p0 + (p1 - p0) * t + d * bay * rng.uniform(-0.05, 0.05)
                    drop = min(z - wall_base - 0.1, fh * rng.uniform(0.35, 0.8))
                    if drop < 0.3:
                        continue
                    self.quad(mid - d * w / 2, mid + d * w / 2, z - drop, z - 0.03, "drip", int(rng.integers(len(CELLS["drip"]))))

    # -------------------------------------------------------------- estructuras

    def surfaces(self, mesh: MeshBuilder | None, kind: str) -> int:
        """Calcomanías sobre las caras verticales de una malla de estructuras: puentes (``bridge``), viaductos
        ferroviarios (``rail``) o muros de cierre (``wall``). Lee los cuadriláteros tal como los arman
        ``bridges``, ``rails`` y ``barriers`` (cuatro vértices y dos triángulos cada uno)."""
        if mesh is None or mesh.empty or self.full:
            return 0
        before = sum(self.counts.values())
        paint_rate, stain_rate = SURFACES[kind]
        faces = vertical_faces(mesh)
        if kind in ("track", "wall"):
            faces = _panels(faces, self.seed)
        for p0, p1, lo, hi in faces:
            if self.full:
                break
            length = float(np.hypot(*(p1 - p0)))
            if length < 0.9:
                continue
            mid = (p0 + p1) / 2
            rng = np.random.default_rng(_seed(kind, int(round(mid[0] * 10)), int(round(mid[1] * 10)), int(round(lo.mean() * 10))))
            ground = self.hf.sample(np.array([p0[0], p1[0]]), np.array([p0[1], p1[1]]))
            bottom, top = float(max(lo)), float(min(hi))
            if top - bottom < 0.5:
                continue
            at_ground = bool(np.all(lo - ground < 0.7))
            if kind == "wall" and top - bottom > 4.5:
                continue  # una muralla histórica: no se toca
            pressure = self.pressure(*mid)
            # Hollín y chorreo desde arriba (pilares, frentes y muros de viaducto).
            if rng.random() < stain_rate * self.stains and top - bottom >= 1.0:
                drop = min(top - bottom, rng.uniform(1.0, 3.5) if kind != "wall" else rng.uniform(0.4, 1.0))
                self.quad(p0, p1, (hi[0] - drop, hi[1] - drop), (hi[0] - 0.02, hi[1] - 0.02), "streak", int(rng.integers(len(CELLS["streak"]))))
            if not at_ground:
                continue
            if rng.random() < 0.35 * self.stains:
                h = rng.uniform(0.3, 0.6)
                self.quad(p0, p1, (ground[0] - 0.05, ground[1] - 0.05), (ground[0] + h, ground[1] + h), "splash", int(rng.integers(2)))
            low = max(bottom, float(max(ground))) + .16
            room = min(REACH, top - low - .08)
            if room < .45 or self.graffiti <= 0 or self.full:
                continue
            ink = np.random.default_rng(_seed(kind, self.seed, *np.round(mid, 2)))
            chance = paint_rate * self.graffiti * pressure * self.context(p0, p1)
            if kind == "track":
                # Tramos de actividad desigual, correlacionados a lo largo de un mismo cierre.
                district = _seed(self.seed, "strip", *np.floor(mid / 14).astype(int)) % 10
                chance *= .32 if district < 3 else 1.16
            if ink.random() < min(.85, chance):
                self.graffito(ink, p0, p1, low, room, big=length >= 2.1, surface=kind)
        return sum(self.counts.values()) - before

    def node_mesh(self) -> MeshBuilder | None:
        return None if self.mesh.empty else self.mesh


def _panels(faces, seed):
    """Unir ocasionalmente dos paños contiguos planos, sin saltar esquinas ni desniveles."""
    pending = None
    for face in faces:
        if pending is not None:
            a, b, low, high = pending
            c, d, lo, hi = face
            if (np.linalg.norm(b - c) < .001 and np.linalg.norm(d - a) <= 6.01
                    and min(high) - max(low) >= 1.85
                    and np.ptp([*low, *lo]) < .001 and np.ptp([*high, *hi]) < .001
                    and LineString([a, d]).distance(Point(b)) < .001
                    and _seed(seed, "join", *np.round(b, 2)) % 4 == 0):
                yield a, d, np.array([min(low), min(lo)]), np.array([min(high), min(hi)])
                pending = None
                continue
            yield pending
        pending = face
    if pending is not None:
        yield pending


def vertical_faces(mesh: MeshBuilder):
    """Cuadriláteros verticales de una malla: (p0, p1, bajo, alto), con ``p0`` a la izquierda vista desde afuera
    y ``bajo``/``alto`` las alturas en cada extremo. Se reconocen por el patrón de índices 0,1,2,0,2,3."""
    pos, nrm, _, _, idx = mesh.arrays()
    tri = idx.reshape(-1, 6) if len(idx) % 6 == 0 else None
    if tri is None:
        return
    base = tri[:, 0]
    ok = (tri[:, 1] == base + 1) & (tri[:, 2] == base + 2) & (tri[:, 3] == base) & (tri[:, 4] == base + 2) & (tri[:, 5] == base + 3)
    ok &= base + 3 < len(pos)
    for b in base[ok]:
        quad = pos[b : b + 4].astype(np.float64)
        n = nrm[b : b + 4].astype(np.float64).mean(axis=0)
        if abs(n[2]) > 0.2 or np.hypot(n[0], n[1]) < 0.5:
            continue
        n2 = n[:2] / np.hypot(n[0], n[1])
        along = np.array([-n2[1], n2[0]])  # de izquierda a derecha para quien mira el muro desde afuera
        s = quad[:, :2] @ along
        order = np.argsort(s)
        left, right = order[:2], order[2:]
        if s[right].min() - s[left].max() < 0.5:
            continue
        lz, rz = quad[left, 2], quad[right, 2]
        if np.ptp(lz) < 0.3 or np.ptp(rz) < 0.3:
            continue
        # El bisel de un cierre desplaza sus esquinas. Usar los vértices
        # reales, sin proyectarlos sobre la normal aproximada de la polilínea.
        if any(np.linalg.norm(quad[i, :2] - quad[j, :2]) > .005 for i, j in (left, right)):
            continue
        p0, p1 = quad[left, :2].mean(axis=0), quad[right, :2].mean(axis=0)
        yield p0, p1, np.array([lz.min(), rz.min()]), np.array([lz.max(), rz.max()])
