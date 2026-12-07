"""Autos estacionados junto a la solera, en el borde de la calzada.

Las franjas de estacionamiento que OSM anota con su orientación (``parking:left/right/both=lane``,
``parking:lane:*=parallel``…) ya ensanchan la calle y llevan sus cajones (ver ``mapgen.streets``). Aquí se
completa lo demás, con reglas que sirven en cualquier ciudad:

* Lo que OSM dice manda: ``no``, ``no_parking``, ``no_stopping``, ``separate``, ``fire_lane``… dejan el lado
  vacío; ``half_on_kerb`` y ``on_kerb`` ponen los autos montados en la solera o sobre la vereda; una franja
  anotada que no cupo (contra una fachada) se estaciona dentro de la calzada.
* Sin etiquetas, se estaciona en paralelo en las calles de barrio (``residential``, ``living_street``,
  ``unclassified``, ``tertiary``) con vereda y ancho suficiente para que quede paso libre; nunca en vías rápidas,
  troncales, primarias o secundarias, ni con velocidad máxima sobre 60 km/h, ni donde hay ciclovía o pista de bus
  de ese lado.
* Nunca a menos de unos metros de una esquina, frente a la salida de un pasaje o una entrada de vehículos
  (``highway=service``, ``amenity=parking_entrance``), de un paso peatonal, de un semáforo, de un paradero ni
  de un grifo.
* La ocupación cambia de una cuadra a otra (semilla por ``osm_id``): hay lados vacíos, cuadras llenas y huecos.
"""

from __future__ import annotations

import math
import zlib

import numpy as np
import shapely
from shapely.geometry import Point

from . import roadmarks, vehicle_boxes

CAR_HALF = 2.4  # medio largo de un auto: las distancias de la regla se miden desde su parachoques
CAR_HALF_WIDTH = 0.95
KERB_GAP = 0.15  # entre la rueda y la solera
NO_VALUES = {"no", "no_parking", "no_stopping", "no_standing", "separate", "fire_lane", "none", "prohibited"}
KERB_VALUES = {"half_on_kerb": "half_on_kerb", "on_kerb": "on_kerb", "shoulder": "parallel", "street_side": "parallel", "lane": "parallel",
               "on_street": "parallel", "painted_area_only": "parallel", "parallel": "parallel", "yes": "parallel"}  # fmt: skip
FAST = {"motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link", "primary_link", "secondary_link"}
MINOR = {"service", "track"}  # lo que sale de un pasaje o de una entrada de vehículos, no de una esquina


def _hash(seed: int, salt: int) -> float:
    return (zlib.crc32(f"{seed}:{salt}".encode()) & 0xFFFFFFFF) / 2**32


def _speed(tags: dict) -> float:
    raw = str(tags.get("maxspeed", "")).strip().lower()
    digits = "".join(c for c in raw.split(" ")[0] if c.isdigit() or c == ".")
    try:
        value = float(digits)
    except ValueError:
        return 0.0
    return value * 1.609 if "mph" in raw else value


def tagged_side(tags: dict, side: str) -> str | None:
    """Lo que OSM dice de un lado: ``None`` sin datos; ``""`` prohibido o aparte; o cómo se estaciona
    (``parallel``, ``diagonal``, ``perpendicular``, ``half_on_kerb``, ``on_kerb``)."""
    for key in (f"parking:{side}", "parking:both", f"parking:lane:{side}", "parking:lane:both"):
        value = str(tags.get(key, "")).strip().lower()
        if not value:
            continue
        if value in NO_VALUES:
            return ""
        if key.startswith("parking:lane:"):
            if value in ("parallel", "diagonal", "perpendicular"):
                where = str(tags.get(f"parking:lane:{side}:{value}", tags.get(f"parking:lane:both:{value}", ""))).lower()
                return where if where in ("half_on_kerb", "on_kerb") else value
            return KERB_VALUES.get(value, "")
        kind = KERB_VALUES.get(value)
        if kind is None:
            return ""
        if kind == "parallel":
            orientation = str(tags.get(f"parking:{side}:orientation", tags.get("parking:both:orientation", "parallel"))).lower()
            return orientation if orientation in ("parallel", "diagonal", "perpendicular") else "parallel"
        return kind
    for key in (f"parking:{side}:restriction", "parking:both:restriction", f"parking:condition:{side}", "parking:condition:both"):
        if str(tags.get(key, "")).strip().lower() in NO_VALUES:
            return ""
    return None


