"""Texturas procedurales (fachadas, techos, asfalto). Todas se repiten sin costuras."""

from __future__ import annotations

import functools
import io
import math
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# Cada textura de fachada cubre BAYS x FLOORS módulos (un módulo = una ventana y un piso).
FACADE_BAYS = 4
FACADE_FLOORS = 4
# Franja de muro sin ventanas en el borde izquierdo de cada módulo, como fracción del módulo.
FACADE_MARGIN = 0.2


def _noise(rng: np.random.Generator, size: int, scale: float, octaves: int = 4) -> np.ndarray:
    """Ruido suave y repetible en [-1, 1] * scale."""
    total = np.zeros((size, size))
    amplitude, cells = 1.0, 4
    for _ in range(octaves):
        grid = rng.standard_normal((cells, cells))
        layer = Image.fromarray(grid.astype(np.float32), mode="F")
        # Se envuelve antes de escalar para que el resultado no tenga costuras.
        wrapped = Image.new("F", (cells * 3, cells * 3))
        for i in range(3):
            for j in range(3):
                wrapped.paste(layer, (i * cells, j * cells))
        big = wrapped.resize((size * 3, size * 3), Image.BICUBIC).crop((size, size, size * 2, size * 2))
        total += np.asarray(big) * amplitude
        amplitude *= 0.5
        cells *= 2
    return total / max(1e-6, np.abs(total).max()) * scale


