"""Señales de tránsito: PARE, CEDA EL PASO, velocidad máxima, no entrar, no estacionar, cruce peatonal, rotonda,
sentido único y paradero de bus.

El PARE es octogonal salvo donde el país lo hace de otra forma (``stop_shape`` en ``country_styles``): en Japón es
un triángulo rojo con la punta hacia abajo.

Cada señal es un poste con una placa plana. Todas las placas comparten una sola textura (un atlas con
un casillero por dibujo distinto), así que el conjunto entero es una malla y un material; los postes son copias
de una sola malla (``pole_mesh``/``pole_instances``).
"""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .gltf import MeshBuilder
from .rules import country_style

TILE = 128  # píxeles por casillero del atlas
RED, WHITE, BLACK, BACK = (200, 30, 35, 255), (250, 250, 250, 255), (20, 20, 20, 255), (120, 124, 128, 255)
# Forma -> (ancho, alto) de la placa en metros.
SIZES = {"stop": (0.75, 0.75), "stop_triangle": (0.9, 0.8), "give_way": (0.9, 0.8), "speed_vienna": (0.6, 0.6), "speed_mutcd": (0.6, 0.75),
         "no_entry_vienna": (0.6, 0.6), "no_entry_mutcd": (0.75, 0.75), "no_parking_vienna": (0.6, 0.6), "no_stopping_vienna": (0.6, 0.6),
         "no_parking_mutcd": (0.45, 0.6), "no_stopping_mutcd": (0.45, 0.6), "crossing_vienna": (0.6, 0.6), "crossing_mutcd": (0.75, 0.75),
         "roundabout_vienna": (0.6, 0.6), "roundabout_mutcd": (0.75, 0.75), "max_height_vienna": (0.6, 0.6),
         "max_height_mutcd": (0.75, 0.75), "one_way_vienna": (0.9, 0.3), "one_way_mutcd": (0.9, 0.3),
         "bus_stop_vienna": (0.5, 0.5), "bus_stop_mutcd": (0.45, 0.6)}  # fmt: skip
BLUE, YELLOW = (25, 85, 165, 255), (250, 205, 30, 255)
# Tipo de señal -> forma en cada estilo (las de PARE, CEDA y velocidad se eligen aparte).
SHAPES = {
    "no_entry": {"vienna": "no_entry_vienna", "mutcd": "no_entry_mutcd"},
    "no_parking": {"vienna": "no_parking_vienna", "mutcd": "no_parking_mutcd"},
    "no_stopping": {"vienna": "no_stopping_vienna", "mutcd": "no_stopping_mutcd"},
    "crossing": {"vienna": "crossing_vienna", "mutcd": "crossing_mutcd"},
    "roundabout": {"vienna": "roundabout_vienna", "mutcd": "roundabout_mutcd"},
    "max_height": {"vienna": "max_height_vienna", "mutcd": "max_height_mutcd"},
    "one_way": {"vienna": "one_way_vienna", "mutcd": "one_way_mutcd"},
    "bus_stop": {"vienna": "bus_stop_vienna", "mutcd": "bus_stop_mutcd"},
}
GREEN = (20, 100, 55, 255)
POLE = (0.45, 0.46, 0.48)


def _font(size: int):
    try:
        return ImageFont.load_default(size)
    except (TypeError, OSError):  # Pillow antiguo o sin FreeType: letra fija
        return ImageFont.load_default()


def _centred(draw: ImageDraw.ImageDraw, box, word: str, fill, size: int) -> None:
    """Escribe ``word`` centrado en ``box``, achicando la letra hasta que quepa."""
    x0, y0, x1, y1 = box
    while size > 8:
        font = _font(size)
        left, top, right, bottom = draw.textbbox((0, 0), word, font=font)
        if right - left <= x1 - x0 and bottom - top <= y1 - y0:
            break
        size -= 2
    draw.text(((x0 + x1) / 2 - (left + right) / 2, (y0 + y1) / 2 - (top + bottom) / 2), word, fill=fill, font=font)


