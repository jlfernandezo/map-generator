"""Edificios icónicos: lo que hace reconocible a un templo, un rascacielos, un centro comercial o un arco.

Un edificio emblemático sin más datos queda como un bloque con techo. Aquí se le agrega lo que lo distingue,
siempre con reglas generales que salen de sus etiquetas de OpenStreetMap, de Wikidata y del país:

* Iglesias: campanario (o dos, en catedrales y basílicas) en el frente que da a la calle, con aguja gótica,
  pirámide, cúpula barroca o bulbo ortodoxo según el estilo; cúpula sobre el crucero; portal y rosetón.
* Mezquitas: cúpula con tambor y minaretes (uno, dos o cuatro según el tamaño), con la medialuna arriba.
* Templos de Asia oriental: techos con alero ancho y puntas levantadas, en uno o varios pisos; pagodas.
* Templos hindúes: torre curva (shikhara) con su disco y su remate.
* Rascacielos: retranqueos, remate (aguja, antena o helipuerto) y corona iluminada de noche.
* Centros comerciales: marquesina con acceso vidriado, claraboyas y bolardos.
* Mercados cubiertos: techo metálico a cuatro aguas con una linterna vidriada a lo largo de la cumbrera.
* Arcos de triunfo y puertas de ciudad: el vano que los atraviesa.
* Estadios: graderías con filas de asientos que suben desde la cancha, muro bajo y torres de iluminación.

Si OSM ya dibuja el edificio por partes (``building:part``), no se agrega nada: esas partes mandan.
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import shapely
import shapely.ops
from shapely.geometry import Point, Polygon

from . import props
from .gltf import MeshBuilder
from .layers import _rectangle_axes, parse_colour, parse_length, triangulate

UP = np.array([0.0, 0.0, 1.0], dtype=np.float32)

EAST_ASIA = {"jp", "cn", "kr", "kp", "tw", "hk", "mo", "vn", "mn", "sg"}
HINDU_LANDS = {"in", "np", "lk", "bd", "mu", "fj"}
ORTHODOX_LANDS = {"ru", "ua", "by", "rs", "bg", "ro", "gr", "ge", "am", "md", "mk", "me", "cy", "et", "er"}
OTTOMAN_LANDS = {"tr", "ba", "al", "xk", "mk", "bg", "cy", "az"}
PERSIAN_LANDS = {"ir", "uz", "tj", "af", "tm"}

# Familia de estilo: la etiqueta building:architecture de OSM o el estilo de Wikidata (P149), en palabras clave.
STYLE_WORDS = [
    ("art_deco", ("art deco", "art_deco", "streamline")),
    ("gothic", ("gothic", "gótico", "gotico", "gothique", "gotisch")),
    ("romanesque", ("romanesque", "románico", "romanico", "roman", "norman")),
    ("byzantine", ("byzantine", "bizantino", "russian revival", "neo-russian", "orthodox")),
    ("islamic", ("islamic", "moorish", "mudéjar", "mudejar", "mughal", "ottoman", "mamluk", "persian", "fatimid", "safavid", "timurid")),
    ("baroque", ("baroque", "barroco", "rococo", "churrigueresque", "churrigueresco")),
    ("colonial", ("colonial", "spanish mission", "mission revival")),
    ("neoclassical", ("neoclassic", "neoclásico", "classical", "palladian", "greek revival", "beaux-arts", "beaux arts", "renaissance", "renacimiento", "empire")),
    ("modern", ("modern", "brutalis", "international style", "postmodern", "contemporary", "high-tech", "deconstructiv", "expressionis",
                "functionalis", "bauhaus", "minimalis", "structural expressionism")),
]  # fmt: skip

STONE = np.array([0.72, 0.69, 0.63], dtype=np.float32)
SLATE = np.array([0.24, 0.26, 0.30], dtype=np.float32)
COPPER = np.array([0.36, 0.56, 0.49], dtype=np.float32)  # cobre con pátina verde
LEAD = np.array([0.50, 0.52, 0.55], dtype=np.float32)
GOLD = np.array([0.86, 0.68, 0.27], dtype=np.float32)
TURQUOISE = np.array([0.18, 0.55, 0.62], dtype=np.float32)
TILE_GREY = np.array([0.23, 0.24, 0.26], dtype=np.float32)
DARK = np.array([0.10, 0.10, 0.11], dtype=np.float32)
STEEL = np.array([0.62, 0.64, 0.68], dtype=np.float32)
WHITE = np.array([0.93, 0.93, 0.92], dtype=np.float32)

# Techo que corresponde a cada tipo cuando OSM no trae roof:shape (las cúpulas y torres van aparte).
ICON_ROOFS = {"church": "gabled", "orthodox": "gabled", "east_asian": "hipped", "pagoda": "hipped", "mosque": "flat", "hindu": "flat",
              "skyscraper": "flat", "mall": "flat", "market": "hipped"}  # fmt: skip

ROOF_MATERIAL_TINT = {
    "copper": COPPER, "cobre": COPPER, "slate": SLATE, "pizarra": SLATE, "lead": LEAD, "plomo": LEAD,
    "gold": GOLD, "oro": GOLD, "gilded": GOLD, "glass": np.array([0.45, 0.55, 0.62], dtype=np.float32),
    "zinc": np.array([0.56, 0.58, 0.60], dtype=np.float32), "tin": np.array([0.60, 0.61, 0.63], dtype=np.float32),
    "glazed_tile": np.array([0.20, 0.42, 0.30], dtype=np.float32),
}  # fmt: skip


def _hash(seed: int, salt: int) -> float:
    return ((int(seed) * 2654435761 + salt * 40503) % 2**32) / 2**32


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


# ------------------------------------------------------------------------------------------- qué es


def style_family(tags: dict, wikidata_styles=(), year: float | None = None) -> str | None:
    """Familia de estilo arquitectónico: la etiqueta de OSM manda; después Wikidata; si no, ``None``."""
    for text in (tags.get("building:architecture", ""), tags.get("architectural_style", ""), tags.get("architecture", ""), *wikidata_styles):
        low = _plain(str(text))
        if not low:
            continue
        for family, words in STYLE_WORDS:
            if any(w in low for w in words):
                return family
    if year is not None and year >= 1930 and tags.get("building") not in ("church", "cathedral", "chapel", "mosque", "temple"):
        return "modern"
    return None


def religion(tags: dict, country: str) -> str | None:
    """Religión del templo: la etiqueta ``religion``; si falta, el tipo de edificio y el país."""
    rel = tags.get("religion")
    if rel:
        return rel
    building = tags.get("building", "")
    if building == "mosque":
        return "muslim"
    if building == "synagogue":
        return "jewish"
    if building in ("church", "cathedral", "chapel", "basilica", "monastery"):
        return "christian"
    if building in ("temple", "shrine", "pagoda"):
        if country in EAST_ASIA:
            return "shinto" if building == "shrine" and country == "jp" else "buddhist"
        if country in HINDU_LANDS:
            return "hindu"
    return None


def kind(tags: dict, category: str | None, height: float, area: float, country: str) -> str | None:
    """Tipo de edificio icónico: ``church``, ``orthodox``, ``mosque``, ``synagogue``, ``east_asian``, ``pagoda``,
    ``hindu``, ``skyscraper``, ``mall``, ``market``, ``stadium``, ``arch`` o ``None``."""
    building = tags.get("building", "")
    if is_arch(tags):
        return "arch"
    if category == "worship" or tags.get("amenity") == "place_of_worship" or building in ("church", "cathedral", "chapel", "basilica", "mosque",
                                                                                            "synagogue", "temple", "shrine", "pagoda"):  # fmt: skip
        rel = religion(tags, country)
        if rel == "christian":
            denom = _plain(tags.get("denomination", ""))
            if "orthodox" in denom or (not denom and country in ORTHODOX_LANDS):
                return "orthodox"
            return "church"
        if rel == "muslim":
            return "mosque"
        if rel == "jewish":
            return "synagogue"
        if rel in ("buddhist", "shinto", "taoist", "confucian") and (country in EAST_ASIA or building == "pagoda"):
            return "pagoda" if building == "pagoda" or tags.get("tower:type") == "pagoda" else "east_asian"
        if rel in ("hindu", "jain"):
            return "hindu"
        return None
    if (category == "stadium" or building in ("stadium", "grandstand") or tags.get("leisure") == "stadium") and building not in ("", "no", "roof") and area >= 300.0:
        return "stadium"
    if building == "pagoda" or tags.get("tower:type") == "pagoda":
        return "pagoda"
    from .architecture import classify

    route = classify(tags)
    if route.kind == "supermarket":
        return "supermarket" if area >= 300 and 4 <= height <= 16 else None
    if route.kind == "mall":
        return "mall" if area >= 1500 and height >= 6 else None
    if route.kind.startswith("residential") or route.kind == "part":
        return None
    if building == "skyscraper" or (height >= 90.0 and area >= 250.0):
        return "skyscraper"
    if (tags.get("amenity") == "marketplace" or tags.get("shop") == "marketplace" or building in ("market", "marketplace", "market_hall")) \
            and building not in ("", "no", "roof") and area >= 400.0 and height <= 30.0:
        return "market"
    if category == "mall" and area >= 1500.0 and height >= 6.0 and (tags.get("shop") in ("mall", "department_store") or building in ("retail", "mall", "commercial")):
        return "mall"
    return None


def tall_parts_near(poly: Polygon, height: float, parts: list[tuple[Polygon, float]]) -> bool:
    """¿Hay una parte de edificio (``building:part``) alta y delgada pegada a la planta? Es su torre o minarete."""
    reach = poly.buffer(3.0)
    return any(h >= max(height * 1.4, height + 8.0) and part.area <= 0.2 * poly.area and reach.intersects(part) for part, h in parts)


def is_arch(tags: dict) -> bool:
    """¿Arco de triunfo o puerta de ciudad? Por etiquetas; el nombre solo confirma un monumento."""
    if tags.get("building") == "triumphal_arch" or tags.get("historic") == "city_gate" or tags.get("memorial") == "arch":
        return True
    if tags.get("historic") in ("monument", "memorial"):
        name = _plain(" ".join(v for k, v in tags.items() if k == "name" or k.startswith("name:")))
        return any(w in name for w in ("triumphal arch", "arc de triomphe", "arco de triunfo", "arco del triunfo", "arco di trionfo",
                                       "triumphbogen", "arco trionfale"))  # fmt: skip
    return False


def roof_tint(tags: dict):
    """Color del techo según ``roof:material`` cuando ``roof:colour`` falta (cobre verde, pizarra, oro...)."""
    mat = _plain(tags.get("roof:material", ""))
    for word, tint in ROOF_MATERIAL_TINT.items():
        if word in mat:
            return tint
    return None


# ----------------------------------------------------------------------------------- piezas sueltas


@dataclass
class Pieces:
    """Lo que se agrega a un edificio. ``towers``: plantas de torres que llevan la fachada del edificio,
    (planta, z0, z1). ``solid``: volúmenes con color propio (techos, cúpulas). ``metal``: remates dorados o de
    cobre. ``glass``: vidrio que brilla de noche. ``paint``: pintura sobre el techo. ``trim``: detalles chicos."""

    towers: list = field(default_factory=list)
    solid: MeshBuilder = field(default_factory=MeshBuilder)
    metal: MeshBuilder = field(default_factory=MeshBuilder)
    glass: MeshBuilder = field(default_factory=MeshBuilder)
    paint: MeshBuilder = field(default_factory=MeshBuilder)
    trim: MeshBuilder = field(default_factory=MeshBuilder)
    roof_shape: str | None = None  # forma de techo que corresponde (si OSM no la da)
    counts: dict = field(default_factory=dict)

    def count(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n


def square(centre, axis, half_u: float, half_v: float | None = None) -> Polygon:
    half_v = half_u if half_v is None else half_v
    a = np.asarray(axis, dtype=float)
    b = np.array([-a[1], a[0]])
    c = np.asarray(centre, dtype=float)
    return Polygon([c - a * half_u - b * half_v, c + a * half_u - b * half_v, c + a * half_u + b * half_v, c - a * half_u + b * half_v])


def quad(mesh: MeshBuilder, corners, colour, both: bool = False) -> None:
    corners = np.asarray(corners, dtype=np.float64)
    n = np.cross(corners[1] - corners[0], corners[3] - corners[0])
    norm = np.linalg.norm(n)
    if norm < 1e-9:
        return
    n = (n / norm).astype(np.float32)
    mesh.add(corners, n, [0, 1, 2, 0, 2, 3], None, colour)
    if both:
        mesh.add(corners, -n, [0, 2, 1, 0, 3, 2], None, colour)


def pyramid(mesh: MeshBuilder, poly: Polygon, z0: float, apex_z: float, colour) -> None:
    """Techo en punta sobre una planta convexa (cuatro aguas que se juntan arriba)."""
    ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)[:-1]
    c = ring.mean(axis=0)
    for a, b in zip(ring, np.roll(ring, -1, axis=0)):
        tri = np.array([[*a, z0], [*b, z0], [*c, apex_z]])
        n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        mesh.add(tri, (n / max(1e-9, np.linalg.norm(n))).astype(np.float32), [0, 1, 2], None, colour)


def flat_cap(mesh: MeshBuilder, poly: Polygon, z: float, colour) -> None:
    ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)[:-1]
    if len(ring) == 4:
        mesh.add(np.column_stack([ring, np.full(4, z)]), UP, [0, 1, 2, 0, 2, 3], None, colour)


def lathe(mesh: MeshBuilder, centre, z0: float, profile, sides: int, colour, cap: bool = True) -> None:
    """Sólido de revolución: ``profile`` es una lista de (alto sobre ``z0``, radio)."""
    path = [[centre[0], centre[1], z0 + dz] for dz, _ in profile]
    props.tube(mesh, path, [max(r, 0.01) for _, r in profile], sides, colour, cap=cap)


def dome_profile(radius: float, steps: int = 7, rise: float = 1.0) -> list:
    return [(radius * rise * math.sin(t), radius * math.cos(t)) for t in np.linspace(0.0, math.pi / 2 * 0.97, steps)]


def roundness(poly: Polygon) -> float:
    """1 para un círculo; un cuadrado da 0,79 y un rectángulo de 2:1, 0,7."""
    return 4 * math.pi * poly.area / max(1e-6, poly.exterior.length) ** 2


def revolved_roof(mesh: MeshBuilder, poly: Polygon, eave: float, rise: float, shape: str, colour) -> None:
    """Cúpula o bulbo como sólido de revolución sobre una planta redonda (una parte de edificio dibujada en OSM): sale
    liso y, el bulbo, ensanchado sobre su base como uno de verdad, en vez de facetado sobre la triangulación de la
    planta. Remata con un pináculo."""
    centre = np.asarray(poly.centroid.coords[0])
    r = math.sqrt(poly.area / math.pi)
    if shape == "onion":
        raw = onion_profile(r)
        scale = rise / raw[-1][0]
        profile = [(dz * scale, rad) for dz, rad in raw]
    else:
        profile = dome_profile(r, 10, rise / max(r, 1e-6))
    lathe(mesh, centre, eave, profile, 24, colour)
    tip = eave + profile[-1][0]
    lathe(mesh, centre, tip - 0.05, [(0.0, max(0.08, r * 0.05)), (max(0.6, r * 0.25), 0.02)], 8, colour * 0.8)


def onion_profile(radius: float) -> list:
    """Bulbo: se ensancha sobre su base, se cierra y termina en punta."""
    return [(0.0, 0.82 * radius), (0.25 * radius, 1.08 * radius), (0.55 * radius, 1.12 * radius), (0.85 * radius, 0.9 * radius),
            (1.15 * radius, 0.5 * radius), (1.4 * radius, 0.2 * radius), (1.6 * radius, 0.04 * radius)]  # fmt: skip


def cross(mesh: MeshBuilder, centre, z: float, size: float, colour, axis=(1.0, 0.0)) -> None:
    """Cruz sobre una punta: palo vertical y travesaño."""
    t = max(0.05, size * 0.09)
    a = np.asarray(axis, dtype=float)
    from .layers import add_oriented_box

    add_oriented_box(mesh, centre, a, t, t, z, z + size, colour)
    add_oriented_box(mesh, np.asarray(centre) + 0.0, a, size * 0.33, t, z + size * 0.58, z + size * 0.58 + 2 * t, colour)


def crescent(mesh: MeshBuilder, centre, z: float, size: float, colour, axis=(1.0, 0.0)) -> None:
    """Medialuna sobre un vástago, de cara a ``axis``."""
    a = np.asarray(axis, dtype=float)
    props.tube(mesh, [[centre[0], centre[1], z], [centre[0], centre[1], z + size * 0.55]], size * 0.05, 6, colour)
    props.tube(mesh, [[centre[0], centre[1], z + size * 0.55], [centre[0], centre[1], z + size * 0.6]], size * 0.11, 8, colour, cap=True)
    r = size * 0.32
    cz = z + size * 0.6 + r
    angles = np.linspace(math.radians(-140), math.radians(140), 9)
    path = [[centre[0] + a[0] * r * math.sin(t), centre[1] + a[1] * r * math.sin(t), cz - r * math.cos(t)] for t in angles]
    radii = [size * 0.02 + size * 0.07 * math.cos(t / 2) ** 4 for t in angles]
    props.tube(mesh, path, radii, 6, colour)


def facade_frame(poly: Polygon, front: int):
    """Frente del edificio: (centro del muro, normal hacia afuera, eje a lo largo del muro, medio ancho)."""
    c, la, sa, hl, hs = _rectangle_axes(poly)
    normal = la * front
    return c + normal * hl, normal, sa, hs


def front_sign(poly: Polygon, road_point=None) -> int:
    """De qué punta del eje largo está el frente: la más cercana a la calle; sin calle, la del poniente."""
    c, la, _, hl, _ = _rectangle_axes(poly)
    if road_point is not None:
        p = np.asarray(road_point, dtype=float)
        return 1 if np.linalg.norm(c + la * hl - p) <= np.linalg.norm(c - la * hl - p) else -1
    return 1 if la[0] < 0 else -1  # la entrada de una iglesia mira, por tradición, al poniente


def arch_opening(mesh: MeshBuilder, centre, normal, along, z0: float, width: float, height: float, colour, pointed: bool = False) -> None:
    """Vano oscuro con arco de medio punto (o apuntado) pegado al muro: un portal o una ventana."""
    n = np.asarray(normal, dtype=float)
    a = np.asarray(along, dtype=float)
    c = np.asarray(centre, dtype=float) + n * 0.06
    half = width / 2
    spring = z0 + max(0.1, height - half * (1.4 if pointed else 1.0))
    pts = [(-half, z0), (half, z0), (half, spring)]
    for t in np.linspace(0.0, math.pi, 9)[1:-1]:
        x = half * math.cos(t)
        y = spring + (half * math.sin(t) if not pointed else (height - spring) * (1 - abs(math.cos(t))) ** 0.7)
        pts.append((x, y))
    pts.append((-half, spring))
    verts = [[*(c + a * x), y] for x, y in pts]
    centre_v = [*(c + a * 0.0), (z0 + spring) / 2]
    verts.append(centre_v)
    k = len(pts)
    idx = [v for i in range(k) for v in (k, i, (i + 1) % k)]
    mesh.add(np.array(verts), np.array([n[0], n[1], 0.0], dtype=np.float32), idx, None, colour)


def disc(mesh: MeshBuilder, centre, normal, along, z: float, radius: float, colour, sides: int = 16) -> None:
    n = np.asarray(normal, dtype=float)
    a = np.asarray(along, dtype=float)
    c = np.asarray(centre, dtype=float) + n * 0.07
    pts = [[*(c + a * radius * math.cos(t)), z + radius * math.sin(t)] for t in np.linspace(0, 2 * math.pi, sides + 1)[:-1]]
    pts.append([*c, z])
    idx = [v for i in range(sides) for v in (sides, i, (i + 1) % sides)]
    mesh.add(np.array(pts), np.array([n[0], n[1], 0.0], dtype=np.float32), idx, None, colour)


def openings(mesh: MeshBuilder, poly: Polygon, z0: float, z1: float, colour, per_side: int = 2) -> None:
    """Vanos del campanario: arcos oscuros en cada cara de la torre, arriba."""
    ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)[:-1]
    for p, q in zip(ring, np.roll(ring, -1, axis=0)):
        d = q - p
        length = float(np.linalg.norm(d))
        if length < 1.0:
            continue
        along = d / length
        normal = np.array([along[1], -along[0]])
        w = length / (per_side * 2 + 1)
        for k in range(per_side):
            mid = p + along * (w * (2 * k + 1.5))
            arch_opening(mesh, mid, normal, along, z0, w, z1 - z0, colour)


def skirt(mesh: MeshBuilder, poly: Polygon, z_inner: float, reach: float, drop: float, colour, lift: float = 0.0) -> None:
    """Alero ancho alrededor del rectángulo del edificio, con las puntas levantadas (techos de Asia oriental)."""
    c, la, sa, hl, hs = _rectangle_axes(poly)
    inner = [c - la * hl - sa * hs, c + la * hl - sa * hs, c + la * hl + sa * hs, c - la * hl + sa * hs]
    outer = [c - la * (hl + reach) - sa * (hs + reach), c + la * (hl + reach) - sa * (hs + reach),
             c + la * (hl + reach) + sa * (hs + reach), c - la * (hl + reach) + sa * (hs + reach)]  # fmt: skip
    for k in range(4):
        j = (k + 1) % 4
        corners = [[*outer[k], z_inner - drop + lift], [*outer[j], z_inner - drop + lift], [*inner[j], z_inner], [*inner[k], z_inner]]
        # El borde baja hacia el centro del tramo y sube en las esquinas.
        mid_o = (outer[k] + outer[j]) / 2
        quad(mesh, [corners[0], [*mid_o, z_inner - drop], [*((inner[k] + inner[j]) / 2), z_inner], corners[3]], colour, both=True)
        quad(mesh, [[*mid_o, z_inner - drop], corners[1], corners[2], [*((inner[k] + inner[j]) / 2), z_inner]], colour, both=True)


def ledge(mesh: MeshBuilder, poly: Polygon, z: float, reach: float, depth: float, colour) -> None:
    """Cornisa: una losa que sobresale ``reach`` del muro, de ``depth`` de alto, con su cara de arriba en ``z``."""
    outer = poly.buffer(reach, join_style="mitre")
    if outer.is_empty or outer.geom_type != "Polygon":
        return
    verts, tri = triangulate(outer)
    if len(tri):
        mesh.add(np.column_stack([verts, np.full(len(verts), z + 0.02)]), UP, tri, None, colour)
    ring = np.asarray(shapely.geometry.polygon.orient(outer, 1.0).exterior.coords)
    for a, b in zip(ring[:-1], ring[1:]):
        quad(mesh, [[*a, z - depth], [*b, z - depth], [*b, z + 0.02], [*a, z + 0.02]], colour)


# ------------------------------------------------------------------------------------------ templos


def _tower_cap(p: Pieces, poly: Polygon, z: float, family: str | None, half: float, roof_colour, symbol: str | None, gold: bool) -> float:
    """Remate de un campanario según el estilo. Devuelve el alto de la punta."""
    c = np.asarray(poly.centroid.coords[0])
    flat_cap(p.solid, poly, z, roof_colour * 0.9)
    if family == "gothic":
        tip = z + half * 2 * 2.6
        lathe(p.solid, c, z, [(0.0, half * 1.02), (tip - z, 0.04)], 8, roof_colour)
        p.count("spires")
    elif family in ("baroque", "colonial", "neoclassical"):
        r = half * 0.85
        lathe(p.solid, c, z, [(0.0, r), (r * 0.5, r)], 12, STONE, cap=False)
        lathe(p.solid, c, z + r * 0.5, dome_profile(r, 7, 0.9), 12, roof_colour)
        lathe(p.solid, c, z + r * 1.35, [(0.0, r * 0.22), (r * 0.5, r * 0.22)], 8, STONE)
        tip = z + r * 1.85
        p.count("tower_domes")
    elif family == "byzantine" or gold:
        r = half * 0.8
        lathe(p.solid, c, z, [(0.0, r * 0.7), (r * 0.6, r * 0.7)], 12, STONE, cap=False)
        lathe(p.metal if gold else p.solid, c, z + r * 0.6, onion_profile(r * 0.75), 12, GOLD if gold else roof_colour)
        tip = z + r * 0.6 + r * 1.2
        p.count("onion_domes")
    elif family == "modern":
        tip = z
    else:  # románico o sin datos: pirámide de cuatro aguas
        tip = z + half * 2 * 1.3
        pyramid(p.solid, poly, z, tip, roof_colour)
        p.count("tower_pyramids")
    if symbol == "cross":
        cross(p.metal, c, tip, max(0.8, min(3.0, half * 0.5)), GOLD if gold else DARK * 2.2)
    return tip


def belfry(kind_: str, poly: Polygon, ref: float, top: float, family: str | None, tags: dict, colour, base: float | None = None) -> Pieces:
    """Lo que hace campanario (o minarete) a una torre que OSM ya dibuja como ``building:part`` alta y delgada.

    Una iglesia lleva vanos de campanario bajo la cornisa y el remate de su estilo (ver :func:`_tower_cap`); una mezquita,
    el balcón del almuecín y su remate con la medialuna. Si la parte ya trae ``roof:shape`` (aguja, cúpula), ese techo
    manda y solo se agregan los vanos. ``base``: dónde parte la torre (``min_height``), para no poner vanos bajo el techo
    del templo."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    half = float(min(hl, hs))
    span = top - (base if base is not None else ref)
    if half < 1.2 or span < 6.0:
        return p
    colour = np.asarray(colour, dtype=np.float32)
    roofed = tags.get("roof:shape", "flat") not in ("flat", "")
    tint = roof_tint(tags)
    roof_colour = tint if tint is not None else parse_colour(tags.get("roof:colour") or tags.get("roof:color"))
    if kind_ == "mosque":
        r = float(np.clip(half, 0.9, 3.0))
        zb = top - min(span * 0.18, 6.0)
        lathe(p.solid, c, zb, [(0.0, r * 0.95), (0.5, r * 1.6), (0.85, r * 1.6), (0.95, r * 0.95)], 12, STONE)
        lathe(p.trim, c, zb + 0.85, [(0.0, r * 1.58), (0.9, r * 1.58)], 12, STONE * 0.8, cap=False)
        p.count("minaret_balconies")
        if not roofed:
            cap_colour = np.asarray(roof_colour if roof_colour is not None else LEAD, dtype=np.float32)
            lathe(p.solid, c, top, [(0.0, r), (span * 0.12 + r, 0.05)], 12, cap_colour)
            crescent(p.metal, c, top + span * 0.12 + r, max(0.8, r * 0.8), GOLD, la)
        return p
    orthodox = kind_ == "orthodox"
    if roof_colour is None:
        roof_colour = COPPER if family == "baroque" else GOLD * 0.9 if orthodox else SLATE if family in ("gothic", None, "romanesque") else colour * 0.75
    roof_colour = np.asarray(roof_colour, dtype=np.float32)
    family = "byzantine" if orthodox and family != "modern" else family
    # Vanos del campanario: arcos oscuros en cada cara, bajo la cornisa.
    openings(p.trim, poly, top - min(6.0, span * 0.22, half * 2.0), top - 0.7, DARK, per_side=1 if half < 3.0 else 2)
    ledge(p.trim, poly, top, 0.35, 0.45, colour * 0.92)  # cornisa
    p.count("belfries")
    if not roofed:
        _tower_cap(p, poly, top + 0.05, family, half * 0.92, roof_colour, "cross", orthodox)
    return p


