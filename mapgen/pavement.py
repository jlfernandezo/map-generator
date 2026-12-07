"""Desgaste del pavimento: parches, zanjas, grietas, rodadas, tapas, sumideros, pintura gastada y losas.

Todo va en una malla fina apoyada uno a tres centímetros sobre la calzada o la vereda, con un único material
semitransparente cuya textura es una lámina de 4 × 4 dibujos (``atlas``). Lo que se pone y cuánto sale de las
etiquetas de OSM cuando existen (``surface``, ``smoothness``, ``highway``, ``lanes``) y, si no, de un azar fijo
por ``osm_id``: la misma calle siempre se ve igual.

- ``wear_level``: cuán gastada está una vía (0 nueva, 1 destrozada).
- ``plan``: qué va dónde (cuadros sueltos y cintas a lo largo de la vía), con tope por hectárea.
- ``build``: lo apoya en el terreno y lo agrega a una malla.
"""

from __future__ import annotations

import functools
import io
import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import LineString, Polygon
from shapely.ops import substring

from . import layers

# ---------------------------------------------------------------- lámina de dibujos
#
# Celda (columna, fila) de cada dibujo en la lámina de 4 × 4. Las marcadas en ``STRIPS`` se repiten sin costura
# a lo largo (eje v): se usan en cintas que siguen la vía.
CELLS = {
    "manhole": (0, 0), "chamber": (1, 0), "grate": (2, 0), "lid": (3, 0),
    "patch": (0, 1), "trench": (1, 1), "cracks": (2, 1), "alligator": (3, 1),
    "lane": (0, 2), "paint_wear": (1, 2), "slab": (2, 2), "oil": (3, 2),
    "broken_tiles": (0, 3), "stain": (1, 3), "pothole": (2, 3), "valve": (3, 3),
}  # fmt: skip
STRIPS = {"trench", "lane", "paint_wear"}
GRID = 4
ASPHALT = (64, 64, 66)  # color medio del asfalto: lo que tapa la pintura gastada

# Altura sobre el piso de cada capa (metros). La pintura va a 2 cm: lo de abajo queda bajo las líneas y lo de
# arriba (tapas y pintura gastada) sobre ellas. Se dibujan en este orden, de abajo hacia arriba.
LIFT = {
    "slab": 0.008, "patch": 0.011, "trench": 0.012, "cracks": 0.014, "alligator": 0.014, "pothole": 0.015,
    "lane": 0.016, "oil": 0.017, "manhole": 0.024, "chamber": 0.024, "grate": 0.024, "valve": 0.024,
    "paint_wear": 0.03, "broken_tiles": 0.01, "stain": 0.011, "lid": 0.012,
}  # fmt: skip
ORDER = list(LIFT)


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def _noise(rng: np.random.Generator, size: int, octaves: int = 4, start: int = 4) -> np.ndarray:
    """Ruido suave en [-1, 1], repetible sin costura en los dos ejes."""
    total = np.zeros((size, size))
    amplitude, cells = 1.0, start
    for _ in range(octaves):
        grid = rng.standard_normal((cells, cells)).astype(np.float32)
        tiled = Image.fromarray(np.tile(grid, (3, 3)), mode="F").resize((size * 3, size * 3), Image.BICUBIC)
        total += np.asarray(tiled.crop((size, size, size * 2, size * 2))) * amplitude
        amplitude *= 0.5
        cells *= 2
    return total / max(1e-9, float(np.abs(total).max()))


def _rgba(rgb, alpha) -> Image.Image:
    rgb = np.clip(np.asarray(rgb, dtype=np.float64), 0, 255).astype(np.uint8)
    alpha = np.clip(np.asarray(alpha, dtype=np.float64), 0, 255).astype(np.uint8)
    return Image.merge("RGBA", (*Image.fromarray(rgb, "RGB").split(), Image.fromarray(alpha, "L")))


def _canvas(c: int, colour=(0, 0, 0)):
    """Lienzo al doble de resolución (para suavizar bordes) con su máscara de opacidad."""
    rgb, alpha = Image.new("RGB", (2 * c, 2 * c), colour), Image.new("L", (2 * c, 2 * c), 0)
    return rgb, alpha, ImageDraw.Draw(rgb), ImageDraw.Draw(alpha)


def _shrink(rgb: Image.Image, alpha: Image.Image, c: int) -> Image.Image:
    return Image.merge("RGBA", (*rgb.resize((c, c), Image.LANCZOS).split(), alpha.resize((c, c), Image.LANCZOS)))


def _crack_path(rng, x, y, heading, length, step, wobble):
    pts = [(x, y)]
    for _ in range(int(length / step)):
        heading += rng.uniform(-wobble, wobble)
        x, y = x + math.cos(heading) * step, y + math.sin(heading) * step
        pts.append((x, y))
    return pts


