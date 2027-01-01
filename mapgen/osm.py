"""Descarga y lectura de OpenStreetMap (API Overpass)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from .fetch import FetchError, Fetcher
from .geo import Projection

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

PROP_SELECTORS = """  node["emergency"="fire_hydrant"]["fire_hydrant:type"="pillar"];
  node["man_made"="planter"];
"""

AIR_SELECTORS = """  way["aeroway"~"^(jet_bridge|taxilane|hangar|terminal|control_tower)$"];
  relation["aeroway"~"^(apron|terminal|hangar)$"]["type"="multipolygon"];
"""

ART_SELECTORS = '  node["artwork_type"~"^(graffiti|mural)$"];\n'
QUERY = """[out:json][timeout:120][bbox:{s},{w},{n},{e}];
is_in({lat},{lon})->.here;
area.here["ISO3166-1"];
out tags;
(way["building"]["shop"~"^(supermarket|hypermarket|department_store|doityourself|furniture|wholesale|electronics)$"];
 way["building"~"^(supermarket|department_store)$"];)->.stores;
(
  nwr["amenity"="fuel"];
  node["advertising"="totem"]["brand"];
  node["man_made"~"^(fuel_pump|fuel_column|column|pillar)$"];
  way["building"];
  relation["building"]["type"="multipolygon"];
  way["building:part"];
  relation["building:part"]["type"="multipolygon"];
  way["highway"];
  way["railway"~"^(rail|tram|light_rail|subway|narrow_gauge)$"]["tunnel"!="yes"];
  way["railway"="platform"];
  relation["railway"="platform"]["type"="multipolygon"];
  way["public_transport"="platform"];
  relation["public_transport"="platform"]["type"="multipolygon"];
  way["natural"~"^(water|wood|tree_row|coastline)$"];
  relation["natural"~"^(water|wood)$"]["type"="multipolygon"];
  way["waterway"~"^(river|stream|canal|riverbank)$"];
  way["landuse"~"^(forest|reservoir|basin)$"];
  relation["landuse"="forest"]["type"="multipolygon"];
  way["leisure"~"^(park|garden|pitch|golf_course|playground|common)$"];
  relation["leisure"~"^(park|garden|golf_course)$"]["type"="multipolygon"];
  way["landuse"~"^(grass|meadow|village_green|recreation_ground|cemetery|farmland|greenhouse_horticulture|orchard|vineyard|allotments|construction|brownfield|quarry|railway|flowerbed)$"];
  relation["landuse"~"^(grass|meadow|farmland|greenhouse_horticulture|orchard|vineyard|cemetery)$"]["type"="multipolygon"];
  way["natural"~"^(beach|sand|dune|bare_rock|scree|shingle|scrub|heath|grassland|wetland|glacier|shrubbery)$"];
  relation["natural"~"^(beach|sand|bare_rock|scree|scrub|heath|grassland|wetland|glacier)$"]["type"="multipolygon"];
  way["amenity"="parking"]["parking"!~"^(underground|multi-storey)$"];
  way["place"="square"];
  way["amenity"~"^(hospital|university|college|school)$"];
  relation["amenity"~"^(hospital|university|college|school)$"]["type"="multipolygon"];
  way["landuse"~"^(harbour|port)$"];
  way["landuse"~"^(industrial|commercial|retail)$"];
  relation["landuse"~"^(industrial|commercial|retail|harbour|port)$"]["type"="multipolygon"];
  way["man_made"="container_terminal"];
  relation["man_made"="container_terminal"]["type"="multipolygon"];
  way["industrial"="port"];
  way["aeroway"~"^(aerodrome|runway|taxiway|apron|parking_position)$"];
  node["aeroway"~"^(parking_position|holding_position)$"];
  relation["aeroway"="aerodrome"]["type"="multipolygon"];
  way["man_made"="pier"];
  way["man_made"="quay"];
  way["barrier"~"^(fence|handrail|wall|retaining_wall|city_wall|jersey_barrier|guard_rail|hedge)$"];
  node["entrance"~"^(main|yes|office|staircase)$"];
""" + AIR_SELECTORS + """  way["aeroway"="helipad"];
  node["natural"="tree"];
  node["highway"~"^(crossing|traffic_signals|street_lamp|bus_stop)$"];
  node["amenity"="bench"];
""" + ART_SELECTORS + PROP_SELECTORS + """  node["barrier"="bollard"];
  node["name"]["amenity"];
  node["name"]["shop"];
  node["name"]["tourism"];
  node["name"]["office"];
  node["name"]["leisure"];
  node["name"]["craft"];
  node["name"]["healthcare"];
  node["name"]["historic"];
  node["public_transport"~"^(platform|station|stop_position)$"];
  node["railway"~"^(station|halt|tram_stop|subway_entrance)$"];
  node["amenity"~"^(bus_station|ferry_terminal|taxi)$"];
  node["addr:housenumber"];
  node(w.stores)["entrance"~"^(shop|loading|service)$"];
  node["highway"~"^(stop|give_way)$"];
);
out geom;
(
  way["name"]["amenity"]["amenity"!="fuel"][!"building"];
  way["name"]["shop"][!"building"];
  way["name"]["tourism"][!"building"];
  way["name"]["office"][!"building"];
  way["name"]["leisure"][!"building"];
  way["name"]["historic"][!"building"];
  way["public_transport"~"^(platform|station)$"][!"building"];
  relation["name"]["amenity"]["amenity"!="fuel"]["type"="multipolygon"][!"building"];
  relation["name"]["tourism"]["type"="multipolygon"][!"building"];
  relation["name"]["leisure"]["type"="multipolygon"][!"building"];
);
out tags center;"""


@dataclass
class Feature:
    kind: str  # building | building_part | road | rail | water | waterway | coastline | wood | park | tree | tree_row | barrier…
    geom: object  # geometría shapely en coordenadas locales (metros)
    tags: dict = field(default_factory=dict)
    osm_id: int = 0


def _complete(raw: bytes) -> bool:
    """Overpass responde 200 aunque se le acabe el tiempo o la memoria: lo avisa en ``remark``."""
    try:
        data = json.loads(raw)
    except ValueError:
        return False
    return "elements" in data and "error" not in str(data.get("remark", "")).lower()


def _legacy_query(query):
    """Recover only the offline cache key from main before the new OSM selectors."""
    query = query.replace(ART_SELECTORS, "").replace(AIR_SELECTORS, "").replace(PROP_SELECTORS, "")
    query = query.replace("|greenhouse_horticulture|", "|")
    start = query.index('(way["building"]["shop"')
    end = query.index('  way["building"];', start)
    old = query[:start] + "(\n" + query[end:]
    return "\n".join(
        line.replace('["amenity"!="fuel"]', '') for line in old.splitlines()
        if not line.startswith(('  node["entrance"', '  node(w.stores)', '  way["aeroway"="helipad"]'))
    )


def _query(fetcher: Fetcher, south: float, west: float, north: float, east: float, lat: float, lon: float, rounds: int) -> dict:
    query = QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}", lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    try:
        return json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query, rounds=rounds, check=_complete))
    except FetchError:
        if not getattr(fetcher, "offline", False):
            raise
        # Las escenas guardadas antes de incluir accesos siguen disponibles sin conexión.
        # Independent airport, prop, crop and graffiti releases can coexist in offline caches.
        keys = [query]
        for selector in (ART_SELECTORS, AIR_SELECTORS, PROP_SELECTORS, "|greenhouse_horticulture|"):
            keys.extend([key.replace(selector, "|" if selector.startswith("|") else "") for key in keys])
        for previous in (*keys[1:], _legacy_query(query)):
            if fetcher._read_cache("overpass:" + previous, _complete) is not None:
                return json.loads(fetcher.post_form(OVERPASS_URLS, {"data": previous}, cache_key="overpass:" + previous,
                                                    rounds=rounds, check=_complete))
        raise


STREET_ITEMS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
(
  node["amenity"~"^(waste_basket|bicycle_parking|post_box|drinking_water)$"];
);
out;"""
STREET_ITEMS = ("waste_basket", "bicycle_parking", "post_box", "drinking_water")


