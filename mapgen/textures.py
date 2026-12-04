"""Texturas procedurales (fachadas, techos, asfalto). Todas se repiten sin costuras."""

from __future__ import annotations

import io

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
