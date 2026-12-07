"""Primer piso creíble: qué lleva la planta baja de cada edificio y en qué muro.

Lo deciden los datos cuando los hay: un local (``shop``, comida, banco, una oficina que atiende a la calle) dibujado
dentro del edificio o en sus etiquetas, un edificio de uso mixto, el uso de suelo comercial alrededor, las calles
importantes que tiene delante, los accesos vehiculares (``service=driveway``) que llegan a una casa. Lo que no dicen
los datos se reparte de forma determinista (semilla por ``osm_id``) con las proporciones de las reglas
(``ground_floor`` y ``country_styles.*.window_bars`` en ``mapgen.rules``).

Todo se dibuja con láminas y modelos compartidos: el zócalo comercial (abierto o con cortinas metálicas bajadas),
la planta baja de vivienda con o sin rejas y una sola lámina de portones de garaje para todas las casas.
"""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, unary_union

from .layers import is_retail

# Calles donde una planta baja de vivienda se vuelve local (avenidas y calles de barrio con tránsito).
MAJOR_STREETS = {"trunk", "primary", "secondary", "tertiary", "primary_link", "secondary_link", "tertiary_link"}
# Oficinas que casi siempre atienden a la calle (sin ``level`` en OSM). Con ``level=0`` cuenta cualquiera.
STREET_OFFICES = {"estate_agent", "insurance", "travel_agent", "employment_agency", "notary", "tax_advisor", "property_management",
                  "telecommunication", "courier", "moving_company", "lawyer", "accountant", "financial", "coworking"}  # fmt: skip
# Servicios con mostrador a la calle además de los de ``layers.RETAIL_AMENITIES``.
STREET_AMENITIES = {"post_office", "bureau_de_change", "money_transfer", "veterinary", "dentist", "doctors", "internet_cafe",
                    "car_rental", "bicycle_rental", "payment_centre", "driving_school"}  # fmt: skip
MIXED_USES = {"mixed", "mixed_use", "commercial", "retail", "residential;commercial", "residential;retail", "retail;residential",
              "commercial;residential"}  # fmt: skip
COMMERCIAL_LANDUSE = {"commercial", "retail"}
HOUSE_KINDS = {"house", "house_shutters"}
GARAGE_BUILDINGS = {"garage", "garages"}

FRONT_REACH = 30.0  # metros que se mira de frente desde un muro buscando la calle (como ``layers.STREET_REACH``)
DRIVEWAY_REACH = 4.0  # un acceso que termina a menos de esto del muro lleva a un portón
GARAGE_WIDTH, GARAGE_HEIGHT = 2.7, 2.45  # alto: tapa entera la ventana del módulo que reemplaza
GARAGE_BAY = 3.0  # ancho de cada box en un edificio de garajes en fila
GARAGE_STYLES = 4  # celdas de la lámina de portones (ver ``mapgen.facades.garage_doors``)

DEFAULTS = {"enabled": True, "closed_shutters": 0.25, "awnings": 0.35, "mixed_use_share": 0.85, "commercial_zone_share": 0.6,
            "garages": True, "garage_share": 0.35, "max_garages": 600}  # fmt: skip


def _hash(osm_id: int, salt: int) -> float:
    """Número estable en [0, 1) para un edificio y un uso (no depende del orden ni de la sesión)."""
    x = (int(osm_id) * 2654435761 + salt * 40503) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 2246822519) & 0xFFFFFFFF
    x ^= x >> 13
    return x / 2**32


def settings(rules: dict) -> dict:
    """Reglas de la planta baja, con los valores por omisión debajo."""
    return {**DEFAULTS, **(rules.get("ground_floor") or {})}


def _level(tags: dict) -> float | None:
    for key in ("level", "addr:floor"):
        value = str(tags.get(key, "")).split(";")[0].strip()
        try:
            return float(value)
        except ValueError:
            continue
    return None


def street_trade(tags: dict) -> bool:
    """¿Hay un local que atiende a la calle? Comercio, comida, banco, o una oficina o servicio en la planta baja."""
    level = _level(tags)
    if level is not None and level >= 1:
        return False  # arriba: no tiene vitrina a la calle
    if is_retail(tags):
        return True
    office = tags.get("office")
    if office and office not in ("no", "vacant"):
        return (level is not None and level <= 0) or office in STREET_OFFICES
    return tags.get("amenity") in STREET_AMENITIES or (tags.get("craft") is not None and level is not None and level <= 0)


