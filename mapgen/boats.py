"""Botes amarrados, solo donde OSM dice que se amarran.

Fuentes (``osm.fetch_moorings``): una marina (``leisure=marina``), un borde de amarre (una línea con ``mooring=*``,
casi siempre el canto de un muelle o de un pantalán) y un amarre suelto (un punto con ``mooring=*`` o una boya de
``seamark:type=mooring``). Donde OSM no dice nada no se inventa ningún bote.

- En un borde de amarre los botes van de costado, uno tras otro, del lado del agua.
- En una marina van de punta contra cada pantalán (``man_made=pier``) que cae dentro, a ambos lados, como en
  cualquier puerto deportivo; si la marina no tiene pantalanes mapeados, de costado a lo largo de su orilla.
- Un amarre suelto lleva un bote, alineado con la orilla más cercana.

Cada bote cabe entero en el agua, no se monta sobre un muelle ni sobre otro bote, y flota en el nivel del agua.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from .gltf import MeshBuilder
from . import vessels

# forma -> (eslora, manga, francobordo, calado)
SHAPES = {
    **{k: (l, b, vessels.dimensions(k,l)[0]*1.35 + vessels.dimensions(k,l)[1], d) for k, (l, b, d) in vessels.SPECS.items()},
    "motor": (7.5, 2.6, 0.9, 0.4),
    "sail": (10.0, 3.2, 0.9, 0.5),
    "barge": (18.0, 2.1, 0.7, 0.5),  # barcaza o casa flotante angosta, la de los canales
}
HULLS = [(0.93, 0.93, 0.91), (0.16, 0.22, 0.34), (0.55, 0.12, 0.10), (0.20, 0.33, 0.24)]
DECK = (0.62, 0.52, 0.40)
CABIN = (0.90, 0.90, 0.88)
GLASS = (0.10, 0.12, 0.14)
METAL = (0.70, 0.71, 0.72)
KINDS = [(shape, tone) for shape in SHAPES for tone in range(len(HULLS))]

GAP = 1.2  # entre dos botes de costado
FINGER = 4.2  # entre dos botes de punta contra un pantalán (manga y defensas)
NARROW = 14.0  # un agua más angosta que esto es un canal: barcazas
OCCUPANCY = 0.8
SNAP = 12.0  # un amarre suelto se alinea con la orilla si está a menos de esto


def _hash(a: int, salt: int) -> float:
    h = (a * 2_654_435_761 + salt * 97_531) & 0xFFFFFFFF
    h ^= h >> 15
    h = (h * 2_246_822_519) & 0xFFFFFFFF
    h ^= h >> 13
    return (h & 0xFFFF) / 65536.0


def _key(x: float, y: float) -> int:
    return int(x * 7.0) * 100_003 + int(y * 7.0)


# ------------------------------------------------------------------ modelo


def _quad(mesh: MeshBuilder, a, b, c, d, colour) -> None:
    """Cuadrilátero a-b-c-d visto de frente en sentido antihorario."""
    quad = np.array([a, b, c, d], dtype=np.float64)
    normal = np.cross(quad[1] - quad[0], quad[2] - quad[0])
    if float(np.linalg.norm(normal)) < 1e-9:
        normal = np.cross(quad[2] - quad[0], quad[3] - quad[0])
    length = float(np.linalg.norm(normal))
    if length < 1e-9:
        return
    mesh.add(quad, np.tile(normal / length, (4, 1)), [0, 1, 2, 0, 2, 3], None, colour)


def _loft(mesh: MeshBuilder, stations, colour) -> None:
    """Casco: anillos (x, [(y, z), ...]) de popa a proa, cada uno de la borda de babor (+y), por la quilla, a la de
    estribor; se unen con cuadriláteros que miran hacia afuera. La popa se cierra con un espejo."""
    for (x0, ring0), (x1, ring1) in zip(stations[:-1], stations[1:]):
        for (ya, za), (yb, zb), (yc, zc), (yd, zd) in zip(ring0[:-1], ring0[1:], ring1[1:], ring1[:-1]):
            _quad(mesh, (x0, ya, za), (x1, yd, zd), (x1, yc, zc), (x0, yb, zb), colour)
    x, ring = stations[0]
    pts = [(x, y, z) for y, z in ring]
    for k in range(1, len(pts) // 2):
        a, b = pts[k - 1], pts[k]
        c, d = pts[-k - 1], pts[-k]
        _quad(mesh, a, d, c, b, colour)


def _deck(mesh: MeshBuilder, stations, colour) -> None:
    """Cubierta plana a la altura de la borda de cada anillo."""
    for (x0, ring0), (x1, ring1) in zip(stations[:-1], stations[1:]):
        (y0, z0), (y1, z1) = ring0[0], ring1[0]
        _quad(mesh, (x0, -y0, z0), (x1, -y1, z1), (x1, y1, z1), (x0, y0, z0), colour)


def _box(mesh: MeshBuilder, lo, hi, colour) -> None:
    from .props import box_mesh

    box_mesh(mesh, lo, hi, colour)


def boat(shape: str, tone: int, enhanced: bool = False) -> dict:
    """Bote liviano mirando hacia +x, con el centro en el origen y la línea de flotación en z = 0."""
    length, beam, freeboard, draft = SHAPES[shape]
    hull, fittings = MeshBuilder(), MeshBuilder()
    if shape in vessels.SPECS:
        from . import harbour
        ship = harbour.Ship((0., 0.), (1., 0.), length, beam, DECK, [], shape)
        white = np.full(3, 255.)
        harbour.ship_mesh(hull, fittings, ship, 0., tone, white, white, "ultra" if enhanced else "far", fittings=fittings)
        return {"hull": hull, "props": fittings}
    colour = HULLS[tone % len(HULLS)]
    half = length / 2
    xs = np.linspace(-half, half, 25 if enhanced else 9)
    stations = []
    for x in xs:
        t = (x + half) / length  # 0 popa, 1 proa
        bow = 1.0 - max(0.0, (t - 0.6) / 0.4) ** 1.6 if shape != "barge" else 1.0 - max(0.0, (t - 0.9) / 0.1) ** 2
        width = beam / 2 * max(bow, 0.03) * (0.92 if t < 0.05 else 1.0)
        top = freeboard + (0.25 * max(0.0, t - 0.5) ** 2 if shape != "barge" else 0.0)
        keel = -draft * (0.9 if shape == "barge" else max(0.25, math.sin(math.pi * min(1.0, t * 1.1))))
        stations.append((float(x), [(width, top), (width * 0.85, top * 0.25), (width * 0.4, keel), (-width * 0.4, keel), (-width * 0.85, top * 0.25), (-width, top)]))
    # babor: el primer punto de cada anillo; el lado de estribor sale del mismo anillo
    _loft(hull, stations, colour)
    _deck(fittings, stations, DECK)
    if shape == "barge":
        _box(fittings, (-half + 1.2, -beam / 2 + 0.12, freeboard), (half - 2.5, beam / 2 - 0.12, freeboard + 1.5), colour)
        _box(fittings, (-half + 1.0, -beam / 2 + 0.05, freeboard + 1.5), (half - 2.3, beam / 2 - 0.05, freeboard + 1.58), CABIN)
        for x in np.arange(-half + 2.0, half - 3.0, 1.6):
            for side in (-1, 1):
                y = side * (beam / 2 - 0.11)
                _box(fittings, (x, y - 0.02, freeboard + 0.55), (x + 0.7, y + 0.02, freeboard + 1.1), GLASS)
    elif shape == "motor":
        _box(fittings, (-half * 0.35, -beam * 0.32, freeboard), (half * 0.35, beam * 0.32, freeboard + 1.1), CABIN)
        _box(fittings, (half * 0.2, -beam * 0.3, freeboard + 0.5), (half * 0.36, beam * 0.3, freeboard + 1.0), GLASS)
        _box(fittings, (-half * 0.4, -beam * 0.34, freeboard + 1.1), (half * 0.4, beam * 0.34, freeboard + 1.16), CABIN)
    else:
        _box(fittings, (-half * 0.3, -beam * 0.28, freeboard), (half * 0.25, beam * 0.28, freeboard + 0.6), CABIN)
        _box(fittings, (half * 0.12, -beam * 0.27, freeboard + 0.25), (half * 0.26, beam * 0.27, freeboard + 0.5), GLASS)
        mast = length * 1.25
        _box(fittings, (half * 0.3, -0.07, freeboard), (half * 0.3 + 0.14, 0.07, freeboard + mast), METAL)
        _box(fittings, (-half * 0.55, -0.05, freeboard + 1.3), (half * 0.3, 0.05, freeboard + 1.42), METAL)  # botavara
        _box(fittings, (-half * 0.55, -0.2, freeboard + 1.42), (half * 0.3, 0.2, freeboard + 1.75), (0.15, 0.25, 0.45))  # vela recogida
    if enhanced:
        from .harbour_art import beam as rod
        for side in (-1, 1):
            last = None
            for x, ring in stations[::2]:
                y, z = ring[0]
                point = [x, side*y*.97, z]
                rail = [x, point[1], z+.48]
                rod(fittings, point, rail, .032, METAL)
                if last is not None:
                    rod(fittings, last, rail, .035, METAL)
                last = rail
            if shape != "barge":
                y = side*beam*(.32 if shape == "motor" else .28)
                for a in (-.24, -.02):
                    _box(fittings, (a*half,y-.012,freeboard+.18),
                         ((a+.175)*half,y+.012,freeboard+(.92 if shape == "motor" else .48)), GLASS)
                if shape == "sail":
                    rod(fittings, (0,side*beam*.44,freeboard), (half*.3,0,freeboard+mast-.2), .018, METAL)
        if shape == "motor":
            gear = vessels.Deck(fittings,(0,0),np.array([1.,0.]),length,beam,freeboard,np.full(3,255.))
            gear.drum((-.434,0,.39),.236,.36,gear.black)
            for sign in (-1,1):
                gear.tire((-.292,.405*sign,.21),.19,gear.red)
                gear.line((-.325,.24*sign,.34),(-.193,.24*sign,.34),.275,gear.white)
                gear.line((.149,.304*sign,.48),(.193,.262*sign,1.14),.084,gear.iron)
            _box(fittings, (-half,-.24,freeboard*.25), (-half+.46,.24,freeboard+.31), GLASS)
        elif shape == "sail":
            vessels.Deck(fittings,(0,0),np.array([1.,0.]),length,beam,freeboard,np.full(3,255.)).rig(mast)
            rod(fittings, (half*.3,0,freeboard+mast-.12), (half*.98,0,stations[-1][1][0][1]), .02, METAL)
    return {"hull": hull, "props": fittings}


# ------------------------------------------------------------------ dónde van


def footprint(x: float, y: float, yaw: float, shape: str) -> Polygon:
    length, beam, _, _ = SHAPES[shape]
    box = Polygon([(-length / 2, -beam / 2), (length / 2, -beam / 2), (length / 2, beam / 2), (-length / 2, beam / 2)])
    return affinity.translate(affinity.rotate(box, yaw, origin=(0, 0), use_radians=True), x, y)


def _width_at(water, p: Point, nx: float, ny: float, reach: float = 60.0) -> float:
    """Ancho del agua desde ``p`` (en la orilla o cerca) hacia la dirección (nx, ny): hasta la orilla de enfrente."""
    for side in (1.0, -1.0):
        ray = LineString([(p.x + nx * side * 0.3, p.y + ny * side * 0.3), (p.x + nx * side * reach, p.y + ny * side * reach)])
        wet = ray.intersection(water)
        parts = [g for g in getattr(wet, "geoms", [wet]) if g.geom_type == "LineString" and g.length > 0]
        if parts:
            first = min(parts, key=lambda g: g.distance(p))
            if first.distance(p) < 1.0:
                return first.length
    return 0.0


class _Placer:
    def __init__(self, water, solid):
        self.water = water
        self.inside = water.buffer(-0.3)
        shapely.prepare(self.inside)
        self.solid = solid
        if solid is not None:
            shapely.prepare(self.solid)
        self.taken: list[Polygon] = []
        self.out: list[tuple[float, float, float, str]] = []

    def fits(self, poly: Polygon) -> bool:
        if not self.inside.contains(poly):
            return False
        if self.solid is not None and self.solid.intersects(poly):
            return False
        return not any(other.intersects(poly) for other in self.taken)

    def put(self, x: float, y: float, yaw: float, shape: str) -> bool:
        poly = footprint(x, y, yaw, shape)
        if not self.fits(poly.buffer(0.3)):
            return False
        self.taken.append(poly.buffer(.25))
        self.out.append((x, y, yaw, shape))
        return True


def _shape_for(width: float, key: int, salt: int, marina: bool) -> str:
    if width > 23 and _hash(key, salt + 73) < (.35 if marina else .17):
        return "yacht"
    if not marina and width < NARROW:
        return "barge"
    return "sail" if _hash(key, salt) < (0.55 if marina else 0.3) else "motor"


def _berth_shape(tags, width, available, key, salt):
    kind = vessels.berth(tags)
    # Un servicio general permite distintas esloras. Respetar el tipo de un puesto individual.
    if "seamark:berth:category" in tags:
        return kind
    family = {"fishing": ("skiff", "seiner", "fishing"), "tug": ("harbour_tug","tug"),
              "yacht": ("yacht","flybridge")}.get(kind)
    if family:
        options = [k for k in family if SHAPES[k][0] <= available and SHAPES[k][1]*2 <= width
                   and vessels.allowed(tags,SHAPES[k])]
        if options:
            return options[int(_hash(key, salt+18)*len(options))]
    return kind


def _alongside(placer: _Placer, line: LineString, marina: bool, salt: int, tags: dict) -> None:
    """Botes de costado a lo largo de ``line``, del lado del agua."""
    along = 1.0
    total = line.length
    while along < total - 1.0:
        p = line.interpolate(along)
        q = line.interpolate(min(total, along + 0.5))
        r = line.interpolate(max(0.0, along - 0.5))
        dx, dy = q.x - r.x, q.y - r.y
        norm = math.hypot(dx, dy)
        if norm < 1e-6:
            along += 2.0
            continue
        dx, dy = dx / norm, dy / norm
        width = _width_at(placer.water, p, -dy, dx, 250.)
        shape = _berth_shape(tags,width,total-along,_key(p.x,p.y),salt) or _shape_for(width, _key(p.x, p.y), salt, marina)
        if not vessels.allowed(tags, SHAPES[shape]) or (shape in vessels.SPECS and width < 2 * SHAPES[shape][1]):
            along += 3.
            continue
        length, beam, _, _ = SHAPES[shape]
        centre = along + length / 2
        if centre + length / 2 > total + 0.5:
            break
        c = line.interpolate(centre)
        a, b = line.interpolate(along), line.interpolate(centre + length / 2)
        if a.distance(b) < .98 * length or c.distance(LineString([a, b])) > .5:
            along += 3.
            continue
        yaw = math.atan2(b.y - a.y, b.x - a.x)
        dx, dy = math.cos(yaw), math.sin(yaw)
        placed = False
        if _hash(_key(c.x, c.y), salt + 1) < OCCUPANCY:
            for side in (1.0, -1.0):
                off = beam / 2 + 0.8  # defensas: entre el casco y el canto
                x, y = c.x - dy * off * side, c.y + dx * off * side
                if placer.put(x, y, yaw + (math.pi if _hash(_key(x, y), salt + 2) < 0.5 else 0.0), shape):
                    placed = True
                    break
        along += (length + GAP) if placed else 3.0


def _fingers(placer: _Placer, pier, marina: bool, salt: int, tags: dict) -> None:
    """Botes de punta contra cada canto de un pantalán, a ambos lados."""
    rings = [pier.exterior] if pier.geom_type == "Polygon" else [pier]
    for ring in rings:
        coords = np.asarray(ring.coords)
        for a, b in zip(coords[:-1], coords[1:]):
            seg = b - a
            length = float(np.linalg.norm(seg))
            if length < FINGER:
                continue
            u = seg / length
            normals = [np.array([-u[1], u[0]]), np.array([u[1], -u[0]])]
            for t in np.arange(FINGER / 2, length - FINGER / 2 + 1e-6, FINGER):
                base = a + u * t
                if _hash(_key(*base), salt + 3) >= OCCUPANCY:
                    continue
                for n in normals:
                    shape = "sail" if _hash(_key(*base), salt + 4) < 0.55 else "motor"
                    if _hash(_key(*base), salt + 9) < .22:
                        shape = "yacht"
                    service = _berth_shape(tags, math.inf, math.inf, _key(*base), salt)
                    if service:
                        shape = service
                    if not vessels.allowed(tags, SHAPES[shape]):
                        continue
                    boat_len = SHAPES[shape][0]
                    centre = base + n * (boat_len / 2 + 0.6)
                    yaw = math.atan2(-n[1], -n[0])  # proa contra el pantalán
                    if _hash(_key(*centre), salt + 5) < 0.5:
                        yaw += math.pi  # o de popa, que también se usa
                    placer.put(float(centre[0]), float(centre[1]), yaw, shape)


def plan(moorings: list[tuple], water, piers: list, area, max_boats: int = 400) -> list[tuple[float, float, float, str]]:
    """Botes (x, y, giro, forma) según las fuentes de OSM de ``moorings``. ``piers``: geometrías de muelles y
    pantalanes; ``water``: el agua del mapa."""
    if not moorings or water is None or water.is_empty:
        return []
    water = water.intersection(area)
    if water.is_empty:
        return []
    pier_geoms = [p.buffer(1.0) if p.geom_type == "LineString" else p for p in piers]
    solid = unary_union(pier_geoms) if pier_geoms else None
    placer = _Placer(water, solid)
    # los bordes de amarre primero: son lo más preciso que dice OSM
    for kind, geom, tags in sorted(moorings, key=lambda m: vessels.berth(m[2]) is None):
        if kind == "line":
            for part in getattr(geom, "geoms", [geom]):
                if part.distance(water) < 6.0:
                    _alongside(placer, part, False, 11, tags)
    for kind, geom, tags in moorings:
        if kind != "marina" or not geom.intersects(water):
            continue
        inside = [p for p in piers if p.intersects(geom)]
        for pier in inside:
            _fingers(placer, pier, True, 17, tags)
        if not inside:
            shore = geom.intersection(water).buffer(0.0)
            for poly in getattr(shore, "geoms", [shore]):
                if poly.geom_type == "Polygon":
                    edge = poly.exterior.intersection(water.boundary.buffer(0.5))
                    for line in getattr(edge, "geoms", [edge]):
                        if line.geom_type == "LineString" and line.length > 6.0:
                            _alongside(placer, line, True, 23, tags)
    boundary = water.boundary
    for kind, geom, tags in moorings:
        if kind != "point" or not water.contains(geom):
            continue
        yaw = _hash(_key(geom.x, geom.y), 31) * 2 * math.pi
        width = 2.0 * float(boundary.distance(geom))
        if boundary.distance(geom) < max(SNAP, SHAPES.get(vessels.berth(tags), (0, 0))[1] * 2):
            near = boundary.interpolate(boundary.project(geom))
            a = boundary.interpolate(max(0.0, boundary.project(near) - 1.0))
            b = boundary.interpolate(boundary.project(near) + 1.0)
            yaw = math.atan2(b.y - a.y, b.x - a.x)
            width = _width_at(water, near, -math.sin(yaw), math.cos(yaw))
        shape = _berth_shape(tags,width,math.inf,_key(geom.x,geom.y),29) or _shape_for(width, _key(geom.x, geom.y), 29, False)
        if vessels.allowed(tags, SHAPES[shape]) and (shape not in vessels.SPECS or width >= 2 * SHAPES[shape][1]):
            placer.put(geom.x, geom.y, yaw, shape)
    return placer.out[:max_boats]
