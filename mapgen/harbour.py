"""Puertos: barcos, contenedores y grúas pórtico, leídos de la imagen satelital y de OSM.

Nadie mapea los barcos ni los contenedores (se mueven), pero se ven en la imagen. Reglas, iguales en cualquier puerto:

* **Barcos.** Sobre el mar (o una dársena), lo que no es agua y tiene forma de barco: una mancha alargada
  (largo de 10 a 400 m, al menos 2,2 veces su ancho, que llena al menos la mitad de su rectángulo contando
  como casco las bodegas abiertas, y al menos 0,42 sin ellas). Varios barcos abarloados, o botes en un
  amarradero, se ven como una sola mancha: se erosiona hasta que se separa y cada barco recupera sus píxeles.
  Una mancha que toca la orilla y sale de ella en ángulo (más de 45°) es la pluma de una grúa, no un barco:
  un barco atraca de costado. Se dibuja del largo, ancho y rumbo de la mancha, con la proa en la punta más
  angosta, y de un tipo que sale de la forma y del color (``ship_kind``): portacontenedores, granelero,
  buque gris, carga general o bote. Las piezas y las texturas están en ``harbour_art``.
* **Contenedores.** Dentro de un terminal de contenedores (``man_made=container_terminal``) o un puerto
  (``industrial=port``, ``landuse=harbour|port``), el patio se divide en celdas de un contenedor de 40 pies,
  alineadas con el terminal. Va una pila donde la celda tiene color de contenedor (saturado) o es blanca y
  bastante más clara que el pavimento de ese patio, y no hay edificio, calle, vía férrea ni agua, ni está en
  los 35 m junto al agua, bajo el pórtico de las grúas. Las pilas vienen en bloques: una celda suelta o una franja
  de una sola caja de ancho (una raya pintada, el riel de una grúa) no cuenta.
* **Grúas pórtico.** A lo largo del frente de atraque de un terminal de contenedores (su borde junto al agua),
  una grúa cada ``crane_spacing`` metros: pórtico de cuatro patas, viga y pluma sobre el agua.
"""

from __future__ import annotations

from . import vessels

import colorsys
import math
from dataclasses import dataclass

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import LineString, MultiPoint, Polygon
from shapely.ops import unary_union

from . import harbour_art as art, dockside
from .gltf import MeshBuilder
from .harbour_art import BOX_H, BOX_L, BOX_W, PALETTE
from .layers import polygons_of

HULLS = [(0.1, 0.1, 0.11), (0.4, 0.09, 0.07), (0.1, 0.17, 0.32), (0.24, 0.26, 0.27), (0.08, 0.22, 0.13)]  # costado (sRGB)
SUPERSTRUCTURE = (0.88, 0.88, 0.86)
SLOT_GAP = 0.35
APRON = 35.0  # franja junto al agua bajo las grúas pórtico (hasta su pata de tierra): ahí no se apilan contenedores


@dataclass
class Ship:
    centre: tuple[float, float]
    axis: tuple[float, float]  # unitario, hacia la proa
    length: float
    beam: float
    deck: tuple[float, float, float]
    containers: list  # colores de las pilas en cubierta (vacía si no es portacontenedores)
    kind: str = "cargo"
    draft_m: float | None = None


def _pixel_grid(shape, rect):
    """Coordenadas locales del centro de cada píxel de una imagen de ``rect`` (norte arriba)."""
    h, w = shape[:2]
    x0, y0, x1, y1 = rect
    xs = x0 + (np.arange(w) + 0.5) * (x1 - x0) / w
    ys = y1 - (np.arange(h) + 0.5) * (y1 - y0) / h
    return np.meshgrid(xs, ys)


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """Grupos de píxeles vecinos (4-conexos) de ``mask``: lista de arrays de índices planos."""
    h, w = mask.shape
    label = np.full(mask.shape, -1, dtype=np.int64)
    out = []
    flat = mask.ravel()
    lab = label.ravel()
    for start in np.flatnonzero(flat):
        if lab[start] >= 0:
            continue
        stack = [start]
        lab[start] = len(out)
        members = []
        while stack:
            p = stack.pop()
            members.append(p)
            r, c = divmod(p, w)
            for q, ok in ((p - 1, c > 0), (p + 1, c < w - 1), (p - w, r > 0), (p + w, r < h - 1)):
                if ok and flat[q] and lab[q] < 0:
                    lab[q] = len(out)
                    stack.append(q)
        out.append(np.array(members))
    return out


def _saturation(rgb: np.ndarray) -> np.ndarray:
    mx, mn = rgb.max(axis=-1), rgb.min(axis=-1)
    return np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)


def _holes(members: np.ndarray, shape) -> int:
    """Píxeles encerrados por el grupo ``members`` (huecos), contados aparte."""
    r, c = np.divmod(members, shape[1])
    r0, c0 = r.min(), c.min()
    mask = np.zeros((r.max() - r0 + 3, c.max() - c0 + 3), np.uint8)
    mask[r - r0 + 1, c - c0 + 1] = 255
    im = Image.fromarray(mask).copy()  # fromarray comparte la memoria: sin copia, floodfill no pinta
    ImageDraw.floodfill(im, (0, 0), 128)
    return int((np.asarray(im) == 0).sum())