def _odd_plan_church(poly: Polygon, ref: float, top: float, family: str | None, tags: dict, road_point, total_height,
                     towers_in_osm: bool) -> Pieces:  # fmt: skip
    """Iglesia de planta que no es un rectángulo (circular, en abanico, en cruz muy abierta): sin nave que seguir, el
    campanario va en el contorno del lado de la calle, medio metido en el muro, mirando hacia afuera; sin calle, en el
    punto del contorno más lejano del centro hacia el poniente."""
    p = Pieces()
    if towers_in_osm:
        return p
    centre = np.asarray(poly.centroid.coords[0])
    ring = poly.exterior
    if road_point is not None:
        edge = np.asarray(ring.interpolate(ring.project(Point(*road_point))).coords[0])
    else:
        pts = np.asarray(ring.coords)
        edge = pts[np.argmax((centre[0] - pts[:, 0]) + 0.1 * np.linalg.norm(pts - centre, axis=1))]
    out = edge - centre
    if np.linalg.norm(out) < 1.0:
        return p
    out /= np.linalg.norm(out)
    half = float(np.clip(math.sqrt(poly.area) * 0.07, 2.2, 6.0))
    spot = edge - out * half * 0.5
    rise = float(np.clip(0.9 * (top - ref), 8.0, 45.0))
    body_top = top + rise * 0.85
    if total_height and total_height > (top - ref) + 10.0:
        body_top = ref + total_height * 0.85
    tower = square(spot, out, half)
    family = family or "modern"
    p.towers.append((tower, ref - 0.5, body_top))
    openings(p.trim, tower, body_top - min(5.0, half * 1.6), body_top - 0.6, DARK, per_side=1 if half < 3 else 2)
    tint = roof_tint(tags)
    _tower_cap(p, tower, body_top, family, half, np.asarray(tint if tint is not None else SLATE, dtype=np.float32), "cross", False)
    p.count("bell_towers")
    p.count("odd_plan")
    return p