def mixed_use(tags: dict) -> bool:
    """¿El edificio dice ser de uso mixto (vivienda con comercio)?"""
    for key in ("building:use", "building:use:ground_floor", "building:ground_floor"):
        value = str(tags.get(key, "")).lower().replace(" ", "")
        if value and (value in MIXED_USES or any(part in ("retail", "commercial", "shop", "shops") for part in value.split(";"))):
            return True
    return tags.get("building") == "mixed_use"


def facing_walls(poly: Polygon, space, others: list, reach: float = FRONT_REACH) -> list[tuple[np.ndarray, np.ndarray, bool]]:
    """Muros del contorno (vuelto antihorario) con ``True`` si dan de frente a ``space`` sin otro edificio de por medio.

    Se mira desde el centro de cada muro hacia afuera hasta ``reach`` metros. Los patios interiores no se miran:
    sus muros nunca dan a la calle."""
    ring = np.asarray(orient(poly, 1.0).exterior.coords)[:-1]
    if len(ring) < 3:
        return []
    nxt = np.roll(ring, -1, axis=0)
    out = [(a, b, False) for a, b in zip(ring, nxt)]
    if space is None or space.is_empty:
        return out
    blockers = unary_union(others) if others else None
    for k, (a, b, _) in enumerate(out):
        d = b - a
        length = float(np.hypot(*d))
        if length < 1e-3:
            continue
        normal = np.array([d[1], -d[0]]) / length
        start = (a + b) / 2 + normal * 0.3
        ray = shapely.LineString([start, start + normal * reach])
        hit = ray.intersection(space)
        if hit.is_empty:
            continue
        near = float(min(ray.project(Point(p)) for p in shapely.get_coordinates(hit)))
        if near > 1e-3 and blockers is not None and shapely.LineString([start, start + normal * near]).intersects(blockers):
            continue
        out[k] = (a, b, True)
    return out


def wall_fronts(poly: Polygon, public, major, others: list) -> list[tuple[np.ndarray, np.ndarray, str]]:
    """Cada muro con lo que tiene delante: ``"major"`` (una calle importante), ``"street"`` (otra calle o plaza) o
    ``"back"`` (patio, fondo del sitio, medianera retirada)."""
    to_major = facing_walls(poly, major, others) if major is not None else None
    out = []
    for k, (a, b, street) in enumerate(facing_walls(poly, public, others)):
        big = to_major is not None and to_major[k][2]
        out.append((a, b, "major" if big else "street" if street else "back"))
    return out


def ground_use(tags: dict, style: str, floors: int, osm_id: int, *, trade_inside: bool = False, fronts_major: bool = False,
               commercial_zone: bool = False, rules: dict | None = None) -> str | None:  # fmt: skip
    """Qué hay en la planta baja: ``"shop"`` (vitrinas), o ``None`` (lo que ya decidía la fachada: vivienda u oficinas).

    Hay vitrinas donde OSM pone un local (en el edificio o un punto adentro); en un edificio de uso mixto que da a
    una calle importante; y, a veces, en un edificio de departamentos frente a una calle importante dentro de un
    suelo comercial. Una casa de uno o dos pisos o una nave industrial no se vuelve local por estar en la avenida."""
    cfg = {**DEFAULTS, **(rules or {})}
    if trade_inside or street_trade(tags):
        return "shop"
    if style in ("industrial",) or not fronts_major:
        return None
    if mixed_use(tags):
        return "shop" if _hash(osm_id, 3) < float(cfg["mixed_use_share"]) else None
    if commercial_zone and style in ("residential", "brick", "concrete") and floors >= 3 \
            and tags.get("building") in ("apartments", "residential", "yes", None):  # fmt: skip
        return "shop" if _hash(osm_id, 5) < float(cfg["commercial_zone_share"]) else None
    return None


