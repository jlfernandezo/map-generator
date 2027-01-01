"""Patios ISO en terminales explícitos. Las pilas estimadas no son un inventario."""
from dataclasses import dataclass
import math
import random

import numpy as np
import shapely
from shapely.ops import unary_union

from . import dockside, harbour, harbour_art as art, yard_photo
from .gltf import MeshBuilder, Node

# Huella de una bahía de 40 pies o dos de 20, con holgura para los cierres.
LENGTH, SHORT, WIDTH = 12.192, 6.058, 2.438
BAY, ROW = 12.8, 2.8
BAYS, ROWS = 6, 6
CROSS_AISLE, CRANE_LANE = 14., 12.
PERIMETER = 5.


@dataclass
class Stack:
    center: tuple
    axis: tuple
    colour: tuple
    tiers: int
    short: bool
    high: bool
    base: float
    seed: int
    compact: bool = False

    def equipment(self):
        return self.center, self.axis, self.colour, self.tiers


def _grid(poly, usable, density):
    """Ejes y fase relativos al terminal completo, incluso al recortar la escena."""
    u = harbour._orientation(poly)
    if u[np.argmax(abs(u))] < 0:
        u = -u
    v = np.array([-u[1], u[0]])
    origin = np.array(poly.centroid.coords[0])
    # Limitar la iteración a la ventana visible de un terminal grande.
    corners = np.array(shapely.box(*usable.bounds).exterior.coords) - origin
    dx, dy = BAYS * BAY + CROSS_AISLE, ROWS * ROW + CRANE_LANE

    def blocks(d, pitch):
        return range(math.floor(d.min() / pitch), math.floor(d.max() / pitch) + 1)

    # Al alcanzar el presupuesto no dejar siempre vacío el mismo extremo del puerto.
    blocks_xy = [(i, j) for i in blocks(corners @ u, dx) for j in blocks(corners @ v, dy)]
    random.Random(0).shuffle(blocks_xy)
    for i, j in blocks_xy:
        seed = ((i & 0xffffffff) << 32) | (j & 0xffffffff)
        rng = random.Random(seed)
        if rng.random() >= density:
            continue
        base = origin + u * (i * dx + BAY / 2) + v * (j * dy + ROW / 2)
        height = rng.choice((2, 2, 3, 3, 4))
        for b in range(BAYS):
            for r in range(ROWS):
                c = base + u * (b * BAY) + v * (r * ROW)
                if rng.random() < .12:
                    continue
                tiers = max(1, min(4, height + rng.choice((-1, -1, 0, 0, 1))))
                colour = tuple(x / 255 for x in rng.choice(art.PALETTE))
                yield tuple(c), tuple(u), colour, tiers, (seed << 8) + b * ROWS + r


def plan(terminals, area, blocked, ground, rule, image=None, rect=None, rails=()):
    """Reservar maniobras sobre la huella completa, no sólo sobre el centro."""
    clipped = unary_union(terminals).intersection(area)
    usable = unary_union(terminals).buffer(-PERIMETER, quad_segs=2).intersection(area).difference(blocked)
    estimated = image is None
    measured = not estimated and max((rect[2]-rect[0])/image.shape[1], (rect[3]-rect[1])/image.shape[0]) <= .8
    directions = []
    rail = unary_union(rails)
    if not rail.is_empty:
        shapely.prepare(rail)
    near = set()
    limit = int(rule["max_containers"])
    budget = int(rule.get("yard_triangles", 48000))
    density = float(np.clip(rule.get("yard_density", .73), 0, 1))
    stacks = []
    truncated = False
    counts = [0, 0]
    shapely.prepare(usable)

    def candidates():
        if estimated:
            for poly in terminals:
                part = usable.intersection(poly)
                if not part.is_empty:
                    for slot in _grid(poly, part, density):
                        if shapely.contains_xy(part, *slot[0]):
                            yield slot
        elif measured:
            obs = yard_photo.observations(image, rect, terminals, area, directions)
            # Conservar grupos completos y dar prioridad a los visibles desde la vía.
            blocks = {}
            for c, u, colour in obs:
                block = tuple(math.floor(value / 55) for value in c)
                seed = hash((round(c[0], 1), round(c[1], 1)))
                if not rail.is_empty and rail.distance(shapely.Point(c)) < 48:
                    near.add(seed)
                blocks.setdefault(block, []).append((c, u, colour, seed))
            keys = sorted(blocks)
            random.Random(0).shuffle(keys)
            for close in (True, False):
                for block in keys:
                    for c, u, colour, seed in blocks[block]:
                        if (seed in near) == close:
                            yield c, u, colour, random.Random(seed ^ 0x72AD).choice((1, 2, 2, 3, 3, 4)), seed
        else:
            # Una imagen disponible sin detecciones no autoriza una estimación.
            for c, u, colour, tiers in harbour.find_containers(image, rect, terminals, blocked, rule, area):
                yield c, u, colour, tiers, hash((round(c[0], 1), round(c[1], 1)))

    if not usable.is_empty and limit > 0 and budget >= 10:
        for center, axis, colour, tiers, seed in candidates():
            if len(stacks) >= limit or budget < 10:
                truncated = True
                break
            if not shapely.contains_xy(usable, *center):
                continue
            slot = dockside.footprint(center, axis, BAY, ROW)
            if not usable.covers(slot):
                continue
            # El área útil puede tener componentes desconectados. Exigir un terminal único.
            if not any(t.covers(slot) for t in terminals):
                continue
            corners = np.asarray(slot.exterior.coords)[:4]
            samples = ground(np.vstack([corners, center]))
            if not np.isfinite(samples).all() or np.ptp(samples) > .42:
                continue
            rng = random.Random(seed)
            short = rng.random() < .32
            high = not short and rng.random() < .35
            compact = measured and seed not in near
            cost = 10 * (1 if compact else tiers) * (2 if short else 1)
            if cost > budget:
                truncated = True
                continue
            budget -= cost
            counts[int(short)] += tiers * (2 if short else 1)
            stacks.append(Stack(center, axis, colour, tiers, short, high, float(samples.min()), seed, compact))
    footprint = (sum(s.short for s in stacks) * 2 * SHORT + sum(not s.short for s in stacks) * LENGTH) * WIDTH
    return stacks, dict(source="estimated" if estimated else "image_candidates", inventory=False,
                        rows=directions, tiers_source="estimated", compact_stacks=sum(s.compact for s in stacks),
                        terminal_m2=round(clipped.area, 2), usable_m2=round(usable.area, 2),
                        occupied_m2=round(footprint, 2), occupancy=round(footprint / max(usable.area, 1), 4),
                        stacks=len(stacks), capped=truncated, iso40=counts[0], iso20=counts[1],
                        high_cube=sum(s.tiers for s in stacks if s.high),
                        estimated_block_density=density if estimated else None,
                        cross_aisle_m=CROSS_AISLE if estimated else None,
                        crane_lane_m=CRANE_LANE if estimated else None)


