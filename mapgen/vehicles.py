"""Vehículos: modelos procedurales bien proporcionados y la mezcla del parque según la calle, la zona y el país.

Modelos (miran hacia +x, con el suelo en z = 0 y el lado derecho del conductor en -y):

* autos: sedán, hatchback, SUV, pickup y taxi (un sedán con los colores del taxi del país y su letrero);
* furgón, camión liviano de caja (cabina sobre el motor) y bus urbano de 12 m con puertas al lado de la vereda;
* moto con su conductor.

Cada uno lleva ruedas con llanta dentro de un pasarrueda (la carrocería se corta en trapecio sobre cada eje y
detrás queda un fondo oscuro), parabrisas y ventanas oscuras en un material aparte (``glass``, brillante),
faros, focos traseros, parachoques y espejos. Las mallas son pocas y compartidas: cada combinación de tipo y
color es un solo modelo que se copia (instancias), y con ``detail = "low"`` sale una versión más liviana.

La mezcla es una regla general (``vehicles`` en las reglas): una proporción base por tipo, multiplicadores por
tipo de vía (más taxis en avenidas, menos en pasajes) y por zona de OSM (``landuse`` comercial, de tiendas o
industrial: más furgones, camiones y pickups), y la proporción propia de cada país donde se conoce (más pickups
en Estados Unidos, más motos en el sudeste asiático). Los colores siguen el parque real: la mayoría blanco,
negro, gris y plata, y pocos colores vivos. Todo es determinista: la misma clave da siempre el mismo vehículo.
"""

from __future__ import annotations

import math
import zlib

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from .gltf import MeshBuilder

CAR_KINDS = ("sedan", "hatch", "suv", "pickup", "van", "moto", "taxi")  # los que entran en la mezcla de autos
KINDS = CAR_KINDS + ("bus", "truck")

# Largo y ancho de la carrocería (sin espejos) de cada tipo, en metros; y su alto total.
SIZES = {"sedan": (4.6, 1.8), "hatch": (4.05, 1.76), "suv": (4.65, 1.86), "pickup": (5.15, 1.88), "taxi": (4.6, 1.8),
         "van": (5.0, 2.0), "truck": (6.8, 2.2), "bus": (12.0, 2.55), "moto": (2.1, 0.8)}  # fmt: skip
HEIGHTS = {"sedan": 1.48, "hatch": 1.51, "suv": 1.75, "pickup": 1.83, "taxi": 1.68, "van": 2.4, "truck": 3.35, "bus": 3.36, "moto": 1.72}

# Pinturas del parque (color lineal, para COLOR_0) con su peso: cerca de lo que muestran los registros de autos
# nuevos en casi todo el mundo (blanco un tercio, luego negro, gris y plata; azul y rojo pocos; el resto muy pocos).
PAINTS = (
    ("white", (0.80, 0.80, 0.78), 0.34),
    ("black", (0.018, 0.018, 0.022), 0.18),
    ("grey", (0.16, 0.17, 0.18), 0.16),
    ("silver", (0.48, 0.50, 0.52), 0.11),
    ("blue", (0.03, 0.07, 0.22), 0.08),
    ("red", (0.38, 0.02, 0.02), 0.07),
    ("beige", (0.36, 0.28, 0.18), 0.03),
    ("green", (0.04, 0.13, 0.06), 0.015),
    ("yellow", (0.75, 0.42, 0.02), 0.015),
)
# Cuánto cambia el peso de una pintura según el tipo: los furgones y camiones son casi todos blancos.
PAINT_BIAS = {"van": {"white": 4.0, "silver": 1.5, "black": 0.3, "beige": 0.3},
              "truck": {"white": 3.5, "blue": 2.0, "red": 1.5, "black": 0.3, "beige": 0.2},
              "pickup": {"white": 1.4, "red": 1.3, "black": 0.8},
              "moto": {"black": 2.0, "red": 2.5, "blue": 1.5, "white": 0.6, "beige": 0.2}}  # fmt: skip
BOX_COLOURS = ((0.85, 0.85, 0.83), (0.62, 0.63, 0.64), (0.78, 0.77, 0.72))  # caja de carga: blanca, gris, crema

# Estilos de taxi: nombre -> (carrocería, techo, letrero). El país elige uno en ``vehicles.taxi``.
TAXI_STYLES = (
    ("white", (0.80, 0.80, 0.78), (0.80, 0.80, 0.78), (0.95, 0.85, 0.40)),
    ("yellow", (0.85, 0.52, 0.02), (0.85, 0.52, 0.02), (0.92, 0.92, 0.90)),
    ("black_yellow", (0.018, 0.018, 0.022), (0.85, 0.55, 0.02), (0.90, 0.62, 0.05)),
    ("black", (0.018, 0.018, 0.022), (0.018, 0.018, 0.022), (0.95, 0.60, 0.10)),
    ("ivory", (0.70, 0.62, 0.44), (0.70, 0.62, 0.44), (0.95, 0.85, 0.30)),
    ("red", (0.45, 0.02, 0.02), (0.50, 0.50, 0.50), (0.92, 0.92, 0.90)),
    ("green", (0.03, 0.22, 0.06), (0.80, 0.80, 0.78), (0.92, 0.92, 0.90)),
    ("blue", (0.05, 0.16, 0.45), (0.80, 0.80, 0.78), (0.92, 0.92, 0.90)),
)
TAXI_NAMES = [name for name, *_ in TAXI_STYLES]

