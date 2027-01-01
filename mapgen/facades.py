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
# Marcos de ventana de siempre: PVC blanco, aluminio natural, aluminio negro, madera barnizada, madera pintada.
FRAME_COLOURS = [FRAME, (176.0, 178.0, 180.0), DARK_FRAME, (112.0, 76.0, 48.0), (78.0, 96.0, 82.0), (150.0, 62.0, 50.0)]
# Telas a la vista tras el vidrio: crudo, blanco, celeste, rosado, verde agua, mostaza.
FABRICS = [(214.0, 204.0, 184.0), (226.0, 224.0, 218.0), (176.0, 192.0, 210.0), (214.0, 182.0, 176.0), (178.0, 202.0, 188.0), (212.0, 182.0, 112.0)]
LEVEL = 0.5  # relieve del plano del muro; menos es hundido, más es saliente


@dataclass
class FacadeImages:
    color: bytes
    normal: bytes
    orm: bytes
    light: bytes | None = None  # PNG gris: cuánta luz de adentro deja pasar cada píxel de noche (0 = muro)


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
        self.light = np.zeros((height, width), dtype=np.float32)  # luz de adentro que se ve de noche
        # Perfil del entorno que se refleja en los vidrios (cielo arriba, edificios de enfrente abajo): depende de
        # la posición en la lámina, así los paños vecinos de un muro cortina muestran un mismo reflejo continuo.
        # Son bloques de distinto alto y ancho que dan la vuelta a la lámina: se repite sin costura.
        self.skyline = np.empty(width, dtype=np.float32)
        x = 0
        while x < width:
            run = int(self.rng.integers(width // 14, width // 5))
            self.skyline[x : x + run] = self.rng.uniform(0.3, 0.7)
            x += run
        # Marcos: uno que domina en la lámina y algunas ventanas cambiadas por el dueño (otro material).
        self.frames = [FRAME_COLOURS[i] for i in self.rng.permutation(len(FRAME_COLOURS))[:3]]

    def frame_colour(self, base=None, changed: float = 0.22):
        """Color del marco de una ventana: ``base`` (o el dominante de la lámina) y, a veces, otro de los usuales."""
        if self.rng.random() < changed:
            return self.frames[1 + int(self.rng.integers(0, 2))]
        return base if base is not None else self.frames[0]

    def rect(self, x0, y0, x1, y1, color=None, relief=None, rough=None, metal=None, light=None):
        a, b = max(0, int(round(y0))), min(self.h, int(round(y1)))
        c, d = max(0, int(round(x0))), min(self.w, int(round(x1)))
        if b <= a or d <= c:
            return
        if color is not None:
            self.color[a:b, c:d] = color
            self.plain[a:b, c:d] = False
            self.light[a:b, c:d] = 0.0 if light is None else light  # lo opaco tapa la luz de adentro
        elif light is not None:
            self.light[a:b, c:d] = light
        if relief is not None:
            self.relief[a:b, c:d] = relief
        if rough is not None:
            self.rough[a:b, c:d] = rough
        if metal is not None:
            self.metal[a:b, c:d] = metal

    def glass(self, x0, y0, x1, y1, tone: float, depth: float = 0.12, tint=(0.0, 10.0, 22.0), style: str = "window"):
        """Vidrio hundido: refleja el cielo arriba (más claro) y deja ver un interior oscuro abajo.

        ``style``: ``window`` (ventana: se adivina la pieza de atrás, con su cielo iluminado, alguna lámpara y
        muebles en sombra, pintados en perspectiva para dar fondo sin un sombreador propio), ``panel`` (paño de
        muro cortina: reflejo parejo y continuo entre paños, y de noche una planta de oficinas) o ``shop``
        (vitrina: solo reflejo, la mercadería la pinta quien la llama). El vidrio es liso y algo metálico en el
        ORM, así refleja el entorno; el muro sigue áspero.
        """
        a, b = max(0, int(round(y0))), min(self.h, int(round(y1)))
        c, d = max(0, int(round(x0))), min(self.w, int(round(x1)))
        if b <= a or d <= c:
            return
        rng, h, w = self.rng, b - a, d - c
        v = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]  # 0 arriba
        u = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        panel = style == "panel"
        tone = tone + float(rng.uniform(-4.0, 4.0) if panel else rng.uniform(-12.0, 12.0))
        tint = np.asarray(tint, dtype=np.float32) * (float(rng.uniform(0.9, 1.1)) if panel else float(rng.uniform(0.6, 1.3)))
        base = np.array([tone, tone, tone], dtype=np.float32) + tint
        # Interior: la pieza de atrás en perspectiva, más clara arriba (cielo raso iluminado) que abajo.
        light = np.full((h, w), 0.8, dtype=np.float32)
        inside = np.broadcast_to(base * 0.7, (h, w, 3)).copy()
        if style == "window" and h >= 14 and w >= 14:
            room_tint = np.array([float(rng.uniform(1.0, 1.18)), 1.0, float(rng.uniform(0.78, 0.95))], dtype=np.float32)  # paredes cálidas
            left, right = float(rng.uniform(0.12, 0.32)), float(rng.uniform(0.68, 0.88))
            top, bottom = float(rng.uniform(0.16, 0.3)), float(rng.uniform(0.6, 0.78))
            back = (u >= left) & (u <= right) & (v >= top) & (v <= bottom)
            ceiling = ~back & (v < top) & (v / top <= np.minimum(u / left, (1.0 - u) / (1.0 - right)))
            floor = ~back & (v > bottom) & ((1.0 - v) / (1.0 - bottom) <= np.minimum(u / left, (1.0 - u) / (1.0 - right)))
            shade = np.where(back, 1.0, np.where(ceiling, 1.35, np.where(floor, 0.55, 0.78)))
            inside = (base * 0.66 * room_tint)[None, None, :] * shade[..., None]
            light = np.where(back, 0.95, np.where(ceiling, 1.0, np.where(floor, 0.7, 0.85))).astype(np.float32)
            if rng.random() < 0.45:  # lámpara colgando del cielo
                cx, cy, r = float(rng.uniform(0.35, 0.65)), top * 0.6, float(rng.uniform(0.05, 0.09))
                spot = ((u - cx) / r) ** 2 + ((v - cy) / (r * 0.6 * w / h)) ** 2 < 1.0
                inside[spot] = base * 0.55 + np.array([70.0, 62.0, 48.0], dtype=np.float32)
                light[spot] = 1.0
            for _ in range(int(rng.integers(1, 3))):  # muebles en sombra contra la pared del fondo
                f0 = float(rng.uniform(0.0, 0.6))
                f1 = f0 + float(rng.uniform(0.18, 0.45))
                ft = bottom - float(rng.uniform(0.12, 0.4)) * (bottom - top)
                piece = (u >= f0) & (u <= f1) & (v >= ft) & (v <= bottom + 0.08)
                inside[piece] = base * 0.3
                light[piece] = 0.18
        elif panel:
            light[:] = np.where(v < 0.08, 1.0, 0.82)  # tubos de la planta de oficinas, justo bajo la losa
        # Reflejo: cielo sobre la línea del entorno, edificios de enfrente bajo ella; se apaga hacia abajo.
        horizon = np.clip(self.skyline[c:d][None, :] + (0.0 if panel else float(rng.uniform(-0.15, 0.15))), 0.15, 0.85)
        horizon = horizon * (1.0 if panel else 0.8)
        strength = float(rng.uniform(0.55, 0.7)) if panel else float(rng.uniform(0.2, 0.75))
        sky_colour = base * 0.5 + np.array([92.0, 112.0, 138.0], dtype=np.float32) * float(rng.uniform(0.9, 1.15))
        city = base * 0.75 + sky_colour * 0.25
        # El borde del reflejo, difuso en el muro cortina: los paños no son espejos ni quedan a plomo.
        sky = np.clip((horizon - v) / 0.16 + 0.5, 0.0, 1.0) if panel else (v < horizon).astype(np.float32)
        mix = strength * (sky * (1.0 - 0.45 * v / horizon) + (1.0 - sky) * 0.35 * (1.0 - v) ** 1.5)
        if not panel and rng.random() < 0.5:  # brillo en diagonal sobre el vidrio
            k = float(rng.uniform(0.3, 0.9))
            mix = mix + 0.16 * np.exp(-(((u - v * 0.6 - k + 0.3) / 0.07) ** 2))
        mix = np.clip(mix, 0.0, 0.9)[..., None]
        reflected = sky[..., None] * sky_colour + (1.0 - sky[..., None]) * city
        street = np.linspace(0.0, 10.0, h, dtype=np.float32)[:, None, None]  # algo de calle abajo
        self.color[a:b, c:d] = inside * (1.0 - mix) + reflected * mix + street
        self.relief[a:b, c:d] = depth
        self.rough[a:b, c:d] = (0.06 if panel else float(rng.uniform(0.07, 0.16))) + 0.06 * (1.0 - mix[..., 0])
        self.metal[a:b, c:d] = 0.3 if panel else float(rng.uniform(0.3, 0.48))
        self.light[a:b, c:d] = 0.0 if style == "shop" else light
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
        light = None
        if self.light.any():
            out = io.BytesIO()
            Image.fromarray(np.clip(self.light * 255.0, 0, 255).astype(np.uint8), mode="L").save(out, format="PNG", optimize=True)
            light = out.getvalue()
        return FacadeImages(_jpeg(color), normal_from_height(bumps * 255.0, normal_strength, quality=82), _half(orm), light)


def _cells(size: int):
    cell = size // FACADE_BAYS
    for floor in range(FACADE_FLOORS):
        for bay in range(FACADE_BAYS):
            yield bay * cell, floor * cell, cell


def _curtain(sheet: Sheet, x0, y0, x1, y1, frame, home: bool = True):
    """Lo que se ve tras el vidrio: cortina, visillo, persiana o enrollable a medio bajar, o nada.

    ``home``: telas de casa de colores variados; si no, persianas y enrollables grises de oficina. Las telas
    dejan pasar algo de la luz de adentro (de noche brillan suaves); las persianas casi nada.
    """
    rng = sheet.rng
    pick = rng.random()
    fabric = np.asarray(FABRICS[int(rng.integers(0, len(FABRICS)))] if home else (196.0, 198.0, 196.0), dtype=np.float32) * float(rng.uniform(0.85, 1.05))
    if home and pick < 0.3:
        drop = y0 + (y1 - y0) * rng.uniform(0.2, 0.8)
        sheet.rect(x0, y0, x1, drop, color=tuple(fabric), relief=0.14, rough=0.8, metal=0.0, light=0.55)
    elif pick < (0.45 if home else 0.45):
        tone = fabric.mean() * float(rng.uniform(0.85, 0.98))
        drop = y0 + (y1 - y0) * rng.uniform(0.35, 1.0)
        sheet.rect(x0, y0, x1, drop, color=(tone, tone, tone - 8), relief=0.2, rough=0.6, metal=0.0, light=0.12)
        for y in np.arange(y0, drop, max(3.0, frame * 1.6)):  # tablillas de la persiana
            sheet.rect(x0, y, x1, y + max(1.0, frame * 0.4), color=(tone - 46, tone - 46, tone - 50), relief=0.17)
    elif home and pick < 0.58:
        width = (x1 - x0) * rng.uniform(0.12, 0.3)
        for a, b in ((x0, x0 + width), (x1 - width, x1)):  # cortinas recogidas a los lados
            sheet.rect(a, y0, b, y1, color=tuple(fabric * np.array([1.0, 0.97, 0.92], dtype=np.float32)), relief=0.14, rough=0.8, metal=0.0, light=0.5)
    elif home and pick < 0.7:
        # Visillo: tela fina que vela el interior y el reflejo sin taparlos del todo.
        a, b = max(0, int(round(y0))), min(sheet.h, int(round(y1)))
        c, d = max(0, int(round(x0))), min(sheet.w, int(round(x1)))
        if b > a and d > c:
            veil = float(rng.uniform(0.45, 0.65))
            sheet.color[a:b, c:d] = sheet.color[a:b, c:d] * (1.0 - veil) + fabric * 0.95 * veil
            sheet.rough[a:b, c:d] = np.maximum(sheet.rough[a:b, c:d], 0.3)
            sheet.light[a:b, c:d] = np.maximum(sheet.light[a:b, c:d] * 0.8, 0.45)
    elif pick < (0.8 if home else 0.7):
        # Enrollable a medio bajar: un paño liso y su tubo arriba.
        drop = y0 + (y1 - y0) * rng.uniform(0.25, 0.7)
        sheet.rect(x0, y0, x1, drop, color=tuple(fabric * 0.92), relief=0.16, rough=0.75, metal=0.0, light=0.3)
        sheet.rect(x0, drop - max(1.0, frame * 0.5), x1, drop, color=tuple(fabric * 0.7), relief=0.18)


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
        trim = sheet.frame_colour(DARK_FRAME if variant == 2 else None)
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
            # Alternating faded awnings and hanging cloth, baked into the existing PBR atlas.
            bay, floor = x // cell, y // cell
            if (bay + 3 * floor) % 5 == 1:
                for i in range(9):
                    tone = (193, 184, 156) if i % 2 else (95, 129, 125)
                    sheet.rect(left + (i-0.5)*cell/15, top, left + (i+0.5)*cell/15,
                               top + cell*0.14, color=tone, relief=0.85, rough=0.88, metal=0, light=0)
            elif (2 * bay + floor) % 5 == 0:
                for i, tone in enumerate(((196, 202, 208), (108, 129, 147), (173, 145, 132))):
                    a = left + (i + 0.1) * cell * 0.17
                    sheet.rect(a, bottom-cell*0.31, a+cell*0.15, bottom-cell*(0.08 + 0.04*i),
                               color=tone, relief=0.76, rough=0.95, metal=0, light=0)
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
            sheet.glass(x, top, x + cell, bottom, tone, depth=0.3, tint=(0.0, 17.0, 27.0), style="panel")
            sheet.rect(x, bottom, x + cell, y + cell, color=(84.0 + tone * 0.1, 96.0 + tone * 0.1, 110.0 + tone * 0.1), relief=0.34, rough=0.22, metal=0.4)  # antepecho opaco
            for a in (x, x + cell / 2):
                sheet.rect(a - thin, y, a + thin, y + cell, color=(52.0, 56.0, 62.0), relief=0.62, rough=0.35, metal=0.7)  # montantes
            sheet.rect(x, y, x + cell, y + thin * 1.5, color=(52.0, 56.0, 62.0), relief=0.55, rough=0.35, metal=0.7)
        elif variant == 1:
            top, bottom = y + cell * 0.2, y + cell * 0.7
            sheet.glass(x, top, x + cell, bottom, tone - 26, depth=0.2, tint=(0.0, 12.0, 20.0), style="panel")
            for a in (x, x + cell / 3, x + 2 * cell / 3):
                sheet.rect(a - thin / 2, top, a + thin / 2, bottom, color=(40.0, 42.0, 46.0), relief=0.3, rough=0.4, metal=0.6)
            sheet.rect(x, top - thin, x + cell, top, color=(150.0, 154.0, 158.0), relief=0.6)
            sheet.rect(x, bottom, x + cell, bottom + thin * 1.5, color=(150.0, 154.0, 158.0), relief=0.66)
        else:
            left, right, top, bottom = x + cell * 0.14, x + cell * 0.86, y + cell * 0.16, y + cell * 0.74
            sheet.glass(left, top, right, bottom, tone - 34, depth=0.06, tint=(0.0, 12.0, 26.0))
            _curtain(sheet, left, top, right, bottom, thin, home=False)
            sheet.rect((left + right) / 2 - thin / 2, top, (left + right) / 2 + thin / 2, bottom, color=(60.0, 62.0, 66.0), relief=0.2, rough=0.4, metal=0.5)
            sheet.rect(x, y, x + cell * 0.08, y + cell, color=(206.0, 204.0, 198.0), relief=0.8)  # pilar
            sheet.rect(x + cell * 0.92, y, x + cell, y + cell, color=(206.0, 204.0, 198.0), relief=0.8)
            sheet.rect(x, y, x + cell, y + cell * 0.07, color=(200.0, 198.0, 192.0), relief=0.9)  # losa
    return sheet.finish(grain=2.5 if variant < 2 else 5.0, stains=4.0, normal_strength=4.0)


@functools.lru_cache(maxsize=None)
def ground_floor(kind: str = "residential", width: int = 1024, height: int = 256, bars: bool = True, gate: bool = True) -> FacadeImages:
    """Planta baja: cuatro módulos en una fila.

    ``house``: puerta, ventanas con reja y portón de cochera. ``residential`` (edificio): lo mismo sin portón.
    ``office``: acceso vidriado. ``house_shutters``: casa con rejas y cortinas metálicas (ver ``house_shutters``).
    ``bars=False``: sin rejas en ventanas ni puerta. ``gate=False``: sin portón pintado (el portón va aparte, como
    pieza, donde llega un acceso vehicular: ver ``mapgen.groundfloor``); con rejas, la puerta lleva reja delante.
    """
    if kind == "house_shutters":
        return house_shutters(width, height, gate=gate)
    cell = width // FACADE_BAYS
    if kind == "office":
        sheet = Sheet(width, height, 61, wall=(196.0, 196.0, 194.0), rough=0.6)
        thin = max(2.0, cell / 60)
        for bay in range(FACADE_BAYS):
            x = bay * cell
            sheet.glass(x + cell * 0.06, height * 0.14, x + cell * 0.94, height * 0.97, 70.0 + 10.0 * bay, depth=0.1, tint=(0.0, 22.0, 40.0), style="panel")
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
    sheet = Sheet(width, height, (53 if kind == "house" else 57) + (0 if bars else 2) + (0 if gate else 4))
    frame = max(2.0, cell / 44)
    modern = bars and not gate  # la variante nueva: también la puerta tras una reja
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
            if modern:
                _bars(sheet, left, top, right, bottom, frame, 6, (0.2, 0.5, 0.8))  # puerta de reja delante
            sheet.rect(left - frame * 5, bottom, right + frame * 5, height, color=(176.0, 172.0, 166.0), relief=0.9)
        elif bay == 2 and kind == "house" and gate:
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
            if bars:
                for a in np.linspace(left, right, 7):
                    sheet.rect(a - frame * 0.35, top, a + frame * 0.35, bottom, color=(34.0, 34.0, 36.0), relief=0.44, rough=0.5, metal=0.8)
                for b in (top + (bottom - top) * 0.25, top + (bottom - top) * 0.75):
                    sheet.rect(left, b - frame * 0.35, right, b + frame * 0.35, color=(34.0, 34.0, 36.0), relief=0.44, rough=0.5, metal=0.8)
            else:  # sin reja: marco con un parteluz
                sheet.rect((left + right) / 2 - frame * 0.5, top, (left + right) / 2 + frame * 0.5, bottom, color=FRAME, relief=0.6)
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
def shopfront(closed: bool = False) -> tuple[FacadeImages, bytes]:
    """Zócalo comercial con relieve: (láminas, luz propia en JPEG).

    Cuatro locales distintos en una fila: vitrina con puerta, vitrina con la cortina metálica a medio bajar,
    vitrina con antepecho de azulejo y un local de marcos de madera. La franja de arriba es un tablero liso, sin letrero
    pintado: los letreros con el nombre de cada local los pone ``mapgen.streetlife`` encima.
    ``closed``: la misma fila con dos locales de cortina metálica bajada hasta el suelo (cerrados o en arriendo), que de
    noche no dejan ver luz.
    """
    width, height = SHOPFRONT_SIZE
    cell = width // FACADE_BAYS
    sheet = Sheet(width, height, 73 if closed else 67, rough=0.8)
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
                sheet.glass(x0, g_top + frame * 2, x1, g_bottom - frame, 50.0, depth=0.18, tint=(4.0, 12.0, 20.0), style="shop")
                lit(x0, g_top + frame * 2, x1, g_bottom - frame, 0.9)
                for xx in np.linspace(x0, x1, 4)[1:-1]:
                    sheet.rect(xx - frame / 2, g_top, xx + frame / 2, g_bottom, color=wood, relief=0.6, rough=0.6)
                    glow[int(g_top) : int(g_bottom), int(xx - frame / 2) : int(xx + frame / 2) + 1] = 0.0
                sheet.rect(x0, g_top + (g_bottom - g_top) * 0.3, x1, g_top + (g_bottom - g_top) * 0.3 + frame, color=wood, relief=0.6, rough=0.6)
            sheet.glass(mid - cell * 0.1, g_top + frame * 2, mid + cell * 0.1, height, 58.0, depth=0.14, tint=(4.0, 12.0, 20.0), style="shop")
            lit(mid - cell * 0.1, g_top + frame * 2, mid + cell * 0.1, height, 0.6)
            for x0, x1 in ((left + frame * 2, mid - cell * 0.13), (mid + cell * 0.13, right - frame * 2)):
                sheet.rect(x0, g_bottom + frame, x1, height - frame, color=(84.0, 54.0, 34.0), relief=0.55, rough=0.6)  # tablero bajo
            continue
        sheet.glass(left + frame, g_top, right - frame, g_bottom, 52.0 + 6.0 * bay, depth=0.16, tint=(0.0, 12.0, 24.0), style="shop")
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
        sheet.glass(door, g_top, door + door_w, height, 60.0, depth=0.12, tint=(0.0, 12.0, 24.0), style="shop")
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
        if closed and bay in (0, 2):
            # Cortina metálica bajada hasta el suelo, con su cajón arriba y el candado abajo.
            tone = 164.0 if bay == 0 else 138.0
            _slats(sheet, left, g_top, right, height, tone, height / 46, metal=0.7, relief=0.5)
            sheet.rect(left, g_top - frame, right, g_top + frame * 2, color=(120.0, 122.0, 126.0), relief=0.62, rough=0.4, metal=0.7)
            sheet.rect(left, height - frame * 3, right, height - frame * 1.5, color=(90.0, 92.0, 96.0), relief=0.55, rough=0.4, metal=0.8)
            mid = (left + right) / 2
            sheet.rect(mid - frame * 1.5, height - frame * 6, mid + frame * 1.5, height - frame * 3, color=(60.0, 60.0, 62.0), relief=0.6, metal=0.9)
            glow[int(g_top) :, int(left) : int(right) + 1] = 0.0
            continue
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


GARAGE_SIZE = (1024, 224)  # cuatro portones de 2,7 x 2,25 m en una fila


@functools.lru_cache(maxsize=None)
def garage_doors() -> FacadeImages:
    """Lámina compartida de portones de garaje, uno por celda: seccional de paneles, cortina metálica enrollable,
    tablas de madera y plancha de fierro con nervios. Todas las casas usan esta misma lámina (ver ``mapgen.groundfloor``)."""
    width, height = GARAGE_SIZE
    cell = width // 4
    sheet = Sheet(width, height, 181, wall=(120.0, 118.0, 114.0), rough=0.8)
    frame = max(2.0, cell / 60)
    for style in range(4):
        x0, x1 = style * cell + frame * 2, (style + 1) * cell - frame * 2
        top, bottom = frame * 2, height
        sheet.rect(style * cell, 0, (style + 1) * cell, height, color=FRAME, relief=0.75)  # marco
        if style == 0:  # seccional: paneles horizontales con relieve, claro
            sheet.rect(x0, top, x1, bottom, color=(224.0, 222.0, 216.0), relief=0.42, rough=0.5, metal=0.2)
            for y in np.linspace(top, bottom, 5)[1:-1]:
                sheet.rect(x0, y - frame * 0.6, x1, y + frame * 0.6, color=(170.0, 168.0, 162.0), relief=0.36, rough=0.5, metal=0.2)
            for y0, y1 in zip(np.linspace(top, bottom, 5)[:-1], np.linspace(top, bottom, 5)[1:]):
                for xa, xb in zip(np.linspace(x0, x1, 5)[:-1], np.linspace(x0, x1, 5)[1:]):
                    sheet.rect(xa + frame * 2, y0 + frame * 2.5, xb - frame * 2, y1 - frame * 2.5, color=(214.0, 212.0, 206.0), relief=0.46, rough=0.5, metal=0.2)
        elif style == 1:  # cortina metálica enrollable con cajón
            _slats(sheet, x0, top + frame * 6, x1, bottom, 168.0, max(3.0, height / 44), metal=0.7, relief=0.4)
            sheet.rect(x0 - frame, top, x1 + frame, top + frame * 6, color=(146.0, 148.0, 152.0), relief=0.7, rough=0.4, metal=0.7)
        elif style == 2:  # tablas verticales de madera, con travesaños
            sheet.rect(x0, top, x1, bottom, color=(124.0, 86.0, 56.0), relief=0.4, rough=0.7)
            for xa in np.arange(x0, x1, cell / 14):
                tone = float(sheet.rng.uniform(0.85, 1.1))
                sheet.rect(xa + 1, top, xa + cell / 14 - 1, bottom, color=(128.0 * tone, 88.0 * tone, 58.0 * tone), relief=0.42, rough=0.7)
            for y in (top + (bottom - top) * 0.15, top + (bottom - top) * 0.82):
                sheet.rect(x0, y, x1, y + frame * 3, color=(104.0, 72.0, 46.0), relief=0.46, rough=0.7)
            sheet.rect((x0 + x1) / 2 - frame * 0.4, top, (x0 + x1) / 2 + frame * 0.4, bottom, color=(70.0, 48.0, 32.0), relief=0.36)
        else:  # plancha de fierro pintada, con nervios verticales y una puerta peatonal
            sheet.rect(x0, top, x1, bottom, color=(72.0, 92.0, 80.0), relief=0.42, rough=0.55, metal=0.5)
            for xa in np.arange(x0 + cell / 20, x1, cell / 10):
                sheet.rect(xa - frame * 0.5, top, xa + frame * 0.5, bottom, color=(56.0, 74.0, 64.0), relief=0.48, rough=0.55, metal=0.5)
            door = x0 + (x1 - x0) * 0.62
            sheet.rect(door, top + (bottom - top) * 0.12, door + frame, bottom, color=(36.0, 44.0, 40.0), relief=0.3)
            sheet.rect(door + (x1 - x0) * 0.2, top + (bottom - top) * 0.55, door + (x1 - x0) * 0.2 + frame * 2, top + (bottom - top) * 0.6,
                       color=(190.0, 188.0, 180.0), relief=0.5, metal=0.9)  # fmt: skip
    return sheet.finish(grain=3.0, stains=6.0, normal_strength=4.0)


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


# ------------------------------------------------------------------ más tipos de fachada
#
# Variantes que se suman a las de siempre, en las mismas láminas de 4 x 4 módulos (así el reparto de ventanas, la
# luz de noche y el color por vértice funcionan igual). Cuál toca a cada edificio lo decide ``mapgen.facade_types``.

ALU = (88.0, 90.0, 94.0)  # perfil de aluminio anodizado
IRON = (34.0, 34.0, 36.0)  # fierro pintado de negro


def _frame(sheet: Sheet, left, top, right, bottom, frame, trim, mullion: bool = True):
    """Marco de la ventana por los cuatro lados y, si se pide, un montante al medio."""
    for a, b, c, d in ((left, top, right, top + frame), (left, bottom - frame, right, bottom), (left, top, left + frame, bottom), (right - frame, top, right, bottom)):
        sheet.rect(a, b, c, d, color=trim, relief=0.3, rough=0.5, metal=0.4 if trim is ALU else 0.0)
    if mullion:
        mid = (left + right) / 2
        sheet.rect(mid - frame / 2, top, mid + frame / 2, bottom, color=trim, relief=0.3, rough=0.5, metal=0.4 if trim is ALU else 0.0)


def _bars(sheet: Sheet, left, top, right, bottom, frame, count: int = 6, rails=(0.25, 0.75), points: bool = False):
    """Reja de fierro delante del vidrio: barrotes verticales, travesaños y, si se pide, puntas arriba."""
    for a in np.linspace(left, right, count + 1):
        sheet.rect(a - frame * 0.35, top, a + frame * 0.35, bottom, color=IRON, relief=0.46, rough=0.5, metal=0.8)
        if points:
            sheet.rect(a - frame * 0.8, top - frame * 1.6, a + frame * 0.8, top, color=IRON, relief=0.5, rough=0.5, metal=0.8)
    for rail in rails:
        b = top + (bottom - top) * rail
        sheet.rect(left, b - frame * 0.35, right, b + frame * 0.35, color=IRON, relief=0.46, rough=0.5, metal=0.8)


def _slats(sheet: Sheet, left, top, right, bottom, tone: float, pitch: float, metal: float = 0.4, relief: float = 0.36):
    """Persiana o cortina enrollable bajada de ``top`` a ``bottom``: tablillas horizontales con su junta."""
    if bottom <= top:
        return
    sheet.rect(left, top, right, bottom, color=(tone, tone, tone + 2), relief=relief, rough=0.45, metal=metal)
    for y in np.arange(top + pitch * 0.7, bottom, pitch):
        sheet.rect(left, y, right, y + max(1.0, pitch * 0.22), color=(tone - 40, tone - 40, tone - 38), relief=relief - 0.04, rough=0.45, metal=metal)


def _floor_lines(sheet: Sheet, size: int, color, relief: float, share: float = 1 / 30):
    cell = size // FACADE_FLOORS
    for floor in range(FACADE_FLOORS):
        sheet.rect(0, floor * cell, size, floor * cell + max(2.0, cell * share), color=color, relief=relief)


@functools.lru_cache(maxsize=None)
def social_block(size: int = 1024) -> FacadeImages:
    """Bloque de vivienda social: muro liso sin molduras, ventanas chicas iguales en todos los pisos, una ventanita
    de baño y la caja de escala con su franja de ventanas, y la losa a la vista en cada piso."""
    sheet = Sheet(size, size, 131, rough=0.92)
    for x, y, cell in _cells(size):
        rng = sheet.rng
        frame = max(2.0, cell / 60)
        bay = x // cell
        if bay == 1:  # baño o cocina: ventanita alta
            left, right, top, bottom = x + cell * 0.4, x + cell * 0.6, y + cell * 0.22, y + cell * 0.38
        elif bay == 3:  # caja de escala: franja angosta, a medio piso
            left, right, top, bottom = x + cell * 0.42, x + cell * 0.58, y + cell * 0.08, y + cell * 0.62
        else:
            left, right, top, bottom = x + cell * 0.3, x + cell * 0.7, y + cell * 0.24, y + cell * 0.64
        sheet.glass(left, top, right, bottom, float(rng.integers(36, 66)), depth=0.2)
        if bay != 3:
            _curtain(sheet, left, top, right, bottom, frame)
        _frame(sheet, left, top, right, bottom, frame, ALU, mullion=bay != 1)
        if bay == 3:
            for k in range(1, 4):  # bloques de vidrio o celosía de la escala
                b = top + (bottom - top) * k / 4
                sheet.rect(left, b - frame / 2, right, b + frame / 2, color=ALU, relief=0.3, rough=0.5, metal=0.4)
        else:
            sheet.rect(left - frame * 2, bottom, right + frame * 2, bottom + frame * 2.2, color=(196.0, 194.0, 190.0), relief=0.72)  # alféizar de hormigón
        if bay in (0, 2) and rng.random() < 0.3:
            _bars(sheet, left, top, right, bottom, frame, 5, (0.5,))  # protecciones que puso cada vecino
    _floor_lines(sheet, size, (200.0, 198.0, 194.0), 0.6, 1 / 14)  # canto de la losa
    return sheet.finish(grain=4.0, stains=10.0)


@functools.lru_cache(maxsize=None)
def shuttered(size: int = 1024) -> FacadeImages:
    """Vivienda con persianas enrollables: cajón sobre cada ventana y la persiana a distinta altura (algunas cerradas)."""
    sheet = Sheet(size, size, 137)
    for x, y, cell in _cells(size):
        rng = sheet.rng
        frame = max(2.0, cell / 48)
        left, right, top, bottom = x + cell * 0.24, x + cell * 0.76, y + cell * 0.26, y + cell * 0.76
        sheet.rect(left - frame * 3, top - frame * 9, right + frame * 3, bottom + frame, color=FRAME, relief=0.6)  # vano con moldura
        sheet.glass(left, top, right, bottom, float(rng.integers(34, 66)))
        _curtain(sheet, left, top, right, bottom, frame)
        _frame(sheet, left, top, right, bottom, frame, (226.0, 226.0, 224.0))
        tone = float(rng.integers(170, 222))
        drop = top + (bottom - top) * float(rng.choice([0.0, 0.15, 0.35, 0.6, 0.85, 1.0, 1.0]))
        _slats(sheet, left + frame, top, right - frame, drop, tone, max(3.0, cell / 52), metal=0.25)
        sheet.rect(left - frame * 2, top - frame * 8, right + frame * 2, top, color=(tone - 8, tone - 8, tone - 6), relief=0.7, rough=0.45, metal=0.25)  # cajón
        sheet.rect(left - frame * 4, bottom + frame, right + frame * 4, bottom + frame * 3, color=(204.0, 200.0, 192.0), relief=0.85)  # alféizar
    _floor_lines(sheet, size, (212.0, 208.0, 200.0), 0.64)
    return sheet.finish()


@functools.lru_cache(maxsize=None)
def loggia(size: int = 1024) -> FacadeImages:
    """Logias: cada módulo es un balcón metido en el edificio, con antepecho macizo al frente y la puerta-ventana al
    fondo, en sombra."""
    sheet = Sheet(size, size, 139)
    for x, y, cell in _cells(size):
        rng = sheet.rng
        frame = max(2.0, cell / 48)
        left, right, top, bottom = x + cell * 0.1, x + cell * 0.9, y + cell * 0.1, y + cell * 0.97
        sheet.rect(left, top, right, bottom, color=(184.0, 180.0, 172.0), relief=0.1, rough=0.9)  # muro del fondo, hundido
        sheet.plain[int(top) : int(bottom), int(left) : int(right)] = True
        door_l, door_r = left + (right - left) * 0.18, left + (right - left) * 0.68
        sheet.glass(door_l, top + cell * 0.08, door_r, bottom, float(rng.integers(30, 56)), depth=0.02)
        _curtain(sheet, door_l, top + cell * 0.08, door_r, bottom, frame)
        _frame(sheet, door_l, top + cell * 0.08, door_r, bottom, frame, ALU)
        # Antepecho macizo con su remate, y a veces una maceta o ropa colgada asomando.
        rail = y + cell * 0.62
        sheet.rect(left - frame, rail, right + frame, bottom, color=WALL, relief=0.5, rough=0.88)
        sheet.plain[int(rail) : int(bottom), int(left) : int(right)] = True
        sheet.rect(left - frame * 2, rail - frame * 1.5, right + frame * 2, rail + frame, color=(210.0, 206.0, 198.0), relief=0.66)
        if rng.random() < 0.35:
            px = left + (right - left) * rng.uniform(0.05, 0.75)
            green = float(rng.integers(60, 100))
            sheet.rect(px, rail - cell * 0.12, px + cell * 0.14, rail - frame * 1.5, color=(green * 0.6, green, green * 0.45), relief=0.6, rough=0.95)
    _floor_lines(sheet, size, (214.0, 210.0, 202.0), 0.7)
    return sheet.finish(shadow=0.6)


@functools.lru_cache(maxsize=None)
def cladding(size: int = 1024) -> FacadeImages:
    """Revestimiento de placas (paneles compuestos o fibrocemento) con juntas hundidas y ventanas largas de aluminio."""
    sheet = Sheet(size, size, 149, wall=(220.0, 220.0, 216.0), rough=0.45)
    cell = size // FACADE_BAYS
    pw, ph = cell / 2, cell / 3  # placas de 1,5 m por 1,2 m
    for row in range(int(size / ph) + 1):
        for col in range(int(size / pw) + 1):
            tone = float(sheet.rng.choice([0.0, 0.0, -10.0, 8.0]))
            sheet.rect(col * pw + 1.5, row * ph + 1.5, (col + 1) * pw - 1.5, (row + 1) * ph - 1.5, color=(220.0 + tone, 220.0 + tone, 216.0 + tone),
                       relief=0.56, rough=0.4, metal=0.25)  # fmt: skip
    sheet.plain[:] = True
    for x, y, cell in _cells(size):
        rng = sheet.rng
        frame = max(2.0, cell / 64)
        left, right, top, bottom = x + cell * 0.06, x + cell * 0.94, y + ph * 1.0, y + ph * 2.0
        sheet.glass(left, top, right, bottom, float(rng.integers(50, 86)), depth=0.24, tint=(0.0, 16.0, 30.0))
        _curtain(sheet, left, top, right, bottom, frame)
        _frame(sheet, left, top, right, bottom, frame, ALU)
        sheet.rect(left - frame, bottom, right + frame, bottom + frame * 1.5, color=(120.0, 122.0, 126.0), relief=0.7, rough=0.35, metal=0.7)  # botaguas
    return sheet.finish(grain=2.0, stains=4.0, normal_strength=4.0)


def _bricks(sheet: Sheet, x0: float, y0: float, x1: float, y1: float, course: float, length: float, relief: float = 0.56, base=(236.0, 214.0, 200.0)):
    """Aparejo de soga en el rectángulo dado: cada ladrillo con su tono, la junta hundida queda del color del muro."""
    row = 0
    for y in np.arange(y0, y1, course):
        shift = (row % 2) * length / 2
        for x in np.arange(x0 - shift, x1, length):
            tone = float(sheet.rng.uniform(0.84, 1.1))
            sheet.rect(max(x0, x + 1.5), y + 1.5, min(x1, x + length - 1.5), min(y1, y + course - 1.5), color=(base[0] * tone, base[1] * tone, base[2] * tone), relief=relief)
        row += 1


@functools.lru_cache(maxsize=None)
def brick(variant: int = 0, size: int = 1024) -> FacadeImages:
    """Ladrillo a la vista. 0: ventanas verticales con dintel de ladrillo parado y alféizar. 1: ventanas anchas de
    marco oscuro y una hilada saliente en cada piso."""
    sheet = Sheet(size, size, 151 + variant, wall=(206.0, 200.0, 194.0), rough=0.92)
    cell = size // FACADE_BAYS
    course = cell / 16  # unos 20 cm por hilada: se lee de lejos sin vibrar
    _bricks(sheet, 0, 0, size, size, course, cell / 4.5)
    sheet.plain[:] = True
    for x, y, cell in _cells(size):
        rng = sheet.rng
        frame = max(2.0, cell / 50)
        if variant == 0:
            left, right, top, bottom = x + cell * 0.28, x + cell * 0.72, y + course * 4, y + course * 12
        else:
            left, right, top, bottom = x + cell * 0.1, x + cell * 0.9, y + course * 5, y + course * 11
        sheet.rect(left - frame, top - frame, right + frame, bottom + frame, color=(150.0, 140.0, 132.0), relief=0.4)  # mocheta
        sheet.glass(left, top, right, bottom, float(rng.integers(34, 66)))
        _curtain(sheet, left, top, right, bottom, frame)
        _frame(sheet, left, top, right, bottom, frame, FRAME if variant == 0 else DARK_FRAME)
        if variant == 0:
            for a in np.arange(left - frame * 2, right + frame * 2, course * 0.55):  # dintel de ladrillos parados
                tone = float(rng.uniform(0.82, 1.05))
                sheet.rect(a + 1, top - course * 1.4, a + course * 0.55 - 1, top - frame, color=(230.0 * tone, 206.0 * tone, 192.0 * tone), relief=0.64)
            sheet.rect(left - frame * 3, bottom + frame, right + frame * 3, bottom + course * 0.9, color=(214.0, 200.0, 190.0), relief=0.82)  # alféizar de canto
        else:
            sheet.rect(left - frame, bottom + frame, right + frame, bottom + course * 0.7, color=(120.0, 120.0, 122.0), relief=0.75, rough=0.4, metal=0.5)  # botaguas
    if variant == 1:
        floor_cell = size // FACADE_FLOORS
        for floor in range(FACADE_FLOORS):  # hilada saliente que marca la losa
            _bricks(sheet, 0, floor * floor_cell, size, floor * floor_cell + course, course, cell / 4.5, relief=0.7)
    return sheet.finish(grain=4.0, stains=8.0, normal_strength=4.5)


@functools.lru_cache(maxsize=None)
def concrete(variant: int = 0, size: int = 1024) -> FacadeImages:
    """Hormigón a la vista. 0: moldaje de tablas (vetas horizontales), ventanas hundidas en vanos profundos.
    1: moldaje de placas con sus juntas y perforaciones de amarre, ventanas en franja entre antepechos."""
    sheet = Sheet(size, size, 157 + variant, wall=(178.0, 177.0, 172.0), rough=0.9)
    cell = size // FACADE_BAYS
    if variant == 0:
        board = cell / 22  # tablas de unos 15 cm
        for y in np.arange(0, size, board):
            sheet.color[int(y) : int(y + board)] += float(sheet.rng.uniform(-7, 7))
            sheet.rect(0, y, size, y + max(1.0, board * 0.12), color=(150.0, 149.0, 145.0), relief=0.46)
        sheet.plain[:] = True
        for x, y, cell in _cells(size):
            rng = sheet.rng
            frame = max(2.0, cell / 60)
            left, right, top, bottom = x + cell * 0.22, x + cell * 0.78, y + cell * 0.2, y + cell * 0.7
            sheet.rect(left - frame * 3, top - frame * 3, right + frame * 3, bottom + frame * 3, color=(120.0, 120.0, 118.0), relief=0.22)  # vano profundo
            sheet.glass(left, top, right, bottom, float(rng.integers(34, 62)), depth=0.04)
            _curtain(sheet, left, top, right, bottom, frame)
            _frame(sheet, left, top, right, bottom, frame, DARK_FRAME)
    else:
        pw, ph = cell / 2, cell / 2  # placas de moldaje de 1,2 x 1,2 m aprox.
        for row in range(int(size / ph)):
            for col in range(int(size / pw)):
                sheet.color[int(row * ph) : int((row + 1) * ph), int(col * pw) : int((col + 1) * pw)] += float(sheet.rng.uniform(-8, 8))
                for fx in (0.2, 0.8):
                    for fy in (0.2, 0.8):
                        cx, cy = col * pw + pw * fx, row * ph + ph * fy
                        sheet.rect(cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5, color=(120.0, 119.0, 116.0), relief=0.4)  # perforación de amarre
        for k in range(int(size / pw) + 1):
            sheet.rect(k * pw - 1, 0, k * pw + 1, size, color=(150.0, 149.0, 145.0), relief=0.46)
        for k in range(int(size / ph) + 1):
            sheet.rect(0, k * ph - 1, size, k * ph + 1, color=(150.0, 149.0, 145.0), relief=0.46)
        sheet.plain[:] = True
        for x, y, cell in _cells(size):
            rng = sheet.rng
            frame = max(2.0, cell / 60)
            top, bottom = y + cell * 0.32, y + cell * 0.74
            sheet.glass(x, top, x + cell, bottom, float(rng.integers(34, 64)), depth=0.18, tint=(0.0, 12.0, 26.0))
            _curtain(sheet, x + cell * 0.04, top, x + cell * 0.96, bottom, frame)
            for a in (x, x + cell / 2):
                sheet.rect(a - frame / 2, top, a + frame / 2, bottom, color=DARK_FRAME, relief=0.3, rough=0.5)
            sheet.rect(x, bottom, x + cell, bottom + frame * 2, color=(140.0, 139.0, 136.0), relief=0.7)  # canto del antepecho
    return sheet.finish(grain=5.0, stains=14.0, normal_strength=4.0)


@functools.lru_cache(maxsize=None)
def house_shutters(width: int = 1024, height: int = 256, gate: bool = True) -> FacadeImages:
    """Planta baja de casa con cortinas metálicas: puerta tras una reja, ventana con persiana a medio bajar y reja,
    portón de cortina metálica enrollable y una ventana de reja con puntas. ``gate=False``: otra ventana con
    persiana en lugar del portón (el portón va como pieza aparte, ver ``mapgen.groundfloor``)."""
    cell = width // FACADE_BAYS
    sheet = Sheet(width, height, 163 if gate else 167)
    frame = max(2.0, cell / 44)
    for bay in range(FACADE_BAYS):
        x = bay * cell
        if bay == 0:
            left, right, top, bottom = x + cell * 0.32, x + cell * 0.68, height * 0.2, height * 0.95
            sheet.rect(left - frame * 3, top - frame * 4, right + frame * 3, bottom, color=FRAME, relief=0.66)
            sheet.rect(left, top, right, bottom, color=(110.0, 82.0, 60.0), relief=0.28, rough=0.55)  # puerta de madera
            _bars(sheet, left, top, right, bottom, frame, 6, (0.2, 0.5, 0.8))  # puerta de reja delante
            sheet.rect(left - frame * 5, bottom, right + frame * 5, height, color=(176.0, 172.0, 166.0), relief=0.9)
        elif bay == 2 and gate:
            # Portón de cortina metálica enrollable, con su cajón arriba.
            left, right, top, bottom = x + cell * 0.08, x + cell * 0.92, height * 0.3, height * 0.97
            sheet.rect(left - frame * 2, top - frame * 6, right + frame * 2, bottom, color=FRAME, relief=0.6)
            _slats(sheet, left, top, right, bottom, 168.0, max(3.0, height / 40), metal=0.7, relief=0.4)
            sheet.rect(left - frame, top - frame * 5, right + frame, top, color=(150.0, 152.0, 154.0), relief=0.75, rough=0.4, metal=0.7)
        else:
            left, right, top, bottom = x + cell * 0.24, x + cell * 0.76, height * 0.24, height * 0.68
            sheet.rect(left - frame * 3, top - frame * 3, right + frame * 3, bottom + frame, color=FRAME, relief=0.62)
            sheet.glass(left, top, right, bottom, 46.0 + 6.0 * bay)
            _curtain(sheet, left, top, right, bottom, frame)
            if bay in (1, 2):
                _slats(sheet, left, top, right, top + (bottom - top) * (0.55 if bay == 1 else 0.85), 196.0 - 14.0 * (bay - 1), max(3.0, height / 52), metal=0.5)
                _bars(sheet, left, top, right, bottom, frame, 6)
            else:
                _bars(sheet, left, top, right, bottom, frame, 7, (0.15, 0.85), points=True)
            sheet.rect(left - frame * 4, bottom + frame, right + frame * 4, bottom + frame * 3, color=(204.0, 200.0, 192.0), relief=0.85)
    sheet.rect(0, 0, width, height * 0.05, color=(212.0, 208.0, 200.0), relief=0.74)
    a, b = int(height * 0.86), height
    wall = sheet.plain[a:b]
    sheet.color[a:b][wall] *= 0.78
    sheet.relief[a:b][wall] = 0.58
    return sheet.finish()


# Índices de las variantes nuevas dentro de ``VARIANTS`` (las de antes conservan el suyo).
SOCIAL_VARIANT, SHUTTER_VARIANT, LOGGIA_VARIANT = 3, 4, 5
CLADDING_VARIANT = 3
VARIANTS["residential"] += [social_block, shuttered, loggia]
VARIANTS["office"] += [cladding]
VARIANTS["brick"] = [lambda: brick(0), lambda: brick(1)]
VARIANTS["concrete"] = [lambda: concrete(0), lambda: concrete(1)]
