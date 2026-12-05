"""Detalle de la calzada: lectura de las etiquetas de pistas de OSM y figuras pintadas (flechas, letras, bicicleta).

Las figuras se dibujan en un marco local —``x`` hacia la derecha de quien avanza, ``y`` hacia adelante,
en metros— y ``place`` las lleva al mapa. Así sirven igual para cualquier rumbo y lado de conducción.
"""

from __future__ import annotations

import re

from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

# ------------------------------------------------------------------ etiquetas

_LEFT = {"left", "slight_left", "sharp_left", "reverse"}
_RIGHT = {"right", "slight_right", "sharp_right"}


def turn_lanes(tags: dict, direction: int, oneway: bool) -> list[frozenset]:
    """Virajes por pista, de izquierda a derecha de quien avanza: conjuntos con ``left``, ``through`` y ``right``.

    ``direction`` es +1 para el sentido en que está dibujada la vía y -1 para el contrario.
    Lista vacía si OSM no dice nada para ese sentido.
    """
    suffix = "forward" if direction > 0 else "backward"
    value = tags.get(f"turn:lanes:{suffix}")
    if value is None and (oneway or direction > 0):
        value = tags.get("turn:lanes") if oneway else tags.get("turn:lanes:forward")
    if value is None and oneway and direction > 0 and tags.get("turn"):
        value = tags["turn"]
    if not value:
        return []
    out = []
    for lane in value.split("|"):
        moves = set()
        for word in lane.split(";"):
            word = word.strip()
            if word in _LEFT:
                moves.add("left")
            elif word in _RIGHT:
                moves.add("right")
            elif word == "through":
                moves.add("through")
        out.append(frozenset(moves))
    return out if any(out) else []


def _side_values(tags: dict, key: str) -> dict[str, str]:
    """Valor de una etiqueta por lado: ``key``, ``key:both``, ``key:left`` y ``key:right``."""
    both = tags.get(f"{key}:both")
    return {"left": tags.get(f"{key}:left", both) or "", "right": tags.get(f"{key}:right", both) or "", "plain": tags.get(key, "")}


def cycle_sides(tags: dict, oneway: bool, driving_right: bool) -> dict[str, str]:
    """Ciclovía por lado de la vía: ``lane`` (pintada en la calzada), ``track`` (segregada) o vacío."""
    kinds = {"lane": "lane", "opposite_lane": "lane", "exclusive": "lane", "track": "track", "opposite_track": "track"}
    values = _side_values(tags, "cycleway")
    out = {"left": kinds.get(values["left"], ""), "right": kinds.get(values["right"], "")}
    plain = values["plain"]
    if plain in kinds:
        near, far = ("right", "left") if driving_right else ("left", "right")
        if plain.startswith("opposite"):
            out[far] = out[far] or kinds[plain]  # a contramano: al otro lado
        elif oneway:
            out[near] = out[near] or kinds[plain]
        else:
            out["left"], out["right"] = out["left"] or kinds[plain], out["right"] or kinds[plain]
    return out


def parking_sides(tags: dict) -> dict[str, str]:
    """Estacionamiento en la calzada por lado: ``parallel``, ``diagonal``, ``perpendicular`` o vacío."""
    out = {}
    old = _side_values(tags, "parking:lane")
    new = _side_values(tags, "parking")
    for side in ("left", "right"):
        kind = ""
        if old[side] in ("parallel", "diagonal", "perpendicular"):
            kind = old[side]
        elif new[side] in ("lane", "street_side"):
            both = tags.get("parking:both:orientation", "")
            kind = tags.get(f"parking:{side}:orientation", both) or "parallel"
            if kind not in ("parallel", "diagonal", "perpendicular"):
                kind = "parallel"
        out[side] = kind
    return out


def _count(value: str | None) -> int:
    match = re.match(r"\s*(\d+)", value or "")
    return int(match.group(1)) if match else 0