def fetch_street_items(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection) -> list[tuple]:
    """Mobiliario menor de OSM: [(tipo, Point, etiquetas)] para basureros, bicicleteros, buzones y bebederos.

    Va en una consulta aparte y opcional, como el tendido eléctrico: si no sale, el mapa se hace igual."""
    query = STREET_ITEMS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") == "node" and tags.get("amenity") in STREET_ITEMS and "lat" in el:
            x, y = proj.to_local(el["lat"], el["lon"])
            out.append((tags["amenity"], Point(float(x), float(y)), tags))
    return out


RAIL_ITEMS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
(
  node["railway"~"^(switch|buffer_stop|signal|level_crossing)$"];
);
out;"""
RAIL_ITEMS = ("switch", "buffer_stop", "signal", "level_crossing")


def fetch_rail_items(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection) -> list[tuple]:
    """Desvíos, topes, señales y pasos a nivel: [(tipo, Point, etiquetas)]. Consulta aparte y opcional."""
    query = RAIL_ITEMS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") == "node" and tags.get("railway") in RAIL_ITEMS and "lat" in el:
            x, y = proj.to_local(el["lat"], el["lon"])
            out.append((tags["railway"], Point(float(x), float(y)), tags))
    return out


def fetch_shelter(fetcher, bbox, proj):
    """Datos náuticos opcionales para el acabado. Mantiene la caché de la consulta principal."""
    bounds = ",".join(f"{v:.6f}" for v in bbox)
    extra = """     nwr["man_made"="crane"];nwr["amenity"="ferry_terminal"];
     nwr["seamark:harbour:category"];nwr["harbour:category"];way["cargo"]["harbour"];
     relation["type"="multipolygon"]["man_made"~"^(pier|breakwater)$"];
