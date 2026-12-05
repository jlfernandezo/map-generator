"""Fachadas con relieve: color, mapa de normales y rugosidad pintados juntos.

Cada fachada es una lámina de ``FACADE_BAYS`` módulos por ``FACADE_FLOORS`` pisos que se repite. Se pinta
por capas sobre cuatro planos a la vez (color, relieve, rugosidad y metal): una ventana no es solo un
rectángulo oscuro, es un hueco con su marco, su alféizar y su dintel. Del relieve salen el mapa de normales,
la oclusión y una sombra pintada (la luz viene de arriba), que es lo que da profundidad aun sin luces.

El muro se pinta casi blanco: el color de cada edificio lo pone el color por vértice.
"""

from __future__ import annotations

import functools
import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

from .catalog import normal_from_height
from .textures import FACADE_BAYS, FACADE_FLOORS, _noise

WALL = (236.0, 232.0, 224.0)
FRAME = (222.0, 218.0, 210.0)
DARK_FRAME = (58.0, 60.0, 64.0)
LEVEL = 0.5  # relieve del plano del muro; menos es hundido, más es saliente


@dataclass
class FacadeImages:
    color: bytes
    normal: bytes
    orm: bytes


def _jpeg(arr: np.ndarray, quality: int = 88) -> bytes:
    out = io.BytesIO()
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _half(orm: np.ndarray) -> bytes:
    """Oclusión, rugosidad y metal a mitad de tamaño: cambian suave y así pesan la cuarta parte."""
    image = Image.fromarray(np.clip(orm, 0, 255).astype(np.uint8))
    out = io.BytesIO()
    image.resize((max(1, image.width // 2), max(1, image.height // 2)), Image.LANCZOS).save(out, format="JPEG", quality=84, optimize=True)
    return out.getvalue()


def _blur(values: np.ndarray, radius: float) -> np.ndarray:
    """Desenfoque de un plano con valores entre 0 y 1."""
    image = Image.fromarray(np.clip(values * 255.0, 0, 255).astype(np.uint8))
    return np.asarray(image.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32) / 255.0


class Sheet:
    """Lámina en la que se pinta por rectángulos, en fracciones de módulo."""

    def __init__(self, width: int, height: int, seed: int, wall=WALL, rough: float = 0.88):
        self.w, self.h = width, height
        self.rng = np.random.default_rng(seed)
        self.color = np.empty((height, width, 3), dtype=np.float32)
        self.color[:] = wall
        self.relief = np.full((height, width), LEVEL, dtype=np.float32)
        self.rough = np.full((height, width), rough, dtype=np.float32)
        self.metal = np.zeros((height, width), dtype=np.float32)
        self.plain = np.ones((height, width), dtype=bool)  # sigue siendo muro: recibe grano y manchas

    def rect(self, x0, y0, x1, y1, color=None, relief=None, rough=None, metal=None):
        a, b = max(0, int(round(y0))), min(self.h, int(round(y1)))
        c, d = max(0, int(round(x0))), min(self.w, int(round(x1)))
        if b <= a or d <= c:
            return
        if color is not None:
            self.color[a:b, c:d] = color
            self.plain[a:b, c:d] = False
        if relief is not None:
            self.relief[a:b, c:d] = relief
        if rough is not None:
            self.rough[a:b, c:d] = rough
        if metal is not None:
            self.metal[a:b, c:d] = metal

    def glass(self, x0, y0, x1, y1, tone: float, depth: float = 0.12, tint=(0.0, 10.0, 22.0)):
        """Vidrio hundido: oscuro arriba y algo más claro abajo, como refleja la calle."""
        a, b = max(0, int(round(y0))), min(self.h, int(round(y1)))
        c, d = max(0, int(round(x0))), min(self.w, int(round(x1)))
        if b <= a or d <= c:
            return
        ramp = np.linspace(0.0, 16.0, b - a, dtype=np.float32)[:, None, None]
        self.color[a:b, c:d] = np.array([tone + tint[0], tone + tint[1], tone + tint[2]], dtype=np.float32) + ramp
        self.relief[a:b, c:d] = depth
        self.rough[a:b, c:d] = 0.12
        self.metal[a:b, c:d] = 0.35
        self.plain[a:b, c:d] = False

    def finish(self, grain: float = 5.0, stains: float = 7.0, shadow: float = 0.5, normal_strength: float = 5.0) -> FacadeImages:
        rng, relief = self.rng, self.relief
        side = max(self.w, self.h)
        crop = (slice(0, self.h), slice(0, self.w))
        # Grano fino del estuco y manchas grandes, solo sobre el muro.
        fine = rng.normal(0.0, grain, (self.h, self.w)).astype(np.float32)
        broad = _noise(rng, side, stains)[crop].astype(np.float32)
        streak = np.tile(_noise(rng, side, stains * 0.7)[0:1, : self.w], (self.h, 1)).astype(np.float32)  # chorreo vertical
        wall = self.plain[..., None]
        color = self.color + np.where(wall, (fine + broad + streak)[..., None], (broad * 0.35)[..., None])
        # Sombra pintada: lo que queda bajo algo más saliente (dintel sobre el vidrio, alféizar sobre el muro).
        reach = max(3, self.h // FACADE_FLOORS // 9)
        cast = np.zeros_like(relief)
        for step in range(1, reach + 1):
            above = np.roll(relief, step, axis=0)
            cast = np.maximum(cast, np.clip(above - relief - 0.05 * step / reach, 0.0, 1.0) * (1.0 - 0.5 * step / reach))
        cast = _blur(cast, 1.2)
        # Oclusión: los rincones hundidos reciben menos luz del cielo.
        soft = _blur(relief, max(2.0, side / 170))
        occlusion = np.clip(1.0 - 1.6 * np.clip(soft - relief, 0.0, 1.0), 0.45, 1.0)
        color = color * (1.0 - shadow * np.clip(cast * 2.2, 0.0, 1.0))[..., None] * (0.55 + 0.45 * occlusion)[..., None]
        bumps = relief + np.where(self.plain, broad / 255.0 * 0.5, 0.0)  # el grano fino no va al relieve: solo pesa y brilla raro
        orm = np.stack([occlusion * 255.0, np.clip(self.rough + np.where(self.plain, broad / 255.0, 0.0), 0.04, 1.0) * 255.0, self.metal * 255.0], axis=-1)
        return FacadeImages(_jpeg(color), normal_from_height(bumps * 255.0, normal_strength, quality=82), _half(orm))


def _cells(size: int):
    cell = size // FACADE_BAYS
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            yield bay * cell, floor * cell, cell


def _curtain(sheet: Sheet, x0, y0, x1, y1, frame):
    """Lo que se ve tras el vidrio: cortina a media altura, persiana o nada."""
    rng = sheet.rng
    pick = rng.random()
    if pick < 0.38:
        tone = float(rng.integers(150, 214))
        drop = y0 + (y1 - y0) * rng.uniform(0.2, 0.8)
        sheet.rect(x0, y0, x1, drop, color=(tone, tone - 5, tone - 16), relief=0.14, rough=0.8, metal=0.0)
    elif pick < 0.55:
        tone = float(rng.integers(165, 205))
        drop = y0 + (y1 - y0) * rng.uniform(0.35, 1.0)
        sheet.rect(x0, y0, x1, drop, color=(tone, tone, tone - 8), relief=0.2, rough=0.6, metal=0.0)
        for y in np.arange(y0, drop, max(3.0, frame * 1.6)):  # tablillas de la persiana
            sheet.rect(x0, y, x1, y + max(1.0, frame * 0.4), color=(tone - 46, tone - 46, tone - 50), relief=0.17)
    elif pick < 0.68:
        half = (x0 + x1) / 2
        tone = float(rng.integers(160, 210))
        width = (x1 - x0) * rng.uniform(0.12, 0.3)
        for a, b in ((x0, x0 + width), (x1 - width, x1)):  # cortinas recogidas a los lados
            sheet.rect(a, y0, b, y1, color=(tone, tone - 8, tone - 22), relief=0.14, rough=0.8, metal=0.0)
        del half


@functools.lru_cache(maxsize=None)
def residential(variant: int = 0, size: int = 1024) -> FacadeImages:
    """Vivienda. 0: ventanas verticales con marco y alféizar. 1: puertas-ventana (para balcones). 2: ventanas apaisadas."""
    sheet = Sheet(size, size, 11 + 7 * variant)
    for x, y, cell in _cells(size):
        rng = sheet.rng
        frame = max(2.0, cell / 44)
        if variant == 1:
            left, right, top, bottom = x + cell * 0.24, x + cell * 0.76, y + cell * 0.17, y + cell * 0.93
        elif variant == 2:
            left, right, top, bottom = x + cell * 0.12, x + cell * 0.88, y + cell * 0.26, y + cell * 0.68
        else:
            left, right, top, bottom = x + cell * 0.27, x + cell * 0.73, y + cell * 0.2, y + cell * 0.72
        trim = DARK_FRAME if variant == 2 else FRAME
        if variant != 2:
            # Moldura alrededor del hueco y dintel algo más saliente.
            sheet.rect(left - frame * 3, top - frame * 3, right + frame * 3, bottom + frame, color=FRAME, relief=0.62)
            sheet.rect(left - frame * 4, top - frame * 5, right + frame * 4, top - frame * 3, color=(214.0, 210.0, 202.0), relief=0.72)
        sheet.glass(left, top, right, bottom, float(rng.integers(34, 70)))
        _curtain(sheet, left, top, right, bottom, frame)
        # Marco de la ventana y sus divisiones.
        for a, b, c, d in ((left, top, right, top + frame), (left, bottom - frame, right, bottom), (left, top, left + frame, bottom), (right - frame, top, right, bottom)):
            sheet.rect(a, b, c, d, color=trim, relief=0.3, rough=0.6, metal=0.0)
        if variant == 2:
            third = (right - left) / 3
            for k in (1, 2):
                sheet.rect(left + third * k - frame / 2, top, left + third * k + frame / 2, bottom, color=trim, relief=0.3, rough=0.6, metal=0.0)
        else:
            mid = (left + right) / 2
            sheet.rect(mid - frame / 2, top, mid + frame / 2, bottom, color=trim, relief=0.3, rough=0.6, metal=0.0)
            if variant == 0:
                bar = top + (bottom - top) * 0.3
                sheet.rect(left, bar - frame / 2, right, bar + frame / 2, color=trim, relief=0.3, rough=0.6, metal=0.0)
        if variant == 1:
            sheet.rect(left - frame * 5, bottom, right + frame * 5, bottom + frame * 2, color=(200.0, 196.0, 188.0), relief=0.8)  # umbral
        else:
            sheet.rect(left - frame * 4, bottom + frame * (0 if variant == 2 else 1), right + frame * 4, bottom + frame * 3, color=(204.0, 200.0, 192.0), relief=0.85)  # alféizar
        if variant == 2 and rng.random() < 0.3:
            # Equipo de aire bajo la ventana.
            ax = left + (right - left) * rng.uniform(0.1, 0.6)
            sheet.rect(ax, bottom + frame * 5, ax + cell * 0.2, bottom + frame * 5 + cell * 0.13, color=(205.0, 206.0, 204.0), relief=0.95, rough=0.5)
            sheet.rect(ax + cell * 0.02, bottom + frame * 5 + cell * 0.02, ax + cell * 0.18, bottom + frame * 5 + cell * 0.11, color=(150.0, 152.0, 152.0), relief=0.88)
    cell = size // FACADE_FLOORS
    for floor in range(FACADE_FLOORS):
        band = max(2.0, cell / 30)
        if variant == 2:
            sheet.rect(0, floor * cell, size, floor * cell + band * 0.6, color=(196.0, 192.0, 186.0), relief=0.42)  # junta entre pisos
        else:
            sheet.rect(0, floor * cell, size, floor * cell + band, color=(214.0, 210.0, 202.0), relief=0.68)  # cornisa entre pisos
    return sheet.finish()


@functools.lru_cache(maxsize=None)
def office(variant: int = 0, size: int = 1024) -> FacadeImages:
    """Oficinas. 0: muro cortina. 1: franjas de vidrio entre antepechos. 2: retícula de hormigón con ventanas."""
    wall = (70.0, 78.0, 88.0) if variant == 0 else (176.0, 180.0, 184.0) if variant == 1 else (214.0, 212.0, 206.0)
    sheet = Sheet(size, size, 23 + 5 * variant, wall=wall, rough=0.5 if variant < 2 else 0.85)
    for x, y, cell in _cells(size):
        rng = sheet.rng
        tone = float(rng.integers(82, 118))
        thin = max(2.0, cell / 60)
        if variant == 0:
            top, bottom = y + cell * 0.04, y + cell * 0.74
            sheet.glass(x, top, x + cell, bottom, tone, depth=0.3, tint=(0.0, 30.0, 58.0))
            sheet.rect(x, bottom, x + cell, y + cell, color=(84.0 + tone * 0.1, 96.0 + tone * 0.1, 110.0 + tone * 0.1), relief=0.34, rough=0.22, metal=0.4)  # antepecho opaco
            for a in (x, x + cell / 2):
                sheet.rect(a - thin, y, a + thin, y + cell, color=(52.0, 56.0, 62.0), relief=0.62, rough=0.35, metal=0.7)  # montantes
            sheet.rect(x, y, x + cell, y + thin * 1.5, color=(52.0, 56.0, 62.0), relief=0.55, rough=0.35, metal=0.7)
        elif variant == 1:
            top, bottom = y + cell * 0.2, y + cell * 0.7
            sheet.glass(x, top, x + cell, bottom, tone - 26, depth=0.2, tint=(0.0, 18.0, 36.0))
            for a in (x, x + cell / 3, x + 2 * cell / 3):
                sheet.rect(a - thin / 2, top, a + thin / 2, bottom, color=(40.0, 42.0, 46.0), relief=0.3, rough=0.4, metal=0.6)
            sheet.rect(x, top - thin, x + cell, top, color=(150.0, 154.0, 158.0), relief=0.6)
            sheet.rect(x, bottom, x + cell, bottom + thin * 1.5, color=(150.0, 154.0, 158.0), relief=0.66)
        else:
            left, right, top, bottom = x + cell * 0.14, x + cell * 0.86, y + cell * 0.16, y + cell * 0.74
            sheet.glass(left, top, right, bottom, tone - 34, depth=0.06, tint=(0.0, 12.0, 26.0))
            _curtain(sheet, left, top, right, bottom, thin)
            sheet.rect((left + right) / 2 - thin / 2, top, (left + right) / 2 + thin / 2, bottom, color=(60.0, 62.0, 66.0), relief=0.2, rough=0.4, metal=0.5)
            sheet.rect(x, y, x + cell * 0.08, y + cell, color=(206.0, 204.0, 198.0), relief=0.8)  # pilar
            sheet.rect(x + cell * 0.92, y, x + cell, y + cell, color=(206.0, 204.0, 198.0), relief=0.8)
            sheet.rect(x, y, x + cell, y + cell * 0.07, color=(200.0, 198.0, 192.0), relief=0.9)  # losa
    return sheet.finish(grain=2.5 if variant < 2 else 5.0, stains=4.0, normal_strength=4.0)


@functools.lru_cache(maxsize=None)
def ground_floor(kind: str = "residential", width: int = 1024, height: int = 256) -> FacadeImages:
    """Planta baja: cuatro módulos en una fila.

    ``house``: puerta, ventanas con reja y portón de cochera. ``residential`` (edificio): lo mismo sin portón.
    ``office``: acceso vidriado.
    """
    cell = width // FACADE_BAYS
    if kind == "office":
        sheet = Sheet(width, height, 61, wall=(196.0, 196.0, 194.0), rough=0.6)
        thin = max(2.0, cell / 60)
        for bay in range(FACADE_BAYS):
            x = bay * cell
            sheet.glass(x + cell * 0.06, height * 0.14, x + cell * 0.94, height * 0.97, 70.0 + 10.0 * bay, depth=0.1, tint=(0.0, 22.0, 40.0))
            for a in (x + cell * 0.06, x + cell * 0.5, x + cell * 0.94):
                sheet.rect(a - thin, height * 0.14, a + thin, height * 0.97, color=(48.0, 50.0, 54.0), relief=0.4, rough=0.35, metal=0.7)
            if bay == 1:
                # Acceso: puertas de vidrio con tiradores y una marquesina.
                sheet.rect(x + cell * 0.06, height * 0.36, x + cell * 0.94, height * 0.39, color=(48.0, 50.0, 54.0), relief=0.4, rough=0.35, metal=0.7)
                for a in (x + cell * 0.45, x + cell * 0.55):
                    sheet.rect(a - thin, height * 0.58, a + thin, height * 0.78, color=(200.0, 200.0, 196.0), relief=0.5, rough=0.25, metal=0.9)
                sheet.rect(x, height * 0.06, x + cell, height * 0.14, color=(60.0, 62.0, 66.0), relief=1.0, rough=0.4, metal=0.5)
        sheet.rect(0, 0, width, height * 0.06, color=(180.0, 180.0, 178.0), relief=0.75)
        sheet.rect(0, height * 0.97, width, height, color=(120.0, 120.0, 118.0), relief=0.6)
        return sheet.finish(grain=2.5, stains=4.0)
    sheet = Sheet(width, height, 53 if kind == "house" else 57)
    frame = max(2.0, cell / 44)
    wood = (132.0, 96.0, 66.0)
    for bay in range(FACADE_BAYS):
        x = bay * cell
        if bay == 0:
            # Puerta de madera con tableros, montante de vidrio y un peldaño.
            left, right, top, bottom = x + cell * 0.34, x + cell * 0.66, height * 0.2, height * 0.95
            sheet.rect(left - frame * 3, top - frame * 4, right + frame * 3, bottom, color=FRAME, relief=0.66)
            sheet.glass(left, top, right, top + height * 0.12, 52.0)
            sheet.rect(left, top + height * 0.13, right, bottom, color=wood, relief=0.3, rough=0.55)
            for a, b in ((0.08, 0.46), (0.54, 0.92)):
                for c, d in ((0.2, 0.52), (0.58, 0.9)):
                    sheet.rect(left + (right - left) * a, top + (bottom - top) * c, left + (right - left) * b, top + (bottom - top) * d, color=(118.0, 84.0, 58.0), relief=0.24, rough=0.55)
            sheet.rect(right - frame * 4, top + (bottom - top) * 0.56, right - frame * 2.5, top + (bottom - top) * 0.6, color=(196.0, 178.0, 110.0), relief=0.4, rough=0.3, metal=0.9)
            sheet.rect(left - frame * 5, bottom, right + frame * 5, height, color=(176.0, 172.0, 166.0), relief=0.9)
        elif bay == 2 and kind == "house":
            # Portón de cochera, de tablas horizontales.
            left, right, top, bottom = x + cell * 0.1, x + cell * 0.9, height * 0.28, height * 0.97
            sheet.rect(left - frame * 2, top - frame * 2, right + frame * 2, bottom, color=FRAME, relief=0.6)
            sheet.rect(left, top, right, bottom, color=(150.0, 146.0, 138.0), relief=0.28, rough=0.5, metal=0.3)
            for y in np.arange(top, bottom, (bottom - top) / 7):
                sheet.rect(left, y, right, y + frame * 0.7, color=(112.0, 108.0, 102.0), relief=0.2, rough=0.5, metal=0.3)
        else:
            # Ventana con reja.
            left, right, top, bottom = x + cell * 0.26, x + cell * 0.74, height * 0.24, height * 0.68
            sheet.rect(left - frame * 3, top - frame * 3, right + frame * 3, bottom + frame, color=FRAME, relief=0.62)
            sheet.glass(left, top, right, bottom, 44.0 + 8.0 * bay)
            _curtain(sheet, left, top, right, bottom, frame)
            for a in np.linspace(left, right, 7):
                sheet.rect(a - frame * 0.35, top, a + frame * 0.35, bottom, color=(34.0, 34.0, 36.0), relief=0.44, rough=0.5, metal=0.8)
            for b in (top + (bottom - top) * 0.25, top + (bottom - top) * 0.75):
                sheet.rect(left, b - frame * 0.35, right, b + frame * 0.35, color=(34.0, 34.0, 36.0), relief=0.44, rough=0.5, metal=0.8)
            sheet.rect(left - frame * 4, bottom + frame, right + frame * 4, bottom + frame * 3, color=(204.0, 200.0, 192.0), relief=0.85)
    # Zócalo oscuro, más sucio, y la cornisa que separa del resto de la fachada.
    sheet.rect(0, 0, width, height * 0.05, color=(212.0, 208.0, 200.0), relief=0.74)
    a, b = int(height * 0.86), height
    wall = sheet.plain[a:b]
    sheet.color[a:b][wall] *= 0.78
    sheet.relief[a:b][wall] = 0.58
    return sheet.finish()


SHOPFRONT_SIZE = (1024, 272)  # cuatro vitrinas de 3,6 m por un zócalo de 3,8 m
FASCIA = (0.055, 0.235)  # franja del letrero, en fracción del alto desde arriba: ahí van los letreros reales


@functools.lru_cache(maxsize=None)
def shopfront() -> tuple[FacadeImages, bytes]:
    """Zócalo comercial con relieve: (láminas, luz propia en JPEG).

    Cuatro locales distintos en una fila: vitrina con puerta, vitrina con la cortina metálica a medio bajar,
    vitrina con antepecho de azulejo y un local de marcos de madera. La franja de arriba es un tablero liso, sin letrero
    pintado: los letreros con el nombre de cada local los pone ``mapgen.streetlife`` encima.
    """
    width, height = SHOPFRONT_SIZE
    cell = width // FACADE_BAYS
    sheet = Sheet(width, height, 67, rough=0.8)
    glow = np.zeros((height, width, 3), dtype=np.float32)
    frame = max(2.0, cell / 70)
    f_top, f_bottom = height * FASCIA[0], height * FASCIA[1]
    g_top, g_bottom = height * 0.27, height * 0.9
    metal = dict(relief=0.62, rough=0.35, metal=0.8)
    for bay in range(FACADE_BAYS):
        x = bay * cell
        left, right = x + cell * 0.08, x + cell * 0.98
        # Tablero del letrero: liso, algo saliente, con un filete metálico abajo.
        sheet.rect(left, f_top, right, f_bottom, color=(150.0, 148.0, 144.0), relief=0.7, rough=0.55)
        sheet.rect(left, f_bottom - frame, right, f_bottom, color=(70.0, 72.0, 76.0), **metal)
        # Dintel en sombra entre el tablero y la vitrina.
        sheet.rect(left, f_bottom, right, g_top, color=(96.0, 94.0, 90.0), relief=0.35, rough=0.7)
        warm = np.array([255.0, 226.0 - 14.0 * bay, 178.0 - 12.0 * bay], dtype=np.float32)

        def lit(x0, y0, x1, y1, level=1.0):
            a, b, c, d = int(y0), int(y1), int(x0), int(x1)
            fade = np.linspace(1.0, 0.6, max(1, b - a), dtype=np.float32)[:, None, None]
            glow[a:b, c:d] = warm * level * fade

        if bay == 3:
            # Almacén o café de los de antes: marcos de madera, vitrina en paños chicos y puerta al centro.
            wood = (96.0, 62.0, 40.0)
            mid = (left + right) / 2
            sheet.rect(left, g_top, right, height, color=wood, relief=0.6, rough=0.6)
            for x0, x1 in ((left + frame * 2, mid - cell * 0.13), (mid + cell * 0.13, right - frame * 2)):
                sheet.glass(x0, g_top + frame * 2, x1, g_bottom - frame, 50.0, depth=0.18, tint=(4.0, 12.0, 20.0))
                lit(x0, g_top + frame * 2, x1, g_bottom - frame, 0.9)
                for xx in np.linspace(x0, x1, 4)[1:-1]:
                    sheet.rect(xx - frame / 2, g_top, xx + frame / 2, g_bottom, color=wood, relief=0.6, rough=0.6)
                    glow[int(g_top) : int(g_bottom), int(xx - frame / 2) : int(xx + frame / 2) + 1] = 0.0
                sheet.rect(x0, g_top + (g_bottom - g_top) * 0.3, x1, g_top + (g_bottom - g_top) * 0.3 + frame, color=wood, relief=0.6, rough=0.6)
            sheet.glass(mid - cell * 0.1, g_top + frame * 2, mid + cell * 0.1, height, 58.0, depth=0.14, tint=(4.0, 12.0, 20.0))
            lit(mid - cell * 0.1, g_top + frame * 2, mid + cell * 0.1, height, 0.6)
            for x0, x1 in ((left + frame * 2, mid - cell * 0.13), (mid + cell * 0.13, right - frame * 2)):
                sheet.rect(x0, g_bottom + frame, x1, height - frame, color=(84.0, 54.0, 34.0), relief=0.55, rough=0.6)  # tablero bajo
            continue
        sheet.glass(left + frame, g_top, right - frame, g_bottom, 52.0 + 6.0 * bay, depth=0.16, tint=(0.0, 12.0, 24.0))
        lit(left + frame, g_top, right - frame, g_bottom, 0.85)
        door = left + (right - left) * (0.64 if bay % 2 else 0.06)
        door_w = (right - left) * 0.3
        # Lo que se ve adentro: repisas con mercadería, apenas más claras que el vidrio.
        shop = (door + door_w, right - frame) if bay % 2 == 0 else (left + frame, door - frame)
        for shelf in (0.42, 0.66, 0.9):
            y = g_top + (g_bottom - g_top) * shelf
            sheet.rect(shop[0], y, shop[1], y + 2, color=(84.0, 88.0, 92.0))
            xx = shop[0] + 3
            while xx < shop[1] - 6:
                w = float(sheet.rng.uniform(4, 14))
                h = float(sheet.rng.uniform(0.08, 0.2)) * (g_bottom - g_top)
                tone = sheet.rng.uniform(50, 92, 3).astype(np.float32) * np.array([1.0, 1.04, 1.1], dtype=np.float32)
                sheet.rect(xx, y - h, min(xx + w, shop[1] - 3), y, color=tuple(tone))
                xx += w + float(sheet.rng.uniform(1, 5))
        # Puerta vidriada hasta el suelo, con su tirador.
        sheet.glass(door, g_top, door + door_w, height, 60.0, depth=0.12, tint=(0.0, 12.0, 24.0))
        lit(door, g_top, door + door_w, height, 0.6)
        sheet.rect(door + door_w * 0.78, height * 0.55, door + door_w * 0.82, height * 0.72, color=(200.0, 200.0, 196.0), relief=0.5, rough=0.2, metal=0.9)
        posts = [left, right - frame, door - frame, door + door_w, (left + door) / 2 if bay % 2 else (door + door_w + right) / 2]
        for post in posts:
            sheet.rect(post, g_top, post + frame, height, color=(56.0, 58.0, 62.0), **metal)
            glow[int(g_top) :, int(post) : int(post + frame) + 1] = 0.0
        sheet.rect(left, g_top, right, g_top + frame, color=(56.0, 58.0, 62.0), **metal)
        # Antepecho bajo la vitrina (no bajo la puerta): de piedra o de azulejo.
        low = (left, door - frame) if bay % 2 else (door + door_w, right)
        if bay == 2:
            for k, y in enumerate(np.arange(g_bottom, height, (height - g_bottom) / 3)):
                for i, xx in enumerate(np.arange(low[0], low[1], cell / 22)):
                    tone = 150.0 + 14.0 * ((i + k) % 2)
                    sheet.rect(xx + 1, y + 1, xx + cell / 22 - 1, y + (height - g_bottom) / 3 - 1, color=(tone * 0.62, tone * 0.82, tone * 0.86), relief=0.52, rough=0.2)
        else:
            sheet.rect(low[0], g_bottom, low[1], height, color=(124.0, 120.0, 114.0), relief=0.55, rough=0.75)
        glow[int(g_bottom) :, int(low[0]) : int(low[1])] = 0.0
        if bay == 1:
            # Cortina metálica a medio bajar sobre la vitrina.
            shut = g_top + (g_bottom - g_top) * 0.38
            sheet.rect(left, g_top, right, shut, color=(150.0, 152.0, 154.0), relief=0.5, rough=0.45, metal=0.7)
            for y in np.arange(g_top, shut, height / 46):
                sheet.rect(left, y, right, y + height / 140, color=(118.0, 120.0, 124.0), relief=0.46, rough=0.45, metal=0.7)
            glow[int(g_top) : int(shut), int(left) : int(right)] = 0.0
    # Cornisa de arriba y machones lisos entre locales.
    sheet.rect(0, 0, width, f_top, color=(214.0, 210.0, 202.0), relief=0.74)
    images = sheet.finish(grain=3.0, stains=5.0)
    return images, _jpeg(np.asarray(Image.fromarray(np.clip(glow, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32), 85)


BLIND_SIZE_M = 4.0  # metros que cubre la lámina del muro ciego antes de repetirse


@functools.lru_cache(maxsize=None)
def blind_wall(kind: str = "plaster", size: int = 512) -> FacadeImages:
    """Muro medianero ciego, sin ventanas: estuco con parches y chorreos, o ladrillo. Se repite sin costuras."""
    if kind == "brick":
        sheet = Sheet(size, size, 73, wall=(224.0, 212.0, 204.0), rough=0.9)
        course, length = size // 60, size // 18
        for row in range(size // course):
            y = row * course
            for col in range(-1, size // length + 1):
                x = col * length + (row % 2) * length // 2
                tone = float(sheet.rng.uniform(0.86, 1.08))
                sheet.rect(x + 1, y + 1, x + length - 1, y + course - 1, color=(236.0 * tone, 214.0 * tone, 200.0 * tone), relief=0.56)
        sheet.plain[:] = True  # que reciba grano y manchas como un muro
        return sheet.finish(grain=4.0, stains=9.0, normal_strength=4.0)
    sheet = Sheet(size, size, 71)
    patches = np.zeros((size, size), dtype=np.float32)
    for _ in range(4):
        # Parches de estuco rehecho: de bordes irregulares, apenas más claros u oscuros.
        w, h = sheet.rng.uniform(0.1, 0.3, 2) * size
        x, y = sheet.rng.uniform(0.15, 0.85, 2) * size - np.array([w, h]) / 2
        patches[int(y) : int(y + h), int(x) : int(x + w)] = float(sheet.rng.choice([-1.0, 1.0])) * float(sheet.rng.uniform(0.5, 1.0))
    ragged = np.asarray(Image.fromarray(((patches + 1.0) * 127.5).astype(np.uint8)).filter(ImageFilter.GaussianBlur(size / 90)), dtype=np.float32) / 127.5 - 1.0
    ragged += _noise(sheet.rng, size, 0.35)
    mask = np.clip(np.abs(ragged) * 3.0 - 0.9, 0.0, 1.0) * np.sign(ragged)
    sheet.color *= (1.0 + 0.035 * mask)[..., None]
    sheet.relief += 0.02 * mask
    return sheet.finish(grain=4.0, stains=11.0, normal_strength=3.0)


QUAY_SIZE_M = 3.6  # metros que cubre la lámina del muro de muelle antes de repetirse


def quay_stone(size: int = 512) -> FacadeImages:
    """Sillería de muelle: bloques de piedra de 0,9 x 0,45 m en hiladas trabadas, con juntas hundidas."""
    sheet = Sheet(size, size, 79, wall=(150.0, 146.0, 138.0), rough=0.92)
    course, length = size // 8, size // 4
    for row in range(size // course):
        y = row * course
        for col in range(-1, size // length + 1):
            x = col * length + (row % 2) * length // 2
            tone = float(sheet.rng.uniform(0.84, 1.1))
            sheet.rect(x + 2, y + 2, x + length - 2, y + course - 2, color=(214.0 * tone, 209.0 * tone, 198.0 * tone), relief=0.6)
    sheet.plain[:] = True
    return sheet.finish(grain=5.0, stains=14.0, normal_strength=4.5)


# Variante -> constructor. La primera de cada estilo es la de siempre; las demás se reparten entre edificios.
VARIANTS = {
    "residential": [lambda: residential(0), lambda: residential(1), lambda: residential(2)],
    "office": [lambda: office(0), lambda: office(1), lambda: office(2)],
}
BALCONY_VARIANT = 1  # la variante de vivienda pensada para llevar balcones


@functools.lru_cache(maxsize=None)
def from_plain(image: bytes, strength: float = 3.0, rough: float = 0.88) -> FacadeImages:
    """Relieve para una fachada que solo tiene color: lo oscuro (vidrio, juntas) se toma por hundido."""
    arr = np.asarray(Image.open(io.BytesIO(image)).convert("RGB"), dtype=np.float32)
    light = arr.mean(axis=-1)
    relief = np.clip(light / 255.0, 0.0, 1.0)
    glass = (light < 100) & (arr[..., 2] >= arr[..., 0] + 4)
    soft = _blur(relief, 5.0)
    occlusion = np.clip(1.0 - 1.2 * np.clip(soft - relief, 0.0, 1.0), 0.5, 1.0)
    orm = np.stack([occlusion * 255.0, np.where(glass, 0.15, rough) * 255.0, np.where(glass, 0.3, 0.0) * 255.0], axis=-1)
    return FacadeImages(image, normal_from_height(relief * 255.0, strength, quality=82), _half(orm))
