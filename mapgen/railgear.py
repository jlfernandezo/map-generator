"""Equipamiento de la vía: catenarias, desvíos, topes, señales y pasos a nivel.

Todo sale de OpenStreetMap y vale en cualquier país:

* **Catenaria** en las vías con ``electrified=contact_line`` (y en los tranvías, salvo ``electrified=no|rail``):
  postes cada ``mast_spacing`` metros a un lado de la vía, en un lugar libre (ni sobre otra vía, ni en la calzada,
  ni dentro de un edificio), ménsula hasta el eje, hilo de contacto en zigzag y, en el tren, el cable sustentador
  que cuelga entre poste y poste. Con ``electrified=rail`` (tercer riel) no hay nada en alto: el riel conductor
  va a un costado de la vía, sobre aisladores y con su cubierta; con ``4th_rail``, además uno al medio.
* **Viaducto**: sobre el parapeto de hormigón de un puente ferroviario, un pasamanos de acero con sus postes.
* **Desvío** (``railway=switch``): el motor de agujas, una caja junto a la vía.
* **Tope** (``railway=buffer_stop``): marco de acero con la placa roja y blanca, atravesado al final de la vía.
* **Señal** (``railway=signal``): poste con su cabezal y dos luces, del lado y en el sentido que dicen
  ``railway:signal:position`` y ``railway:signal:direction``; las enanas (solo ``railway:signal:minor``) van al suelo.
* **Paso a nivel** (``railway=level_crossing``): en cada lado de la vía, a la derecha de quien llega por la calle,
  un poste con la cruz de San Andrés (``crossing:saltire``), dos luces rojas (``crossing:light``) y, con
  ``crossing:barrier``, la barrera levantada: media calzada (``half``) o entera (``full``/``yes``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from . import props
from .gltf import MeshBuilder
from .layers import add_oriented_box

STEEL = (0.55, 0.57, 0.6)
DARK = (0.12, 0.12, 0.13)
WIRE = (0.25, 0.2, 0.15)
RED, WHITE, YELLOW = (0.8, 0.08, 0.06), (0.95, 0.95, 0.93), (0.95, 0.75, 0.1)
CONTACT = {"rail": 5.5, "light_rail": 5.5, "narrow_gauge": 5.0, "subway": 5.0, "tram": 5.8}
MAX_ITEMS = 1500


@dataclass
class Gear:
    meshes: dict[str, MeshBuilder] = field(default_factory=dict)
    masts: int = 0
    wire_m: float = 0.0
    switches: int = 0
    buffer_stops: int = 0
    signals: int = 0
    level_crossings: int = 0
    third_rail_m: float = 0.0
    railing_m: float = 0.0


def electrified(track) -> bool:
    value = str(track.tags.get("electrified", "")).lower()
    if value in ("contact_line", "yes"):
        return True
    return track.kind == "tram" and value not in ("no", "rail", "ground-level_power_supply", "4th_rail")


def _frame(line: LineString, at: float):
    at = float(np.clip(at, 0.0, line.length))
    a, b = line.interpolate(max(0.0, at - 0.5)), line.interpolate(min(line.length, at + 0.5))
    d = np.array([b.x - a.x, b.y - a.y])
    d /= max(np.linalg.norm(d), 1e-9)
    p = line.interpolate(at)
    return np.array([p.x, p.y]), d, np.array([-d[1], d[0]])


def _post(mesh: MeshBuilder, x: float, y: float, z0: float, z1: float, r: float, colour) -> None:
    add_oriented_box(mesh, (x, y), (1.0, 0.0), r, r, z0, z1, colour)


def _plate(mesh: MeshBuilder, centre, facing, up, half_w: float, half_h: float, colour) -> None:
    """Placa vertical de dos caras centrada en ``centre`` (3D), mirando hacia ``facing`` (2D)."""
    facing = np.array([facing[0], facing[1], 0.0])
    right = np.array([facing[1], -facing[0], 0.0]) * half_w
    up = np.asarray(up, dtype=np.float64) * half_h
    c = np.asarray(centre, dtype=np.float64)
    quad = [c - right - up, c + right - up, c + right + up, c - right + up]
    mesh.add(quad, facing, [0, 1, 2, 0, 2, 3], None, colour)
    mesh.add(quad, -facing, [0, 2, 1, 0, 3, 2], None, colour)


def catenary(tracks: list, gear: Gear, rule: dict, blocked, others) -> None:
    """Postes, ménsulas e hilos sobre las vías electrificadas. ``blocked``: donde no va un poste (calzada,
    edificios); ``others``: árbol de todas las vías, para no plantar un poste encima de otra."""
    masts, wires = gear.meshes["CatenaryMasts"], gear.meshes["CatenaryWires"]
    for own, track in enumerate(tracks):
        if not electrified(track) or track.s is None or track.line.length < 10.0:
            continue
        tram = track.kind == "tram"
        spacing = float(rule["tram_mast_spacing" if tram else "mast_spacing"])
        n = max(2, int(math.ceil(track.line.length / spacing)) + 1)
        stations = np.linspace(0.0, track.line.length, n)
        contact_h = CONTACT.get(track.kind, 5.5)
        hangers = []
        for k, at in enumerate(stations):
            p, d, left = _frame(track.line, at)
            rail = float(track.height([p[0]], [p[1]])[0])
            stagger = 0.2 if k % 2 else -0.2
            hangers.append((p + left * stagger, rail + contact_h))
            if gear.masts >= int(rule["max_masts"]):
                continue
            # Un lugar libre para el poste: lo más cerca posible de la vía, por cualquier lado.
            spot = None
            for offset in (track.gauge / 2 + 2.2, track.gauge / 2 + 3.5, 5.5, 7.5, 9.5) if tram else (track.gauge / 2 + 2.4, track.gauge / 2 + 3.6):
                for side in (-1.0, 1.0):
                    q = p + left * side * offset
                    pt = Point(*q)
                    if blocked is not None and blocked.contains(pt):
                        continue
                    if others is not None and any(int(i) != own for i in others.query(pt, predicate="dwithin", distance=1.6)):
                        continue
                    spot = (q, side, offset)
                    break
                if spot is not None:
                    break
            if spot is None:
                continue
            q, side, offset = spot
            ground = float(track.height([q[0]], [q[1]])[0]) - 0.2
            top = rail + contact_h + (0.4 if tram else 1.6)
            _post(masts, q[0], q[1], ground - 0.5, top, 0.11 if tram else 0.15, STEEL)
            # Ménsula: del poste al eje, a la altura del hilo (tranvía) o del sustentador (tren).
            arm_z = rail + contact_h + (0.25 if tram else 1.3)
            arm = [np.array([*q, arm_z]), np.array([*(p - left * side * 0.3), arm_z])]
            props.tube(masts, arm, 0.05, 4, STEEL)
            if not tram:
                brace = [np.array([*q, rail + contact_h]), np.array([*(p + left * stagger), rail + contact_h + 0.05])]
                props.tube(masts, brace, 0.035, 4, STEEL)
            gear.masts += 1
        # Hilo de contacto, recto entre puntos; y en el tren el sustentador, que cuelga 0,5 m al medio.
        for (a, za), (b, zb) in zip(hangers[:-1], hangers[1:]):
            props.tube(wires, [np.array([*a, za]), np.array([*b, zb])], 0.012, 4, WIRE)
            gear.wire_m += float(np.linalg.norm(b - a))
            if not tram:
                t = np.linspace(0.0, 1.0, 7)
                xy = a[None, :] * (1 - t[:, None]) + b[None, :] * t[:, None]
                z = (za * (1 - t) + zb * t) + 1.2 - 2.0 * t * (1 - t)
                props.tube(wires, np.column_stack([xy, z]), 0.01, 4, WIRE)
                for k in (2, 4):  # péndolas
                    props.tube(wires, [np.array([*xy[k], z[k]]), np.array([*xy[k], za * (1 - t[k]) + zb * t[k]])], 0.006, 3, WIRE)


def _nearest_track(tracks, tree, point: Point, reach: float):
    if tree is None:
        return None
    index = int(tree.nearest(point))
    track = tracks[index]
    return track if track.line.distance(point) <= reach and track.s is not None else None


def items(tracks: list, nodes: list, gear: Gear, rule: dict, roads: list, right_hand: bool, blocked) -> None:
    """Desvíos, topes, señales y pasos a nivel. ``nodes``: (tipo, Point, etiquetas); ``roads``: vías de calle
    (``streets.Way``) para orientar los pasos a nivel."""
    usable = [t for t in tracks if t.s is not None]
    tree = shapely.STRtree([t.line for t in usable]) if usable else None
    road_tree = shapely.STRtree([w.line for w in roads]) if roads else None
    gear_mesh, lamps_red, lamps_green = gear.meshes["RailGear"], gear.meshes["LampsRed"], gear.meshes["LampsGreen"]
    for kind, point, tags in nodes[:MAX_ITEMS]:
        track = _nearest_track(usable, tree, point, 4.0)
        if track is None:
            continue
        at = track.line.project(point)
        p, d, left = _frame(track.line, at)
        rail = float(track.height([p[0]], [p[1]])[0])
        if kind == "switch":
            # Motor de agujas a un costado, sobre su base.
            side = -1.0 if (tags.get("railway:switch") or "") != "left" else 1.0
            c = p + left * side * (track.gauge / 2 + 0.9)
            add_oriented_box(gear_mesh, c, d, 0.6, 0.25, rail - 0.35, rail - 0.05, DARK)
            add_oriented_box(gear_mesh, c, d, 0.45, 0.18, rail - 0.05, rail + 0.25, (0.25, 0.28, 0.3))
            gear.switches += 1
        elif kind == "buffer_stop":
            # El tope mira hacia la vía: hacia el lado donde ésta continúa.
            toward = d if at < track.line.length / 2 else -d
            c = p - toward * 0.4
            for s in (-1.0, 1.0):
                foot = c + left * s * (track.gauge / 2 + 0.1)
                add_oriented_box(gear_mesh, foot, toward, 0.6, 0.1, rail - 0.2, rail + 0.4, DARK)
                props.tube(gear_mesh, [np.array([*(foot - toward * 0.6), rail - 0.1]), np.array([*(foot + toward * 0.2), rail + 1.0])], 0.06, 4, DARK)
            add_oriented_box(gear_mesh, c + toward * 0.25, left, track.gauge / 2 + 0.45, 0.12, rail + 0.6, rail + 1.2, DARK)
            band = 0.2
            for k in range(int((track.gauge + 0.8) / band)):
                u = -(track.gauge / 2 + 0.4) + (k + 0.5) * band
                _plate(gear_mesh, [*(c + toward * 0.38 + left * u), rail + 0.9], toward, (0.0, 0.0, 1.0), band / 2, 0.25, RED if k % 2 else WHITE)
            gear.buffer_stops += 1
        elif kind == "signal":
            way = str(tags.get("railway:signal:direction", "forward")).lower()
            facing = -d if way != "backward" else d  # la cara mira al tren que llega
            travel = -facing
            place = str(tags.get("railway:signal:position", "right" if right_hand else "left")).lower()
            dwarf = not any(k.startswith("railway:signal:main") or k.startswith("railway:signal:combined") or k.startswith("railway:signal:distant")
                            for k in tags) and any(k.startswith("railway:signal:minor") or k.startswith("railway:signal:shunting") for k in tags)  # fmt: skip
            right = np.array([travel[1], -travel[0]])
            side_vec = right if place in ("right", "overhead", "bridge") else -right
            c = p + side_vec * (track.gauge / 2 + (1.0 if dwarf else 2.2))
            head_z = rail + (0.6 if dwarf else 4.2)
            if not dwarf:
                _post(gear_mesh, c[0], c[1], rail - 0.5, head_z - 0.3, 0.07, STEEL)
            add_oriented_box(gear_mesh, c, facing, 0.17, 0.12, head_z - 0.45, head_z + 0.45, DARK)
            front = c + facing * 0.13
            _plate(lamps_green, [*front, head_z + 0.18], facing, (0.0, 0.0, 1.0), 0.07, 0.07, (0.2, 1.0, 0.3))
            _plate(gear_mesh, [*front, head_z - 0.18], facing, (0.0, 0.0, 1.0), 0.07, 0.07, (0.35, 0.05, 0.05))
            gear.signals += 1
        elif kind == "level_crossing":
            if road_tree is None:
                continue
            way = roads[int(road_tree.nearest(point))]
            if way.line.distance(point) > 4.0:
                continue
            r_at = way.line.project(point)
            rp, rd, rleft = _frame(way.line, r_at)
            # Distancia a lo largo de la calle hasta salir de la vía, según el ángulo con que se cruzan.
            sin = max(0.35, abs(float(rd[0] * d[1] - rd[1] * d[0])))
            clear = (track.gauge / 2 + 2.5) / sin
            for direction in (1.0, -1.0):
                travel = rd * direction
                right = np.array([travel[1], -travel[0]])
                side_vec = right if right_hand else -right
                half = way.width / 2 + (way.extra_right if (side_vec @ rleft) < 0 else way.extra_left)
                c = rp - travel * clear + side_vec * (half + 0.8)
                if blocked is not None and blocked.contains(Point(*c)):
                    continue
                z = float(track.height([rp[0]], [rp[1]])[0]) - 0.15
                _post(gear_mesh, c[0], c[1], z - 0.5, z + 3.4, 0.06, WHITE)
                facing = -travel
                if str(tags.get("crossing:saltire", "yes")).lower() != "no":
                    for tilt in (1.0, -1.0):
                        up = np.array([0.0, 0.0, 1.0]) * 0.7 + np.array([*(np.array([facing[1], -facing[0]]) * tilt), 0.0]) * 0.7
                        up /= np.linalg.norm(up)
                        _plate(gear_mesh, [*(c + facing * 0.08), z + 3.0], facing, up, 0.09, 0.6, RED)
                        _plate(gear_mesh, [*(c + facing * 0.09), z + 3.0], facing, up, 0.05, 0.56, WHITE)
                if str(tags.get("crossing:light", "yes")).lower() != "no":
                    across = np.array([facing[1], -facing[0]])
                    add_oriented_box(gear_mesh, c + facing * 0.05, across, 0.45, 0.05, z + 2.05, z + 2.35, DARK)
                    for s in (-1.0, 1.0):
                        _plate(lamps_red, [*(c + facing * 0.11 + across * s * 0.3), z + 2.2], facing, (0.0, 0.0, 1.0), 0.1, 0.1, (1.0, 0.1, 0.05))
                barrier = str(tags.get("crossing:barrier", "no")).lower()
                if barrier in ("yes", "half", "full", "double_half", "gate"):
                    reach = way.width * (0.5 if barrier in ("half", "double_half") else 1.0)
                    # La barrera está levantada: casi vertical, inclinada sobre la calle.
                    base = np.array([*(c + facing * 0.25), z + 1.0])
                    tip = base + np.array([*(-side_vec * reach * 0.17), reach])
                    pieces = 8
                    for k in range(pieces):
                        a = base + (tip - base) * k / pieces
                        b = base + (tip - base) * (k + 1) / pieces
                        props.tube(gear_mesh, [a, b], 0.05, 4, RED if k % 2 else WHITE)
                    add_oriented_box(gear_mesh, c + facing * 0.25, travel, 0.25, 0.2, z, z + 1.1, (0.85, 0.85, 0.82))
            gear.level_crossings += 1


THIRD_RAIL_OFFSET = 0.75  # m del eje del riel más cercano al eje del riel conductor
INSULATOR_EVERY = 5.0
RAILING_LIFT = 0.25  # pasamanos sobre el parapeto
RAILING_POST_EVERY = 2.5


def third_rail(tracks: list, gear: Gear) -> None:
    """Riel conductor a un costado de las vías con ``electrified=rail`` (y otro al medio con ``4th_rail``)."""
    mesh = gear.meshes["RailGear"]
    for track in tracks:
        value = str(track.tags.get("electrified", "")).lower()
        if value not in ("rail", "4th_rail") or track.s is None or track.xy is None or len(track.xy) < 2:
            continue
        xy, top = np.asarray(track.xy, dtype=float), np.asarray(track.rail_top, dtype=float)
        d = np.gradient(xy, axis=0)
        d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
        left = np.column_stack([-d[:, 1], d[:, 0]])
        side = 1.0 if track.osm_id % 2 == 0 else -1.0  # siempre del mismo lado en una vía, sin importar el país
        offsets = [side * (track.gauge / 2 + THIRD_RAIL_OFFSET)] + ([0.0] if value == "4th_rail" else [])
        for off in offsets:
            path = np.column_stack([xy + left * off, top + 0.06])
            props.tube(mesh, path, 0.045, 4, STEEL)
            if off != 0.0:  # la cubierta de seguridad, encima y un poco más ancha
                props.tube(mesh, path + np.array([0.0, 0.0, 0.1]), 0.07, 4, (0.85, 0.78, 0.35))
            length = float(np.sum(np.linalg.norm(np.diff(xy, axis=0), axis=1)))
            gear.third_rail_m += length
            s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
            for at in np.arange(INSULATOR_EVERY / 2, length, INSULATOR_EVERY):
                i = int(min(np.searchsorted(s, at), len(xy) - 1))
                c = xy[i] + left[i] * off
                add_oriented_box(mesh, c, d[i], 0.08, 0.06, top[i] - 0.15, top[i] + 0.02, (0.35, 0.33, 0.3))


def viaduct_railings(spans: list, gear: Gear) -> None:
    """Pasamanos de acero sobre el parapeto de los puentes ferroviarios, con un poste cada ``RAILING_POST_EVERY`` m."""
    from .bridges import LEDGE, PARAPET

    mesh = gear.meshes["RailGear"]
    for span in spans:
        if span.kind != "rail":
            continue
        inside = np.asarray(span.inside, dtype=bool)
        seg_in = np.r_[inside, False] | np.r_[False, inside]  # la muestra toca un tramo dentro del área
        for side, width in ((1.0, span.walk_left), (-1.0, span.walk_right)):
            on = np.asarray(span.on_bridge, dtype=bool) & seg_in
            open_side = span.open_left if side > 0 else span.open_right
            if open_side is not None:
                on &= ~np.asarray(open_side, dtype=bool)  # ahí sigue otro tablero pegado: sin baranda
            across = side * (span.half + width + LEDGE / 2)
            path_xy = span.xy + across[:, None] * span.left
            path_z = span.z + PARAPET + RAILING_LIFT
            runs = np.split(np.arange(len(on)), np.flatnonzero(np.diff(on.astype(int))) + 1)
            for run in runs:
                if len(run) < 2 or not on[run[0]]:
                    continue
                path = np.column_stack([path_xy[run], path_z[run]])
                props.tube(mesh, path, 0.03, 4, STEEL)
                seg = np.linalg.norm(np.diff(path[:, :2], axis=0), axis=1)
                length = float(seg.sum())
                gear.railing_m += length
                s = np.concatenate([[0.0], np.cumsum(seg)])
                for at in np.arange(0.0, length + 1e-6, RAILING_POST_EVERY):
                    p = np.array([np.interp(at, s, path[:, 0]), np.interp(at, s, path[:, 1]), np.interp(at, s, path[:, 2])])
                    props.tube(mesh, [p - np.array([0.0, 0.0, RAILING_LIFT]), p], 0.02, 4, STEEL)


def build(tracks: list, nodes: list, rules: dict, roads: list, right_hand: bool, blocked, spans=None) -> Gear:
    rule = rules["rail_gear"]
    gear = Gear(meshes={name: MeshBuilder() for name in ("CatenaryMasts", "CatenaryWires", "RailGear", "LampsRed", "LampsGreen")})
    if not rule.get("enabled", True):
        return gear
    usable = [t for t in tracks if t.s is not None]
    others = shapely.STRtree([t.line for t in usable]) if usable else None
    if blocked is not None and not blocked.is_empty:
        shapely.prepare(blocked)
    if rule.get("catenary", True):
        catenary(usable, gear, rule, blocked, others)
    if rule.get("third_rail", True):
        third_rail(usable, gear)
    if spans and rule.get("viaduct_railings", True):
        viaduct_railings(spans, gear)
    items(usable, nodes, gear, rule, roads, right_hand, blocked)
    return gear
