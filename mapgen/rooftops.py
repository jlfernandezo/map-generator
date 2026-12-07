"""Lo que hay sobre una azotea: estanques, equipos de clima, extractores, antenas y parabólicas.

Complementa a ``layers.add_roof_extras`` (salida de escalera, sala de máquinas del ascensor, tragaluces),
que dibuja lo que es propio de cada edificio. Aquí van las cosas que se repiten igual en miles de techos:
cada una es un modelo chico compartido y el techo solo guarda dónde va cada copia (``RoofGear``), con un
tope por tesela para no cargar el GLB.

Qué lleva un techo depende de su uso, su altura y el clima: los estanques elevados son de los climas
cálidos y secos (donde el agua llega con poca presión o a ratos) y escasean donde hiela; el aire
acondicionado y los extractores son de oficinas, comercio y naves. Nada se pone sobre un techo verde,
uno con paneles solares, un helipuerto o un estacionamiento en la azotea.

También decide el pretil (``parapet_height``) y, a veces, paneles solares en hileras que miran al ecuador
(o colectores con su termo en los países donde el agua caliente solar es lo común).
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import Polygon

from . import layers
from .gltf import MeshBuilder, Node

MAX_PER_TILE = 500  # copias por tesela (baldosa de terreno), sumando todos los tipos

# Probabilidad de que un edificio de vivienda tenga estanque elevado, por clima (ver ``climate.NAMES``).
TANK_CHANCE = {
    "arid_hot": 0.8, "tropical_dry": 0.75, "tropical_wet": 0.65, "subtropical": 0.55, "mediterranean": 0.5,
    "arid_cold": 0.4, "temperate": 0.25, "boreal": 0.08, "subpolar": 0.05, "alpine": 0.08, "polar": 0.02,
}  # fmt: skip
GREEN_MATERIALS = {"grass", "plants", "vegetation", "soil", "green", "moss", "sod", "turf"}
COMMERCIAL = {"office", "retail", "institutional"}
WORKS = {"industrial", "metal", "concrete"}
HOMES = {"residential", "brick"}
KINDS = ("tank", "ac", "extractor", "vent", "antenna", "dish", "solar", "heater")
PLURAL = {"tank": "roof_tanks", "ac": "roof_ac_units", "extractor": "roof_extractors", "vent": "roof_vents", "antenna": "roof_antennas",
          "dish": "roof_dishes", "solar": "roof_solar_panels", "heater": "roof_solar_heaters"}  # fmt: skip

# Países (ISO de dos letras) donde casi toda vivienda guarda agua en la azotea, cualquiera sea el clima: la red
# llega a ratos o con poca presión y cada edificio tiene su estanque (caixa d'água, tinaco, depósito). Manda
# sobre el clima; en el resto del mundo decide ``TANK_CHANCE``.
TANK_COUNTRIES = {
    "BR": 0.9, "MX": 0.9, "TR": 0.85, "IL": 0.6, "EG": 0.85, "IN": 0.9, "PK": 0.85, "BD": 0.85, "NP": 0.8, "LK": 0.75,
    "LB": 0.9, "JO": 0.9, "SY": 0.85, "IQ": 0.85, "IR": 0.75, "SA": 0.8, "AE": 0.6, "KW": 0.7, "OM": 0.75, "YE": 0.85,
    "MA": 0.65, "DZ": 0.75, "TN": 0.7, "LY": 0.75, "GR": 0.45, "CY": 0.7, "NG": 0.8, "GH": 0.7, "KE": 0.75, "TZ": 0.7,
    "ET": 0.7, "PE": 0.75, "BO": 0.7, "CO": 0.55, "VE": 0.75, "EC": 0.6, "DO": 0.85, "CU": 0.8, "HN": 0.75, "GT": 0.75,
    "SV": 0.75, "NI": 0.75, "PY": 0.6, "CN": 0.45, "VN": 0.8, "PH": 0.7, "ID": 0.65, "TH": 0.45, "MY": 0.55, "KH": 0.7,
}  # fmt: skip
# Países donde el agua caliente se hace con un colector y su termo horizontal sobre el techo de la vivienda.
HEATER_COUNTRIES = {"IL": 0.85, "CY": 0.8, "PS": 0.75, "JO": 0.6, "GR": 0.55, "TR": 0.55, "LB": 0.5, "CN": 0.45, "TN": 0.35, "MA": 0.25, "BB": 0.5}
# Cuánto sol: multiplica la probabilidad de paneles solares (clases de ``climate.NAMES``).
SUN = {
    "arid_hot": 1.5, "arid_cold": 1.2, "tropical_dry": 1.3, "mediterranean": 1.4, "subtropical": 1.1, "tropical_wet": 0.8,
    "temperate": 1.0, "alpine": 0.9, "boreal": 0.55, "subpolar": 0.3, "polar": 0.1,
}  # fmt: skip
SOLAR_BASE = {"home": 0.06, "commercial": 0.1, "works": 0.2}  # probabilidad base de un techo con paneles, por uso
SOLAR_MAX_ROWS = 6  # hileras por techo
SOLAR_MAX_MODULES = 24  # módulos (de tres paneles) por techo


def _rule(value) -> float | None:
    """Un número de las reglas (0 a 1) o ``None`` si es "auto"."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(np.clip(value, 0.0, 1.0))