"""
    query = f"""[out:json][timeout:25][bbox:{bounds}];
    (way["man_made"="breakwater"];way["harbour"="yes"];way["leisure"="marina"];
{extra}     way["seamark:type"~"^(harbour|harbour_basin|marina|breakwater)$"];
     relation["type"="multipolygon"]["harbour"="yes"];relation["type"="multipolygon"]["leisure"="marina"];
     relation["type"="multipolygon"]["seamark:type"~"^(harbour|harbour_basin|marina)$"];);
    out geom;"""
    try:
        if getattr(fetcher, "offline", False) and not fetcher._read_cache("overpass:" + query, _complete):
            query = query.replace(extra, "")  # caché anterior a los multipolígonos náuticos
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query,
                                           rounds=1, timeout=30, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    result = []
    for el in data.get("elements", []):
        if el["type"] == "node" and "lat" in el:
            shapes = [Point(*proj.to_local(el["lat"], el["lon"]))]
        elif el["type"] == "relation":
            shapes = _relation_polygons(el, proj)
        else:
            pts = _coords(el.get("geometry", []), proj)
            if len(pts) < 2:
                continue
            shapes = _valid_polygons(Polygon(pts)) if len(pts) >= 4 and pts[0] == pts[-1] else [LineString(pts)]
        tags = el.get("tags", {})
        kind = "pier" if el["type"] == "relation" and tags.get("man_made") == "pier" else "shelter"
        result.extend(Feature(kind, g, tags, el.get("id", 0)) for g in shapes)
    return result


MOORINGS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
(
  way["leisure"="marina"];
  relation["leisure"="marina"]["type"="multipolygon"];
  way["mooring"];
  node["mooring"];
  node["seamark:type"~"^(mooring|berth)$"];
  way["seamark:type"="berth"];
);
out geom;"""


def fetch_moorings(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection) -> list[tuple]:
    """Dónde hay botes amarrados según OSM: [(tipo, geometría, etiquetas)] con tipo ``marina`` (área), ``line``
    (un borde de amarre) o ``point`` (un amarre suelto, una boya).

    Consulta aparte y opcional: si no sale, el mapa se hace igual, sin botes."""
    query = MOORINGS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if tags.get("mooring") == "no":
            continue
        etype = el.get("type")
        if etype == "node" and "lat" in el:
            x, y = proj.to_local(el["lat"], el["lon"])
            out.append(("point", Point(float(x), float(y)), tags))
        elif etype == "way":
            pts = _coords(el.get("geometry", []), proj)
            if len(pts) < 2:
                continue
            if tags.get("leisure") == "marina":
                if len(pts) >= 4 and pts[0] == pts[-1]:
                    out += [("marina", poly, tags) for poly in _valid_polygons(Polygon(pts))]
            else:
                out.append(("line", LineString(pts), tags))
        elif etype == "relation" and tags.get("leisure") == "marina":
            out += [("marina", poly, tags) for poly in _relation_polygons(el, proj)]
    return out