def bus_lanes(tags: dict, direction: int, oneway: bool, lanes: int, driving_right: bool) -> list[int]:
    """Pistas solo bus de un sentido: índices contados desde la izquierda de quien avanza."""
    if lanes < 1:
        return []
    suffix = "forward" if direction > 0 else "backward"
    for key in ("bus:lanes", "psv:lanes"):
        value = tags.get(f"{key}:{suffix}") or (tags.get(key) if oneway and direction > 0 else None)
        if value:
            marks = [part.strip() == "designated" for part in value.split("|")]
            if any(marks) and not all(marks):
                return [min(lanes - 1, round(k * (lanes - 1) / max(1, len(marks) - 1))) if len(marks) != lanes else k for k, on in enumerate(marks) if on]
    kerb = lanes - 1 if driving_right else 0
    count = _count(tags.get(f"lanes:bus:{suffix}")) or _count(tags.get(f"lanes:psv:{suffix}"))
    if not count:
        total = _count(tags.get("lanes:bus")) or _count(tags.get("lanes:psv"))
        if total and (oneway or total >= 2 or direction > 0):
            count = 1
    values = _side_values(tags, "busway")
    near = "right" if driving_right else "left"
    # Lado de la vía que recorre este sentido.
    mine = near if direction > 0 else ("left" if near == "right" else "right")
    if values[mine] == "lane" or (values["plain"] == "lane" and (direction > 0 or not oneway)):
        count = max(count, 1)
    if tags.get("highway") == "busway" or not count or lanes < 2:
        return []
    return [kerb]


def max_speed(tags: dict) -> str:
    """Número que va en la señal de velocidad máxima ('' si la vía no trae uno)."""
    match = re.fullmatch(r"\s*(\d{1,3})\s*(mph|km/h|kmh|kph)?\s*", tags.get("maxspeed", ""))
    if not match or not 5 <= int(match.group(1)) <= 150:
        return ""
    return match.group(1)


# -------------------------------------------------------------------- figuras


def place(geom, x: float, y: float, dx: float, dy: float):
    """Lleva una figura del marco local al mapa: origen en (x, y), avance hacia (dx, dy)."""
    return affinity.affine_transform(geom, [dy, dx, -dx, dy, x, y])


def arrow(moves, length: float = 4.0):
    """Flecha de pista para un conjunto de virajes. El origen es la cola; la punta queda en ``y = length``."""
    moves = set(moves) & {"left", "through", "right"}
    if not moves:
        return Polygon()
    k = length / 4.0
    shaft_w, head_w, head_l = 0.16 * k, 0.75 * k, 1.5 * k
    parts = []
    if "through" in moves:
        parts.append(box(-shaft_w / 2, 0.0, shaft_w / 2, length - head_l + 0.05))
        parts.append(Polygon([(-head_w / 2, length - head_l), (head_w / 2, length - head_l), (0.0, length)]))
    turn_y = (length - head_l - 0.6 * k) if "through" in moves else length - 0.9 * k
    for name, sign in (("left", -1.0), ("right", 1.0)):
        if name not in moves:
            continue
        reach = 0.55 * k
        parts.append(box(-shaft_w / 2, 0.0, shaft_w / 2, turn_y + shaft_w / 2))
        parts.append(LineString([(0.0, turn_y), (sign * reach, turn_y + 0.25 * k)]).buffer(shaft_w / 2, cap_style="flat"))
        tip = (sign * (reach + head_l * 0.8), turn_y + 0.25 * k + 0.36 * k)
        parts.append(Polygon([(sign * reach, turn_y + 0.25 * k - head_w * 0.45), (sign * reach - sign * 0.1 * k, turn_y + 0.25 * k + head_w * 0.5), tip]))
    return unary_union(parts).buffer(0)


def bicycle(size: float = 1.3):
    """Símbolo de bicicleta: se ve de costado, con las ruedas a los lados, por quien avanza."""
    k = size / 1.3
    r, t = 0.27 * k, 0.045 * k
    left, right = (-0.36 * k, 0.3 * k), (0.36 * k, 0.3 * k)
    wheels = [Point(c).buffer(r, quad_segs=3).difference(Point(c).buffer(r - 1.6 * t, quad_segs=3)) for c in (left, right)]
    crank, seat, bars = (-0.02 * k, 0.3 * k), (-0.14 * k, 0.72 * k), (0.24 * k, 0.74 * k)
    frame = [LineString(path).buffer(t, cap_style="flat") for path in ([left, crank, bars, right], [left, seat, crank], [seat, (0.2 * k, 0.66 * k)])]
    frame.append(LineString([(-0.22 * k, 0.76 * k), (-0.06 * k, 0.76 * k)]).buffer(t, cap_style="flat"))  # asiento
    frame.append(LineString([(0.16 * k, 0.86 * k), (0.32 * k, 0.8 * k)]).buffer(t, cap_style="flat"))  # manubrio
    return unary_union(wheels + frame).buffer(0)