def tank_chance(climate: str | None, country: str | None = None, rule="auto") -> float:
    """Probabilidad de que un edificio de vivienda tenga estanque: la regla, el país o el clima, en ese orden."""
    fixed = _rule(rule)
    if fixed is not None:
        return fixed
    by_country = TANK_COUNTRIES.get(str(country or "").upper())
    return by_country if by_country is not None else TANK_CHANCE.get(climate or "", 0.4)


def heater_chance(country: str | None) -> float:
    """Probabilidad de colectores con termo en la vivienda (0 fuera de los países donde son lo común)."""
    return HEATER_COUNTRIES.get(str(country or "").upper(), 0.0)


def solar_chance(use: str, climate: str | None, lat: float | None = None, rule="auto") -> float:
    """Probabilidad de paneles fotovoltaicos en un techo plano, por uso (``home``, ``commercial``, ``works``),
    sol del clima y latitud (lejos del ecuador el sol pega bajo y rinden menos)."""
    fixed = _rule(rule)
    if fixed is not None:
        return fixed
    sun = SUN.get(climate or "", 1.0)
    if lat is not None and abs(lat) > 50.0:
        sun *= max(0.3, 1.0 - (abs(lat) - 50.0) / 20.0)
    return float(np.clip(SOLAR_BASE.get(use, 0.1) * sun, 0.0, 0.6))


def equator_yaw(long_axis, lat: float | None) -> float:
    """Giro de un panel (que mira hacia +x en su modelo) para mirar al ecuador, alineado con el edificio si uno de
    sus lados mira a menos de 35° del ecuador; si no, derecho al ecuador. Sin latitud, hacia el norte."""
    want = math.pi / 2 if lat is None or lat < 0 else -math.pi / 2
    base = math.atan2(long_axis[1], long_axis[0])
    best = min((base + k * math.pi / 2 for k in range(4)), key=lambda a: abs(math.remainder(a - want, 2 * math.pi)))
    return best if abs(math.remainder(best - want, 2 * math.pi)) <= math.radians(35) else want


def parapet_height(style: str, height: float, area: float, osm_id: int) -> float:
    """Alto del pretil sobre un techo plano (0: sin pretil).

    La vivienda y las oficinas desde 6,5 m llevan 0,45–0,95 m; el comercio, desde un piso, uno más alto que
    esconde el techo desde la calle; las naves, a veces, un antepecho bajo; las casetas chicas, ninguno.
    """
    if area < 60.0 or height < 3.5:
        return 0.0
    h = layers._hash01(osm_id, 21)
    if style in WORKS:
        return 0.3 + 0.25 * h if height >= 4.0 and layers._hash01(osm_id, 24) < 0.35 else 0.0
    if style in COMMERCIAL and height < 6.5:
        return 0.6 + 0.6 * h
    return 0.45 + 0.5 * h if height >= 6.5 else 0.0


def blocker(tags: dict) -> str | None:
    """Por qué este techo no lleva equipos según sus etiquetas: ``green``, ``solar``, ``helipad`` o ``parking``."""
    from .iconic import rooftop_parking

    material = str(tags.get("roof:material", "")).lower()
    if material in GREEN_MATERIALS or tags.get("roof:garden") not in (None, "no") or tags.get("roof:green") not in (None, "no") \
            or "green" in str(tags.get("roof:type", "")) or "garden" in str(tags.get("roof:type", "")):  # fmt: skip
        return "green"
    if material in ("solar_panels", "photovoltaic") or tags.get("generator:source") == "solar" \
            or tags.get("roof:solar") not in (None, "no") or tags.get("roof:photovoltaic") not in (None, "no"):  # fmt: skip
        return "solar"
    if tags.get("aeroway") == "helipad" or tags.get("helipad") not in (None, "no"):
        return "helipad"
    if rooftop_parking(tags):
        return "parking"
    return None


