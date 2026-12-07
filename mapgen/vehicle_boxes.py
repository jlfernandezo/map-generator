"""Cajas orientadas (OBB) de vehículos: la última revisión para que ningún vehículo de la escena toque a otro.

El tránsito (``mapgen.traffic``) ya ordena los vehículos por pista, pero hay choques que solo se ven en planta y en
altura con todo junto: dos calles que se unen en ángulo cerrado, un bus largo que en una curva asoma a la pista
vecina, un auto estacionado en una playa, un paradero al borde de la calzada o la rampa baja de un puente vecino.
Esta revisión no mira de dónde viene cada vehículo: toma la caja de cada uno (largo, ancho y alto, girada según su
rumbo) y, en orden de prioridad, quita los que tocan a algo ya aceptado. Las reglas sirven en cualquier ciudad.

* Dos cajas chocan si se cruzan en planta (teorema del eje separador, con un margen) y además en altura: un auto
  en un puente no choca con el que pasa abajo.
* Los obstáculos fijos (autos estacionados, paraderos) no se quitan nunca: se quita el vehículo que los toca.
* Un tablero de puente o viaducto choca con un vehículo que no va sobre él cuando su losa (de ``DECK_THICK`` de
  espesor) baja hasta la altura del vehículo; uno que va encima (a menos de ``RIDE`` de su calzada) no cuenta.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import vehicles

# Alto de cada tipo de vehículo (m), para decidir si dos cajas que se cruzan en planta también se cruzan en altura.
HEIGHTS = {**vehicles.HEIGHTS, "parked": 1.95, "shelter": 2.6}  # alto de cada tipo (los de ``mapgen.vehicles``)
DECK_THICK = 1.4  # espesor de la losa de un tablero con sus vigas
RIDE = 0.6  # a menos de esto de la calzada de un tablero, el vehículo va sobre él
CELL = 16.0  # lado de la grilla de búsqueda (más que el largo de un bus)


@dataclass
class Box:
    """Caja de un vehículo u obstáculo: centro, rumbo unitario (dx, dy), largo, ancho y altura de base y de techo.

    ``z0`` en ``None`` es «a nivel del suelo, altura desconocida»: choca con todo lo que no vaya sobre un puente."""

    x: float
    y: float
    dx: float
    dy: float
    length: float
    width: float
    z0: float | None = None
    z1: float | None = None
    raised: bool = False  # va sobre un tablero
    edge: int | None = None  # tramo del grafo por el que va (para no chocar con su propio tablero)

    def corners(self, grow: float = 0.0) -> np.ndarray:
        hl, hw = self.length / 2 + grow, self.width / 2 + grow
        ux, uy, vx, vy = self.dx * hl, self.dy * hl, -self.dy * hw, self.dx * hw
        x, y = self.x, self.y
        return np.array([[x + ux + vx, y + uy + vy], [x + ux - vx, y + uy - vy], [x - ux - vx, y - uy - vy], [x - ux + vx, y - uy + vy]])

    def samples(self) -> np.ndarray:
        """Puntos de la planta para medir la altura de un tablero encima: esquinas, centro y mitades de los lados."""
        c = self.corners()
        return np.vstack([c, (c + np.roll(c, -1, axis=0)) / 2, [[self.x, self.y]]])


def box(x: float, y: float, yaw: float, length: float, width: float, kind: str = "sedan", z: float | None = None, raised: bool = False,
        edge: int | None = None) -> Box:  # fmt: skip
    height = HEIGHTS.get(kind, 2.0)
    return Box(x, y, math.cos(yaw), math.sin(yaw), length, width, z, None if z is None else z + height, raised, edge)


def overlap_2d(a: Box, b: Box, margin: float = 0.0) -> bool:
    """Si las plantas de dos cajas se tocan (o quedan a menos de ``margin``): teorema del eje separador."""
    if math.hypot(a.x - b.x, a.y - b.y) > (math.hypot(a.length, a.width) + math.hypot(b.length, b.width)) / 2 + margin:
        return False
    ca, cb = a.corners(margin / 2), b.corners(margin / 2)
    for ux, uy in ((a.dx, a.dy), (-a.dy, a.dx), (b.dx, b.dy), (-b.dy, b.dx)):
        pa, pb = ca @ (ux, uy), cb @ (ux, uy)
        if pa.max() <= pb.min() or pb.max() <= pa.min():
            return False
    return True


def overlap_z(a: Box, b: Box) -> bool:
    """Si dos cajas se cruzan en altura. Sin altura conocida, se supone que sí, salvo que una vaya sobre un puente."""
    if a.z0 is None or b.z0 is None:
        return not (a.raised or b.raised)
    return a.z0 < b.z1 and b.z0 < a.z1


def touches(a: Box, b: Box, margin: float = 0.0) -> bool:
    return overlap_z(a, b) and overlap_2d(a, b, margin)


class Deck:
    """Un tablero (de calle o de vía férrea) visto como una cinta: eje muestreado, altura y medio ancho por muestra."""

    def __init__(self, xy, z, half, edge: int | None = None):
        self.edge = edge  # tramo del grafo que es este tablero, si lo es
        self.xy = np.asarray(xy, dtype=np.float64)
        self.z = np.asarray(z, dtype=np.float64)
        self.half = np.broadcast_to(np.asarray(half, dtype=np.float64), (len(self.xy),)).copy()
        self.lo, self.hi = self.xy.min(axis=0) - self.half.max(), self.xy.max(axis=0) + self.half.max()

    @classmethod
    def from_span(cls, span) -> "Deck":
        half = np.asarray(span.half, dtype=np.float64) + np.maximum(np.asarray(span.walk_left, float), np.asarray(span.walk_right, float)) + 0.3
        return cls(span.xy, span.z, half)

    def height_at(self, pts: np.ndarray) -> np.ndarray:
        """Altura del tablero sobre cada punto, o NaN fuera de su planta."""
        pts = np.asarray(pts, dtype=np.float64)
        out = np.full(len(pts), np.nan)
        if len(self.xy) < 2:
            return out
        a, b = self.xy[:-1], self.xy[1:]
        d = b - a
        L2 = np.maximum((d**2).sum(axis=1), 1e-12)
        for i, p in enumerate(pts):
            if not (self.lo[0] <= p[0] <= self.hi[0] and self.lo[1] <= p[1] <= self.hi[1]):
                continue
            t = np.clip(((p - a) * d).sum(axis=1) / L2, 0.0, 1.0)
            foot = a + d * t[:, None]
            dist = np.hypot(*(p - foot).T)
            k = int(np.argmin(dist))
            half = self.half[k] + (self.half[k + 1] - self.half[k]) * t[k]
            # Los extremos del eje cortan en plano: un punto que cae más allá no está bajo el tablero.
            if dist[k] <= half and not ((k == 0 and t[k] <= 0.0) or (k == len(d) - 1 and t[k] >= 1.0)):
                out[i] = self.z[k] + (self.z[k + 1] - self.z[k]) * t[k]
        return out

    def hits(self, v: Box) -> bool:
        """Si la losa del tablero baja hasta la altura del vehículo (que no va sobre él)."""
        if v.z0 is None or (self.edge is not None and self.edge == v.edge):
            return False
        reach = math.hypot(v.length, v.width) / 2
        if v.x + reach < self.lo[0] or v.x - reach > self.hi[0] or v.y + reach < self.lo[1] or v.y - reach > self.hi[1]:
            return False
        deck = self.height_at(v.samples())
        if np.isnan(deck).all():
            return False
        centre = deck[-1]
        if not np.isnan(centre) and abs(centre - v.z0) < RIDE:
            return False  # va sobre este tablero (o por su rampa)
        deck = deck[~np.isnan(deck)]
        # La losa ocupa [z - DECK_THICK, z]; un tablero bajo el vehículo (este va por un puente más alto) no cuenta.
        return bool(np.any((deck - DECK_THICK < v.z1) & (deck > v.z0 + RIDE)))


class Grid:
    """Grilla de búsqueda para cajas aceptadas."""

    def __init__(self, cell: float = CELL):
        self.cell = cell
        self.cells: dict[tuple[int, int], list[Box]] = {}

    def _key(self, x: float, y: float) -> tuple[int, int]:
        return int(math.floor(x / self.cell)), int(math.floor(y / self.cell))

    def add(self, b: Box) -> None:
        self.cells.setdefault(self._key(b.x, b.y), []).append(b)

    def near(self, b: Box):
        kx, ky = self._key(b.x, b.y)
        reach = 1 + int(max(b.length, b.width) // self.cell)
        for i in range(-reach, reach + 1):
            for j in range(-reach, reach + 1):
                yield from self.cells.get((kx + i, ky + j), ())


def resolve(movers: list[Box], fixed: list[Box] = (), decks: list[Deck] = (), margin: float = 0.2) -> tuple[list[bool], dict[str, int]]:
    """Qué vehículos quedan: se aceptan en el orden dado (el primero tiene prioridad) y se quita el que toca un
    obstáculo fijo, un tablero o un vehículo ya aceptado. Devuelve la máscara y cuántos se quitaron por causa."""
    grid = Grid()
    for b in fixed:
        grid.add(b)
    removed = {"vehicles": 0, "obstacles": 0, "decks": 0}
    keep = []
    fixed_ids = {id(b) for b in fixed}
    for b in movers:
        hit = next((other for other in grid.near(b) if touches(b, other, margin)), None)
        if hit is not None:
            removed["obstacles" if id(hit) in fixed_ids else "vehicles"] += 1
            keep.append(False)
            continue
        if any(d.hits(b) for d in decks):
            removed["decks"] += 1
            keep.append(False)
            continue
        grid.add(b)
        keep.append(True)
    return keep, removed


def clashes(boxes: list[Box], margin: float = 0.0) -> list[tuple[int, int]]:
    """Pares de cajas que se tocan (para pruebas y diagnóstico)."""
    grid: dict[tuple[int, int], list[int]] = {}
    out = []
    for i, b in enumerate(boxes):
        kx, ky = int(math.floor(b.x / CELL)), int(math.floor(b.y / CELL))
        for a in range(-1, 2):
            for c in range(-1, 2):
                for j in grid.get((kx + a, ky + c), ()):
                    if touches(boxes[j], b, margin):
                        out.append((j, i))
        grid.setdefault((kx, ky), []).append(i)
    return out
