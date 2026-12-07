"""Señalética vial que completa a ``streets``: señales de OSM (``traffic_sign=*``), PARE y CEDA EL PASO en la
entrada menor de un cruce, sentido único y poste de paradero.

Orden de preferencia: lo que dice OSM y, solo donde no dice nada, una regla plausible.

* ``traffic_sign=*`` (y ``traffic_sign:forward``/``:backward``) en un nodo: se lee el valor legible
  (``stop``, ``give_way``, ``maxspeed``…) o el código con prefijo de país (``DE:206``, ``US:R1-1``, ``ES:R-301[50]``…).
  Si el nodo está sobre la calzada, la placa va a la orilla por la que se conduce, mirando a quien llega según
  ``direction`` (``forward``/``backward`` o grados de rumbo del tránsito al que se dirige) o, sin ella, a quien va
  hacia el cruce más cercano. Si el nodo está fuera de la calzada, la placa queda donde OSM la dibujó.
* ``highway=stop``/``give_way`` dibujado justo en el cruce: la señal va solo en la(s) vía(s) de menor rango que
  llegan, salvo ``stop=all`` (PARE en todas).
* Regla plausible (``signs.implied``): en un cruce sin semáforo ni señal de OSM donde una calle local
  (``residential``, ``unclassified``, ``living_street``) desemboca en una principal (``tertiary`` o mayor), la local
  lleva PARE (o CEDA EL PASO, según la regla) con su línea de detención.
* Sentido único: al comienzo de cada cuadra de una vía ``oneway`` que sale de un cruce, una placa con la flecha
  (azul y blanca en el estilo de Viena; negra con ``ONE WAY`` en el estilo norteamericano), de dos caras, paralela
  a la vía para que la vea quien cruza.
* Paradero sin refugio (``shelter=no``): poste con la placa del bus.
"""

from __future__ import annotations

import json
import math
import re

import shapely
from shapely.geometry import Point

from .osm import Feature

SIGNS_QUERY = """[out:json][timeout:30][bbox:{s},{w},{n},{e}];
(
  node["traffic_sign"];
  node["traffic_sign:forward"];
  node["traffic_sign:backward"];
);
out;"""

# Rango de una vía en un cruce: menor número, más importante.
RANK = {"motorway": 0, "trunk": 1, "primary": 2, "secondary": 3, "tertiary": 4, "unclassified": 5, "residential": 5,
        "living_street": 6, "service": 7, "track": 8}  # fmt: skip
MAJOR = 4  # tertiary o más
LOCAL = ("residential", "unclassified", "living_street")

# Valores legibles de ``traffic_sign`` -> tipo de señal.
WORDS = {
    "stop": "stop", "give_way": "give_way", "yield": "give_way", "maxspeed": "speed", "speed_limit": "speed",
    "no_entry": "no_entry", "one_way": "one_way", "oneway": "one_way", "crossing": "crossing", "pedestrian_crossing": "crossing",
    "no_parking": "no_parking", "no_stopping": "no_stopping", "roundabout": "roundabout", "bus_stop": "bus_stop",
    "maxheight": "max_height",
}  # fmt: skip
# Códigos nacionales frecuentes (catálogos oficiales de cada país, no de una ciudad) -> tipo de señal.
CODES = {
    "stop": ("DE:206", "FR:AB4", "ES:R-2", "GB:601.1", "US:R1-1", "BR:R-1", "PT:B2", "IT:FIGURA II 37"),
    "give_way": ("DE:205", "FR:AB3A", "ES:R-1", "GB:602", "US:R1-2", "BR:R-2", "PT:B1"),
    "speed": ("DE:274", "FR:B14", "ES:R-301", "GB:670", "US:R2-1", "BR:R-19", "PT:C13"),
    "no_entry": ("DE:267", "FR:B1", "ES:R-101", "GB:616", "US:R5-1", "BR:R-3", "PT:C1"),
    "one_way": ("DE:220", "FR:C12", "GB:652", "US:R6-1", "US:R6-2"),
    "crossing": ("DE:350", "FR:C20A", "ES:S-13", "US:W11-2"),
    "no_parking": ("DE:286", "FR:B6A1", "ES:R-308"),
    "no_stopping": ("DE:283", "FR:B6D", "ES:R-307"),
    "roundabout": ("DE:215", "ES:R-402", "GB:611.1"),
    "bus_stop": ("DE:224", "ES:S-19"),
    "max_height": ("DE:265", "FR:B12", "ES:R-205", "GB:629"),
}
CODE_KIND = {code: kind for kind, codes in CODES.items() for code in codes}


