"""Ferrocarril: cama de balasto, durmientes, dos rieles por vía a su trocha, tranvías a ras y andenes.

Cada vía de OSM (``railway=rail``, ``light_rail``, ``subway``, ``narrow_gauge`` o ``tram``) se recorre por su eje:

* el tren va sobre balasto, con durmientes y rieles que sobresalen; al cruzar una calle (paso a nivel)
  el balasto baja y los rieles quedan a ras del pavimento;
* el tranvía va a ras: sobre la calzada solo se ven los rieles; fuera de ella corre sobre una losa, sobre pasto
  (``surface=grass``) o sobre balasto como el tren (``railway:track_ballast=yes`` o ``embedded=no``);
* una vía con ``bridge=*`` que pasa sobre una calle, otra vía o agua sube como los puentes de calle
  (5,5 m por nivel, 2 m sobre agua) y lleva tablero, barandas y pilares. Como un tren no sube rampas de 7 %,
  la altura se reparte hacia las vías vecinas con la pendiente de ``rails.max_grade``: eso es el terraplén;
* los andenes (``railway=platform``, ``public_transport=platform``) se levantan sobre el riel más cercano.
"""

from __future__ import annotations

import heapq
import io
import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from PIL import Image
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from . import bridges, layers, trackside
from .gltf import MeshBuilder
from .osm import Feature, parse_length
from .terrain import HeightField

TRACK_KINDS = {"rail", "tram", "light_rail", "subway", "narrow_gauge"}
BASE = 0.05  # la vía se apoya a la altura de la calzada
FLUSH = 0.05  # el riel a ras asoma esto sobre la calzada: queda sobre la pintura sin tocarla
RAIL_HEAD = 0.07  # ancho de la cabeza del riel
RAIL_HEIGHT = 0.13  # cuánto sobresale el riel de los durmientes
SLEEPER_TOP = 0.03  # los durmientes asoman del balasto
STEP = 6.0  # metros entre cortes de la vía
DECK_HALF = 2.3  # medio ancho del tablero de un puente ferroviario, por vía
STEEL_TOP = [0.80, 0.80, 0.82]
STEEL_SIDE = [0.40, 0.27, 0.20]
BALLAST = [0.40, 0.38, 0.36]


@dataclass
class Track:
    """Una vía (un par de rieles), con su perfil una vez construida."""

    line: LineString
    kind: str  # rail | tram | light_rail | subway | narrow_gauge
    gauge: float  # trocha en metros
    bridge: bool
    layer: int
    elevated: bool = False  # ``layer`` sobre cero sin ser puente: corre en alto (viaducto o terraplén) y conserva la altura
    tags: dict = field(default_factory=dict)
    osm_id: int = 0
    # Perfil, por muestra a lo largo del eje:
    s: np.ndarray | None = None
    xy: np.ndarray | None = None
    rail_top: np.ndarray | None = None
    _sleepers: tuple | None = None
    # Para la faja de la vía (``mapgen.trackside``): techo del balasto, cuánto asoma (0 a ras, 1 entero), cuánto sube
    # sobre el terreno, el terreno bajo el eje, si es terraplén de tierra y el medio ancho del techo del balasto.
    bed_top: np.ndarray | None = None
    proud: np.ndarray | None = None
    lift: np.ndarray | None = None
    terrain: np.ndarray | None = None
    earth: np.ndarray | None = None
    top_half: float = 0.0
    ballasted: bool = False

    def height(self, x, y) -> np.ndarray:
        """Altura de la cabeza del riel junto a los puntos dados."""
        at = shapely.line_locate_point(self.line, shapely.points(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)))
        return np.interp(at, self.s, self.rail_top)


@dataclass
class Rails:
    meshes: dict[str, MeshBuilder] = field(default_factory=dict)
    tracks: list[Track] = field(default_factory=list)
    spans: list = field(default_factory=list)  # puentes ferroviarios
    footprint: object = None  # todo lo que ocupan las vías y los andenes: ahí no se planta nada
    textured_sleepers: bool = False  # True: la malla ``Sleepers`` lleva la textura calada de ``sleeper_texture``
    length: float = 0.0  # metros de vía
    platforms: int = 0
    sleepers: int = 0
    canopies: int = 0  # andenes con techo propio (``covered``/``shelter``) que no están bajo un edificio
    canopy_posts: int = 0
    platform_spots: list = field(default_factory=list)  # (andén, altura de su piso en (x, y), etiquetas): para los letreros


def tram_bed(tags: dict) -> str:
    """Sobre qué corre un tranvía fuera de la calzada: ``grass`` (pasto entre los rieles), ``ballast`` (como el tren)
    o ``slab`` (losa de hormigón, lo corriente). Sale de ``surface`` / ``railway:surface``, ``railway:track_ballast``
    y ``embedded``."""
    surface = str(tags.get("railway:surface") or tags.get("surface") or "").lower()
    if surface in ("grass", "grass_paver", "lawn"):
        return "grass"
    if surface in ("gravel", "ballast", "fine_gravel") or tags.get("railway:track_ballast") == "yes":
        return "ballast"
    if str(tags.get("embedded") or tags.get("railway:embedded") or "").lower() == "no" and surface not in ("concrete", "paved", "asphalt"):
        return "ballast"
    return "slab"


def _gauge(tags: dict, default: float) -> float:
    """Trocha en metros desde ``gauge`` (milímetros; si trae varias, la primera)."""
    value = parse_length((tags.get("gauge") or "").split(";")[0])
    if value is None:
        return default
    if value > 100.0:
        value /= 1000.0
    return value if 0.3 <= value <= 2.2 else default


def _number(value: str | None, default: float = 0.0) -> float:
    try:
        return float((value or "").split(";")[0])
    except ValueError:
        return default