# Fracción de viviendas con rejas en la planta baja, por país (código ISO). Donde la reja es costumbre (buena parte de
# América Latina, Sudáfrica, el sur de Europa en casas antiguas) es alta; en el norte de Europa, Norteamérica, Japón y
# Oceanía, baja. Un país que no está usa ``DEFAULT_BARS``: moderado. Las reglas (``country_styles``) mandan sobre esto.
DEFAULT_BARS = 0.35
WINDOW_BARS = {
    "CL": 0.7, "AR": 0.6, "UY": 0.55, "PY": 0.6, "BO": 0.65, "PE": 0.75, "EC": 0.7, "CO": 0.7, "VE": 0.8, "BR": 0.8, "MX": 0.6,
    "GT": 0.75, "SV": 0.8, "HN": 0.8, "NI": 0.75, "CR": 0.7, "PA": 0.65, "DO": 0.75, "CU": 0.6, "PR": 0.6, "JM": 0.75, "TT": 0.7,
    "ZA": 0.8, "NG": 0.7, "KE": 0.7, "EG": 0.5, "MA": 0.55, "PH": 0.55, "IN": 0.5, "ID": 0.45, "VN": 0.5, "TH": 0.45,
    "ES": 0.4, "PT": 0.4, "IT": 0.35, "GR": 0.3, "FR": 0.2, "BE": 0.15, "GB": 0.1, "IE": 0.1, "DE": 0.08, "AT": 0.08, "CH": 0.05,
    "NL": 0.05, "DK": 0.05, "SE": 0.05, "NO": 0.05, "FI": 0.05, "PL": 0.15, "CZ": 0.1, "US": 0.12, "CA": 0.05, "AU": 0.1,
    "NZ": 0.05, "JP": 0.15, "KR": 0.3, "CN": 0.45, "TW": 0.5,
}  # fmt: skip


def bars_share(rules: dict) -> float:
    """Fracción de viviendas con rejas en la planta baja: ``country_styles.<país>.window_bars``, si no la tabla
    ``WINDOW_BARS``, si no ``country_styles.default.window_bars``, si no ``DEFAULT_BARS`` (moderado)."""
    styles = rules.get("country_styles") or {}
    code = str(rules.get("country", "")).upper()
    for value in ((styles.get(code) or {}).get("window_bars"), WINDOW_BARS.get(code), (styles.get("default") or {}).get("window_bars")):
        if value is None:
            continue
        try:
            return float(np.clip(float(value), 0.0, 1.0))
        except (TypeError, ValueError):
            continue
    return DEFAULT_BARS


def dress_house(kind: str, osm_id: int, share: float) -> tuple[str, bool]:
    """Lámina de planta baja y si lleva rejas: ``(kind, bars)``. Las cortinas metálicas de casa solo van con rejas."""
    bars = _hash(osm_id, 7) < share
    if kind == "house_shutters" and not bars:
        kind = "house"
    return kind, bars


def shutters_closed(osm_id: int, share: float) -> bool:
    """¿El zócalo comercial de este edificio tiene varias cortinas metálicas abajo? (local cerrado, en arriendo)."""
    return _hash(osm_id, 11) < share


def awning_spots(walls: list[tuple[np.ndarray, np.ndarray, str]], osm_id: int, share: float, bay: float = 3.6, limit: int = 3) -> list[tuple]:
    """Toldos sobre vitrinas de un local sin letrero: ``(centro, a_lo_largo, afuera, ancho)`` en muros a la calle.

    Cada muro de al menos un módulo tira su suerte; el toldo cubre uno o dos módulos enteros, centrado en ellos."""
    out = []
    for k, (a, b, front) in enumerate(walls):
        if front == "back" or len(out) >= limit:
            continue
        d = b - a
        length = float(np.hypot(*d))
        if length < bay * 0.9 or _hash(osm_id * 31 + k, 13) >= share:
            continue
        along = d / length
        modules = max(1, round(length / bay))
        step = length / modules
        span = 2 if modules >= 3 and _hash(osm_id + k, 17) < 0.4 else 1
        first = int(_hash(osm_id + 7 * k, 19) * (modules - span + 1))
        centre = a + along * step * (first + span / 2)
        out.append((centre, along, np.array([along[1], -along[0]]), step * span - 0.3))
    return out


def _wall_spot(a, b, at: float, width: float):
    d = b - a
    length = float(np.hypot(*d))
    if length < width + 0.4:
        return None
    along = d / length
    t = float(np.clip(at, width / 2 + 0.2, length - width / 2 - 0.2))
    return a + along * t, along, np.array([along[1], -along[0]]), width