def solar_covered(poly: Polygon, panels: list[Polygon], tree) -> bool:
    """¿Hay paneles solares (de OSM) sobre más de un cuarto de este techo?"""
    if tree is None or not panels:
        return False
    hit = sum(panels[int(i)].intersection(poly).area for i in tree.query(poly))
    return hit > 0.25 * poly.area


# ---------------------------------------------------------------- modelos (en el origen, apoyados en z = 0)


def _disc(mesh: MeshBuilder, centre, radius: float, z: float, colour, sides: int = 10, normal=layers.UP) -> None:
    ang = np.arange(sides) * 2 * np.pi / sides
    ring = np.column_stack([centre[0] + np.cos(ang) * radius, centre[1] + np.sin(ang) * radius, np.full(sides, z)])
    mesh.add(np.vstack([ring, [centre[0], centre[1], z]]), normal, [v for k in range(sides) for v in (k, (k + 1) % sides, sides)], None, colour)


def tank_model() -> MeshBuilder:
    """Estanque cilíndrico de 1,7 m de diámetro sobre un atril de perfiles, 2,6 m en total."""
    m = MeshBuilder()
    for sx in (-1, 1):
        for sy in (-1, 1):
            layers.add_oriented_box(m, (0.6 * sx, 0.6 * sy), (1.0, 0.0), 0.06, 0.06, 0.0, 0.9, (0.3, 0.3, 0.32))
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.75, 0.75, 0.9, 1.0, (0.35, 0.35, 0.36), bottom=True)
    layers.add_cylinder(m, (0.0, 0.0), 0.85, 1.0, 2.45, (0.8, 0.81, 0.82), sides=12)
    layers.add_cylinder(m, (0.0, 0.0), 0.3, 2.45, 2.6, (0.7, 0.71, 0.72), sides=8)  # la tapa
    return m


def ac_model() -> MeshBuilder:
    """Unidad condensadora de techo: caja de 1,2 × 0,8 × 0,9 m con el ventilador arriba."""
    m = MeshBuilder()
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.6, 0.4, 0.0, 0.9, (0.82, 0.82, 0.8))
    _disc(m, (0.0, 0.0), 0.3, 0.905, (0.2, 0.2, 0.21), sides=10)
    return m


def extractor_model() -> MeshBuilder:
    """Extractor de hongo: base cuadrada, cuello y sombrero, 1,1 m."""
    m = MeshBuilder()
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.35, 0.35, 0.0, 0.25, (0.55, 0.56, 0.58))
    layers.add_cylinder(m, (0.0, 0.0), 0.22, 0.25, 0.75, (0.66, 0.67, 0.69), sides=8)
    layers.add_cylinder(m, (0.0, 0.0), 0.42, 0.75, 1.1, (0.72, 0.73, 0.75), sides=8)
    _disc(m, (0.0, 0.0), 0.42, 0.75, (0.4, 0.4, 0.42), sides=8, normal=-layers.UP)
    return m


def vent_model() -> MeshBuilder:
    """Ducto de ventilación con su sombrerete, 0,9 m."""
    m = MeshBuilder()
    layers.add_cylinder(m, (0.0, 0.0), 0.12, 0.0, 0.8, (0.6, 0.6, 0.6), sides=6)
    layers.add_cylinder(m, (0.0, 0.0), 0.2, 0.8, 0.9, (0.5, 0.5, 0.5), sides=6)
    return m


def antenna_model() -> MeshBuilder:
    """Antena de televisión: mástil de 3,2 m con dos travesaños de varillas."""
    m = MeshBuilder()
    dark = (0.42, 0.43, 0.45)
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.03, 0.03, 0.0, 3.2, dark)
    for z, half in ((2.6, 0.7), (3.05, 0.5)):
        layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), half, 0.02, z, z + 0.04, dark)
    layers.add_oriented_box(m, (0.0, 0.0), (0.0, 1.0), 0.6, 0.02, 2.8, 2.84, dark)  # el brazo hacia adelante
    return m