def _split(members: np.ndarray, shape, min_px: float, raw: np.ndarray | None = None, max_erode: int = 6) -> list[np.ndarray]:
    """Parte una mancha en barcos: núcleos separados (en la máscara sin cerrar ``raw``, o erosionando) y cada uno
    recupera los píxeles más cercanos de la mancha."""
    r, c = np.divmod(members, shape[1])
    r0, c0 = r.min(), c.min()
    h, w = r.max() - r0 + 1, c.max() - c0 + 1
    mask = np.zeros((h, w), bool)
    mask[r - r0, c - c0] = True
    im = Image.fromarray(mask.astype(np.uint8) * 255)

    def cores():
        if raw is not None:  # dos cascos abarloados: la rendija entre ellos se ve antes de cerrar la máscara
            yield 0, raw[r0 : r0 + h, c0 : c0 + w] & mask
        eroded = im
        for k in range(1, max_erode + 1):
            eroded = eroded.filter(ImageFilter.MinFilter(3))
            yield k, np.asarray(eroded) > 127

    for k, core in cores():
        seeds = [m for m in _components(core) if len(m) >= min_px / 6]
        if len(seeds) < 2:
            if not core.any():
                return []
            continue
        label = np.full((h, w), -1, np.int64)
        for i, m in enumerate(seeds):
            label.ravel()[m] = i
        for _ in range(2 * k + 8):  # crecer cada núcleo dentro de la mancha
            grown = label.copy()
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                shifted = np.full_like(label, -1)
                shifted[max(dr, 0) : h + min(dr, 0), max(dc, 0) : w + min(dc, 0)] = label[max(-dr, 0) : h + min(-dr, 0), max(-dc, 0) : w + min(-dc, 0)]
                take = mask & (grown < 0) & (shifted >= 0)
                grown[take] = shifted[take]
            if (grown == label).all():
                break
            label = grown
        out = []
        for i in range(len(seeds)):
            rr, cc = np.nonzero(label == i)
            if len(rr) >= min_px:
                out.append((rr + r0) * shape[1] + (cc + c0))
        return out
    return []


def _sticks_out(box: Polygon, axis, shore, reach: float = 6.0) -> bool:
    """¿La caja toca la orilla y sale de ella en ángulo (más de 45°)? Un barco atracado queda de costado."""
    near = shore.intersection(box.buffer(reach))
    if near.is_empty:
        return False
    pts = np.concatenate([np.asarray(g.coords)[:, :2] for g in getattr(near, "geoms", [near]) if g.geom_type == "LineString" and len(g.coords) > 1] or [np.zeros((0, 2))])
    if len(pts) < 2 or np.ptp(pts, axis=0).max() < 3.0:
        return False
    pts = pts - pts.mean(axis=0)
    direction = np.linalg.svd(pts, full_matrices=False)[2][0]
    return abs(float(direction @ np.asarray(axis))) < 0.7