# Libreas de bus sin dato de OSM ni regla del país: (color principal, franja), en sRGB hexadecimal, con su peso.
BUS_LIVERIES = (("#f2f2ee", "#1f4e9c", 0.3), ("#f2f2ee", "#c8202a", 0.2), ("#2a62b0", "#f2f2ee", 0.12),
                ("#d8262e", "#f2f2ee", 0.1), ("#2e8a45", "#f2f2ee", 0.1), ("#f0b416", "#3a3a3a", 0.1), ("#e8702a", "#f2f2ee", 0.08))  # fmt: skip

GLASS = (0.025, 0.03, 0.038)
GLASS_DOOR = (0.015, 0.018, 0.022)
TYRE = (0.03, 0.03, 0.033)
RIM = (0.42, 0.43, 0.45)
TRIM = (0.04, 0.04, 0.045)  # parachoques, parrilla, chasis
WELL = (0.012, 0.012, 0.014)  # fondo del pasarrueda y bajos
HEADLIGHT = (0.92, 0.92, 0.86)
TAILLIGHT = (0.55, 0.02, 0.02)
SIGN_AMBER = (0.95, 0.55, 0.05)


def _hash(*values) -> float:
    """Sorteo fijo en [0, 1]. El CRC solo es lineal (dos claves que difieren en el último valor darían sorteos
    ligados, y el color seguiría al tipo): se mezcla con el finalizador de MurmurHash3."""
    h = zlib.crc32(":".join(str(v) for v in values).encode())
    h = ((h ^ (h >> 16)) * 0x85EBCA6B) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 0xC2B2AE35) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / 0xFFFFFF


def _srgb(hex_colour: str) -> tuple[float, float, float]:
    digits = hex_colour.lstrip("#")
    return tuple((int(digits[i : i + 2], 16) / 255.0) ** 2.2 for i in (0, 2, 4))


def normalize_colour(value: str | None) -> str | None:
    """Un ``colour`` de OSM (nombre o hexadecimal) como «#rrggbb», o ``None`` si no se entiende."""
    if not value:
        return None
    from .layers import NAMED_COLOURS

    text = NAMED_COLOURS.get(value.strip().lower(), value.strip().split(";")[0].strip()).lower()
    if text.startswith("#") and len(text) == 4:
        text = "#" + "".join(ch * 2 for ch in text[1:])
    if len(text) == 7 and text.startswith("#") and all(ch in "0123456789abcdef" for ch in text[1:]):
        return text
    return None


# ------------------------------------------------------------------ piezas


def _face(m: MeshBuilder, pts, normal, colour) -> None:
    """Polígono convexo plano (puntos 3D) mirando hacia ``normal``: se da vuelta si hace falta."""
    pts = np.asarray(pts, dtype=np.float64)
    normal = np.asarray(normal, dtype=np.float64)
    normal = normal / max(float(np.linalg.norm(normal)), 1e-9)
    if float(np.dot(np.cross(pts[1] - pts[0], pts[2] - pts[0]), normal)) < 0:
        pts = pts[::-1]
    m.add(pts, normal.astype(np.float32), [v for k in range(1, len(pts) - 1) for v in (0, k, k + 1)], None, colour)


def _prism(m: MeshBuilder, profile, y0: float, y1: float, colour, caps: bool = True) -> None:
    """Extruye un perfil convexo (x, z), antihorario, entre ``y0`` e ``y1`` (y1 > y0)."""
    pts = np.asarray(profile, dtype=np.float64)
    n = len(pts)
    if caps:
        _face(m, [(x, y0, z) for x, z in pts], (0, -1, 0), colour)
        _face(m, [(x, y1, z) for x, z in pts], (0, 1, 0), colour)
    for k in range(n):
        a, b = pts[k], pts[(k + 1) % n]
        if math.hypot(*(b - a)) < 1e-6:
            continue
        normal = np.array([b[1] - a[1], 0.0, -(b[0] - a[0])], dtype=np.float32)
        normal /= max(float(np.linalg.norm(normal)), 1e-9)
        m.add([[a[0], y1, a[1]], [a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y1, b[1]]], normal, [0, 2, 1, 0, 3, 2], None, colour)