def _encode(arr: np.ndarray, quality: int = 88) -> bytes:
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _facade(size: int, seed: int, style: str) -> bytes:
    rng = np.random.default_rng(seed)
    cell = size // FACADE_BAYS
    img = Image.new("RGB", (size, size), (236, 232, 224))
    draw = ImageDraw.Draw(img)
    if style == "office":
        img.paste((70, 78, 88), (0, 0, size, size))
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            x, y = bay * cell, floor * cell
            if style == "office":
                # Muro cortina: vidrio casi continuo con montantes y antepecho.
                glass = rng.integers(-18, 18)
                top, bottom = y + int(cell * 0.06), y + int(cell * 0.74)
                left, right = x + int(cell * FACADE_MARGIN * 0.5), x + cell - int(cell * 0.04)
                for row in range(top, bottom):
                    t = (row - top) / max(1, bottom - top)
                    shade = (
                        int(96 + glass + 70 * (1 - t)),
                        int(128 + glass + 62 * (1 - t)),
                        int(158 + glass + 50 * (1 - t)),
                    )
                    draw.line([(left, row), (right, row)], fill=shade)
                draw.rectangle([left, bottom, right, y + cell - 1], fill=(88 + glass // 2, 98 + glass // 2, 110 + glass // 2))
                draw.line([(left + (right - left) // 2, top), (left + (right - left) // 2, bottom)], fill=(60, 66, 74), width=max(1, cell // 64))
            else:
                # Ventana con marco, alféizar y cortinas a distinta altura.
                left, right = x + int(cell * (FACADE_MARGIN + 0.06)), x + cell - int(cell * 0.14)
                top, bottom = y + int(cell * 0.2), y + int(cell * 0.72)
                frame = max(2, cell // 40)
                draw.rectangle([left - frame, top - frame, right + frame, bottom + frame], fill=(214, 210, 202))
                dark = int(rng.integers(36, 78))
                draw.rectangle([left, top, right, bottom], fill=(dark, dark + 10, dark + 22))
                if rng.random() < 0.55:
                    drop = top + int((bottom - top) * rng.uniform(0.2, 0.75))
                    tone = int(rng.integers(150, 215))
                    draw.rectangle([left, top, right, drop], fill=(tone, tone - 6, tone - 18))
                draw.line([((left + right) // 2, top), ((left + right) // 2, bottom)], fill=(214, 210, 202), width=frame)
                draw.rectangle([left - frame * 2, bottom + frame, right + frame * 2, bottom + frame * 3], fill=(196, 192, 184))
        # Losa o cornisa entre pisos.
        band = max(2, cell // 32)
        tone = (58, 64, 72) if style == "office" else (208, 204, 196)
        draw.rectangle([0, floor * cell, size, floor * cell + band], fill=tone)
    arr = np.asarray(img.filter(ImageFilter.GaussianBlur(0.6)), dtype=np.float64)
    arr += _noise(rng, size, 9.0)[..., None]
    # Suciedad vertical suave bajo cada losa.
    streak = np.tile(_noise(rng, size, 5.0)[0:1, :], (size, 1))
    arr += streak[..., None]
    return _encode(arr)


def facade_residential(size: int = 1024) -> bytes:
    return _facade(size, 11, "residential")


def facade_office(size: int = 1024) -> bytes:
    return _facade(size, 23, "office")


def facade_industrial(size: int = 512) -> bytes:
    """Panel metálico acanalado, sin ventanas."""
    rng = np.random.default_rng(37)
    xs = np.arange(size)
    ribs = 14.0 * np.sin(xs / size * 2 * np.pi * 32)
    arr = np.full((size, size, 3), 214.0) + ribs[None, :, None]
    arr += _noise(rng, size, 12.0)[..., None]
    seam = size // 2
    arr[seam - 2 : seam + 2] -= 40
    arr[:3] -= 40
    return _encode(arr)


def roof_generic(size: int = 512) -> bytes:
    """Techo plano de grava o membrana, para edificios altos."""
    rng = np.random.default_rng(53)
    arr = np.full((size, size, 3), 150.0)
    arr += _noise(rng, size, 16.0)[..., None]
    arr += rng.normal(0, 7, (size, size))[..., None]
    return _encode(arr)


def asphalt(size: int = 512) -> bytes:
    rng = np.random.default_rng(71)
    arr = np.full((size, size, 3), 62.0)
    arr += _noise(rng, size, 9.0)[..., None]
    arr += rng.normal(0, 6, (size, size))[..., None]
    return _encode(arr)


def pavement(size: int = 512) -> bytes:
    """Baldosas claras para veredas y senderos."""
    rng = np.random.default_rng(89)
    arr = np.full((size, size, 3), 168.0)
    arr += _noise(rng, size, 10.0)[..., None]
    arr += rng.normal(0, 4, (size, size))[..., None]
    step = size // 4
    for k in range(0, size, step):
        arr[k : k + 2, :] -= 26
        arr[:, k : k + 2] -= 26
    return _encode(arr)


def leaves(size: int = 512) -> bytes:
    """Follaje: manchas de hojas claras y oscuras sobre verde profundo."""
    rng = np.random.default_rng(101)
    img = Image.new("RGB", (size * 3, size * 3), (38, 70, 26))
    draw = ImageDraw.Draw(img)
    for _ in range(2600):
        x, y = rng.uniform(0, size, 2)
        w, h = rng.uniform(size / 60, size / 22, 2)
        tone = rng.uniform(0.55, 1.5)
        colour = (int(min(255, 52 * tone + rng.uniform(0, 14))), int(min(255, 96 * tone)), int(min(255, 34 * tone)))
        for ox in (0, size, 2 * size):
            for oy in (0, size, 2 * size):
                draw.ellipse([x + ox - w, y + oy - h, x + ox + w, y + oy + h], fill=colour)
    tile = img.crop((size, size, size * 2, size * 2)).filter(ImageFilter.GaussianBlur(1.1))
    arr = np.asarray(tile, dtype=np.float64) + _noise(rng, size, 10.0)[..., None]
    return _encode(arr)


def bark(size: int = 256) -> bytes:
    """Corteza: vetas verticales."""
    rng = np.random.default_rng(113)
    grain = _noise(rng, size, 1.0, octaves=5)
    stretched = np.asarray(Image.fromarray(grain[:, : size // 8].astype(np.float32), mode="F").resize((size, size), Image.BICUBIC))
    arr = np.full((size, size, 3), 1.0) * np.array([118.0, 96.0, 76.0])
    arr += (stretched.T * 46)[..., None]
    arr += rng.normal(0, 5, (size, size))[..., None]
    return _encode(arr)


def _arch(draw, box, fill):
    """Ventana alta rematada en arco de medio punto."""
    left, top, right, bottom = box
    radius = (right - left) / 2
    draw.rectangle([left, top + radius, right, bottom], fill=fill)
    draw.pieslice([left, top, right, top + 2 * radius], 180, 360, fill=fill)


def facade_monumental(size: int = 1024) -> bytes:
    """Piedra en sillares con ventanas altas en arco: iglesias, palacios, edificios cívicos."""
    rng = np.random.default_rng(131)
    cell = size // FACADE_BAYS
    img = Image.new("RGB", (size, size), (226, 220, 206))
    draw = ImageDraw.Draw(img)
    course = cell // 6
    for row in range(size // course + 1):
        y = row * course
        draw.line([(0, y), (size, y)], fill=(196, 189, 174), width=max(1, cell // 90))
        shift = (row % 2) * cell // 4
        for x in range(-cell, size + cell, cell // 2):
            draw.line([(x + shift, y), (x + shift, y + course)], fill=(200, 193, 178), width=max(1, cell // 110))
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            x, y = bay * cell, floor * cell
            left, right = x + int(cell * (FACADE_MARGIN + 0.14)), x + cell - int(cell * 0.22)
            top, bottom = y + int(cell * 0.16), y + int(cell * 0.8)
            frame = max(3, cell // 28)
            _arch(draw, [left - frame, top - frame, right + frame, bottom + frame], (238, 233, 222))
            dark = int(rng.integers(30, 62))
            _arch(draw, [left, top, right, bottom], (dark, dark + 8, dark + 18))
            draw.line([((left + right) // 2, top), ((left + right) // 2, bottom)], fill=(238, 233, 222), width=max(2, frame // 2))
            draw.line([(left, (top + bottom) // 2), (right, (top + bottom) // 2)], fill=(238, 233, 222), width=max(2, frame // 2))
            draw.rectangle([left - frame * 2, bottom + frame, right + frame * 2, bottom + frame * 3], fill=(206, 199, 184))
        band = max(4, cell // 18)
        draw.rectangle([0, floor * cell, size, floor * cell + band], fill=(240, 235, 224))
        draw.line([(0, floor * cell + band), (size, floor * cell + band)], fill=(176, 168, 152), width=max(1, cell // 80))
    arr = np.asarray(img.filter(ImageFilter.GaussianBlur(0.6)), dtype=np.float64)
    arr += _noise(rng, size, 11.0)[..., None]
    return _encode(arr)


def facade_institutional(size: int = 1024) -> bytes:
    """Franjas continuas de ventanas entre antepechos lisos: hospitales, colegios, universidades."""
    rng = np.random.default_rng(149)
    cell = size // FACADE_BAYS
    img = Image.new("RGB", (size, size), (232, 230, 224))
    draw = ImageDraw.Draw(img)
    for floor in range(FACADE_FLOORS):
        y = floor * cell
        top, bottom = y + int(cell * 0.24), y + int(cell * 0.66)
        for bay in range(FACADE_BAYS):
            x = bay * cell
            left, right = x + int(cell * FACADE_MARGIN * 0.6), x + cell - int(cell * 0.03)
            tone = int(rng.integers(38, 80))
            draw.rectangle([left, top, right, bottom], fill=(tone, tone + 12, tone + 24))
            if rng.random() < 0.4:
                drop = top + int((bottom - top) * rng.uniform(0.3, 0.8))
                light = int(rng.integers(170, 215))
                draw.rectangle([left, top, right, drop], fill=(light, light, light - 8))
            for k in (1, 2):
                mx = left + (right - left) * k // 3
                draw.line([(mx, top), (mx, bottom)], fill=(150, 152, 154), width=max(2, cell // 60))
        draw.rectangle([0, top - max(2, cell // 50), size, top], fill=(190, 188, 182))
        draw.rectangle([0, bottom, size, bottom + max(2, cell // 40)], fill=(190, 188, 182))
    arr = np.asarray(img.filter(ImageFilter.GaussianBlur(0.6)), dtype=np.float64)
    arr += _noise(rng, size, 8.0)[..., None]
    return _encode(arr)


def facade_retail(size: int = 1024) -> bytes:
    """Grandes paneles ciegos con juntas: centros comerciales y supermercados."""
    rng = np.random.default_rng(163)
    cell = size // FACADE_BAYS
    arr = np.full((size, size, 3), 228.0)
    arr += _noise(rng, size, 7.0)[..., None]
    for k in range(0, size, cell):
        arr[:, k : k + max(2, cell // 70)] -= 34
    for k in range(0, size, cell * 2):
        arr[k : k + max(2, cell // 70), :] -= 34
        arr[k + cell - cell // 10 : k + cell, :] -= 12  # franja de remate
    return _encode(arr)


def facade_brick(size: int = 1024) -> bytes:
    """Ladrillo a la vista con ventanas."""
    rng = np.random.default_rng(179)
    cell = size // FACADE_BAYS
    img = Image.new("RGB", (size, size), (214, 206, 198))
    draw = ImageDraw.Draw(img)
    course, length = cell // 14, cell // 5
    for row in range(size // course + 1):
        y = row * course
        for col in range(-1, size // length + 2):
            x = col * length + (row % 2) * length // 2
            tone = rng.uniform(0.86, 1.08)
            draw.rectangle([x + 1, y + 1, x + length - 2, y + course - 2], fill=(int(236 * tone), int(214 * tone), int(200 * tone)))
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            x, y = bay * cell, floor * cell
            left, right = x + int(cell * (FACADE_MARGIN + 0.08)), x + cell - int(cell * 0.16)
            top, bottom = y + int(cell * 0.22), y + int(cell * 0.72)
            frame = max(2, cell // 40)
            draw.rectangle([left - frame, top - frame * 3, right + frame, top - frame], fill=(244, 240, 232))
            dark = int(rng.integers(34, 70))
            draw.rectangle([left, top, right, bottom], fill=(dark, dark + 10, dark + 20))
            draw.rectangle([left, top, right, bottom], outline=(244, 240, 232), width=frame)
            draw.line([((left + right) // 2, top), ((left + right) // 2, bottom)], fill=(244, 240, 232), width=frame)
            draw.rectangle([left - frame * 2, bottom + frame, right + frame * 2, bottom + frame * 3], fill=(244, 240, 232))
    arr = np.asarray(img.filter(ImageFilter.GaussianBlur(0.5)), dtype=np.float64)
    arr += _noise(rng, size, 8.0)[..., None]
    return _encode(arr)


def facade_concrete(size: int = 1024) -> bytes:
    """Hormigón a la vista con marcas de moldaje (tablas horizontales y perforaciones de amarre) y ventanas en franja."""
    rng = np.random.default_rng(193)
    cell = size // FACADE_BAYS
    arr = np.full((size, size, 3), 182.0)
    arr += _noise(rng, size, 9.0)[..., None] * 1.4
    board = max(4, cell // 9)
    for y in range(0, size, board):
        arr[y : y + max(1, board // 10)] -= 16  # junta entre tablas
        arr[y : y + board] += rng.uniform(-6, 6)  # cada tabla deja su tono
    for floor in range(FACADE_FLOORS):
        y = floor * cell
        for bay in range(FACADE_BAYS):
            x = bay * cell
            for fx in (0.2, 0.5, 0.8):
                cx_, cy_ = x + int(cell * fx), y + int(cell * 0.1)
                arr[cy_ - 2 : cy_ + 2, cx_ - 2 : cx_ + 2] -= 45  # perforaciones de amarre
        top, bottom = y + int(cell * 0.3), y + int(cell * 0.72)
        for bay in range(FACADE_BAYS):
            x = bay * cell
            left, right = x + int(cell * 0.06), x + cell - int(cell * 0.06)
            tone = float(rng.integers(32, 66))
            arr[top:bottom, left:right] = (tone, tone + 8, tone + 16)
            arr[top:bottom, right - max(2, cell // 60) : right] = 120.0  # montante metálico
        arr[bottom : bottom + max(3, cell // 40)] -= 22  # sombra del alféizar
        arr[y + int(cell * 0.86) : y + cell, :] -= 8  # chorreado bajo el antepecho
    return _encode(arr)


def facade_metal(size: int = 1024) -> bytes:
    """Revestimiento de paneles metálicos con nervios y ventanas apaisadas: edificios modernos, galpones nuevos."""
    rng = np.random.default_rng(197)
    cell = size // FACADE_BAYS
    arr = np.full((size, size, 3), 168.0)
    arr[..., 2] += 8
    rib = max(3, cell // 16)
    for y in range(0, size, rib):
        arr[y : y + max(1, rib // 3)] += 18  # nervio iluminado
        arr[y + rib // 2 : y + rib // 2 + max(1, rib // 4)] -= 14
    for x in range(0, size, cell * 2):
        arr[:, x : x + max(2, cell // 70)] -= 30  # junta entre paneles
    for floor in range(FACADE_FLOORS):
        y = floor * cell
        top, bottom = y + int(cell * 0.36), y + int(cell * 0.66)
        for bay in range(FACADE_BAYS):
            if (bay + floor) % 3 == 2:
                continue  # paños ciegos alternados
            x = bay * cell
            left, right = x + int(cell * 0.08), x + cell - int(cell * 0.08)
            tone = float(rng.integers(36, 70))
            arr[top:bottom, left:right] = (tone, tone + 10, tone + 22)
            arr[top - 3 : top, left:right] = 210.0
    arr += _noise(rng, size, 5.0)[..., None]
    return _encode(arr)


def facade_wood(size: int = 1024) -> bytes:
    """Tablas verticales de madera, cada una de su tono, con ventanas de marco blanco: casas y edificios de madera."""
    rng = np.random.default_rng(199)
    cell = size // FACADE_BAYS
    arr = np.zeros((size, size, 3))
    plank = max(5, cell // 10)
    for x in range(0, size, plank):
        tone = rng.uniform(0.82, 1.12)
        arr[:, x : x + plank] = (150 * tone, 108 * tone, 74 * tone)
        arr[:, x : x + max(1, plank // 8)] *= 0.62  # junta
    grain = _noise(rng, size, 3.0, octaves=2)
    arr += np.repeat(grain[:, :1], size, axis=1)[..., None] * 0.0 + grain[..., None] * 0.6
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            x, y = bay * cell, floor * cell
            left, right = x + int(cell * 0.28), x + cell - int(cell * 0.28)
            top, bottom = y + int(cell * 0.2), y + int(cell * 0.72)
            frame = max(3, cell // 36)
            arr[top - frame : bottom + frame, left - frame : right + frame] = 236.0
            tone = float(rng.integers(30, 64))
            arr[top:bottom, left:right] = (tone, tone + 8, tone + 18)
            arr[top:bottom, (left + right) // 2 - frame // 2 : (left + right) // 2 + frame // 2] = 236.0
    return _encode(arr)


SHOP_SIGNS = ((38, 84, 60), (150, 40, 36), (36, 62, 120), (226, 214, 180), (48, 48, 52), (196, 138, 40), (110, 50, 96), (230, 232, 230))


@functools.lru_cache(maxsize=None)
def _shopfront(size: int = 1024) -> tuple[bytes, bytes]:
    """Zócalo comercial (textura, luz propia): cuatro vitrinas con letrero, de un piso de alto.

    A lo ancho se repite; a lo alto cubre exactamente el zócalo. El borde izquierdo de cada módulo es machón liso.
    """
    rng = np.random.default_rng(211)
    width, height = size, size // 2
    cell = width // FACADE_BAYS
    img = Image.new("RGB", (width, height), (226, 222, 214))
    glow = Image.new("RGB", (width, height), (0, 0, 0))
    draw, lit = ImageDraw.Draw(img), ImageDraw.Draw(glow)
    signs = rng.permutation(len(SHOP_SIGNS))
    for bay in range(FACADE_BAYS):
        x = bay * cell
        left, right = x + int(cell * 0.09), x + cell - int(cell * 0.02)
        sign = SHOP_SIGNS[int(signs[bay % len(signs)])]
        open_now = bay != 2  # una de cada cuatro está cerrada de noche
        # Letrero: franja de color con un rótulo más claro o más oscuro.
        top, bottom = int(height * 0.07), int(height * 0.25)
        draw.rectangle([left, top, right, bottom], fill=sign)
        ink = (245, 242, 232) if sum(sign) < 420 else (40, 40, 44)
        text_left = left + int((right - left) * rng.uniform(0.12, 0.3))
        text_right = right - int((right - left) * rng.uniform(0.12, 0.3))
        mid = (top + bottom) // 2
        draw.rectangle([text_left, mid - height // 40, text_right, mid + height // 40], fill=ink)
        if open_now:
            lit.rectangle([left, top, right, bottom], fill=tuple(int(c * 0.55) for c in sign))
            lit.rectangle([text_left, mid - height // 40, text_right, mid + height // 40], fill=tuple(int(c * 0.9) for c in ink) if sum(ink) > 400 else (0, 0, 0))
        # Toldo o dintel en sombra, vitrina y zócalo.
        draw.rectangle([left, bottom, right, int(height * 0.29)], fill=(70, 68, 66))
        g_top, g_bottom = int(height * 0.29), int(height * 0.9)
        for row in range(g_top, g_bottom):
            t = (row - g_top) / max(1, g_bottom - g_top)
            draw.line([(left, row), (right, row)], fill=(int(58 + 46 * (1 - t)), int(72 + 50 * (1 - t)), int(88 + 52 * (1 - t))))
        warm = np.array([255.0, rng.uniform(205, 238), rng.uniform(150, 215)]) * rng.uniform(0.8, 1.0)
        if open_now:
            for row in range(g_top, g_bottom):
                t = (row - g_top) / max(1, g_bottom - g_top)
                lit.line([(left, row), (right, row)], fill=tuple(int(c * (1.0 - 0.45 * t)) for c in warm))
        frame = max(2, cell // 64)
        door = left + int((right - left) * (0.62 if bay % 2 else 0.08))
        door_w = int((right - left) * 0.3)
        for mx in (left, right - frame, door, door + door_w, left + (right - left) // 2 if bay % 2 == 0 else left + (right - left) // 3):
            draw.rectangle([mx, g_top, mx + frame, g_bottom], fill=(52, 54, 58))
            lit.rectangle([mx, g_top, mx + frame, g_bottom], fill=(0, 0, 0))
        draw.rectangle([left, g_bottom, right, height], fill=(120, 118, 114))
        draw.rectangle([door + frame, g_bottom, door + door_w, height], fill=(72, 82, 94))  # la puerta llega al suelo
        if open_now:
            lit.rectangle([door + frame, g_bottom, door + door_w, height], fill=tuple(int(c * 0.5) for c in warm))
    draw.rectangle([0, 0, width, int(height * 0.035)], fill=(204, 200, 192))  # cornisa
    arr = np.asarray(img.filter(ImageFilter.GaussianBlur(0.6)), dtype=np.float64)
    arr += np.asarray(Image.fromarray(_noise(rng, size, 6.0).astype(np.float32), mode="F").resize((width, height)))[..., None]
    out = io.BytesIO()
    glow.filter(ImageFilter.GaussianBlur(1.5)).save(out, format="JPEG", quality=85, optimize=True)
    return _encode(arr), out.getvalue()


def facade_shopfront() -> bytes:
    return _shopfront()[0]


def shopfront_glow() -> bytes:
    """Luz propia del zócalo comercial: vitrinas iluminadas desde adentro y letreros encendidos."""
    return _shopfront()[1]


def floodlit(facade: bytes, windows: bytes | None = None, warmth=(1.0, 0.80, 0.52), level: float = 0.36) -> bytes:
    """Luz propia de una fachada iluminada con focos desde abajo (edificios emblemáticos, de noche).

    Los muros toman un tono cálido parejo; el vidrio queda oscuro, salvo las ventanas encendidas de ``windows``.
    """
    arr = np.asarray(Image.open(io.BytesIO(facade)).convert("RGB"), dtype=np.float32)
    r, b = arr[..., 0], arr[..., 2]
    glass = ((arr.mean(axis=-1) < 100) & (b >= r + 4)) | ((b > r + 22) & (b > 110))
    out = arr * np.asarray(warmth, dtype=np.float32) * level
    out[glass] *= 0.15
    if windows is not None:
        out = np.maximum(out, np.asarray(Image.open(io.BytesIO(windows)).convert("RGB").resize(arr.shape[1::-1]), dtype=np.float32))
    buf = io.BytesIO()
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(buf, format="JPEG", quality=85, optimize=True)
    return buf.getvalue()


def concrete(size: int = 512) -> bytes:
    """Hormigón claro con juntas: muelles y losas de aeropuerto."""
    rng = np.random.default_rng(191)
    arr = np.full((size, size, 3), 176.0)
    arr += _noise(rng, size, 12.0)[..., None]
    arr += rng.normal(0, 4, (size, size))[..., None]
    arr[:3] -= 30
    arr[:, :3] -= 30
    return _encode(arr)


# Estilo de fachada -> (textura, ancho de módulo en metros, alto de piso en metros, rugosidad, metalicidad)
FACADE_STYLES = {
    "residential": (facade_residential, 3.4, 3.2, 0.85, 0.0),
    "office": (facade_office, 3.0, 3.6, 0.3, 0.1),
    "industrial": (facade_industrial, 6.0, 4.0, 0.6, 0.2),
    "monumental": (facade_monumental, 4.6, 5.2, 0.9, 0.0),
    "institutional": (facade_institutional, 4.2, 3.6, 0.8, 0.0),
    "retail": (facade_retail, 6.0, 6.0, 0.75, 0.0),
    "brick": (facade_brick, 3.4, 3.2, 0.9, 0.0),
    "concrete": (facade_concrete, 4.0, 3.6, 0.85, 0.0),
    "metal": (facade_metal, 5.0, 4.0, 0.45, 0.4),
    "wood": (facade_wood, 3.0, 3.0, 0.8, 0.0),
}


# ---------------------------------------------------------------- catálogo de suelos
#
# Cada suelo es una baldosa repetible de 512 px, pensada para verse bien entre 0,15 y 0,5 m por píxel.
# ``mapgen.ground`` las combina según el material de cada punto del mapa.

GROUND_BASE = {
    "grass": (98, 128, 64), "forest": (70, 92, 52), "scrub": (128, 126, 86), "farmland": (142, 130, 88),
    "dirt": (150, 124, 98), "sand": (214, 197, 162), "rock": (134, 130, 124), "gravel": (152, 148, 142),
    "paved": (168, 166, 162), "concrete": (178, 177, 172), "snow": (240, 243, 247),
}  # fmt: skip
GROUND_CLASSES = list(GROUND_BASE)


@functools.lru_cache(maxsize=None)
def ground_tile(name: str, size: int = 512) -> np.ndarray:
    """Baldosa repetible (float, 0..255) del suelo ``name``."""
    rng = np.random.default_rng(zlib.crc32(name.encode()))
    base = np.array(GROUND_BASE[name], dtype=np.float32)
    coarse = _noise(rng, size, 1.0, 5)[..., None]
    fine = rng.normal(0, 1, (size, size, 1))
    arr = np.broadcast_to(base, (size, size, 3)).astype(np.float32).copy()
    if name in ("grass", "forest", "scrub"):
        patches = _noise(rng, size, 1.0, 3)[..., None]
        arr += coarse * 13 + fine * 7
        arr += patches * np.array([10, 4, -6], dtype=np.float32)  # manchones más secos o más verdes
        if name == "forest":
            litter = (_noise(rng, size, 1.0, 6)[..., None] > 0.25) * np.array([26, 8, -4], dtype=np.float32)
            arr += litter
        if name == "scrub":
            bushes = (_noise(rng, size, 1.0, 6)[..., None] > 0.3) * np.array([-44, -28, -30], dtype=np.float32)
            arr += bushes
    elif name == "farmland":
        rows = np.sin(np.arange(size) * (2 * np.pi / 8))[None, :, None]
        arr += coarse * 12 + fine * 5 + rows * 9
    elif name in ("dirt", "sand"):
        arr += coarse * (14 if name == "dirt" else 7) + fine * (6 if name == "dirt" else 3)
        if name == "sand":
            arr += np.sin(np.arange(size) * (2 * np.pi / 16) + coarse[..., 0] * 3)[..., None] * 3
    elif name in ("rock", "gravel"):
        arr += coarse * (26 if name == "rock" else 8) + fine * (9 if name == "rock" else 16)
        if name == "rock":
            arr += (np.abs(_noise(rng, size, 1.0, 6)[..., None]) < 0.05) * -34.0  # grietas
    elif name == "paved":
        arr += coarse * 6 + fine * 4
        slab = rng.normal(0, 5, (size // 4, size // 4))
        arr += np.kron(slab, np.ones((4, 4)))[..., None]
        arr[::4, :] -= 14
        arr[:, ::4] -= 14
    elif name == "concrete":
        arr += coarse * 7 + fine * 4
        arr[::32, :] -= 22
        arr[:, ::32] -= 22
    else:  # snow
        arr += coarse * 5 + fine * 1.5
    return np.clip(arr, 0, 255)


# ---------------------------------------------------------------- catálogo de techos
#
# Texturas claras y casi sin color: el color lo pone cada edificio (COLOR_0).


def _roof(kind: str, size: int = 512) -> bytes:
    rng = np.random.default_rng(zlib.crc32(("roof" + kind).encode()))
    arr = np.full((size, size, 3), 226.0)
    arr += _noise(rng, size, 9.0)[..., None]
    rows = np.arange(size)
    if kind == "tiles":
        # Hileras de tejas: una sombra bajo cada hilera y canales a lo largo de la pendiente.
        arr -= ((rows % 32) < 5)[:, None, None] * 46.0
        arr -= (((rows % 32) / 32.0) ** 2)[:, None, None] * 18.0
        arr += np.cos(rows * (2 * np.pi / 16))[None, :, None] * 12.0
        arr += rng.normal(0, 5, (size // 16, size // 16)).repeat(16, 0).repeat(16, 1)[..., None]
    elif kind == "metal":
        arr += np.cos(rows * (2 * np.pi / 16))[None, :, None] * 15.0  # ondas de la plancha
        arr -= ((rows % 128) < 2)[:, None, None] * 30.0  # traslapes
    elif kind == "slate":
        arr -= ((rows % 16) < 2)[:, None, None] * 34.0
        offset = ((rows // 16) % 2) * 16
        cols = (rows[None, :] + offset[:, None]) % 32 < 2
        arr -= cols[..., None] * 26.0
        arr += rng.normal(0, 7, (size // 16, size // 8)).repeat(16, 0).repeat(8, 1)[..., None]
    elif kind in ("membrane", "cool"):
        # Membrana en rollos de 1 m (64 px con 8 m por lámina): traslapes, parches y marcas de agua.
        arr += _noise(rng, size, 40.0)[..., None] * 0.8
        lap = (rows % 64) < 3
        arr -= lap[None, :, None] * 22.0
        arr += ((rows % 64) == 3)[None, :, None] * 10.0
        for _ in range(9):
            x, y, w, h = (int(v) for v in rng.integers([0, 0, 24, 24], [size, size, 90, 70]))
            arr[y : y + h, x : x + w] += rng.uniform(-18, 10)
        if kind == "membrane":
            arr -= 10.0
    elif kind == "pavers":
        # Baldosas de 50 cm (64 px con 4 m por lámina), cada una de un tono, con su junta.
        tone = rng.normal(0, 9, (size // 64, size // 64)).repeat(64, 0).repeat(64, 1)
        arr += tone[..., None]
        joint = ((rows % 64) < 3)[:, None] | ((rows % 64) < 3)[None, :]
        arr -= joint[..., None] * 48.0
        arr += rng.normal(0, 4, (size, size))[..., None]
    elif kind == "green":
        # Sedum: matas verdes con manchas rojizas y secas; el tono lo pone el color del edificio.
        patch = _noise(rng, size, 14.0)
        arr += patch[..., None] * 1.6
        dry = np.clip(_noise(rng, size, 30.0) / 12.0, 0, 1)
        arr[..., 0] += dry * 40.0
        arr[..., 2] -= dry * 20.0
        arr += rng.normal(0, 14, (size, size))[..., None]
    elif kind == "shingles":
        # Tejuela asfáltica de tres lengüetas: hileras de 14 cm (18 px), lengüetas de 33 cm traslapadas a medias.
        row = rows // 18
        offset = (row % 2) * 21
        tab = ((rows[None, :] + offset[:, None]) // 42) + row[:, None] * 97
        tone = np.asarray(rng.normal(0, 6, 64 * 97 + 64))[tab % (64 * 97 + 64)]
        arr += tone[..., None]
        arr -= ((rows % 18) >= 15)[:, None, None] * 40.0  # sombra bajo cada hilera
        arr -= (((rows[None, :] + offset[:, None]) % 42) < 2)[..., None] * 30.0  # corte entre lengüetas
        arr += rng.normal(0, 9, (size, size))[..., None]  # gránulo
    elif kind == "concrete":
        # Losa de hormigón (6 m por lámina): manchas de agua, juntas cada 3 m y alguna grieta.
        arr += _noise(rng, size, 22.0)[..., None]
        joint = ((rows % 256) < 2)[:, None] | ((rows % 256) < 2)[None, :]
        arr -= joint[..., None] * 34.0
        for _ in range(5):
            x, y = (int(v) for v in rng.integers(0, size, 2))
            for _ in range(60):
                arr[y % size, x % size] -= 30.0
                x += int(rng.integers(-1, 2))
                y += 1
        arr += rng.normal(0, 5, (size, size))[..., None]
    elif kind == "thatch":
        # Paja: fibras a lo largo de la pendiente y capas que se traslapan cada 16 cm.
        fibres = rng.normal(0, 1, (size // 8, size)).repeat(8, 0)
        fibres = (fibres + 0.5 * np.roll(fibres, 1, axis=1) + 0.5 * np.roll(fibres, -1, axis=1) + np.roll(fibres, 4, axis=0)) / 3.0
        arr += fibres[..., None] * 18.0
        arr -= (((rows % 20) / 20.0) ** 3)[:, None, None] * 40.0
        arr += _noise(rng, size, 16.0)[..., None]
    elif kind == "glass":
        # Paños de vidrio de 1 x 2 m con su perfil de aluminio; el reflejo lo pone la rugosidad baja.
        arr = np.full((size, size, 3), 178.0) + _noise(rng, size, 14.0)[..., None]
        frame = ((rows % 128) < 5)[None, :] | ((rows % 256) < 5)[:, None]
        arr[frame] = 236.0
    else:  # flat: grava
        arr += rng.normal(0, 8, (size, size))[..., None]
    return _encode(arr)


ROOF_KINDS = ("flat", "tiles", "metal", "slate", "membrane", "cool", "pavers", "green", "shingles", "concrete", "thatch", "glass")
ROOF_SIZES = {"membrane": 8.0, "cool": 8.0, "pavers": 4.0, "green": 6.0, "concrete": 6.0}  # metros por lámina (las demás: 4 m)
ROOF_BRIGHTNESS = 0.76  # brillo medio (lineal) de estas texturas: el color del edificio se divide por él


def roof_texture(kind: str) -> bytes:
    return _roof(kind)


def fence(size: int = 256) -> bytes:
    """Reja de barrotes (PNG con transparencia): cubre 2 m de largo y todo el alto del cierre."""
    alpha = np.zeros((size, size), np.uint8)
    bar = max(2, size // 48)
    for x in range(0, size, size // 16):
        alpha[:, x : x + bar] = 255
    for y in (size // 14, size - size // 5):
        alpha[y : y + bar + 1, :] = 255
    post = max(4, size // 22)
    alpha[:, :post] = 255
    rgba = np.dstack([np.full((size, size, 3), 235, np.uint8), alpha])
    out = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue()


# De noche, según el uso del edificio (su estilo de fachada): qué fracción de ventanas queda encendida y de qué
# luz. En las viviendas, muchas y cálidas; en oficinas, pocas y blancas (limpieza, algún rezagado); en la
# industria casi ninguna.
NIGHT_WINDOWS = {
    "residential": (0.42, "warm"), "brick": (0.38, "warm"), "office": (0.16, "cool"), "industrial": (0.05, "cool"),
    "monumental": (0.12, "warm"), "institutional": (0.22, "cool"), "retail": (0.2, "mixed"),
    "concrete": (0.22, "cool"), "metal": (0.1, "cool"), "wood": (0.4, "warm"),
}


def light_pool(size: int = 128) -> tuple[bytes, bytes]:
    """Charco de luz de un farol en el suelo: (color RGBA blanco cuyo alfa cae del centro al borde, brillo en escala
    de grises con la misma caída). Se tiñe con el color del farol en el material; como es claro, solo aclara el
    suelo, nunca lo oscurece."""
    r = np.hypot(*np.meshgrid(np.linspace(-1, 1, size), np.linspace(-1, 1, size)))
    fall = np.clip(1.0 - r, 0.0, 1.0) ** 1.8
    rgba = np.full((size, size, 4), 255, dtype=np.uint8)
    rgba[..., 3] = (fall * 110).astype(np.uint8)
    glow = np.repeat((fall * 255).astype(np.uint8)[..., None], 3, axis=2)
    out = []
    for arr, fmt in ((rgba, "PNG"), (glow, "JPEG")):
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, format=fmt, **({"quality": 90} if fmt == "JPEG" else {}))
        out.append(buf.getvalue())
    return out[0], out[1]


def window_glow(facade: bytes, seed: int = 0, lit: float = 0.42, light: str = "warm", transmit: bytes | None = None) -> bytes:
    """Mapa de luz propia para una fachada: algunas de sus ventanas encendidas, el resto negro.

    Las ventanas se reconocen en la propia textura (vidrio oscuro o azulado), así sirve para cualquier estilo.
    ``light``: ``warm`` (ampolletas de casa), ``cool`` (tubos de oficina) o ``mixed``. ``transmit`` (PNG gris de
    ``mapgen.facades``) dice cuánta luz de adentro pasa por cada píxel: el cielo raso y la lámpara brillan más que
    los muebles, una cortina brilla suave y una persiana casi nada. Cada ventana encendida tiene su intensidad y su
    tono (de la ampolleta cálida al tubo frío), y en las casas alguna queda en penumbra azulada (la tele).
    """
    img = Image.open(io.BytesIO(facade)).convert("RGB")
    arr = np.asarray(img, dtype=np.float32)
    size = img.size[0]
    if transmit is not None:
        mask = Image.open(io.BytesIO(transmit)).convert("L")
        if mask.size != img.size:
            mask = mask.resize(img.size, Image.BILINEAR)
        through = np.asarray(mask, dtype=np.float32) / 255.0
    else:
        r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
        luminance = arr.mean(axis=-1)
        through = (((luminance < 100) & (b >= r + 4)) | ((b > r + 22) & (b > 110))).astype(np.float32)  # vidrio oscuro, o muro cortina
    rng = np.random.default_rng(1000 + seed)
    out = np.zeros_like(arr)
    cell = size // FACADE_BAYS
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            if rng.random() > lit:
                continue
            cool = light == "cool" or (light == "mixed" and rng.random() < 0.5)
            if cool:
                warm = np.array([rng.uniform(225, 245), rng.uniform(235, 250), 255.0]) * rng.uniform(0.6, 0.95)
            elif light == "warm" and rng.random() < 0.06:
                warm = np.array([rng.uniform(90, 120), rng.uniform(120, 150), rng.uniform(180, 220)])  # solo la tele
            else:
                warm = np.array([255.0, rng.uniform(190, 225), rng.uniform(120, 180)]) * rng.uniform(0.55, 1.0)
            block = (slice(floor * cell, (floor + 1) * cell), slice(bay * cell, (bay + 1) * cell))
            out[block] = warm * through[block][..., None]
    glow = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))
    buf = io.BytesIO()
    glow.save(buf, format="JPEG", quality=85, optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- hojas caladas para las copas
#
# Una lámina de 2 × 2 dibujos con transparencia. Cada tarjeta de una copa muestra uno:
#   (0, 0) ramillete de hojas anchas     (1, 0) ramillete de hojitas finas (acacias, copas livianas)
#   (0, 1) rama de conífera con agujas   (1, 1) hoja de palmera
LEAF_CELLS = {"broad": (0, 0), "fine": (1, 0), "needles": (0, 1), "frond": (1, 1)}
LEAF_GREEN = (50, 92, 34)  # verde medio de las hojas: el color de cada especie lo da el color por vértice


def _leaf(draw_rgb, draw_a, x, y, length, width, angle, colour):
    """Una hoja: lente apuntada, girada ``angle`` radianes, con la base en (x, y)."""
    ts = np.linspace(0.0, 1.0, 7)
    half = width * np.sin(np.pi * ts) ** 0.8 / 2
    outline = np.concatenate([np.column_stack([ts * length, half]), np.column_stack([ts[::-1] * length, -half[::-1]])])
    c, s = math.cos(angle), math.sin(angle)
    pts = [(x + px * c - py * s, y + px * s + py * c) for px, py in outline]
    draw_rgb.polygon(pts, fill=colour)
    draw_a.polygon(pts, fill=255)
    tip = (x + length * c, y + length * s)
    draw_rgb.line([(x, y), tip], fill=tuple(int(v * 1.25) for v in colour), width=1)  # nervio


@functools.lru_cache(maxsize=None)
def leaf_cards(size: int = 768) -> bytes:
    """Lámina de hojas caladas (PNG con transparencia). Ver ``LEAF_CELLS``."""
    rng = np.random.default_rng(131)
    scale = 2  # se dibuja al doble y se reduce, para bordes suaves
    full, cell = size * scale, size * scale // 2
    rgb = Image.new("RGB", (full, full), LEAF_GREEN)
    alpha = Image.new("L", (full, full), 0)
    d_rgb, d_a = ImageDraw.Draw(rgb), ImageDraw.Draw(alpha)

    def green(tone: float):
        return (int(LEAF_GREEN[0] * tone + rng.uniform(0, 10)), int(min(255, LEAF_GREEN[1] * tone)), int(LEAF_GREEN[2] * tone))

    def twig(points, width):
        d_rgb.line(points, fill=(74, 58, 40), width=width)
        d_a.line(points, fill=255, width=width)

    # Hojas anchas: ramitas que salen del centro, cada una con hojas alternas; las de atrás más oscuras.
    ox, oy = 0, 0
    for layer, tone_base in ((0, 0.62), (1, 0.95), (2, 1.25)):
        for _ in range(11):
            ang = rng.uniform(0, 2 * math.pi)
            reach = cell * rng.uniform(0.2, 0.43)
            steps = 6
            base = (ox + cell / 2 + math.cos(ang) * cell * 0.03, oy + cell / 2 + math.sin(ang) * cell * 0.03)
            end = (base[0] + math.cos(ang) * reach, base[1] + math.sin(ang) * reach)
            if layer == 0:
                twig([base, end], max(2, cell // 170))
            for k in range(0, steps + 1):
                px, py = base[0] + (end[0] - base[0]) * k / steps, base[1] + (end[1] - base[1]) * k / steps
                for side in (-1, 1):
                    length = cell * rng.uniform(0.07, 0.115)
                    _leaf(d_rgb, d_a, px, py, length, length * rng.uniform(0.42, 0.6), ang + side * rng.uniform(0.6, 1.2), green(tone_base * rng.uniform(0.85, 1.15)))
    # Hojitas finas: hojas compuestas, con muchos folíolos pequeños a cada lado del eje.
    ox, oy = cell, 0
    for layer, tone_base in ((0, 0.65), (1, 1.0), (2, 1.25)):
        for _ in range(9):
            ang = rng.uniform(0, 2 * math.pi)
            reach = cell * rng.uniform(0.25, 0.45)
            base = (ox + cell / 2, oy + cell / 2)
            end = (base[0] + math.cos(ang) * reach, base[1] + math.sin(ang) * reach)
            twig([base, end], max(1, cell // 260))
            for k in range(2, 15):
                px, py = base[0] + (end[0] - base[0]) * k / 14, base[1] + (end[1] - base[1]) * k / 14
                for side in (-1, 1):
                    length = cell * rng.uniform(0.035, 0.05)
                    _leaf(d_rgb, d_a, px, py, length, length * 0.42, ang + side * 1.15, green(tone_base * rng.uniform(0.85, 1.15)))
    # Rama de conífera: eje a lo largo, ramillas a los lados y agujas en cada una. La base queda a la izquierda.
    ox, oy = 0, cell
    twig([(ox + cell * 0.02, oy + cell / 2), (ox + cell * 0.97, oy + cell / 2)], max(2, cell // 110))
    for k in range(1, 15):
        t = k / 15
        px = ox + cell * (0.04 + 0.92 * t)
        for side in (-1, 1):
            reach = cell * 0.42 * (1 - 0.75 * t) * rng.uniform(0.8, 1.0)
            ang = side * rng.uniform(0.95, 1.25)
            end = (px + math.cos(ang) * reach, oy + cell / 2 + math.sin(ang) * reach)
            twig([(px, oy + cell / 2), end], max(2, cell // 160))
            for j in range(0, 15):
                qx, qy = px + (end[0] - px) * j / 14, oy + cell / 2 + (end[1] - oy - cell / 2) * j / 14
                for turn in (-0.7, 0.7):
                    length = cell * rng.uniform(0.04, 0.06)
                    tone = green(rng.uniform(0.6, 1.2))
                    tip = (qx + math.cos(ang + turn) * length, qy + math.sin(ang + turn) * length)
                    d_rgb.line([(qx, qy), tip], fill=tone, width=max(3, cell // 110))
                    d_a.line([(qx, qy), tip], fill=255, width=max(3, cell // 110))
    # Hoja de palmera: raquis a lo largo y folíolos largos que se acortan hacia la punta.
    ox, oy = cell, cell
    twig([(ox + cell * 0.01, oy + cell / 2), (ox + cell * 0.98, oy + cell / 2)], max(3, cell // 90))
    for k in range(46):
        t = k / 45
        px = ox + cell * (0.03 + 0.94 * t)
        for side in (-1, 1):
            length = cell * 0.44 * math.sin(math.pi * min(1.0, 0.12 + 0.95 * t)) ** 0.6 * rng.uniform(0.85, 1.0)
            ang = side * (1.25 - 0.55 * t) + rng.uniform(-0.06, 0.06)
            _leaf(d_rgb, d_a, px, oy + cell / 2, length, cell * 0.028, ang, green(rng.uniform(0.7, 1.2)))
    rgb = rgb.resize((size, size), Image.LANCZOS)
    alpha = alpha.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    Image.merge("RGBA", (*rgb.split(), alpha)).save(out, format="PNG", optimize=True)
    return out.getvalue()


GRASS_CELL_W = 1.0 / 3.0  # ancho de cada casillero en u (la lámina es de 3 x 1)
GRASS_CELLS = {"lawn": 0.0, "wild": GRASS_CELL_W, "flowers": 2 * GRASS_CELL_W}  # u del borde izquierdo de cada casillero


@functools.lru_cache(maxsize=None)
def grass_cards(width: int = 512) -> bytes:
    """Lámina de matas de pasto caladas (PNG con transparencia), en gris verdoso claro: el tono lo da el color por vértice.

    Izquierda: pasto corto de prado, tupido. Al medio: pasto silvestre, más alto y suelto, con alguna espiga.
    Derecha: flores de cantero, con su color propio (en esa mata el color por vértice es casi blanco).
    La base de cada mata está en el borde de abajo."""
    rng = np.random.default_rng(149)
    scale = 2
    cell_w, cell_h = width * scale // 2, width * scale // 2
    rgb = Image.new("RGB", (cell_w * 3, cell_h), (160, 205, 100))
    alpha = Image.new("L", (cell_w * 3, cell_h), 0)
    d_rgb, d_a = ImageDraw.Draw(rgb), ImageDraw.Draw(alpha)

    def blade(x: float, length: float, lean: float, width_px: float, tone: float, ox: int):
        # Hoja curva y aguzada: un polígono de la base a la punta, más clara arriba.
        steps = 6
        left, right = [], []
        for k in range(steps + 1):
            t = k / steps
            cx = ox + x + lean * length * t * t
            cy = cell_h - 1 - length * t
            w = width_px * (1.0 - t) ** 0.8 / 2
            left.append((cx - w, cy))
            right.append((cx + w, cy))
        shade = int(150 + 90 * tone)
        tip = int(min(255, shade + 30))
        d_rgb.polygon(left + right[::-1], fill=(int(shade * 0.78), shade, int(shade * 0.5)))
        d_rgb.line([left[-2], left[-1]], fill=(tip, tip, int(tip * 0.85)), width=max(1, int(width_px / 3)))
        d_a.polygon(left + right[::-1], fill=255)

    for ox, count, tall, spread in ((0, 150, 0.55, 0.9), (cell_w, 70, 0.95, 0.8)):
        for _ in range(count):
            x = cell_w * (0.5 + rng.normal(0.0, 0.2) * spread)
            x = float(np.clip(x, cell_w * 0.04, cell_w * 0.96))
            length = cell_h * tall * rng.uniform(0.45, 1.0) * (1.0 - abs(x / cell_w - 0.5) * 0.9)
            blade(x, length, rng.uniform(-0.35, 0.35), cell_w * rng.uniform(0.012, 0.022), rng.uniform(0.0, 1.0), ox)
        if ox:
            for _ in range(5):  # espigas
                x = ox + cell_w * rng.uniform(0.2, 0.8)
                top = cell_h * (1.0 - tall * rng.uniform(0.8, 0.98))
                d_rgb.line([(x, cell_h - 1), (x + rng.uniform(-8, 8), top)], fill=(196, 190, 150), width=3)
                d_a.line([(x, cell_h - 1), (x, top)], fill=255, width=3)
                d_rgb.ellipse([x - 5, top - 2, x + 5, top + cell_h * 0.07], fill=(214, 200, 150))
                d_a.ellipse([x - 5, top - 2, x + 5, top + cell_h * 0.07], fill=255)
    # Flores: hojas cortas y oscuras y, encima, flores de varios colores.
    ox = cell_w * 2
    for _ in range(80):
        x = float(np.clip(cell_w * (0.5 + rng.normal(0.0, 0.2)), cell_w * 0.05, cell_w * 0.95))
        blade(x, cell_h * 0.42 * rng.uniform(0.4, 1.0), rng.uniform(-0.4, 0.4), cell_w * rng.uniform(0.02, 0.035), rng.uniform(0.0, 0.5), ox)
    palette = [(214, 48, 52), (240, 196, 40), (244, 240, 232), (150, 84, 190), (236, 120, 40), (232, 110, 160)]
    for _ in range(34):
        x = ox + float(np.clip(cell_w * (0.5 + rng.normal(0.0, 0.2)), cell_w * 0.08, cell_w * 0.92))
        y = cell_h * (1.0 - rng.uniform(0.3, 0.62))
        r = cell_w * rng.uniform(0.025, 0.045)
        tone = palette[int(rng.integers(len(palette)))]
        d_rgb.line([(x, cell_h - 1), (x, y)], fill=(70, 110, 50), width=3)
        d_a.line([(x, cell_h - 1), (x, y)], fill=255, width=3)
        d_rgb.ellipse([x - r, y - r, x + r, y + r], fill=tone)
        d_a.ellipse([x - r, y - r, x + r, y + r], fill=255)
        d_rgb.ellipse([x - r * 0.3, y - r * 0.3, x + r * 0.3, y + r * 0.3], fill=(250, 210, 80))
    rgb = rgb.resize((width * 3 // 2, width // 2), Image.LANCZOS)
    alpha = alpha.resize((width * 3 // 2, width // 2), Image.LANCZOS)
    out = io.BytesIO()
    Image.merge("RGBA", (*rgb.split(), alpha)).save(out, format="PNG", optimize=True)
    return out.getvalue()


@functools.lru_cache(maxsize=None)
def bark_relief(size: int = 256) -> bytes:
    """Mapa de normales de la corteza: las vetas oscuras son surcos."""
    arr = np.asarray(Image.open(io.BytesIO(bark(size))).convert("L"), dtype=np.float32)
    from .catalog import normal_from_height

    return normal_from_height(arr, 4.0)


# ---------------------------------------------------------------- calcomanías de la calle
#
# Lámina de 2 × 2 con transparencia: lo que rompe la uniformidad del pavimento visto de cerca.
DECAL_CELLS = {"manhole": (0, 0), "grate": (1, 0), "patch": (0, 1), "cracks": (1, 1)}


@functools.lru_cache(maxsize=None)
def road_decals(size: int = 512) -> bytes:
    """Tapa de cámara, rejilla de aguas lluvia, parche de asfalto y grietas selladas (PNG con transparencia)."""
    rng = np.random.default_rng(151)
    scale = 2
    full, cell = size * scale, size * scale // 2
    rgb = Image.new("RGB", (full, full), (62, 62, 64))
    alpha = Image.new("L", (full, full), 0)
    d, a = ImageDraw.Draw(rgb), ImageDraw.Draw(alpha)
    # Tapa redonda de fierro, con anillo y relieve en cuadros.
    cx = cy = cell / 2
    r = cell * 0.46
    a.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(46, 46, 48))
    d.ellipse([cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86], fill=(74, 72, 70))
    for k in range(-6, 7):
        for j in range(-6, 7):
            px, py = cx + k * r * 0.14, cy + j * r * 0.14
            if (px - cx) ** 2 + (py - cy) ** 2 < (r * 0.78) ** 2 and (k + j) % 2 == 0:
                d.rectangle([px - r * 0.05, py - r * 0.05, px + r * 0.05, py + r * 0.05], fill=(98, 96, 92))
    d.ellipse([cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86], outline=(34, 34, 36), width=max(2, cell // 90))
    # Rejilla: marco y barras con ranuras negras.
    ox = cell
    box = [ox + cell * 0.04, cell * 0.2, ox + cell * 0.96, cell * 0.8]
    a.rectangle(box, fill=255)
    d.rectangle(box, fill=(58, 58, 60))
    for k in range(9):
        x0 = ox + cell * (0.09 + 0.095 * k)
        d.rectangle([x0, cell * 0.26, x0 + cell * 0.05, cell * 0.74], fill=(12, 12, 14))
    d.rectangle(box, outline=(40, 40, 42), width=max(2, cell // 70))
    # Parche: asfalto más nuevo y oscuro, de bordes rectos algo irregulares, con su junta de alquitrán.
    oy = cell
    corners = [(cell * 0.06, oy + cell * 0.12), (cell * 0.93, oy + cell * 0.09), (cell * 0.95, oy + cell * 0.88), (cell * 0.05, oy + cell * 0.91)]
    a.polygon(corners, fill=255)
    d.polygon(corners, fill=(44, 44, 47))
    for _ in range(1400):
        px, py = rng.uniform(cell * 0.06, cell * 0.94), oy + rng.uniform(cell * 0.1, cell * 0.9)
        tone = int(rng.uniform(34, 70))
        d.point((px, py), fill=(tone, tone, tone + 2))
    d.line(corners + [corners[0]], fill=(22, 22, 24), width=max(3, cell // 60))
    # Grietas selladas: culebras de alquitrán.
    for _ in range(5):
        x, y = ox + rng.uniform(cell * 0.1, cell * 0.9), oy + cell * 0.04
        pts = [(x, y)]
        while y < oy + cell * 0.96:
            x = float(np.clip(x + rng.uniform(-cell * 0.07, cell * 0.07), ox + cell * 0.04, ox + cell * 0.96))
            y += rng.uniform(cell * 0.05, cell * 0.12)
            pts.append((x, y))
        width = max(4, cell // 40)
        a.line(pts, fill=255, width=width, joint="curve")
        d.line(pts, fill=(20, 20, 22), width=width, joint="curve")
    rgb = rgb.resize((size, size), Image.LANCZOS)
    alpha = alpha.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    Image.merge("RGBA", (*rgb.split(), alpha)).save(out, format="PNG", optimize=True)
    return out.getvalue()


WATER_SIZE_M = 8.0  # metros que cubre la lámina de oleaje antes de repetirse


def water_ripples(size: int = 512) -> np.ndarray:
    """Alturas del oleaje menudo de un canal o una bahía: trenes de onda en varias direcciones, repetibles sin costura.

    Cada onda da un número entero de vueltas a lo ancho y a lo alto de la lámina, así el borde calza consigo mismo."""
    rng = np.random.default_rng(311)
    y, x = np.mgrid[0:size, 0:size] / size
    height = np.zeros((size, size))
    for k in range(14):
        fx, fy = (int(v) for v in rng.integers(-14, 15, 2))
        if fx == 0 and fy == 0:
            continue
        amp = 1.0 / np.hypot(fx, fy) ** 0.8
        height += amp * np.sin(2 * np.pi * (fx * x + fy * y) + rng.uniform(0, 2 * np.pi))
    height += _noise(rng, size, 0.35 * float(np.abs(height).max()), octaves=5)
    return (height - height.min()) / max(1e-9, float(np.ptp(height)))


# Lámina de la faja de la vía (``mapgen.trackside``): cuatro columnas de TRACKSIDE_COLUMN px de ancho, cada una
# repetible a lo largo (eje v). Una sola textura para todas las manchas, la maleza de los bordes y la malla del cierre.
TRACKSIDE_CELLS = {"rust": 0, "oil": 1, "edge": 2, "mesh": 3}
TRACKSIDE_COLUMNS = 4
TRACKSIDE_PAD = 6  # px sin dibujo a cada lado de la columna: el mipmap no mezcla una columna con la vecina


def trackside_uv(cell: str, frac, size: int = 512) -> np.ndarray:
    """Coordenada u dentro de la columna ``cell`` para ``frac`` en [0, 1] (de un borde de la franja al otro)."""
    col = size / TRACKSIDE_COLUMNS
    lo = TRACKSIDE_CELLS[cell] * col + TRACKSIDE_PAD
    return (lo + np.clip(np.asarray(frac, dtype=np.float64), 0.0, 1.0) * (col - 2 * TRACKSIDE_PAD)) / size


def _grain(rng: np.random.Generator, size: int, radius: float) -> np.ndarray:
    """Ruido repetible sin costuras, de grano ``radius`` px, normalizado a media 0 y desviación 1."""
    freq = np.fft.fftfreq(size)
    kernel = np.exp(-2.0 * (math.pi * radius) ** 2 * (freq[:, None] ** 2 + freq[None, :] ** 2))  # gaussiana, periódica
    arr = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((size, size))) * kernel))
    return (arr - arr.mean()) / max(1e-9, arr.std())


@functools.lru_cache(maxsize=None)
def trackside_atlas(size: int = 512) -> bytes:
    """Manchas de óxido y aceite sobre el balasto, tierra con maleza para sus bordes y malla de alambre (PNG calado).

    Cada columna se repite sin costura a lo largo (v); a lo ancho (u) va de un borde de su franja al otro. El color es
    claro donde conviene que lo module el color por vértice (la maleza) y propio en lo demás."""
    rng = np.random.default_rng(311)
    col = size // TRACKSIDE_COLUMNS
    rgba = np.zeros((size, size, 4), np.float32)
    fine = _grain(rng, size, 1.2)
    mid = _grain(rng, size, 5.0)
    big = _grain(rng, size, 22.0)
    inner = col - 2 * TRACKSIDE_PAD
    across = (np.arange(inner) + 0.5) / inner  # 0..1 a lo ancho de la columna
    envelope = 1.0

    def window(cell: str, arr: np.ndarray) -> np.ndarray:
        x0 = TRACKSIDE_CELLS[cell] * col + TRACKSIDE_PAD
        return arr[:, x0 : x0 + inner]

    def put(cell: str, rgb: np.ndarray, alpha: np.ndarray) -> None:
        x0 = TRACKSIDE_CELLS[cell] * col + TRACKSIDE_PAD
        rgba[:, x0 : x0 + inner, :3] = rgb
        rgba[:, x0 : x0 + inner, 3] = np.clip(alpha * envelope, 0.0, 1.0) * 255.0

    def score(cell: str, profile: np.ndarray) -> tuple:
        f, m, b = window(cell, fine), window(cell, mid), window(cell, big)
        return 1.6 * profile[None, :] + 0.55 * b + 0.45 * m + 0.35 * f, f

    envelope = ((across > 0.06) & (across < 0.94))[None, :].astype(np.float32)  # las manchas no tocan el borde de su franja
    # Óxido: polvo de freno y de riel, pardo rojizo, tupido al centro de la franja (bajo el riel) y en parches.
    s, f = score("rust", np.exp(-(((across - 0.5) / 0.26) ** 2)))
    put("rust", np.array([100.0, 72.0, 56.0]) * (0.86 + 0.08 * f)[..., None], s > 1.15)
    # Aceite y grasa: manchas oscuras al centro de la entrevía, sueltas.
    s, f = score("oil", np.exp(-(((across - 0.5) / 0.3) ** 2)))
    put("oil", np.array([52.0, 47.0, 42.0]) * (0.85 + 0.08 * f)[..., None], s + 0.5 * window("oil", big) > 1.55)
    envelope = 1.0
    # Borde: adentro (u = 0, sobre el balasto) pocas matas sueltas; al medio tierra con maleza tupida; afuera se
    # deshilacha hasta nada.
    s, f = score("edge", np.interp(across, [0.0, 0.2, 0.4, 0.7, 1.0], [-0.3, 0.3, 0.95, 0.75, -0.6]))
    weedy = window("edge", mid) + 0.6 * window("edge", big) > -0.1
    soil = np.array([150.0, 128.0, 98.0])  # tierra
    weed = np.array([128.0, 142.0, 86.0])  # maleza: la tiñe el color por vértice
    mix = np.where(weedy[..., None], weed, soil) * (0.84 + 0.1 * f)[..., None]
    put("edge", mix, s > 0.75)
    # Malla de alambre (bizcocho): u es el alto del cierre (0 abajo), v el largo; un rombo cada ~12 cm.
    h = across[None, :]
    rows = (np.arange(size) + 0.5)[:, None] / size  # v: TRACKSIDE_MESH_LENGTH metros por repetición
    pitch = 1.0 / 16.0
    d1 = np.abs(((rows / pitch + h / pitch) % 1.0) - 0.5)
    d2 = np.abs(((rows / pitch - h / pitch) % 1.0) - 0.5)
    wire = (d1 > 0.43) | (d2 > 0.43) | (h > 0.96) | (h < 0.03)  # y el alambre tenso arriba y abajo
    put("mesh", np.full((size, inner, 3), 190.0), wire.astype(np.float32))
    out = io.BytesIO()
    Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), mode="RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue()


TRACKSIDE_MESH_LENGTH = 2.0  # metros de malla por repetición de la columna ``mesh``