def find_ships(img: np.ndarray, rect, water, rule: dict) -> list[Ship]:
    """Barcos en ``water`` según la imagen ``img`` (H×W×3, 0-255) del rectángulo ``rect``."""
    if water is None or water.is_empty:
        return []
    gx, gy = _pixel_grid(img.shape, rect)
    px = (rect[2] - rect[0]) / img.shape[1]
    inner = water.buffer(-2.0)
    if inner.is_empty:
        return []
    wet = shapely.contains_xy(inner, gx, gy)
    if wet.sum() < 400:
        return []
    rgb = img.astype(np.float32)
    ref = np.median(rgb[wet], axis=0)
    diff = np.linalg.norm(rgb - ref, axis=-1)
    spread = np.median(np.abs(diff[wet] - np.median(diff[wet])))
    odd = wet & (diff > max(float(rule["ship_contrast"]), 5.0 * float(spread)))
    # Abrir y cerrar: sin puntitos sueltos (espuma, boyas) y sin huecos dentro de un casco.
    m = Image.fromarray((odd * 255).astype(np.uint8))
    m = m.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    opened = (np.asarray(m) > 127) & wet
    m = m.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    odd = (np.asarray(m) > 127) & wet
    ships = []
    lo_len, hi_len = rule["ship_length"]
    min_area = max(40.0, lo_len * 3.0)

    def measure(members):
        r, c = np.divmod(members, img.shape[1])
        pts = np.column_stack([gx[r, c], gy[r, c]])
        box = MultiPoint(pts).minimum_rotated_rectangle
        if not isinstance(box, Polygon):
            return None
        corners = np.asarray(box.exterior.coords)[:4]
        sides = [corners[1] - corners[0], corners[2] - corners[1]]
        lengths = [float(np.linalg.norm(s)) + px for s in sides]
        k = int(np.argmax(lengths))
        length, beam = lengths[k], lengths[1 - k]
        # Las bodegas abiertas de un granelero o la sombra de la superestructura son huecos del casco, no agua.
        solid = len(members) * px * px / max(length * beam, 1e-6)
        fill = solid + _holes(members, img.shape) * px * px / max(length * beam, 1e-6)
        # Una pluma de grúa sobre el agua y su sombra encierran agua: llena con los huecos, pero rala sin ellos.
        good = lo_len <= length <= hi_len and 3.0 <= beam <= 65.0 and length >= 2.2 * beam and fill >= 0.5 and solid >= 0.42
        # Un barco de más de 60 m es al menos cuatro veces más largo que ancho: si no, son dos abarloados.
        slim = length < 60.0 or length >= 4.0 * beam
        return good, slim, r, c, pts, corners, sides, k, length, beam

    shore = water.boundary
    candidates = []
    for members in _components(odd):
        if len(members) * px * px < min_area:
            continue
        got = measure(members)
        if got is None:
            continue
        if got[0] and got[1]:
            candidates.append(got)
            continue
        # Varios barcos abarloados (o botes en un amarradero) se ven como una mancha: se separan erosionándola.
        pieces = [p for p in (measure(piece) for piece in _split(members, img.shape, min_area / (px * px), opened)) if p is not None and p[0]]
        candidates += pieces or ([got] if got[0] else [])
    for _, _, r, c, pts, corners, sides, k, length, beam in candidates:
        axis = sides[k] / max(np.linalg.norm(sides[k]), 1e-9)
        centre = corners.mean(axis=0)
        if length >= 25.0 and _sticks_out(Polygon(corners), axis, shore):
            continue  # la pluma de una grúa de muelle, no un barco: un barco atraca de costado
        # Proa: la punta más angosta.
        t = (pts - centre) @ axis
        across = np.abs((pts - centre) @ np.array([-axis[1], axis[0]]))
        tip = length * 0.35
        front, back = across[t > tip], across[t < -tip]
        if len(front) and len(back) and np.percentile(front, 90) > np.percentile(back, 90):
            axis = -axis
        colours = rgb[r, c] / 255.0
        sat = _saturation(colours)
        deck = tuple(float(v) for v in np.median(colours, axis=0))
        stacks = []
        if length >= 60.0 and np.mean((sat > 0.35) & (colours.max(axis=-1) > 0.35)) > 0.2:
            # Portacontenedores: color de cada fila de pilas, leído a lo largo del eje.
            rows = int((length * 0.62) // (BOX_L + 1.0))
            for i in range(rows):
                at = -length * 0.5 + length * 0.2 + (i + 0.5) * (BOX_L + 1.0)
                near = np.abs(t - at) < BOX_L / 2
                stacks.append(tuple(float(v) for v in (np.median(colours[near], axis=0) if near.any() else deck)))
        kind = ship_kind(length, beam, float(np.median(sat)), bool(stacks))
        if rule.get("vessel_variants"):
            kind = dockside.vessel_kind(kind,length,beam,colours)
        ships.append(Ship((float(centre[0]), float(centre[1])), (float(axis[0]), float(axis[1])), length, beam, deck, stacks, kind))
        if len(ships) >= int(rule["max_ships"]):
            break
    return ships


# ---- dibujo (texturas y piezas en harbour_art)

ANTIFOULING = (0.5, 0.13, 0.11)  # rojo de la obra viva, que asoma en la línea de flotación
GLASS = (0.06, 0.08, 0.1)
LIFEBOAT = (0.95, 0.45, 0.08)
NAVAL = {"hull": (0.45, 0.48, 0.5), "house": (0.56, 0.59, 0.61), "deck": (0.3, 0.32, 0.33), "boot": (0.1, 0.1, 0.11)}
CRANE_COLOURS = [(0.12, 0.36, 0.64), (0.72, 0.16, 0.12), (0.86, 0.86, 0.83), (0.92, 0.5, 0.08)]


def _hash01(*values) -> float:
    h = 2166136261
    for v in values:
        h = ((h ^ (int(v) & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
    return h / 0xFFFFFFFF


def ship_kind(length: float, beam: float, deck_saturation: float, containers: bool) -> str:
    """Tipo de barco por su forma y su color vistos desde arriba."""
    if containers:
        return "container"
    if length < 30.0:
        return "small"
    if 50.0 <= length <= 250.0 and length >= 5.5 * beam and deck_saturation < 0.12:
        return "naval"  # largo, fino y gris de punta a punta
    return "bulk" if length >= 90.0 else "cargo"


def _hull_profile(L: float, B: float) -> tuple[np.ndarray, np.ndarray]:
    """Fracción del largo (0 popa, 1 proa) y medio ancho de cada estación del casco."""
    us = np.concatenate([[0.0, 0.03, 0.07], np.linspace(0.15, 0.7, 4), np.linspace(0.76, 1.0, 9)])
    half = np.empty_like(us)
    for i, u in enumerate(us):
        if u < 0.07:
            half[i] = B / 2 * (0.84 + 0.16 * math.sqrt(u / 0.07))  # popa redondeada
        elif u > 0.7:
            half[i] = B / 2 * max(0.03, 1.0 - ((u - 0.7) / 0.3) ** 1.7)  # proa afinada
        else:
            half[i] = B / 2
    return us, half


def _house(mesh, centre, ax, half_len, half_w, z, floors, colour, paint, bridge=True):
    """Superestructura: pisos de 2,8 m con su franja de ventanas, puente con ventanal y alerones."""
    side = np.array([-ax[1], ax[0]])
    h = floors * 2.8
    art.box(mesh, centre, ax, half_len, half_w, z, z + h, art.tint(colour, paint))
    glass = art.tint(GLASS, paint)
    for k in range(floors):
        art.box(mesh, centre, ax, half_len + 0.06, half_w + 0.06, z + k * 2.8 + 1.1, z + k * 2.8 + 2.0, glass)
        art.box(mesh, centre, ax, half_len + 0.08, half_w + 0.08, z + k * 2.8 + 2.7, z + k * 2.8 + 2.85, art.tint(colour, paint))  # cubierta del piso
    top = z + h
    if bridge:
        front = centre + ax * half_len * 0.35
        art.box(mesh, front, ax, half_len * 0.55, half_w * 0.9, top, top + 2.8, art.tint(colour, paint))
        art.box(mesh, front, ax, half_len * 0.55 + 0.06, half_w * 0.9 + 0.06, top + 1.0, top + 2.2, glass)
        art.box(mesh, front + ax * (half_len * 0.4), ax, 0.8, half_w * 1.15, top + 0.6, top + 1.0, art.tint(colour, paint))  # alerones
        top += 2.8
        # mástil del radar
        mast = front - ax * half_len * 0.2
        art.box(mesh, mast, ax, 0.25, 0.25, top, top + 6.0, art.tint(colour, paint))
        art.box(mesh, mast, ax, 0.2, half_w * 0.5, top + 4.5, top + 4.8, art.tint(colour, paint))
        art.box(mesh, mast + ax * 0.6, side, 1.6, 0.25, top + 6.0, top + 6.4, art.tint((0.2, 0.2, 0.2), paint))
    return top


def ship_mesh(metal: MeshBuilder, boxes: MeshBuilder, ship: Ship, level: float, seed: int, paint, box_mean, detail=None, fittings=None) -> None:
    """Casco con obra viva, borda y arrufo; cubierta; y la carga y la superestructura de cada tipo de barco."""
    L, B = ship.length, ship.beam
    kind = ship.kind
    draft = ship.draft_m if ship.draft_m is not None else vessels.draft(kind, L, B)
    ax = np.asarray(ship.axis, np.float64)
    side = np.array([-ax[1], ax[0]])
    c = np.asarray(ship.centre, np.float64)
    freeboard, wall = vessels.dimensions(kind,L)
    sheer = freeboard * .35
    us, half = _hull_profile(L, B)
    enhanced = detail in ("high", "ultra")
    if kind in vessels.PROFILES:
        us = np.linspace(0, 1, 16)
        half = B * .5 * np.interp(us, [0, .1, .24, .59, .8, .92, 1], vessels.PROFILES[kind])
    if detail == "far" and kind != "naval":
        us, half = np.r_[us[:-1:2], 1.], np.r_[half[:-1:2], half[-1]]
    if enhanced and kind != "naval":
        stations = np.linspace(0, 1, (20 if L < 30 else 48) if detail == "ultra" else (14 if L < 30 else 28))
        half = np.interp(stations, us, half)
        us = stations
    x = -L / 2 + us * L
    deck_z = level + freeboard + sheer * np.clip((us - 0.7) / 0.3, 0.0, 1.0) ** 2

    if kind in ("yacht","flybridge"):
        deck_z -= .39 * np.clip(1. - us / .13, 0., 1.)

    def at(i, s):
        return c + ax * x[i] + side * half[i] * s

    if kind == "naval":
        hull, boot, deck, house = NAVAL["hull"], NAVAL["boot"], NAVAL["deck"], NAVAL["house"]
    else:
        hull, boot = HULLS[seed % len(HULLS)], ANTIFOULING
        deck = tuple(float(v) * 0.8 for v in ship.deck)
        house = SUPERSTRUCTURE
    if kind in ("yacht","flybridge"):
        hull = (.91, .94, .93) if seed % 3 else (.13, .22, .33)
        boot, deck = (.05, .12, .17), (.76, .62, .46)
    elif kind in ("skiff","passenger","research","seiner","fishing"):
        hull, boot = (.055,.43,.49),(.13,.21,.25)
    elif kind in ("tug","pilot","harbour_tug"):
        hull, boot, deck = (.095,.152,.204),(.42,.12,.07),(.34,.405,.42)
    elif kind == "ferry":
        hull, boot = (.92, .93, .91), (.09, .27, .37)
    t_hull, t_boot, t_deck = art.tint(hull, paint), art.tint(boot, paint), art.tint(deck, paint)
    # anillo: estribor de popa a proa, babor de proa a popa (afuera queda a la derecha), cerrando por el espejo de popa
    n = len(us)
    ring = [(i, -1) for i in range(n)] + [(i, 1) for i in reversed(range(n))]
    scale = art.PAINT_TILE_M
    run = 0.0
    rail = art.tint((.77, .8, .82), paint)
    wear = None
    if enhanced and kind in ("fishing", "seiner", "research", "harbour_tug", "tug", "bulk", "cargo", "container", "tanker"):
        # Zonas de trabajo en ambos costados. Ancho mínimo de una cuaderna para LOD alto.
        contact = np.array([-.31, .29]) if L >= 60 else np.linspace(-.29, .174, 6)
        rub = np.exp(-((us[:, None] - .5 - contact) / .039)**2).max(axis=1)
        leads = np.array([-.274, .295, .365]) if L >= 60 else np.array([-.32, .27])
        runoff = np.exp(-((us[:, None] - .5 - leads) * (n - 1) / .57)**2).max(axis=1)
        wear = np.array([rub, .63 * runoff])
    water_line = level + 0.4
    for k in range(len(ring)):
        (i0, s0), (i1, s1) = ring[k], ring[(k + 1) % len(ring)]
        p0, p1 = at(i0, s0), at(i1, s1)
        length = float(np.linalg.norm(p1 - p0))
        if length < 1e-3:
            continue
        u0, u1 = run / scale, (run + length) / scale
        if enhanced:
            def section(i, sign):
                return c+ax*x[i], side*half[i]*sign, deck_z[i]+wall, us[i]
            dockside.shell(metal, section(i0,s0), section(i1,s1), level, t_boot, t_hull, u0, u1, detail == "ultra", draft,
                           wear[:, [i0,i1,i1,i0]] if wear is not None else None)
            if (L > 30 or kind in vessels.SPECS) and kind != "skiff" and not (kind in ("yacht","flybridge") and us[i0] < .17):
                a, b = deck_z[i0]+wall, deck_z[i1]+wall
                art.beam(fittings if fittings is not None else metal, [*p0,a+.42], [*p1,b+.42], .04, rail)
                art.beam(fittings if fittings is not None else metal, [*p0,a], [*p0,a+.42], .045, rail)
        else:
            art.quad(metal, p0, p1, level - draft, water_line, t_boot, (u0, (level - draft) / scale, u1, water_line / scale))
            art.quad(metal, p0, p1, water_line, deck_z[i0] + wall, t_hull, (u0, water_line / scale, u1, (deck_z[i0] + wall) / scale), deck_z[i1] + wall)
        art.quad(metal, p1, p0, deck_z[i1], deck_z[i1] + wall, t_hull, (u1, deck_z[i1] / scale, u0, (deck_z[i1] + wall) / scale), deck_z[i0] + wall, bottom1=deck_z[i0])  # cara interior de la borda
        run += length
    for i in range(n - 1):  # cubierta, en franjas: sube hacia la proa
        a0, a1, b1, b0 = at(i, -1), at(i + 1, -1), at(i + 1, 1), at(i, 1)
        z0, z1 = float(deck_z[i]), float(deck_z[i + 1])
        verts = [[*a0, z0], [*a1, z1], [*b1, z1], [*b0, z0]]
        metal.add(verts, np.array([0.0, 0.0, 1.0], np.float32), [0, 1, 2, 0, 2, 3], [[v[0] / scale, v[1] / scale] for v in verts], t_deck)
    if fittings is not None:
        metal = fittings
    z = level + freeboard
    if enhanced and kind in vessels.SPECS:
        vessels.Deck(metal,c,ax,L,B,z,paint).ribs(us,half,deck_z,wall,kind)
    if kind in vessels.PROFILES:
        vessels.outfit(metal, kind, c, ax, L, B, z, paint, enhanced)
        return
    if kind == "cruise":
        dockside.passenger(metal, c, ax, L, B, z, paint, True)
        return
    if kind == "small":
        _house(metal, c + ax * L * 0.05, ax, L * 0.14, B * 0.36, z, 1, house, paint, bridge=False)
        art.box(metal, c + ax * L * 0.05, ax, 0.15, 0.15, z + 2.8, z + 2.8 + max(3.0, L * 0.2), art.tint((0.3, 0.3, 0.3), paint))
        return
    if kind == "naval":
        # superestructura al medio, escalonada; mástil, chimenea, cañón a proa y cubierta de vuelo a popa
        mid = c + ax * L * 0.02
        top = _house(metal, mid, ax, L * 0.13, B * 0.4, z, 2, house, paint)
        art.box(metal, mid - ax * L * 0.08, ax, L * 0.08, B * 0.3, z, z + 5.6 + 2.0, art.tint(house, paint))  # hangar
        art.box(metal, mid + ax * L * 0.02, ax, 0.5, 0.5, top, top + max(8.0, L * 0.08), art.tint(house, paint))
        art.box(metal, mid - ax * L * 0.03, ax, L * 0.025, B * 0.14, top - 2.8, top + 1.5, art.tint((0.25, 0.26, 0.27), paint))
        gun = c + ax * L * 0.3
        art.box(metal, gun, ax, 2.0, 1.8, deck_z[9] if n > 9 else z, (deck_z[9] if n > 9 else z) + 1.8, art.tint(house, paint))
        art.box(metal, gun + ax * 3.5, ax, 2.5, 0.15, (deck_z[9] if n > 9 else z) + 1.0, (deck_z[9] if n > 9 else z) + 1.3, art.tint((0.25, 0.25, 0.25), paint))
        art.box(metal, c - ax * L * 0.38, ax, L * 0.1, B * 0.42, z, z + 0.08, art.tint((0.36, 0.38, 0.39), paint))
        return
    # mercantes: casa a popa, chimenea detrás, botes salvavidas a los costados
    house_len = float(np.clip(L * 0.11, 6.0, 26.0))
    floors = int(np.clip(round(L / 40.0), 2, 7))
    hc = c + ax * (-L / 2 + L * 0.05 + house_len / 2)
    _house(metal, hc, ax, house_len / 2, B * 0.42, z, floors, house, paint)
    if enhanced:
        if kind in vessels.SPECS:
            vessels.Deck(metal,c,ax,L,B,z,paint).commercial(kind,floors*2.8+2.8)
        dockside.bridge_windows(metal, hc, ax, house_len/2, B*.42, z, floors, art.tint(house,paint))
    funnel = (0.12, 0.12, 0.13) if seed % 3 else (0.62, 0.12, 0.1)
    fz = z + floors * 2.8
    art.box(metal, hc - ax * house_len * 0.62, ax, house_len * 0.18, B * 0.12, z, fz + 4.0, art.tint(house, paint))
    art.box(metal, hc - ax * house_len * 0.62, ax, house_len * 0.18 + 0.05, B * 0.12 + 0.05, fz + 2.2, fz + 4.0, art.tint(funnel, paint))
    if L >= 60:
        for s in (-1, 1):
            art.box(metal, hc - ax * house_len * 0.1 + side * s * (B * 0.45), ax, 3.8, min(1.2, B * .048), z + 3.2, z + 5.0, art.tint(LIFEBOAT, paint))
    cargo_from, cargo_to = -L / 2 + L * 0.05 + house_len + 3.0, L / 2 - L * 0.12
    if kind=="tanker":
        vessels.outfit(metal, kind, c, ax, L, B, z, paint, enhanced)
        dockside.pipes(metal,c,ax,cargo_from,cargo_to,z,B,paint)
        return
    if kind == "container":
        across = max(1, int((B * 0.92) // (BOX_W + 0.08)))
        bays = max(1, int((cargo_to - cargo_from) // (BOX_L + 1.2)))
        for i in range(bays):
            along = cargo_from + (i + 0.5) * (BOX_L + 1.2)
            if enhanced or detail == "far":
                available = 2*np.interp((along+BOX_L/2)/L+.5,us,half) - .4
                across = int(available // (BOX_W+.08))
                if across < 1 or along+BOX_L/2 > L*.35:
                    continue
            seen = ship.containers[min(i, len(ship.containers) - 1)] if ship.containers else None
            tiers = 3 + int(_hash01(seed, i) * 4)
            if enhanced:
                for sign in (-1, 1):
                    y = sign * across * (BOX_W + .08) / 2
                    base = c + ax * (along - BOX_L / 2 - .3) + side * y
                    art.beam(metal, [*base, z], [*base, z + 2 * BOX_H], .24, t_deck)
                    art.beam(metal, [*base, z + 2 * BOX_H], [*(base - side * sign * BOX_W), z], .12, t_deck)
            if detail == "far":
                art.box(metal, c + ax * along, ax, BOX_L / 2, across * BOX_W / 2, z, z + tiers * BOX_H,
                        art.tint(_box_colour(seed * 131 + i * 17, seen), paint))
                continue
            for j in range(across):
                off = (j - (across - 1) / 2) * (BOX_W + 0.08)
                for t in range(tiers):
                    colour = _box_colour(seed * 131 + i * 17 + j * 5 + t, seen if t == tiers - 1 else None)
                    art.container(boxes, c + ax * along + side * off, ax, z + t * (BOX_H + 0.02), art.tint(colour, box_mean), doors_back=True)
        return
    if kind == "bulk":
        holds = int(np.clip(round((cargo_to - cargo_from) / (0.6 * B + 6.0)), 3, 9))
        cargo_to = min(cargo_to, .35 * L)  # la última escotilla no sobrepasa la amura
        pitch = (cargo_to - cargo_from) / holds
        hatch = (.52,.205,.116) if seed%2==0 else tuple(float(v) for v in ship.deck)
        geared = seed % 2 == 0 and L < 210
        for i in range(holds):
            centre = c + ax * (cargo_from + (i + 0.5) * pitch)
            art.box(metal, centre, ax, pitch / 2 - 2.0, B * 0.31, z, z + 1.8, art.tint(hatch, paint))  # tapa de escotilla
            art.box(metal, centre, ax, pitch / 2 - 1.6, B * 0.33, z, z + 1.0, art.tint(deck, paint))  # brazola
            if enhanced and pitch > 5:
                for sign in (-1,1):
                    base=centre+side*(sign*B*.318)
                    for offset in np.linspace(-pitch/2+2.25,pitch/2-2.25,8):
                        art.box(metal,base+ax*offset,ax,.115,.27,z+.98,z+1.84,art.tint((.59,.23,.12),paint))
                for offset in np.linspace(-pitch/2+2.25, pitch/2-2.25, 6):
                    art.box(metal, centre+ax*offset, ax, .075, B*.31, z+1.8, z+1.92, t_deck)
            if geared and 0 < i < holds and i <= 4:  # grúa de cubierta entre dos bodegas
                post = c + ax * (cargo_from + i * pitch)
                art.box(metal, post, ax, 1.0, 1.0, z, z + 9.0, art.tint(house, paint))
                art.box(metal, post, ax, 1.6, 1.4, z + 9.0, z + 11.5, art.tint(house, paint))
                if enhanced:
                    vessels.Deck(metal,c,ax,L,B,z,paint).boom((cargo_from+i*pitch)/L, min(19.,pitch*.86)/L)
                    for sign in (-1, 1):
                        crown = [*(post + side * sign * .75), z + 14]
                        art.beam(metal, [*(post + side * sign), z + 10], crown, .28, t_deck)
                        art.beam(metal, crown, [*(post + ax * 19), z + 10.7], .095, t_deck)
                art.box(metal, post + ax * 10.0, ax, 10.0, 0.4, z + 10.0, z + 10.8, art.tint((0.85, 0.7, 0.1), paint))
        return
    # carga general: dos o tres escotillas bajas y un palo de carga
    holds = 2 if L < 70 else 3
    pitch = (cargo_to - cargo_from) / holds
    for i in range(holds):
        art.box(metal, c + ax * (cargo_from + (i + 0.5) * pitch), ax, pitch / 2 - 2.0, B * 0.3, z, z + 1.2, art.tint(deck, paint))
    art.box(metal, c + ax * (cargo_to + 2.0), ax, 0.35, 0.35, z, z + max(6.0, L * 0.12), art.tint(house, paint))


def _box_colour(key: int, seen) -> tuple:
    """Color de un contenedor (sRGB 0..1): el que se ve desde arriba, o uno de la paleta parecido a él la mitad de las veces."""
    r = _hash01(key, 7)
    if seen is not None and r < 0.5:
        return tuple(float(v) for v in seen)
    if seen is not None and r < 0.75:
        target = np.asarray(seen) * 255.0
        order = sorted(PALETTE, key=lambda p: float(np.sum((np.asarray(p) - target) ** 2)))
        return tuple(v / 255.0 for v in order[int(_hash01(key, 3) * 3)])
    return tuple(v / 255.0 for v in PALETTE[int(_hash01(key, 5) * len(PALETTE)) % len(PALETTE)])


def container_mesh(boxes: MeshBuilder, stacks: list[tuple], ground, box_mean, detail=None) -> None:
    """Cada pila, caja por caja: la de arriba del color visto en la imagen, las de abajo de colores de flota."""
    for (x, y), axis, colour, tiers in stacks:
        z = float(ground(np.array([[x, y]]))[0])
        key = int(x * 10) * 100_003 + int(y * 10)
        split = detail in ("high", "ultra") and _hash01(key, 23) < .24
        height = 2.896 if detail in ("high", "ultra") and not split and _hash01(key, 41) < .26 else BOX_H
        for k in range(tiers):
            box_colour = _box_colour(key * 7 + k, colour) if k < tiers - 1 else tuple(colour)
            for sign in (-1,1) if split else (0,):
                center = np.asarray((x,y)) + np.asarray(axis)*(sign*3.05)
                art.container(boxes, center, axis, z+k*(height+.02), art.tint(box_colour,box_mean),
                              doors_back=sign < 0 if split else _hash01(key,k)<.5, length=6.058 if split else BOX_L, height=height)



def yards(features: list) -> list[Polygon]:
    """Patios de contenedores: terminales; si no hay, las áreas de puerto."""
    terminals = [f.geom for f in features if f.tags.get("man_made") == "container_terminal" and f.geom.geom_type in ("Polygon", "MultiPolygon")]
    if terminals:
        return [p for g in terminals for p in polygons_of(g)]
    ports = [f.geom for f in features if (f.tags.get("industrial") == "port" or f.tags.get("landuse") in ("harbour", "port"))
             and f.geom.geom_type in ("Polygon", "MultiPolygon")]  # fmt: skip
    return [p for g in ports for p in polygons_of(g)]


def _orientation(poly: Polygon) -> np.ndarray:
    corners = np.asarray(poly.minimum_rotated_rectangle.exterior.coords)[:4]
    sides = [corners[1] - corners[0], corners[2] - corners[1]]
    long_side = max(sides, key=np.linalg.norm)
    return long_side / max(np.linalg.norm(long_side), 1e-9)


def find_containers(img: np.ndarray, rect, yard_polys: list[Polygon], blocked, rule: dict, area=None) -> list[tuple]:
    """Pilas de contenedores: (centro, eje, color, pisos)."""
    out = []
    if not yard_polys:
        return out
    h, w = img.shape[:2]
    x0, y0, x1, y1 = rect
    sx, sy = w / (x1 - x0), h / (y1 - y0)
    rgb = img.astype(np.float32) / 255.0
    lum = rgb.mean(axis=-1)
    sat = _saturation(rgb)
    if blocked is not None:
        shapely.prepare(blocked)
    for poly in yard_polys:
        axis = _orientation(poly)
        side = np.array([-axis[1], axis[0]])
        c = np.asarray(poly.centroid.coords[0])
        reach = math.hypot(*(np.asarray(poly.bounds[2:]) - poly.bounds[:2])) / 2 + BOX_L
        us = np.arange(-reach, reach, BOX_L + SLOT_GAP * 4)
        vs = np.arange(-reach, reach, BOX_W + SLOT_GAP)
        uu, vv = np.meshgrid(us, vs)
        cx = c[0] + uu.ravel() * axis[0] + vv.ravel() * side[0]
        cy = c[1] + uu.ravel() * axis[1] + vv.ravel() * side[1]
        inside = shapely.contains_xy(poly.buffer(-3.0), cx, cy)
        if blocked is not None:
            inside &= ~shapely.contains_xy(blocked, cx, cy)
        if area is not None:
            # Evaluar las cuatro esquinas. Los píxeles recortados al borde de la imagen
            # se repetirían sobre toda la parte externa del terminal.
            for a in (-BOX_L/2, BOX_L/2):
                for b in (-BOX_W/2, BOX_W/2):
                    dx,dy = axis*a + side*b
                    inside &= shapely.contains_xy(area, cx+dx, cy+dy)
        # El pavimento de este patio (no el de toda la imagen, que lleva mar y cerros).
        yard_px = inside & shapely.contains_xy(poly, cx, cy)
        ys_px = np.clip(((y1 - cy[yard_px]) * sy).astype(int), 0, h - 1)
        xs_px = np.clip(((cx[yard_px] - x0) * sx).astype(int), 0, w - 1)
        pave = float(np.median(lum[ys_px, xs_px])) if yard_px.any() else float(np.median(lum))
        # Cinco muestras a lo largo de cada caja.
        ts = np.linspace(-BOX_L / 2 + 1, BOX_L / 2 - 1, 5)
        px = np.clip(((cx[:, None] + ts * axis[0] - x0) * sx).astype(int), 0, w - 1)
        py = np.clip(((y1 - (cy[:, None] + ts * axis[1])) * sy).astype(int), 0, h - 1)
        s, l = np.median(sat[py, px], axis=1), np.median(lum[py, px], axis=1)
        # De color (rojo, azul, verde, naranja...) o blanca y bastante más clara que el pavimento.
        colourful = (s > float(rule["container_saturation"])) & (l > 0.18)
        white = (s < 0.2) & (l > pave + 0.2) & (sat[py, px].max(axis=1) < 0.35)
        hit = (inside & (colourful | white)).reshape(uu.shape)
        # Las pilas vienen en bloques: una caja suelta (un camión, una mancha en la calle) no cuenta.
        # Ni una franja de una sola caja de ancho (una raya pintada, el riel de una grúa): al menos otra al costado.
        along = np.roll(hit, 1, axis=1).astype(int) + np.roll(hit, -1, axis=1)
        across = np.roll(hit, 1, axis=0).astype(int) + np.roll(hit, -1, axis=0)
        keep = (hit & (across >= 1) & (along + across >= 2)).ravel()
        for i in np.flatnonzero(keep):
            x, y = float(cx[i]), float(cy[i])
            colour = np.median(rgb[py[i], px[i]], axis=0)
            hue, light, satur = colorsys.rgb_to_hls(*colour)
            # La foto vista desde arriba sale deslavada por la bruma: se le devuelve el color de pintura.
            colour = np.array(colorsys.hls_to_rgb(hue, float(np.clip(light * 0.85, 0.2, 0.62)), float(min(0.85, satur * 1.9))))
            tiers = 1 + int(abs(hash((round(x, 1), round(y, 1)))) % 4)
            out.append(((x, y), (float(axis[0]), float(axis[1])), tuple(float(v) for v in colour), tiers))
            if len(out) >= int(rule["max_containers"]):
                return out
    return out


def berth_cranes(yard_polys: list[Polygon], water, spacing: float, max_cranes: int) -> list[tuple]:
    """Grúas pórtico a lo largo del borde de cada terminal que da al agua: (punto en el borde, hacia el agua)."""
    out = []
    if water is None or water.is_empty:
        return out
    shapely.prepare(water)
    for poly in yard_polys:
        edge = poly.exterior.intersection(water.buffer(12.0))
        for line in getattr(edge, "geoms", [edge]):
            if not isinstance(line, LineString) or line.length < spacing * 0.8:
                continue
            for d in np.arange(spacing / 2, line.length - spacing / 4, spacing):
                p = np.asarray(line.interpolate(d).coords[0])
                q = np.asarray(line.interpolate(min(line.length, d + 1.0)).coords[0]) - np.asarray(line.interpolate(max(0.0, d - 1.0)).coords[0])
                q /= max(np.linalg.norm(q), 1e-9)
                normal = np.array([-q[1], q[0]])
                if not shapely.contains_xy(water, *(p + normal * 20.0)):
                    normal = -normal
                if not shapely.contains_xy(water, *(p + normal * 20.0)):
                    continue
                out.append(((float(p[0]), float(p[1])), (float(normal[0]), float(normal[1]))))
                if len(out) >= max_cranes:
                    return out
    return out


def crane_colour(cranes: list[tuple]) -> tuple:
    """Un color por puerto (azul, rojo, blanco o naranja), fijo para el mismo lugar."""
    if not cranes:
        return CRANE_COLOURS[0]
    x, y = cranes[0][0]
    return CRANE_COLOURS[int(_hash01(int(x), int(y)) * len(CRANE_COLOURS)) % len(CRANE_COLOURS)]


def crane_mesh(metal: MeshBuilder, at, seaward, z: float, colour, paint, detail=None) -> None:
    """Grúa pórtico de muelle (STS): pórtico de 30 m de trocha y 40 m de alto, pluma doble de 50 m sobre el agua
    con su contrapluma, torre en A con tirantes, carro con cabina y sala de máquinas atrás."""
    sea = np.asarray(seaward, np.float64)
    along = np.array([-sea[1], sea[0]])
    p = np.asarray(at, np.float64) - sea * 3.0  # pata del lado del agua, un poco tierra adentro
    gauge, span, top = 30.0, 9.0, 40.0
    t = art.tint(colour, paint)
    white, dark, glass = art.tint((0.9, 0.9, 0.88), paint), art.tint((0.18, 0.18, 0.18), paint), art.tint(GLASS, paint)
    for a in (0.0, gauge):
        for b in (-span, span):
            foot = p - sea * a + along * b
            art.box(metal, foot, sea, 0.8, 0.8, z + 1.5, z + top, t)
            art.box(metal, foot, along, 3.2, 1.0, z, z + 1.5, dark)  # carro de ruedas sobre el riel
    for b in (-span, span):  # vigas del pórtico, abajo y arriba, y una diagonal
        for h in (12.0, top - 1.8):
            art.box(metal, p - sea * gauge / 2 + along * b, sea, gauge / 2 + 0.8, 0.7, z + h, z + h + 1.6, t)
        art.beam(metal, [*(p + along * b), z + 13.6], [*(p - sea * gauge + along * b), z + top - 1.8], 0.6, t)
    for a in (0.0, gauge):  # travesaños entre las patas
        art.box(metal, p - sea * a, along, span + 0.8, 0.7, z + top - 1.8, z + top, t)
    # pluma doble, desde la contrapluma (12 m tras el pórtico) hasta 50 m sobre el agua
    back, tip = p - sea * (gauge + 14.0), p + sea * 50.0
    boom_z = z + top + 1.0
    for b in (-3.2, 3.2):
        art.beam(metal, [*(back + along * b), boom_z + 1.2], [*(tip + along * b), boom_z + 1.2], 1.6, t)
    for k in range(int((50.0 + gauge + 14.0) // 8.0) + 1):
        art.box(metal, back + sea * k * 8.0, along, 3.4, 0.35, boom_z + 0.6, boom_z + 1.8, t)
    # torre en A y tirantes
    apex = p - sea * (gauge * 0.45)
    apex_z = z + top + 24.0
    for a in (0.0, gauge):
        for b in (-span * 0.6, span * 0.6):
            art.beam(metal, [*(p - sea * a + along * b), z + top], [*(apex + along * b * 0.3), apex_z], 0.9, t)
    for d in (18.0, 34.0, 49.0):
        for b in (-3.0, 3.0):
            art.beam(metal, [*(apex + along * b * 0.5), apex_z], [*(p + sea * d + along * b), boom_z + 2.0], 0.3, t)
    for b in (-3.0, 3.0):
        art.beam(metal, [*(apex + along * b * 0.5), apex_z], [*(back + along * b), boom_z + 2.0], 0.35, t)
    # carro y cabina colgando bajo la pluma, sala de máquinas atrás
    trolley = p + sea * 16.0
    art.box(metal, trolley, sea, 3.0, 3.6, boom_z - 1.0, boom_z + 0.4, white)
    art.box(metal, trolley - along * 2.0, sea, 1.6, 1.4, boom_z - 4.2, boom_z - 1.0, white)
    art.box(metal, trolley - along * 2.0, sea, 1.66, 1.46, boom_z - 3.3, boom_z - 1.9, glass)
    art.box(metal, back + sea * 6.0, sea, 6.0, 4.0, boom_z + 2.0, boom_z + 6.0, white)
    if detail in ("high","ultra"):
        dockside.crane(metal,p,sea,along,gauge,span,z,boom_z,trolley,dark,white,art.tint((1.,.65,.08),paint),detail=="ultra")



def water_for_ships(levels_geom, piers=None):
    """El agua donde puede haber barcos: el agua quieta ancha (mar, dársenas, lagos grandes), sin muelles encima."""
    geom = levels_geom
    if piers:
        geom = geom.difference(unary_union(piers))
    return geom