def fetch_signs(fetcher, south: float, west: float, north: float, east: float, proj) -> list[Feature]:
    """Nodos con ``traffic_sign``. Consulta aparte y opcional: si no sale, quedan las reglas."""
    from .fetch import FetchError
    from .osm import OVERPASS_URLS, _complete

    query = SIGNS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=35.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        if el.get("type") == "node" and "lat" in el:
            x, y = proj.to_local(el["lat"], el["lon"])
            out.append(Feature("traffic_sign", Point(float(x), float(y)), el.get("tags") or {}, int(el.get("id", 0))))
    return out


def parse_traffic_sign(value: str, tags: dict | None = None) -> list[tuple[str, str]]:
    """``traffic_sign`` -> [(tipo, texto)]. Varias señales van separadas por ``;`` o ``,``; un código sin
    prefijo hereda el del anterior (``DE:274[50],1020-30``). El número entre corchetes es la velocidad o la altura;
    sin él vale ``maxspeed``/``maxheight`` del propio nodo."""
    tags = tags or {}
    out: list[tuple[str, str]] = []
    prefix = ""
    for part in re.split(r"[;,](?![^\[]*\])", str(value or "")):
        part = part.strip()
        if not part:
            continue
        param = ""
        match = re.search(r"\[([^\]]*)\]", part)
        if match:
            param, part = match.group(1).strip(), part[: match.start()].strip()
        if ":" in part:
            prefix, code = part.split(":", 1)
            prefix = prefix.strip().upper()
        else:
            code = part
        code = code.strip()
        kind = WORDS.get(code.lower()) or CODE_KIND.get(f"{prefix}:{code.upper()}")
        if kind is None:
            continue
        text = ""
        if kind == "speed":
            number = re.match(r"\s*(\d{1,3})", param or str(tags.get("maxspeed", "")))
            if not number:
                continue
            text = number.group(1)
        elif kind == "max_height":
            number = re.match(r"\s*(\d+(?:[.,]\d+)?)", param or str(tags.get("maxheight", "")))
            if not number:
                continue
            text = number.group(1).replace(",", ".")
        out.append((kind, text))
    return out


def rank(way) -> int:
    return RANK.get(way.highway.replace("_link", ""), 6)


def minor_entries(node, here: list, at_junction: bool) -> list:
    """De las vías que llegan a un PARE o CEDA dibujado justo en el cruce, las que lo llevan: las de menor rango.
    ``stop=all`` (PARE en todas) y los nodos fuera del cruce no cambian."""
    if not at_junction or node.kind not in ("stop", "give_way") or len(here) < 2 or node.tags.get("stop") == "all":
        return here
    worst = max(rank(w) for w in here)
    if worst == min(rank(w) for w in here):
        return here
    return [w for w in here if rank(w) == worst]