def plan(features: list[Feature], rules: dict) -> list[Track]:
    """Las vías que se dibujan. Una línea de OSM con ``tracks=2`` (o más) se abre en vías paralelas."""
    rule = rules["rails"]
    out = []
    singles = [f for f in features if f.kind == "rail" and f.tags.get("railway") in ("subway", "light_rail")
               and f.tags.get("tracks", "1") == "1" and f.tags.get("tunnel", "no") == "no"
               and f.tags.get("location") != "underground" and f.tags.get("covered") != "yes"]
    tree = shapely.STRtree([f.geom for f in singles])
    for f in features:
        tags = f.tags
        if f.kind != "rail" or tags.get("railway") not in TRACK_KINDS or not isinstance(f.geom, LineString) or f.geom.length < 1.0:
            continue
        if tags.get("tunnel") not in (None, "no") or tags.get("covered") == "yes" or tags.get("location") == "underground" or _number(tags.get("layer")) < 0:
            continue
        gauge = _gauge(tags, float(rule["gauge"]))
        count = int(min(6, max(1, _number(tags.get("tracks"), 1.0))))
        spacing = float(rule["track_spacing"])
        # A veces una vía conserva tracks=2 después de dibujar su pareja.
        # No abrir una tercera vía si coincide en todo el tramo y a la misma cota.
        if count == 2 and tags["railway"] in ("subway", "light_rail") and f.geom.length > 40:
            samples = shapely.line_interpolate_point(f.geom, np.linspace(0.04, 0.96, 15), normalized=True)
            for i in tree.query(f.geom, predicate="dwithin", distance=spacing * 1.15):
                other = singles[i]
                if (other.tags.get("railway") != tags["railway"] or _number(other.tags.get("layer")) != _number(tags.get("layer"))
                        or bridges.is_bridge(other.tags) != bridges.is_bridge(tags)
                        or abs(_gauge(other.tags, float(rule["gauge"])) - gauge) > 0.01):
                    continue
                distances = shapely.distance(samples, other.geom)
                if np.all((distances >= 2.5) & (distances <= spacing * 1.15)):
                    count = 1
                    break
        for k in range(count):
            shift = (k - (count - 1) / 2) * spacing
            lines = [f.geom] if abs(shift) < 1e-6 else [g for g in getattr(f.geom.offset_curve(shift), "geoms", [f.geom.offset_curve(shift)]) if isinstance(g, LineString)]
            for line in lines:
                if line.length >= 1.0:
                    out.append(Track(line, tags["railway"], gauge, bridges.is_bridge(tags), bridges._layer(tags), _number(tags.get("layer")) > 0, tags, f.osm_id))
    return out


def corridor(tracks: list[Track], margin: float = 0.8):
    """Faja que ocupan las vías: ahí no van veredas ni bandejones."""
    if not tracks:
        return Polygon()
    return unary_union([t.line.buffer(t.gauge / 2 + margin, cap_style="flat", quad_segs=2) for t in tracks])


def sleeper_texture(colour, size: int = 64) -> bytes:
    """Textura calada de un durmiente (PNG): se repite a lo largo de la vía, un durmiente por repetición."""
    rng = np.random.default_rng(23)
    arr = np.zeros((size, size, 4), np.float32)
    base = np.asarray(colour, dtype=np.float32) * 255.0
    arr[..., :3] = base + rng.normal(0, 6, (size, size, 1))
    body = slice(int(size * 0.28), int(size * 0.72))  # el durmiente ocupa algo menos de la mitad del paso
    arr[body, :, 3] = 255.0
    arr[body.start : body.start + 2, :, :3] *= 0.7
    arr[body.stop - 2 : body.stop, :, :3] *= 0.7
    out = io.BytesIO()
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA").save(out, format="PNG")
    return out.getvalue()


def _strip(mesh: MeshBuilder, a: np.ndarray, b: np.ndarray, keep: np.ndarray, uv_a: np.ndarray, uv_b: np.ndarray, colour=None, up_hint=None) -> None:
    """Banda de cuadriláteros entre dos bordes ``a`` y ``b`` (n × 3). La cara visible mira hacia ``up_hint`` (n × 3 o un vector).

    ``colour``: un color para toda la banda o uno por muestra (n × 3)."""
    index = np.flatnonzero(keep)
    if not len(index):
        return
    p = np.stack([a[index], a[index + 1], b[index + 1], b[index]], axis=1)
    uv = np.stack([uv_a[index], uv_a[index + 1], uv_b[index + 1], uv_b[index]], axis=1)
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 3] - p[:, 0])
    size = np.linalg.norm(normal, axis=1)
    good = size > 1e-9
    if not good.any():
        return
    p, uv, normal, index = p[good], uv[good], normal[good] / size[good, None], index[good]
    per_sample = colour is not None and np.ndim(colour) == 2
    if per_sample:
        colour = np.asarray(colour, dtype=np.float32)
        corner_colour = np.stack([colour[index], colour[index + 1], colour[index + 1], colour[index]], axis=1)
    hint = np.array([0.0, 0.0, 1.0]) if up_hint is None else up_hint
    hint = hint[index] if np.ndim(hint) == 2 else np.broadcast_to(hint, normal.shape)
    flip = np.einsum("ij,ij->i", normal, hint) < 0
    p[flip] = p[flip][:, [0, 3, 2, 1]]
    uv[flip] = uv[flip][:, [0, 3, 2, 1]]
    normal[flip] *= -1.0
    if per_sample:
        corner_colour[flip] = corner_colour[flip][:, [0, 3, 2, 1]]
        colour = corner_colour.reshape(-1, 3)
    base = np.arange(len(p)) * 4
    idx = np.stack([base, base + 1, base + 2, base, base + 2, base + 3], axis=1).ravel()
    mesh.add(p.reshape(-1, 3), np.repeat(normal, 4, axis=0), idx, uv.reshape(-1, 2), colour)