# Letras de palo sobre una grilla de 3 x 5: cada trazo es (x0, y0, x1, y1) en celdas.
_STROKES = {
    "A": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 4, 2, 4), (0, 2, 2, 2)],
    "B": [(0, 0, 0, 4), (0, 4, 1.6, 4), (0, 2, 1.6, 2), (0, 0, 1.6, 0), (2, 0.4, 2, 1.6), (2, 2.4, 2, 3.6), (1.6, 4, 2, 3.6), (1.6, 2, 2, 2.4), (1.6, 2, 2, 1.6), (1.6, 0, 2, 0.4)],
    "C": [(0, 0, 0, 4), (0, 4, 2, 4), (0, 0, 2, 0)],
    "D": [(0, 0, 0, 4), (0, 4, 1.4, 4), (0, 0, 1.4, 0), (2, 0.6, 2, 3.4), (1.4, 4, 2, 3.4), (1.4, 0, 2, 0.6)],
    "E": [(0, 0, 0, 4), (0, 4, 2, 4), (0, 2, 1.5, 2), (0, 0, 2, 0)],
    "F": [(0, 0, 0, 4), (0, 4, 2, 4), (0, 2, 1.5, 2)],
    "G": [(0, 0, 0, 4), (0, 4, 2, 4), (0, 0, 2, 0), (2, 0, 2, 2), (1, 2, 2, 2)],
    "H": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 2, 2, 2)],
    "I": [(1, 0, 1, 4)],
    "J": [(2, 0, 2, 4), (0, 0, 2, 0), (0, 0, 0, 1.2)],
    "K": [(0, 0, 0, 4), (0, 2, 2, 4), (0, 2, 2, 0)],
    "L": [(0, 0, 0, 4), (0, 0, 2, 0)],
    "M": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 4, 1, 2), (1, 2, 2, 4)],
    "N": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 4, 2, 0)],
    "O": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 4, 2, 4), (0, 0, 2, 0)],
    "P": [(0, 0, 0, 4), (0, 4, 2, 4), (2, 2, 2, 4), (0, 2, 2, 2)],
    "Q": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 4, 2, 4), (0, 0, 2, 0), (1.2, 1, 2.3, -0.3)],
    "R": [(0, 0, 0, 4), (0, 4, 2, 4), (2, 2, 2, 4), (0, 2, 2, 2), (0.8, 2, 2, 0)],
    "S": [(0, 4, 2, 4), (0, 2, 0, 4), (0, 2, 2, 2), (2, 0, 2, 2), (0, 0, 2, 0)],
    "T": [(1, 0, 1, 4), (0, 4, 2, 4)],
    "U": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 0, 2, 0)],
    "V": [(0, 4, 1, 0), (1, 0, 2, 4)],
    "W": [(0, 4, 0.5, 0), (0.5, 0, 1, 2.5), (1, 2.5, 1.5, 0), (1.5, 0, 2, 4)],
    "X": [(0, 0, 2, 4), (0, 4, 2, 0)],
    "Y": [(0, 4, 1, 2), (2, 4, 1, 2), (1, 0, 1, 2)],
    "Z": [(0, 4, 2, 4), (0, 0, 2, 4), (0, 0, 2, 0)],
}  # fmt: skip


def text(word: str, height: float = 2.4, width: float = 0.5, gap: float = 0.22):
    """Palabra pintada en el piso, centrada en ``x`` y con la base en ``y = 0``: alargada, como se pinta en la calle."""
    letters = [c for c in word.upper() if c in _STROKES]
    if not letters:
        return Polygon()
    thick = width * 0.24
    total = len(letters) * width + (len(letters) - 1) * gap
    parts = []
    for index, letter in enumerate(letters):
        x0 = -total / 2 + index * (width + gap)
        sx, sy = (width - thick) / 2.0, (height - thick) / 4.0
        for ax, ay, bx, by in _STROKES[letter]:
            a = (x0 + thick / 2 + ax * sx, thick / 2 + ay * sy)
            b = (x0 + thick / 2 + bx * sx, thick / 2 + by * sy)
            parts.append(LineString([a, b]).buffer(thick / 2, cap_style="square", quad_segs=1))
    return unary_union(parts).buffer(0)
