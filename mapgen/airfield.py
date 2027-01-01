"""Marcas de pista, calles de rodaje y plataforma, según OSM y las normas de la OACI (iguales en todo el mundo).

* Pista (``aeroway=runway``): línea central blanca a trazos (ya existía), bordes blancos continuos, «teclas de piano»
  en cada umbral, el número de pista en cada cabecera (con su letra L, C o R) y las dos franjas del punto de
  visada a 400 m de cada extremo. El número sale de ``ref`` («09/27», «17L/35R»); sin ``ref``, del rumbo de la
  pista en decenas de grados (rumbo geográfico: el magnético puede diferir unos grados).
* Calle de rodaje (``aeroway=taxiway``): línea central amarilla continua y, en las anchas, bordes amarillos dobles.
* Punto de espera (``aeroway=holding_position``, nodo sobre una calle de rodaje): dos líneas continuas y dos a trazos,
  amarillas, de lado a lado.
* Puesto de estacionamiento (``aeroway=parking_position``): si es una vía, su línea guía amarilla; si es un nodo,
  una línea guía desde la calle de rodaje más cercana y una barra de detención en el puesto.
* Plataforma (``aeroway=apron``): una línea amarilla continua a un metro del borde.

Todo es pintura plana sobre el hormigón: polígonos que se apoyan en el terreno.
"""

from __future__ import annotations

import math
import re

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, substring, unary_union

from .layers import parse_length, polygons_of
from .streets import _lines, _offset, stripe_pieces

RUNWAY_WIDTH, TAXIWAY_WIDTH = 45.0, 20.0
YELLOW_LINE = 0.3  # ancho de la línea central de rodaje
EDGE_LINE = 0.15
PIANO_LENGTH, PIANO_BAR, PIANO_GAP = 30.0, 1.8, 1.8
PIANO_SETBACK = 6.0  # las teclas empiezan esto después del extremo
AIM_AT, AIM_LENGTH, AIM_WIDTH = 400.0, 45.0, 9.0
STOP_BAR = 4.0
# Número de pista: cifras de 9 m de alto y 3 m de ancho, a 12 m de las teclas; la letra va entre ambos.
DIGIT_HEIGHT, DIGIT_WIDTH, DIGIT_STROKE, DIGIT_GAP = 9.0, 3.0, 0.9, 1.5
DESIGNATION_GAP = 12.0
# Trazos de cada signo en una grilla de 2 de ancho por 4 de alto (como las cifras de bloque de las pistas).
GLYPHS = {
    "0": [[(0, 0), (2, 0), (2, 4), (0, 4), (0, 0)]],
    "1": [[(1, 0), (1, 4), (0.3, 3.3)]],
    "2": [[(0, 4), (2, 4), (2, 2), (0, 2), (0, 0), (2, 0)]],
    "3": [[(0, 4), (2, 4), (2, 0), (0, 0)], [(0.3, 2), (2, 2)]],
    "4": [[(0, 4), (0, 2), (2, 2)], [(2, 4), (2, 0)]],
    "5": [[(2, 4), (0, 4), (0, 2), (2, 2), (2, 0), (0, 0)]],
    "6": [[(2, 4), (0, 4), (0, 0), (2, 0), (2, 2), (0, 2)]],
    "7": [[(0, 4), (2, 4), (0.8, 0)]],
    "8": [[(0, 0), (2, 0), (2, 4), (0, 4), (0, 0)], [(0, 2), (2, 2)]],
    "9": [[(2, 2), (0, 2), (0, 4), (2, 4), (2, 0), (0, 0)]],
    "L": [[(0, 4), (0, 0), (2, 0)]],
    "R": [[(0, 0), (0, 4), (2, 4), (2, 2), (0, 2)], [(0.8, 2), (2, 0)]],
    "C": [[(2, 4), (0, 4), (0, 0), (2, 0)]],
}
_DESIGNATOR = re.compile(r"^\s*0*(\d{1,2})\s*([LRC]?)\s*$", re.I)