def plan_sides(w, rule: dict, driving_right: bool, cycle_lanes: dict) -> dict[str, str]:
    """Cómo se estaciona a cada lado de una vía (``left``/``right``) fuera de las franjas dibujadas; vacío si no."""
    tags = w.feature.tags
    out = {"left": "", "right": ""}
    if w.unpaved or w.highway in ("motorway", "motorway_link", "trunk", "trunk_link", "track", "busway") or w.line.length < 12.0:
        return out
    if tags.get("junction") in ("roundabout", "circular") or tags.get("bridge") not in (None, "no"):
        return out
    bus = any(k.startswith(("busway", "lanes:bus", "bus:lanes", "lanes:psv", "psv:lanes")) for k in tags)
    walks = {"left": w.sidewalk_left + w.track_left, "right": w.sidewalk_right + w.track_right}
    untagged = []
    for side in ("left", "right"):
        if w.parking.get(side):
            continue  # ya tiene su franja con cajones
        said = tagged_side(tags, side)
        if said is None:
            untagged.append(side)
        elif said in ("half_on_kerb", "on_kerb"):
            out[side] = said if walks[side] >= (2.6 if said == "on_kerb" else 1.2) else ""
        elif said and not cycle_lanes.get(side):
            out[side] = "parallel"  # anotada pero sin espacio para ensanchar: dentro de la calzada
    need = rule["roads"].get(w.highway)
    if need is None or w.highway in FAST or _speed(tags) > float(rule["max_speed"]) or bus:
        return out
    need = float(rule["oneway_clear"]) if w.oneway else float(need)
    deep = 2.0  # lo que ocupa una fila de autos en paralelo junto a la solera
    rows = int((w.width - need) // deep) - sum(1 for s in ("left", "right") if out[s] == "parallel")
    sides = [s for s in untagged if not cycle_lanes.get(s) and (walks[s] > 0 or w.highway == "living_street")]
    if rows <= 0 or not sides:
        return out
    if rows < len(sides):
        # Cabe una sola fila: del lado por el que se conduce, o en una vía de sentido único donde diga la semilla.
        near = "right" if driving_right else "left"
        if w.oneway:
            near = "left" if _hash(w.feature.osm_id, 71) < 0.5 else "right"
        sides = [near] if near in sides else sides[:1]
    for side in sides:
        out[side] = "parallel"
    return out


def _corners(roads: list, junctions: dict) -> list[tuple[float, float, float, float]]:
    """Cruces con el ancho de la calle más ancha que llega (0 si solo llega una calle y un pasaje) y el del pasaje
    más ancho: (x, y, ancho de calle, ancho de pasaje). Es esquina si llegan tres brazos de calle o más."""
    arms: dict[tuple[float, float], int] = {}
    widest: dict[tuple[float, float], float] = {}
    minor: dict[tuple[float, float], float] = {}
    for w in roads:
        coords = list(w.line.coords)
        for index, (x, y) in enumerate(coords):
            key = (round(x, 2), round(y, 2))
            if key not in junctions:
                continue
            if w.highway in MINOR:
                minor[key] = max(minor.get(key, 0.0), w.width)
            else:
                arms[key] = arms.get(key, 0) + (1 if index in (0, len(coords) - 1) else 2)
                widest[key] = max(widest.get(key, 0.0), w.width)
    return [(k[0], k[1], widest.get(k, 0.0) if arms.get(k, 0) >= 3 else 0.0, minor.get(k, 0.0)) for k in set(arms) | set(minor)]


def street_spots(roads: list, features: list, junctions: dict, rules: dict, right_side: float, area, tagged: list) -> list:
    """Puestos (x, y, giro) junto a la solera: los ``tagged`` de las franjas dibujadas que quedan lejos de esquinas,
    entradas, pasos, paraderos y semáforos, más los que salen de las etiquetas sin franja y de la regla."""
    rule = rules["parked_cars"]["curbside"]
    if not rule["enabled"]:
        return list(tagged)
    driving_right = right_side < 0
    # ---- lo que no se tapa: círculos alrededor del centro de cada cosa, más el medio largo del auto
    circles = []
    for x, y, main, minor in _corners(roads, junctions):
        if main:  # una esquina (aunque además salga un pasaje)
            circles.append((x, y, main / 2 + float(rule["corner"])))
        elif minor:
            circles.append((x, y, minor / 2 + float(rule["driveway"])))
    # Un pasaje o entrada que llega a la calle sin cortar la vía (su punta queda a un costado de la calzada).
    lines = [w.line for w in roads]
    tree = shapely.STRtree(lines) if lines else None
    for w in roads:
        if w.highway not in MINOR or tree is None:
            continue
        for x, y in (w.line.coords[0], w.line.coords[-1]):
            if (round(x, 2), round(y, 2)) in junctions:
                continue
            for index in tree.query(Point(x, y).buffer(8.0), predicate="intersects"):
                other = roads[int(index)]
                if other is not w and other.highway not in MINOR and other.line.distance(Point(x, y)) <= other.width / 2 + 3.0:
                    circles.append((x, y, w.width / 2 + float(rule["driveway"])))
                    break
    radius = {"crossing": float(rule["crossing"]), "traffic_signals": float(rule["crossing"]), "parking_entrance": float(rule["driveway"]) + 2.0,
              "hydrant": float(rule["hydrant"])}  # fmt: skip
    stops = []
    for f in features:
        if f.geom.geom_type != "Point":
            continue
        if f.kind in radius:
            circles.append((f.geom.x, f.geom.y, radius[f.kind]))
        elif f.kind == "bus_stop" or f.tags.get("highway") == "bus_stop":
            # El reflejo del paradero al otro lado del eje de su calle: el auto de enfrente queda más cerca de él.
            if tree is None:
                continue
            road = lines[int(tree.nearest(f.geom))]
            foot = road.interpolate(road.project(f.geom))
            stops.append((f.geom.x, f.geom.y, 2 * foot.x - f.geom.x, 2 * foot.y - f.geom.y))
    blocked = shapely.union_all([Point(x, y).buffer(r + CAR_HALF, quad_segs=4) for x, y, r in circles]) if circles else None
    if blocked is not None:
        shapely.prepare(blocked)

    def clear(x: float, y: float) -> bool:
        if blocked is not None and shapely.contains_xy(blocked, x, y):
            return False
        # Un paradero despeja solo su lado de la calle.
        reach = float(rule["stop"]) + CAR_HALF
        return not any(math.hypot(x - sx, y - sy) < min(reach, math.hypot(x - mx, y - my)) for sx, sy, mx, my in stops)

    out = [s for s in tagged if clear(s[0], s[1])]
    # ---- autos sin franja: en el borde de la calzada
    empty_share, low, high = float(rule["empty_sides"]), float(rule["density"][0]), float(rule["density"][1])
    for w in roads:
        cycle = roadmarks.cycle_sides(w.feature.tags, w.oneway, driving_right)
        lanes = {s: bool(cycle[s] == "lane" or w.cycle.get(s) == "lane") for s in ("left", "right")}
        plan = plan_sides(w, rule, driving_right, lanes)
        if not any(plan.values()):
            continue
        seed = int(w.feature.osm_id) or int(abs(w.line.centroid.x * 31 + w.line.centroid.y * 17))
        forward = -1 if w.feature.tags.get("oneway") == "-1" else 1
        length = w.line.length
        for side, sign in (("left", 1.0), ("right", -1.0)):
            kind = plan[side]
            if not kind:
                continue
            said = tagged_side(w.feature.tags, side) is not None
            if not said and _hash(seed, 3 if sign > 0 else 5) < empty_share:
                continue  # cuadra sin autos de este lado
            density = 1.0 if said else low + (high - low) * _hash(seed, 7 if sign > 0 else 11)
            edge = w.edge(sign)
            lateral = {"parallel": edge - KERB_GAP - CAR_HALF_WIDTH, "half_on_kerb": edge - 0.35, "on_kerb": edge + 0.2 + CAR_HALF_WIDTH}[kind]
            direction = forward if w.oneway else (1 if sign == right_side else -1)
            at, k = 1.0 + 3.0 * _hash(seed, 13 if sign > 0 else 17), 0
            while at < length - 1.0:
                k += 1
                slot = 5.4 + 1.6 * _hash(seed * 7 + k, 19 if sign > 0 else 23)  # auto y el espacio para salir
                centre = at + slot / 2
                if centre > length - 1.0:
                    break
                at += slot
                if _hash(seed * 7 + k, 29 if sign > 0 else 31) >= density:
                    continue  # hueco
                p = w.line.interpolate(centre)
                a, b = w.line.interpolate(max(0.0, centre - 0.5)), w.line.interpolate(min(length, centre + 0.5))
                dx, dy = b.x - a.x, b.y - a.y
                norm = math.hypot(dx, dy) or 1.0
                dx, dy = dx / norm, dy / norm
                x, y = p.x - dy * sign * lateral, p.y + dx * sign * lateral
                if not area.contains(Point(x, y)) or not clear(x, y):
                    continue
                # En una curva cerrada el auto se saldría de la calzada: se mira la punta de adelante y la de atrás.
                ahead = w.line.interpolate(min(length, centre + CAR_HALF))
                behind = w.line.interpolate(max(0.0, centre - CAR_HALF))
                if math.hypot(ahead.x - behind.x, ahead.y - behind.y) < 2 * CAR_HALF * 0.97:
                    continue
                out.append((float(x), float(y), float(math.atan2(dy * direction, dx * direction))))
    return out


def away_from(spots: list, points: list, radius: float) -> list:
    """Los puestos cuyo auto queda a más de ``radius`` metros (de parachoques) de cada punto (grifos)."""
    if not points or not spots:
        return list(spots)
    xy = np.array([[p[0], p[1]] for p in points])
    tree = shapely.STRtree(shapely.points(xy))
    keep = []
    for s in spots:
        near = tree.query(Point(s[0], s[1]), predicate="dwithin", distance=radius + CAR_HALF)
        if not len(near):
            keep.append(s)
    return keep


def untangle(spots: list, sizes: list, obstacles: list = ()) -> tuple[list[int], int]:
    """Índices de los autos estacionados que quedan sin tocarse entre sí ni a un obstáculo (cajas de paraderos):
    dos playas dibujadas una sobre otra, una playa junto a la franja de la calle o dos franjas que se cruzan en una
    esquina dejan cajones que se pisan. Revisión con cajas orientadas (``mapgen.vehicle_boxes``), en el orden dado;
    devuelve también cuántos se quitaron. ``sizes`` es el (largo, ancho) de cada auto."""
    boxes = [vehicle_boxes.box(x, y, yaw, length, width, "parked") for (x, y, yaw, *_), (length, width) in zip(spots, sizes)]
    keep, _ = vehicle_boxes.resolve(boxes, list(obstacles), margin=0.1)
    return [i for i, ok in enumerate(keep) if ok], keep.count(False)