STADIUMS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
(
  way["leisure"="stadium"];
  relation["leisure"="stadium"]["type"="multipolygon"];
);
out geom;"""


def fetch_stadiums(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection) -> list[Feature]:
    """Recintos de estadio (``leisure=stadium``) como ``precinct``: los edificios que contienen son sus graderías.

    Consulta aparte y opcional: si no sale, el mapa se hace igual."""
    query = STADIUMS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") == "way":
            pts = _coords(el.get("geometry", []), proj)
            if len(pts) >= 4 and pts[0] == pts[-1]:
                out += [Feature("precinct", poly, tags, int(el.get("id", 0))) for poly in _valid_polygons(Polygon(pts))]
        elif el.get("type") == "relation":
            out += [Feature("precinct", poly, tags, int(el.get("id", 0))) for poly in _relation_polygons(el, proj)]
    return out


POWER_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
(
  node["power"~"^(pole|tower|portal|transformer|terminal)$"];
  way["power"~"^(line|minor_line|cable|substation|portal)$"];
  node["power"="generator"]["generator:source"="wind"];
  way["man_made"="pipeline"]["location"~"^(overground|overhead|above_ground)$"];
);
out geom;"""


@dataclass
class PowerData:
    """Lo que trae la consulta del tendido: líneas aéreas (tipo, LineString, etiquetas), apoyos (Point, tipo,
    etiquetas) y las demás instalaciones (``Feature``: subestaciones, transformadores, aerogeneradores, tramos
    subterráneos, ductos)."""

    lines: list = field(default_factory=list)
    poles: list = field(default_factory=list)
    extra: list = field(default_factory=list)

    def __iter__(self):  # ``lines, poles = fetch_power(...)`` sigue valiendo
        return iter((self.lines, self.poles))


def fetch_power(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection, rules=None) -> PowerData:
    """Tendido eléctrico del rectángulo (ver :class:`PowerData`).

    Va en una consulta aparte y opcional: si no sale, el mapa se hace igual, sin cables.
    """
    query = POWER_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    out = PowerData()
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return out  # sin conexión y sin caché: no es una falla, solo no hay cables
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return out
    if rules and rules.get("tags"):
        from .rules import apply_tags

        apply_tags(data, rules)
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        kind = tags.get("power")
        etype = el.get("type")
        osm_id = int(el.get("id", 0))
        if etype == "node" and "lat" in el:
            x, y = proj.to_local(el["lat"], el["lon"])
            point = Point(float(x), float(y))
            if kind in ("pole", "tower"):
                out.poles.append((point, kind, tags))
            elif kind in ("portal", "transformer", "terminal", "generator"):
                out.extra.append(Feature(kind, point, tags, osm_id))
        elif etype == "way":
            pts = _coords(el.get("geometry", []), proj)
            if len(pts) < 2:
                continue
            closed = len(pts) >= 4 and pts[0] == pts[-1]
            if kind in ("line", "minor_line"):
                if tags.get("location") in ("underground", "underwater"):
                    out.extra.append(Feature("cable", LineString(pts), tags, osm_id))
                else:
                    out.lines.append((kind, LineString(pts), tags))
            elif kind == "cable":
                out.extra.append(Feature("cable", LineString(pts), tags, osm_id))
            elif kind == "substation" and closed:
                out.extra += [Feature("substation", poly, tags, osm_id) for poly in _valid_polygons(Polygon(pts))]
            elif kind == "portal":
                out.extra.append(Feature("portal", LineString(pts), tags, osm_id))
            elif tags.get("man_made") == "pipeline":
                out.extra.append(Feature("pipeline", LineString(pts), tags, osm_id))
    return out