def implied_controls(roads: list, junctions: dict, controls: list, rule: dict, stop_back: float) -> list:
    """PARE (o CEDA) plausibles: una calle local que llega a una principal, en un cruce sin control en OSM.

    Devuelve filas como las de ``controls`` en ``streets``: (nodo, vía). El nodo va sobre la vía local, a la
    distancia de la línea de detención, con ``direction`` hacia el cruce."""
    kind = str(rule.get("implied", "stop"))
    if kind not in ("stop", "give_way") or not roads or not junctions:
        return []
    near = [f.geom for f, _ in controls]
    known = shapely.STRtree(near) if near else None
    tree = shapely.STRtree([w.line for w in roads])
    out = []
    for (jx, jy), _ in junctions.items():
        here_pt = Point(jx, jy)
        if known is not None and len(known.query(here_pt.buffer(float(rule.get("implied_clearance", 30.0))), predicate="intersects")):
            continue
        here = [roads[int(i)] for i in tree.query(here_pt.buffer(0.05), predicate="intersects")]
        here = [w for w in here if not w.unpaved]
        if any(w.feature.tags.get("junction") in ("roundabout", "circular") for w in here):
            continue
        majors = [w for w in here if rank(w) <= MAJOR]
        if not majors:
            continue
        setback = max(w.width for w in majors) / 2 + stop_back + 0.5
        for w in here:
            if w.highway not in LOCAL or w.line.length < setback + 6.0 or w.feature.tags.get("oneway") == "-1":
                continue
            at = w.line.project(here_pt)
            # Quien llega por delante (en el sentido del trazado) y, si es de doble sentido, quien llega por detrás.
            for direction, s in ((1, at - setback), (-1, at + setback)):
                if not 1.0 < s < w.line.length - 1.0 or (w.oneway and direction < 0):
                    continue
                p = w.line.interpolate(s)
                tags = {"direction": "forward" if direction > 0 else "backward", "implied": "yes"}
                out.append((Feature(kind, p, tags, 0), w))
    return out[: int(rule.get("implied_max", 200))]


def _bearing_heading(value) -> tuple[float, float] | None:
    """``direction`` en grados (0 = norte, sentido del reloj) -> vector de avance (x al este, y al norte)."""
    try:
        b = math.radians(float(str(value).strip()))
    except (TypeError, ValueError):
        return None
    return math.sin(b), math.cos(b)


def _direction(line, at: float) -> tuple[float, float]:
    a = line.interpolate(max(0.0, at - 0.5))
    b = line.interpolate(min(line.length, at + 0.5))
    dx, dy = b.x - a.x, b.y - a.y
    norm = math.hypot(dx, dy) or 1.0
    return dx / norm, dy / norm


def roadside_heading(way, x: float, y: float, right_side: float) -> tuple[float, float]:
    """Rumbo de quien ve una placa puesta en (x, y) junto a ``way``: la placa queda al lado por el que se conduce."""
    at = way.line.project(Point(x, y))
    dx, dy = _direction(way.line, at)
    if way.oneway:
        sense = -1 if way.feature.tags.get("oneway") == "-1" else 1
        return dx * sense, dy * sense
    p = way.line.interpolate(at)
    left = dx * (y - p.y) - dy * (x - p.x)  # > 0: el punto queda a la izquierda del trazado
    sense = 1 if (left > 0) == (right_side > 0) else -1
    return dx * sense, dy * sense


def osm_signs(nodes: list, roads: list, junctions: dict, spot, free, right_side: float, offset: float) -> list:
    """Placas de los nodos ``traffic_sign``: filas (x, y, giro, tipo, texto) como las de ``Streets.signs``."""
    if not nodes or not roads:
        return []
    tree = shapely.STRtree([w.line for w in roads])
    out = []
    for node in nodes:
        tags = node.tags
        drawn = tags.get("highway") in ("stop", "give_way")  # ya los pone ``streets`` con su línea de detención
        for key, sense in (("traffic_sign", 0), ("traffic_sign:forward", 1), ("traffic_sign:backward", -1)):
            kinds = [k for k in parse_traffic_sign(tags.get(key, ""), tags) if not (drawn and k[0] in ("stop", "give_way"))]
            if not kinds:
                continue
            w = roads[int(tree.nearest(node.geom))]
            gap = w.line.distance(node.geom)
            if gap > max(25.0, w.width):
                continue
            at = w.line.project(node.geom)
            dx, dy = _direction(w.line, at)
            want = sense or {"forward": 1, "backward": -1}.get(str(tags.get("direction", tags.get(f"{key}:direction", ""))).lower(), 0)
            bearing = _bearing_heading(tags.get("direction")) if not want else None
            places = []
            if gap <= w.width / 2 + 0.5:
                # Sobre la calzada: la placa va a la orilla de quien llega.
                if want:
                    directions = [want]
                elif bearing is not None:
                    directions = [1 if bearing[0] * dx + bearing[1] * dy >= 0 else -1]
                elif w.oneway:
                    directions = [-1 if w.feature.tags.get("oneway") == "-1" else 1]
                else:
                    ends = list(w.line.coords)
                    ahead = {1: w.line.length - at if (round(ends[-1][0], 2), round(ends[-1][1], 2)) in junctions else math.inf,
                             -1: at if (round(ends[0][0], 2), round(ends[0][1], 2)) in junctions else math.inf}  # fmt: skip
                    directions = [min(ahead, key=ahead.get)] if min(ahead.values()) < 60.0 else [1, -1]
                for d in directions:
                    side = right_side * d
                    x, y, tx, ty = spot(w, at, side * (w.edge(side) + offset), d)
                    places.append((x, y, tx, ty))
            else:
                # Al costado, donde OSM la dibujó.
                x, y = node.geom.x, node.geom.y
                if want:
                    tx, ty = dx * want, dy * want
                elif bearing is not None:
                    tx, ty = bearing
                else:
                    tx, ty = roadside_heading(w, x, y, right_side)
                places.append((x, y, tx, ty))
            for x, y, tx, ty in places:
                if not free(x, y):
                    continue
                for kind, text in kinds:
                    if kind == "one_way":
                        out += one_way_pair(x, y, tx, ty)
                    else:
                        out.append((x, y, math.atan2(ty, tx), kind, text))
    return out