def _tapered_belfry(p, spot, along, normal, half, ref, top, total):
    """Campanario moderno con aletas de hormigón y una vidriera vertical."""
    cross_h = min(6.0, total * 0.07)
    crown = ref + total - cross_h
    for sign in (-1, 1):
        # La base se abre sobre la nave y la sección se estrecha hasta la cruz.
        last = None
        for z, width in [(ref, 2.2), (top, 2.2), (top + 0.4 * (crown - top), 1.35), (crown, 0.75)]:
            outer = spot + along * sign * width * half
            inner = spot + along * sign * width * half * 0.52
            layer = [[*(q + normal * d * half), z] for q, d in ((outer, 1), (inner, 1), (inner, -1), (outer, -1))]
            if last:
                for j in range(4):
                    quad(p.solid, [last[j-1], last[j], layer[j], layer[j-1]], CONCRETE, both=True)
                quad(p.glass, [last[1], layer[1], layer[2], last[2]], DARK, both=True)
                for side in (-1, 1):
                    inset = normal * half * 0.82 * side
                    quad(p.glass, [[*(spot + inset), last[0][2]], [*(last_inner + inset), last[0][2]],
                                   [*(inner + inset), z], [*(spot + inset), z]], [0.12, 0.24, 0.32], both=True)
            last, last_inner = layer, inner
        quad(p.solid, last, CONCRETE, both=True)
    cross(p.metal, spot, crown, cross_h, DARK * 2.2, axis=along)
    p.count("bell_towers")


def nave_windows(poly, family, span):
    if family not in ("gothic", "romanesque") or span < 4.5 or poly.interiors:
        return False
    _, _, _, hl, hs = _rectangle_axes(poly)
    return hl >= 5 and hs >= 2.5 and poly.area >= .97 * (4*hl*hs)