def _edge(xy: np.ndarray, left: np.ndarray, across, z: np.ndarray) -> np.ndarray:
    """Borde a ``across`` metros a la izquierda del eje (un número o uno por muestra), a la altura ``z``."""
    across = np.broadcast_to(np.asarray(across, dtype=np.float64), (len(xy),))
    return np.column_stack([xy + across[:, None] * left, z])


def ballast_texture(size: int = 256) -> bytes:
    """Áridos angulosos de 4–6 cm sobre un módulo de 3 m, sin más geometría."""
    rng = np.random.default_rng(57)
    cells = 60
    y, x = (np.indices((size, size)) + 0.5) * cells / size
    seeds = rng.uniform(0.08, 0.92, (cells, cells, 2))
    values = rng.normal(154, 21, (cells, cells))
    nearest = np.full(x.shape, np.inf)
    second = nearest.copy()
    tone = np.zeros_like(x)
    # Voronoi periódico. La diferencia de distancias oscurece las juntas.
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            row, col = y.astype(int) + i, x.astype(int) + j
            offsets = seeds[row % cells, col % cells]
            dx, dy = x - col - offsets[..., 0], y - row - offsets[..., 1]
            dist = dx * dx + dy * dy
            closer = dist < nearest
            second = np.minimum(second, np.maximum(nearest, dist))
            nearest = np.minimum(nearest, dist)
            tone = np.where(closer, values[row % cells, col % cells] + 30 * (dy - dx), tone)
    arr = np.clip(tone - 48 * np.exp(-12 * (second - nearest)), 0, 255).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(np.dstack([arr, arr, arr]), "RGB").save(out, format="JPEG", quality=88)
    return out.getvalue()


def open_sides(spans: list) -> None:
    """Entre dos vías paralelas del mismo viaducto no hay baranda, pero solo donde la vecina de verdad lleva tablero
    a la misma altura: donde ella baja a tierra (o sube a otro nivel), el muro de esta sigue de corrido."""
    pieces, owner, heights = [], [], []
    for k, span in enumerate(spans):
        index = np.flatnonzero(span.inside)
        if not len(index):
            continue
        pieces += list(shapely.linestrings(np.stack([span.xy[index], span.xy[index + 1]], axis=1)))
        owner += [k] * len(index)
        heights += list((span.z[index] + span.z[index + 1]) / 2)
    tree = shapely.STRtree(pieces) if pieces else None
    owner, heights = np.asarray(owner), np.asarray(heights)
    for k, span in enumerate(spans):
        for side, name in ((1.0, "open_left"), (-1.0, "open_right")):
            mask = np.zeros(len(span.s), bool)
            if tree is not None:
                probe = shapely.points(span.xy + side * (DECK_HALF + 1.5) * span.left)
                found = tree.query(probe, predicate="dwithin", distance=DECK_HALF)
                for i, j in zip(*found):
                    if owner[j] != k and abs(heights[j] - span.z[i]) < 1.0:
                        mask[i] = True
            setattr(span, name, mask)




def grade_envelope(s: np.ndarray, ground: np.ndarray, grade: float) -> np.ndarray:
    """El perfil más bajo que no queda bajo el terreno y no cambia de altura más que ``grade`` por metro:
    ``max_j (ground_j - grade * |s_i - s_j|)``. Un tren no baja a una quebrada ni sube cada loma: pasa por encima."""
    out = np.asarray(ground, dtype=np.float64).copy()
    step = np.diff(s) * grade
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] - step[i - 1])
    for i in range(len(out) - 2, -1, -1):
        out[i] = max(out[i], out[i + 1] - step[i])
    return out


def deck_profile(s: np.ndarray, xy: np.ndarray, terrain: np.ndarray, far_ground, grade: float) -> np.ndarray:
    """Altura del terreno bajo el tablero de un puente ferroviario, por muestra de la vía completa (sin ``lift``).

    Cuánto se despega el tablero del suelo (para pasar una hondonada con la pendiente de la vía) se calcula sobre toda
    la vía de OSM con el relieve de ``far_ground``, que es el mismo en cualquier tramo de un corredor, y se suma al
    terreno del mapa en cada punto. Así un viaducto de kilómetros que cruza varios tramos queda a la misma altura a los
    dos lados de cada corte, y sus muros y barandas siguen de corrido. Sin ``far_ground`` se usa el terreno del mapa."""
    ground = None
    if far_ground is not None:
        try:
            ground = np.asarray(far_ground(xy[:, 0], xy[:, 1]), dtype=np.float64)
        except Exception:  # sin elevación para toda la vía: se queda con la del mapa
            ground = None
        if ground is not None and (ground.shape != terrain.shape or not np.isfinite(ground).all()):
            ground = None
    if ground is None:
        ground = np.asarray(terrain, dtype=np.float64)
    return terrain + (grade_envelope(s, ground, grade) - ground)


SLOPES = (1.5, 1.0, 0.67)  # taludes de tierra, del más tendido al más empinado (base por alto)