def one_way_pair(x: float, y: float, dx: float, dy: float) -> list:
    """Placa de sentido único de dos caras, paralela a la vía que va en (dx, dy): la flecha apunta al sentido del
    tránsito desde los dos lados. El giro de cada cara es el rumbo de quien la mira de frente."""
    return [(x, y, math.atan2(dx, -dy), "one_way", "right"), (x, y, math.atan2(-dx, dy), "one_way", "left")]


def one_way_signs(roads: list, junctions: dict, spot, free, right_side: float, offset: float) -> list:
    """Sentido único: al comienzo de cada cuadra de una vía ``oneway`` que sale de un cruce, en la esquina."""
    out = []
    for w in roads:
        tags = w.feature.tags
        if (not w.oneway or w.unpaved or tags.get("junction") in ("roundabout", "circular") or "link" in w.highway
                or w.highway in ("motorway", "trunk", "service", "track") or w.line.length < 20.0):  # fmt: skip
            continue
        forward = -1 if tags.get("oneway") == "-1" else 1
        # Cada cruce por el que pasa la vía (sus extremos y sus vértices intermedios) abre una cuadra nueva.
        coords = list(w.line.coords)
        stations = [0.0]
        for (ax, ay), (bx, by) in zip(coords, coords[1:]):
            stations.append(stations[-1] + math.hypot(bx - ax, by - ay))
        length = w.line.length
        crossings = [(d, junctions[(round(x, 2), round(y, 2))]) for (x, y), d in zip(coords, stations) if (round(x, 2), round(y, 2)) in junctions]
        for d, width in crossings:
            at = d + forward * (width / 2 + 2.0)
            # La cuadra tiene que existir y no ser un trozo mínimo hasta el cruce siguiente.
            room = min((abs(o - d) for o, _ in crossings if (o - d) * forward > 0), default=(length - d) if forward > 0 else d)
            if not 1.0 < at < length - 1.0 or room < 20.0:
                continue
            side = right_side * forward
            x, y, tx, ty = spot(w, at, side * (w.edge(side) + offset), forward)
            if free(x, y):
                out += one_way_pair(x, y, tx, ty)
    return out


def bus_pole(way, x: float, y: float, right_side: float) -> tuple:
    """Poste de paradero sin refugio: la placa mira al bus que llega."""
    tx, ty = roadside_heading(way, x, y, right_side)
    return (x, y, math.atan2(ty, tx), "bus_stop", "")


def without_repeats(rows: list, osm_rows: list, spacing: float = 30.0) -> list:
    """Quita de ``rows`` (señales por regla) las que repiten una de OSM cerca y mirando al mismo lado."""
    if not osm_rows:
        return rows
    kept = []
    for row in rows:
        x, y, yaw, kind, text = row[:5]
        if any(kind == k and (kind != "speed" or text == t) and math.hypot(x - ox, y - oy) < spacing and math.cos(yaw - oyaw) > 0.3
               for ox, oy, oyaw, k, t in osm_rows):  # fmt: skip
            continue
        kept.append(row)
    return kept