def _octagon(c: float, r: float) -> list[tuple[float, float]]:
    return [(c + r * math.cos(math.radians(22.5 + 45 * k)), c + r * math.sin(math.radians(22.5 + 45 * k))) for k in range(8)]


def _walker(draw: ImageDraw.ImageDraw, cx: float, top: float, tall: float) -> None:
    """Silueta simple de una persona caminando, de ``tall`` píxeles de alto con la cabeza en ``top``."""
    k = tall / 10
    draw.ellipse((cx - k, top, cx + k, top + 2 * k), fill=BLACK)
    w = max(2, int(k * 0.9))
    hip = (cx, top + 6 * k)
    draw.line((cx, top + 2.2 * k, *hip), fill=BLACK, width=w)
    draw.line((*hip, cx - 2.2 * k, top + 10 * k), fill=BLACK, width=w)
    draw.line((*hip, cx + 2.0 * k, top + 10 * k), fill=BLACK, width=w)
    draw.line((cx - 2.0 * k, top + 5.5 * k, cx, top + 3 * k, cx + 2.0 * k, top + 5 * k), fill=BLACK, width=w)


def _bus(draw: ImageDraw.ImageDraw, box, ink, hole) -> None:
    """Pictograma de bus visto de lado, en ``box``: carrocería, ventanas y ruedas."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    draw.rounded_rectangle((x0, y0, x1, y0 + h * 0.8), radius=h * 0.1, fill=ink)
    for k in range(4):
        a = x0 + w * (0.06 + k * 0.22)
        draw.rectangle((a, y0 + h * 0.12, a + w * 0.17, y0 + h * 0.42), fill=hole)
    for cx in (x0 + w * 0.22, x1 - w * 0.22):
        r = h * 0.14
        draw.ellipse((cx - r, y0 + h * 0.8 - r, cx + r, y0 + h * 0.8 + r), fill=ink, outline=hole, width=max(1, int(h * 0.03)))


def _wide_tile(shape: str, word: str, back: bool) -> Image.Image:
    """Placas que no son cuadradas: se dibujan con su proporción y se llevan al casillero cuadrado del atlas
    (la placa las vuelve a estirar a su tamaño)."""
    wide, tall = SIZES[shape]
    n = TILE * 2
    w, h = (n, max(8, int(round(n * tall / wide)))) if wide >= tall else (max(8, int(round(n * wide / tall))), n)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if shape.startswith("one_way"):
        mutcd = shape.endswith("mutcd")
        draw.rounded_rectangle((1, 1, w - 2, h - 2), radius=h * 0.08, fill=BACK if back else (BLACK if mutcd else BLUE))
        if not back:
            if mutcd:
                draw.rounded_rectangle((4, 4, w - 5, h - 5), radius=h * 0.07, outline=WHITE, width=2)
            # Flecha hacia la derecha; ``left`` la da vuelta.
            m, mid, shaft = w * 0.07, h / 2, h * (0.2 if mutcd else 0.13)
            head = w * (0.2 if mutcd else 0.16)
            pts = [(m, mid - shaft), (w - m - head, mid - shaft), (w - m - head, h * 0.14), (w - m, mid), (w - m - head, h * 0.86),
                   (w - m - head, mid + shaft), (m, mid + shaft)]  # fmt: skip
            if word == "left":
                pts = [(w - px, py) for px, py in pts]
            draw.polygon(pts, fill=WHITE)
            if mutcd:
                lo, hi = (m + w * 0.04, w - m - head) if word != "left" else (m + head, w - m - w * 0.04)
                _centred(draw, (lo, mid - shaft * 0.9, hi, mid + shaft * 0.9), "ONE WAY", BLACK, int(h * 0.34))
    elif shape == "bus_stop_vienna":
        draw.rectangle((1, 1, w - 2, h - 2), fill=BACK if back else BLUE)
        if not back:
            draw.rectangle((w * 0.1, h * 0.1, w * 0.9, h * 0.9), fill=WHITE)
            _bus(draw, (w * 0.18, h * 0.3, w * 0.82, h * 0.72), BLACK, WHITE)
    else:  # bus_stop_mutcd: blanco con borde verde, bus y BUS STOP
        draw.rounded_rectangle((1, 1, w - 2, h - 2), radius=w * 0.06, fill=BACK if back else GREEN)
        if not back:
            draw.rounded_rectangle((w * 0.05, w * 0.05, w * 0.95, h - w * 0.05), radius=w * 0.05, fill=WHITE)
            _bus(draw, (w * 0.16, h * 0.12, w * 0.84, h * 0.46), GREEN, WHITE)
            _centred(draw, (w * 0.12, h * 0.52, w * 0.88, h * 0.7), "BUS", GREEN, int(h * 0.16))
            _centred(draw, (w * 0.12, h * 0.72, w * 0.88, h * 0.9), "STOP", GREEN, int(h * 0.16))
    return img.resize((TILE, TILE), Image.LANCZOS)


def draw_tile(shape: str, word: str = "", back: bool = False) -> Image.Image:
    """Dibujo de una placa (RGBA, fondo transparente). ``back`` da el reverso gris con la misma silueta."""
    if shape.startswith(("one_way", "bus_stop")):
        return _wide_tile(shape, word, back)
    n = TILE * 2  # se dibuja al doble y se reduce: bordes suaves
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    c = n / 2
    if shape == "stop":
        draw.polygon(_octagon(c, c - 2), fill=BACK if back else WHITE)
        if not back:
            draw.polygon(_octagon(c, c - 12), fill=RED)
            _centred(draw, (n * 0.14, n * 0.3, n * 0.86, n * 0.7), word or "STOP", WHITE, int(n * 0.36))
    elif shape == "stop_triangle":
        outer = [(4, n * 0.06), (n - 4, n * 0.06), (c, n * 0.96)]
        draw.polygon(outer, fill=BACK if back else WHITE)
        if not back:
            draw.polygon([(n * 0.09, n * 0.1), (n * 0.91, n * 0.1), (c, n * 0.9)], fill=RED)
            _centred(draw, (n * 0.25, n * 0.18, n * 0.75, n * 0.44), word or "STOP", WHITE, int(n * 0.2))
    elif shape == "give_way":
        outer = [(4, n * 0.08), (n - 4, n * 0.08), (c, n * 0.96)]
        draw.polygon(outer, fill=BACK if back else RED)
        if not back:
            draw.polygon([(n * 0.2, n * 0.19), (n * 0.8, n * 0.19), (c, n * 0.74)], fill=WHITE)
            if word:  # MUTCD: YIELD en rojo dentro del triángulo
                _centred(draw, (n * 0.3, n * 0.22, n * 0.7, n * 0.38), word, RED, int(n * 0.13))
    elif shape == "speed_vienna":
        draw.ellipse((2, 2, n - 2, n - 2), fill=BACK if back else RED)
        if not back:
            draw.ellipse((n * 0.14, n * 0.14, n * 0.86, n * 0.86), fill=WHITE)
            _centred(draw, (n * 0.2, n * 0.28, n * 0.8, n * 0.72), word, BLACK, int(n * 0.5))
    elif shape in ("no_entry_vienna", "no_entry_mutcd"):
        draw.ellipse((2, 2, n - 2, n - 2), fill=BACK if back else (WHITE if shape.endswith("mutcd") else RED))
        if not back:
            draw.ellipse((n * 0.05, n * 0.05, n * 0.95, n * 0.95), fill=RED)
            draw.rectangle((n * 0.18, n * 0.42, n * 0.82, n * 0.58), fill=WHITE)
            if shape.endswith("mutcd"):
                _centred(draw, (n * 0.25, n * 0.2, n * 0.75, n * 0.38), word or "DO NOT", WHITE, int(n * 0.14))
                _centred(draw, (n * 0.25, n * 0.62, n * 0.75, n * 0.8), "ENTER", WHITE, int(n * 0.14))
    elif shape in ("no_parking_vienna", "no_stopping_vienna"):
        draw.ellipse((2, 2, n - 2, n - 2), fill=BACK if back else RED)
        if not back:
            draw.ellipse((n * 0.13, n * 0.13, n * 0.87, n * 0.87), fill=BLUE)
            w = int(n * 0.11)
            draw.line((n * 0.22, n * 0.22, n * 0.78, n * 0.78), fill=RED, width=w)
            if shape == "no_stopping_vienna":
                draw.line((n * 0.78, n * 0.22, n * 0.22, n * 0.78), fill=RED, width=w)
    elif shape in ("no_parking_mutcd", "no_stopping_mutcd"):
        draw.rectangle((n * 0.12, 2, n * 0.88, n - 2), fill=BACK if back else BLACK)
        if not back:
            draw.rectangle((n * 0.14, n * 0.02, n * 0.86, n * 0.98), fill=WHITE)
            _centred(draw, (n * 0.18, n * 0.05, n * 0.82, n * 0.25), "NO", RED, int(n * 0.16))
            _centred(draw, (n * 0.18, n * 0.25, n * 0.82, n * 0.42), "PARKING" if shape == "no_parking_mutcd" else "STOPPING", RED, int(n * 0.12))
            draw.ellipse((n * 0.28, n * 0.46, n * 0.72, n * 0.9), outline=RED, width=int(n * 0.04))
            _centred(draw, (n * 0.36, n * 0.52, n * 0.64, n * 0.84), "P", BLACK, int(n * 0.28))
            draw.line((n * 0.33, n * 0.52, n * 0.67, n * 0.84), fill=RED, width=int(n * 0.04))
    elif shape in ("crossing_vienna", "crossing_mutcd"):
        if shape == "crossing_vienna":
            draw.rectangle((2, 2, n - 2, n - 2), fill=BACK if back else BLUE)
            if not back:
                draw.polygon([(c, n * 0.1), (n * 0.92, n * 0.86), (n * 0.08, n * 0.86)], fill=WHITE)
                _walker(draw, c, n * 0.36, n * 0.4)
        else:
            draw.polygon([(c, 2), (n - 2, c), (c, n - 2), (2, c)], fill=BACK if back else BLACK)
            if not back:
                draw.polygon([(c, 10), (n - 10, c), (c, n - 10), (10, c)], fill=YELLOW)
                _walker(draw, c, n * 0.28, n * 0.42)
    elif shape in ("roundabout_vienna", "roundabout_mutcd"):
        if shape == "roundabout_vienna":
            draw.ellipse((2, 2, n - 2, n - 2), fill=BACK if back else BLUE)
            ink = WHITE
        else:
            draw.polygon([(c, 2), (n - 2, c), (c, n - 2), (2, c)], fill=BACK if back else BLACK)
            if not back:
                draw.polygon([(c, 10), (n - 10, c), (c, n - 10), (10, c)], fill=YELLOW)
            ink = BLACK
        if not back:
            r = n * 0.24
            for k in range(3):
                a0 = 120 * k + 20
                draw.arc((c - r, c - r, c + r, c + r), a0, a0 + 80, fill=ink, width=int(n * 0.07))
                # En la imagen el ángulo crece en el sentido del reloj: con tránsito por la derecha se gira al revés.
                tip, base = (math.radians(a0 + 100), math.radians(a0 + 78)) if word == "cw" else (math.radians(a0 - 20), math.radians(a0 + 2))
                bx, by = c + r * math.cos(base), c + r * math.sin(base)
                draw.polygon([(bx + n * 0.08 * math.cos(base), by + n * 0.08 * math.sin(base)), (bx - n * 0.08 * math.cos(base), by - n * 0.08 * math.sin(base)),
                              (c + r * math.cos(tip), c + r * math.sin(tip))], fill=ink)  # fmt: skip
    elif shape == "max_height_vienna":
        draw.ellipse((2, 2, n - 2, n - 2), fill=BACK if back else RED)
        if not back:
            draw.ellipse((n * 0.14, n * 0.14, n * 0.86, n * 0.86), fill=WHITE)
            for top in (True, False):
                y0, y1 = (n * 0.2, n * 0.3) if top else (n * 0.8, n * 0.7)
                draw.polygon([(c - n * 0.08, y0), (c + n * 0.08, y0), (c, y1)], fill=BLACK)
            _centred(draw, (n * 0.2, n * 0.33, n * 0.8, n * 0.67), word, BLACK, int(n * 0.3))
    elif shape == "max_height_mutcd":
        draw.polygon([(c, 2), (n - 2, c), (c, n - 2), (2, c)], fill=BACK if back else BLACK)
        if not back:
            draw.polygon([(c, 10), (n - 10, c), (c, n - 10), (10, c)], fill=YELLOW)
            draw.polygon([(c - n * 0.07, n * 0.22), (c + n * 0.07, n * 0.22), (c, n * 0.3)], fill=BLACK)
            draw.polygon([(c - n * 0.07, n * 0.78), (c + n * 0.07, n * 0.78), (c, n * 0.7)], fill=BLACK)
            _centred(draw, (n * 0.24, n * 0.36, n * 0.76, n * 0.64), word, BLACK, int(n * 0.24))
    else:  # speed_mutcd: rectángulo blanco con borde negro
        draw.rounded_rectangle((n * 0.1, 2, n * 0.9, n - 2), radius=n * 0.06, fill=BACK if back else BLACK)
        if not back:
            draw.rounded_rectangle((n * 0.13, n * 0.03, n * 0.87, n * 0.97), radius=n * 0.05, fill=WHITE)
            _centred(draw, (n * 0.18, n * 0.06, n * 0.82, n * 0.22), "SPEED", BLACK, int(n * 0.16))
            _centred(draw, (n * 0.18, n * 0.22, n * 0.82, n * 0.38), "LIMIT", BLACK, int(n * 0.16))
            _centred(draw, (n * 0.18, n * 0.42, n * 0.82, n * 0.92), word, BLACK, int(n * 0.5))
    return img.resize((TILE, TILE), Image.LANCZOS)


def build(rows: list, z, rules: dict, poles_too: bool = True) -> tuple[MeshBuilder, MeshBuilder, bytes]:
    """Mallas de las señales: (postes, placas, atlas PNG). ``rows`` son (x, y, giro, tipo, texto) y ``z`` su suelo.

    El giro es el rumbo de quien llega: la placa lo mira de frente. Con ``poles_too`` falso los postes no se
    funden en una malla (van como copias de ``pole_mesh`` en las filas de ``pole_instances``).
    """
    style = country_style(rules)
    rule = rules["signs"]
    shape_style = style.get("signs", "vienna") if rule["style"] == "auto" else rule["style"]
    stop_text = style.get("stop_text", "STOP") if rule["stop_text"] == "auto" else str(rule["stop_text"])
    height = float(rule["height"])
    stop_shape = "stop_triangle" if style.get("stop_shape") == "triangle" else "stop"
    wanted = []
    for _, _, _, kind, word in rows:
        if kind in SHAPES:
            shape = SHAPES[kind]["mutcd" if shape_style == "mutcd" else "vienna"]
        else:
            shape = stop_shape if kind == "stop" else kind if kind == "give_way" else ("speed_mutcd" if shape_style == "mutcd" else "speed_vienna")
        if kind == "give_way":
            word = "YIELD" if shape_style == "mutcd" else ""
        wanted.append((shape, stop_text if kind == "stop" else word))
    tiles: dict[tuple[str, str, bool], int] = {}
    for shape, word in wanted:
        tiles.setdefault((shape, word, False), len(tiles))
        tiles.setdefault((shape, "", True), len(tiles))
    columns = max(1, math.ceil(math.sqrt(len(tiles))))
    lines = max(1, math.ceil(len(tiles) / columns))
    atlas = Image.new("RGBA", (columns * TILE, lines * TILE), (0, 0, 0, 0))
    for (shape, word, back), index in tiles.items():
        atlas.paste(draw_tile(shape, word, back), ((index % columns) * TILE, (index // columns) * TILE))
    out = io.BytesIO()
    atlas.save(out, format="PNG")

    def uv(index: int) -> np.ndarray:
        """Esquinas del casillero: abajo-izquierda, abajo-derecha, arriba-derecha, arriba-izquierda."""
        u0, v0 = (index % columns) / columns, (index // columns) / lines
        u1, v1 = u0 + 1 / columns, v0 + 1 / lines
        pad = 0.5 / TILE / columns
        return np.array([[u0 + pad, v1 - pad], [u1 - pad, v1 - pad], [u1 - pad, v0 + pad], [u0 + pad, v0 + pad]])

    poles, plates = MeshBuilder(), MeshBuilder()
    quad = [0, 1, 2, 0, 2, 3]
    for (x, y, yaw, _, _), (shape, word), ground in zip(rows, wanted, np.asarray(z, dtype=np.float64)):
        tx, ty = math.cos(yaw), math.sin(yaw)  # rumbo de quien llega
        rx, ry = ty, -tx  # su derecha
        wide, tall = SIZES[shape]
        top = ground + height + tall / 2
        # Poste cuadrado, detrás de la placa.
        r = 0.035
        corners = [(x + sa * r * tx + sb * r * rx, y + sa * r * ty + sb * r * ry) for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]) if poles_too else ():
            normal = np.array([by - ay, -(bx - ax), 0.0])
            normal /= np.linalg.norm(normal)
            poles.add([[ax, ay, ground - 0.3], [bx, by, ground - 0.3], [bx, by, top], [ax, ay, top]], normal, quad, None, POLE)
        for back in (False, True):
            # El frente mira contra el avance; el reverso, a favor, con la silueta en gris.
            gap = -(r + 0.012) if not back else -(r + 0.006)
            cx, cy = x + gap * tx, y + gap * ty
            flip = -1.0 if back else 1.0
            a = (cx - flip * rx * wide / 2, cy - flip * ry * wide / 2)
            b = (cx + flip * rx * wide / 2, cy + flip * ry * wide / 2)
            low, high = ground + height - tall / 2, ground + height + tall / 2
            normal = np.array([-flip * tx, -flip * ty, 0.0])
            plates.add([[*a, low], [*b, low], [*b, high], [*a, high]], normal, quad, uv(tiles[(shape, "" if back else word, back)]))
    return poles, plates, out.getvalue()


NAME_TILE = (512, 64)  # píxeles de un letrero de nombre de calle
NAME_COLOURS = {"blue": ((25, 55, 120, 255), WHITE), "green": ((20, 100, 55, 255), WHITE), "white": (WHITE, BLACK)}
NAME_HEIGHT = (2.55, 2.8)  # altura de la primera y la segunda placa
MAX_NAMES = 256


def name_blades(rows: list, z, rules: dict) -> tuple[MeshBuilder, MeshBuilder, bytes]:
    """Postes con el nombre de las calles en una esquina: (postes, placas, atlas PNG).

    ``rows`` son (x, y, [(giro, nombre), …]); cada placa corre a lo largo de su calle y se lee por las dos caras.
    El color sale de ``street_names`` en ``country_styles`` (azul, verde o blanco)."""
    style = country_style(rules)
    back, ink = NAME_COLOURS.get(str(style.get("street_names", "blue")), NAME_COLOURS["blue"])
    names = []
    for _, _, blades in rows:
        for _, name in blades:
            if name not in names and len(names) < MAX_NAMES:
                names.append(name)
    tw, th = NAME_TILE
    columns = max(1, min(4, len(names)))
    lines = max(1, math.ceil(len(names) / columns))
    atlas = Image.new("RGBA", (columns * tw, lines * th), back)
    for k, name in enumerate(names):
        img = Image.new("RGBA", (tw * 2, th * 2), back)
        draw = ImageDraw.Draw(img)
        draw.rectangle((6, 6, tw * 2 - 7, th * 2 - 7), outline=ink, width=4)
        _centred(draw, (24, 16, tw * 2 - 24, th * 2 - 16), name, ink, int(th * 1.2))
        atlas.paste(img.resize((tw, th), Image.LANCZOS), ((k % columns) * tw, (k // columns) * th))
    out = io.BytesIO()
    atlas.save(out, format="PNG")

    def uv(index: int, mirror: bool) -> np.ndarray:
        u0, v0 = (index % columns) / columns, (index // columns) / lines
        u1, v1 = u0 + 1 / columns, v0 + 1 / lines
        if mirror:
            u0, u1 = u1, u0
        return np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v0]])

    poles, plates = MeshBuilder(), MeshBuilder()
    for (x, y, blades), ground in zip(rows, np.asarray(z, dtype=np.float64)):
        top = ground + NAME_HEIGHT[1] + 0.2
        r = 0.035
        for k in range(4):
            a0, a1 = k * math.pi / 2 + math.pi / 4, (k + 1) * math.pi / 2 + math.pi / 4
            p0 = (x + r * math.cos(a0), y + r * math.sin(a0))
            p1 = (x + r * math.cos(a1), y + r * math.sin(a1))
            mid = (a0 + a1) / 2
            poles.add([[*p0, ground - 0.3], [*p1, ground - 0.3], [*p1, top], [*p0, top]], np.array([math.cos(mid), math.sin(mid), 0.0]),
                      [0, 1, 2, 0, 2, 3], None, POLE)  # fmt: skip
        for level, (yaw, name) in enumerate(blades[:2]):
            if name not in names:
                continue
            length = min(1.3, 0.45 + 0.045 * len(name))
            tall = length * th / tw * 1.6
            ux, uy = math.cos(yaw), math.sin(yaw)
            nx, ny = -uy, ux
            low = ground + NAME_HEIGHT[level] - tall / 2
            high = low + tall
            index = names.index(name)
            for face in (1.0, -1.0):
                off = 0.01 * face
                a = (x - ux * length / 2 + nx * off, y - uy * length / 2 + ny * off)
                b = (x + ux * length / 2 + nx * off, y + uy * length / 2 + ny * off)
                if face < 0:
                    a, b = b, a
                quad = [[*a, low], [*b, low], [*b, high], [*a, high]]
                # Visto desde su cara, ``a`` queda a la derecha: el texto empieza en ``b``.
                plates.add(quad, np.array([nx * face, ny * face, 0.0]), [0, 2, 1, 0, 3, 2], uv(index, True))
    return poles, plates, out.getvalue()


NUMBER_TILE = (128, 64)
NUMBER_COLOURS = {"blue": ((28, 60, 130, 255), WHITE), "white": (WHITE, BLACK), "black": ((25, 25, 25, 255), WHITE)}
MAX_NUMBERS = 1500


def number_plates(rows: list, rules: dict) -> tuple[MeshBuilder, bytes]:
    """Placas con el número de cada casa: (placas, atlas PNG). ``rows`` son (x, y, z, rumbo de la cara, número); la
    placa queda pegada al muro, con su centro en (x, y, z), mirando a ``rumbo``. Color: ``house_numbers`` del país."""
    style = country_style(rules)
    back, ink = NUMBER_COLOURS.get(str(style.get("house_numbers", "blue")), NUMBER_COLOURS["blue"])
    numbers: list[str] = []
    for *_, text in rows[:MAX_NUMBERS]:
        if text not in numbers:
            numbers.append(text)
    tw, th = NUMBER_TILE
    columns = max(1, min(16, math.ceil(math.sqrt(max(1, len(numbers)) * 2))))
    lines = max(1, math.ceil(len(numbers) / columns))
    atlas = Image.new("RGBA", (columns * tw, lines * th), back)
    for k, text in enumerate(numbers):
        img = Image.new("RGBA", (tw * 2, th * 2), back)
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((5, 5, tw * 2 - 6, th * 2 - 6), radius=14, outline=ink, width=5)
        _centred(draw, (20, 14, tw * 2 - 20, th * 2 - 14), text, ink, int(th * 1.3))
        atlas.paste(img.resize((tw, th), Image.LANCZOS), ((k % columns) * tw, (k // columns) * th))
    out = io.BytesIO()
    atlas.save(out, format="PNG")
    plates = MeshBuilder()
    index = {text: k for k, text in enumerate(numbers)}
    for x, y, z, yaw, text in rows[:MAX_NUMBERS]:
        k = index[text]
        u0, v0 = (k % columns) / columns, (k // columns) / lines
        u1, v1 = u0 + 1 / columns, v0 + 1 / lines
        wide = 0.24 + 0.06 * min(len(text), 5)
        tall = 0.18
        nx, ny = math.cos(yaw), math.sin(yaw)
        rx, ry = -ny, nx  # derecha de quien mira la placa de frente
        a = (x - rx * wide / 2, y - ry * wide / 2)
        b = (x + rx * wide / 2, y + ry * wide / 2)
        quad = [[*a, z - tall / 2], [*b, z - tall / 2], [*b, z + tall / 2], [*a, z + tall / 2]]
        plates.add(quad, np.array([nx, ny, 0.0]), [0, 1, 2, 0, 2, 3], np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v0]]))
    return plates, out.getvalue()


def plate_top(rows: list, rules: dict) -> list[float]:
    """Altura sobre el suelo del borde de arriba de cada placa (para el largo de su poste)."""
    style = country_style(rules)
    shape_style = style.get("signs", "vienna") if rules["signs"]["style"] == "auto" else rules["signs"]["style"]
    stop_shape = "stop_triangle" if style.get("stop_shape") == "triangle" else "stop"
    height = float(rules["signs"]["height"])
    out = []
    for row in rows:
        kind = row[3]
        if kind in SHAPES:
            shape = SHAPES[kind]["mutcd" if shape_style == "mutcd" else "vienna"]
        else:
            shape = stop_shape if kind == "stop" else kind if kind == "give_way" else ("speed_mutcd" if shape_style == "mutcd" else "speed_vienna")
        out.append(height + SIZES[shape][1] / 2)
    return out


def pole_mesh(radius: float = 0.035) -> MeshBuilder:
    """Poste de una señal, de sección cuadrada y alto 1 desde z = 0: se copia con escala vertical."""
    mesh = MeshBuilder()
    corners = [(-radius, -radius), (radius, -radius), (radius, radius), (-radius, radius)]
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]):
        normal = np.array([by - ay, -(bx - ax), 0.0])
        normal /= np.linalg.norm(normal)
        mesh.add([[ax, ay, 0.0], [bx, by, 0.0], [bx, by, 1.0], [ax, ay, 1.0]], normal, [0, 1, 2, 0, 2, 3], None, POLE)
    return mesh


def pole_instances(rows: list, z, rules: dict) -> np.ndarray:
    """Copias del poste: (x, y, z, giro, 1, alto), una por lugar (las placas de dos caras comparten poste)."""
    seen: dict[tuple[float, float], int] = {}
    out: list[list[float]] = []
    for row, ground, top in zip(rows, np.asarray(z, dtype=np.float64), plate_top(rows, rules)):
        key = (round(float(row[0]), 2), round(float(row[1]), 2))
        if key in seen:
            k = seen[key]
            out[k][5] = max(out[k][5], top + 0.3)
            continue
        seen[key] = len(out)
        out.append([float(row[0]), float(row[1]), float(ground) - 0.3, float(row[2]), 1.0, top + 0.3])
    return np.array(out, dtype=np.float64).reshape(-1, 6)