def _soften(ratio: np.ndarray, window: int = 5) -> np.ndarray:
    """El talud no salta de inclinación de una muestra a la siguiente: toma el más empinado de las vecinas."""
    pad = np.pad(ratio, window // 2, mode="edge")
    return np.min(np.lib.stride_tricks.sliding_window_view(pad, window), axis=1)


def _lift_profile(tracks: list[Track], samples: list[np.ndarray], rises: list[float], grade: dict[str, float]) -> list[np.ndarray]:
    """Cuánto sube cada muestra de cada vía sobre el terreno.

    Los puentes que pasan sobre algo suben entero su ``rise``. Esa altura se propaga por la red de vías:
    sin perder nada mientras siga el puente o una vía marcada en alto (``layer`` sobre cero) y bajando con la
    pendiente máxima por las demás.
    """
    lift: dict[tuple[float, float], float] = {}
    edges: dict[tuple[float, float], list] = {}
    keys = [[(round(float(x), 2), round(float(y), 2)) for x, y in xy] for xy in samples]
    heap = []
    for track, xy, row, rise in zip(tracks, samples, keys, rises):
        step = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        slope = 0.0 if track.bridge or track.elevated else grade.get(track.kind, grade["rail"])
        for a, b, d in zip(row[:-1], row[1:], step):
            edges.setdefault(a, []).append((b, float(d) * slope))
            edges.setdefault(b, []).append((a, float(d) * slope))
        if rise > 0:
            for key in row:
                if rise > lift.get(key, 0.0):
                    lift[key] = rise
                    heapq.heappush(heap, (-rise, key))
    while heap:
        negative, key = heapq.heappop(heap)
        if -negative < lift.get(key, 0.0) - 1e-9:
            continue
        for other, drop in edges.get(key, []):
            value = -negative - drop
            if value > lift.get(other, 0.0) + 1e-6:
                lift[other] = value
                heapq.heappush(heap, (-value, other))
    return [np.array([lift.get(key, 0.0) for key in row]) for row in keys]


def _walls(mesh: MeshBuilder, poly: Polygon, top, bottom, cell: float, colour) -> None:
    """Caras verticales alrededor de un polígono, entre las alturas ``bottom(x, y)`` y ``top(x, y)``."""
    poly = shapely.geometry.polygon.orient(poly, 1.0)
    for ring in [poly.exterior, *poly.interiors]:
        xy = np.asarray(ring.segmentize(cell).coords)
        if len(xy) < 4:
            continue
        z1, z0 = top(xy[:, 0], xy[:, 1]), bottom(xy[:, 0], xy[:, 1])
        run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
        seg = np.diff(xy, axis=0)
        outward = np.column_stack([seg[:, 1], -seg[:, 0], np.zeros(len(seg))])
        outward = np.vstack([outward, outward[-1:]])
        low, high = np.column_stack([xy, z0]), np.column_stack([xy, z1])
        _strip(mesh, low, high, np.ones(len(xy) - 1, bool), np.column_stack([run, z0]) / 2.0, np.column_stack([run, z1]) / 2.0, colour, outward)


CANOPY_HEIGHT = 3.6  # m sobre el piso del andén
CANOPY_POST_EVERY = 9.0


def roofed(tags: dict) -> bool:
    """¿El andén tiene techo propio según OSM? (``covered``, ``shelter`` o ``roof``)."""
    return any(str(tags.get(key, "")).lower() in ("yes", "partial", "roof", "full") for key in ("covered", "shelter", "roof"))


def elevated_platform(track, tags):
    """Andén de metro en viaducto. Las declaraciones negativas prevalecen."""
    return (track is not None and track.kind in ("subway", "light_rail") and (track.bridge or track.elevated)
            and tags.get("railway") == "platform" and tags.get("location") != "surface"
            and not any(tags.get(key) == "no" for key in ("covered", "shelter", "roof")))


def canopy(mesh: MeshBuilder, poly: Polygon, top, cell: float, bounds, colour=(0.62, 0.64, 0.66)) -> int:
    """Techo plano sobre un andén, sobre postes por su eje largo. Devuelve los postes puestos."""
    roof = poly.buffer(-0.35, join_style="mitre")
    if roof.is_empty or roof.area < 6.0:
        return 0
    z = float(np.atleast_1d(top(np.array([roof.centroid.x]), np.array([roof.centroid.y])))[0]) + CANOPY_HEIGHT
    for part in layers.polygons_of(roof):
        for piece in layers.split_by_grid(part, bounds, cell):
            verts, idx = layers.triangulate(piece)
            if len(idx):
                mesh.add(np.column_stack([verts, np.full(len(verts), z + 0.25)]), layers.UP, idx, verts / 4.0, colour)
                mesh.add(np.column_stack([verts, np.full(len(verts), z)]), -layers.UP, np.asarray(idx).reshape(-1, 3)[:, ::-1].ravel(), verts / 4.0, colour)
        ring = np.asarray(orient(part, 1.0).exterior.coords)
        for a, b in zip(ring[:-1], ring[1:]):
            d = b - a
            n = float(np.linalg.norm(d))
            if n > 1e-6:  # el canto, mirando hacia afuera
                mesh.add([[*a, z], [*b, z], [*b, z + 0.25], [*a, z + 0.25]], np.array([d[1] / n, -d[0] / n, 0.0]), [0, 1, 2, 0, 2, 3], None, colour)
    box = roof.minimum_rotated_rectangle
    pts = np.asarray(box.exterior.coords)[:3]
    sides = [pts[1] - pts[0], pts[2] - pts[1]]
    long_v = max(sides, key=lambda v: float(np.linalg.norm(v)))
    length = float(np.linalg.norm(long_v))
    along = long_v / max(length, 1e-9)
    centre = np.array([box.centroid.x, box.centroid.y])
    posts = 0
    count = max(2, round(length / CANOPY_POST_EVERY))
    for k in range(count):  # repartidos parejo, a medio vano de cada punta
        c = centre + along * (length * (k + 0.5) / count - length / 2)
        if not poly.contains(Point(*c)):
            continue
        floor = float(np.atleast_1d(top(np.array([c[0]]), np.array([c[1]])))[0])
        layers.add_oriented_box(mesh, c, along, 0.12, 0.12, floor, z, colour)
        posts += 1
    return posts


def build(tracks: list[Track], features: list[Feature], hf: HeightField, area, rules: dict, cell: float, streets=None, water=None,
          roofs=None, far_ground=None) -> Rails:
    """Construye las mallas del ferrocarril. ``streets`` (lo que devuelve ``build_streets``) dice dónde hay calzada y puentes.

    ``far_ground(x, y)`` da la altura del terreno en cualquier punto, también fuera de ``hf`` (en el mismo cero): con ella
    el perfil de un puente que sigue más allá del mapa sale igual en todos los tramos de un corredor."""
    rule = rules["rails"]
    out = Rails(tracks=tracks)
    bed_height, shoulder = float(rule["ballast_height"]), float(rule["ballast_shoulder"])
    spacing = float(rule["sleeper_spacing"])
    varied = bool(rules.get("trackside", {}).get("enabled", True))
    ballast, sleepers, steel, slab, structure, platform_mesh, edge_mesh, earth_mesh, grass_bed, canopy_mesh = (MeshBuilder() for _ in range(10))
    out.meshes = {"Ballast": ballast, "Sleepers": sleepers, "RailSteel": steel, "TramBed": slab, "RailBridges": structure, "Platforms": platform_mesh,
                  "PlatformEdges": edge_mesh, "Embankments": earth_mesh, "TramGrass": grass_bed, "PlatformRoofs": canopy_mesh}  # fmt: skip
    carriage = streets.carriage if streets is not None and streets.carriage is not None else Polygon()
    road_decks = streets.decks if streets is not None and streets.decks is not None else Polygon()
    occupied = []

    # ---- muestras y altura sobre el terreno
    # Lo que pasa por debajo de un puente ferroviario: calles y senderos a nivel (ni puentes, ni túneles, ni subterráneos).
    ground_lines = [f.geom for f in features if f.kind == "road" and isinstance(f.geom, LineString) and not bridges.is_bridge(f.tags)
                    and f.tags.get("tunnel") in (None, "no") and _number(f.tags.get("layer")) >= 0 and _number(f.tags.get("level")) >= 0
                    and f.tags.get("highway") not in ("platform", "elevator", "construction", "proposed")]  # fmt: skip
    ground_lines += [t.line for t in tracks if not t.bridge and not t.elevated]
    below = unary_union(ground_lines) if ground_lines else None
    samples, rises, on_road_deck = [], [], []
    for track in tracks:
        xy = np.asarray(track.line.segmentize(STEP).coords, dtype=np.float64)
        samples.append(xy)
        # Un tranvía sobre el puente de una calle va en el tablero de esa calle: no es un puente propio.
        shared = track.bridge and not road_decks.is_empty and shapely.contains_xy(road_decks, xy[:, 0], xy[:, 1]).mean() > 0.5
        on_road_deck.append(shared)
        rise = 0.0
        if (track.bridge or track.elevated) and not shared:
            length = track.line.length
            crossing = track.line.intersection(below) if below is not None else Polygon()
            points = [p for p in getattr(crossing, "geoms", [crossing]) if p.geom_type == "Point"]
            if any(3.0 < track.line.project(p) < length - 3.0 for p in points):
                rise = bridges.CLEARANCE * track.layer
            elif track.bridge and water is not None and not water.is_empty and track.line.intersects(water):
                rise = bridges.WATER_CLEARANCE
        rises.append(rise)
    grade = {"rail": float(rule["max_grade"]), "tram": float(rule["tram_max_grade"]), "light_rail": float(rule["tram_max_grade"])}
    lifts = _lift_profile(tracks, samples, rises, grade)
    # Lo que queda en alto lleva estructura: tablero con pilares en los puentes y muros hasta el suelo en lo demás.
    avoid = below
    spans = []
    # Un terraplén de tierra necesita lugar a los lados (1,5 de base por 1 de alto): donde hay edificios, calzada o agua
    # se queda con muros, como en la ciudad.
    crowd_parts = [f.geom for f in features if f.kind == "building" and f.geom.geom_type in ("Polygon", "MultiPolygon")]
    crowd_parts += [g for g in (carriage, road_decks, water) if g is not None and not g.is_empty]
    crowd_parts += [t.line.buffer(DECK_HALF + 0.5) for t in tracks if t.bridge]  # el tablero de un viaducto vecino
    crowd = unary_union(crowd_parts) if crowd_parts else None
    if crowd is not None:
        shapely.prepare(crowd)

    for track, xy, lift, shared in zip(tracks, samples, lifts, on_road_deck):
        n = len(xy)
        seg = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        tangent = np.gradient(xy, axis=0)
        tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-9)
        left = np.column_stack([-tangent[:, 1], tangent[:, 0]])
        inside = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
        keep = inside[:-1] & inside[1:]
        bed = tram_bed(track.tags) if track.kind == "tram" else "ballast"
        tram = track.kind == "tram" and bed != "ballast"  # a ras: en la calle, sobre losa o sobre pasto
        half = track.gauge / 2
        sleeper_half = half + 0.55
        top_half = sleeper_half + shoulder
        across = top_half * left
        terrain = np.max([hf.sample(xy[:, 0] + k * across[:, 0], xy[:, 1] + k * across[:, 1]) for k in (-1.0, 0.0, 1.0)], axis=0)
        own_deck = track.bridge and not shared
        if own_deck:
            base = deck_profile(s, xy, terrain, far_ground, grade.get(track.kind, grade["rail"])) + lift + BASE + 0.01
        else:
            base = terrain + lift + BASE
            riding = np.zeros(n, bool)  # muestras sobre el tablero de un puente de calle
            if tram and streets is not None:
                # Sobre el tablero de un puente de calle, a la altura del tablero.
                offset = streets.ground_offset(xy[:, 0], xy[:, 1])
                riding = offset > 0.5
                base = np.where(riding, hf.sample(xy[:, 0], xy[:, 1]) + offset, base)
        # ---- cuánto sobresale la vía: 0 a ras (tranvía, paso a nivel), 1 con balasto completo
        if tram:
            proud = np.zeros(n)
        else:
            proud = np.ones(n)
            # Solo un paso a nivel deja la vía a ras: donde la calzada pisa los durmientes. Una calle que corre
            # al lado, aunque esté a pocos metros, no la hunde.
            crossing = carriage.intersection(track.line.buffer(sleeper_half + 0.3)) if not carriage.is_empty and not own_deck else None
            if crossing is not None and not crossing.is_empty:
                near = shapely.distance(crossing, shapely.points(xy))
                t = np.clip((near - 0.5) / 6.0, 0.0, 1.0)
                proud = np.where(lift > 0.3, 1.0, t * t * (3.0 - 2.0 * t))
        bed_top = base + proud * bed_height
        # ---- terraplén de tierra donde la vía va en alto sin ser puente y hay lugar para los taludes
        earth = np.zeros(n, bool)
        ratio = np.full(n, SLOPES[0])  # metros de base por metro de alto del talud
        if not tram and not own_deck and not shared and lift.max() > 0.05:
            # El talud más tendido que cabe; si ni el más empinado cabe, muro.
            fits_any = np.zeros(n, bool)
            for r in SLOPES:
                reach_all = top_half + r * (bed_height + lift) + 0.5
                fits = lift > 0.05
                for side in (-1.0, 1.0):
                    for k in (0.35, 0.7, 1.0):
                        probe = xy + (side * (top_half + k * (reach_all - top_half)))[:, None] * left
                        fits &= shapely.contains_xy(area, probe[:, 0], probe[:, 1])
                        if crowd is not None:
                            fits &= ~shapely.contains_xy(crowd, probe[:, 0], probe[:, 1])
                ratio = np.where(fits & ~fits_any, r, ratio)
                fits_any |= fits
            earth = fits_any
            # sin cambios sueltos de muro a tierra: un tramo de tierra tiene al menos tres muestras
            earth = earth & np.roll(earth, 1) & np.roll(earth, -1) | (earth & (np.arange(n) == 0)) | (earth & (np.arange(n) == n - 1))
            # y el talud cambia de inclinación de a poco
            if earth.any():
                ratio = _soften(ratio)
        rail_top = bed_top + FLUSH + proud * (SLEEPER_TOP + RAIL_HEIGHT - FLUSH)
        track.s, track.xy, track.rail_top = s, xy, rail_top
        track.bed_top, track.proud, track.lift, track.terrain, track.earth = bed_top, proud, lift, terrain, earth
        track.top_half, track.ballasted = top_half, not tram
        out.length += float(seg[keep].sum())
        if not keep.any():
            continue
        plan_uv = lambda edge: edge[:, :2] / 3.0
        # ---- rieles
        for side in (-1.0, 1.0):
            inner, outer = side * half, side * (half + RAIL_HEAD)
            a, b = _edge(xy, left, inner, rail_top), _edge(xy, left, outer, rail_top)
            run = np.column_stack([s, np.zeros(n)])
            _strip(steel, a, b, keep, run, run + [0.0, 0.1], STEEL_TOP)
            foot = rail_top - RAIL_HEIGHT
            raised = keep & (proud[:-1] > 0.05) & (proud[1:] > 0.05)
            side3 = np.column_stack([left, np.zeros(n)])
            _strip(steel, _edge(xy, left, inner, foot), a, raised, run, run + [0.0, 0.1], STEEL_SIDE, -side * side3)
            _strip(steel, _edge(xy, left, outer, foot), b, raised, run, run + [0.0, 0.1], STEEL_SIDE, side * side3)
        # ---- balasto, o la losa del tranvía fuera de la calzada
        if tram:
            off_road = ~shapely.contains_xy(carriage, xy[:, 0], xy[:, 1]) if not carriage.is_empty else np.ones(n, bool)
            off_road &= ~riding if not own_deck else True
            show = keep & off_road[:-1] & off_road[1:]
            wide = half + (1.2 if bed == "grass" else 0.8)
            a, b = _edge(xy, left, -wide, base + 0.02), _edge(xy, left, wide, base + 0.02)
            _strip(grass_bed if bed == "grass" else slab, a, b, show, a[:, :2] / 4.0, b[:, :2] / 4.0)
        else:
            show = keep & (proud[:-1] > 0.05) & (proud[1:] > 0.05)
            a, b = _edge(xy, left, -top_half, bed_top), _edge(xy, left, top_half, bed_top)
            # Tono por tramo: el balasto no es de un solo color a lo largo de kilómetros (ver ``mapgen.trackside``).
            tone = trackside.ballast_tone(track.osm_id, s, BALLAST) if varied else BALLAST
            flank = trackside.flank_tone(tone) if varied else BALLAST
            _strip(ballast, a, b, show, plan_uv(a), plan_uv(b), tone)
            for side, top_edge in ((-1.0, a), (1.0, b)):
                # Sobre un tablero el balasto termina en su borde; en el suelo baja en talud hasta el terreno.
                on_deck = ((lift > 0.5) & ~earth) | own_deck
                reach = np.where(on_deck, top_half + 0.25, top_half + 0.5 * proud + ratio * (proud * bed_height + lift))
                foot_xy = xy + (side * reach)[:, None] * left
                foot_z = np.where(on_deck, base - 0.02, np.minimum(hf.sample(foot_xy[:, 0], foot_xy[:, 1]), terrain) - 0.15)
                foot = _edge(xy, left, side * reach, foot_z)
                normal = np.column_stack([side * left, np.ones(n)])
                if earth.any():
                    # En el terraplén, el balasto llega hasta su propio pie y de ahí baja un talud de tierra con pasto.
                    mid_reach = np.where(earth, top_half + 0.5 * proud + ratio * proud * bed_height, reach)
                    mid = _edge(xy, left, side * mid_reach, np.where(earth, base - 0.02, foot_z))
                    _strip(ballast, top_edge, mid, show, plan_uv(top_edge), plan_uv(mid), flank, normal)
                    grassy = show & earth[:-1] & earth[1:]
                    _strip(earth_mesh, mid, foot, grassy, plan_uv(mid), plan_uv(foot), None, normal)
                    rest = show & ~grassy
                    _strip(ballast, mid, foot, rest, plan_uv(mid), plan_uv(foot), flank, normal)
                else:
                    _strip(ballast, top_edge, foot, show, plan_uv(top_edge), plan_uv(foot), flank, normal)
            widest = float((top_half + 0.6 + ratio * (bed_height + np.where(earth, lift, 0.0))).max())
            occupied.append((track.line, 2 * widest))
        # ---- durmientes: se colocan después, cuando se sabe cuántos son
        if not tram:
            full = keep & (proud[:-1] > 0.5) & (proud[1:] > 0.5)
            track._sleepers = (xy, left, bed_top, s, full, sleeper_half)
        # ---- tablero del puente
        if own_deck or (not shared and lift.max() > 0.5):
            zeros = np.zeros(n)
            covered = keep if own_deck else keep & ((lift[:-1] > 0.05) | (lift[1:] > 0.05)) & ~(earth[:-1] & earth[1:])
            span = bridges.Span(track.line, "rail", s, xy, left, base, terrain, lift, np.full(n, own_deck), np.full(n, DECK_HALF), zeros, zeros, covered, [], float(lift.max()))
            spans.append(span)
    if spans:
        open_sides(spans)
        bridges.build(spans, hf, 0.0, structure, structure, structure, avoid)
        occupied += [(span.line, 2 * DECK_HALF + 1.0) for span in spans]
    out.spans = spans

    # ---- durmientes: piezas mientras sean pocos; si no, una textura calada sobre el balasto
    pending = [t._sleepers for t in tracks if getattr(t, "_sleepers", None) is not None]
    total = int(sum(float(np.diff(s)[full].sum()) for _, _, _, s, full, _ in pending) / spacing)
    out.sleepers = total
    mode = rule["sleepers"]
    as_mesh = mode == "mesh" or (mode == "auto" and total <= int(rule["max_sleeper_meshes"]))
    out.textured_sleepers = not as_mesh
    colour = [float(c) for c in rule["sleeper_colour"]]
    for xy, left, bed_top, s, full, sleeper_half in pending:
        if not full.any():
            continue
        if not as_mesh:
            top = bed_top + SLEEPER_TOP
            a, b = _edge(xy, left, -sleeper_half, top), _edge(xy, left, sleeper_half, top)
            v = s / spacing
            _strip(sleepers, a, b, full, np.column_stack([np.zeros(len(s)), v]), np.column_stack([np.ones(len(s)), v]))
            continue
        at = np.arange(spacing / 2, s[-1], spacing)
        segment = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(s) - 2)
        at, segment = at[full[segment]], segment[full[segment]]
        if not len(at):
            continue
        f = ((at - s[segment]) / np.maximum(s[segment + 1] - s[segment], 1e-9))[:, None]
        centre = xy[segment] * (1 - f) + xy[segment + 1] * f
        z = bed_top[segment] * (1 - f[:, 0]) + bed_top[segment + 1] * f[:, 0]
        forward = xy[segment + 1] - xy[segment]
        forward /= np.maximum(np.linalg.norm(forward, axis=1, keepdims=True), 1e-9)
        side = np.column_stack([-forward[:, 1], forward[:, 0]]) * sleeper_half
        along = forward * 0.12
        corner = lambda sa, sl, dz: np.column_stack([centre + sa * along + sl * side, z + dz])
        m = len(at)
        base_index = np.arange(m) * 4
        quad_index = np.stack([base_index, base_index + 1, base_index + 2, base_index, base_index + 2, base_index + 3], axis=1).ravel()
        faces = [
            ((-1, -1, SLEEPER_TOP), (1, -1, SLEEPER_TOP), (1, 1, SLEEPER_TOP), (-1, 1, SLEEPER_TOP), None),  # arriba
            ((1, -1, -0.05), (1, 1, -0.05), (1, 1, SLEEPER_TOP), (1, -1, SLEEPER_TOP), 1.0),  # frente
            ((-1, 1, -0.05), (-1, -1, -0.05), (-1, -1, SLEEPER_TOP), (-1, 1, SLEEPER_TOP), -1.0),  # atrás
        ]
        for c0, c1, c2, c3, facing in faces:
            quads = np.stack([corner(*c0), corner(*c1), corner(*c2), corner(*c3)], axis=1).reshape(-1, 3)
            normal = np.tile([0.0, 0.0, 1.0], (m, 1)) if facing is None else np.column_stack([facing * forward, np.zeros(m)])
            shade = colour if facing is None else [c * 0.75 for c in colour]
            sleepers.add(quads, np.repeat(normal, 4, axis=0), quad_index, None, shade)

    # ---- andenes
    track_lines = [t.line for t in tracks if t.s is not None]
    tree = shapely.STRtree(track_lines) if track_lines else None
    usable = [t for t in tracks if t.s is not None]
    edge_colour = {"yellow": [0.95, 0.72, 0.10], "white": [1.0, 1.0, 1.0]}.get(rule["platform_edge"])
    bounds = area.bounds
    drawn = []
    for f in features:
        if f.kind != "platform":
            continue
        tags = f.tags
        if tags.get("tunnel") not in (None, "no") or tags.get("indoor") == "yes" or tags.get("location") == "underground":
            continue
        if _number(tags.get("layer")) < 0 or _number(tags.get("level")) < 0:
            continue
        geom = f.geom
        if isinstance(geom, LineString):
            geom = geom.buffer((parse_length(tags.get("width")) or float(rule["platform_width"])) / 2, cap_style="flat", quad_segs=2)
        geom = geom.intersection(area)
        if geom.is_empty:
            continue
        nearest = usable[int(tree.nearest(geom))] if tree is not None else None
        if nearest is not None and nearest.line.distance(geom) > 8.0:
            nearest = None
        if nearest is None and tags.get("railway") != "platform":
            continue  # parada de bus: es parte de la vereda
        low = nearest is not None and nearest.kind == "tram" or tags.get("tram") == "yes"
        rise = float(rule["tram_platform_height"] if low else rule["platform_height"])
        if nearest is not None:
            top = lambda x, y, t=nearest, h=rise: t.height(x, y) + h
        else:
            top = lambda x, y, h=rise: hf.sample(x, y) + BASE + h
        bottom = lambda x, y, top=top: np.maximum(hf.sample(x, y) - 0.2, top(x, y) - 1.6)
        elevated = nearest is not None and (nearest.bridge or nearest.elevated)
        if not elevated and not carriage.is_empty:
            geom = geom.difference(carriage)
        # Un polígono de estación puede incluir el par de vías. Reservar
        # el mismo paso para la losa, las franjas, el techo y sus pilares.
        metro = nearest is not None and nearest.kind in ("subway", "light_rail")
        if metro and not geom.is_empty:
            clearance = [t.line.buffer(t.gauge * 0.5 + 0.85, cap_style="flat") for t in usable
                         if t.kind == nearest.kind and t.layer == nearest.layer and t.bridge == nearest.bridge
                         and t.elevated == nearest.elevated and t.line.distance(geom) < 2.5]
            if clearance:
                geom = geom.difference(unary_union(clearance))
        for poly in layers.polygons_of(geom):
            if metro and poly.buffer(-0.45).is_empty:
                continue  # tira residual entre dos vías
            for piece in layers.split_by_grid(poly, bounds, cell):
                verts, idx = layers.triangulate(piece)
                if len(idx):
                    platform_mesh.add(np.column_stack([verts, top(verts[:, 0], verts[:, 1])]), layers.UP, idx, verts / 2.0)
            _walls(platform_mesh, poly, top, bottom, cell, [0.74, 0.74, 0.74])
            drawn.append(poly)
            out.platform_spots.append((poly, top, tags))
            if rule.get("platform_roofs", True) and (roofed(tags) or elevated_platform(nearest, tags)) and not (roofs is not None and roofs.intersection(poly).area > 0.5 * poly.area):
                out.canopy_posts += canopy(canopy_mesh, poly, top, cell, bounds)
                out.canopies += 1
            if edge_colour is None or nearest is None:
                continue
            # Franja de seguridad: solo en los bordes que dan a una vía.
            near_tracks = unary_union([t.line.buffer(t.gauge / 2 + 2.6, cap_style="flat") for t in usable if t.line.distance(poly) < 3.0])
            band = poly.buffer(-0.45, join_style="mitre").difference(poly.buffer(-0.65, join_style="mitre")).intersection(near_tracks)
            for part in layers.polygons_of(band):
                for piece in layers.split_by_grid(part, bounds, cell):
                    verts, idx = layers.triangulate(piece)
                    if len(idx):
                        edge_mesh.add(np.column_stack([verts, top(verts[:, 0], verts[:, 1]) + 0.02]), layers.UP, idx, verts / 2.0, edge_colour)
    out.platforms = len(drawn)
    shapes = [line.buffer(width / 2, cap_style="flat", quad_segs=2) for line, width in occupied] + drawn
    out.footprint = unary_union(shapes).intersection(area) if shapes else Polygon()
    return out