def fetch_osm(fetcher: Fetcher, south: float, west: float, north: float, east: float, depth: int = 0) -> dict:
    """Los datos de OpenStreetMap del rectángulo. Si la consulta entera no sale, se pide por cuartos y se une."""
    lat, lon = (south + north) / 2, (west + east) / 2
    side_m = (north - south) * 111_320.0
    can_split = depth < 2 and side_m > 600.0 and not getattr(fetcher, "offline", False)
    try:
        return _query(fetcher, south, west, north, east, lat, lon, rounds=2 if can_split else 4)
    except FetchError:
        if not can_split:
            raise
    seen: set[tuple[str, int]] = set()
    elements: list[dict] = []
    for s, w, n, e in ((south, west, lat, lon), (south, lon, lat, east), (lat, west, north, lon), (lat, lon, north, east)):
        for el in fetch_osm(fetcher, s, w, n, e, depth + 1)["elements"]:
            key = (el.get("type", ""), int(el.get("id", 0)))
            # Una vía que cruza dos cuartos llega entera en ambos; las áreas (país) se repiten igual.
            if key not in seen:
                seen.add(key)
                elements.append(el)
    return {"elements": elements}


def _classify(tags: dict, is_node: bool) -> str | None:
    if is_node:
        if tags.get("artwork_type") in ("graffiti", "mural"):
            return "wall_art"
        if tags.get("natural") == "tree":
            return "tree"
        if tags.get("highway") in ("crossing", "traffic_signals", "street_lamp", "bus_stop"):
            return tags["highway"]
        if tags.get("emergency") == "fire_hydrant" and tags.get("fire_hydrant:type") == "pillar":
            return "hydrant"
        if tags.get("man_made") == "planter":
            return "planter"
        if tags.get("amenity") == "bench":
            return "bench"
        if tags.get("barrier") == "bollard":
            return "bollard"
        if tags.get("aeroway") in ("parking_position", "holding_position"):
            return tags["aeroway"]
        if tags.get("highway") in ("stop", "give_way"):
            return tags["highway"]
        if tags.get("amenity") == "parking_entrance":
            return "parking_entrance"  # ahí no se estaciona en la calle (ver ``mapgen.curbside``)
        if tags.get("entrance") not in (None, "no") or tags.get("barrier") == "gate":
            return "entrance"
        return None
    if "building:part" in tags and tags["building:part"] != "no":
        return "building_part"
    if "building" in tags and tags["building"] != "no":
        return "building"
    aeroway = tags.get("aeroway")
    if aeroway in ("hangar", "terminal", "control_tower"):
        return "building"
    if aeroway == "taxilane":
        return "taxiway"
    if aeroway == "jet_bridge" and "highway" not in tags:
        return "jet_bridge"
    if aeroway in ("runway", "taxiway", "apron", "parking_position"):
        return aeroway
    if tags.get("man_made") == "pier":
        return "pier"
    if tags.get("man_made") == "quay":
        return "quay"  # borde de muelle dibujado: línea (o el anillo de un área) a lo largo del agua
    if tags.get("railway") == "platform" or (tags.get("public_transport") == "platform" and "highway" not in tags):
        return "platform"  # andén: área cerrada o línea a lo largo del borde
    if "highway" in tags:
        return "ground" if tags.get("area") == "yes" else "road"
    if tags.get("man_made") == "container_terminal" and tags.get("railway") == "container_terminal":
        return "landuse"  # terminal intermodal cerrado, no un riel perimetral
    if "railway" in tags:
        return "rail"
    natural = tags.get("natural")
    if natural == "coastline":
        return "coastline"
    if natural == "water" or tags.get("landuse") in ("reservoir", "basin") or tags.get("waterway") == "riverbank":
        return "water"
    if "waterway" in tags:
        return "waterway"
    if natural == "tree_row":
        return "tree_row"
    if natural == "wood" or tags.get("landuse") == "forest":
        return "wood"
    if tags.get("leisure") in ("park", "garden"):
        return "park"
    if ground_class(tags):
        return "ground"
    if (
        tags.get("amenity") in ("hospital", "university", "college", "school")
        or tags.get("landuse") in ("harbour", "port")
        or tags.get("industrial") == "port"
        or aeroway == "aerodrome"
    ):
        return "precinct"  # recinto: los edificios que contiene heredan su tipo
    if tags.get("landuse") in ("industrial", "commercial", "retail") or tags.get("man_made") == "container_terminal":
        return "landuse"  # solo un dato: suelo construido (ver ``mapgen.coast``); no cambia edificios ni suelo
    if tags.get("barrier"):
        return "barrier"  # un área con otro uso (un parque enrejado) conserva su tipo y su etiqueta ``barrier``
    return None