def church(poly: Polygon, ref: float, eave: float, top: float, family: str | None, tags: dict, colour, orthodox: bool,
           road_point=None, total_height: float | None = None, night_glass=None, towers_in_osm: bool = False) -> Pieces:  # fmt: skip
    """Campanario(s), cúpula del crucero, portal y rosetón de una iglesia sin partes en OSM.

    ``towers_in_osm``: OSM ya dibuja la torre como parte: no se agrega otra."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    if hl < 5.0 or hs < 2.5:
        return p
    round_ = 4 * math.pi * poly.area / max(1.0, poly.exterior.length) ** 2 > 0.82  # círculo, octógono: sin eje de nave
    # Capillas y templos modernos sin evidencia de torre conservan su silueta.
    simple = tags.get("building") == "chapel" or family == "modern" or (not family and tags.get("building") == "church" and not orthodox)
    if tags.get("tower") == "no" or (simple and not tags.get("tower:height") and tags.get("tower") != "yes" and not total_height):
        towers_in_osm = True
    if round_ or poly.area / max(1.0, poly.minimum_rotated_rectangle.area) < 0.55:
        return _odd_plan_church(poly, ref, top, family, tags, road_point, total_height, towers_in_osm)
    front = front_sign(poly, road_point)
    direction = parse_length(tags.get("entrance:direction"))
    if direction is not None:
        angle = math.radians(direction)
        front = 1 if np.dot(la, [math.sin(angle), math.cos(angle)]) >= 0 else -1
    if family == "modern" and not towers_in_osm and total_height and total_height > 2.5 * (top - ref) and hs > 12:
        half = min(7.5, 0.23 * hs)
        _tapered_belfry(p, c + la * front * (hl - half), sa, la * front, half, ref, top, total_height)
        return p
    roof_colour = roof_tint(tags) if roof_tint(tags) is not None else parse_colour(tags.get("roof:colour") or tags.get("roof:color"))
    if roof_colour is None:
        roof_colour = COPPER if family == "baroque" else GOLD * 0.9 if orthodox else SLATE if family in ("gothic", None, "romanesque") else colour * 0.75
    roof_colour = np.asarray(roof_colour, dtype=np.float32)
    family = "byzantine" if orthodox and family not in ("modern",) else family
    building = tags.get("building", "")
    name = _plain(tags.get("name", ""))
    grand = building in ("cathedral", "basilica") or any(w in name for w in ("cathedral", "catedral", "cathédrale", "basilica", "basílica", "dom ", "duomo"))
    twin = grand and hs >= 2 * float(np.clip(hs * 0.3, 1.8, 4.5)) + 2.5 and family not in ("modern", "byzantine")
    half = float(np.clip(hs * (0.3 if twin else 0.4), 1.8, 4.5 if twin else 5.0))
    rise_over = float(np.clip(0.9 * (top - ref), 8.0, 45.0)) * (0.7 if family == "romanesque" else 1.0)
    body_top = top + rise_over * (0.55 if family == "gothic" else 0.85)
    if total_height and total_height > (top - ref) + 10.0:
        body_top = ref + total_height * (0.62 if family == "gothic" else 0.85)
    base_z = ref - 0.5
    spots = [c + la * front * (hl - half + 0.4)] if not twin else [c + la * front * (hl - half + 0.4) + sa * s * (hs - half + 0.3) for s in (-1, 1)]
    symbol = "cross"
    for spot in ([] if towers_in_osm else spots):
        tower = square(spot, la, half)
        p.towers.append((tower, base_z, body_top))
        openings(p.trim, tower, body_top - min(5.0, half * 1.6), body_top - 0.6, DARK, per_side=1 if half < 3 else 2)
        _tower_cap(p, tower, body_top, family, half, roof_colour, symbol, orthodox)
        p.count("bell_towers")
    # Cúpula sobre el crucero en las iglesias barrocas, neoclásicas, bizantinas y ortodoxas grandes.
    if family in ("baroque", "neoclassical", "byzantine", "colonial") and hl >= 12.0:
        r = float(np.clip(0.72 * hs, 3.0, 16.0))
        centre = c - la * front * hl * 0.25
        drum_h = r * 0.55
        lathe(p.solid, centre, top - 0.5, [(0.0, r), (drum_h + 0.5, r)], 16, colour * 1.03, cap=False)
        for t in np.linspace(0, 2 * math.pi, 17)[:-1] + math.pi / 16:  # ventanas del tambor, al centro de cada cara
            normal = np.array([math.cos(t), math.sin(t)])
            arch_opening(p.trim, centre + normal * (r * math.cos(math.pi / 16) - 0.02), normal, np.array([-normal[1], normal[0]]), top + drum_h * 0.2,
                         min(1.2, r * 0.14), drum_h * 0.6, DARK)  # fmt: skip
        lathe(p.solid, centre, top + drum_h - 0.05, [(0.0, r * 1.04), (0.4, r * 1.04)], 16, STONE * 0.95)
        dome_top = top + drum_h + (r * 1.6 if orthodox else r * 0.95)
        if orthodox:
            lathe(p.metal, centre, top + drum_h, onion_profile(r), 16, GOLD)
            p.count("onion_domes")
        else:
            lathe(p.solid, centre, top + drum_h, dome_profile(r, 9, 0.95), 16, roof_colour)
            lathe(p.solid, centre, dome_top - 0.1, [(0.0, r * 0.18), (r * 0.45, r * 0.18)], 8, STONE)  # linterna
            dome_top += r * 0.45
            p.count("domes")
        cross(p.metal, centre, dome_top, max(1.0, min(3.0, r * 0.25)), GOLD if orthodox else DARK * 2.2)
    from .layers import add_oriented_box

    if family == "modern" and towers_in_osm and not p.towers and poly.area >= .98 * 4 * hl * hs:
        # El frente de vidrio queda dentro del ancho de la nave.
        wall, normal, along, half_w = facade_frame(poly, front)
        span = eave - ref
        if span > 4:
            width = half_w * .64
            add_oriented_box(p.glass, wall + normal*.09, along, width, .07,
                             ref, ref+.88*span, [.055, .14, .19])
            for x in np.linspace(-width, width, 9):
                add_oriented_box(p.trim, wall + normal*.26 + along*x, along, .075, .14, ref, ref+.9*span, STONE)
            add_oriented_box(p.solid, wall + normal*.85, along, width+.25, .85,
                             ref+3.1, ref+3.34, STONE, bottom=True)
            for sign in (-1, 1):
                for offset in np.linspace(-.8*hl, .8*hl, max(3, min(12, int(hl/1.65)))):
                    centre = c + sa*sign*(hs+.04) + la*offset
                    add_oriented_box(p.glass, centre, la, .47, .035, ref+.28*span, ref+.88*span, [.08,.21,.28])
                    add_oriented_box(p.trim, centre + la*.58, la, .12, .33, ref, eave, STONE)
            p.count("glazed_portals")
    # Portal y rosetón en el frente (en las iglesias de una torre, quedan en la cara de la torre).
    if family not in ("modern",):
        wall, normal, along, half_w = facade_frame(poly, front)
        if not twin and spots and not towers_in_osm:
            wall = spots[0] + la * front * half
            half_w = half
        span = eave - ref
        width = float(np.clip(half_w * 0.55, 1.6, 4.5))
        arch_opening(p.trim, wall + normal * .035, normal, along, ref, width, min(span * 0.42, width * 2.2), DARK, pointed=family == "gothic")
        arch_opening(p.trim, wall, normal, along, ref - 0.02, width + 0.8, min(span * 0.42, width * 2.2) + 0.5, STONE, pointed=family == "gothic")
        p.count("portals")
        if nave_windows(poly, family, span):
            offsets = np.linspace(-.6 * hl, .6 * hl, max(2, min(8, int(hl / 2.5))))
            gothic = family == "gothic"
            for sign in (-1, 1):
                face = sa * sign
                for offset in offsets:
                    mid = c + face * hs + la * offset
                    arch_opening(p.trim, mid, face, la, ref+span*.24, 1.93, span*.61, STONE, pointed=gothic)
                    arch_opening(p.glass, mid + face*.04, face, la, ref+span*.26, 1.53, span*.56, [.07,.14,.23], pointed=gothic)
                    if gothic:
                        add_oriented_box(p.trim, mid+face*.14, la, .065, .06, ref+span*.26, ref+span*.73, STONE)
                    p.count("nave_windows")
                for offset in (offsets[:-1]+offsets[1:])/2:
                    mid = c + face * hs + la * offset
                    for bottom, end, depth in ((0, .23, .75), (.23, .7, .5), (.7, .94, .29)):
                        add_oriented_box(p.solid, mid+face*depth/2, la, .32, depth/2,
                                         ref+bottom*span, ref+end*span, STONE if gothic else colour)
                    p.count("buttresses")
        if family == "romanesque" and towers_in_osm and half_w > 5 and span >= 4.5:
            for sign in (-1, 1):
                arch_opening(p.glass, wall+along*sign*half_w*.69, normal, along,
                             ref+.27*span, 1.18, span*.49, DARK)
        if family in ("gothic", "romanesque", None) and span >= 7.0:
            r = float(np.clip(half_w * 0.3, 0.8, 4.0))
            z = ref + span * 0.68
            disc(p.trim, wall, normal, along, z, r + 0.25, STONE)
            disc(night_glass if night_glass is not None else p.glass, wall + normal * 0.01, normal, along, z, r,
                 np.array([0.55, 0.25, 0.30], dtype=np.float32))  # fmt: skip
            if family == "gothic":
                for angle in np.linspace(0, 2 * math.pi, 9)[:-1]:
                    disc(p.trim, wall + normal*.05 + along*(.65*r*math.cos(angle)), normal,
                         along, z+.65*r*math.sin(angle), .19*r, SLATE, 8)
                disc(p.trim, wall + normal*.055, normal, along, z, .27*r, STONE)
                for sign in (-1, 1):
                    post = wall + along*sign*(half_w-.25)
                    add_oriented_box(p.solid, post + normal*.23, along, .23, .27,
                                     ref, eave, STONE)
                    if not twin and not towers_in_osm and hs-half > 2.6:
                        side = c + la*front*hl + sa*sign*(hs+half)/2
                        arch_opening(p.trim, side, normal, along, ref+.19*span, 1.85, .62*span, STONE, pointed=True)
                        arch_opening(p.glass, side+normal*.05, normal, along, ref+.21*span, 1.45, .57*span, [.08,.14,.23], pointed=True)
                p.count("tracery")
            p.count("rose_windows")
    p.roof_shape = "gabled"
    return p


def mosque(poly: Polygon, ref: float, eave: float, top: float, family: str | None, tags: dict, colour, country: str, seed: int,
           towers_in_osm: bool = False) -> Pieces:
    """Cúpula con tambor y minaretes."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    if hl < 3.0 or hs < 2.5:
        return p
    tagged = roof_tint(tags)
    if tagged is None:
        tagged = parse_colour(tags.get("roof:colour") or tags.get("roof:color"))
    dome_colour = np.asarray(tagged if tagged is not None else TURQUOISE if country in PERSIAN_LANDS else LEAD if country in OTTOMAN_LANDS else colour * 1.02,
                             dtype=np.float32)  # fmt: skip
    height = top - ref
    if poly.area >= 60.0:
        r = float(np.clip(0.8 * min(hl, hs), 2.5, 18.0))
        centre = np.asarray(poly.representative_point().coords[0]) if not poly.contains(Point(*c).buffer(r * 0.8)) else c
        drum = r * (0.25 if country in OTTOMAN_LANDS else 0.4)
        lathe(p.solid, centre, top - 0.3, [(0.0, r), (drum + 0.3, r)], 16, colour * 0.97, cap=False)
        for t in np.linspace(0, 2 * math.pi, 17)[:-1] + math.pi / 16:
            normal = np.array([math.cos(t), math.sin(t)])
            arch_opening(p.trim, centre + normal * (r * math.cos(math.pi / 16) - 0.02), normal, np.array([-normal[1], normal[0]]), top + drum * 0.2,
                         min(0.9, r * 0.12), drum * 0.6, DARK)  # fmt: skip
        lathe(p.solid, centre, top + drum - 0.05, [(0.0, r * 1.04), (0.35, r * 1.04)], 16, STONE * 0.95)  # cornisa entre tambor y cúpula
        pointed = country in PERSIAN_LANDS or country in HINDU_LANDS or country == "pk"
        profile = dome_profile(r, 9, 1.15 if pointed else 0.9)
        if pointed:
            profile += [(r * 1.15 + r * 0.25, r * 0.05)]
        lathe(p.solid, centre, top + drum, profile, 18, dome_colour)
        dome_top = top + drum + (r * 1.4 if pointed else r * 0.88)
        crescent(p.metal, centre, dome_top, max(1.2, min(3.5, r * 0.3)), GOLD, la)
        p.count("domes")
    n = 0 if towers_in_osm else 1 if poly.area < 350 else 2 if poly.area < 3000 else 4
    front = front_sign(poly)
    corners = [c + la * sx * hl + sa * sy * hs for sx, sy in ((front, -1), (front, 1), (-front, -1), (-front, 1))]
    r = float(np.clip(0.03 * math.sqrt(poly.area) + 0.6, 0.9, 2.6))
    tall = float(np.clip(max(1.9 * height, height + 12.0), 15.0, 80.0))
    ottoman = country in OTTOMAN_LANDS or family == "islamic" and "ottoman" in str(tags.get("building:architecture", ""))
    for k, corner in enumerate(corners[:n]):
        z0 = ref - 0.5
        shaft_top = ref + tall * 0.86
        lathe(p.solid, corner, z0, [(0.0, r * 1.2), (min(height, tall * 0.25), r * 1.2), (min(height, tall * 0.25) + 0.4, r), (shaft_top - z0, r * 0.9)],
              12, WHITE * 0.95 if colour.mean() > 0.6 else colour * 1.05, cap=False)  # fmt: skip
        for level in (0.62, 0.8) if tall > 45 else (0.72,):
            zb = ref + tall * level
            lathe(p.solid, corner, zb, [(0.0, r * 0.95), (0.5, r * 1.75), (0.85, r * 1.75), (0.95, r * 0.95)], 12, STONE)
            lathe(p.trim, corner, zb + 0.85, [(0.0, r * 1.72), (0.9, r * 1.72)], 12, STONE * 0.8, cap=False)  # baranda
            p.count("minaret_balconies")
        if ottoman:
            lathe(p.solid, corner, shaft_top, [(0.0, r * 0.95), (tall * 0.14, 0.05)], 12, LEAD)
            tip = shaft_top + tall * 0.14
        else:
            lathe(p.solid, corner, shaft_top, [(0.0, r * 0.95), (r * 0.6, r * 0.95)], 12, STONE, cap=False)
            lathe(p.solid, corner, shaft_top + r * 0.6, dome_profile(r * 0.95, 6, 1.1), 12, dome_colour)
            tip = shaft_top + r * 0.6 + r * 1.05
        crescent(p.metal, corner, tip, max(0.8, r * 0.8), GOLD, la)
        p.count("minarets")
    wall, normal, along, half_w = facade_frame(poly, front)
    width = float(np.clip(half_w * 0.6, 1.6, 6.0))
    arch_opening(p.trim, wall, normal, along, ref, width, min((eave - ref) * 0.75, width * 1.8), DARK, pointed=True)
    p.count("portals")
    p.roof_shape = "flat"
    return p