def garage_spots(poly: Polygon, walls: list[tuple[np.ndarray, np.ndarray, str]], driveways: list, osm_id: int, *, row: bool = False,
                 fallback: float = 0.0, closed=None, bay: float | None = None) -> list[tuple]:  # fmt: skip
    """Portones de garaje: ``(centro, a_lo_largo, afuera, ancho)``.

    Donde un acceso vehicular (``driveways``: líneas) termina junto al edificio, el portón va en ese muro, frente al
    acceso. Sin accesos dibujados en el mapa, ``fallback`` es la probabilidad de que la casa tenga uno igual, en su
    muro más largo a la calle. ``row``: un edificio de garajes en fila lleva un portón por box en ese muro. ``closed``
    marca los muros medianeros, donde no va nada. ``bay``: ancho de los módulos de la planta baja; el portón se centra
    en uno, así tapa entera la ventana que habría ahí y no queda media ventana asomando."""
    if not walls:
        return []
    usable = [(k, a, b) for k, (a, b, front) in enumerate(walls) if not (closed is not None and closed(a, b))]
    if not usable:
        return []
    picks: list[tuple[int, float]] = []  # muro, distancia a lo largo
    outline = poly.exterior
    for line in driveways:
        coords = np.asarray(line.coords)
        ends = [Point(coords[0]), Point(coords[-1])]
        end = min(ends, key=outline.distance)
        if outline.distance(end) > DRIVEWAY_REACH and not line.intersects(poly):
            continue
        target = end if outline.distance(end) <= DRIVEWAY_REACH else nearest_points(line.intersection(poly.buffer(0.5)), outline)[0]
        k, a, b = min(usable, key=lambda w: shapely.LineString([w[1], w[2]]).distance(target))
        seg = shapely.LineString([a, b])
        picks.append((k, float(seg.project(target))))
    if not picks and fallback > 0 and _hash(osm_id, 23) < fallback:
        streets = [(k, a, b) for k, a, b in usable if walls[k][2] != "back"]
        if streets:
            k, a, b = max(streets, key=lambda w: float(np.hypot(*(w[2] - w[1]))))
            length = float(np.hypot(*(b - a)))
            picks.append((k, length * (0.25 if _hash(osm_id, 29) < 0.5 else 0.75)))
    out = []
    seen = set()
    for k, at in picks:
        if k in seen:
            continue
        seen.add(k)
        a, b = walls[k][0], walls[k][1]
        if row:
            length = float(np.hypot(*(b - a)))
            boxes = int(length // GARAGE_BAY)
            for i in range(boxes):
                spot = _wall_spot(a, b, (length - boxes * GARAGE_BAY) / 2 + GARAGE_BAY * (i + 0.5), GARAGE_BAY - 0.4)
                if spot is not None:
                    out.append(spot)
            continue
        length = float(np.hypot(*(b - a)))
        if bay and length >= bay:
            step = length / max(1, round(length / bay))
            at = (min(int(at // step), round(length / step) - 1) + 0.5) * step
        spot = _wall_spot(a, b, at, GARAGE_WIDTH)
        if spot is not None:
            out.append(spot)
    return out


def garage_style(osm_id: int) -> int:
    """Celda de la lámina de portones: seccional, cortina enrollable, tablas de madera o plancha de fierro."""
    return int(_hash(osm_id, 31) * GARAGE_STYLES) % GARAGE_STYLES


def add_garage_door(mesh, centre, along, out, width: float, z0: float, height: float, style: int, colour) -> None:
    """Un portón: un paño texturado apenas delante del muro (la celda ``style`` de la lámina compartida)."""
    off = np.asarray(out, dtype=np.float64) * 0.04
    c = np.asarray(centre, dtype=np.float64) + off
    half = np.asarray(along, dtype=np.float64) * width / 2
    a, b = c - half, c + half
    u0, u1 = style / GARAGE_STYLES + 0.004, (style + 1) / GARAGE_STYLES - 0.004
    normal = np.array([out[0], out[1], 0.0], dtype=np.float32)
    mesh.add([[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z0 + height], [a[0], a[1], z0 + height]], normal, [0, 1, 2, 0, 2, 3],
             [[u0, 1.0], [u1, 1.0], [u1, 0.0], [u0, 0.0]], np.asarray(colour, dtype=np.float32))  # fmt: skip
