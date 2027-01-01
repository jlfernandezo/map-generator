"""Detalle urbano: letreros de locales con su nombre, toldos, autos estacionados y tendido eléctrico.

Todo sale de reglas generales sobre los datos de OpenStreetMap: el nombre del letrero es el del local,
los autos van donde el mapa dice que se estaciona y los cables donde hay líneas dibujadas.
"""

from __future__ import annotations

import io
import math
import unicodedata
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient

from .gltf import MeshBuilder

# ------------------------------------------------------------------ letreros

SIGN_CELL = (256, 48)  # píxeles de cada letrero en el atlas
SIGN_COLS = 4
SIGN_SIZE = (3.2, 0.6)  # metros: misma proporción que el casillero
SIGN_DEPTH = 0.1
SIGN_BASE = 2.9  # alto del borde inferior sobre el piso
SIGN_MIN, SIGN_MAX = 1.8, 5.0  # ancho de un letrero de local según su frente
MAX_TEXT = 24

# Fondo y letra: colores de letrero corrientes en cualquier parte.
SIGN_PALETTE = [
    ((28, 60, 46), (240, 232, 205)),
    ((24, 38, 74), (245, 245, 245)),
    ((112, 26, 30), (250, 240, 215)),
    ((38, 38, 40), (245, 205, 80)),
    ((238, 232, 214), (40, 40, 44)),
    ((214, 164, 40), (30, 30, 30)),
    ((246, 246, 244), (170, 30, 34)),
    ((30, 96, 120), (250, 250, 250)),
    ((84, 52, 30), (244, 226, 190)),
    ((200, 60, 40), (255, 255, 255)),
]
AWNING_COLOURS = [(0.55, 0.12, 0.12), (0.12, 0.3, 0.2), (0.14, 0.2, 0.42), (0.75, 0.55, 0.15), (0.2, 0.2, 0.22), (0.72, 0.68, 0.6), (0.6, 0.3, 0.12)]
# Rubros que casi siempre tienen toldo; el resto, a veces.
AWNING_TRADES = {"cafe", "restaurant", "bar", "pub", "fast_food", "ice_cream", "bakery", "greengrocer", "florist", "butcher", "pastry", "deli", "confectionery", "cheese", "seafood"}
FONT_FILES = ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "NotoSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttc", "LiberationSans-Bold.ttf")


@lru_cache(maxsize=None)
def _font(size: int):
    """Una letra del sistema si hay (dibuja tildes y cirílico); si no, la que trae Pillow (solo ASCII)."""
    for name in FONT_FILES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except (TypeError, OSError):
        return ImageFont.load_default()


@lru_cache(maxsize=None)
def _missing_glyph() -> tuple:
    mask = _font(24).getmask("￿")
    return mask.size, bytes(mask)


@lru_cache(maxsize=4096)
def _drawable(ch: str) -> bool:
    if ch == " ":
        return True
    code = ord(ch)
    # Escrituras que necesitan unir o reordenar letras (árabe, hebreo, índicas, tailandés…) no se dibujan bien sin
    # un motor de composición: mejor sin letrero que con uno mal escrito.
    if 0x0590 <= code < 0x1100 or 0x1780 <= code < 0x1E00 or 0xFB1D <= code < 0xFE00:
        return False
    if unicodedata.category(ch)[0] in "CM":
        return False
    mask = _font(24).getmask(ch)
    return (mask.size, bytes(mask)) != _missing_glyph()