def east_asian(poly: Polygon, ref: float, eave: float, top: float, tags: dict, colour, pagoda: bool) -> Pieces:
    """Aleros anchos de puntas levantadas; en una pagoda, uno por piso y el remate."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    if hl < 2.0 or hs < 2.0:
        return p
    tagged = roof_tint(tags)
    if tagged is None:
        tagged = parse_colour(tags.get("roof:colour") or tags.get("roof:color"))
    tile = np.asarray(tagged if tagged is not None else TILE_GREY, dtype=np.float32)
    reach = float(np.clip(0.35 * hs, 1.0, 3.5))
    if pagoda:
        floors = int(np.clip(round((eave - ref) / 4.0), 2, 9))
        for k in range(1, floors + 1):
            z = ref + (eave - ref) * k / floors
            skirt(p.solid, poly, z, reach * (1.0 - 0.06 * k), reach * 0.45, tile, lift=reach * 0.35)
            p.count("temple_eaves")
        mast = max(4.0, (top - ref) * 0.25)
        lathe(p.metal, c, top, [(0.0, 0.18), (mast, 0.1)], 8, GOLD * 0.8)
        for k in range(9):  # los anillos del remate
            lathe(p.metal, c, top + mast * (0.2 + 0.07 * k), [(0.0, 0.7 - 0.05 * k), (0.12, 0.7 - 0.05 * k)], 10, GOLD * 0.8)
        p.count("pagoda_finials")
    else:
        skirt(p.solid, poly, eave, reach, reach * 0.4, tile, lift=reach * 0.35)
        p.count("temple_eaves")
        if poly.area >= 150.0 and eave - ref >= 6.0:
            skirt(p.solid, poly, ref + (eave - ref) * 0.5, reach * 0.8, reach * 0.35, tile, lift=reach * 0.3)
            p.count("temple_eaves")
    wall, normal, along, half_w = facade_frame(poly, front_sign(poly))
    p.roof_shape = "hipped"
    return p


def hindu(poly: Polygon, ref: float, top: float, colour) -> Pieces:
    """Torre curva sobre el santuario (shikhara), con su disco acanalado y el remate."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    rb = float(np.clip(0.75 * min(hl, hs), 2.0, 11.0))
    if rb < 2.0:
        return p
    centre = c - la * hl * 0.3 if hl > 1.6 * hs else c
    height = float(np.clip(2.4 * rb, 6.0, 55.0))
    fractions = [(0.0, 1.0), (0.25, 0.95), (0.5, 0.82), (0.72, 0.62), (0.88, 0.4), (1.0, 0.22)]
    shade = colour * 0.95
    lathe(p.solid, centre, top - 0.3, [(f * height + 0.3, rb * s) for f, s in fractions], 8, shade, cap=False)
    for k in range(1, 6):  # los pisos marcados de la torre
        z = top + height * k / 6.5
        lathe(p.trim, centre, z, [(0.0, rb * (1.02 - 0.12 * k)), (0.35, rb * (1.02 - 0.12 * k))], 8, shade * 0.85)
    z = top + height
    lathe(p.solid, centre, z, [(0.0, rb * 0.22), (0.2, rb * 0.42), (0.6, rb * 0.42), (0.8, rb * 0.15)], 16, shade)  # amalaka
    lathe(p.metal, centre, z + 0.8, [(0.0, rb * 0.08), (0.4, rb * 0.13), (0.9, 0.03)], 8, GOLD)
    p.count("shikharas")
    p.roof_shape = "flat"
    return p


# ------------------------------------------------------------------------------------- rascacielos


def setbacks(poly: Polygon, height: float, family: str | None, seed: int, share: float = 0.5) -> list[tuple[Polygon, float, float]]:
    """Retranqueos de una torre alta sin partes en OSM: [(planta, desde, hasta)] (altos sobre el suelo).

    Las torres art déco escalonan siempre; las demás, en la proporción ``share``. Solo plantas simples."""
    if height < 90.0 or poly.area < 500.0 or poly.area / max(1.0, poly.minimum_rotated_rectangle.area) < 0.7:
        return []
    if family != "art_deco" and _hash(seed, 211) >= share:
        return []
    steps = [0.55, 0.8] if family == "art_deco" or _hash(seed, 213) < 0.4 else [0.7]
    inset = float(np.clip(0.06 * math.sqrt(poly.area), 1.5, 5.0))
    # Base, escalones intermedios y la punta.
    tiers, z = [], 0.0
    current = poly
    for k, f in enumerate(steps + [1.0]):
        top = height * f
        tiers.append((current, z, top))
        z = top
        nxt = poly.buffer(-inset * (k + 1), join_style="mitre", mitre_limit=2.0).simplify(0.2)
        if nxt.is_empty or nxt.geom_type != "Polygon" or nxt.area < 0.3 * poly.area:
            tiers[-1] = (tiers[-1][0], tiers[-1][1], height)
            break
        current = nxt
    return tiers


def skyscraper_crown(poly: Polygon, ref: float, top: float, seed: int, family: str | None, total_height: float | None, night: bool) -> Pieces:
    """Remate de una torre: aguja (si Wikidata da un alto mayor que el del techo), antena o helipuerto, y de noche
    una franja de luz bajo la cornisa."""
    p = Pieces()
    c = np.asarray(poly.representative_point().coords[0])
    height = top - ref
    extra = (total_height - height) if total_height else 0.0
    pick = _hash(seed, 223)
    if extra >= 12.0:
        r = float(np.clip(math.sqrt(poly.area) * 0.08, 0.8, 4.0))
        lathe(p.metal, c, top, [(0.0, r), (extra * 0.35, r * 0.7), (extra, 0.06)], 8, STEEL)
        p.count("spires")
    elif height >= 150.0 and pick < 0.45:
        mast = float(np.clip(height * 0.18, 12.0, 60.0))
        lathe(p.metal, c, top, [(0.0, 0.6), (mast * 0.3, 0.45), (mast, 0.12)], 6, STEEL)
        lathe(p.metal, c, top + mast * 0.3, [(0.0, 1.4), (0.3, 1.4)], 8, STEEL * 0.8)
        p.count("antennas")
    elif family == "art_deco" and poly.area >= 200.0:
        r = float(np.clip(math.sqrt(poly.area) * 0.2, 2.0, 8.0))
        lathe(p.metal, c, top, [(0.0, r), (r * 0.8, r * 0.75), (r * 2.2, r * 0.25), (r * 3.5, 0.05)], 8, STEEL * 1.05)
        p.count("spires")
    elif poly.area >= 900.0 and height >= 80.0 and pick < 0.75:
        inner = poly.buffer(-3.0)
        r = min(10.0, float(shapely.distance(Point(*c), inner.boundary)) if not inner.is_empty and inner.contains(Point(*c)) else 0.0)
        if r >= 6.0:
            helipad(p.paint, c, top + 0.03, r)
            p.count("helipads")
    if night and height >= 60.0:
        ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)
        for a, b in zip(ring[:-1], ring[1:]):
            d = b - a
            length = float(np.linalg.norm(d))
            if length < 1.0:
                continue
            n = np.array([d[1], -d[0]]) / length
            quad(p.glass, [[*(a + n * 0.08), top - 2.4], [*(b + n * 0.08), top - 2.4], [*(b + n * 0.08), top - 0.9], [*(a + n * 0.08), top - 0.9]],
                 np.array([0.75, 0.85, 1.0], dtype=np.float32))  # fmt: skip
        p.count("crown_lights")
    return p


def helipad(mesh: MeshBuilder, centre, z: float, radius: float) -> None:
    """Círculo amarillo con una H blanca, pintado sobre el techo."""
    sides = 32
    for r_in, r_out, tone in ((radius - 0.6, radius - 0.2, np.array([0.95, 0.78, 0.12], dtype=np.float32)),):
        for t0, t1 in zip(np.linspace(0, 2 * math.pi, sides + 1)[:-1], np.linspace(0, 2 * math.pi, sides + 1)[1:]):
            pts = [[centre[0] + r * math.cos(t), centre[1] + r * math.sin(t), z] for r, t in ((r_in, t0), (r_out, t0), (r_out, t1), (r_in, t1))]
            mesh.add(pts, UP, [0, 1, 2, 0, 2, 3], None, tone)
    h = radius * 0.45
    w = radius * 0.3
    bar = max(0.35, radius * 0.09)
    for lo, hi in (((-w, -h), (-w + bar, h)), ((w - bar, -h), (w, h)), ((-w, -bar / 2), (w, bar / 2))):
        pts = [[centre[0] + lo[0], centre[1] + lo[1], z], [centre[0] + hi[0], centre[1] + lo[1], z], [centre[0] + hi[0], centre[1] + hi[1], z],
               [centre[0] + lo[0], centre[1] + hi[1], z]]  # fmt: skip
        mesh.add(pts, UP, [0, 1, 2, 0, 2, 3], None, WHITE)


# --------------------------------------------------------------------------------- centros comerciales


def _mall_fronts(p, ring, ref, top, tint):
    """Paneles ciegos sobre la vitrina, con juntas verticales y cornisa continua."""
    from .layers import add_oriented_box

    for a, b in zip(ring[:-1], ring[1:]):
        length = np.linalg.norm(b - a)
        if length < 32:
            continue
        axis = (b - a) / length
        out = np.array([axis[1], -axis[0]])
        mid = (a + b) / 2
        n = max(2, round(length / 14))
        width = length / n
        for i in range(n):
            c = a + axis * width * (i + 0.5) + out * 0.16
            add_oriented_box(p.solid, c, axis, width / 2 - 0.12, 0.22, ref + 5.2, top - 0.25,
                             (STEEL if tint is None else tint) * (0.84 if i % 4 == 0 else 1.18), bottom=True)
        add_oriented_box(p.trim, mid + out * 0.38, axis, length / 2, 0.55, top - 0.35, top + 0.32, DARK * 1.7, bottom=True)
        add_oriented_box(p.trim, mid + out * 0.38, axis, length / 2, 0.55, ref + 4.8, ref + 5.15, STEEL, bottom=True)
        p.count("mall_fronts")