def dish_model() -> MeshBuilder:
    """Antena parabólica de 0,9 m sobre un soporte, mirando hacia +x y hacia arriba."""
    m = MeshBuilder()
    layers.add_oriented_box(m, (0.0, 0.0), (1.0, 0.0), 0.04, 0.04, 0.0, 0.9, (0.45, 0.45, 0.47))
    sides, radius, depth, tilt = 12, 0.45, 0.12, math.radians(35)
    ang = np.arange(sides) * 2 * np.pi / sides
    # Plato en su propio marco (eje = +z), luego girado para mirar hacia +x y arriba.
    local = np.vstack([np.column_stack([np.cos(ang) * radius, np.sin(ang) * radius, np.full(sides, depth)]), [0.0, 0.0, 0.0]])
    c, s = math.cos(math.pi / 2 - tilt), math.sin(math.pi / 2 - tilt)
    rot = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])  # en torno a y: el eje del plato pasa de +z a +x inclinado
    pts = local @ rot.T + [0.05, 0.0, 1.05]
    axis = (np.array([0.0, 0.0, 1.0]) @ rot.T).astype(np.float32)
    front = [v for k in range(sides) for v in (sides, k, (k + 1) % sides)]
    back = [v for k in range(sides) for v in (sides, (k + 1) % sides, k)]
    m.add(pts, axis, front, None, (0.9, 0.9, 0.88))
    m.add(pts, -axis, back, None, (0.7, 0.7, 0.68))
    return m


SOLAR_WIDTH, SOLAR_DEPTH = 3.4, 1.1  # módulo de tres paneles: ancho (a lo largo de la hilera) y fondo en planta


def solar_model() -> MeshBuilder:
    """Tres paneles de 1,1 × 1,7 m lado a lado sobre un bastidor, inclinados 20° y mirando hacia +x (3,4 m de ancho)."""
    m = MeshBuilder()
    tilt = math.radians(20)
    low, run = 0.25, SOLAR_DEPTH  # borde bajo y fondo en planta
    rise = run * math.tan(tilt)
    normal = np.array([math.sin(tilt), 0.0, math.cos(tilt)], dtype=np.float32)
    x0, x1 = run / 2, -run / 2  # borde bajo (hacia donde mira) y borde alto
    for k in range(3):
        y0, y1 = -SOLAR_WIDTH / 2 + k * SOLAR_WIDTH / 3 + 0.02, -SOLAR_WIDTH / 2 + (k + 1) * SOLAR_WIDTH / 3 - 0.02
        quad = [[x0, y0, low], [x0, y1, low], [x1, y1, low + rise], [x1, y0, low + rise]]
        m.add(quad, normal, [0, 1, 2, 0, 2, 3], None, (0.08, 0.11, 0.2))
        m.add(quad, -normal, [0, 2, 1, 0, 3, 2], None, (0.5, 0.5, 0.52))
    frame = (0.55, 0.56, 0.58)
    for y in (-SOLAR_WIDTH / 2 + 0.1, SOLAR_WIDTH / 2 - 0.1):
        layers.add_oriented_box(m, (x1 + 0.05, y), (1.0, 0.0), 0.03, 0.03, 0.0, low + rise, frame)  # pata trasera
        layers.add_oriented_box(m, (x0 - 0.05, y), (1.0, 0.0), 0.03, 0.03, 0.0, low, frame)
    return m


