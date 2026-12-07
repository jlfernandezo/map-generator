"""Desgaste del pavimento: parches, zanjas, grietas, rodadas, tapas, sumideros, pintura gastada y losas.

Todo va en una malla fina apoyada uno a tres centímetros sobre la calzada o la vereda, con un único material
semitransparente cuya textura es una lámina de 4 × 5 dibujos (``atlas``). Lo que se pone y cuánto sale de las
etiquetas de OSM cuando existen (``surface``, ``smoothness``, ``highway``, ``lanes``) y, si no, de un azar fijo
por ``osm_id``: la misma calle siempre se ve igual.

- ``wear_level``: cuán gastada está una vía (0 nueva, 1 destrozada).
- ``plan``: qué va dónde (cuadros sueltos y cintas a lo largo de la vía), con tope por hectárea.
- ``build``: lo apoya en el terreno y lo agrega a una malla.

La historia del asfalto: cortes de servicio (agua, gas, alcantarillado) desde la solera, más en calles de barrio y
viejas; grietas selladas con alquitrán a lo largo de las juntas entre pistas, junto a la solera y de lado a lado;
tapas del colector en el eje cada 60 a 100 m; huellas oscuras en la línea de rodado de cada pista, más marcadas
donde se frena; goteo de aceite donde los autos esperan (líneas de detención, paraderos y estacionamientos); y
pintura gastada donde la pisan las ruedas.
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
# Celda (columna, fila) de cada dibujo en la lámina de 4 columnas × 5 filas. Las marcadas en ``STRIPS`` se repiten sin costura
# a lo largo (eje v): se usan en cintas que siguen la vía.
CELLS = {
    "manhole": (0, 0), "chamber": (1, 0), "grate": (2, 0), "lid": (3, 0),
    "patch": (0, 1), "trench": (1, 1), "cracks": (2, 1), "alligator": (3, 1),
    "lane": (0, 2), "paint_wear": (1, 2), "slab": (2, 2), "oil": (3, 2),
    "broken_tiles": (0, 3), "stain": (1, 3), "pothole": (2, 3), "valve": (3, 3),
    "seal": (0, 4), "skid": (1, 4), "cut": (2, 4), "drip": (3, 4),
}  # fmt: skip
STRIPS = {"trench", "lane", "paint_wear", "seal", "skid"}
GRID = 4  # columnas
ROWS = 5  # filas: la lámina mide ``size`` de ancho y ``size * ROWS / GRID`` de alto
ASPHALT = (64, 64, 66)  # color medio del asfalto: lo que tapa la pintura gastada

# Altura sobre el piso de cada capa (metros). La pintura va a 2 cm: lo de abajo queda bajo las líneas y lo de
# arriba (tapas y pintura gastada) sobre ellas. Se dibujan en este orden, de abajo hacia arriba.
LIFT = {
    "slab": 0.008, "patch": 0.011, "trench": 0.012, "cracks": 0.014, "alligator": 0.014, "pothole": 0.015,
    "lane": 0.016, "oil": 0.017, "manhole": 0.024, "chamber": 0.024, "grate": 0.024, "valve": 0.024,
    "paint_wear": 0.03, "broken_tiles": 0.01, "stain": 0.011, "lid": 0.012,
    "cut": 0.0115, "seal": 0.0145, "skid": 0.0165, "drip": 0.0175,
}  # fmt: skip
ORDER = sorted(LIFT, key=LIFT.get)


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
    """Desgaste de una pista, repetible a lo largo: mancha de aceite al centro y dos huellas oscuras de goma y polvo.

    La cinta mide ``LANE_WEAR_WIDTH`` metros: las rodadas quedan a 0,85 m del centro."""
    e = 2 * c
    u = (np.arange(e)[None, :] + 0.5) / e
    n = _noise(rng, e, 5, 4)
    blot = np.clip(_noise(rng, e, 4, 8) * 1.3, -1, 1)
    oil = np.exp(-(((u - 0.5) / 0.075) ** 2)) * np.clip(0.55 + 0.45 * n + 0.6 * np.maximum(blot, 0), 0, 1.4)
    track = sum(np.exp(-(((u - k) / 0.06) ** 2)) for k in (0.5 - 0.85 / LANE_WEAR_WIDTH, 0.5 + 0.85 / LANE_WEAR_WIDTH))
    track = track * np.clip(0.75 + 0.35 * n, 0, 1)
    oil_a, track_a = 120 * oil, 62 * track
    alpha = oil_a + track_a
    tone = (oil_a * 18 + track_a * 30) / np.maximum(alpha, 1e-6)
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


def _periodic(rng, e: int, waves: int = 4) -> np.ndarray:
    """Curva suave en [-1, 1] a lo largo de ``e`` píxeles que empalma consigo misma (para las cintas)."""
    t = np.arange(e) / e * 2 * math.pi
    out = sum(rng.uniform(0.3, 1.0) / k * np.sin(k * t + rng.uniform(0, 2 * math.pi)) for k in range(1, waves + 1))
    return out / max(1e-9, float(np.abs(out).max()))


def _seal(c: int, rng) -> Image.Image:
    """Grieta sellada con alquitrán, repetible a lo largo: una línea negra y brillante que serpentea, de ancho
    disparejo (el sello se desborda), con una grieta fina abierta que a ratos se separa de ella."""
    e = 2 * c
    u = (np.arange(e)[None, :] + 0.5) / e
    centre = 0.5 + 0.2 * _periodic(rng, e, 5)[:, None]
    width = 0.11 + 0.05 * _periodic(rng, e, 3)[:, None]
    line = np.clip(1.0 - np.abs(u - centre) / width, 0, 1) ** 0.35
    branch = 0.5 - 0.3 * _periodic(rng, e, 4)[:, None]
    hair = np.clip(1.0 - np.abs(u - branch) / 0.025, 0, 1) * np.clip(_periodic(rng, e, 2)[:, None] * 2.0, 0, 1)
    alpha = np.maximum(line * 160, hair * 120)  # de cerca, un sello muy negro parece una raya pintada
    tone = np.where(line * 160 >= hair * 120, 20.0, 30.0)
    return _rgba(np.dstack([tone, tone, tone + 2]), alpha).resize((c, c), Image.LANCZOS)


def _skid(c: int, rng) -> Image.Image:
    """Donde se frena y se espera: dos huellas negras de goma, con rayas a lo largo, y goteo al centro."""
    e = 2 * c
    u = (np.arange(e)[None, :] + 0.5) / e
    streak = np.interp(np.arange(e), np.linspace(0, e, 33), np.r_[rng.uniform(0.3, 1.0, 32), 0])  # rayas por columna
    streak = np.broadcast_to(streak[None, :], (e, e)) * (0.75 + 0.25 * _periodic(rng, e, 3)[:, None])
    tracks = sum(np.exp(-(((u - k) / 0.07) ** 2)) for k in (0.5 - 0.85 / LANE_WEAR_WIDTH, 0.5 + 0.85 / LANE_WEAR_WIDTH))
    oil = np.exp(-(((u - 0.5) / 0.09) ** 2)) * np.clip(0.4 + 0.6 * _noise(rng, e, 4, 4), 0, 1)
    alpha = np.clip(tracks * streak * 120 + oil * 110, 0, 200)
    return _rgba(np.dstack([np.full((e, e), 14.0)] * 3), alpha).resize((c, c), Image.LANCZOS)


def _cut(c: int, rng) -> Image.Image:
    """Corte de servicio: rectángulo aserrado de asfalto más nuevo, de bordes rectos y junta sellada."""
    e = 2 * c
    n = _noise(rng, e, 4, 8)
    tone = 50 + 7 * n + rng.normal(0, 6, (e, e))
    rgb = np.dstack([tone, tone, tone + 2])
    alpha = np.zeros((e, e))
    m, j = int(e * 0.04), max(4, e // 60)
    alpha[m:-m, m:-m] = 228
    rim = np.zeros((e, e), bool)
    rim[m : m + j, m:-m] = rim[-m - j : -m, m:-m] = rim[m:-m, m : m + j] = rim[m:-m, -m - j : -m] = True
    rgb[rim], alpha[rim] = 18, 250
    return _rgba(rgb, alpha).resize((c, c), Image.LANCZOS)


def _drip(c: int, rng) -> Image.Image:
    """Goteo de un auto detenido: manchas chicas y una más grande, oscuras, donde queda el motor."""
    e = 2 * c
    yy, xx = np.mgrid[0:e, 0:e] / e
    n = _noise(rng, e, 4, 8)
    alpha = np.clip(1.0 - np.hypot((xx - 0.5) / 0.3, (yy - 0.45) / 0.22) + 0.3 * n, 0, 1) ** 0.8 * 165
    for x, y, r in zip(rng.normal(0.5, 0.12, 26), rng.normal(0.5, 0.18, 26), rng.uniform(0.015, 0.05, 26)):
        spot = np.clip(1.0 - np.hypot(xx - x, yy - y) / r, 0, 1) ** 0.5 * 190
        alpha = np.maximum(alpha, spot)
    alpha *= np.clip(np.minimum.reduce([xx, 1 - xx, yy, 1 - yy]) / 0.05, 0, 1)
    return _rgba(np.dstack([np.full((e, e), 12.0), np.full((e, e), 12.0), np.full((e, e), 14.0)]), alpha).resize((c, c), Image.LANCZOS)


LANE_WEAR_WIDTH = 2.6  # metros que cubre la cinta de rodadas de una pista
DRAW = {
    "manhole": _manhole, "chamber": _chamber, "grate": _grate, "lid": _lid, "patch": _patch, "trench": _trench, "cracks": _cracks,
    "alligator": _alligator, "lane": _lane, "paint_wear": _paint_wear, "slab": _slab, "oil": _oil, "broken_tiles": _broken_tiles,
    "stain": _stain, "pothole": _pothole, "valve": _valve, "seal": _seal, "skid": _skid, "cut": _cut, "drip": _drip,
}  # fmt: skip


@functools.lru_cache(maxsize=None)
def atlas(size: int = 1024) -> bytes:
    """La lámina completa (PNG con transparencia), siempre igual."""
    c = size // GRID
    sheet = Image.new("RGBA", (size, c * ROWS), (*ASPHALT, 0))
    for k, (name, (col, row)) in enumerate(CELLS.items()):
        sheet.paste(DRAW[name](c, _rng(400 + k)), (col * c, row * c))
    out = io.BytesIO()
    sheet.save(out, format="PNG", optimize=True)
    return out.getvalue()


def cell_uv(name: str, size: int = 1024) -> tuple[float, float, float, float]:
    """(u0, v0, u1, v1) de un dibujo, medio texel adentro. Las cintas usan todo el alto de la celda."""
    col, row = CELLS[name]
    pad = 0.5 / size if name in STRIPS else 2.0 / size
    vpad = pad * GRID / ROWS
    return col / GRID + pad, row / ROWS + vpad, (col + 1) / GRID - pad, (row + 1) / ROWS - vpad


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


PRIORITY = {"manhole": 3, "grate": 3, "chamber": 2, "valve": 2, "lid": 2, "pothole": 2, "patch": 1, "cut": 1, "drip": 1, "slab": 9}

# Cuánto se ha roto una calle para tender o arreglar servicios (agua, gas, alcantarillado, electricidad): las de
# barrio, con una conexión por casa, mucho; las grandes, que se repavimentan entera, poco.
CUTS = {
    "residential": 1.0, "living_street": 0.9, "unclassified": 0.8, "tertiary": 0.6, "tertiary_link": 0.4, "service": 0.5,
    "secondary": 0.35, "secondary_link": 0.25, "primary": 0.2, "primary_link": 0.15, "trunk": 0.05,
}  # fmt: skip
# Superficies de bloques (adoquín, piedra): no tienen parches de asfalto ni grietas selladas.
BLOCKS = {"paving_stones", "sett", "cobblestone", "unhewn_cobblestone", "bricks", "grass_paver"}
UNPAVED = {"unpaved", "gravel", "fine_gravel", "dirt", "earth", "grass", "ground", "sand", "mud", "compacted", "pebblestone", "woodchips"}
WHEEL = 0.85  # metros del centro de la pista a cada línea de rodado


def _runs(seed: int, salt: int, length: float, on=(20.0, 60.0), off=(0.0, 15.0)) -> list[tuple[float, float]]:
    """Tramos encendidos a lo largo de ``length`` metros, con pausas: así una cinta no corre pareja de punta a punta."""
    out, d, k = [], 0.0, 0
    while d < length:
        k += 1
        span = on[0] + (on[1] - on[0]) * layers._hash01(seed, salt + 3 * k)
        out.append((d, min(length, d + span)))
        d += span + off[0] + (off[1] - off[0]) * layers._hash01(seed, salt + 3 * k + 1)
    return out


def plan(
    roads: list, area, carriage, sidewalks, rule: dict | None = None, paint: list | None = None, skip=None,
    waits: list | None = None, bus_stops: list | None = None, lots: list | None = None, driving_right: bool = True,
) -> Plan:
    """Reparte el desgaste sobre las vías (``streets.Way``) pavimentadas. ``paint`` son los trazos de pintura (para
    gastarlos); ``skip``, los cruces, donde no hay rodadas por pista. ``waits`` son los lugares donde los autos se
    detienen ante una línea de detención: ``(vía, distancia, sentido, desde, hasta)`` con la franja de la calzada
    (metros a la izquierda del eje) que cubre la línea. ``bus_stops`` son puntos de paraderos y ``lots``, polígonos
    de estacionamientos (``amenity=parking``) con sus etiquetas: ``(polígono, etiquetas, osm_id)``."""
    rule = rule or {}
    out = Plan()
    worn: list[tuple[LineString, float]] = []
    wheels: list[LineString] = []  # líneas de rodado: ahí se gasta la pintura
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
        at = _frame(w, length)

        # Hormigón: losas por pista, con junta transversal cada ``slab_length`` metros.
        if is_concrete(tags):
            slab = float(rule.get("slab_length", 4.5))
            for i, c in enumerate(centres):
                for k, s in enumerate(np.arange(slab / 2, length - slab / 2 + 1e-6, slab)):
                    x, y, tx, ty = at(float(s), c)
                    out.quads.append((x, y, tx, ty, slab, lane_w, "slab", "road", 0.9 + 0.1 * h(700 + 31 * i + k)))

        for c in centres:
            for side in (-WHEEL, WHEEL):
                shifted = w.line.offset_curve(c + side)
                if shifted is not None and shifted.geom_type == "LineString" and not shifted.is_empty:
                    wheels.append(shifted)
        blocks = str(tags.get("surface", "")).strip() in BLOCKS
        history = rule.get("history", True) and not blocks

        # Rodadas: una cinta por pista con sus huellas oscuras, cortada en tramos y fuera de los cruces. Toda vía con
        # tránsito las tiene; los pasajes y caminos de servicio, a veces.
        quiet = w.highway in ("service", "track", "living_street")
        if rule.get("wheel_tracks", True) and lane_w >= 2.4 and (not quiet or h(80) < 0.4 + 0.5 * wear):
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

        if history:
            _history(out, w, wear, centres, lane_w, at, h, skip, is_concrete(tags))

        # Cosas sueltas en la calzada: tapas, cámaras, parches, grietas, baches y aceite.
        weights = {
            "manhole": 0.1, "chamber": 0.08, "patch": 0.22 * (0.4 + wear) * (0.6 + 0.8 * CUTS.get(w.highway, 0.3)) * (0 if blocks else 1), "cracks": 0.3 * wear * (0.5 if w.highway in BUSY else 1.0),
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

    if rule.get("history", True):
        by_id = {id(w): w for w in roads}
        for item in waits or []:
            if id(item[0]) in by_id:
                _queue(out, *item)
        _bus_stops(out, [w for w in roads if w.kind == "road" and not w.unpaved and w.line is not None], bus_stops or [], driving_right)
        lot_floor = _lots(out, lots or [], carriage)
    else:
        lot_floor = Polygon()
    if paint and worn and rule.get("paint_wear", True):
        out.quads += _paint_wear(paint, worn, wheels)
    _filter(out, area, carriage, sidewalks, int(rule.get("max_per_hectare", 260)), lot_floor)
    return out


def _frame(w, length: float):
    """``at(distancia, lateral)`` de una vía: punto a ``lateral`` metros a la izquierda del eje y su rumbo."""

    def at(distance: float, lateral: float):
        distance = min(max(distance, 0.0), length)
        p, q = w.line.interpolate(max(0.0, distance - 0.25)), w.line.interpolate(min(length, distance + 0.25))
        tx, ty = q.x - p.x, q.y - p.y
        norm = math.hypot(tx, ty) or 1.0
        tx, ty = tx / norm, ty / norm
        c = w.line.interpolate(distance)
        return c.x - ty * lateral, c.y + tx * lateral, tx, ty

    return at


def _history(out: Plan, w, wear: float, centres: list, lane_w: float, at, h, skip, concrete: bool) -> None:
    """Lo que deja el tiempo en una calzada de asfalto: cortes de servicio, grietas selladas y el colector."""
    length, half = w.line.length, w.width / 2
    cuts = CUTS.get(w.highway, 0.3)
    # Cortes de servicio: de la solera hacia el centro, uno cada pocas casas; más en calles viejas y de barrio.
    for sign, walk in ((1.0, w.sidewalk_left), (-1.0, w.sidewalk_right)):
        if walk <= 0 and w.highway not in ("residential", "living_street", "unclassified"):
            continue
        step = 9.0 + 6.0 * h(900 + int(sign))
        for k, d in enumerate(np.arange(step * h(901 + int(sign)) + 4.0, length - 4.0, step)):
            if h(910 + 13 * k + int(sign)) > cuts * (0.25 + 0.6 * wear):
                continue
            reach = min(half - 0.3, 1.2 + (half - 1.2) * h(911 + 13 * k + int(sign)))
            if reach < 1.0:
                continue
            wide = 0.7 + 0.7 * h(912 + 13 * k + int(sign))
            x, y, tx, ty = at(float(d), sign * (w.edge(sign) - 0.15 - reach / 2))
            # Cuadro a lo ancho de la calzada: el largo del dibujo va de la solera al centro.
            out.quads.append((x, y, -ty, tx, reach, wide, "cut", "road", 0.82 + 0.25 * h(913 + 13 * k + int(sign))))
    if concrete:
        return  # el hormigón ya tiene sus juntas: las losas
    # Grietas selladas: a lo largo de las juntas entre pistas y junto a la solera, y de lado a lado (por el frío).
    sealed = 0.15 + 0.75 * wear
    lines = [-half + i * lane_w for i in range(1, len(centres))] + [half - 0.35, -half + 0.35]
    for i, lateral in enumerate(lines):
        if h(950 + i) > sealed:
            continue
        shifted = w.line.offset_curve(lateral) if abs(lateral) > 0.01 else w.line
        if shifted is None or shifted.is_empty or shifted.geom_type != "LineString":
            continue
        for a, b in _runs(int(w.feature.osm_id), 960 + 40 * i, shifted.length, on=(8.0, 40.0), off=(4.0, 30.0)):
            piece = substring(shifted, a, b)
            if skip is not None and not skip.is_empty:
                piece = piece.difference(skip)
            for part in _parts(piece):
                if part.length > 2.0:
                    out.ribbons.append((part, 0.32, "seal", "road", 2.5, 1.0))
    gap = 30.0 - 18.0 * wear
    for k, d in enumerate(np.arange(gap * h(990), length - 2.0, gap)):
        d = float(d) + (h(991 + 3 * k) - 0.5) * gap * 0.6
        if not 2.0 < d < length - 2.0 or h(992 + 3 * k) > sealed:
            continue
        x, y, tx, ty = at(d, 0.0)
        bend = (h(993 + 3 * k) - 0.5) * 0.25  # no del todo perpendicular
        nx, ny = -ty + tx * bend, tx + ty * bend
        norm = math.hypot(nx, ny)
        span = w.width / 2 - 0.3
        line = LineString([(x - nx / norm * span, y - ny / norm * span), (x + nx / norm * span, y + ny / norm * span)])
        out.ribbons.append((line, 0.32, "seal", "road", 2.5, 1.0))
    # Colector de aguas servidas por el eje: una tapa cada 60 a 100 m, la primera cerca del cruce.
    if w.highway not in ("motorway", "motorway_link", "trunk", "trunk_link", "service", "track"):
        spacing = 60.0 + 40.0 * h(980)
        for k, d in enumerate(np.arange(5.0 + 10.0 * h(981), length - 3.0, spacing)):
            lateral = 0.0 if len(centres) % 2 == 0 else lane_w / 2  # en una pista con número impar, fuera de la línea
            out.quads.append((*at(float(d), lateral + (h(982 + k) - 0.5) * 0.4), 0.7, 0.7, "manhole", "road", 0.85 + 0.15 * h(983 + k)))


def _lanes_between(w, low: float, high: float) -> list[float]:
    """Centros de las pistas (metros a la izquierda del eje) que caen entre ``low`` y ``high``."""
    lanes = max(1, int(w.lanes or 1))
    lane_w = w.width / lanes
    centres = [-w.width / 2 + (i + 0.5) * lane_w for i in range(lanes)]
    inside = [c for c in centres if low - 0.1 <= c <= high + 0.1]
    if not inside and high - low > 1.5:
        inside = [(low + high) / 2]
    return inside


def _queue(out: Plan, w, s: float, direction: int, low: float, high: float) -> None:
    """Autos que esperan ante una línea de detención: goteo bajo cada motor y huellas negras al frenar."""
    if w.unpaved or w.line is None:
        return
    length = w.line.length
    at = _frame(w, length)
    seed = int(w.feature.osm_id) * 7 + (1 if direction > 0 else 0) + int(s)
    cars = 4 if w.highway in BUSY else 2
    for i, c in enumerate(_lanes_between(w, low, high)):
        for k in range(cars):
            d = s - direction * (1.8 + 6.2 * k + 0.6 * layers._hash01(seed, 10 * i + k))
            # El primer puesto, junto a la línea, se ocupa en cada luz roja: siempre tiene goteo.
            if 1.0 < d < length - 1.0 and (k == 0 or layers._hash01(seed, 50 + 10 * i + k) < 0.9 - 0.15 * k):
                x, y, tx, ty = at(d, c + (layers._hash01(seed, 70 + 10 * i + k) - 0.5) * 0.4)
                size = 0.8 + 0.5 * layers._hash01(seed, 90 + 10 * i + k)
                out.quads.append((x, y, tx, ty, 1.4 * size, 1.0 * size, "drip", "road", 1.0))
        a, b = sorted((s, s - direction * min(18.0 + 6.0 * cars, length)))
        a, b = max(0.0, a), min(length, b)
        if b - a < 4.0:
            continue
        shifted = w.line.offset_curve(c) if abs(c) > 0.01 else w.line
        if shifted is not None and shifted.geom_type == "LineString" and not shifted.is_empty:
            piece = substring(shifted, a, b)
            if piece.geom_type == "LineString" and piece.length > 3.0:
                out.ribbons.append((piece, min(LANE_WEAR_WIDTH, w.width / max(1, int(w.lanes or 1)) - 0.2), "skid", "road", 5.0, 1.0))


def _bus_stops(out: Plan, roads: list, stops: list, driving_right: bool) -> None:
    """Paradero: el bus se detiene junto a la solera; goteo y huellas negras en la pista de la orilla."""
    if not roads or not stops:
        return
    tree = shapely.STRtree([w.line for w in roads])
    for p in stops:
        hits = [roads[int(i)] for i in tree.query(p.buffer(14.0), predicate="intersects")]
        if not hits:
            continue
        w = min(hits, key=lambda r: r.line.distance(p))
        length = w.line.length
        if w.line.distance(p) > w.width / 2 + 10.0 or length < 15.0:
            continue
        s = w.line.project(p)
        at = _frame(w, length)
        cx, cy, tx, ty = at(s, 0.0)
        sign = 1.0 if (p.x - cx) * -ty + (p.y - cy) * tx > 0 else -1.0  # lado del paradero
        if w.oneway:
            direction = 1
        else:
            direction = 1 if (sign < 0) == driving_right else -1  # el lado por el que se conduce en ese sentido
        lanes = max(1, int(w.lanes or 1))
        lane = sign * (w.width / 2 - w.width / lanes / 2)
        seed = int(w.feature.osm_id) * 13 + int(s)
        # El bus para con la puerta delantera junto al poste: el motor queda atrás.
        for k in range(3):
            d = s - direction * (2.0 + 4.0 * k + 1.5 * layers._hash01(seed, k))
            if 1.0 < d < length - 1.0:
                x, y, tx2, ty2 = at(d, lane + (layers._hash01(seed, 10 + k) - 0.5) * 0.5)
                out.quads.append((x, y, tx2, ty2, 1.6, 1.1, "drip", "road", 1.0))
        a, b = sorted((s + direction * 3.0, s - direction * 22.0))
        a, b = max(0.0, a), min(length, b)
        shifted = w.line.offset_curve(lane) if abs(lane) > 0.01 else w.line
        if b - a > 4.0 and shifted is not None and shifted.geom_type == "LineString" and not shifted.is_empty:
            piece = substring(shifted, a, min(b, shifted.length))
            if piece.geom_type == "LineString" and piece.length > 3.0:
                out.ribbons.append((piece, min(LANE_WEAR_WIDTH, w.width / lanes - 0.2), "skid", "road", 5.0, 1.0))


def _lots(out: Plan, lots: list, carriage) -> Polygon:
    """Estacionamientos pavimentados: goteo en una parte de los puestos, en filas a lo largo del lado mayor.
    Devuelve el piso donde puede ir (los polígonos, sin la calzada)."""
    floors = []
    parts = [(g, tags, osm_id) for poly, tags, osm_id in lots if poly is not None for g in getattr(poly, "geoms", [poly])]
    for poly, tags, osm_id in parts:
        if poly.is_empty or poly.geom_type != "Polygon" or poly.area < 60.0:
            continue
        if str(tags.get("surface", "")).strip() in UNPAVED | BLOCKS or tags.get("parking") in ("underground", "multi-storey", "rooftop"):
            continue
        floors.append(poly)
        env = poly.minimum_rotated_rectangle
        xy = np.asarray(env.exterior.coords)[:4]
        e1, e2 = xy[1] - xy[0], xy[2] - xy[1]
        (major, minor) = (e1, e2) if np.hypot(*e1) >= np.hypot(*e2) else (e2, e1)
        long_, deep = float(np.hypot(*major)), float(np.hypot(*minor))
        if long_ < 5.0 or deep < 5.0:
            continue
        ux, vx = major / long_, minor / deep
        corner = xy[0]  # el rectángulo es xy[0] + a·e1 + b·e2
        seed = int(osm_id)
        rows = np.arange(2.5, deep - 2.4, 5.5 if deep < 16 else 8.0)  # puestos de 5 m a cada lado de un pasillo
        inner = poly.buffer(-1.0)
        n = 0
        for r, depth in enumerate(rows):
            for j, along in enumerate(np.arange(1.25, long_ - 1.2, 2.5)):
                if n >= 120 or layers._hash01(seed, 1000 * r + j) > 0.45:
                    continue
                x, y = corner + ux * along + vx * depth
                if not inner.contains(shapely.Point(x, y)):
                    continue
                size = 0.7 + 0.5 * layers._hash01(seed, 500000 + 1000 * r + j)
                out.quads.append((float(x), float(y), float(vx[0]), float(vx[1]), 1.3 * size, 0.9 * size, "drip", "lot", 0.9 + 0.1 * layers._hash01(seed, 7 + j)))
                n += 1
    if not floors:
        return Polygon()
    floor = shapely.union_all(floors)
    if carriage is not None and not carriage.is_empty:
        floor = floor.difference(carriage.buffer(0.5))
    return floor


def _parts(geom) -> list[LineString]:
    if geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    return [g for g in getattr(geom, "geoms", []) if g.geom_type == "LineString"]


def _paint_wear(paint: list, worn: list, wheels: list | None = None) -> list:
    """Cuadros de pintura gastada sobre los trazos: más y más grandes en las vías gastadas, casi nada en autopistas,
    y sobre todo donde pasan las ruedas (``wheels``, las líneas de rodado de cada pista): ahí se borran los pasos
    de cebra y las líneas de detención."""
    polys = [p for p in paint if p is not None and not p.is_empty and p.geom_type == "Polygon"]
    if not polys:
        return []
    tree = shapely.STRtree([line for line, _ in worn])
    centres = shapely.centroid(np.array(polys, dtype=object))
    nearest = tree.nearest(centres)
    boxes = shapely.oriented_envelope(np.array(polys, dtype=object))
    pieces = []  # (x, y, tx, ty, largo del trozo, ancho, desgaste de la vía, clave, índice, trozos)
    for k, (poly, near, env) in enumerate(zip(polys, nearest, boxes)):
        line, wear = worn[int(near)]
        cx, cy = centres[k].x, centres[k].y
        key = int(round(cx * 10)) * 73856093 ^ int(round(cy * 10)) * 19349663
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
        # Rumbo de la vía: los trazos de lado a lado (líneas de detención) cruzan las rodadas y se gastan en trozos
        # cortos, justo donde pisan las ruedas; los largos (líneas continuas) por trozos de 4 m.
        s = line.project(centres[k])
        p, q = line.interpolate(max(0.0, s - 0.5)), line.interpolate(min(line.length, s + 0.5))
        rx, ry = q.x - p.x, q.y - p.y
        across = abs(tx * rx + ty * ry) < 0.5 * (math.hypot(rx, ry) or 1.0)
        count = max(1, int(long_ // (1.0 if across else 4.0)))
        seg = long_ / count
        for j in range(count):
            shift = (j + 0.5) * seg - long_ / 2
            pieces.append((cx + tx * shift, cy + ty * shift, float(tx), float(ty), seg, wide, wear, key, j, count))
    if not pieces:
        return []
    weight = np.zeros(len(pieces))
    if wheels:
        points = shapely.points([(pc[0], pc[1]) for pc in pieces])
        wheel_tree = shapely.STRtree(wheels)
        closest = wheel_tree.nearest(points)
        gaps = shapely.distance(points, np.array(wheels, dtype=object)[closest])
        weight = np.exp(-((gaps / 0.55) ** 2))  # 1 sobre la línea de rodado, 0 a un metro
    out = []
    for (x, y, tx, ty, seg, wide, wear, key, j, count), on_wheel in zip(pieces, weight):
        if layers._hash01(key, 40 + j) > (0.15 + 0.85 * wear) * (0.4 + 1.0 * on_wheel):
            continue
        share = min(1.0, 0.25 + 0.5 * wear * layers._hash01(key, 20 + j) + 0.45 * on_wheel)
        shift = (layers._hash01(key, 30 + j) - 0.5) * seg * (1 - share)
        out.append((x + tx * shift, y + ty * shift, tx, ty, seg * share + 0.1, wide + 0.12, "paint_wear", "road", 1.0))
    return out


def _filter(out: Plan, area, carriage, sidewalks, per_hectare: int, lots=None) -> None:
    """Deja solo lo que cae en su piso y dentro del mapa, con un tope por cada cuadro de 100 m (lo importante primero)."""
    if not out.quads:
        return
    xy = np.array([[q[0], q[1]] for q in out.quads])
    floor = np.array([q[7] for q in out.quads])
    ok = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
    road = carriage.buffer(-0.2) if carriage is not None and not carriage.is_empty else Polygon()
    walk = sidewalks.buffer(-0.3) if sidewalks is not None and not sidewalks.is_empty else Polygon()
    lot = lots.buffer(-0.5) if lots is not None and not lots.is_empty else Polygon()
    if not walk.is_empty and not lot.is_empty:
        lot = lot.difference(walk)
    inside = {name: shapely.contains_xy(g, xy[:, 0], xy[:, 1]) if (floor == name).any() and not g.is_empty else np.zeros(len(xy), bool) for name, g in (("road", road), ("walk", walk), ("lot", lot))}
    ok &= np.select([floor == "road", floor == "walk", floor == "lot"], [inside["road"], inside["walk"], inside["lot"]], False)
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
def build(mesh, out: Plan, hf, road_z: float, walk_z: float, size: int = 1024, step: float = 3.0, lot_z: float = 0.03) -> int:
    """Apoya cada cuadro y cada cinta en el terreno, subdividida cada ``step`` metros para que siga sus lomas.
    Se agregan por capa, de abajo hacia arriba, porque con transparencia manda el orden de dibujo. Devuelve los triángulos."""
    before = mesh.triangle_count
    floor = {"road": road_z, "walk": walk_z, "lot": lot_z}  # lot: estacionamiento, sobre el suelo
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