def mall(poly: Polygon, ref: float, top: float, road_point, seed: int, skylights: bool = True, tint=None, grocery=False) -> Pieces:
    """Marquesina con acceso vidriado en el muro que da a la calle, claraboyas en el techo y bolardos."""
    p = Pieces()
    ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)
    if not grocery and poly.area >= 6000 and 7 <= top - ref <= 32:
        _mall_fronts(p, ring, ref, top, tint)
    best = None
    target = np.asarray(road_point, dtype=float) if road_point is not None else None
    for a, b in zip(ring[:-1], ring[1:]):
        d = b - a
        length = float(np.linalg.norm(d))
        if length < 14.0:
            continue
        mid = (a + b) / 2
        score = -np.linalg.norm(mid - target) if target is not None else length
        if best is None or score > best[0]:
            best = (score, mid, d / length, length)
    if best is not None and top - ref >= (4.0 if grocery else 6.0):
        _, mid, along, length = best
        normal = np.array([along[1], -along[0]])
        width = float(min(14.0, length * 0.5))
        depth = 2.5 if grocery else 4.0
        z = ref + (min(3.7, top - ref - 0.7) if grocery else 4.6)
        c = mid + normal * depth / 2
        from .layers import add_oriented_box

        add_oriented_box(p.solid, c, along, width / 2, depth / 2, z, z + 0.45, STEEL * 0.9, bottom=True)
        for s in (-1, 1):  # pilares
            post = mid + normal * (depth - 0.4) + along * s * (width / 2 - 0.4)
            add_oriented_box(p.solid, post, along, 0.18, 0.18, ref - 0.3, z, STEEL * 0.8)
        g0, g1 = mid - along * width * 0.4, mid + along * width * 0.4
        quad(p.glass, [[*(g0 + normal * 0.08), ref], [*(g1 + normal * 0.08), ref], [*(g1 + normal * 0.08), z - 0.1], [*(g0 + normal * 0.08), z - 0.1]],
             np.array([0.85, 0.82, 0.70], dtype=np.float32))  # fmt: skip
        if grocery:
            for offset in np.linspace(-width * .4, width * .4, 7):
                add_oriented_box(p.solid, mid + normal * .12 + along * offset, along, .05, .05, ref, z, DARK)
            p.count("entrances")
            return p
        for k in range(7):  # bolardos frente al acceso
            spot = mid + normal * (depth + 1.5) + along * (k - 3) * (width / 7)
            props.tube(p.trim, [[*spot, ref - 0.2], [*spot, ref + 0.9]], 0.11, 8, STEEL * 0.5, cap=True)
        p.count("entrances")
    c, la, sa, hl, hs = _rectangle_axes(poly)
    inner = poly.buffer(-6.0)
    if skylights and not inner.is_empty and hl >= 20.0 and hs >= 12.0:
        rows = max(1, min(4, int(hs / 12.0)))
        for k in range(rows):
            off = (k - (rows - 1) / 2) * (2 * hs / (rows + 1))
            a, b = c - la * (hl - 6.0) + sa * off, c + la * (hl - 6.0) + sa * off
            for t in np.arange(0.0, 1.0, 0.1):
                q0 = a + (b - a) * t
                q1 = a + (b - a) * min(1.0, t + 0.08)
                if not (inner.contains(Point(*q0)) and inner.contains(Point(*q1))):
                    continue
                mid = (q0 + q1) / 2
                seg = float(np.linalg.norm(q1 - q0)) / 2
                _glass_ridge(p.glass, mid, la, seg, 1.6, top, 1.0)
                p.count("skylights")
    return p