def heading_number(dx: float, dy: float) -> int:
    """Número de pista para quien aterriza en la dirección (dx, dy) (x al este, y al norte): rumbo / 10, de 1 a 36."""
    bearing = math.degrees(math.atan2(dx, dy)) % 360.0
    n = int(math.floor(bearing / 10.0 + 0.5)) % 36  # 045° es la pista 05
    return 36 if n == 0 else n


def designators(ref: str | None, line: LineString) -> tuple[str, str]:
    """Lo que se pinta en cada cabecera: (la del comienzo de ``line``, la del final), p. ej. ("09", "27") o ("17L", "35R").

    Cada parte de ``ref`` va a la cabecera cuyo rumbo de aterrizaje más se le parece; lo que falta sale del rumbo."""
    (x0, y0), (x1, y1) = line.coords[0][:2], line.coords[-1][:2]
    auto = (heading_number(x1 - x0, y1 - y0), heading_number(x0 - x1, y0 - y1))
    parts = []
    for part in re.split(r"[/\-]", str(ref or "")):
        m = _DESIGNATOR.match(part)
        if m and 1 <= int(m.group(1)) <= 36:
            parts.append((int(m.group(1)), m.group(2).upper()))
    out = [f"{auto[0]:02d}", f"{auto[1]:02d}"]
    taken = set()
    for number, letter in parts:
        gap = [min(abs(number - a), 36 - abs(number - a)) for a in auto]
        end = 0 if gap[0] <= gap[1] else 1
        if end in taken:
            end = 1 - end
        if end in taken or gap[end] > 3:  # no calza con esta pista: mejor el rumbo
            continue
        taken.add(end)
        out[end] = f"{number:02d}{letter}"
    return out[0], out[1]


def glyph_polys(text: str, origin, forward, height: float = DIGIT_HEIGHT, width: float = DIGIT_WIDTH) -> list[Polygon]:
    """Los signos de ``text`` uno al lado del otro, centrados en ``origin`` y legibles mirando hacia ``forward``
    (la base del texto hacia el lector)."""
    fx, fy = forward
    rx, ry = fy, -fx  # derecha del lector
    total = len(text) * width + (len(text) - 1) * DIGIT_GAP
    out = []
    for k, ch in enumerate(text):
        left = -total / 2 + k * (width + DIGIT_GAP)
        for stroke in GLYPHS.get(ch, []):
            pts = []
            for gx, gy in stroke:
                u = left + gx / 2.0 * width  # a la derecha
                v = gy / 4.0 * height - height / 2  # hacia adelante
                pts.append((origin[0] + rx * u + fx * v, origin[1] + ry * u + fy * v))
            out.append(LineString(pts).buffer(DIGIT_STROKE / 2, cap_style="square", join_style="mitre"))
    return out


def designation_marks(line: LineString, ref: str | None) -> list[Polygon]:
    """El número (y la letra) de cada cabecera, después de las teclas de piano."""
    out = []
    names = designators(ref, line)
    for end, name in enumerate(names):
        number, letter = name[:2], name[2:]
        far = line if end == 0 else LineString(list(line.coords)[::-1])
        a = PIANO_SETBACK + PIANO_LENGTH + DESIGNATION_GAP
        rows = ([(letter, a)] if letter else []) + [(number, a + (DIGIT_HEIGHT + 6.0 if letter else 0.0))]
        for text, at in rows:
            centre = far.interpolate(at + DIGIT_HEIGHT / 2)
            p, q = far.interpolate(at), far.interpolate(at + DIGIT_HEIGHT)
            dx, dy = q.x - p.x, q.y - p.y
            n = math.hypot(dx, dy) or 1.0
            out += glyph_polys(text, (centre.x, centre.y), (dx / n, dy / n))
    return out


def designation_length(ref: str | None, line: LineString) -> float:
    """Desde el extremo, hasta dónde llega el número: ahí empieza la línea central."""
    lettered = any(len(n) > 2 for n in designators(ref, line))
    return PIANO_SETBACK + PIANO_LENGTH + DESIGNATION_GAP + DIGIT_HEIGHT + (DIGIT_HEIGHT + 6.0 if lettered else 0.0) + 12.0


