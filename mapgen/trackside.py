"""Faja de la vía: lo que hay alrededor de los rieles y que OpenStreetMap casi nunca dibuja.

Una vía real no es una cinta de piedra limpia. Este módulo agrega, con reglas que valen en cualquier país:

* **Balasto con historia**: el tono cambia de a poco por tramos (piedra de distintas partidas, más o menos lavada) y
  los taludes son más terrosos que el techo; bajo cada riel, una franja de óxido (polvo de freno y de riel) y al centro
  de la entrevía manchas de aceite, más en el ferrocarril (sobre todo diésel) que en un metro.
* **Maleza y tierra** en los bordes del balasto y entre vías vecinas, solo donde la vía va en superficie (ni en
  viaducto, ni en terraplén con muros, ni en túnel, ni en un paso a nivel). La cantidad depende del tipo de vía:
  poca en un metro (``railway=subway``, bien mantenido), algo más en un tren ligero, bastante en un ferrocarril y
  mucha en vías de carga, de servicio, desvíos y patios (``usage=freight|industrial``, ``service=*``).
* **Canaleta de cables** de hormigón a un costado de la vía (a uno solo por grupo de vías paralelas).
* **Cierre perimetral** donde la vía en superficie corre en la ciudad: malla de alambre o, junto a una calle en un
  ferrocarril, muro de hormigón. No se dibuja donde OSM ya trae un ``barrier`` cerca, ni frente a calzadas, edificios,
  andenes o pasos a nivel, ni donde el terreno salta (trinchera o terraplén: ahí ya hay muro).
* **Armarios de señalización**, cada tantos cientos de metros junto a la canaleta.

Todo es determinista (semilla por ``osm_id``). Las manchas, la maleza y la malla comparten una sola textura
(``textures.trackside_atlas``); las matas de maleza son copias del modelo de pasto silvestre (``props.grass_tuft``,
lámina ``GrassCards``) y los armarios, copias de un solo modelo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from . import layers, textures
from .gltf import MeshBuilder
from .osm import Feature

UP = np.array([0.0, 0.0, 1.0], dtype=np.float32)
FENCED_KINDS = {"rail", "light_rail", "subway", "narrow_gauge"}
CABINET_COLOUR = (0.58, 0.60, 0.56)
TROUGH_WIDTH = 0.45
TROUGH_HEIGHT = 0.16
DECAL_LIFT = 0.012  # las manchas flotan esto sobre el balasto
EDGE_LIFT = 0.03  # y la maleza sobre el suelo


@dataclass
class Trackside:
    meshes: dict[str, MeshBuilder] = field(default_factory=dict)  # Decals (lámina), Troughs (hormigón), Walls, Gear (color)
    tufts: np.ndarray = field(default_factory=lambda: np.zeros((0, 6)))  # copias de la mata de maleza
    cabinets: np.ndarray = field(default_factory=lambda: np.zeros((0, 6)))  # copias del armario
    fence_m: float = 0.0
    wall_m: float = 0.0
    trough_m: float = 0.0
    weed_m: float = 0.0


def _wave(seed: int, s: np.ndarray, lengths=(23.0, 47.0, 91.0)) -> np.ndarray:
    """Variación suave a lo largo de la vía, en [-1, 1], la misma para el mismo ``seed``."""
    rng = np.random.default_rng(abs(int(seed)) % (2**32))
    total = np.zeros(len(s))
    for k, length in enumerate(lengths):
        total += np.sin(2 * np.pi * s / (length * rng.uniform(0.8, 1.25)) + rng.uniform(0, 2 * np.pi)) / (k + 1)
    return total / sum(1.0 / (k + 1) for k in range(len(lengths)))


def ballast_tone(osm_id: int, s: np.ndarray, base) -> np.ndarray:
    """Color del techo del balasto por muestra: más claro u oscuro y algo más cálido o frío por tramos."""
    light, warm = _wave(osm_id, s), _wave(osm_id + 7919, s, (61.0, 137.0))
    tone = np.asarray(base, dtype=np.float64)[None, :] * (1.0 + 0.12 * light)[:, None]
    tone *= np.column_stack([1.0 + 0.04 * warm, np.ones(len(s)), 1.0 - 0.05 * warm])
    return np.clip(tone, 0.0, 1.0)


def flank_tone(tone) -> np.ndarray:
    """Los taludes juntan tierra y polvo: más pardos y algo más oscuros que el techo."""
    return np.clip(np.asarray(tone, dtype=np.float64) * np.array([0.97, 0.92, 0.82]), 0.0, 1.0)


def weediness(track, rule: dict) -> float:
    """Cuánta maleza deja crecer quien mantiene la vía: 0 nada, 1 un ferrocarril corriente, más en vías de carga."""
    tags = track.tags
    level = float(rule["weeds"].get(track.kind, 0.8))
    if tags.get("usage") in ("freight", "industrial", "military") or tags.get("service") in ("yard", "siding", "spur") or tags.get("railway:traffic_mode") == "freight":
        level = max(level, float(rule["weeds"].get("freight", 1.4)))
    return level


def _oiliness(track) -> float:
    """Manchas de aceite: más en el ferrocarril, y más aún sin catenaria (diésel)."""
    if track.kind == "subway":
        return 0.3
    if track.kind in ("tram", "light_rail"):
        return 0.4
    return 0.6 if str(track.tags.get("electrified", "")).lower() in ("contact_line", "rail", "yes") else 0.85


def _blocks(rng: np.random.Generator, n: int, chance: float, size: int = 3) -> np.ndarray:
    """Tramos al azar (de ``size`` muestras) que se quedan: ``chance`` de cada uno. Devuelve uno por segmento."""
    count = max(1, (n - 1 + size - 1) // size)
    keep = rng.random(count) < chance
    return np.repeat(keep, size)[: max(0, n - 1)]


def _band(mesh: MeshBuilder, edges: list[np.ndarray], keep: np.ndarray, us: list, v: np.ndarray, colour, up_hint=UP) -> None:
    """Franja de varias filas: ``edges`` son bordes (n × 3) de adentro hacia afuera, ``us`` su u y ``v`` la v por muestra."""
    index = np.flatnonzero(keep)
    if not len(index):
        return
    colour = np.asarray(colour, dtype=np.float32)
    for (a, ua), (b, ub) in zip(zip(edges[:-1], us[:-1]), zip(edges[1:], us[1:])):
        p = np.stack([a[index], a[index + 1], b[index + 1], b[index]], axis=1)
        ua, ub = np.broadcast_to(ua, (len(v),)), np.broadcast_to(ub, (len(v),))
        uv = np.stack([np.column_stack([ua[index], v[index]]), np.column_stack([ua[index + 1], v[index + 1]]),
                       np.column_stack([ub[index + 1], v[index + 1]]), np.column_stack([ub[index], v[index]])], axis=1)  # fmt: skip
        normal = np.cross(p[:, 1] - p[:, 0], p[:, 3] - p[:, 0])
        size = np.linalg.norm(normal, axis=1)
        good = size > 1e-9
        if not good.any():
            continue
        p, uv, normal = p[good], uv[good], normal[good] / size[good, None]
        flip = normal @ np.asarray(up_hint, dtype=np.float64) < 0
        p[flip] = p[flip][:, [0, 3, 2, 1]]
        uv[flip] = uv[flip][:, [0, 3, 2, 1]]
        normal[flip] *= -1.0
        cols = colour[index][good] if colour.ndim == 2 else np.broadcast_to(colour, (int(good.sum()), 3))
        base = np.arange(len(p)) * 4
        idx = np.stack([base, base + 1, base + 2, base, base + 2, base + 3], axis=1).ravel()
        mesh.add(p.reshape(-1, 3), np.repeat(normal, 4, axis=0), idx, uv.reshape(-1, 2), np.repeat(cols, 4, axis=0))


def _first_hit(xy: np.ndarray, left: np.ndarray, side: float, offsets: np.ndarray, hit) -> np.ndarray:
    """Por muestra, la primera distancia de ``offsets`` (hacia ``side``) donde ``hit(x, y)`` es verdadero; inf si ninguna."""
    out = np.full(len(xy), np.inf)
    for off in offsets[::-1]:
        probe = xy + side * off * left
        out = np.where(hit(probe[:, 0], probe[:, 1]), off, out)
    return out


def _runs(mask: np.ndarray) -> list[np.ndarray]:
    """Índices de muestras de cada tramo seguido donde ``mask`` (por segmento) es verdadero."""
    runs, start = [], None
    for i, on in enumerate(list(mask) + [False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            runs.append(np.arange(start, i + 1))
            start = None
    return runs


def _lines(geom) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom] if geom.length > 1.0 else []
    return [g for part in getattr(geom, "geoms", []) for g in _lines(part)]


def cabinet_model() -> MeshBuilder:
    """Armario de señalización: zócalo de hormigón, caja metálica con su techito y la puerta marcada."""
    m = MeshBuilder()
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.45, 0.3, -0.2, 0.15, (0.62, 0.61, 0.58))
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.4, 0.25, 0.15, 1.35, CABINET_COLOUR)
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.44, 0.29, 1.35, 1.4, [c * 0.8 for c in CABINET_COLOUR])
    for x in (-0.2, 0.2):  # las dos hojas de la puerta, hacia la vía (+y)
        layers.add_oriented_box(m, (x, 0.252), (1.0, 0.0), 0.185, 0.004, 0.22, 1.28, [c * 0.92 for c in CABINET_COLOUR])
    return m


def build(tracks: list, features: list[Feature], hf, area, rules: dict, carriage=None, buildings=None, platforms=None) -> Trackside:
    """``tracks``: vías ya construidas por ``rails.build``. ``carriage``, ``buildings`` y ``platforms``: donde no va
    nada de esto (geometrías o None)."""
    rule = rules["trackside"]
    out = Trackside(meshes={name: MeshBuilder() for name in ("Decals", "Troughs", "Gear")})
    usable = [t for t in tracks if t.s is not None and t.ballasted and t.proud is not None and len(t.xy) >= 2]
    if not usable:
        return out
    decals, troughs, gear = out.meshes["Decals"], out.meshes["Troughs"], out.meshes["Gear"]
    carriage = carriage if carriage is not None and not carriage.is_empty else None
    hard = [g for g in (carriage, buildings, platforms) if g is not None and not g.is_empty]
    hard = unary_union(hard) if hard else None
    if hard is not None:
        shapely.prepare(hard)
    lines = [t.line for t in usable]
    tree = shapely.STRtree(lines)
    existing = [f.geom for f in features if f.tags.get("barrier") in ("fence", "wall", "retaining_wall", "city_wall", "jersey_barrier", "hedge", "guard_rail")
                and f.geom.geom_type != "Point"]  # fmt: skip
    existing = unary_union(existing).buffer(float(rule["barrier_clearance"])) if existing else None
    tufts, cabinets, walls = [], [], []
    max_tufts, max_cabinets = int(rule["max_tufts"]), int(rule["max_cabinets"])
    # La canaleta va del mismo lado de todo el grupo de vías: el que mira hacia este rumbo (cualquiera, pero fijo).
    heading = np.array([math.cos(0.7), math.sin(0.7)])
    for own, track in enumerate(usable):
        xy, s, n = track.xy, track.s, len(track.xy)
        rng = np.random.default_rng(abs(int(track.osm_id)) * 31 + own)
        tangent = np.gradient(xy, axis=0)
        tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
        left = np.column_stack([-tangent[:, 1], tangent[:, 0]])
        half, th, bed = track.gauge / 2, track.top_half, track.bed_top
        inside = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
        seg_in = inside[:-1] & inside[1:]
        ballast = seg_in & (track.proud[:-1] > 0.5) & (track.proud[1:] > 0.5)
        # En superficie: con todo su balasto, sin subir (ni viaducto ni terraplén), ni sobre una calzada.
        ground = (track.proud > 0.5) & (track.lift < 0.05) & (not (track.bridge or track.elevated))
        if carriage is not None:
            ground &= shapely.distance(carriage, shapely.points(xy)) > th + 0.3
        surface = seg_in & ground[:-1] & ground[1:]
        z = bed + DECAL_LIFT + (own % 2) * 0.003  # dos vías vecinas no pelean por el mismo plano
        v = s / 8.0 + rng.uniform(0, 1)
        # ---- óxido bajo los rieles y aceite al centro
        if rule["stains"]:
            rust = ballast & _blocks(rng, n, 0.85, 2)
            for side in (-1.0, 1.0):
                centre = side * (half + 0.035)
                edges = [np.column_stack([xy + (centre + d) * left, z]) for d in (-0.24, 0.24)]
                _band(decals, edges, rust, [textures.trackside_uv("rust", 0.0), textures.trackside_uv("rust", 1.0)], v, (1.0, 1.0, 1.0))
            oil = ballast & _blocks(rng, n, _oiliness(track), 2)
            edges = [np.column_stack([xy + d * left, z + 0.001]) for d in (-0.55, 0.55)]
            _band(decals, edges, oil, [textures.trackside_uv("oil", 0.0), textures.trackside_uv("oil", 1.0)], v * 0.8, (1.0, 1.0, 1.0))
        if not surface.any():
            continue
        others = [lines[int(i)] for i in tree.query(track.line.buffer(16.0)) if int(i) != own]
        other = unary_union(others) if others else None
        # ---- qué hay a cada lado: otra vía (a qué distancia), o lo primero que estorba
        reach_free = np.arange(th + 0.5, th + 6.01, 0.5)
        sides = {}
        for side in (-1.0, 1.0):
            neighbour = np.full(n, np.inf)
            if other is not None:
                neighbour = _first_hit(xy, left, side, np.arange(1.0, 14.01, 0.5), lambda x, y: shapely.distance(other, shapely.points(x, y)) < 0.5)
            free = _first_hit(xy, left, side, reach_free, lambda x, y: shapely.contains_xy(hard, x, y)) if hard is not None else np.full(n, np.inf)
            if other is not None:
                near_track = _first_hit(xy, left, side, reach_free, lambda x, y: shapely.distance(other, shapely.points(x, y)) < th + 0.3)
                free = np.minimum(free, near_track)
            sides[side] = (neighbour, free)
        # ---- maleza y tierra en los bordes, y entre vías
        weeds = weediness(track, rule)
        green = np.array(rule["weed_colour"], dtype=np.float64)
        if weeds > 0:
            tint = np.clip(green[None, :] * (1.0 + 0.12 * _wave(track.osm_id + 3, s))[:, None], 0.0, 1.0)
            for side in (-1.0, 1.0):
                neighbour, free = sides[side]
                between = neighbour < 12.0
                patch = surface & _blocks(rng, n, min(0.95, 0.3 + 0.45 * weeds), 3)
                outer = np.minimum(th + 1.2 + 0.6 * min(weeds, 1.5), free - 0.2)
                mid = neighbour / 2.0
                r_out = np.where(between, mid, outer)
                r_in = np.maximum(np.where(between, np.minimum(th - 0.35, mid - 1.0), th - 0.35), half + 0.6)  # nunca dentro de la trocha
                u_out = np.where(between, 0.45 if weeds >= 0.6 else 0.3, 1.0)
                u_low = 0.0 if weeds >= 0.6 else 0.12  # vía bien cuidada: la parte rala de la lámina
                patch &= (r_out[:-1] > r_in[:-1] + 0.3) & (r_out[1:] > r_in[1:] + 0.3)
                if not patch.any():
                    continue
                edges, us = [], []
                for k in np.linspace(0.0, 1.0, 5):
                    r = r_in + k * (r_out - r_in)
                    pos = xy + side * r[:, None] * left
                    slope = bed - np.maximum(r - th, 0.0) / 1.5  # el talud del balasto (1,5 de base por 1 de alto)
                    zr = np.maximum(slope, hf.sample(pos[:, 0], pos[:, 1])) + EDGE_LIFT + (own % 2) * 0.004
                    edges.append(np.column_stack([pos, zr]))
                    us.append(textures.trackside_uv("edge", u_low + k * (u_out - u_low)))
                _band(decals, edges, patch, us, v * 1.1 + (0.5 if side > 0 else 0.0), tint)
                out.weed_m += float(np.diff(s)[patch].sum())
                # Matas sueltas donde hay maleza: copias del pasto silvestre.
                want = int(np.diff(s)[patch].sum() * 0.35 * weeds)
                if want and len(tufts) < max_tufts:
                    seg = rng.choice(np.flatnonzero(patch), size=min(want, max_tufts - len(tufts)))
                    f = rng.random(len(seg))
                    k = rng.uniform(0.35, 0.95, len(seg))
                    r = r_in[seg] + k * (r_out[seg] - r_in[seg])
                    base = xy[seg] * (1 - f[:, None]) + xy[seg + 1] * f[:, None]
                    lat = left[seg]
                    pos = base + side * r[:, None] * lat
                    zz = np.maximum(bed[seg] - np.maximum(r - th, 0.0) / 1.5, hf.sample(pos[:, 0], pos[:, 1]))
                    size = rng.uniform(0.5, 1.0, len(seg))
                    tufts += [[p[0], p[1], q, a, sz, sz * h] for p, q, a, sz, h in zip(pos, zz, rng.uniform(0, 2 * np.pi, len(seg)), size, rng.uniform(0.6, 1.1, len(seg)))]
        # ---- canaleta, cierre y armarios: solo del lado de afuera del grupo de vías
        if track.kind not in FENCED_KINDS:
            continue
        open_sides = [side for side in (-1.0, 1.0) if np.median(sides[side][0][np.r_[surface, False] | np.r_[False, surface]]) > 12.0]
        mean_left = left.mean(axis=0)
        trough_side = None
        if open_sides:
            # Con los dos lados libres (vía sola) se elige por el rumbo; con uno solo, solo si es el del rumbo: en un
            # par de vías la canaleta queda una vez y no dos.
            facing = [side for side in open_sides if side * float(mean_left @ heading) >= 0]
            trough_side = facing[0] if facing else None
        foot = th + 1.0  # pie del talud del balasto
        urban = None
        if hard is not None:
            urban = shapely.distance(hard, shapely.points(xy)) < float(rule["urban_reach"])
        for side in open_sides:
            neighbour, free = sides[side]
            fence_off = np.minimum(th + float(rule["fence_offset"]), free - 0.4)
            c_off = foot + 0.35
            has_trough = rule["troughs"] and side == trough_side
            # La canaleta va donde cabe con algo de holgura; el cierre, más allá de ella o, si no hay, al pie del balasto.
            room = has_trough & (free > c_off + TROUGH_WIDTH / 2 + 0.9)
            min_fence = np.where(room, c_off + TROUGH_WIDTH / 2 + 0.4, th + 0.6)
            # ---- canaleta de cables
            if has_trough:
                fits = surface & room[:-1] & room[1:]
                for run in _runs(fits):
                    if len(run) < 2:
                        continue
                    centre = xy[run] + side * c_off * left[run]
                    g = hf.sample(centre[:, 0], centre[:, 1])
                    top = g + TROUGH_HEIGHT
                    lo = xy[run] + side * (c_off - TROUGH_WIDTH / 2) * left[run]
                    hi = xy[run] + side * (c_off + TROUGH_WIDTH / 2) * left[run]
                    a, b = np.column_stack([lo, top]), np.column_stack([hi, top])
                    run_s = s[run] - s[run[0]]
                    keep = np.ones(len(run) - 1, bool)
                    _band(troughs, [a, b], keep, [0.0, TROUGH_WIDTH / 2], run_s / 2.0, (0.86, 0.85, 0.82))
                    for edge, normal_side in ((lo, -side), (hi, side)):
                        low, high = np.column_stack([edge, g - 0.15]), np.column_stack([edge, top])
                        hint = np.append(normal_side * left[run].mean(axis=0), 0.0)
                        _band(troughs, [low, high], keep, [0.0, 0.16], run_s / 2.0, (0.78, 0.77, 0.74), hint)
                    out.trough_m += float(run_s[-1])
                # Armarios junto a la canaleta, cada tantos metros.
                every = float(rule["cabinet_every"])
                at = rng.uniform(0.3, 1.0) * every
                while at < s[-1] and len(cabinets) < max_cabinets:
                    i = int(np.clip(np.searchsorted(s, at) - 1, 0, n - 2))
                    off = c_off + 0.75
                    if fits[i] and free[i] > off + 0.6 and (not np.isfinite(fence_off[i]) or fence_off[i] > off + 0.5):
                        p = xy[i] + side * off * left[i]
                        towards = -side * left[i]
                        yaw = math.atan2(-towards[0], towards[1])  # la puerta (+y del modelo) mira a la vía
                        cabinets.append([p[0], p[1], float(hf.sample(np.array([p[0]]), np.array([p[1]]))[0]), yaw, 1.0, 1.0])
                    at += every * rng.uniform(0.6, 1.4)
            # ---- cierre perimetral
            if not rule["fences"] or urban is None:
                continue
            ok = ground & urban & (fence_off >= min_fence) & inside
            # Ni en un paso a nivel ni junto a él: la vía sale del balasto completo unos metros antes.
            crossing = track.proud < 0.5
            for _ in range(2):
                crossing = crossing | np.r_[crossing[1:], False] | np.r_[False, crossing[:-1]]
            ok &= ~crossing
            fence_off = np.where(ok, fence_off, np.nan)
            pos = xy + side * np.nan_to_num(fence_off)[:, None] * left
            g = hf.sample(pos[:, 0], pos[:, 1])
            ok &= np.abs(g - (track.terrain if track.terrain is not None else g)) < 1.2  # el terreno no salta: ni trinchera ni terraplén
            seg_ok = ok[:-1] & ok[1:]
            for run in _runs(seg_ok):
                if len(run) < 2:
                    continue
                offs = np.minimum.accumulate(fence_off[run][::-1])[::-1]
                offs = np.minimum(offs, np.minimum.accumulate(fence_off[run]))  # que no zigzaguee: se ajusta al más angosto vecino
                offs = np.maximum(offs, min_fence[run])
                line = LineString(xy[run] + side * offs[:, None] * left[run])
                keep_out = [g for g in (existing, hard.buffer(0.2) if hard is not None else None) if g is not None]
                for part in _lines(line.difference(unary_union(keep_out)) if keep_out else line):
                    near_road = carriage is not None and part.distance(carriage) < float(rule["wall_near_road"])
                    if track.kind == "rail" and near_road:
                        walls.append(part)
                        continue
                    _fence(decals, gear, part, hf, float(rule["fence_height"]))
                    out.fence_m += part.length
    if walls:
        from . import barriers

        meshes, _ = barriers.build([Feature("barrier", line, {"barrier": "wall", "height": str(rule["wall_height"])}) for line in walls], hf, area)
        out.meshes["Walls"] = meshes["Walls"]
        out.wall_m = float(sum(line.length for line in walls))
    out.tufts = np.asarray(tufts, dtype=np.float64).reshape(-1, 6)
    out.cabinets = np.asarray(cabinets, dtype=np.float64).reshape(-1, 6)
    return out


def _fence(sheet: MeshBuilder, posts: MeshBuilder, line: LineString, hf, height: float) -> None:
    """Malla de alambre sobre el terreno (lámina calada, ambas caras) con un poste cada 3 m."""
    xy = np.asarray(line.segmentize(3.0).coords, dtype=np.float64)
    if len(xy) < 2:
        return
    g = hf.sample(xy[:, 0], xy[:, 1])
    run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
    v = run / textures.TRACKSIDE_MESH_LENGTH
    lo, hi = np.column_stack([xy, g - 0.05]), np.column_stack([xy, g + height])
    seg = np.diff(xy, axis=0)
    hint = np.append(np.array([-seg[:, 1].mean(), seg[:, 0].mean()]), 0.0)
    _band(sheet, [lo, hi], np.ones(len(xy) - 1, bool), [textures.trackside_uv("mesh", 0.0), textures.trackside_uv("mesh", 1.0)], v, (0.78, 0.8, 0.8), hint)
    tangent = np.gradient(xy, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
    for p, d, z0 in zip(xy, tangent, g):
        layers.add_oriented_box(posts, p, d, 0.03, 0.03, z0 - 0.2, z0 + height + 0.05, (0.5, 0.52, 0.52))


def nodes(side: Trackside, material, concrete, stats: dict | None = None) -> list:
    """Nodos de la escena: ``material(nombre, **opciones)`` da el índice de un material compartido por nombre y
    ``concrete()`` el del hormigón."""
    from . import props
    from .gltf import Node

    out = []
    atlas = lambda: material("TracksideAtlas", image=textures.trackside_atlas(), image_mime="image/png", repeat=True, roughness=0.95,
                             alpha_cutoff=0.5, double_sided=True)  # fmt: skip
    if not side.meshes["Decals"].empty:
        out.append(Node("Trackside", [(side.meshes["Decals"], atlas())]))
    if not side.meshes["Troughs"].empty:
        out.append(Node("CableTroughs", [(side.meshes["Troughs"], concrete())]))
    if "Walls" in side.meshes and not side.meshes["Walls"].empty:
        out.append(Node("TrackWalls", [(side.meshes["Walls"], concrete())]))
    if not side.meshes["Gear"].empty:
        out.append(Node("TrackFencePosts", [(side.meshes["Gear"], material("RailGear", roughness=0.6, metallic=0.5))]))
    if len(side.tufts):
        grass = material("GrassCards", image=textures.grass_cards(), image_mime="image/png", roughness=0.9, alpha_cutoff=0.4)
        model = props.grass_tuft("wild", (0.78, 0.8, 0.55))["grass"]
        out.append(Node("TrackWeeds", [(model, grass)], side.tufts))
    if len(side.cabinets):
        out.append(Node("SignalCabinets", [(cabinet_model(), material("SignalCabinets", roughness=0.6, metallic=0.3))], side.cabinets))
    if stats is not None:
        found = {"track_weeds_m": side.weed_m, "track_fence_m": side.fence_m, "track_walls_m": side.wall_m, "cable_trough_m": side.trough_m,
                 "track_weed_tufts": len(side.tufts), "signal_cabinets": len(side.cabinets)}  # fmt: skip
        stats.update({k: int(round(v)) for k, v in found.items() if v})
    return out