def market(poly: Polygon, ref: float, eave: float, top: float, tags: dict) -> Pieces:
    """Mercado cubierto: la nave de fierro lleva a lo largo de la cumbrera una linterna de vidrio (lucernario elevado)
    que da luz y ventila, con su propio techito; el techo es de zinc o cobre."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    if hl < 10.0 or hs < 7.0:
        return p
    tint = roof_tint(tags)
    if tint is None:
        tint = parse_colour(tags.get("roof:colour") or tags.get("roof:color"))
    metal = np.asarray(tint if tint is not None else ROOF_MATERIAL_TINT["zinc"], dtype=np.float32)
    half_w = float(np.clip(hs * 0.22, 1.5, 6.0))
    rise = top - eave
    # A lo largo de la cumbrera; en un techo a cuatro aguas, sin pasar de donde empiezan los limatones.
    half_l = min(hl * 0.62, max(hl - hs, 0.0) + half_w) if rise > 0 else hl * 0.62
    z0 = top - rise * half_w / max(hs, 1e-6) - 0.3 if rise > 0 else top
    side_h = float(np.clip(hs * 0.12, 1.2, 3.5))
    from .layers import add_oriented_box

    if not poly.buffer(0.5).contains(square(c, la, half_l, half_w)):
        return p
    # Los muros vidriados de la linterna, con montantes de fierro.
    for s_ in (-1, 1):
        a, b = c - la * half_l + sa * s_ * half_w, c + la * half_l + sa * s_ * half_w
        quad(p.glass, [[*a, z0], [*b, z0], [*b, z0 + side_h], [*a, z0 + side_h]] if s_ < 0 else [[*b, z0], [*a, z0], [*a, z0 + side_h], [*b, z0 + side_h]],
             np.array([0.55, 0.62, 0.66], dtype=np.float32))  # fmt: skip
        for t in np.linspace(-half_l, half_l, max(3, int(half_l / 2.5)) + 1):
            add_oriented_box(p.trim, c + la * t + sa * s_ * half_w, la, 0.08, 0.08, z0, z0 + side_h, DARK * 2.5)
    for s_ in (-1, 1):  # testeros
        mid = c + la * s_ * half_l
        add_oriented_box(p.solid, mid, la, 0.1, half_w, z0, z0 + side_h, metal * 0.9)
    # Techito a dos aguas de la linterna, un poco más ancho.
    ridge = z0 + side_h + half_w * 0.45
    eaves = [c + la * sl * (half_l + 0.4) + sa * sw * (half_w + 0.6) for sl, sw in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    r0, r1 = c - la * (half_l + 0.4), c + la * (half_l + 0.4)
    zt = z0 + side_h
    quad(p.solid, [[*eaves[0], zt - 0.2], [*eaves[1], zt - 0.2], [*r1, ridge], [*r0, ridge]], metal, both=True)
    quad(p.solid, [[*eaves[2], zt - 0.2], [*eaves[3], zt - 0.2], [*r0, ridge], [*r1, ridge]], metal, both=True)
    p.count("roof_lanterns")
    p.roof_shape = "hipped"
    return p


CONCRETE = np.array([0.60, 0.60, 0.58], dtype=np.float32)
SEATS = np.array([0.42, 0.44, 0.48], dtype=np.float32)
STAND_RAKE = 0.5  # alto por metro de fondo de la gradería (unos 27°)


def stand_height(poly: Polygon) -> float:
    """Alto de una gradería sin dato en OSM: el fondo de la gradería (dos veces el área sobre el perímetro, en un
    anillo) por la pendiente normal de una tribuna."""
    perimeter = poly.exterior.length + sum(r.length for r in poly.interiors)
    depth = 2.0 * poly.area / max(perimeter, 1.0) if poly.interiors else math.sqrt(poly.area) * 0.5
    return float(np.clip(STAND_RAKE * depth, 6.0, 45.0))


def floodlight_count(tags: dict, stands_area: float) -> int:
    """Cuántas torres de iluminación: según ``capacity`` si OSM la trae, si no por el tamaño de las graderías."""
    count = str(tags.get("floodlights:count", ""))
    if count in ("4", "6", "8"):
        return int(count)
    try:
        capacity = float(str(tags.get("capacity", "")).replace(".", "").replace(",", "").split()[0])
    except (ValueError, IndexError):
        capacity = 0.0
    if capacity > 0:
        return 8 if capacity >= 40000 else 6 if capacity >= 15000 else 4
    return 8 if stands_area >= 20000 else 6 if stands_area >= 9000 else 4


def _terraces(mesh, poly, z_low, rise, seat):
    """Huellas y contrahuellas concéntricas si desde el centro se ven ambos bordes."""
    if len(poly.interiors) != 1:
        return False
    field = Polygon(poly.interiors[0])
    centre = np.array(field.centroid.coords[0])
    if not field.contains(field.centroid):
        return False
    edges = (poly.interiors[0], poly.exterior)
    # Conservar las esquinas: un muestreo angular uniforme recorta los vértices.
    offsets = np.vstack([np.asarray(edge.coords)[:-1] for edge in edges]) - centre
    angles = np.unique(np.r_[np.arctan2(offsets[:, 1], offsets[:, 0]), np.linspace(-np.pi, np.pi, 97)[:-1]])
    if len(angles) > 360:
        return False
    ends = centre + poly.length * np.column_stack([np.cos(angles), np.sin(angles)])
    rays = shapely.linestrings(np.stack([np.broadcast_to(centre, ends.shape), ends], axis=1))
    hits = [shapely.intersection(rays, edge) for edge in edges]
    if not all(np.all(shapely.get_type_id(h) == 0) and not shapely.is_empty(h).any() for h in hits):
        return False
    inner, outer = (shapely.get_coordinates(h) for h in hits)
    rows = int(np.clip(rise / 0.55, 4, min(40, 6400 // len(angles))))
    aisle = np.mod(angles + np.pi, np.pi / 8) < 0.035

    def strip(a, b, colour):
        points = np.stack([a, b, np.roll(b, -1, axis=0), np.roll(a, -1, axis=0)], axis=1)
        normals = np.cross(b - a, points[:, 3] - a)
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-9)
        idx = np.arange(len(a))[:, None] * 4 + [0, 1, 2, 0, 2, 3]
        mesh.add(points, np.repeat(normals, 4, axis=0), idx, None, np.repeat(colour, 4, axis=0))

    step = np.column_stack([inner, np.full(len(inner), z_low)])
    for i in range(1, rows + 1):
        at = inner + (outer - inner) * (i / rows)
        tread = np.column_stack([at, step[:, 2]])
        next_step = np.column_stack([at, np.full(len(inner), z_low + rise * i / rows)])
        colour = np.where((aisle | (i % 10 == 0))[:, None], CONCRETE * 0.62, seat)
        strip(step, tread, colour)
        strip(tread, next_step, colour * 0.62)
        step = next_step
    return True


def _stadium_gates(p, poly, ref, top):
    """Marcos de acceso y costillas de hormigón en los paños exteriores largos."""
    from .layers import add_oriented_box

    ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)
    for a, b in zip(ring[:-1], ring[1:]):
        length = float(np.linalg.norm(b - a))
        if length < 8:
            continue
        axis = (b - a) / length
        normal = np.array([axis[1], -axis[0]])
        count = max(1, round(length / 14))
        for i in range(count):
            front = a + axis * (i + 0.5) * length / count + normal * 0.12
            for sign in (-1, 1):
                add_oriented_box(p.solid, front + axis * 2.9 * sign, axis, 0.35, 0.48, ref - 0.3, top, CONCRETE)
            left, right = front - axis * 2.6, front + axis * 2.6
            z = min(top, ref + 3.8)
            quad(p.solid, [[*left, ref], [*right, ref], [*right, z], [*left, z]], DARK)
            add_oriented_box(p.solid, front, axis, 3.25, 0.75, z, z + 0.5, CONCRETE * 0.8, bottom=True)


def stadium(poly: Polygon, ref: float, top: float, tags: dict, pitch_edge=None, seats=None, lights: bool = True, details=None) -> Pieces:
    """Graderías: el techo del edificio se reemplaza por peldaños que suben desde la cancha hasta el borde de afuera.

    El borde bajo es el hueco del anillo (la cancha) o, en una tribuna suelta, ``pitch_edge`` (el borde de la cancha
    más cercana). Lleva muro bajo hacia la cancha, filas de asientos alternadas y torres de iluminación en las cuatro
    esquinas de la cancha. Sin borde bajo no hace nada (queda el bloque de siempre)."""
    p = Pieces()
    low = shapely.MultiLineString([list(r.coords) for r in poly.interiors]) if poly.interiors else pitch_edge
    if low is None or low.is_empty:
        return p
    from .layers import split_by_grid

    tagged = parse_colour(tags.get("seats:colour") or tags.get("seats:color"))
    seat = np.asarray(seats if seats is not None else tagged if tagged is not None else SEATS, dtype=np.float32)
    z_low = ref + 1.2
    rise = max(2.0, top - z_low)
    outer = poly.exterior
    if not poly.interiors:
        far = max(low.distance(Point(c)) for c in outer.coords)
    rows = max(3, int(rise / 0.45))
    cell = float(np.clip(math.sqrt(poly.area) / 40.0, 1.0, 3.0))
    if poly.interiors:
        _stadium_gates(p, poly, ref, top)
    if _terraces(p.solid, poly, z_low, rise, seat):
        p.count("stepped_rows")
    else:
        for piece in split_by_grid(poly, poly.bounds, cell):
            verts, idx = triangulate(piece)
            if not len(idx):
                continue
            pts = shapely.points(verts)
            d_in = shapely.distance(pts, low)
            if poly.interiors:
                t = d_in / np.maximum(d_in + shapely.distance(pts, outer), 1e-6)
            else:
                t = np.clip(d_in / max(far, 1e-6), 0.0, 1.0)
            z = z_low + rise * t
            pos = np.column_stack([verts, z])[np.asarray(idx).reshape(-1)]
            tri = pos.reshape(-1, 3, 3)
            normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            normal /= np.maximum(1e-9, np.linalg.norm(normal, axis=1, keepdims=True))
            normal[normal[:, 2] < 0] *= -1
            band = np.floor(np.clip((tri[:, :, 2].mean(axis=1) - z_low) / rise, 0, 0.999) * rows).astype(int)
            tone = np.where((band % 2 == 0)[:, None], seat, seat * 0.72)
            tone[band % 6 == 5] = CONCRETE * 0.9  # pasillo cada tantas filas
            p.solid.add(pos, np.repeat(normal, 3, axis=0), np.arange(len(pos)), None, np.repeat(tone, 3, axis=0))
    p.count("stands")
    # Muro bajo hacia la cancha.
    for line in getattr(low, "geoms", [low]):
        xy = np.asarray(line.coords)
        for a, b in zip(xy[:-1], xy[1:]):
            d = b - a
            n = float(np.linalg.norm(d))
            if n < 0.2:
                continue
            mid = (a + b) / 2
            normal = np.array([d[1], -d[0]]) / n
            if poly.contains(Point(*(mid + normal * 0.6))):
                normal = -normal
            corners = [[*a, ref - 0.5], [*b, ref - 0.5], [*b, z_low], [*a, z_low]]
            if np.dot(np.cross(np.subtract(corners[1], corners[0]), np.subtract(corners[3], corners[0]))[:2], normal) < 0:
                corners = [corners[1], corners[0], corners[3], corners[2]]
            quad(p.solid, corners, CONCRETE * 0.85)
    if details and details.apron is not None:
        apron = details.apron
        verts, idx = triangulate(apron)
        if len(idx):
            p.solid.add(np.column_stack([verts, np.full(len(verts), ref + 0.35)]), UP, idx, None, CONCRETE)
            edge = np.asarray(apron.exterior.coords)
            for a, b in zip(edge, edge[1:]):
                quad(p.solid, [[*a, ref - 0.5], [*b, ref - 0.5], [*b, ref + 0.35], [*a, ref + 0.35]], CONCRETE, both=True)
            p.count("aprons")
    # Techo sobre las graderías si OSM dice que están cubiertas (todas, o solo las de los costados largos).
    covered = str(tags.get("covered", "")).lower()
    sector = details.canopy if details else None
    if (covered in ("yes", "partial") or sector is not None) and poly.interiors:
        field_ = shapely.Polygon(poly.interiors[0])
        depth = poly.area / max(outer.length, 1e-6)
        canopy = poly.difference(field_.buffer(depth * 0.35))
        if sector is not None:
            canopy = canopy.intersection(sector)
        elif covered == "partial":
            rect = np.asarray(field_.minimum_rotated_rectangle.exterior.coords)[:4]
            sides = sorted(((rect[k], rect[(k + 1) % 4]) for k in range(4)), key=lambda e: -np.linalg.norm(e[1] - e[0]))
            a, b = sides[0]
            axis = (b - a) / max(np.linalg.norm(b - a), 1e-6)
            half = np.linalg.norm(b - a) / 2
            c0 = rect.mean(axis=0)
            far_ = np.array([-axis[1], axis[0]]) * 2000.0
            mask = shapely.Polygon([c0 - axis * half - far_, c0 + axis * half - far_, c0 + axis * half + far_, c0 - axis * half + far_])
            canopy = canopy.intersection(mask)
        z_roof = top + 5.0
        for g in getattr(canopy, "geoms", [canopy]):
            if g.geom_type != "Polygon" or g.area < 20.0:
                continue
            verts, idx = triangulate(g)
            if not len(idx):
                continue
            pos = np.column_stack([verts, np.full(len(verts), z_roof)])
            tri = np.asarray(idx).reshape(-1, 3)
            p.metal.add(pos, np.array([0.0, 0.0, 1.0]), tri.ravel(), None, STEEL * 1.1)
            p.metal.add(pos - [0, 0, 0.25], np.array([0.0, 0.0, -1.0]), tri[:, ::-1].ravel(), None, STEEL * 0.7)
            # Pilares en el borde de afuera, cada 12 m.
            ring = g.exterior
            for k in range(max(3, int(ring.length / 12.0))):
                q = ring.interpolate(k * ring.length / max(3, int(ring.length / 12.0)))
                if outer.distance(q) < 2.0:
                    props.tube(p.metal, [[q.x, q.y, top - 0.5], [q.x, q.y, z_roof]], 0.35, 6, STEEL * 0.8)
        p.count("stand_roofs")
    # Torres de iluminación alrededor de la cancha, sobre el borde de afuera: 4 en las esquinas; 6 u 8 en un estadio
    # grande (según su capacidad, o el tamaño de sus graderías), repartidas en los costados largos.
    if lights and poly.interiors:  # una tribuna suelta no lleva torres propias
        field_ = shapely.Polygon(poly.interiors[0])
        rect = np.asarray(field_.minimum_rotated_rectangle.exterior.coords)[:4]
        centre = rect.mean(axis=0)
        mast = float(max(top - ref + 16.0, 32.0))
        count = floodlight_count(tags, poly.area)
        spots_ = list(rect)
        if count > 4:
            long_edges = sorted(((rect[k], rect[(k + 1) % 4]) for k in range(4)), key=lambda e: -np.linalg.norm(e[1] - e[0]))[:2]
            fractions = (0.5,) if count == 6 else (1 / 3, 2 / 3)
            for a, b in long_edges:
                spots_ += [a + (b - a) * f for f in fractions]
        for corner in spots_:
            direction = corner - centre
            direction /= max(np.linalg.norm(direction), 1e-6)
            ray = shapely.LineString([centre, centre + direction * 2000.0])
            hit = ray.intersection(outer)
            if hit.is_empty:
                continue
            hits = [np.asarray(g.coords[0]) for g in getattr(hit, "geoms", [hit])]
            spot = max(hits, key=lambda h: np.linalg.norm(h - centre)) + direction * 2.5
            props.tube(p.metal, [[*spot, ref - 0.5], [*spot, ref + mast]], [0.9, 0.45], 8, STEEL * 0.8)
            head = spot - direction * 0.5
            facing = -direction
            side = np.array([-facing[1], facing[0]])
            z0, z1 = ref + mast - 0.5, ref + mast + 4.0
            back = [[*(head + side * 3.5), z0], [*(head - side * 3.5), z0], [*(head - side * 3.5), z1], [*(head + side * 3.5), z1]]
            quad(p.metal, back, STEEL * 0.6, both=True)
            front = [[*(head + facing * 0.15 - side * 3.3), z0 + 0.2], [*(head + facing * 0.15 + side * 3.3), z0 + 0.2],
                     [*(head + facing * 0.15 + side * 3.3), z1 - 0.2], [*(head + facing * 0.15 - side * 3.3), z1 - 0.2]]  # fmt: skip
            quad(p.glass, front, np.array([0.95, 0.95, 0.88], dtype=np.float32))
            p.count("floodlight_towers")
    p.roof_shape = "flat"
    return p


def rooftop_parking(tags: dict) -> bool:
    """¿El techo es estacionamiento? ``parking=rooftop`` en el edificio, o un estacionamiento de varios pisos."""
    return tags.get("parking") in ("rooftop", "roof") or "rooftop" in str(tags.get("parking:location", "")) \
        or (tags.get("amenity") == "parking" and tags.get("parking") == "multi-storey")


def roof_parking(p: Pieces, poly: Polygon, top: float) -> None:
    """Líneas blancas de estacionamiento pintadas en el techo plano, con borde libre para el pretil."""
    from .extras import parking_lines

    inner = poly.buffer(-2.5)
    if inner.is_empty or inner.geom_type != "Polygon":
        return
    white = np.array([0.93, 0.93, 0.9], dtype=np.float32)
    lines = parking_lines(inner)
    shapes = shapely.unary_union(lines) if lines else None
    if shapes is None or shapes.is_empty:
        return
    for part in getattr(shapes, "geoms", [shapes]):
        if part.geom_type != "Polygon":
            continue
        for tri in shapely.ops.triangulate(part):
            if not part.contains(tri.representative_point()):
                continue
            xy = np.asarray(tri.exterior.coords)[:3]
            p.paint.add(np.column_stack([xy, np.full(3, top + 0.04)]), UP, [0, 1, 2] if shapely.geometry.Polygon(xy).exterior.is_ccw else [0, 2, 1], None, white)
    p.count("roof_parking")


def _glass_ridge(mesh: MeshBuilder, centre, axis, half_len: float, half_w: float, z: float, rise: float) -> None:
    a = np.asarray(axis, dtype=float)
    b = np.array([-a[1], a[0]])
    c = np.asarray(centre, dtype=float)
    p0, p1 = c - a * half_len, c + a * half_len
    tone = np.array([0.55, 0.66, 0.72], dtype=np.float32)
    for s in (-1, 1):
        quad(mesh, [[*(p0 + b * s * half_w), z], [*(p1 + b * s * half_w), z], [*p1, z + rise], [*p0, z + rise]][:: 1 if s > 0 else -1], tone)


# ------------------------------------------------------------------------------------------- arcos


def arch(poly: Polygon, ref: float, top: float, colour) -> Pieces:
    """Arco de triunfo: dos pilares, el vano a lo ancho y el ático arriba (reemplaza al bloque)."""
    p = Pieces()
    c, la, sa, hl, hs = _rectangle_axes(poly)
    height = top - ref
    if hl < 2.0 or hs < 1.0 or height < 4.0:
        return p
    from .layers import add_oriented_box

    shade = np.asarray(colour, dtype=np.float32)
    opening = float(np.clip(hl * 0.6, 1.5, 16.0))
    pier = (2 * hl - opening) / 2
    spring = ref + height * 0.48
    crown = spring + opening / 2
    for s in (-1, 1):
        add_oriented_box(p.solid, c + la * s * (opening / 2 + pier / 2), la, pier / 2, hs, ref - 0.5, crown, shade)
    # Bóveda: fajas que siguen el medio punto.
    steps = 10
    for k in range(steps):
        t0, t1 = math.pi * k / steps, math.pi * (k + 1) / steps
        x0, x1 = math.cos(t0) * opening / 2, math.cos(t1) * opening / 2
        z0, z1 = spring + math.sin(t0) * opening / 2, spring + math.sin(t1) * opening / 2
        for s in (-1, 1):  # caras del frente y del fondo, entre el arco y la línea de la clave
            face = [[*(c + la * x0 + sa * s * hs), z0], [*(c + la * x1 + sa * s * hs), z1], [*(c + la * x1 + sa * s * hs), crown], [*(c + la * x0 + sa * s * hs), crown]]
            quad(p.solid, face[:: 1 if s > 0 else -1], shade)
        quad(p.solid, [[*(c + la * x0 - sa * hs), z0], [*(c + la * x0 + sa * hs), z0], [*(c + la * x1 + sa * hs), z1], [*(c + la * x1 - sa * hs), z1]], shade * 0.8)
    add_oriented_box(p.solid, c, la, hl, hs, crown, top - height * 0.06, shade)
    add_oriented_box(p.solid, c, la, hl + 0.4, hs + 0.4, top - height * 0.06, top - height * 0.06 + 0.5, shade * 1.05)  # cornisa
    add_oriented_box(p.solid, c, la, hl - 0.2, hs - 0.2, top - height * 0.06 + 0.5, top, shade)  # ático
    p.count("arches")
    return p


# ---------------------------------------------------------------------------------------- en conjunto


def decorate(kind_: str, poly: Polygon, ref: float, eave: float, top: float, tags: dict, colour, *, family=None, country: str = "",
             seed: int = 0, road_point=None, total_height: float | None = None, night: bool = False,
             towers_in_osm: bool = False) -> Pieces:  # fmt: skip
    """Las piezas de un edificio icónico de tipo ``kind_`` (ver :func:`kind`). ``towers_in_osm``: el templo ya tiene en
    OSM una parte alta y delgada (campanario, minarete), así que no se le agrega una."""
    colour = np.asarray(colour, dtype=np.float32)
    if kind_ in ("church", "orthodox"):
        return church(poly, ref, eave, top, family, tags, colour, kind_ == "orthodox", road_point, total_height, towers_in_osm=towers_in_osm)
    if kind_ == "mosque":
        return mosque(poly, ref, eave, top, family, tags, colour, country, seed, towers_in_osm)
    if kind_ in ("east_asian", "pagoda"):
        return east_asian(poly, ref, eave, top, tags, colour, kind_ == "pagoda")
    if kind_ == "hindu":
        return hindu(poly, ref, top, colour)
    if kind_ == "skyscraper":
        return skyscraper_crown(poly, ref, top, seed, family, total_height, night)
    if kind_ == "supermarket":
        return mall(poly, ref, eave, road_point, seed, skylights=False, grocery=True)
    if kind_ == "mall":
        parked = rooftop_parking(tags)
        p = mall(poly, ref, top, road_point, seed, skylights=not parked, tint=parse_colour(tags.get("building:colour")))
        if parked:
            roof_parking(p, poly, top)
        return p
    if kind_ == "market":
        return market(poly, ref, eave, top, tags)
    if kind_ == "synagogue":
        p = Pieces()
        wall, normal, along, half_w = facade_frame(poly, front_sign(poly, road_point))
        width = float(np.clip(half_w * 0.5, 1.4, 4.0))
        arch_opening(p.trim, wall, normal, along, ref, width, min((eave - ref) * 0.5, width * 2.0), DARK)
        p.count("portals")
        return p
    if kind_ == "arch":
        return arch(poly, ref, top, colour)
    return Pieces()


def civic(kind, poly, ref, top, street, free):
    """Procedural details. Never infer a forecourt from the shop building."""
    from .layers import add_oriented_box

    p = Pieces()
    if poly.interiors or poly.area < 70 or top - ref < 3.8:
        return p
    if kind == "fuel":
        if (
            poly.area < 0.95 * poly.minimum_rotated_rectangle.area
            or not 4 <= top - ref <= 9
        ):
            return p
        centre, along, _, half, span = _rectangle_axes(poly)
        if span < 3 or half < 5:
            return p
        for sign in (-1, 1):
            mid = centre + along * half * sign * 0.46
            add_oriented_box(p.solid, mid, along, 1.65, 0.62, ref, ref + 0.16, CONCRETE)
            add_oriented_box(p.solid, mid, along, 0.24, 0.24, ref + 0.16, top - 0.12, STEEL)
            for offset in (-1, 1):
                pump = mid + along * offset
                add_oriented_box(
                    p.solid, pump, along, 0.39, 0.32, ref + 0.16, ref + 1.75, STEEL
                )
                add_oriented_box(
                    p.trim, pump, along, 0.31, 0.34, ref + 1.05, ref + 1.49, DARK
                )
                p.count("fuel_pumps")
        return p
    if street is None or kind not in ("school", "hospital"):
        return p
    hospital = kind == "hospital"
    depth, half = (5.0, 5.0) if hospital else (2.4, 3.6)
    ring = np.asarray(shapely.geometry.polygon.orient(poly, 1.0).exterior.coords)
    faces = []
    for a, b in zip(ring, ring[1:]):
        length = np.linalg.norm(b - a)
        if length < 2 * half + 1:
            continue
        along = (b - a) / length
        normal = np.array([along[1], -along[0]])
        mid = (a + b) / 2
        if np.dot(street - mid, normal) <= 0:
            continue
        if not all(
            free(*(mid + along * u + normal * v))
            for u in (-half, 0, half)
            for v in (0.25, depth * 0.5, depth)
        ):
            continue
        faces.append((np.linalg.norm(street - mid), mid, along, normal))
    if not faces:
        return p
    _, mid, along, normal = min(faces, key=lambda f: f[0])
    high = min(top - 0.42, ref + (4.1 if hospital else 3.1))
    if hospital and high - ref < 3.9:
        return p
    tint = np.array(
        [0.12, 0.46, 0.55] if hospital else [0.95, 0.52, 0.12], dtype=np.float32
    )
    add_oriented_box(
        p.solid,
        mid + normal * depth / 2,
        along,
        half,
        depth / 2,
        high,
        high + 0.32,
        tint,
        bottom=True,
    )
    for sign in (-1, 1):
        post = mid + normal * (depth - 0.25) + along * sign * (half - 0.3)
        add_oriented_box(p.solid, post, along, 0.13, 0.13, ref, high, STEEL)
    add_oriented_box(
        p.glass, mid + normal * 0.09, along, half * 0.55, 0.075, ref, ref + 2.7, DARK
    )
    for offset in np.linspace(-half * 0.55, half * 0.55, 5):
        add_oriented_box(
            p.trim,
            mid + normal * 0.18 + along * offset,
            along,
            0.045,
            0.035,
            ref,
            ref + 2.7,
            STEEL,
        )
    p.count("covered_dropoff" if hospital else "school_entrance")
    return p


def recessed_tower(poly: Polygon, base: float, ground: float, top: float, tags: dict) -> Pieces | None:
    """Torre de hormigón con terrazas profundas. Se activa solo con una regla local explícita.

    El rectángulo orientado de la parte central fija los ejes. Se conservan
    los anexos y voladizos cartografiados como partes independientes.
    """
    if tags.get("mapgen:form") != "recessed_tower" or poly.interiors or top - ground < 18:
        return None
    rect = poly.minimum_rotated_rectangle
    if rect.area < 1 or poly.area < .97 * rect.area:
        return None
    edges = np.diff(np.array(rect.exterior.coords), axis=0)
    u = max(edges, key=lambda edge: edge[0])
    width = np.linalg.norm(u)
    depth = rect.area / width
    if min(width, depth) < 16 or max(width, depth) > 80:
        return None
    x, y = u / width
    rot = np.array([[x, y, 0], [-y, x, 0], [0, 0, 1]])
    origin = np.array([rect.centroid.x, rect.centroid.y, ground])
    pieces = Pieces()
    concrete = np.array([0.47, 0.435, 0.39])
    r = width / 2
    h = top - ground
    shell, glass = MeshBuilder(), MeshBuilder()
    d = width * .144
    inner = r - d
    props.box_mesh(shell, (-inner, -inner, base - ground), (inner, inner, h), concrete)
    # Cuatro machones de esquina. Las franjas entre ellos dejan un vano por terraza.
    for x in (-r, inner):
        for y in (-r, inner):
            props.box_mesh(shell, (x, y, base - ground), (x + d, y + d, h), concrete)
    for side in range(4):
        wall, windows = MeshBuilder(), MeshBuilder()
        # Coordenadas en el plano local de la cara, de abajo hacia arriba.
        spans = [(-.60, -.06), (.11, .66), (-.48, -.20)]
        if side % 2:
            spans = [(-.29, .15), (-.66, -.27), (.30, .55)]
        if side >= 2:
            spans = [(-b, -a) for a, b in spans]
        bottom = base - ground
        for (left, right), (lo, hi) in zip(spans, ((.09, .32), (.38, .65), (.67, 1.0))):
            x0, x1, z0, z1 = left * r, right * r, lo * h, hi * h
            props.box_mesh(wall, (-inner, -r, bottom), (inner, -inner, z0), concrete * .94)
            props.box_mesh(wall, (-inner, -r, z0), (x0, -inner, z1), concrete)
            props.box_mesh(wall, (x1, -r, z0), (inner, -inner, z1), concrete)
            bottom = z1
            # Paño acristalado al fondo, losas y pasamanos visibles a contraluz.
            props.box_mesh(windows, (x0, -inner-.08, z0), (x1, -inner, z1), [.044, .075, .10])
            for j in range(1, 5):
                x = x0 + (x1 - x0) * j / 5
                props.box_mesh(wall, (x-.045, -inner-.16, z0), (x+.045, -inner-.08, z1), [.10]*3)
            for j in (1, 2):
                z = z0 + (z1-z0)*j/3
                props.box_mesh(wall, (x0, -inner-.27, z), (x1, -inner-.08, z+.22), concrete*.52)
            props.box_mesh(wall, (x0, -r+.20, z0+.98), (x1, -r+.30, z0+1.06), [.095]*3)
            for x in np.linspace(x0+.1, x1-.1, 5):
                props.box_mesh(wall, (x-.03, -r+.22, z0), (x+.03, -r+.28, z0+.98), [.095]*3)
        turn = np.linalg.matrix_power(np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]]), side)
        for src, dst in ((wall, shell), (windows, glass)):
            pos, normals, uv, colours, idx = src.arrays()
            dst.add(pos @ turn, normals @ turn, idx, uv, colours)
    for src, dst in ((shell, pieces.solid), (glass, pieces.glass)):
        pos, normals, uv, colours, idx = src.arrays()
        pos[:, 1] *= depth / width
        dst.add(pos @ rot + origin, normals @ rot, idx, uv, colours)
    pieces.counts["recessed_terraces"] = 12
    return pieces


def concrete_volume(poly: Polygon, base: float, top: float) -> Pieces:
    """Anexo o voladizo macizo. El intradós también se ve desde la vía."""
    from .layers import add_blind_wall

    pieces = Pieces()
    colour = np.array([0.47, 0.435, 0.39])
    outline = shapely.orient_polygons(poly)
    xy, idx = triangulate(outline)
    pieces.solid.add(np.column_stack([xy, np.full(len(xy), top)]), UP, idx, None, colour)
    pieces.solid.add(np.column_stack([xy, np.full(len(xy), base)]), -UP, idx.reshape(-1, 3)[:, ::-1], None, colour)
    for ring in [outline.exterior, *outline.interiors]:
        points = np.array(ring.coords)
        for p, q in zip(points, points[1:]):
            add_blind_wall(pieces.solid, p, q, base, top, colour)
    pieces.counts["concrete_volumes"] = 1
    return pieces