def width_of(f) -> float:
    width = parse_length(f.tags.get("width"))
    if width and 1 <= width <= 200:
        return width
    if f.kind == "runway":
        return RUNWAY_WIDTH if f.geom.length >= 1800 else 30. if f.geom.length >= 1200 else 18.
    return 8. if f.tags.get("aeroway") == "taxilane" else TAXIWAY_WIDTH


def surface(f):
    value = f.tags.get("surface")
    if value in ("grass", "grass_paver", "turf"):
        return "grass"
    if value in ("unpaved", "dirt", "earth", "gravel", "fine_gravel", "compacted", "sand", "ground"):
        return "dirt"
    if value == "asphalt" or (not value and f.kind == "runway"):
        return "asphalt"
    return "concrete"


def _across(line: LineString, at: float, half: float) -> LineString:
    """Segmento perpendicular a ``line`` en la distancia ``at``, de ``2 * half`` de largo."""
    a = line.interpolate(max(0.0, at - 0.5))
    b = line.interpolate(min(line.length, at + 0.5))
    dx, dy = b.x - a.x, b.y - a.y
    n = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / n, dx / n
    c = line.interpolate(at)
    return LineString([(c.x - nx * half, c.y - ny * half), (c.x + nx * half, c.y + ny * half)])


def _bar(line: LineString, start: float, end: float, offset: float, width: float):
    """Rectángulo pintado a lo largo de ``line`` entre ``start`` y ``end``, corrido ``offset`` hacia la izquierda."""
    start, end = max(0.0, start), min(line.length, end)
    if end - start < 0.5:
        return None
    part = substring(line, start, end)
    if not isinstance(part, LineString):
        return None
    for piece in _offset(part, offset):
        return piece.buffer(width / 2, cap_style="flat", join_style="mitre")
    return None


def runway_marks(line: LineString, width: float, ref: str | None = None) -> list[Polygon]:
    """Blancas: línea central a trazos, bordes, teclas de piano y número en ambas cabeceras y franjas del punto de visada."""
    long_enough = line.length >= 2 * (PIANO_SETBACK + PIANO_LENGTH) + 50
    clear = designation_length(ref, line) if long_enough else PIANO_SETBACK + PIANO_LENGTH + 12.0  # la línea central empieza pasado el número
    centre = substring(line, clear, line.length - clear) if line.length > 2 * clear + 30 else line
    out = stripe_pieces(centre, 30.0, 20.0, 0.9) if isinstance(centre, LineString) else []
    half = width / 2
    for side in (-1, 1):
        out += [p for p in (_bar(line, 0.0, line.length, side * (half - 1.0), 0.9),) if p is not None]
    if not long_enough:
        return out
    if line.length > 2 * clear + 30:
        out += designation_marks(line, ref)
    # Teclas: tantas como quepan en el ancho, partidas al centro (la regla OACI va de 4 a 16 según el ancho).
    keys = max(2, min(8, int((half - 3.0) / (PIANO_BAR + PIANO_GAP))))
    offsets = [(3.0 + PIANO_BAR / 2 + k * (PIANO_BAR + PIANO_GAP)) for k in range(keys)]
    ends = [(PIANO_SETBACK, PIANO_SETBACK + PIANO_LENGTH), (line.length - PIANO_SETBACK - PIANO_LENGTH, line.length - PIANO_SETBACK)]
    if width >= 30 and line.length > 2 * (AIM_AT + AIM_LENGTH):
        ends_aim = [(AIM_AT, AIM_AT + AIM_LENGTH), (line.length - AIM_AT - AIM_LENGTH, line.length - AIM_AT)]
    else:
        ends_aim = []
    for a, b in ends:
        for o in offsets:
            for side in (-1, 1):
                bar = _bar(line, a, b, side * o, PIANO_BAR)
                if bar is not None:
                    out.append(bar)
    aim_off = min(half - 2.0 - AIM_WIDTH / 2, 6.0 + AIM_WIDTH / 2)
    for a, b in ends_aim:
        for side in (-1, 1):
            bar = _bar(line, a, b, side * aim_off, min(AIM_WIDTH, half - 4.0))
            if bar is not None:
                out.append(bar)
    return out