def _manhole(c: int, rng) -> Image.Image:
    rgb, alpha, d, a = _canvas(c, (60, 60, 62))
    m = 2 * c / 2
    r = m * 0.9
    a.ellipse([m - r, m - r, m + r, m + r], fill=255)
    d.ellipse([m - r, m - r, m + r, m + r], fill=(48, 48, 50))
    d.ellipse([m - r * 0.84, m - r * 0.84, m + r * 0.84, m + r * 0.84], fill=(78, 75, 72))
    s = r * 0.12
    for k in range(-7, 8):
        for j in range(-7, 8):
            px, py = m + k * s, m + j * s
            if (px - m) ** 2 + (py - m) ** 2 < (r * 0.76) ** 2 and (k + j) % 2 == 0:
                d.rectangle([px - s * 0.38, py - s * 0.38, px + s * 0.38, py + s * 0.38], fill=(102, 99, 94))
    d.ellipse([m - r * 0.84, m - r * 0.84, m + r * 0.84, m + r * 0.84], outline=(30, 30, 32), width=max(3, c // 40))
    d.ellipse([m - r * 0.1, m - r * 0.5, m + r * 0.1, m - r * 0.38], fill=(24, 24, 26))  # ranura para levantarla
    return _shrink(rgb, alpha, c)


def _chamber(c: int, rng) -> Image.Image:
    """Cámara rectangular: tapa de fierro con marco, o de hormigón con dos argollas."""
    rgb, alpha, d, a = _canvas(c, (70, 70, 70))
    e = 2 * c
    box = [e * 0.04, e * 0.04, e * 0.96, e * 0.96]
    a.rectangle(box, fill=255)
    d.rectangle(box, fill=(52, 52, 54))
    d.rectangle([e * 0.1, e * 0.1, e * 0.9, e * 0.9], fill=(84, 82, 78))
    for k in range(10):  # estrías diagonales del fierro
        x0 = e * (0.1 + 0.08 * k)
        d.line([(x0, e * 0.12), (x0 + e * 0.06, e * 0.88)], fill=(100, 98, 92), width=max(2, c // 40))
    d.line([(e * 0.5, e * 0.1), (e * 0.5, e * 0.9)], fill=(34, 34, 36), width=max(2, c // 60))  # tapa de dos hojas
    d.rectangle(box, outline=(36, 36, 38), width=max(3, c // 30))
    return _shrink(rgb, alpha, c)


def _grate(c: int, rng) -> Image.Image:
    """Sumidero junto a la solera: marco y barras con ranuras negras."""
    rgb, alpha, d, a = _canvas(c)
    e = 2 * c
    box = [e * 0.03, e * 0.03, e * 0.97, e * 0.97]
    a.rectangle(box, fill=255)
    d.rectangle(box, fill=(60, 60, 62))
    for k in range(11):
        y0 = e * (0.09 + 0.077 * k)
        d.rectangle([e * 0.1, y0, e * 0.9, y0 + e * 0.04], fill=(10, 10, 12))
    d.rectangle(box, outline=(38, 38, 40), width=max(3, c // 30))
    # Mancha de humedad y barro alrededor: el agua corre hacia acá.
    halo = Image.new("L", (e, e), 0)
    ImageDraw.Draw(halo).rectangle([0, 0, e, e], fill=60)
    alpha = Image.composite(alpha, halo, alpha)
    return _shrink(rgb, alpha, c)


def _lid(c: int, rng) -> Image.Image:
    """Tapa de hormigón de la vereda (agua, electricidad, teléfono), con marco metálico."""
    rgb, alpha, d, a = _canvas(c)
    e = 2 * c
    box = [e * 0.05, e * 0.05, e * 0.95, e * 0.95]
    a.rectangle(box, fill=255)
    d.rectangle(box, fill=(96, 96, 96))
    d.rectangle([e * 0.12, e * 0.12, e * 0.88, e * 0.88], fill=(150, 148, 142))
    for x in (0.3, 0.7):
        d.ellipse([e * (x - 0.04), e * 0.46, e * (x + 0.04), e * 0.54], fill=(60, 58, 56))
    return _shrink(rgb, alpha, c)


def _patch(c: int, rng) -> Image.Image:
    """Parche: asfalto más nuevo y oscuro, de bordes rectos algo chuecos, con su junta de alquitrán."""
    rgb, alpha, d, a = _canvas(c)
    e = 2 * c
    j = lambda v: v + rng.uniform(-0.03, 0.03) * e
    corners = [(j(e * 0.06), j(e * 0.08)), (j(e * 0.94), j(e * 0.06)), (j(e * 0.95), j(e * 0.92)), (j(e * 0.05), j(e * 0.94))]
    a.polygon(corners, fill=235)
    tone = 42 + 10 * _noise(rng, e, 4, 8)
    grain = rng.normal(0, 7, (e, e))
    rgb = Image.fromarray(np.clip(np.dstack([tone + grain] * 3) + [0, 0, 2], 0, 255).astype(np.uint8), "RGB")
    ImageDraw.Draw(rgb).line(corners + [corners[0]], fill=(20, 20, 22), width=max(4, c // 28))
    a.line(corners + [corners[0]], fill=255, width=max(4, c // 28))
    return _shrink(rgb, alpha, c)


def _trench(c: int, rng) -> Image.Image:
    """Zanja reparada: franja de asfalto nuevo que se repite a lo largo, con las juntas selladas a los lados."""
    e = 2 * c
    n = _noise(rng, e, 4, 8)
    tone = 46 + 9 * n
    rgb = np.dstack([tone + rng.normal(0, 6, (e, e))] * 3)
    u = np.arange(e)[None, :] / e
    edge = (np.abs(u - 0.09) < 0.025) | (np.abs(u - 0.91) < 0.025)
    rgb[np.broadcast_to(edge, (e, e))] = 22
    alpha = np.where((u > 0.06) & (u < 0.94), 225, 0) + 0 * n
    alpha = np.where(edge, 250, alpha)
    return _rgba(rgb, alpha).resize((c, c), Image.LANCZOS)


def _cracks(c: int, rng) -> Image.Image:
    """Grietas finas: unas selladas con alquitrán (anchas y negras) y otras abiertas (finas y grises)."""
    rgb, alpha, d, a = _canvas(c, (24, 24, 26))
    e = 2 * c
    for k in range(7):
        sealed = k < 3
        heading = rng.uniform(0, 2 * math.pi) if k % 2 else rng.choice([math.pi / 2, -math.pi / 2]) + rng.uniform(-0.4, 0.4)
        pts = _crack_path(rng, rng.uniform(0.2, 0.8) * e, rng.uniform(0.2, 0.8) * e, heading, e * rng.uniform(0.3, 0.6), e / 40, 0.5)
        pts = [(min(max(x, e * 0.03), e * 0.97), min(max(y, e * 0.03), e * 0.97)) for x, y in pts]
        width = max(5, c // 26) if sealed else max(2, c // 80)
        a.line(pts, fill=230 if sealed else 200, width=width, joint="curve")
        d.line(pts, fill=(18, 18, 20) if sealed else (32, 32, 34), width=width, joint="curve")
    return _shrink(rgb, alpha, c)


def _alligator(c: int, rng) -> Image.Image:
    """Piel de cocodrilo: malla de grietas en polígonos chicos, más tupida al centro, que se esfuma hacia el borde."""
    e = 2 * c
    pts = rng.uniform(0, e, (90, 2))
    yy, xx = np.mgrid[0:e:2, 0:e:2]
    dist = np.full(xx.shape, np.inf)
    second = np.full(xx.shape, np.inf)
    for px, py in pts:
        dd = np.hypot(xx - px, yy - py)
        second = np.where(dd < dist, dist, np.minimum(second, dd))
        dist = np.minimum(dist, dd)
    crack = (second - dist) < 2.2  # bordes de Voronoi: el dibujo de las placas
    r = np.hypot(xx - e / 2, yy - e / 2) / (e / 2)
    fade = np.clip(1.0 - r, 0, 1) * (0.6 + 0.4 * _noise(rng, xx.shape[0], 3, 4))
    alpha = np.where(crack, 235, 30) * np.clip(fade * 1.6, 0, 1)
    tone = np.where(crack, 20, 54)
    img = _rgba(np.dstack([tone] * 3), alpha)
    return img.resize((c, c), Image.LANCZOS)


def _lane(c: int, rng) -> Image.Image:
    """Desgaste de una pista, repetible a lo largo: mancha de aceite al centro y dos rodadas pulidas, más claras.

    La cinta mide ``LANE_WEAR_WIDTH`` metros: las rodadas quedan a 0,85 m del centro."""
    e = 2 * c
    u = (np.arange(e)[None, :] + 0.5) / e
    n = _noise(rng, e, 5, 4)
    blot = np.clip(_noise(rng, e, 4, 8) * 1.3, -1, 1)
    oil = np.exp(-(((u - 0.5) / 0.075) ** 2)) * np.clip(0.55 + 0.45 * n + 0.6 * np.maximum(blot, 0), 0, 1.4)
    track = sum(np.exp(-(((u - k) / 0.06) ** 2)) for k in (0.5 - 0.85 / LANE_WEAR_WIDTH, 0.5 + 0.85 / LANE_WEAR_WIDTH))
    track = track * np.clip(0.75 + 0.35 * n, 0, 1)
    oil_a, track_a = 120 * oil, 30 * track
    alpha = oil_a + track_a
    tone = (oil_a * 18 + track_a * 150) / np.maximum(alpha, 1e-6)
    return _rgba(np.dstack([tone, tone, tone + 2]), alpha).resize((c, c), Image.LANCZOS)


def _paint_wear(c: int, rng) -> Image.Image:
    """Pintura gastada: manchas y salpicado del color del asfalto, de opacidad dispareja, repetibles a lo largo."""
    e = 2 * c
    n = _noise(rng, e, 5, 4)
    grain = rng.uniform(0, 1, (e, e))
    alpha = np.clip((n + 0.05) * 2.2, 0, 1) * 230 + (grain > 0.6) * 110
    alpha = np.clip(alpha * np.clip(0.5 + 0.6 * _noise(rng, e, 3, 8), 0, 1), 0, 240)
    tone = ASPHALT[0] + 10 * n
    return _rgba(np.dstack([tone, tone, tone + 2]), alpha).resize((c, c), Image.LANCZOS)


def _slab(c: int, rng) -> Image.Image:
    """Losa de hormigón: gris claro con su junta oscura arriba y a la izquierda (al juntarse arman la cuadrícula)."""
    e = 2 * c
    n = _noise(rng, e, 4, 4)
    tone = 146 + 12 * n + rng.normal(0, 4, (e, e))
    rgb = np.dstack([tone, tone - 2, tone - 6])
    alpha = np.full((e, e), 235.0)
    j = max(3, e // 90)
    rgb[:j], rgb[:, :j] = 40, 40
    alpha[:j], alpha[:, :j] = 255, 255
    img = _rgba(rgb, alpha)
    d = ImageDraw.Draw(img)
    pts = _crack_path(rng, e * 0.7, e * 0.05, math.pi / 2 + 0.4, e * 0.35, e / 30, 0.3)  # una grieta de esquina
    d.line(pts, fill=(60, 60, 60, 220), width=max(2, c // 90))
    return img.resize((c, c), Image.LANCZOS)


def _oil(c: int, rng) -> Image.Image:
    """Mancha de aceite donde se detienen o estacionan los autos."""
    e = 2 * c
    yy, xx = np.mgrid[0:e, 0:e] / e
    r = np.hypot((xx - 0.5) / 0.42, (yy - 0.5) / 0.3)
    n = _noise(rng, e, 4, 4)
    alpha = np.clip(1.0 - r + 0.35 * n, 0, 1) ** 0.7 * 150
    return _rgba(np.dstack([np.full((e, e), 16.0)] * 3), alpha).resize((c, c), Image.LANCZOS)


def _broken_tiles(c: int, rng) -> Image.Image:
    """Baldosas rotas: grietas que cruzan y trozos que faltan, con el contrapiso a la vista."""
    rgb, alpha, d, a = _canvas(c, (40, 38, 36))
    e = 2 * c
    for _ in range(4):
        x, y = rng.uniform(0.15, 0.85, 2) * e
        poly = [(x + math.cos(t) * e * rng.uniform(0.04, 0.1), y + math.sin(t) * e * rng.uniform(0.04, 0.1)) for t in np.linspace(0, 2 * math.pi, 7)[:-1]]
        a.polygon(poly, fill=240)
        d.polygon(poly, fill=(104, 98, 90))
    for _ in range(6):
        pts = _crack_path(rng, rng.uniform(0.1, 0.9) * e, rng.uniform(0.1, 0.9) * e, rng.uniform(0, 2 * math.pi), e * 0.4, e / 25, 0.6)
        pts = [(min(max(x, 2), e - 2), min(max(y, 2), e - 2)) for x, y in pts]
        a.line(pts, fill=220, width=max(3, c // 60))
        d.line(pts, fill=(40, 38, 36), width=max(3, c // 60))
    return _shrink(rgb, alpha, c)


def _stain(c: int, rng) -> Image.Image:
    """Manchas en la vereda: chicles, goteo y humedad."""
    e = 2 * c
    yy, xx = np.mgrid[0:e, 0:e] / e
    n = _noise(rng, e, 4, 4)
    r = np.hypot(xx - 0.5, yy - 0.5) / 0.48
    alpha = np.clip((0.2 + 0.6 * n) * (1 - r) * 2, 0, 1) * 110
    for x, y in rng.uniform(0.1, 0.9, (40, 2)):
        alpha = np.maximum(alpha, (np.hypot(xx - x, yy - y) < rng.uniform(0.006, 0.015)) * 150)
    return _rgba(np.dstack([np.full((e, e), 44.0), np.full((e, e), 42.0), np.full((e, e), 40.0)]), alpha).resize((c, c), Image.LANCZOS)


def _pothole(c: int, rng) -> Image.Image:
    """Bache: hoyo oscuro de borde roto, con el ripio a la vista y grietas alrededor."""
    rgb, alpha, d, a = _canvas(c, (24, 24, 26))
    e = 2 * c
    t = np.linspace(0, 2 * math.pi, 18)[:-1]
    ring = [(e / 2 + math.cos(k) * e * rng.uniform(0.26, 0.4), e / 2 + math.sin(k) * e * rng.uniform(0.2, 0.32)) for k in t]
    a.polygon(ring, fill=250)
    d.polygon(ring, fill=(70, 64, 58))
    for _ in range(200):
        px, py = e / 2 + rng.normal(0, e * 0.1), e / 2 + rng.normal(0, e * 0.07)
        tone = int(rng.uniform(40, 110))
        d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=(tone, tone - 4, tone - 8))
    d.polygon(ring, outline=(14, 14, 16))
    for k in range(5):
        x, y = ring[k * 3]
        pts = _crack_path(rng, x, y, math.atan2(y - e / 2, x - e / 2), e * 0.12, e / 40, 0.6)
        a.line(pts, fill=220, width=max(2, c // 70))
        d.line(pts, fill=(20, 20, 22), width=max(2, c // 70))
    return _shrink(rgb.filter(ImageFilter.SMOOTH), alpha, c)


def _valve(c: int, rng) -> Image.Image:
    """Tapa chica redonda (llave de paso, grifo de incendio): fierro con letras en relieve."""
    rgb, alpha, d, a = _canvas(c)
    e = 2 * c
    r = e * 0.44
    a.ellipse([e / 2 - r, e / 2 - r, e / 2 + r, e / 2 + r], fill=255)
    d.ellipse([e / 2 - r, e / 2 - r, e / 2 + r, e / 2 + r], fill=(58, 56, 54))
    for k in range(-3, 4):
        d.rectangle([e / 2 - r * 0.6, e / 2 + k * r * 0.18, e / 2 + r * 0.6, e / 2 + k * r * 0.18 + r * 0.07], fill=(90, 86, 80))
    return _shrink(rgb, alpha, c)


LANE_WEAR_WIDTH = 2.6  # metros que cubre la cinta de rodadas de una pista
DRAW = {
    "manhole": _manhole, "chamber": _chamber, "grate": _grate, "lid": _lid, "patch": _patch, "trench": _trench, "cracks": _cracks,
    "alligator": _alligator, "lane": _lane, "paint_wear": _paint_wear, "slab": _slab, "oil": _oil, "broken_tiles": _broken_tiles,
    "stain": _stain, "pothole": _pothole, "valve": _valve,
}  # fmt: skip


@functools.lru_cache(maxsize=None)
def atlas(size: int = 1024) -> bytes:
    """La lámina completa (PNG con transparencia), siempre igual."""
    c = size // GRID
    sheet = Image.new("RGBA", (size, size), (*ASPHALT, 0))
    for k, (name, (col, row)) in enumerate(CELLS.items()):
        sheet.paste(DRAW[name](c, _rng(400 + k)), (col * c, row * c))
    out = io.BytesIO()
    sheet.save(out, format="PNG", optimize=True)
    return out.getvalue()


def cell_uv(name: str, size: int = 1024) -> tuple[float, float, float, float]:
    """(u0, v0, u1, v1) de un dibujo, medio texel adentro. Las cintas usan todo el alto de la celda."""
    col, row = CELLS[name]
    pad = 0.5 / size if name in STRIPS else 2.0 / size
    return col / GRID + pad, row / GRID + pad, (col + 1) / GRID - pad, (row + 1) / GRID - pad


# ---------------------------------------------------------------- cuánto desgaste
CLASS_WEAR = {
    "motorway": 0.1, "motorway_link": 0.15, "trunk": 0.2, "trunk_link": 0.25, "primary": 0.35, "primary_link": 0.35,
    "secondary": 0.45, "secondary_link": 0.45, "tertiary": 0.5, "tertiary_link": 0.5, "unclassified": 0.6,
    "residential": 0.6, "living_street": 0.55, "service": 0.7, "track": 0.8,
}  # fmt: skip
SMOOTHNESS = {"excellent": 0.03, "good": 0.25, "intermediate": 0.55, "bad": 0.8, "very_bad": 0.92, "horrible": 1.0, "very_horrible": 1.0, "impassable": 1.0}
CONCRETE = {"concrete", "concrete:plates", "concrete:lanes", "cement"}
BUSY = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link"}


def wear_level(tags: dict, highway: str, osm_id: int) -> float:
    """Desgaste de 0 (recién pavimentada) a 1 (destrozada). ``smoothness`` manda si viene; si no, la clase de la
    vía (las autopistas se repavimentan seguido, las calles de barrio no) con un azar fijo por vía."""
    base = CLASS_WEAR.get(highway, 0.55) + (layers._hash01(osm_id, 90) - 0.5) * 0.3
    smooth = SMOOTHNESS.get(str(tags.get("smoothness", "")).strip())
    if smooth is not None:
        base = 0.2 * base + 0.8 * smooth
    return float(np.clip(base, 0.0, 1.0))


def is_concrete(tags: dict) -> bool:
    return str(tags.get("surface", "")).strip() in CONCRETE


# ---------------------------------------------------------------- qué va dónde
@dataclass
class Plan:
    quads: list = field(default_factory=list)  # (x, y, tx, ty, largo, ancho, dibujo, piso, tono)
    ribbons: list = field(default_factory=list)  # (línea, ancho, dibujo, piso, metros por repetición, tono)
    # piso: "road" (calzada) o "walk" (vereda)

    def count(self, name: str) -> int:
        return sum(1 for q in self.quads if q[6] == name) + sum(1 for r in self.ribbons if r[2] == name)


PRIORITY = {"manhole": 3, "grate": 3, "chamber": 2, "valve": 2, "lid": 2, "pothole": 2, "patch": 1, "slab": 9}


def _runs(seed: int, salt: int, length: float, on=(20.0, 60.0), off=(0.0, 15.0)) -> list[tuple[float, float]]:
    """Tramos encendidos a lo largo de ``length`` metros, con pausas: así una cinta no corre pareja de punta a punta."""
    out, d, k = [], 0.0, 0
    while d < length:
        k += 1
        span = on[0] + (on[1] - on[0]) * layers._hash01(seed, salt + 3 * k)
        out.append((d, min(length, d + span)))
        d += span + off[0] + (off[1] - off[0]) * layers._hash01(seed, salt + 3 * k + 1)
    return out


def plan(roads: list, area, carriage, sidewalks, rule: dict | None = None, paint: list | None = None, skip=None) -> Plan:
    """Reparte el desgaste sobre las vías (``streets.Way``) pavimentadas. ``paint`` son los trazos de pintura (para
    gastarlos); ``skip``, los cruces, donde no hay rodadas por pista."""
    rule = rule or {}
    out = Plan()
    worn: list[tuple[LineString, float]] = []
    for w in roads:
        if w.kind != "road" or w.unpaved or w.line is None or w.line.length < 10.0:
            continue
        tags, seed = w.feature.tags, int(w.feature.osm_id)
        wear = wear_level(tags, w.highway, seed)
        worn.append((w.line, wear))
        length, half = w.line.length, w.width / 2
        lanes = max(1, int(w.lanes or 1))
        lane_w = w.width / lanes
        centres = [-half + (i + 0.5) * lane_w for i in range(lanes)]
        h = lambda salt: layers._hash01(seed, salt)  # noqa: E731

        def at(distance: float, lateral: float):
            distance = min(max(distance, 0.0), length)
            p, q = w.line.interpolate(max(0.0, distance - 0.25)), w.line.interpolate(min(length, distance + 0.25))
            tx, ty = q.x - p.x, q.y - p.y
            norm = math.hypot(tx, ty) or 1.0
            tx, ty = tx / norm, ty / norm
            c = w.line.interpolate(distance)
            return c.x - ty * lateral, c.y + tx * lateral, tx, ty

        # Hormigón: losas por pista, con junta transversal cada ``slab_length`` metros.
        if is_concrete(tags):
            slab = float(rule.get("slab_length", 4.5))
            for i, c in enumerate(centres):
                for k, s in enumerate(np.arange(slab / 2, length - slab / 2 + 1e-6, slab)):
                    x, y, tx, ty = at(float(s), c)
                    out.quads.append((x, y, tx, ty, slab, lane_w, "slab", "road", 0.9 + 0.1 * h(700 + 31 * i + k)))

        # Rodadas: una cinta por pista, cortada en tramos y fuera de los cruces.
        if rule.get("wheel_tracks", True) and lane_w >= 2.4 and (w.highway in BUSY or h(80) < 0.4 + 0.5 * wear):
            for i, c in enumerate(centres):
                shifted = w.line.offset_curve(c) if abs(c) > 0.01 else w.line
                if shifted is None or shifted.is_empty or shifted.geom_type != "LineString":
                    continue
                for a, b in _runs(seed, 100 + 50 * i, shifted.length):
                    piece = substring(shifted, a, b)
                    if skip is not None and not skip.is_empty:
                        piece = piece.difference(skip)
                    for part in _parts(piece):
                        if part.length > 6.0:
                            out.ribbons.append((part, min(LANE_WEAR_WIDTH, lane_w - 0.2), "lane", "road", 6.0, 1.0))

        # Zanjas reparadas: de lado a lado o a lo largo, más en vías gastadas.
        for k in range(int(length // 100) + 1):
            if h(200 + k) > 0.12 + 0.3 * wear:
                continue
            d = (k + h(201 + k)) * 100.0
            if d > length - 5.0:
                continue
            if h(202 + k) < 0.5:
                x, y, tx, ty = at(d, 0.0)
                span = w.width - 0.2
                line = LineString([(x + ty * span / 2, y - tx * span / 2), (x - ty * span / 2, y + tx * span / 2)])
                out.ribbons.append((line, 0.8 + 0.5 * h(203 + k), "trench", "road", 4.0, 0.9 + 0.1 * h(204 + k)))
            else:
                lateral = (h(205 + k) - 0.5) * max(0.0, w.width - 1.6)
                run = 8.0 + 30.0 * h(206 + k)
                shifted = w.line.offset_curve(lateral) if abs(lateral) > 0.01 else w.line
                if shifted is not None and shifted.geom_type == "LineString":
                    piece = substring(shifted, d, min(shifted.length, d + run))
                    if piece.length > 3.0:
                        out.ribbons.append((piece, 0.6 + 0.6 * h(207 + k), "trench", "road", 4.0, 0.9 + 0.1 * h(208 + k)))

        # Cosas sueltas en la calzada: tapas, cámaras, parches, grietas, baches y aceite.
        weights = {
            "manhole": 0.2, "chamber": 0.08, "patch": 0.22 * (0.4 + wear), "cracks": 0.3 * wear * (0.5 if w.highway in BUSY else 1.0),
            "alligator": 0.25 * max(0.0, wear - 0.4), "pothole": 0.2 * max(0.0, wear - 0.75), "oil": 0.06,
        }  # fmt: skip
        names, probs = list(weights), np.array(list(weights.values()))
        probs = np.cumsum(probs / probs.sum())
        spacing = 34.0 - 20.0 * wear
        d, k = 6.0 + spacing * h(300), 0
        while d < length - 4.0:
            k += 1
            name = names[int(np.searchsorted(probs, h(301 + 7 * k)))]
            lane = centres[int(h(302 + 7 * k) * lanes) % lanes]
            jitter = (h(303 + 7 * k) - 0.5) * 0.8
            size = 0.7 + 0.7 * h(304 + 7 * k)
            if name == "manhole":
                out.quads.append((*at(d, lane + jitter * 0.5), 0.7, 0.7, name, "road", 0.85 + 0.15 * h(305 + 7 * k)))
            elif name == "chamber":
                out.quads.append((*at(d, lane + jitter), 1.1, 0.8, name, "road", 0.9))
            elif name == "alligator":
                track = lane + (0.85 if h(306 + 7 * k) < 0.5 else -0.85)  # en la rodada, donde se fatiga el asfalto
                out.quads.append((*at(d, track), 3.0 * size, 1.8 * size, name, "road", 1.0))
            elif name == "oil":
                out.quads.append((*at(d, lane), 1.6 * size, 1.1 * size, name, "road", 1.0))
            elif name == "patch":
                out.quads.append((*at(d, lane + jitter), 2.6 * size, 1.7 * size, name, "road", 0.85 + 0.15 * h(305 + 7 * k)))
            elif name == "pothole":
                out.quads.append((*at(d, lane + jitter), 1.0 * size, 0.8 * size, name, "road", 1.0))
            else:
                out.quads.append((*at(d, lane + jitter), 3.2 * size, 3.2 * size, name, "road", 1.0))
            d += spacing * (0.5 + h(307 + 7 * k))

        # Sumideros junto a la solera: cerca de cada esquina y cada tanto a lo largo de la cuadra.
        for name, sign, walk in (("left", 1.0, w.sidewalk_left), ("right", -1.0, w.sidewalk_right)):
            if walk <= 0:
                continue
            edge = w.edge(sign)
            stops = [7.0, length - 7.0] + list(np.arange(7.0 + 40.0 + 25.0 * h(400 + int(sign)), length - 20.0, 45.0 + 20.0 * h(401 + int(sign))))
            for s in stops:
                if 2.0 < s < length - 2.0:
                    out.quads.append((*at(s, sign * (edge - 0.3)), 0.9, 0.45, "grate", "road", 1.0))
            # Vereda: baldosas rotas, manchas, tapas de servicios.
            inner = edge + (w.track_left if sign > 0 else w.track_right)
            if walk < 1.2:
                continue
            step = 22.0 - 10.0 * wear
            d, k = step * h(500 + int(sign)), 0
            while d < length - 2.0:
                k += 1
                pick = h(501 + 5 * k + int(sign))
                lateral = sign * (inner + walk * (0.25 + 0.5 * h(502 + 5 * k + int(sign))))
                if pick < 0.15 + 0.35 * wear:
                    size = 0.8 + 0.8 * h(503 + 5 * k)
                    out.quads.append((*at(d, lateral), 1.4 * size, 1.4 * size, "broken_tiles", "walk", 1.0))
                elif pick < 0.7 + 0.1 * wear:
                    out.quads.append((*at(d, lateral), 1.6, 1.6, "stain", "walk", 1.0))
                elif pick < 0.9:
                    out.quads.append((*at(d, lateral), 0.7, 0.5, "lid", "walk", 0.9 + 0.1 * h(504 + 5 * k)))
                else:
                    out.quads.append((*at(d, lateral), 0.35, 0.35, "valve", "walk", 1.0))
                d += step * (0.6 + 0.8 * h(505 + 5 * k))

    if paint and worn and rule.get("paint_wear", True):
        out.quads += _paint_wear(paint, worn)
    _filter(out, area, carriage, sidewalks, int(rule.get("max_per_hectare", 260)))
    return out


def _parts(geom) -> list[LineString]:
    if geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    return [g for g in getattr(geom, "geoms", []) if g.geom_type == "LineString"]


def _paint_wear(paint: list, worn: list) -> list:
    """Cuadros de pintura gastada sobre los trazos: más y más grandes en las vías gastadas, casi nada en autopistas."""
    polys = [p for p in paint if p is not None and not p.is_empty and p.geom_type == "Polygon"]
    if not polys:
        return []
    tree = shapely.STRtree([line for line, _ in worn])
    centres = shapely.centroid(np.array(polys, dtype=object))
    nearest = tree.nearest(centres)
    boxes = shapely.oriented_envelope(np.array(polys, dtype=object))
    out = []
    for k, (poly, near, env) in enumerate(zip(polys, nearest, boxes)):
        wear = worn[int(near)][1]
        cx, cy = centres[k].x, centres[k].y
        key = int(round(cx * 10)) * 73856093 ^ int(round(cy * 10)) * 19349663
        if layers._hash01(key, 1) > 0.15 + 0.85 * wear:
            continue
        if env is None or env.geom_type != "Polygon":
            continue
        xy = np.asarray(env.exterior.coords)[:4]
        if len(xy) < 4:
            continue
        e1, e2 = xy[1] - xy[0], xy[2] - xy[1]
        (major, minor) = (e1, e2) if np.hypot(*e1) >= np.hypot(*e2) else (e2, e1)
        long_, wide = float(np.hypot(*major)), float(np.hypot(*minor))
        if long_ < 0.05:
            continue
        tx, ty = major / long_
        # Los trazos largos (líneas continuas, pasos de cebra) se gastan por trozos.
        pieces = max(1, int(long_ // 4.0))
        for j in range(pieces):
            if pieces > 1 and layers._hash01(key, 10 + j) > 0.3 + 0.6 * wear:
                continue
            share = min(1.0, 0.35 + 0.65 * wear * layers._hash01(key, 20 + j) + 0.2)
            seg = long_ / pieces
            shift = (j + 0.5) * seg - long_ / 2 + (layers._hash01(key, 30 + j) - 0.5) * seg * (1 - share)
            out.append((cx + tx * shift, cy + ty * shift, float(tx), float(ty), seg * share + 0.1, wide + 0.12, "paint_wear", "road", 1.0))
    return out


def _filter(out: Plan, area, carriage, sidewalks, per_hectare: int) -> None:
    """Deja solo lo que cae en su piso y dentro del mapa, con un tope por cada cuadro de 100 m (lo importante primero)."""
    if not out.quads:
        return
    xy = np.array([[q[0], q[1]] for q in out.quads])
    on_road = np.array([q[7] == "road" for q in out.quads])
    ok = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
    road = carriage.buffer(-0.2) if carriage is not None and not carriage.is_empty else Polygon()
    walk = sidewalks.buffer(-0.3) if sidewalks is not None and not sidewalks.is_empty else Polygon()
    ok &= np.where(on_road, shapely.contains_xy(road, xy[:, 0], xy[:, 1]), shapely.contains_xy(walk, xy[:, 0], xy[:, 1]))
    keep = []
    bins: dict[tuple[int, int], int] = {}
    order = sorted((i for i in range(len(out.quads)) if ok[i]), key=lambda i: -PRIORITY.get(out.quads[i][6], 0))
    for i in order:
        q = out.quads[i]
        if q[6] in ("slab", "paint_wear"):
            keep.append(i)  # las losas son la superficie y la pintura gastada sigue a la pintura: no cuentan
            continue
        key = (int(q[0] // 100.0), int(q[1] // 100.0))
        if bins.get(key, 0) < per_hectare:
            bins[key] = bins.get(key, 0) + 1
            keep.append(i)
    out.quads = [out.quads[i] for i in sorted(keep)]
    out.ribbons = [r for r in out.ribbons if r[0].intersects(area)]


# ---------------------------------------------------------------- malla
def build(mesh, out: Plan, hf, road_z: float, walk_z: float, size: int = 1024, step: float = 3.0) -> int:
    """Apoya cada cuadro y cada cinta en el terreno, subdividida cada ``step`` metros para que siga sus lomas.
    Se agregan por capa, de abajo hacia arriba, porque con transparencia manda el orden de dibujo. Devuelve los triángulos."""
    before = mesh.triangle_count
    floor = {"road": road_z, "walk": walk_z}
    for name in ORDER:
        u0, v0, u1, v1 = cell_uv(name, size)
        for x, y, tx, ty, long_, wide, kind, base, tone in (q for q in out.quads if q[6] == name):
            na, nc = max(1, math.ceil(long_ / step)), max(1, math.ceil(wide / step))
            a, c = np.meshgrid(np.linspace(-0.5, 0.5, na + 1), np.linspace(-0.5, 0.5, nc + 1), indexing="ij")
            a, c = a.ravel(), c.ravel()
            px = x + tx * a * long_ - ty * c * wide
            py = y + ty * a * long_ + tx * c * wide
            z = hf.sample(px, py) + floor[base] + LIFT[name]
            uv = np.column_stack([u0 + (c + 0.5) * (u1 - u0), v0 + (a + 0.5) * (v1 - v0)])
            mesh.add(np.column_stack([px, py, z]), layers.UP, _grid(na, nc), uv, [tone, tone, tone])
        for line, wide, kind, base, period, tone in (r for r in out.ribbons if r[2] == name):
            _ribbon(mesh, line, wide, period, (u0, v0, u1, v1), hf, floor[base] + LIFT[name], tone, step)
    return mesh.triangle_count - before


def _grid(na: int, nc: int) -> np.ndarray:
    idx = []
    for i in range(na):
        for j in range(nc):
            p = i * (nc + 1) + j
            q = p + nc + 1
            idx += [p, q, q + 1, p, q + 1, p + 1]
    return np.array(idx, dtype=np.uint32)


def _ribbon(mesh, line: LineString, wide: float, period: float, uv, hf, lift: float, tone: float, step: float) -> None:
    """Cinta a lo largo de ``line``: cada ``period`` metros recorre la celda una vez, así el dibujo se repite sin costura."""
    u0, v0, u1, v1 = uv
    length = line.length
    for a in np.arange(0.0, length, period):
        b = min(length, a + period)
        if b - a < 0.2:
            continue
        s = np.linspace(a, b, max(2, math.ceil((b - a) / step) + 1))
        pts = np.array([line.interpolate(float(v)).coords[0] for v in s])
        ahead = np.array([line.interpolate(float(min(length, v + 0.3))).coords[0] for v in s])
        back = np.array([line.interpolate(float(max(0.0, v - 0.3))).coords[0] for v in s])
        t = ahead - back
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
        nrm = np.column_stack([-t[:, 1], t[:, 0]]) * (wide / 2)
        left, right = pts + nrm, pts - nrm
        xy = np.empty((2 * len(s), 2))
        xy[0::2], xy[1::2] = left, right
        z = hf.sample(xy[:, 0], xy[:, 1]) + lift
        v = v0 + (s - a) / period * (v1 - v0)
        uvs = np.empty((2 * len(s), 2))
        uvs[0::2, 0], uvs[1::2, 0] = u0, u1
        uvs[0::2, 1], uvs[1::2, 1] = v, v
        idx = []
        for k in range(len(s) - 1):
            p = 2 * k
            idx += [p, p + 1, p + 3, p, p + 3, p + 2]
        mesh.add(np.column_stack([xy, z]), layers.UP, idx, uvs, [tone, tone, tone])