def _fold(text: str) -> str:
    """Sin tildes ni diacríticos, para una letra que no los trae: «Café» -> «Cafe»."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def sign_text(tags: dict) -> str | None:
    """El texto del letrero de un local, o None si su nombre no se puede escribir con la letra disponible."""
    for key in ("name", "brand", "int_name", "name:en", "operator"):
        raw = " ".join(str(tags.get(key) or "").split())
        if not raw:
            continue
        for text in (raw, _fold(raw)):
            if len(text) > MAX_TEXT:
                cut = text[: MAX_TEXT + 1].rsplit(" ", 1)[0]
                text = cut if len(cut) >= 6 else text[:MAX_TEXT]
            text = text.strip(" -,;:/")
            if len(text) >= 2 and all(_drawable(ch) for ch in text):
                return text
    return None


ICON = "\x00"  # un texto que empieza así es un pictograma, no un nombre
# Rubro de OSM (``shop`` o ``amenity``) -> pictograma del letrero de un local sin nombre: dibujos que se entienden en
# cualquier idioma.
SIGN_ICONS = {
    "pharmacy": "cross", "chemist": "cross", "cafe": "cup", "coffee": "cup", "restaurant": "cutlery", "fast_food": "cutlery",
    "food_court": "cutlery", "bar": "glass", "pub": "glass", "biergarten": "glass", "wine": "glass", "alcohol": "glass",
    "hairdresser": "scissors", "beauty": "scissors", "supermarket": "cart", "convenience": "cart", "general": "cart",
    "greengrocer": "cart", "bakery": "bread", "pastry": "bread", "clothes": "hanger", "boutique": "hanger", "shoes": "hanger",
    "bank": "coins", "atm": "coins", "bureau_de_change": "coins", "fuel": "pump", "car_repair": "wrench", "hardware": "wrench",
    "doityourself": "wrench", "books": "book", "stationery": "book", "library": "book", "dentist": "tooth",
}  # fmt: skip


def sign_icon(tags: dict) -> str | None:
    """Pictograma del letrero de un local sin nombre escribible, según su rubro; None si el rubro no tiene uno."""
    for key in ("shop", "amenity", "healthcare", "craft"):
        icon = SIGN_ICONS.get(str(tags.get(key, "")).lower())
        if icon:
            return ICON + icon
    return None


def _draw_icon(draw: ImageDraw.ImageDraw, name: str, cx: float, cy: float, r: float, ink, back) -> None:
    """Pictograma simple, centrado en (cx, cy), de radio ``r`` píxeles."""
    w = max(2, int(r * 0.22))
    if name == "cross":
        draw.rectangle([cx - r * 0.3, cy - r, cx + r * 0.3, cy + r], fill=(40, 160, 70))
        draw.rectangle([cx - r, cy - r * 0.3, cx + r, cy + r * 0.3], fill=(40, 160, 70))
    elif name == "cup":
        draw.rounded_rectangle([cx - r * 0.8, cy - r * 0.5, cx + r * 0.4, cy + r * 0.8], radius=r * 0.25, fill=ink)
        draw.arc([cx + r * 0.1, cy - r * 0.3, cx + r * 0.9, cy + r * 0.5], -90, 90, fill=ink, width=w)
        for k in (-0.4, 0.0):
            draw.line([cx + r * k, cy - r * 0.65, cx + r * (k + 0.15), cy - r], fill=ink, width=max(1, w // 2))
    elif name == "cutlery":
        draw.line([cx - r * 0.45, cy - r, cx - r * 0.45, cy + r], fill=ink, width=w)
        for k in (-0.7, -0.45, -0.2):
            draw.line([cx + r * k, cy - r, cx + r * k, cy - r * 0.35], fill=ink, width=max(1, w // 2))
        draw.line([cx - r * 0.7, cy - r * 0.35, cx - r * 0.2, cy - r * 0.35], fill=ink, width=max(1, w // 2))
        draw.ellipse([cx + r * 0.25, cy - r, cx + r * 0.75, cy - r * 0.1], fill=ink)
        draw.line([cx + r * 0.5, cy - r * 0.2, cx + r * 0.5, cy + r], fill=ink, width=w)
    elif name == "glass":
        draw.polygon([(cx - r * 0.7, cy - r), (cx + r * 0.7, cy - r), (cx, cy)], fill=ink)
        draw.line([cx, cy, cx, cy + r * 0.8], fill=ink, width=w)
        draw.line([cx - r * 0.45, cy + r * 0.85, cx + r * 0.45, cy + r * 0.85], fill=ink, width=w)
    elif name == "scissors":
        for s in (-1.0, 1.0):
            draw.line([cx - r * 0.7 * s, cy - r, cx + r * 0.35 * s, cy + r * 0.35], fill=ink, width=w)
            draw.ellipse([cx + r * (0.35 * s - 0.35), cy + r * 0.3, cx + r * (0.35 * s + 0.35), cy + r], outline=ink, width=max(1, w // 2))
    elif name == "cart":
        draw.line([cx - r, cy - r * 0.8, cx - r * 0.6, cy - r * 0.8, cx - r * 0.3, cy + r * 0.3, cx + r * 0.8, cy + r * 0.3], fill=ink, width=w)
        draw.polygon([(cx - r * 0.55, cy - r * 0.5), (cx + r, cy - r * 0.5), (cx + r * 0.8, cy + r * 0.15), (cx - r * 0.35, cy + r * 0.15)], fill=ink)
        for k in (-0.2, 0.6):
            draw.ellipse([cx + r * (k - 0.15), cy + r * 0.55, cx + r * (k + 0.15), cy + r * 0.85], fill=ink)
    elif name == "bread":
        draw.chord([cx - r, cy - r * 0.6, cx + r, cy + r * 0.9], 180, 360, fill=ink)
        draw.rectangle([cx - r, cy + r * 0.15, cx + r, cy + r * 0.5], fill=ink)
        for k in (-0.45, 0.0, 0.45):
            draw.line([cx + r * (k - 0.15), cy - r * 0.35, cx + r * (k + 0.15), cy + r * 0.05], fill=back, width=max(1, w // 2))
    elif name == "hanger":
        draw.arc([cx - r * 0.2, cy - r, cx + r * 0.2, cy - r * 0.55], 180, 450, fill=ink, width=max(1, w // 2))
        draw.line([cx, cy - r * 0.55, cx - r, cy + r * 0.6, cx + r, cy + r * 0.6, cx, cy - r * 0.55], fill=ink, width=w)
    elif name == "coins":
        for k in range(3):
            y = cy + r * (0.6 - k * 0.5)
            draw.ellipse([cx - r * 0.8, y - r * 0.3, cx + r * 0.8, y + r * 0.3], fill=ink, outline=back, width=max(1, w // 3))
    elif name == "pump":
        draw.rectangle([cx - r * 0.7, cy - r, cx + r * 0.2, cy + r], fill=ink)
        draw.rectangle([cx - r * 0.5, cy - r * 0.75, cx, cy - r * 0.25], fill=back)
        draw.line([cx + r * 0.2, cy - r * 0.4, cx + r * 0.7, cy - r * 0.2, cx + r * 0.7, cy + r * 0.5], fill=ink, width=max(1, w // 2))
    elif name == "wrench":
        draw.line([cx - r * 0.7, cy + r * 0.7, cx + r * 0.4, cy - r * 0.4], fill=ink, width=int(w * 1.4))
        draw.ellipse([cx + r * 0.1, cy - r, cx + r, cy - r * 0.1], fill=ink)
        draw.ellipse([cx + r * 0.45, cy - r * 0.95, cx + r * 0.85, cy - r * 0.55], fill=back)
    elif name == "book":
        draw.polygon([(cx - r, cy - r * 0.7), (cx, cy - r * 0.5), (cx, cy + r * 0.9), (cx - r, cy + r * 0.7)], fill=ink)
        draw.polygon([(cx + r, cy - r * 0.7), (cx + r * 0.08, cy - r * 0.5), (cx + r * 0.08, cy + r * 0.9), (cx + r, cy + r * 0.7)], fill=ink)
    elif name == "tooth":
        draw.ellipse([cx - r * 0.8, cy - r, cx + r * 0.8, cy + r * 0.1], fill=ink)
        draw.polygon([(cx - r * 0.75, cy - r * 0.3), (cx - r * 0.35, cy + r), (cx, cy + r * 0.2), (cx + r * 0.35, cy + r), (cx + r * 0.75, cy - r * 0.3)], fill=ink)


def frontage_width(poly: Polygon, shops: int) -> float:
    """Ancho de letrero para cada uno de ``shops`` locales de un edificio: según el frente que le toca a cada uno."""
    ring = np.asarray(poly.exterior.coords)
    longest = float(np.linalg.norm(np.diff(ring, axis=0), axis=1).max()) if len(ring) > 1 else 0.0
    share = longest / max(1, shops)
    return float(np.clip(0.6 * share, SIGN_MIN, SIGN_MAX))


def sign_rows(count: int) -> int:
    return max(1, -(-count // SIGN_COLS))


def sign_uv(index: int, count: int) -> tuple[float, float, float, float]:
    """(u0, v0, u1, v1) del letrero ``index`` en un atlas de ``count`` letreros; v0 es el borde de arriba."""
    rows = sign_rows(count)
    col, row = index % SIGN_COLS, index // SIGN_COLS
    return col / SIGN_COLS, row / rows, (col + 1) / SIGN_COLS, (row + 1) / rows


def sign_atlas(texts: list[str], seeds: list) -> tuple[bytes, bytes]:
    """Atlas con un letrero por casillero (fondo de color, filete y el nombre centrado), en PNG y en JPEG.

    Cada semilla elige el color de la paleta; una tupla RGB lineal 0..1 da el color del letrero tal cual."""
    cw, ch = SIGN_CELL
    sheet = Image.new("RGB", (cw * SIGN_COLS, ch * sign_rows(len(texts))), (40, 40, 40))
    draw = ImageDraw.Draw(sheet)
    for i, (text, seed) in enumerate(zip(texts, seeds)):
        if isinstance(seed, tuple):  # color visto (RGB lineal): letras blancas o negras, las que se lean mejor
            back = tuple(int(round(255 * max(0.0, min(1.0, c)) ** (1 / 2.2))) for c in seed[:3])
            ink = (245, 245, 245) if back[0] * 0.3 + back[1] * 0.59 + back[2] * 0.11 < 150 else (30, 30, 30)
        else:
            back, ink = SIGN_PALETTE[seed % len(SIGN_PALETTE)]
        x0, y0 = (i % SIGN_COLS) * cw, (i // SIGN_COLS) * ch
        draw.rectangle([x0, y0, x0 + cw - 1, y0 + ch - 1], fill=back)
        draw.rectangle([x0 + 3, y0 + 3, x0 + cw - 4, y0 + ch - 4], outline=ink)
        if text.startswith(ICON):
            # Pictograma, repetido a los lados del centro para llenar el letrero.
            r = ch * 0.32
            for k in (-1, 0, 1):
                _draw_icon(draw, text[len(ICON):], x0 + cw / 2 + k * cw * 0.3, y0 + ch / 2, r, ink, back)
            continue
        size = 30
        while True:
            font = _font(size)
            left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
            if size <= 10 or (right - left <= cw - 20 and bottom - top <= ch - 14):
                break
            size -= 2
        draw.text((x0 + cw / 2 - (left + right) / 2, y0 + ch / 2 - (top + bottom) / 2), text, fill=ink, font=font)
    out, glow = io.BytesIO(), io.BytesIO()
    sheet.save(out, "PNG", optimize=True)
    sheet.save(glow, "JPEG", quality=80)  # de noche el letrero brilla con su mismo dibujo
    return out.getvalue(), glow.getvalue()


def wall_spot(poly: Polygon, point: Point, width: float, free=None, taken: list | None = None, closed=None, reach: float = 0.7,
              anywhere: bool = False):
    """Dónde va un letrero de ``width`` metros en el muro más cercano a ``point``.

    Devuelve (centro, a lo largo, hacia afuera, ancho) o None. ``free(x, y)`` dice si un punto de la vereda está libre
    de otros edificios; ``taken`` junta los tramos ya ocupados para que dos letreros no se monten. ``closed(p0, p1)``
    marca los muros que no dan a la calle (patio, fondo, medianero): ahí no va letrero. ``reach`` son los metros que
    deben quedar libres delante del letrero: uno grande (el de un mall o una institución) necesita vista despejada. Con
    ``anywhere`` se prueba cualquier muro, del más cercano al más lejano (el nombre del edificio va donde se vea).
    """
    ring = np.asarray(orient(poly, 1.0).exterior.coords)
    a, b = ring[:-1], ring[1:]
    seg = b - a
    lengths = np.linalg.norm(seg, axis=1)
    p = np.array([point.x, point.y])
    choices = []
    for i in np.nonzero(lengths >= 1.8)[0]:
        if closed is not None and closed(a[i], b[i]):
            continue
        along = seg[i] / lengths[i]
        t = float(np.clip((p - a[i]) @ along, 0.0, lengths[i]))
        choices.append((float(np.linalg.norm(a[i] + along * t - p)), int(i), t))
    choices.sort()
    for dist, i, t in (choices if anywhere else choices[:3]):
        if not anywhere and dist > choices[0][0] + 3.0:
            break  # un muro bastante más lejos ya no es el frente de este local
        along = seg[i] / lengths[i]
        wide = min(width, float(lengths[i]) - 0.5)
        low, high = wide / 2 + 0.25, float(lengths[i]) - wide / 2 - 0.25
        out = np.array([along[1], -along[0]])
        # Si el lugar está tomado por el local vecino, el letrero se corre al lado, sobre el mismo frente.
        for shift in (0.0, 1.0, -1.0, 2.0, -2.0, 3.0, -3.0):
            at = float(np.clip(t, low, high)) + shift * (wide + 0.4)
            if not low - 1e-6 <= at <= high + 1e-6:
                continue
            if taken is not None and any(j == i and abs(at - other) < (wide + w) / 2 + 0.3 for j, other, w in taken):
                continue
            centre = a[i] + along * at
            if free is not None and not all(free(*(centre + along * k * wide / 2 + out * d)) for k in (-1.0, 0.0, 1.0)
                                            for d in sorted({0.7, reach / 2, reach})):
                continue  # medianero, o pegado al edificio de al lado
            if taken is not None:
                taken.append((i, at, wide))
            return centre, along, out, wide
    return None


def add_sign(mesh: MeshBuilder, centre, along, out, wide: float, z0: float, uv: tuple[float, float, float, float],
             tall: float | None = None) -> None:
    """Letrero: una caja delgada contra el muro, con el nombre en la cara de frente.

    ``tall``: alto en metros; por omisión, la proporción del casillero de texto."""
    u0, v0, u1, v1 = uv
    z1 = z0 + (tall if tall is not None else wide * SIGN_SIZE[1] / SIGN_SIZE[0])
    half = along * wide / 2
    back0, back1 = centre - half + out * 0.01, centre + half + out * 0.01
    front0, front1 = back0 + out * SIGN_DEPTH, back1 + out * SIGN_DEPTH
    n = np.array([out[0], out[1], 0.0], dtype=np.float32)
    t = np.array([along[0], along[1], 0.0], dtype=np.float32)

    def quad(c0, c1, c2, c3, normal, uvs):
        mesh.add([[*c0[0], c0[1]], [*c1[0], c1[1]], [*c2[0], c2[1]], [*c3[0], c3[1]]], normal, [0, 2, 1, 0, 3, 2], uvs)

    # Visto de frente, el muro avanza de izquierda a derecha: el texto parte en front0.
    quad((front1, z0), (front0, z0), (front0, z1), (front1, z1), n, [[u1, v1], [u0, v1], [u0, v0], [u1, v0]])
    # Los cantos toman el color del filete del casillero.
    du, dv = (u1 - u0) * 0.004, (v1 - v0) * 0.02
    edge = [[u0 + du, v0 + dv]] * 4
    quad((front0, z1), (back0, z1), (back1, z1), (front1, z1), np.array([0, 0, 1], dtype=np.float32), edge)
    quad((front1, z0), (back1, z0), (back0, z0), (front0, z0), np.array([0, 0, -1], dtype=np.float32), edge)
    quad((front0, z0), (back0, z0), (back0, z1), (front0, z1), -t, edge)
    quad((back1, z0), (front1, z0), (front1, z1), (back1, z1), t, edge)


def add_awning(mesh: MeshBuilder, centre, along, out, wide: float, z_top: float, colour, striped: bool, reach: float = 1.0, drop: float = 0.45) -> None:
    """Toldo inclinado con faldón al frente; ``striped`` lo hace a franjas con blanco."""
    strips = max(2, round(wide / 0.45)) if striped else 1
    slope = np.array([out[0] * drop, out[1] * drop, reach], dtype=np.float32)
    slope /= np.linalg.norm(slope)
    front = np.array([out[0], out[1], 0.0], dtype=np.float32)
    for k in range(strips):
        s0, s1 = -wide / 2 + wide * k / strips, -wide / 2 + wide * (k + 1) / strips
        tone = colour if k % 2 == 0 else (0.9, 0.88, 0.82)
        w0, w1 = centre + along * s0, centre + along * s1
        e0, e1 = w0 + out * reach, w1 + out * reach
        zl = z_top - drop
        mesh.add([[*w1, z_top], [*w0, z_top], [*e0, zl], [*e1, zl]], slope, [0, 1, 2, 0, 2, 3], None, tone)
        mesh.add([[*e1, zl], [*e0, zl], [*e0, zl - 0.2], [*e1, zl - 0.2]], front, [0, 1, 2, 0, 2, 3], None, tuple(c * 0.9 for c in tone))


# ------------------------------------------------------------------ autos

CAR_COLOURS = [(0.86, 0.86, 0.84), (0.55, 0.57, 0.6), (0.08, 0.08, 0.09), (0.5, 0.07, 0.08), (0.1, 0.18, 0.36), (0.3, 0.31, 0.33)]
GLASS = (0.06, 0.08, 0.1)
TYRE = (0.04, 0.04, 0.045)
# Forma -> (largo, ancho, perfil de la carrocería, perfil de la cabina, ruedas en x). Perfiles en (x, z), antihorario
# mirando desde el lado derecho; el auto mira hacia +x.
CAR_SHAPES = {
    "sedan": (4.4, 1.76, [(-2.2, 0.3), (2.2, 0.3), (2.2, 0.62), (2.05, 0.8), (0.95, 0.9), (-1.6, 0.92), (-2.15, 0.84)],
              [(-1.55, 0.9), (0.9, 0.88), (0.3, 1.42), (-0.95, 1.42)], (-1.35, 1.38)),  # fmt: skip
    "hatch": (3.9, 1.72, [(-1.95, 0.3), (1.95, 0.3), (1.95, 0.64), (1.8, 0.82), (0.85, 0.92), (-1.9, 0.94)],
              [(-1.9, 0.92), (0.8, 0.9), (0.2, 1.46), (-1.6, 1.46)], (-1.25, 1.25)),  # fmt: skip
    "van": (4.8, 1.9, [(-2.4, 0.32), (2.4, 0.32), (2.4, 0.7), (2.2, 1.0), (1.5, 1.05), (-2.4, 1.05)],
            [(-2.4, 1.03), (1.5, 1.03), (1.0, 1.9), (-2.35, 1.9)], (-1.5, 1.55)),  # fmt: skip
}
CAR_KINDS = [(shape, c) for shape in CAR_SHAPES for c in range(len(CAR_COLOURS))]


def _prism(mesh: MeshBuilder, profile, y0: float, y1: float, colour, side_colour=None) -> None:
    """Extruye un perfil convexo (x, z) entre ``y0`` e ``y1`` (y1 > y0), con tapas."""
    pts = np.asarray(profile, dtype=np.float64)
    n = len(pts)
    fan = [v for k in range(1, n - 1) for v in (0, k, k + 1)]
    right = np.column_stack([pts[:, 0], np.full(n, y0), pts[:, 1]])
    left = np.column_stack([pts[:, 0], np.full(n, y1), pts[:, 1]])
    mesh.add(right, np.array([0, -1, 0], dtype=np.float32), fan, None, side_colour or colour)
    mesh.add(left[::-1], np.array([0, 1, 0], dtype=np.float32), fan, None, side_colour or colour)
    for k in range(n):
        a, b = pts[k], pts[(k + 1) % n]
        normal = np.array([b[1] - a[1], 0.0, -(b[0] - a[0])], dtype=np.float32)
        normal /= max(float(np.linalg.norm(normal)), 1e-9)
        mesh.add([[a[0], y1, a[1]], [a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y1, b[1]]], normal, [0, 2, 1, 0, 3, 2], None, colour)


def car(shape: str, colour_index: int) -> dict:
    """Auto estacionado, liviano: carrocería, cabina de vidrio oscuro con techo y cuatro ruedas. Mira hacia +x."""
    length, width, body, cabin, wheels = CAR_SHAPES[shape]
    paint = CAR_COLOURS[colour_index % len(CAR_COLOURS)]
    m = MeshBuilder()
    _prism(m, body, -width / 2, width / 2, paint)
    inset = 0.1
    _prism(m, cabin, -width / 2 + inset, width / 2 - inset, GLASS)
    roof = sorted(cabin, key=lambda p: -p[1])[:2]
    x0, x1, z = min(p[0] for p in roof), max(p[0] for p in roof), roof[0][1]
    _prism(m, [(x0 - 0.05, z - 0.02), (x1 + 0.05, z - 0.02), (x1, z + 0.04), (x0, z + 0.04)], -width / 2 + inset - 0.02, width / 2 - inset + 0.02, paint)
    radius = 0.33
    ring = [(radius * math.cos(a), radius + radius * math.sin(a)) for a in np.arange(8) * math.pi / 4 + math.pi / 8]
    for x in wheels:
        for side in (-1, 1):
            y = side * (width / 2 - 0.1)
            _prism(m, [(x + px, pz) for px, pz in ring], y - 0.11, y + 0.11, TYRE)
    return {"paint": m}


def lot_spots(poly: Polygon, bay: float = 2.6, deep: float = 5.0, aisle: float = 6.0, aisles=None) -> list[tuple[float, float, float]]:
    """Puestos (x, y, giro) dentro de una playa de estacionamiento.

    Si OSM dibuja sus pasillos (``service=parking_aisle``, en ``aisles``), los puestos van a ambos lados de cada
    uno, de frente al pasillo. Si no, filas dobles separadas por un pasillo según el rectángulo que la contiene.
    El giro apunta del fondo del puesto hacia el pasillo."""
    if poly.area < 120.0:
        return []
    own = [line for line in (aisles or []) if line.intersects(poly)]
    if own:
        return aisle_spots(poly, own, bay, deep, aisle)
    box = poly.minimum_rotated_rectangle
    if box.geom_type != "Polygon":
        return []
    c = np.asarray(box.exterior.coords)[:4]
    e0, e1 = c[1] - c[0], c[3] - c[0]
    if np.linalg.norm(e0) < np.linalg.norm(e1):
        e0, e1 = e1, e0
    long_side, short_side = float(np.linalg.norm(e0)), float(np.linalg.norm(e1))
    if short_side < deep + 1.0 or long_side < 2 * bay:
        return []
    u, v = e0 / long_side, e1 / short_side
    inner = poly.buffer(-1.0)
    yaw = math.atan2(v[1], v[0])
    spots = []
    across, row = 0.6 + deep / 2, 0
    while across + deep / 2 <= short_side - 0.4:
        for along in np.arange(0.8 + bay / 2, long_side - 0.6 - bay / 2, bay):
            p = c[0] + u * along + v * across
            if inner.contains(Point(p)):
                spots.append((float(p[0]), float(p[1]), yaw + (math.pi if row % 2 else 0.0)))
        # fila, pasillo, fila, fila (espalda con espalda), pasillo…
        across += deep + (aisle if row % 2 == 0 else 0.3)
        row += 1
    return spots


def aisle_spots(poly: Polygon, aisles: list, bay: float = 2.6, deep: float = 5.0, aisle: float = 6.0) -> list[tuple[float, float, float]]:
    """Puestos a los dos lados de cada pasillo, perpendiculares a él, sin pisar otro pasillo ni salir de la playa."""
    from shapely.ops import unary_union

    inner = poly.buffer(-0.4)
    lanes = unary_union([a.buffer(aisle / 2 - 0.2, cap_style="flat") for a in aisles])
    spots: list[tuple[float, float, float]] = []
    taken = set()
    for line in aisles:
        line = line.intersection(poly.buffer(1.0))
        for part in getattr(line, "geoms", [line]):
            if part.geom_type != "LineString" or part.length < bay + 2.0:
                continue
            for at in np.arange(1.0 + bay / 2, part.length - 1.0 - bay / 2 + 1e-6, bay):
                a, b = part.interpolate(max(0.0, at - 0.5)), part.interpolate(min(part.length, at + 0.5))
                d = np.array([b.x - a.x, b.y - a.y])
                if np.linalg.norm(d) < 1e-6:
                    continue
                d /= np.linalg.norm(d)
                normal = np.array([-d[1], d[0]])
                p = part.interpolate(at)
                for side in (-1.0, 1.0):
                    c = np.array([p.x, p.y]) + normal * side * (aisle / 2 + deep / 2)
                    corners = [c + d * s1 * (bay / 2 - 0.1) + normal * s2 * (deep / 2 - 0.1) for s1 in (-1, 1) for s2 in (-1, 1)]
                    if not all(inner.contains(Point(*q)) for q in corners) or any(lanes.contains(Point(*q)) for q in corners):
                        continue
                    key = (int(c[0] // (bay * 0.8)), int(c[1] // (bay * 0.8)))
                    if key in taken:
                        continue
                    taken.add(key)
                    v = -normal * side  # del fondo hacia el pasillo
                    spots.append((float(c[0]), float(c[1]), math.atan2(v[1], v[0])))
    return spots


def parking_aisles(features: list) -> list:
    """Los pasillos de estacionamiento de OSM (``service=parking_aisle``), como líneas."""
    return [f.geom for f in features if f.kind == "road" and f.tags.get("service") == "parking_aisle" and f.geom.geom_type == "LineString"]


# ------------------------------------------------------------------ tendido eléctrico

WOOD = (0.3, 0.22, 0.15)
STEEL = (0.5, 0.52, 0.54)
CABLE = (0.05, 0.05, 0.055)
# Apoyo -> (alto, medio ancho de la cruceta, radio del cable)
SUPPORTS = {"pole": (9.0, 0.7, 0.018), "tall_pole": (14.0, 1.2, 0.025), "tower": (26.0, 4.5, 0.035)}
WIRES = 3
SAG = 0.025  # flecha como fracción del vano
MAX_SPAN = {"minor_line": 150.0, "line": 600.0}
LONE_SPAN = (15.0, 70.0)  # entre postes sueltos, solo vanos de largo corriente


def _box(mesh: MeshBuilder, centre, along, half_u: float, half_v: float, z0: float, z1: float, colour) -> None:
    from .layers import add_oriented_box

    add_oriented_box(mesh, centre, along, half_u, half_v, z0, z1, colour, bottom=True)


def add_power_support(mesh: MeshBuilder, x: float, y: float, z: float, across, style: str) -> None:
    """Poste con cruceta (de madera el corriente, de acero el alto) o torre de cuatro patas."""
    from .props import tube

    height, arm, _ = SUPPORTS[style]
    across = np.asarray(across, dtype=np.float64)
    if style != "tower":
        colour = WOOD if style == "pole" else STEEL
        tube(mesh, [[x, y, z - 0.3], [x, y, z + height + 0.4]], [0.14, 0.1] if style == "pole" else [0.2, 0.13], 6, colour, cap=True)
        _box(mesh, (x, y), across, arm + 0.1, 0.05, z + height - 0.12, z + height, colour)
        return
    along = np.array([-across[1], across[0]])
    spread, top = 2.6, 0.5
    for sx in (-1, 1):
        for sy in (-1, 1):
            foot = np.array([x, y]) + across * sx * spread + along * sy * spread
            head = np.array([x, y]) + across * sx * top + along * sy * top
            tube(mesh, [[*foot, z - 0.3], [*head, z + height * 0.8], [*head, z + height + 1.5]], 0.09, 4, STEEL)
    for level in (0.3, 0.55, 0.8):
        half = spread + (top - spread) * level / 0.8 + 0.05
        _box(mesh, (x, y), across, half, half, z + height * level - 0.05, z + height * level + 0.05, STEEL)
    _box(mesh, (x, y), across, arm + 0.3, 0.12, z + height - 0.15, z + height + 0.05, STEEL)


def add_span(mesh: MeshBuilder, a, b, across_a, across_b, style_a: str, style_b: str, steps: int = 8, inside=None) -> None:
    """Los cables de un vano entre dos apoyos (x, y, z del suelo), colgando en catenaria.

    ``inside(x, y)`` corta el cable donde sale del mapa."""
    from .props import tube

    (ha, arm_a, radius), (hb, arm_b, _) = SUPPORTS[style_a], SUPPORTS[style_b]
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    span = float(np.linalg.norm(b[:2] - a[:2]))
    t = np.linspace(0.0, 1.0, steps + 1)
    for k in np.linspace(-1.0, 1.0, WIRES):
        start = np.array([a[0] + across_a[0] * arm_a * k, a[1] + across_a[1] * arm_a * k, a[2] + ha + 0.06])
        end = np.array([b[0] + across_b[0] * arm_b * k, b[1] + across_b[1] * arm_b * k, b[2] + hb + 0.06])
        path = start + (end - start) * t[:, None]
        path[:, 2] -= 4.0 * SAG * span * t * (1.0 - t)  # parábola: indistinguible de la catenaria con tan poca flecha
        if inside is not None:
            keep = np.array([bool(inside(x, y)) for x, y, _ in path])
            if not keep.all():
                # Un extremo queda fuera: se conserva el tramo que parte del apoyo que sí está.
                path = path[: int(np.argmin(keep))] if keep[0] else path[len(keep) - int(np.argmin(keep[::-1])) :]
        if len(path) >= 2:
            tube(mesh, path, radius, 3, CABLE)


def power_layout(lines: list[tuple[str, LineString]], poles: list[tuple[Point, str]], area, own, blocked=None, *,
                 observed_only=False) -> tuple[list, list]:
    """Apoyos y vanos de las líneas eléctricas.

    ``poles`` son los nodos de OSM: (punto, "pole" | "tower"). Devuelve (apoyos, vanos): cada apoyo es
    (x, y, (ax, ay) de la cruceta, estilo) y cada vano (a, b, cruceta_a, cruceta_b, estilo_a, estilo_b).

    Un vértice de una línea es un apoyo solo si ahí hay un poste o una torre dibujados: dentro de una subestación las
    líneas tienen vértices cada pocos metros que no son torres. Si la línea no tiene ninguno dibujado, valen sus
    vértices con vanos de largo creíble. Un vano es de la parte del mapa donde cae su punto medio y un apoyo de la que
    lo contiene, para que los tramos de un corredor no los repitan. ``blocked(línea)`` dice si un vano entre postes
    sueltos chocaría con algo.
    """
    supports: dict[tuple[int, int], tuple] = {}
    spans = []

    def key(p) -> tuple[int, int]:
        return round(float(p[0]) * 2), round(float(p[1]) * 2)

    def owns(p):
        # Un punto sobre la costura no está en el interior de ninguna pieza. Resolver
        # empates siempre hacia el mismo lado, sin mover el poste ni el cable.
        return own.contains(Point(p.x + 1e-5, p.y + 3e-6))

    tagged = {key((p[0].x, p[0].y)): p[1] for p in poles}
    node_tags = {key((p[0].x, p[0].y)): (p[2] if len(p) > 2 else {}) for p in poles}
    for kind, line, *rest in lines:
        line_tags = rest[0] if rest else {}
        pts = np.asarray(line.coords)[:, :2]
        if len(pts) < 2:
            continue
        marked = [key(p) in tagged for p in pts]
        if not observed_only and not any(marked):
            gap = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            near = np.minimum(np.r_[np.inf, gap], np.r_[gap, np.inf])
            marked = list(near >= 15.0)
        chosen = [i for i, m in enumerate(marked) if m]
        if len(chosen) < 2:
            continue
        stops = pts[chosen]
        styles = []
        for p in stops:
            node = tagged.get(key(p))
            styles.append("tower" if node == "tower" or (node is None and kind == "line") else "tall_pole" if kind == "line" else "pole")
        seg = np.diff(stops, axis=0)
        seg_len = np.linalg.norm(seg, axis=1)
        # La cruceta de cada apoyo va perpendicular al rumbo medio de los dos vanos que sostiene.
        unit = seg / np.maximum(seg_len, 1e-6)[:, None]
        heading = np.zeros_like(stops)
        heading[:-1] += unit
        heading[1:] += unit
        heading /= np.maximum(np.linalg.norm(heading, axis=1), 1e-6)[:, None]
        across = np.column_stack([-heading[:, 1], heading[:, 0]])
        # Cuánto gira la línea en cada apoyo (grados): en los ángulos y en los extremos va una torre de anclaje.
        turns = np.zeros(len(stops))
        if len(unit) >= 2:
            turns[1:-1] = np.degrees(np.arccos(np.clip(np.sum(unit[:-1] * unit[1:], axis=1), -1.0, 1.0)))
        # Hacia dónde tiran los cables del apoyo (suma de las direcciones a sus vecinos): el tirante va al revés.
        pulls = np.zeros_like(stops)
        pulls[:-1] += unit
        pulls[1:] -= unit
        infos = [{"kind": kind, "line": line_tags, "node": node_tags.get(key(p), {}), "turn": float(turns[i]),
                  "end": i in (0, len(stops) - 1) and tagged.get(key(p)) is not None,
                  "pull": (float(pulls[i, 0]), float(pulls[i, 1]))} for i, p in enumerate(stops)]  # fmt: skip
        for i, p in enumerate(stops):
            if area.contains(Point(p)) and key(p) not in supports:
                supports[key(p)] = (float(p[0]), float(p[1]), (float(across[i, 0]), float(across[i, 1])), styles[i], infos[i])
        for i in range(len(stops) - 1):
            if not 8.0 <= seg_len[i] <= MAX_SPAN[kind]:
                continue  # dato dudoso: un vano así no existe
            # Basta un apoyo dentro del mapa: el cable sigue hasta el borde, hacia el apoyo que quedó fuera.
            ends = [area.contains(Point(stops[i])), area.contains(Point(stops[i + 1]))]
            anchor = Point((stops[i] + stops[i + 1]) / 2) if all(ends) else Point(stops[i] if ends[0] else stops[i + 1])
            if any(ends) and owns(anchor):
                spans.append((stops[i], stops[i + 1], across[i], across[i + 1], styles[i], styles[i + 1], infos[i], infos[i + 1]))

    # En una unión de ways hay una sola cruceta física. Reutilizar su orientación y ficha
    # también en el segundo way y evitar vanos superpuestos en trazados duplicados.
    unique = {}
    for a, b, ua, ub, sa, sb, ia, ib in spans:
        ka, kb = key(a), key(b)
        if ka in supports:
            x, y, ua, sa, ia = supports[ka]
            a = np.array([x, y])
        if kb in supports:
            x, y, ub, sb, ib = supports[kb]
            b = np.array([x, y])
        unique.setdefault(tuple(sorted((ka, kb))), (a, b, np.asarray(ua), np.asarray(ub), sa, sb, ia, ib))
    spans = list(unique.values())

    # Postes dibujados sin su línea: se unen con sus vecinos como en una calle cualquiera, de poste en poste.
    lone: list[np.ndarray] = []
    # Una celda por alcance máximo. Solo se comparan los nueve cuadros vecinos.
    buckets = {}

    def cell(x, y):
        return math.floor(x / LONE_SPAN[1]), math.floor(y / LONE_SPAN[1])

    for x, y, *_ in supports.values():
        buckets.setdefault(cell(x, y), []).append((x, y, None))
    pairs = []
    for p, kind, *_ in poles:
        if kind != "pole" or not area.contains(p):
            continue
        x, y = p.x, p.y
        cx, cy = cell(x, y)
        nearby = [(math.hypot(x - u, y - v), i) for a in range(cx - 1, cx + 2) for b in range(cy - 1, cy + 2)
                  for u, v, i in buckets.get((a, b), ())]
        if any(d <= 4.0 for d, _ in nearby):
            continue
        j = len(lone)
        if not observed_only:
            pairs.extend((d, i, j) for d, i in nearby if i is not None and LONE_SPAN[0] <= d <= LONE_SPAN[1])
        buckets.setdefault((cx, cy), []).append((x, y, j))
        lone.append(np.array([x, y]))
    links: dict[int, list[int]] = {i: [] for i in range(len(lone))}
    for _, i, j in sorted(pairs):
        if len(links[i]) >= 2 or len(links[j]) >= 2:
            continue
        # No volver sobre una fila ya unida (tres postes no forman un triángulo).
        if any((lone[k] - lone[a]) @ (lone[b] - lone[a]) > 0 for a, b in ((i, j), (j, i)) for k in links[a]):
            continue
        if blocked is not None and blocked(LineString([lone[i], lone[j]])):
            continue  # un cable no atraviesa un edificio
        links[i].append(j)
        links[j].append(i)
    for i, q in enumerate(lone):
        yaw = node_tags.get(key(q), {}).get("_street_yaw", 0.0)
        across = (math.cos(yaw), math.sin(yaw))
        if links[i]:
            heading = sum((lone[j] - q) / np.linalg.norm(lone[j] - q) * (1 if n == 0 else -1) for n, j in enumerate(links[i]))
            norm = float(np.linalg.norm(heading))
            heading = heading / norm if norm > 1e-6 else (lone[links[i][0]] - q) / np.linalg.norm(lone[links[i][0]] - q)
            across = (float(-heading[1]), float(heading[0]))
        pull = sum(((lone[j] - q) / np.linalg.norm(lone[j] - q) for j in links[i]), np.zeros(2))
        turn = 0.0
        if len(links[i]) == 2:
            u0, u1 = (q - lone[links[i][0]]), (lone[links[i][1]] - q)
            turn = math.degrees(math.acos(float(np.clip(u0 @ u1 / (np.linalg.norm(u0) * np.linalg.norm(u1)), -1, 1))))
        supports[key(q)] = (float(q[0]), float(q[1]), across, "pole", {"kind": "minor_line", "line": {"inferred": True}, "node": node_tags.get(key(q), {}),
                                                                       "turn": turn, "end": len(links[i]) == 1,
                                                                       "pull": (float(pull[0]), float(pull[1]))})  # fmt: skip
    for i, q in enumerate(lone):
        for j in links[i]:
            if i < j and owns(Point((q + lone[j]) / 2)):
                a_across, b_across = np.array(supports[key(q)][2]), np.array(supports[key(lone[j])][2])
                if a_across @ b_across < 0:  # que los cables no se crucen entre un poste y el siguiente
                    b_across = -b_across
                spans.append((q, lone[j], a_across, b_across, "pole", "pole", supports[key(q)][4], supports[key(lone[j])][4]))
    return [s for s in supports.values() if owns(Point(s[0], s[1]))], spans


# ------------------------------------------------------------------ mobiliario menor

POST_BOX_COLOURS = {  # color de los buzones por país; el resto, rojo
    "US": (0.12, 0.2, 0.5), "DE": (0.95, 0.75, 0.05), "AT": (0.95, 0.75, 0.05), "CH": (0.95, 0.75, 0.05), "FR": (0.95, 0.78, 0.1),
    "ES": (0.95, 0.78, 0.1), "NL": (0.95, 0.45, 0.05), "IE": (0.1, 0.4, 0.2), "BR": (0.95, 0.78, 0.1), "SE": (0.95, 0.75, 0.05),
}  # fmt: skip


def waste_bin() -> dict:
    """Basurero de calle: un cilindro en un poste, con tapa."""
    from .props import STEEL, tube

    m = MeshBuilder()
    tube(m, [[0, 0, -0.2], [0, 0, 0.95]], 0.035, 6, STEEL)
    tube(m, [[0.0, -0.22, 0.38], [0.0, -0.22, 0.92]], [0.2, 0.22], 10, (0.16, 0.24, 0.18), cap=True)
    tube(m, [[0.0, -0.22, 0.92], [0.0, -0.22, 0.97]], [0.23, 0.17], 10, (0.12, 0.13, 0.13), cap=True)
    return {"props": m}


def bicycle(m: MeshBuilder, x: float, tone) -> None:
    """Bicicleta de perfil a lo largo de +y, con la rueda de adelante en +y, centrada en ``x``."""
    from .props import tube

    r = 0.34
    ring = [[x, math.sin(a) * r, r + math.cos(a) * r] for a in np.linspace(0, 2 * np.pi, 11)]
    for oy in (-0.52, 0.52):
        tube(m, [[p[0], p[1] + oy, p[2]] for p in ring], 0.02, 4, (0.08, 0.08, 0.08))
    rear, front, seat, bar, crank = [x, -0.52, r], [x, 0.52, r], [x, -0.2, 0.86], [x, 0.4, 0.98], [x, -0.05, 0.3]
    for a, b in ((rear, seat), (seat, crank), (crank, rear), (seat, [x, 0.32, 0.85]), ([x, 0.32, 0.85], crank), ([x, 0.32, 0.85], front), ([x, 0.32, 0.85], bar)):
        tube(m, [a, b], 0.018, 4, tone)
    tube(m, [[x - 0.25, 0.4, 0.98], [x + 0.25, 0.4, 0.98]], 0.015, 4, (0.1, 0.1, 0.1))
    tube(m, [[x, -0.28, 0.88], [x, -0.12, 0.88]], 0.035, 4, (0.08, 0.08, 0.08))


BIKE_TONES = [(0.08, 0.08, 0.09), (0.55, 0.06, 0.05), (0.1, 0.2, 0.45), (0.7, 0.7, 0.72), (0.12, 0.3, 0.16)]


def bike_rack(bikes: int, seed: int, enhanced: bool = False) -> dict:
    """Bicicletero de arcos con ``bikes`` bicicletas, una por arco; los arcos van a lo largo de +x."""
    from .props import STEEL, tube
    from . import fleet_art

    m = MeshBuilder()
    rng = np.random.default_rng(seed)
    slots = max(2, bikes)
    for k in range(slots):
        x = (k - (slots - 1) / 2) * 0.75
        arc = [[x, -0.3, -0.1], [x, -0.3, 0.6], [x, -0.18, 0.78], [x, 0.18, 0.78], [x, 0.3, 0.6], [x, 0.3, -0.1]]
        if enhanced:
            fleet_art.tube(m, arc, 0.025, 5, STEEL)
        else:
            tube(m, arc, 0.025, 5, STEEL)
        if k < bikes:
            tone = BIKE_TONES[int(rng.integers(len(BIKE_TONES)))]
            if enhanced:
                fleet_art.cycle(m, x + 0.06, tone, k % 2 == 0)
            else:
                bicycle(m, x + 0.12, tone)
    return {"props": m}


RACK_SLOT = 0.75
RACK_DEPTH = 0.9  # media bicicleta a cada lado de los arcos
TRUNK_CLEARANCE = 0.45
MAX_GROUND_STEP = 0.15  # cuánto puede apartarse el suelo del plano bajo un objeto largo (bicicletero)


def rack_half_length(bikes: int) -> float:
    """Medio largo de un bicicletero de ``bikes`` bicicletas, a lo largo de su eje x."""
    return (max(2, bikes) - 1) / 2 * RACK_SLOT + 0.3


def footprint(x: float, y: float, yaw: float, half: float, depth: float) -> np.ndarray:
    """Las cuatro esquinas del rectángulo que ocupa un objeto de largo ``2·half`` en x y ``2·depth`` en y."""
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[x + c * u - s * v, y + s * u + c * v] for u, v in ((-half, -depth), (half, -depth), (half, depth), (-half, depth))])


def hits_trunk(x: float, y: float, yaw: float, half: float, depth: float, trunks: np.ndarray) -> bool:
    """Si algún tronco queda dentro del rectángulo del objeto (con holgura para el grosor del tronco)."""
    if not len(trunks):
        return False
    d = np.asarray(trunks, float) - (x, y)
    c, s = math.cos(yaw), math.sin(yaw)
    u, v = d[:, 0] * c + d[:, 1] * s, -d[:, 0] * s + d[:, 1] * c
    return bool(np.any((np.abs(u) < half + TRUNK_CLEARANCE) & (np.abs(v) < depth + TRUNK_CLEARANCE)))


def fit_along(x: float, y: float, yaw: float, half: float, clear) -> tuple[float, float] | None:
    """Corre el objeto a lo largo de su eje (de la vereda) hasta que ``clear(x, y)`` lo acepte; None si no cabe cerca."""
    c, s = math.cos(yaw), math.sin(yaw)
    for shift in (0.0, 0.75, -0.75, 1.5, -1.5, 2.25, -2.25, 3.0, -3.0):
        px, py = x + c * shift, y + s * shift
        if clear(px, py):
            return px, py
    return None


def post_box(colour) -> dict:
    """Buzón de columna con boca y tapa redonda."""
    from .props import box_mesh, tube

    m = MeshBuilder()
    tube(m, [[0, 0, 0.0], [0, 0, 1.25]], 0.24, 12, colour, cap=True)
    tube(m, [[0, 0, 1.25], [0, 0, 1.33]], [0.26, 0.2], 12, tuple(c * 0.8 for c in colour), cap=True)
    box_mesh(m, [-0.12, -0.25, 1.0], [0.12, -0.22, 1.05], (0.05, 0.05, 0.05))
    return {"props": m}


def drinking_fountain() -> dict:
    """Bebedero: columna con un pequeño lavabo arriba."""
    from .props import tube

    m = MeshBuilder()
    stone = (0.55, 0.55, 0.53)
    tube(m, [[0, 0, -0.1], [0, 0, 0.85]], [0.13, 0.11], 8, stone)
    tube(m, [[0, 0, 0.85], [0, 0, 0.97]], [0.22, 0.24], 10, stone, cap=True)
    tube(m, [[0, 0.05, 0.97], [0, 0.05, 1.07], [0, -0.06, 1.07]], 0.015, 4, (0.6, 0.62, 0.64))
    return {"props": m}


def place_street_items(items: list, benches: list, shelters: list, generated_bins: bool, near_road, free, max_items: int) -> list[tuple]:
    """Dónde va cada cosa: [(tipo, x, y, rumbo, etiquetas)].

    Lo de OSM va donde está, mirando a la calle más cercana (``near_road(x, y)`` da el rumbo, o None). Con
    ``generated_bins``, junto a cada paradero y a una de cada dos bancas va un basurero si OSM no trae uno a
    menos de 15 m. ``free(x, y)`` dice si el lugar no está dentro de un edificio."""
    out = []
    for kind, point, tags in items:
        x, y = point.x, point.y
        if not free(x, y):
            continue
        yaw = near_road(x, y)
        out.append((kind, x, y, 0.0 if yaw is None else yaw, tags))
    if generated_bins:
        bins = [(x, y) for kind, x, y, _, _ in out if kind == "waste_basket"]
        spots = [(x, y, yaw, 2.6) for x, y, yaw in shelters] + [(x, y, yaw, 1.3) for k, (x, y, yaw) in enumerate(benches) if k % 2 == 0]
        for x, y, yaw, reach in spots:
            # Al lado, a lo largo del frente: el modelo de banca y de paradero tiene su largo en x.
            bx, by = x + math.cos(yaw) * reach, y + math.sin(yaw) * reach
            if any(math.hypot(bx - px, by - py) < 15.0 for px, py in bins) or not free(bx, by):
                continue
            bins.append((bx, by))
            out.append(("waste_basket", bx, by, yaw, {"generated": "yes"}))
    return out[:max_items]