def taxiway_marks(line: LineString, width: float) -> list[Polygon]:
    """Amarillas: línea central continua; bordes dobles si la calle es ancha (más de 15 m)."""
    out = stripe_pieces(line, line.length, 0.0, YELLOW_LINE)
    if width > 15.0:
        for side in (-1, 1):
            for d in (width / 2 - 0.6, width / 2 - 0.9):
                bar = _bar(line, 0.0, line.length, side * d, EDGE_LINE)
                if bar is not None:
                    out.append(bar)
    return out


def holding_marks(point: Point, taxiways: list[tuple[LineString, float]]) -> list[Polygon]:
    """Punto de espera: cuatro líneas de lado a lado de la calle de rodaje más cercana, dos continuas y dos a trazos."""
    best = min(taxiways, key=lambda t: t[0].distance(point), default=None)
    if best is None or best[0].distance(point) > best[1]:
        return []
    line, width = best
    at = line.project(point)
    out = []
    for k, dashed in enumerate((False, False, True, True)):
        cross = _across(line, min(line.length, at + k * 0.45), width / 2 - 0.5)
        out += stripe_pieces(cross, 1.0 if dashed else cross.length, 1.0 if dashed else 0.0, 0.15)
    return out


def stand_marks(stand, taxiways: list[tuple[LineString, float]]) -> list[Polygon]:
    """Puesto de estacionamiento: línea guía amarilla y barra de detención al final."""
    if isinstance(stand, LineString):
        lead = stand
    elif isinstance(stand, Point):
        best = min(taxiways, key=lambda t: t[0].distance(stand), default=None)
        if best is None or best[0].distance(stand) > 150.0 or best[0].distance(stand) < 5.0:
            return []
        start = nearest_points(best[0], stand)[0]
        lead = LineString([start, stand])
    else:
        return []
    if lead.length < 3.0:
        return []
    out = stripe_pieces(lead, lead.length, 0.0, YELLOW_LINE)
    out += stripe_pieces(_across(lead, lead.length, STOP_BAR / 2), STOP_BAR, 0.0, 0.6)
    return out


def apron_marks(poly: Polygon) -> list[Polygon]:
    """Línea amarilla a un metro del borde de la plataforma."""
    inner = poly.buffer(-1.0)
    out = []
    for piece in polygons_of(inner):
        for ring in [piece.exterior, *piece.interiors]:
            out.append(LineString(ring.coords).buffer(EDGE_LINE, cap_style="flat", join_style="mitre"))
    return out


def marks(features: list, area) -> dict[str, object]:
    """Toda la pintura del aeródromo dentro de ``area``: {"white": geometría, "yellow": geometría, "counts": {...}}."""
    white, yellow = [], []
    taxiways = []
    counts = {"runways": 0, "taxiways": 0, "holding_positions": 0, "stands": 0, "aprons": 0}
    for f in features:
        if surface(f) in ("grass", "dirt") or f.tags.get("markings") == "no":
            continue
        if f.kind == "runway":
            if f.tags.get("runway") == "displaced_threshold" or width_of(f) < 10:
                continue
            for line in _lines(f.geom):
                white += runway_marks(line, width_of(f), f.tags.get("ref"))
                counts["runways"] += 1
        elif f.kind == "taxiway":
            for line in _lines(f.geom):
                taxiways.append((line, width_of(f)))
                yellow += taxiway_marks(line, width_of(f))
                counts["taxiways"] += 1
        elif f.kind == "apron" and f.geom.geom_type in ("Polygon", "MultiPolygon"):
            for poly in polygons_of(f.geom):
                yellow += apron_marks(poly)
                counts["aprons"] += 1
    for f in features:
        if f.kind == "holding_position" and isinstance(f.geom, Point):
            got = holding_marks(f.geom, taxiways)
            yellow += got
            counts["holding_positions"] += bool(got)
        elif f.kind == "parking_position":
            got = stand_marks(f.geom, taxiways)
            yellow += got
            counts["stands"] += bool(got)
    clip = lambda items: unary_union([p for p in items if p is not None and not p.is_empty]).intersection(area) if items else Polygon()  # noqa: E731
    return {"white": clip(white), "yellow": clip(yellow), "counts": counts}


__all__ = ["marks", "runway_marks", "taxiway_marks", "holding_marks", "stand_marks", "apron_marks"]