def heater_model() -> MeshBuilder:
    """Colector de 1 × 2 m inclinado 40°, con el termo horizontal arriba y atrás, mirando hacia +x."""
    m = MeshBuilder()
    tilt = math.radians(40)
    run, low = 1.0 * math.cos(tilt), 0.2
    rise = 1.0 * math.sin(tilt)
    normal = np.array([math.sin(tilt), 0.0, math.cos(tilt)], dtype=np.float32)
    quad = [[run / 2, -1.0, low], [run / 2, 1.0, low], [-run / 2, 1.0, low + rise], [-run / 2, -1.0, low + rise]]
    m.add(quad, normal, [0, 1, 2, 0, 2, 3], None, (0.1, 0.13, 0.22))
    m.add(quad, -normal, [0, 2, 1, 0, 3, 2], None, (0.55, 0.55, 0.56))
    # Termo: cilindro acostado a lo largo de y, de 0,5 m de diámetro y 2 m de largo.
    sides, r, cx, cz = 10, 0.27, -run / 2 - 0.2, low + rise + 0.1
    ang = np.arange(sides + 1) * 2 * np.pi / sides
    ring = np.column_stack([cx + np.cos(ang) * r, cz + np.sin(ang) * r])
    nrm = np.column_stack([np.cos(ang), np.zeros(sides + 1), np.sin(ang)]).astype(np.float32)
    pts = np.vstack([np.column_stack([ring[:, 0], np.full(sides + 1, -1.0), ring[:, 1]]), np.column_stack([ring[:, 0], np.full(sides + 1, 1.0), ring[:, 1]])])
    idx = [v for k in range(sides) for v in (k, sides + 1 + k + 1, k + 1, k, sides + 1 + k, sides + 1 + k + 1)]
    m.add(pts, np.vstack([nrm, nrm]), idx, None, (0.85, 0.85, 0.84))
    for y, sign in ((-1.0, -1.0), (1.0, 1.0)):
        cap = np.vstack([np.column_stack([ring[:-1, 0], np.full(sides, y), ring[:-1, 1]]), [cx, y, cz]])
        tri = [v for k in range(sides) for v in ((k, sides, (k + 1) % sides) if sign > 0 else (k, (k + 1) % sides, sides))]
        m.add(cap, np.array([0.0, sign, 0.0], dtype=np.float32), tri, None, (0.75, 0.75, 0.74))
    frame = (0.5, 0.5, 0.52)
    for y in (-0.9, 0.9):
        layers.add_oriented_box(m, (cx, y), (1.0, 0.0), 0.03, 0.03, 0.0, cz, frame)
        layers.add_oriented_box(m, (run / 2 - 0.05, y), (1.0, 0.0), 0.03, 0.03, 0.0, low, frame)
    return m


MODELS = {"tank": tank_model, "ac": ac_model, "extractor": extractor_model, "vent": vent_model, "antenna": antenna_model, "dish": dish_model,
          "solar": solar_model, "heater": heater_model}  # fmt: skip
# Lo que ocupa cada uno, m (el módulo solar va en hileras: ver ``solar_rows``).
RADIUS = {"tank": 1.05, "ac": 0.75, "extractor": 0.5, "vent": 0.25, "antenna": 0.8, "dish": 0.6, "solar": 1.8, "heater": 1.15}


# ---------------------------------------------------------------- qué va en cada techo