AREA_KINDS = {"air_pavement", "building", "building_part", "water", "wood", "park", "precinct", "apron", "ground", "landuse"}

# Qué material de suelo corresponde a cada etiqueta de OSM (ver ``mapgen.ground``).
_SURFACES = {
    "asphalt": "paved", "concrete": "concrete", "paving_stones": "paved", "sett": "paved", "cobblestone": "paved", "paved": "paved",
    "grass": "grass", "sand": "sand", "gravel": "gravel", "fine_gravel": "gravel", "compacted": "gravel", "pebblestone": "gravel",
    "dirt": "dirt", "ground": "dirt", "earth": "dirt", "mud": "dirt", "unpaved": "dirt", "rock": "rock", "snow": "snow", "ice": "snow",
    "artificial_turf": "grass", "clay": "dirt", "tartan": "paved",
}  # fmt: skip
_GROUND_TAGS = {
    "landuse": {
        "grass": "grass", "meadow": "grass", "village_green": "grass", "recreation_ground": "grass", "cemetery": "grass",
        "greenhouse_horticulture": "farmland", "farmland": "farmland", "orchard": "farmland", "vineyard": "farmland", "allotments": "farmland",
        "construction": "dirt", "brownfield": "dirt", "quarry": "rock", "railway": "gravel", "forest": "forest", "flowerbed": "dirt",
    },
    "natural": {
        "beach": "sand", "sand": "sand", "dune": "sand", "bare_rock": "rock", "scree": "rock", "shingle": "gravel",
        "scrub": "scrub", "heath": "scrub", "shrubbery": "scrub", "grassland": "grass", "wetland": "scrub", "glacier": "snow", "wood": "forest",
    },
    "leisure": {"park": "grass", "garden": "grass", "pitch": "grass", "golf_course": "grass", "playground": "dirt", "common": "grass"},
    "amenity": {"parking": "paved"},
    "place": {"square": "paved"},
    "aeroway": {"apron": "concrete"},
}  # fmt: skip


def ground_class(tags: dict) -> str | None:
    """Material del suelo según las etiquetas de un área de OSM, o ``None`` si no dice nada."""
    by_tag = None
    for key, table in _GROUND_TAGS.items():
        if tags.get(key) in table:
            by_tag = table[tags[key]]
            break
    if by_tag is None and tags.get("highway") and tags.get("area") == "yes":
        by_tag = "paved"
    if by_tag is None:
        return None
    return _SURFACES.get(tags.get("surface", ""), by_tag)


# Países donde se maneja por la izquierda (código ISO 3166-1).
LEFT_HAND_TRAFFIC = set(
    "AG AI AU BB BD BM BN BS BT BW CC CK CX CY DM FJ FK GB GD GG GY HK ID IE IM IN JE JM JP KE KI KN KY LC LK LS "
    "MO MS MT MU MV MW MY MZ NA NF NP NR NU NZ PG PK PN SB SC SG SH SR SZ TC TH TK TL TO TT TV TZ UG VC VG VI WS ZA ZM ZW".split()
)


def country_of(osm: dict) -> str:
    """Código ISO del país del punto elegido, si el servidor de OSM lo informó."""
    for el in osm.get("elements", []):
        if el.get("type") == "area":
            code = el.get("tags", {}).get("ISO3166-1", "")
            if len(code) == 2:
                return code.upper()
    return ""


def _coords(geometry: list, proj: Projection) -> list[tuple[float, float]]:
    pts = [p for p in geometry if p is not None]
    if not pts:
        return []
    x, y = proj.to_local([p["lat"] for p in pts], [p["lon"] for p in pts])
    return list(zip(x.tolist(), y.tolist()))


