"""Señales de tránsito: PARE, CEDA EL PASO y velocidad máxima.

Cada señal es un poste con una placa plana. Todas las placas comparten una sola textura (un atlas con
un casillero por dibujo distinto), así que el conjunto entero es una malla y un material.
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
SIZES = {"stop": (0.75, 0.75), "give_way": (0.9, 0.8), "speed_vienna": (0.6, 0.6), "speed_mutcd": (0.6, 0.75)}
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


def draw_tile(shape: str, word: str = "", back: bool = False) -> Image.Image:
    """Dibujo de una placa (RGBA, fondo transparente). ``back`` da el reverso gris con la misma silueta."""
    n = TILE * 2  # se dibuja al doble y se reduce: bordes suaves
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    c = n / 2
    if shape == "stop":
        draw.polygon(_octagon(c, c - 2), fill=BACK if back else WHITE)
        if not back:
            draw.polygon(_octagon(c, c - 12), fill=RED)
            _centred(draw, (n * 0.14, n * 0.3, n * 0.86, n * 0.7), word or "STOP", WHITE, int(n * 0.36))
    elif shape == "give_way":
        outer = [(4, n * 0.08), (n - 4, n * 0.08), (c, n * 0.96)]
        draw.polygon(outer, fill=BACK if back else RED)
        if not back:
            draw.polygon([(n * 0.2, n * 0.19), (n * 0.8, n * 0.19), (c, n * 0.74)], fill=WHITE)
    elif shape == "speed_vienna":
        draw.ellipse((2, 2, n - 2, n - 2), fill=BACK if back else RED)
        if not back:
            draw.ellipse((n * 0.14, n * 0.14, n * 0.86, n * 0.86), fill=WHITE)
            _centred(draw, (n * 0.2, n * 0.28, n * 0.8, n * 0.72), word, BLACK, int(n * 0.5))
    else:  # speed_mutcd: rectángulo blanco con borde negro
        draw.rounded_rectangle((n * 0.1, 2, n * 0.9, n - 2), radius=n * 0.06, fill=BACK if back else BLACK)
        if not back:
            draw.rounded_rectangle((n * 0.13, n * 0.03, n * 0.87, n * 0.97), radius=n * 0.05, fill=WHITE)
            _centred(draw, (n * 0.18, n * 0.06, n * 0.82, n * 0.22), "SPEED", BLACK, int(n * 0.16))
            _centred(draw, (n * 0.18, n * 0.22, n * 0.82, n * 0.38), "LIMIT", BLACK, int(n * 0.16))
            _centred(draw, (n * 0.18, n * 0.42, n * 0.82, n * 0.92), word, BLACK, int(n * 0.5))
    return img.resize((TILE, TILE), Image.LANCZOS)


def build(rows: list, z, rules: dict) -> tuple[MeshBuilder, MeshBuilder, bytes]:
    """Mallas de las señales: (postes, placas, atlas PNG). ``rows`` son (x, y, giro, tipo, texto) y ``z`` su suelo.

    El giro es el rumbo de quien llega: la placa lo mira de frente.
    """
    style = country_style(rules)
    rule = rules["signs"]
    shape_style = style.get("signs", "vienna") if rule["style"] == "auto" else rule["style"]
    stop_text = style.get("stop_text", "STOP") if rule["stop_text"] == "auto" else str(rule["stop_text"])
    height = float(rule["height"])
    wanted = []
    for _, _, _, kind, word in rows:
        shape = kind if kind in ("stop", "give_way") else ("speed_mutcd" if shape_style == "mutcd" else "speed_vienna")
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
        for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]):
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