def footprint(kind: str, x: float, y: float, yaw: float) -> Polygon:
    """Lo que ocupa en planta una copia: el rectángulo del módulo solar, un círculo para lo demás."""
    if kind != "solar":
        return shapely.Point(x, y).buffer(RADIUS[kind])
    face, along = np.array([math.cos(yaw), math.sin(yaw)]), np.array([-math.sin(yaw), math.cos(yaw)])
    c = np.array([x, y])
    return Polygon([c + sf * face * SOLAR_DEPTH / 2 + sa * along * SOLAR_WIDTH / 2 for sf, sa in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def solar_rows(inner, osm_id: int, yaw: float, used: list, wanted: int) -> list[np.ndarray]:
    """Centros de hasta ``wanted`` módulos solares en hileras paralelas, desde el lado que mira al ecuador.

    Cada módulo (``SOLAR_WIDTH`` × ``SOLAR_DEPTH``, girado ``yaw``) queda entero dentro de ``inner`` y lejos de
    lo que ya ocupa el techo (``used``). Las hileras se separan para no hacerse sombra.
    """
    if wanted <= 0 or inner.is_empty:
        return []
    face = np.array([math.cos(yaw), math.sin(yaw)])
    along = np.array([-face[1], face[0]])
    pts = np.asarray(inner.envelope.exterior.coords) if inner.geom_type != "Polygon" else np.asarray(inner.exterior.coords)
    fs, rs = pts @ face, pts @ along
    gap, step = SOLAR_DEPTH + 1.0, SOLAR_WIDTH + 0.15
    shift = layers._hash01(osm_id, 240) * step  # dónde empieza cada hilera, para que no todas calcen igual
    out: list[np.ndarray] = []
    f = fs.max() - SOLAR_DEPTH / 2 - 0.05
    rows = 0
    while f > fs.min() + SOLAR_DEPTH / 2 and rows < SOLAR_MAX_ROWS and len(out) < wanted:
        row = 0
        r = rs.min() + SOLAR_WIDTH / 2 + 0.05 + 0.3 * shift
        while r < rs.max() - SOLAR_WIDTH / 2 and len(out) < wanted:
            c = face * f + along * r
            foot = footprint("solar", c[0], c[1], yaw)
            if inner.contains(foot) and all(foot.distance(shapely.Point(o)) > rad + 0.3 for o, rad in used):
                out.append(c)
                row += 1
            r += step
        rows += int(row > 0)
        f -= gap
    used.extend((c, SOLAR_WIDTH / 2) for c in out)
    return out


def plan(poly: Polygon, osm_id: int, height: float, floors: int, style: str, climate: str | None = None,
         taken: list | None = None, antennas: bool = True, lat: float | None = None, country: str | None = None,
         prefs: dict | None = None) -> list[tuple]:  # fmt: skip
    """Copias para un techo plano: (tipo, x, y, giro, escala horizontal, escala vertical).

    ``taken``: (centro, radio) de lo que ya ocupa el techo; se completa con lo nuevo. ``antennas``: ``False``
    si OSM ya dibuja un mástil sobre este techo. Solo edificios de 3 o más pisos, o de comercio, oficinas o naves;
    en los países donde el estanque o el termo solar son lo común, también la vivienda baja (solo eso).
    ``lat`` orienta los paneles al ecuador; ``country`` (ISO) y ``prefs`` (``rules["buildings"]["rooftops"]``)
    ajustan las probabilidades.
    """
    commercial, works, home = style in COMMERCIAL, style in WORKS, style in HOMES
    prefs = prefs or {}
    tanks, heaters = tank_chance(climate, country, prefs.get("tanks", "auto")), heater_chance(country)
    low_home = home and floors < 3 and not commercial and not works
    if low_home and str(country or "").upper() not in TANK_COUNTRIES and not heaters:
        return []
    if poly.area < 60.0 or not (floors >= 3 or commercial or works or low_home):
        return []
    inner = poly.buffer(-1.3)
    if inner.is_empty:
        return []
    centre, long_axis, short_axis, half_long, half_short = layers._rectangle_axes(poly)
    used = taken if taken is not None else []
    yaw0 = math.atan2(long_axis[1], long_axis[0])
    sun_yaw = equator_yaw(long_axis, lat)
    out: list[tuple] = []
    salt = [200]

    def place(kind: str, near=None, spread: float = 0.0):
        radius = RADIUS[kind]
        for _ in range(10):
            salt[0] += 2
            a, b = layers._hash01(osm_id, salt[0]) * 2 - 1, layers._hash01(osm_id, salt[0] + 1) * 2 - 1
            if near is not None:  # junto a los demás de su grupo: los equipos van en batería
                c = near + a * spread * long_axis + b * spread * 0.6 * short_axis
            else:
                c = centre + a * max(0.0, half_long - 1.3 - radius) * long_axis + b * max(0.0, half_short - 1.3 - radius) * short_axis
            if inner.contains(shapely.Point(c).buffer(radius)) and all(np.linalg.norm(c - o) > radius + r + 0.3 for o, r in used):
                used.append((c, radius))
                return c
        return None

    def put(kind: str, c, yaw: float, s_xy: float = 1.0, s_z: float = 1.0) -> None:
        out.append((kind, float(c[0]), float(c[1]), float(yaw), float(s_xy), float(s_z)))

    h = lambda k: layers._hash01(osm_id, k)  # noqa: E731
    use = "works" if works else "commercial" if commercial else "home"
    with_heaters = home and h(245) < heaters
    if not with_heaters and h(246) < solar_chance(use, climate, lat, prefs.get("solar", "auto")):
        # Paneles fotovoltaicos: hileras hacia el ecuador sobre un tercio a la mitad del techo, lo primero que se
        # pone porque necesita un trozo libre y parejo.
        share = (0.5 if works else 0.35) * (0.6 + 0.4 * h(247))
        wanted = int(min(SOLAR_MAX_MODULES, share * poly.area / ((SOLAR_DEPTH + 1.0) * SOLAR_WIDTH)))
        for c in solar_rows(inner, osm_id, sun_yaw, used, wanted):
            put("solar", c, sun_yaw)
    if home and h(150) < tanks:
        # Estanques: uno por cada ~400 m² de techo, juntos, sobre su atril (más chicos sobre una casa baja).
        first = None
        small = 0.7 if low_home else 1.0
        for k in range(int(np.clip(poly.area / 400.0, 1, 4))):
            c = place("tank", first, 3.0) if first is not None else place("tank")
            if c is None:
                break
            first = c if first is None else first
            put("tank", c, yaw0, small * (0.85 + 0.35 * h(151 + k)), small * (0.85 + 0.4 * h(155 + k)))
    if with_heaters:
        # Colectores con su termo: uno por vivienda (~80 m² de planta por piso), en batería, mirando al ecuador.
        anchor = None
        for k in range(int(np.clip(poly.area / 80.0 * (1 if low_home else 0.5 * floors), 1, 10))):
            c = place("heater", anchor, 2.6) if anchor is not None else place("heater")
            if c is None:
                continue
            anchor = anchor if anchor is not None else c
            put("heater", c, sun_yaw, 1.0, 0.9 + 0.2 * h(250 + k))
    if low_home:
        return out
    if commercial or (home and h(160) < 0.35 + 0.4 * (climate in ("arid_hot", "tropical_wet", "tropical_dry", "subtropical"))):
        # Equipos de clima: baterías en oficinas y comercio, unos pocos sueltos en la vivienda.
        count = int(np.clip(poly.area / 120.0, 2, 14)) if commercial else 1 + int(h(161) * 3)
        anchor = None
        for k in range(count):
            c = place("ac", anchor, 2.5 + 0.25 * k) if anchor is not None and k % 4 else place("ac")
            if c is None:
                continue
            anchor = c
            put("ac", c, yaw0 + (math.pi / 2 if h(162) < 0.5 else 0.0), 0.9 + 0.5 * h(170 + k), 1.0)
    if commercial or works:
        for k in range(int(np.clip(poly.area / (250.0 if works else 400.0), 1, 8))):
            c = place("extractor")
            if c is not None:
                put("extractor", c, yaw0, 0.8 + 0.5 * h(180 + k), 0.9 + 0.3 * h(190 + k))
    for k in range(1 + int(h(199) * (3 if home else 2))):
        c = place("vent")
        if c is not None:
            put("vent", c, 0.0, 1.0, 0.8 + 0.6 * h(200 + k))
    if antennas and not works:
        if h(210) < (0.45 if home else 0.3):
            c = place("antenna")
            if c is not None:
                put("antenna", c, h(211) * math.pi, 1.0, 0.85 + 0.4 * h(212))
        for k in range(int(h(220) * (2.2 if home else 1.6) + 0.2)):
            c = place("dish")
            if c is not None:  # las parabólicas de un mismo techo miran al mismo satélite
                put("dish", c, h(221) * 2 * math.pi + 0.15 * (h(222 + k) - 0.5), 0.8 + 0.5 * h(230 + k), 0.8 + 0.5 * h(230 + k))
    return out


class RoofGear:
    """Junta las copias de todas las azoteas y las entrega como un nodo con copias por tipo (modelo compartido)."""

    def __init__(self, limit: int = MAX_PER_TILE):
        self.limit = limit
        self.per_tile: dict[int, int] = {}
        self.rows: dict[str, list] = {kind: [] for kind in KINDS}

    def add(self, tile: int, placed: list[tuple], z: float) -> int:
        """Agrega las copias de un techo a la altura ``z``; si la tesela llegó a su tope, no agrega nada."""
        used = self.per_tile.get(tile, 0)
        if not placed or used + len(placed) > self.limit:
            return 0
        for kind, x, y, yaw, s_xy, s_z in placed:
            self.rows[kind].append([x, y, z, yaw, s_xy, s_z])
        self.per_tile[tile] = used + len(placed)
        return len(placed)

    def counts(self) -> dict:
        return {PLURAL[kind]: len(rows) for kind, rows in self.rows.items() if rows}

    def nodes(self, material: int) -> list[Node]:
        """Un nodo por tipo, ``RoofGear_<tipo>``: su distancia de dibujo y sombra están en ``gltf.VIEW_RANGES``."""
        return [Node(f"RoofGear_{kind}", [(MODELS[kind](), material)], instances=np.array(rows, dtype=np.float64))
                for kind, rows in self.rows.items() if rows]  # fmt: skip