def draw(mesh, stacks, mean):
    """Una superficie con color por vértice y atlas PBR para todo el patio."""
    packed = any(s.compact for s in stacks)
    for stack in stacks:
        rng = random.Random(stack.seed + 42)
        height = 2.896 if stack.high else 2.591
        axis = np.asarray(stack.axis)
        target = yard_photo.StackFaces(mesh, stack.tiers if stack.compact else 1) if packed else mesh
        for k in range(1 if stack.compact else stack.tiers):
            for sign in (-1, 1) if stack.short else (0,):
                center = np.asarray(stack.center) + axis * (sign * (LENGTH - SHORT) / 2)
                colour = stack.colour if (stack.compact or k == stack.tiers - 1) and sign != 1 else tuple(c / 255 for c in rng.choice(art.PALETTE))
                art.container(target, center, axis, stack.base + k * height, art.tint(colour, mean),
                              doors_back=sign < 0 if sign else bool(stack.seed % 2),
                              length=SHORT if sign else LENGTH, height=height * (stack.tiers if stack.compact else 1), width=WIDTH,
                              side_region=art.WORN if rng.random() < .35 else art.SIDE)


def door_details(stacks, rails, material):
    """Cierres en relieve sólo frente al ferrocarril, con un prototipo y LOD de proximidad."""
    if not rails or not stacks:
        return None
    track = unary_union(rails)
    copies = []
    for stack in stacks:
        c, u = np.asarray(stack.center), np.asarray(stack.axis)
        for sign in (-1, 1) if stack.short else (-1 if stack.seed % 2 else 1,):
            p = c + sign * u * (LENGTH / 2)
            distance = track.distance(shapely.Point(p))
            if distance <= 35:
                copies.append((distance, [*p, stack.base, math.atan2(sign*u[1], sign*u[0]), 1., 2.896 / 2.591 if stack.high else 1.]))
    if not copies:
        return None
    mesh = MeshBuilder()
    for y in (-.735, -.245, .245, .735):
        art.box(mesh, (.026, y), (1, 0), .024, .027, .18, 2.41, (.52, .51, .46))
        art.box(mesh, (.055, y - math.copysign(.12, y)), (1, 0), .018, .14, 1., 1.055, (.16, .16, .15))
    # Bisagras y alojamientos de esquina en el mismo lote instanciado.
    for y in (-1.11, 1.11):
        for z in (.29, 1.24, 2.19):
            art.quad(mesh, (.032, y-.081), (.032, y+.081), z, z+.095, (.54, .55, .51))
        for z in (.045, 2.47):
            art.quad(mesh, (.016, y-.052), (.016, y+.052), z, z+.074, (.03, .03, .025))
    rows = np.array([row for _, row in sorted(copies)[:48]])
    return Node("YardLocks", [(mesh, material)], rows, extras={"mapgen_range": 100., "mapgen_shadow": False})


def lane_marks(mesh, stacks, area, blocked, terminals, ground, paint):
    """Bordes de carril a los lados de cada bloque estimado, recortados antes de dibujar."""
    groups = {}
    for stack in stacks:
        groups.setdefault(stack.seed >> 8, []).append(stack)
    clear = unary_union(terminals).intersection(area).difference(blocked)
    shapely.prepare(clear)
    yellow = art.tint((.95, .72, .21), paint)
    count = 0
    for group in groups.values():
        if len(group) < ROWS:
            continue
        s = group[0]
        u, v = np.asarray(s.axis), np.array([-s.axis[1], s.axis[0]])
        bays = [(a.seed % 256) // ROWS for a in group]
        row = (s.seed % 256) % ROWS
        origin = np.asarray(s.center) - u * bays[0] * BAY - v * row * ROW
        for side in (-1., 1.):
            start = origin + v * ((ROWS - 1) * ROW / 2 + side * 9.2)
            for bay in range(min(bays), max(bays) + 1):
                c = start + u * bay * BAY
                if not clear.covers(dockside.footprint(c, u, BAY, .18)):
                    continue
                t = np.linspace(-BAY / 2, BAY / 2, 5)
                xy = c + np.repeat(t, 2)[:, None] * u + np.tile([-.08, .08], 5)[:, None] * v
                z = ground(xy)
                if np.ptp(z) > .42:
                    continue
                idx = (np.array([0, 2, 1, 1, 2, 3]) + np.arange(4)[:, None] * 2).ravel()
                mesh.add(np.column_stack([xy, z + .065]), (0, 0, 1), idx, xy / 3., yellow)
                count += 1
    return round(count * BAY, 2)