def _box(m: MeshBuilder, x0, x1, y0, y1, z0, z1, colour) -> None:
    _prism(m, [(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1, colour)


def _side(m: MeshBuilder, poly_xz, y: float, side: int, colour) -> None:
    """Panel plano en el costado (ventana, puerta, franja), a la altura ``y`` y mirando hacia ``side`` (±1)."""
    _face(m, [(x, y, z) for x, z in poly_xz], (0, side, 0), colour)


def _end(m: MeshBuilder, x: float, y0, y1, z0, z1, facing: int, colour) -> None:
    """Panel plano en el frente (``facing`` = 1) o en la cola (-1): faros, parabrisas, letreros."""
    _face(m, [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], (facing, 0, 0), colour)


def _edge_panel(m: MeshBuilder, a, b, t0, t1, y0, y1, colour, lift: float = 0.006) -> None:
    """Panel sobre la arista ``a``-``b`` de un perfil antihorario (parabrisas inclinado), apenas por fuera."""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    d = b - a
    n = np.array([d[1], -d[0]]) / max(float(np.hypot(*d)), 1e-9)
    p0, p1 = a + d * t0 + n * lift, a + d * t1 + n * lift
    _face(m, [(p0[0], y0, p0[1]), (p1[0], y0, p1[1]), (p1[0], y1, p1[1]), (p0[0], y1, p0[1])], (n[0], 0, n[1]), colour)


def _wheel(m: MeshBuilder, x: float, y_out: float, side: int, radius: float, width: float, low: bool, both: bool = False) -> None:
    """Rueda (cilindro de 8 lados, 6 en la versión liviana) con la cara de afuera en ``y_out``; llanta clara.
    La cara de adentro solo con ``both`` (en un auto no se ve)."""
    sides = 6 if low else 8
    angles = np.arange(sides) * 2 * math.pi / sides + (math.pi / sides if sides % 4 == 0 else 0.0)
    centre = radius * math.cos(math.pi / sides)  # con un lado plano abajo, apoyado en el suelo
    ring = [(x + radius * math.cos(a), centre + radius * math.sin(a)) for a in angles]
    y_in = y_out - side * width
    lo, hi = sorted((y_in, y_out))
    _prism(m, ring, lo, hi, TYRE, caps=False)
    _face(m, [(px, y_out, pz) for px, pz in ring], (0, side, 0), TYRE)
    if both:
        _face(m, [(px, y_in, pz) for px, pz in ring], (0, -side, 0), TYRE)
    if not low:
        hub = [(x + 0.62 * radius * math.cos(a), centre + 0.62 * radius * math.sin(a)) for a in angles]
        _face(m, [(px, y_out + side * 0.006, pz) for px, pz in hub], (0, side, 0), RIM)


def _clip(profile, quad) -> list[tuple[float, float]]:
    """Intersección de dos polígonos convexos (x, z), antihoraria y sin el punto repetido."""
    part = Polygon(profile).intersection(Polygon(quad))
    if part.is_empty or part.geom_type != "Polygon" or part.area < 1e-4:
        return []
    part = orient(shapely.simplify(part, 1e-5), 1.0)
    return [(float(x), float(z)) for x, z in list(part.exterior.coords)[:-1]]


def _arched_body(m: MeshBuilder, profile, y0: float, y1: float, colour, axles, radius: float, bottom: float) -> float:
    """Carrocería con pasarruedas: arriba de los arcos va entera; abajo, cortada en trapecio sobre cada eje.

    Detrás de cada arco queda un fondo oscuro. Devuelve la altura del arco."""
    top = 2.0 * radius + 0.07
    wide, narrow = radius + 0.08, radius * 0.62  # medio ancho del hueco abajo y arriba (forma de arco)
    upper = _clip(profile, [(-50, top), (50, top), (50, 50), (-50, 50)])
    if upper:
        _prism(m, upper, y0, y1, colour)
    cuts = sorted(axles)
    edges = [-50.0] + [c for a in cuts for c in (a, a)] + [50.0]
    for k in range(0, len(edges), 2):
        left, right = edges[k], edges[k + 1]
        lb, lt = (left, left) if k == 0 else (left + wide, left + narrow)
        rb, rt = (right, right) if k == len(edges) - 2 else (right - wide, right - narrow)
        piece = _clip(profile, [(lb, bottom - 1.0), (rb, bottom - 1.0), (rt, top), (lt, top)])
        if piece:
            _prism(m, piece, y0, y1, colour)
    xs = [x for x, _ in profile]
    lo, hi = min(xs), max(xs)
    _box(m, lo + 0.25, hi - 0.25, y0 + 0.2, y1 - 0.2, bottom, top - 0.02, WELL)
    return top


# ------------------------------------------------------------------ autos

# Forma -> (largo, ancho, alto de los bajos, radio de rueda, eje delantero, eje trasero, alto del capó adelante,
# x y alto del pie del parabrisas, alto de la cola, alto del techo, x del techo adelante y atrás, x del pie del
# vidrio trasero). Medidas típicas de cada segmento.
CAR_SPECS = {
    "sedan": (4.6, 1.8, 0.2, 0.32, 1.4, -1.32, 0.74, 0.95, 0.86, 0.9, 1.45, 0.2, -0.95, -1.55),
    "hatch": (4.05, 1.76, 0.2, 0.31, 1.27, -1.2, 0.76, 0.85, 0.88, 0.95, 1.48, 0.12, -1.6, -1.92),
    "suv": (4.65, 1.86, 0.28, 0.37, 1.4, -1.3, 0.98, 1.05, 1.05, 1.08, 1.72, 0.3, -2.02, -2.2),
    "pickup": (5.15, 1.88, 0.3, 0.38, 1.7, -1.5, 1.0, 1.2, 1.06, 1.08, 1.8, 0.62, -0.5, -0.6),
}
CAR_SPECS["taxi"] = CAR_SPECS["sedan"]


def car_profile(kind: str) -> list[tuple[float, float]]:
    """Silueta lateral (x, z) de la carrocería de un auto, hasta la línea de cintura; convexa y antihoraria."""
    length, _, bottom, _, _, _, hood, cowl_x, cowl_z, tail, *_ = CAR_SPECS[kind]
    h = length / 2
    return [(-h + 0.06, bottom), (h - 0.08, bottom), (h, bottom + 0.18), (h, hood - 0.1), (h - 0.2, hood), (cowl_x, cowl_z),
            (-h + 0.08, tail), (-h, tail - 0.18), (-h, bottom + 0.18)]  # fmt: skip


def car(kind: str, paint, roof=None, sign=None, detail: str = "full", curb_side: int = -1) -> dict:
    """Auto de calle: carrocería con pasarruedas, cabina de vidrio oscuro con techo y pilares, faros y ruedas."""
    if detail in ("high", "ultra"):
        from . import coachwork
        return coachwork.build(kind, paint, roof, sign, detail == "ultra", curb_side)
    length, width, bottom, radius, front, rear, hood, cowl_x, cowl_z, tail, top, roof_f, roof_r, glass_r = CAR_SPECS[kind]
    low = detail == "low"
    h, w = length / 2, width / 2
    m, glass = MeshBuilder(), MeshBuilder()
    profile = car_profile(kind)
    _arched_body(m, profile, -w, w, paint, (rear, front), radius, bottom)

    def belt(x: float) -> float:
        return cowl_z + (tail - cowl_z) * (cowl_x - x) / (cowl_x + h - 0.08)

    inset = 0.13
    _prism(glass, [(glass_r, belt(glass_r) - 0.03), (cowl_x + 0.02, cowl_z - 0.03), (roof_f, top), (roof_r, top)], -w + inset, w - inset, GLASS)
    _prism(m, [(roof_r - 0.04, top - 0.03), (roof_f + 0.04, top - 0.03), (roof_f, top + 0.03), (roof_r, top + 0.03)],
           -w + inset - 0.02, w - inset + 0.02, roof or paint)  # fmt: skip
    # Faros, focos traseros y parrilla: paneles sobre el frente y la cola.
    for s in (-1, 1):
        y_a, y_b = sorted((s * (w - 0.1), s * (w - 0.42)))
        _end(glass, h + 0.004, y_a, y_b, hood - 0.25, hood - 0.12, 1, HEADLIGHT)
        _end(glass, -h - 0.004, y_a, y_b, tail - 0.38, tail - 0.24, -1, TAILLIGHT)
    if kind == "pickup":
        # Pickup: la caja abierta detrás de la cabina se ve oscura desde arriba.
        x0, x1 = -h + 0.12, glass_r - 0.12
        z = max(belt(x0), belt(x1)) + 0.004
        _face(m, [(x0, -w + 0.09, z), (x1, -w + 0.09, z), (x1, w - 0.09, z), (x0, w - 0.09, z)], (0, 0, 1), WELL)
    if sign is not None:
        # Letrero de taxi sobre el techo.
        mid = (roof_f + roof_r) / 2
        _prism(m, [(mid - 0.3, top + 0.02), (mid + 0.3, top + 0.02), (mid + 0.24, top + 0.2), (mid - 0.24, top + 0.2)], -0.28, 0.28, sign)
    if not low:
        _end(m, h + 0.003, -0.34, 0.34, bottom + 0.24, hood - 0.14, 1, TRIM)  # parrilla
        for x0, x1 in ((h - 0.2, h + 0.04), (-h - 0.04, -h + 0.2)):  # parachoques
            _box(m, x0, x1, -w - 0.005, w + 0.005, bottom + 0.02, bottom + 0.22, TRIM)
        pillar = (roof_f + roof_r) / 2 if kind != "pickup" else roof_r + 0.08
        _prism(m, [(pillar - 0.06, belt(pillar) - 0.03), (pillar + 0.06, belt(pillar) - 0.03), (pillar + 0.06, top - 0.02), (pillar - 0.06, top - 0.02)],
               -w + inset - 0.012, w - inset + 0.012, paint)  # fmt: skip
        for s in (-1, 1):  # espejos
            y_a, y_b = sorted((s * (w - 0.15), s * (w + 0.045)))
            _box(m, cowl_x - 0.22, cowl_x - 0.07, y_a, y_b, cowl_z + 0.05, cowl_z + 0.19, paint)
    for x in (front, rear):
        for s in (-1, 1):
            _wheel(m, x, s * (w - 0.03), s, radius, 0.22, low)
    return {"paint": m, "glass": glass}


def van(paint, detail: str = "full") -> dict:
    """Furgón de reparto: capó corto, parabrisas inclinado, cabina con ventanas y caja ciega hasta atrás."""
    length, width = SIZES["van"]
    h, w, bottom, radius, height = length / 2, width / 2, 0.22, 0.34, 2.36
    low = detail == "low"
    m, glass = MeshBuilder(), MeshBuilder()
    lower = [(-h, bottom), (h - 0.06, bottom), (h, bottom + 0.2), (h, 0.95), (h - 0.25, 1.12), (h - 0.6, 1.16), (-h, 1.16)]
    _arched_body(m, lower, -w, w, paint, (-1.55, 1.65), radius, bottom)
    screen_a, screen_b = (h - 0.6, 1.15), (h - 1.35, height - 0.04)
    upper = [(-h, 1.15), screen_a, screen_b, (h - 1.5, height), (-h + 0.05, height), (-h, height - 0.05)]
    if detail in ("high", "ultra"):
        # Roll the roof into the side panels instead of extruding a square box.
        side_profile = [(-h, 1.15), screen_a, (h - 1.25, 2.16), (-h, 2.16)]
        _prism(m, side_profile, -w, w, paint)
        for side in (-1, 1):
            contour = [(w, 2.16, h - 1.25), (w - 0.045, 2.28, h - 1.34),
                       (w - 0.15, 2.35, h - 1.47), (0, height, h - 1.52)]
            for (y0, z0, a), (y1, z1, b) in zip(contour, contour[1:]):
                normal = (0, side * (z1 - z0), y0 - y1)
                _face(m, [(-h, side*y0, z0), (a, side*y0, z0), (b, side*y1, z1), (-h, side*y1, z1)], normal, paint)
                for end, x0, x1 in ((-1, -h, -h), (1, a, b)):
                    _face(m, [(x0, side*y0, 2.15), (x1, side*y1, 2.15),
                              (x1, side*y1, z1), (x0, side*y0, z0)], (end, 0, 0), paint)
        _end(m, h + 0.012, -0.65, 0.65, 0.53, 0.95, 1, TRIM)
        for z in (0.58, 0.68, 0.78, 0.88):
            _end(m, h + 0.017, -0.61, 0.61, z, z + 0.023, 1, RIM)
        _end(m, h + 0.045, -0.24, 0.24, 0.33, 0.45, 1, HEADLIGHT)
    else:
        _prism(m, upper, -w, w, paint)
    _edge_panel(glass, screen_a, screen_b, 0.05, 0.93, -w + 0.1, w - 0.1, GLASS)
    for s in (-1, 1):
        _side(glass, [(h - 1.95, 1.25), (h - 0.68, 1.25), (h - 1.3, 2.18), (h - 1.95, 2.18)], s * (w + 0.004), s, GLASS)
        y_a, y_b = sorted((s * (w - 0.1), s * (w - 0.4)))
        _end(glass, h + 0.004, y_a, y_b, 0.74, 0.9, 1, HEADLIGHT)
        y_a, y_b = sorted((s * (w - 0.04), s * (w - 0.2)))
        _end(glass, -h - 0.004, y_a, y_b, 0.55, 1.2, -1, TAILLIGHT)
        y_a, y_b = sorted((s * 0.06, s * (w - 0.25)))
        _end(glass, -h - 0.004, y_a, y_b, 1.5, 2.05, -1, GLASS)  # ventanas de las puertas traseras
    if not low:
        _end(m, h + 0.003, -0.4, 0.4, bottom + 0.24, 0.88, 1, TRIM)
        for x0, x1 in ((h - 0.2, h + 0.04), (-h - 0.04, -h + 0.2)):
            _box(m, x0, x1, -w - 0.005, w + 0.005, bottom + 0.02, bottom + 0.25, TRIM)
        for s in (-1, 1):
            _side(m, [(0.18, 0.3), (0.22, 0.3), (0.22, 2.2), (0.18, 2.2)], s * (w + 0.004), s, TRIM)  # junta de la puerta corredera
            y_a, y_b = sorted((s * (w - 0.15), s * (w + 0.045)))
            _box(m, h - 1.55, h - 1.4, y_a, y_b, 1.3, 1.6, TRIM)
    if detail in ("high", "ultra"):
        _rear_fittings(m, h, w, height, False)
        for side in (-1, 1):
            # Sliding-door rail, recessed panel and moulding above the arches.
            for x0, x1, z, thickness, tone in (
                (-h + 0.12, h - 2.02, 1.39, 0.035, TRIM),
                (-h + 0.15, h - 2.03, 1.5, 0.64, tuple(0.83 * c for c in paint)),
                (-h + 0.04, h - 0.24, 0.78, 0.09, TRIM),
                (h - 1.9, h - 1.66, 1.08, 0.055, TRIM),
            ):
                _side(m, [(x0, z), (x1, z), (x1, z + thickness), (x0, z + thickness)], side * (w + 0.006), side, tone)
    for x in (1.65, -1.55):
        for s in (-1, 1):
            if detail in ("high", "ultra"):
                from .coachwork import wheel
                wheel(m, m, x, s, w, radius, 16)
            else:
                _wheel(m, x, s * (w - 0.04), s, radius, 0.23, low)
    return {"paint": m, "glass": glass}


def truck(paint, box_colour, detail: str = "full") -> dict:
    """Camión liviano de reparto: cabina sobre el motor, chasis oscuro y caja de carga; rueda doble atrás."""
    length, width = SIZES["truck"]
    h, w = length / 2, width / 2
    low = detail == "low"
    m, glass = MeshBuilder(), MeshBuilder()
    cab_back, cab_w, front_axle, rear_axle, radius = h - 1.75, w - 0.06, h - 1.0, -h + 1.9, 0.42
    cab = [(cab_back, 0.55), (h - 0.03, 0.55), (h, 0.7), (h, 1.55), (h - 0.13, 2.5), (h - 0.28, 2.65), (cab_back, 2.65)]
    _arched_body(m, cab, -cab_w, cab_w, paint, (front_axle,), radius, 0.55)
    _box(m, -h, cab_back - 0.1, -w, w, 1.08, 3.35, box_colour)
    _box(m, -h + 0.3, cab_back + 0.05, -0.45, 0.45, 0.55, 1.08, TRIM)  # chasis
    _edge_panel(glass, (h, 1.55), (h - 0.13, 2.5), 0.06, 0.94, -cab_w + 0.1, cab_w - 0.1, GLASS)
    for s in (-1, 1):
        _side(glass, [(h - 0.95, 1.6), (h - 0.1, 1.6), (h - 0.2, 2.4), (h - 0.95, 2.4)], s * (cab_w + 0.004), s, GLASS)
        y_a, y_b = sorted((s * (cab_w - 0.08), s * (cab_w - 0.38)))
        _end(glass, h + 0.004, y_a, y_b, 0.8, 0.96, 1, HEADLIGHT)
        y_a, y_b = sorted((s * (w - 0.05), s * (w - 0.3)))
        _end(glass, -h - 0.004, y_a, y_b, 1.12, 1.3, -1, TAILLIGHT)
    if not low:
        _box(m, h - 0.1, h + 0.05, -cab_w, cab_w, 0.5, 0.74, TRIM)
        _end(m, h + 0.003, -0.5, 0.5, 1.0, 1.42, 1, TRIM)  # parrilla
        _box(m, -h - 0.02, -h + 0.08, -w + 0.1, w - 0.1, 0.5, 0.62, TRIM)  # barra antiempotramiento
        for s in (-1, 1):
            y_a, y_b = sorted((s * (cab_w - 0.1), s * (w + 0.04)))
            _box(m, h - 0.3, h - 0.2, y_a, y_b, 1.75, 2.15, TRIM)
            _side(m, [(-h + 0.05, 3.2), (cab_back - 0.15, 3.2), (cab_back - 0.15, 3.26), (-h + 0.05, 3.26)], s * (w + 0.003), s, TRIM)
    for s in (-1, 1):
        if detail in ("high", "ultra"):
            from .coachwork import wheel
            wheel(m, m, front_axle, s, cab_w, radius, 16)
            wheel(m, m, rear_axle, s, w, radius, 16)
            for x in (cab_back + 0.18, h - 0.06):
                _side(m, [(x, 1.02), (x + .022, 1.02), (x + .022, 1.55), (x, 1.55)], s * (cab_w + .005), s, TRIM)
            _side(m, [(h-1.44, 1.4), (h-1.17, 1.4), (h-1.17, 1.47), (h-1.44, 1.47)], s * (cab_w + .005), s, TRIM)
            continue
        _wheel(m, front_axle, s * (cab_w - 0.03), s, radius, 0.24, low)
        _wheel(m, rear_axle, s * (w - 0.08), s, radius, 0.44, low)
    return {"paint": m, "glass": glass}


def _rear_fittings(m, h, w, height, transit):
    """Close-range details in the existing paint surface, with no extra draw."""
    def panel(y0, y1, z0, z1, tone, lift=0.009):
        _end(m, -h - lift, y0, y1, z0, z1, -1, tone)

    for side in (-1, 1):
        lo, hi = sorted((side * (w - 0.20), side * (w - 0.05)))
        panel(lo, hi, 1.04, 1.15, SIGN_AMBER)
        panel(lo, hi, 0.77, 0.84, HEADLIGHT)
        panel(lo, hi, height - 0.24, height - 0.18, TAILLIGHT)
    panel(-0.27, 0.27, 0.67, 0.83, TRIM)
    panel(-0.24, 0.24, 0.69, 0.81, HEADLIGHT, 0.012)
    panel(-0.22, 0.22, height - 0.23, height - 0.17, TAILLIGHT)
    if transit:
        panel(-0.86, 0.86, 1.08, 1.72, WELL)
        for i in range(7):
            panel(-0.84, 0.84, 1.11 + i * 0.09, 1.15 + i * 0.09, (0.16, 0.17, 0.18), 0.013)
    else:
        panel(-0.012, 0.012, 0.48, height - 0.06, TRIM, 0.007)
        panel(0.04, 0.26, 1.22, 1.29, TRIM)
        for side in (-1, 1):
            for z in (0.64, 1.94):
                panel(*sorted((side * (w - 0.03), side * (w - 0.13))), z, z + 0.07, TRIM, 0.012)


def bus(main, accent, curb_side: int = -1, detail: str = "full") -> dict:
    """Bus urbano de 12 m: franja de ventanas con parantes, parabrisas grande, letrero de recorrido, dos puertas al
    lado de la vereda (``curb_side``: -1 a la derecha, donde se conduce por la derecha), clima en el techo."""
    length, width = SIZES["bus"]
    h, w, bottom, radius, height = length / 2, width / 2, 0.32, 0.5, 3.12
    low = detail == "low"
    m, glass = MeshBuilder(), MeshBuilder()
    front_axle, rear_axle = h - 2.6, h - 2.6 - 6.1
    body = [(-h, bottom), (h - 0.05, bottom), (h, bottom + 0.25), (h, height - 0.18), (h - 0.16, height), (-h + 0.15, height), (-h, height - 0.15)]
    _arched_body(m, body, -w, w, main, (rear_axle, front_axle), radius, bottom)
    if detail in ("high", "ultra"):
        _rear_fittings(m, h, w, height, True)
        for side in (-1, 1):
            for z0, z1, tone in ((1.17, 1.24, TRIM), (2.76, 2.84, TRIM), (2.85, 2.96, accent)):
                _side(m, [(-h + 0.2, z0), (h - 0.2, z0), (h - 0.2, z1), (-h + 0.2, z1)], side * (w + 0.004), side, tone)
        for x in (h - 1.1, 0.2):
            _side(m, [(x - 0.025, 0.42), (x + 0.025, 0.42), (x + 0.025, 2.75), (x - 0.025, 2.75)],
                  curb_side * (w + 0.013), curb_side, RIM)
    panes = 8 if not low else 4
    span = (h - 0.5 - (-h + 0.4)) / panes
    doors = [(h - 1.7, h - 0.5), (-0.4, 0.8)]
    for s in (-1, 1):
        y = s * (w + 0.005)
        for k in range(panes):
            x0 = -h + 0.4 + k * span
            _side(glass, [(x0 + 0.06, 1.25), (x0 + span - 0.06, 1.25), (x0 + span - 0.06, 2.75), (x0 + 0.06, 2.75)], y, s, GLASS)
        _side(m, [(-h + 0.02, 0.85), (h - 0.02, 0.85), (h - 0.02, 1.05), (-h + 0.02, 1.05)], s * (w + 0.003), s, accent)
        if s == curb_side:
            for x0, x1 in doors:
                _side(glass, [(x0, 0.42), (x1, 0.42), (x1, 2.75), (x0, 2.75)], s * (w + 0.009), s, GLASS_DOOR)
        y_a, y_b = sorted((s * 0.75, s * (w - 0.1)))
        _end(glass, h + 0.006, y_a, y_b, 0.55, 0.72, 1, HEADLIGHT)
        y_a, y_b = sorted((s * (w - 0.05), s * (w - 0.22)))
        _end(glass, -h - 0.004, y_a, y_b, 0.6, 1.2, -1, TAILLIGHT)
    _end(glass, h + 0.004, -w + 0.08, w - 0.08, 1.02, 2.8, 1, GLASS)
    _end(glass, h + 0.006, -0.9, 0.9, 2.84, 3.02, 1, SIGN_AMBER)  # letrero del recorrido
    _end(glass, -h - 0.004, -0.9, 0.9, 1.9, 2.75, -1, GLASS)
    _end(m, h + 0.003, -w + 0.02, w - 0.02, 0.85, 1.0, 1, accent)
    _box(m, -1.6, 1.6, -0.9, 0.9, height - 0.01, height + 0.24, (0.3, 0.31, 0.32))  # equipo de clima
    if not low:
        for x0, x1 in ((h - 0.12, h + 0.06), (-h - 0.05, -h + 0.12)):
            _box(m, x0, x1, -w - 0.005, w + 0.005, bottom, bottom + 0.22, TRIM)
    for s in (-1, 1):
        if detail in ("high", "ultra"):
            from .coachwork import wheel
            wheel(m, m, front_axle, s, w, radius, 16)
            wheel(m, m, rear_axle, s, w, radius, 16)
            continue
        _wheel(m, front_axle, s * (w - 0.06), s, radius, 0.3, low)
        _wheel(m, rear_axle, s * (w - 0.06), s, radius, 0.5, low)
    return {"paint": m, "glass": glass}


def moto(paint, dark_helmet: bool, detail: str = "full") -> dict:
    """Moto con su conductor sentado: dos ruedas finas, horquilla, estanque y asiento, manubrio y casco."""
    low = detail == "low"
    m, glass = MeshBuilder(), MeshBuilder()
    radius = 0.31
    for x in (0.72, -0.72):
        _wheel(m, x, 0.06, 1, radius, 0.12, low, both=True)
    _prism(m, [(-0.62, 0.36), (0.5, 0.36), (0.66, 0.72), (0.36, 0.96), (-0.3, 0.9), (-0.82, 0.76)], -0.16, 0.16, paint)
    _prism(m, [(0.7, 0.3), (0.76, 0.3), (0.58, 1.0), (0.52, 1.0)], -0.12, 0.12, TRIM)  # horquilla
    _box(m, 0.47, 0.55, -0.38, 0.38, 1.0, 1.06, TRIM)  # manubrio
    _end(glass, 0.7, -0.08, 0.08, 0.78, 0.9, 1, HEADLIGHT)
    _end(glass, -0.824, -0.07, 0.07, 0.72, 0.8, -1, TAILLIGHT)
    jacket, jeans = (0.03, 0.03, 0.035), (0.03, 0.05, 0.11)
    helmet = (0.02, 0.02, 0.025) if dark_helmet else (0.78, 0.78, 0.76)
    _box(m, -0.32, 0.24, -0.2, 0.2, 0.62, 0.92, jeans)  # muslos sobre el asiento
    _box(m, 0.12, 0.26, -0.21, 0.21, 0.36, 0.7, jeans)  # piernas hasta los pedales
    _prism(m, [(-0.34, 0.9), (0.02, 0.9), (0.14, 1.4), (-0.16, 1.44)], -0.2, 0.2, jacket)  # torso inclinado hacia adelante
    if not low:
        for s in (-1, 1):
            y_a, y_b = sorted((s * 0.18, s * 0.27))
            _prism(m, [(0.0, 1.3), (0.5, 1.0), (0.52, 1.08), (0.06, 1.4)], y_a, y_b, jacket)  # brazos al manubrio
    ring = [(0.07 + 0.14 * math.cos(a), 1.58 + 0.14 * math.sin(a)) for a in np.arange(8) * math.pi / 4 + math.pi / 8]
    _prism(m, ring, -0.13, 0.13, helmet)
    return {"paint": m, "glass": glass}


# ------------------------------------------------------------------ el parque


def paint_count(kind: str) -> int:
    """Cuántas variantes de color tiene el tipo (el índice ``colour`` va de 0 a esto menos 1)."""
    if kind == "taxi":
        return len(TAXI_STYLES)
    if kind == "truck":
        return len(PAINTS) * len(BOX_COLOURS)
    if kind == "bus":
        return len(BUS_LIVERIES)
    return len(PAINTS)


def build(kind: str, colour: int, livery: str | None = None, curb_side: int = -1, detail: str = "full", liveries=None) -> dict:
    """Mallas (``paint`` y ``glass``) del vehículo ``kind`` en la variante de color ``colour``.

    Un bus con ``livery`` («#rrggbb», del ``colour`` del recorrido en OSM) lleva ese color con franja clara u
    oscura; si no, la librea ``colour`` de ``liveries`` (las del país) o de ``BUS_LIVERIES``."""
    if kind == "bus":
        if livery:
            main = _srgb(livery)
            light = 0.2126 * main[0] + 0.7152 * main[1] + 0.0722 * main[2] > 0.45
            accent = (0.12, 0.12, 0.13) if light else (0.85, 0.85, 0.83)
        else:
            table = liveries or [(a, b) for a, b, _ in BUS_LIVERIES]
            a, b = table[colour % len(table)][:2]
            main, accent = _srgb(a), _srgb(b)
        return bus(main, accent, curb_side, detail)
    if kind == "truck":
        return truck(PAINTS[colour % len(PAINTS)][1], BOX_COLOURS[(colour // len(PAINTS)) % len(BOX_COLOURS)], detail)
    if kind == "taxi":
        _, body, roof, sign = TAXI_STYLES[colour % len(TAXI_STYLES)]
        return car("taxi", body, roof, sign, detail, curb_side)
    paint = PAINTS[colour % len(PAINTS)][1]
    if kind == "van":
        return van(paint, detail)
    if kind == "moto":
        return moto(paint, colour % 2 == 0, detail)
    return car(kind, paint, detail=detail, curb_side=curb_side)


def model_key(kind: str, colour: int, livery: str | None = None, curb_side: int = -1) -> str:
    """Nombre del modelo (y del ``.glb`` propio que lo reemplaza con ``--models``): car_sedan_2, car_taxi_yellow,
    van_1, truck_3, moto_2, bus_1, bus_c8102e (librea del recorrido); los buses con puertas a la izquierda, ``_izq``."""
    if kind == "bus":
        name = f"bus_{livery.lstrip('#')}" if livery else f"bus_{colour + 1}"
        return name + ("_izq" if curb_side > 0 else "")
    if kind == "taxi":
        return f"car_taxi_{TAXI_NAMES[colour % len(TAXI_NAMES)]}"
    if kind in ("truck", "moto"):
        return f"{kind}_{colour + 1}"
    return f"car_{kind}_{colour + 1}"


def _weighted(weights: list[float], roll: float) -> int:
    total = sum(weights)
    if total <= 0:
        return 0
    acc = 0.0
    for k, value in enumerate(weights):
        acc += value / total
        if roll < acc:
            return k
    return len(weights) - 1


PARKED_FACTOR = {"moto": 0.0, "taxi": 0.3, "van": 0.6, "pickup": 0.6}  # estacionados: sin motos (el puesto es de auto), pocos taxis


class Fleet:
    """El parque de una escena: elige tipo, color y librea de cada vehículo según la vía, la zona y el país."""

    def __init__(self, rules: dict):
        rule = rules.get("vehicles", {})
        self.country = str(rules.get("country", "") or "").upper()
        self.detail = str(rule.get("detail", "full"))
        self.base = {kind: float(rule.get("mix", {}).get(kind, 0.0)) for kind in CAR_KINDS}
        if rule.get("country_mix", True):
            for kind, value in (rule.get("country", {}).get(self.country) or {}).items():
                if kind in self.base:
                    self.base[kind] = float(value)
        self.street = rule.get("street", {})
        self.zones = rule.get("zones", {})
        self.curb_side = 1 if rules.get("driving_side", "right") == "left" else -1
        taxi = rule.get("taxi", {})
        style = taxi.get(self.country, taxi.get("default", "white")) if isinstance(taxi, dict) else str(taxi)
        self.taxi = TAXI_NAMES.index(style) if style in TAXI_NAMES else 0
        own = (rule.get("bus", {}) or {}).get(self.country)
        self.liveries = [(a, b) for a, b in own] if own else None
        self.livery_weights = [1.0] * len(own) if own else [weight for *_, weight in BUS_LIVERIES]
        self._mix: dict = {}

    def mix(self, highway: str, zone: str = "") -> dict[str, float]:
        """Proporción (que suma 1) de cada tipo de auto en una vía de tipo ``highway`` dentro de la zona ``zone``."""
        key = (highway, zone)
        if key not in self._mix:
            base = highway.removesuffix("_link")
            street = self.street.get(highway, self.street.get(base, {}))
            here = self.zones.get(zone, {}) if zone else {}
            out = {kind: share * float(street.get(kind, 1.0)) * float(here.get(kind, 1.0)) for kind, share in self.base.items()}
            total = sum(out.values()) or 1.0
            self._mix[key] = {kind: value / total for kind, value in out.items()}
        return self._mix[key]

    def paint(self, kind: str, roll: float) -> int:
        if kind == "taxi":
            return self.taxi
        if kind == "bus":
            return _weighted(self.livery_weights, roll)
        bias = PAINT_BIAS.get(kind, {})
        index = _weighted([weight * bias.get(name, 1.0) for name, _, weight in PAINTS], roll)
        if kind == "truck":
            index += len(PAINTS) * int(_hash(roll, "caja") * len(BOX_COLOURS))
        return index

    def pick(self, key, highway: str, zone: str, bus_share: float, truck_share: float, route_colours=()) -> tuple[str, int, str | None]:
        """Tipo, color y librea (o ``None``) del vehículo de clave ``key``."""
        truck_share *= float((self.zones.get(zone, {}) if zone else {}).get("truck", 1.0))
        roll = _hash(*key, 1)
        livery = None
        if roll < bus_share:
            kind = "bus"
            if route_colours:
                livery = sorted(route_colours)[int(_hash(*key, 4) * len(route_colours)) % len(route_colours)]
        elif roll < bus_share + truck_share:
            kind = "truck"
        else:
            mix = self.mix(highway, zone)
            kinds = list(mix)
            kind = kinds[_weighted([mix[k] for k in kinds], _hash(*key, 2))]
        return kind, self.paint(kind, _hash(*key, 3)), livery

    def parked(self, key) -> tuple[str, int]:
        """Tipo y color de un auto estacionado (sin motos ni buses; pocos taxis y furgones)."""
        kinds = list(self.base)
        kind = kinds[_weighted([self.base[k] * PARKED_FACTOR.get(k, 1.0) for k in kinds], _hash(*key, "tipo"))]
        return kind, self.paint(kind, _hash(*key, "color"))


def zone_finder(zones):
    """Función (x, y) -> uso de suelo («commercial», «retail», «industrial» o «») a partir de [(polígono, uso)]."""
    zones = [(poly, kind) for poly, kind in zones or [] if poly is not None and not poly.is_empty]
    if not zones:
        return lambda x, y: ""
    tree = shapely.STRtree([poly for poly, _ in zones])
    rank = {"industrial": 0, "commercial": 1, "retail": 2}

    def find(x: float, y: float) -> str:
        hits = tree.query(shapely.Point(x, y), predicate="intersects")
        found = sorted((zones[int(i)][1] for i in hits), key=lambda k: rank.get(k, 9))
        return found[0] if found else ""

    return find