def cab_views(tracks, area, eye_m=2.3, look_m=40.0):
    """Cámaras locales de Godot sobre el perfil construido, en ambos sentidos.

    Se elige la muestra de vía más cercana al centro con espacio para mirar
    dentro de la pieza. No se supone que OSM esté orientado en el sentido
    comercial del tren ni que el riel esté a la altura de la calle.
    """
    if not (0 < eye_m <= 10 and 0 < look_m <= 500):
        raise ValueError("Altura o distancia inválida para la cámara de cabina")
    centre = np.asarray(area.centroid.coords[0])
    views = []
    for track in tracks:
        if track.rail_top is None or track.s is None or track.xy is None or len(track.s) < 2:
            continue
        xy, s = track.xy, track.s
        inside = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
        if not inside.any():
            continue
        for direction in (1, -1):
            target = s + direction * look_m
            x, y = (np.interp(target, s, axis) for axis in xy.T)
            valid = inside & (target >= s[0]) & (target <= s[-1]) & shapely.contains_xy(area, x, y)
            if not valid.any():
                continue
            candidates = np.flatnonzero(valid)
            i = candidates[np.argmin(np.linalg.norm(xy[candidates] - centre, axis=1))]
            views.append({
                "osm_id": track.osm_id, "direction": direction, "eye_m": eye_m,
                "position": [float(xy[i, 0]), float(track.rail_top[i] + eye_m), float(-xy[i, 1])],
                "target": [float(x[i]), float(np.interp(target[i], s, track.rail_top) + eye_m), float(-y[i])],
            })
    return views