def _valid_polygons(geom, smallest: float = 0.5) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if not geom.is_valid:
        geom = shapely.make_valid(geom)
    out = []
    for g in getattr(geom, "geoms", [geom]):
        if isinstance(g, Polygon) and g.area > smallest:
            out.append(g)
        elif hasattr(g, "geoms"):
            out.extend(_valid_polygons(g, smallest))
    return out


def _relation_polygons(element: dict, proj: Projection) -> list[Polygon]:
    outers, inners = [], []
    for member in element.get("members", []):
        if member.get("type") != "way" or "geometry" not in member:
            continue
        pts = _coords(member["geometry"], proj)
        if len(pts) < 2:
            continue
        (inners if member.get("role") == "inner" else outers).append(LineString(pts))
    if not outers:
        return []
    outer = unary_union(list(polygonize(unary_union(outers))))
    if inners:
        holes = list(polygonize(unary_union(inners)))
        if holes:
            outer = outer.difference(unary_union(holes))
    return _valid_polygons(outer)


def parse_osm(data: dict, proj: Projection) -> list[Feature]:
    features: list[Feature] = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        etype = el.get("type")
        kind = _classify(tags, etype == "node")
        if kind is None:
            continue
        osm_id = int(el.get("id", 0))
        if etype == "node":
            x, y = proj.to_local(el["lat"], el["lon"])
            features.append(Feature(kind, Point(float(x), float(y)), tags, osm_id))
        elif etype == "way":
            pts = _coords(el.get("geometry", []), proj)
            if kind in ("runway", "taxiway") and tags.get("area") == "yes":
                kind = "air_pavement"
            if kind in ("pier", "platform") and len(pts) >= 4 and pts[0] == pts[-1]:
                for poly in _valid_polygons(Polygon(pts)):
                    features.append(Feature(kind, poly, tags, osm_id))
            elif kind in AREA_KINDS:
                if len(pts) >= 4 and pts[0] == pts[-1]:
                    # Una parte de edificio chica es un pilar que sostiene otra parte: se queda.
                    for poly in _valid_polygons(Polygon(pts), 0.04 if kind == "building_part" else 0.5):
                        features.append(Feature(kind, poly, tags, osm_id))
            elif len(pts) >= 2:
                features.append(Feature(kind, LineString(pts), tags, osm_id))
        elif etype == "relation" and (kind in AREA_KINDS or kind in ("pier", "platform")):
            for poly in _relation_polygons(el, proj):
                features.append(Feature(kind, poly, tags, osm_id))
    return features


_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")


def parse_length(value: str | None) -> float | None:
    """Lee una longitud de OSM en metros: '12', '12.5 m', "40'" (pies)."""
    if not value:
        return None
    match = _NUM.search(value)
    if not match:
        return None
    number = float(match.group(0).replace(",", "."))
    lowered = value.lower()
    if "'" in value or "ft" in lowered:
        number *= 0.3048
    return number


def sea_polygons(features: list[Feature], area: Polygon) -> list[Polygon]:
    """Mar dentro del área, a partir de ``natural=coastline``.

    En OSM la costa se dibuja con la tierra a la izquierda y el mar a la derecha.
    Se parte el área con las líneas de costa y se elige cada pedazo según el lado.
    """
    coast = [f.geom for f in features if f.kind == "coastline"]
    if not coast:
        return []
    lines = unary_union(coast).intersection(area)
    if lines.is_empty:
        return []
    faces = list(polygonize(unary_union([lines, area.boundary])))
    sea = []
    for face in faces:
        votes = 0.0
        for line in coast:
            xy = line.coords
            for (x0, y0), (x1, y1) in zip(xy[:-1], xy[1:]):
                length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
                if length < 1.0:
                    continue
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                rx, ry = (y1 - y0) / length, -(x1 - x0) / length  # hacia la derecha: el mar
                if face.contains(Point(mx + rx * 0.5, my + ry * 0.5)):
                    votes += length
                elif face.contains(Point(mx - rx * 0.5, my - ry * 0.5)):
                    votes -= length
        if votes > 0:
            sea.append(face)
    return sea
