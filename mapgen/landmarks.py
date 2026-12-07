"""Edificios reconocibles: qué son, cómo se ven y sus fotos de referencia.

De OpenStreetMap sale el tipo (iglesia, hospital, universidad, centro comercial,
terminal, puerto...). De Wikidata, cuando el edificio está enlazado, salen su foto
principal, altura, pisos y material. De la foto se toma el color de la fachada.
"""

from __future__ import annotations

import io
import json
import time
import math
import urllib.parse
from dataclasses import dataclass, field

import numpy as np
import shapely
from PIL import Image

from .fetch import FetchError, Fetcher
from .photos import _useful, facade_colours

SPARQL_URL = "https://query.wikidata.org/sparql?format=json&query="
FILE_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{name}?width={width}"

WORSHIP_BUILDINGS = {"church", "cathedral", "chapel", "basilica", "mosque", "synagogue", "temple", "shrine", "monastery"}
CIVIC_AMENITIES = {"townhall", "courthouse", "library", "theatre", "post_office", "fire_station", "police", "embassy",
                   "arts_centre", "community_centre", "public_building", "bank", "cinema"}  # fmt: skip
# Categoría -> estilo de fachada que se usa si nada más lo decide.
CATEGORY_STYLE = {
    "worship": "monumental",
    "heritage": "monumental",
    "civic": "monumental",
    "museum": "monumental",
    "hospital": "institutional",
    "education": "institutional",
    "stadium": "institutional",
    "mall": "retail",
    "airport": "office",
    "station": "office",
    "port": "industrial",
    "hotel": "office",
}
CATEGORY_NAMES = {
    "worship": "Templo", "heritage": "Patrimonio", "civic": "Edificio cívico", "museum": "Museo",
    "hospital": "Hospital", "education": "Educación", "stadium": "Estadio", "mall": "Centro comercial",
    "airport": "Aeropuerto", "station": "Estación", "port": "Puerto", "hotel": "Hotel",
}  # fmt: skip
MATERIAL_STYLE = {
    "brick": "brick", "ladrillo": "brick", "stone": "monumental", "sandstone": "monumental", "limestone": "monumental",
    "marble": "monumental", "granite": "monumental", "masonry": "monumental", "piedra": "monumental",
    "glass": "office", "vidrio": "office", "metal": "metal", "steel": "metal", "aluminium": "metal", "aluminum": "metal",
    "concrete": "concrete", "hormigón": "concrete", "wood": "wood", "timber": "wood", "madera": "wood",
}  # fmt: skip
HOUSING = {"house", "detached", "semidetached_house", "terrace", "apartments", "residential", "dormitory", "bungalow", "cabin"}


def material_style(tags: dict) -> str | None:
    """Estilo de fachada según el material que dice OSM (``building:material`` o ``building:facade:material``).

    En vivienda solo cuentan la madera y el ladrillo: un bloque de departamentos «de hormigón» va estucado y pintado,
    no con el hormigón a la vista de un edificio público."""
    kind = tags.get("building") or tags.get("building:part") or ""
    for key in ("building:facade:material", "building:material"):
        material = str(tags.get(key, "")).lower()
        if not material:
            continue
        for word, style in MATERIAL_STYLE.items():
            if word in material:
                if kind in HOUSING and style not in ("wood", "brick"):
                    return None
                return style
    return None


def category(tags: dict) -> str | None:
    """Tipo de edificio emblemático según sus etiquetas de OSM, o ``None``."""
    building = tags.get("building") or tags.get("building:part") or ""
    amenity = tags.get("amenity", "")
    if amenity == "place_of_worship" or building in WORSHIP_BUILDINGS:
        return "worship"
    if amenity in ("hospital", "clinic") or building == "hospital" or tags.get("healthcare") == "hospital":
        return "hospital"
    if amenity in ("university", "college", "school", "kindergarten") or building in ("university", "college", "school"):
        return "education"
    if tags.get("shop") in ("mall", "department_store", "supermarket") or building in ("retail", "supermarket", "mall"):
        return "mall"
    if tags.get("aeroway") in ("terminal", "hangar", "aerodrome") or building in ("hangar", "terminal"):
        return "airport"
    if tags.get("landuse") in ("harbour", "port") or tags.get("industrial") == "port" or tags.get("harbour") == "yes":
        return "port"
    if tags.get("railway") == "station" or tags.get("public_transport") == "station" or building in ("train_station", "transportation"):
        return "station"
    if tags.get("leisure") == "stadium" or building in ("stadium", "grandstand"):
        return "stadium"
    if tags.get("tourism") in ("museum", "gallery"):
        return "museum"
    if amenity in CIVIC_AMENITIES or building in ("civic", "government", "public") or tags.get("office") == "government":
        return "civic"
    if tags.get("historic") or tags.get("heritage") or tags.get("tourism") == "attraction":
        return "heritage"
    if tags.get("tourism") == "hotel" or building == "hotel":
        return "hotel"
    return None


@dataclass
class Landmark:
    index: int  # posición en la lista de edificios
    category: str
    name: str = ""
    wikidata: str = ""
    inherited: bool = False  # el tipo viene del recinto que lo contiene (campus, hospital, puerto)
    image: str = ""  # nombre del archivo en Wikimedia Commons
    commons_category: str = ""
    height: float | None = None
    floors: float | None = None
    materials: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    colour: np.ndarray | None = None
    matched_by_name: bool = False  # el enlace con Wikidata se dedujo por nombre y cercanía
    alt_names: tuple = ()  # el mismo nombre en otros idiomas
    tags: dict = field(default_factory=dict)  # etiquetas del edificio, con las del contorno si es una parte
    owner_tags: dict = field(default_factory=dict)  # las del recinto que lo contiene (campus, hospital), si lo heredó
    year: float | None = None  # año de construcción (Wikidata P571)
    photo_glass: bool = False  # la foto de referencia muestra un muro cortina

    @property
    def image_url(self) -> str:
        return FILE_URL.format(name=urllib.parse.quote(self.image.replace(" ", "_")), width=500) if self.image else ""

    @property
    def page_url(self) -> str:
        return "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(self.image.replace(" ", "_")) if self.image else ""


def find_landmarks(records: list[dict], areas: list) -> list[Landmark]:
    """Marca los edificios emblemáticos. ``areas`` son recintos (campus, hospitales, puertos)."""
    tree = shapely.STRtree([a.geom for a in areas]) if areas else None
    found = []
    for index, rec in enumerate(records):
        tags = rec["feat"].tags
        cat = category(tags)
        qid = tags.get("wikidata", "")
        inherited = False
        owner: dict = {}
        name = tags.get("name", "")
        if cat is None and (qid or tags.get("wikipedia")):
            cat = "heritage"
        if cat is None and tree is not None:
            for hit in tree.query(rec["poly"].representative_point(), predicate="within"):
                area = areas[int(hit)]
                cat = category(area.tags) or ("heritage" if area.tags.get("wikidata") else None)
                if cat:
                    name = name or area.tags.get("name", "")
                    if area.kind == "building":
                        # Parte de un edificio dibujado por piezas: es el mismo edificio.
                        qid = qid or area.tags.get("wikidata", "")
                        tags = {**area.tags, **tags}
                    else:
                        inherited = True
                        owner = area.tags
                    break
        if cat is None:
            continue
        image = ""
        commons = tags.get("wikimedia_commons", "")
        if commons.startswith("File:"):
            image = commons[5:]
        mark = Landmark(index, cat, name, qid if qid.startswith("Q") else "", inherited, image)
        # El mismo edificio puede llamarse distinto según el idioma: se comparan todos sus nombres.
        mark.tags = dict(tags)
        mark.owner_tags = dict(owner)
        mark.alt_names = tuple(sorted({v for k, v in tags.items() if v and v != name and (k.startswith("name:") or k in ("int_name", "official_name", "alt_name", "short_name"))}))
        found.append(mark)
    return found


_FIELDS = (
    "OPTIONAL { ?i wdt:P18 ?img } OPTIONAL { ?i wdt:P373 ?cat } OPTIONAL { ?i p:P2048/psn:P2048/wikibase:quantityAmount ?h } "
    "OPTIONAL { ?i wdt:P2048 ?hraw } "
    "OPTIONAL { ?i wdt:P1101 ?floors } OPTIONAL { ?i wdt:P186 ?mat } OPTIONAL { ?i wdt:P149 ?style } "
    'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,es". } }'
)
# La altura normalizada (psn:) viene siempre en metros aunque se haya cargado en pies; sin unidad, se usa la cruda.
_SELECT = "SELECT ?i ?loc ?img ?cat ?h ?hraw ?floors ?matLabel ?styleLabel WHERE { "
# El año de construcción va en una consulta aparte: si no responde (o no está en la caché), no se pierde lo demás.
_YEARS = "SELECT ?i ?year WHERE { VALUES ?i { %s } ?i wdt:P571 ?year }"
# Nombres en todos los idiomas de los lugares del área, para emparejar en cualquier país.
_NAMES = 'SELECT ?i ?loc (GROUP_CONCAT(DISTINCT ?l; separator="|") AS ?names) WHERE { '

# Palabras vacías en los idiomas más comunes: no cuentan al comparar nombres.
_STOPWORDS = set(
    "de del la las el los y en a al the of and at in on st le les du des et d l au aux der die das und von zu am im "
    "di il lo gli e della dei delle do da dos das o os as van het een den i och af".split()
)


def _sparql(fetcher: Fetcher, query: str) -> dict[str, dict]:
    raw = fetcher.get(SPARQL_URL + urllib.parse.quote(query))
    data: dict[str, dict] = {}
    for row in json.loads(raw)["results"]["bindings"]:
        entry = data.setdefault(row["i"]["value"].rsplit("/", 1)[1], {"mat": set(), "style": set(), "names": set()})
        if "img" in row:
            entry.setdefault("img", urllib.parse.unquote(row["img"]["value"].rsplit("/", 1)[1]))
        if "cat" in row:
            entry["cat"] = row["cat"]["value"]
        if "loc" in row and row["loc"]["value"].startswith("Point("):
            lon, lat = row["loc"]["value"][6:-1].split()
            entry["lonlat"] = (float(lon), float(lat))
        for key in ("h", "floors", "hraw"):
            try:
                if key in row:
                    entry.setdefault(key, float(row[key]["value"]))
            except ValueError:
                pass
        if "year" in row:
            try:  # "1163-01-01T00:00:00Z", o "-0447-..." antes de Cristo
                text = row["year"]["value"]
                entry.setdefault("year", float(text[: text.index("-", 1)]))
            except ValueError:
                pass
        if "names" in row:
            entry["names"].update(n for n in row["names"]["value"].split("|") if n)
        if "matLabel" in row:
            entry["mat"].add(row["matLabel"]["value"].lower())
        if "styleLabel" in row:
            entry["style"].add(row["styleLabel"]["value"])
    for entry in data.values():
        if "h" not in entry and "hraw" in entry:
            entry["h"] = entry["hraw"]
    return data


def _tokens(name: str) -> set[str]:
    import unicodedata

    # Se quitan los acentos pero se conservan las letras de cualquier alfabeto.
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(ch))
    words = "".join(ch if ch.isalnum() else " " for ch in plain).split()
    return {w for w in words if w not in _STOPWORDS}


def same_name(a: str, b: str) -> bool:
    """¿Dos nombres hablan del mismo lugar? Exige que el más corto esté casi entero en el otro."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    shared = ta & tb
    # Una palabra "con peso": más de tres letras, o dos signos en escrituras sin espacios (chino, japonés…).
    solid = any(len(w) > 3 or (len(w) >= 2 and not w.isascii()) for w in shared)
    return len(shared) / min(len(ta), len(tb)) >= 0.75 and solid and len(shared) >= min(2, len(ta), len(tb))


def fetch_wikidata(fetcher: Fetcher, landmarks: list[Landmark], bbox=None, positions: dict | None = None) -> None:
    """Completa foto, altura, pisos, material y estilo desde Wikidata.

    Los edificios enlazados en OSM (``wikidata=Q…``) se consultan directo. Los que solo
    tienen nombre se emparejan con los lugares de Wikidata que caen dentro del área
    (``bbox`` = sur, oeste, norte, este), por nombre y a menos de 250 m
    (``positions`` = índice de edificio -> (lat, lon)).
    """
    data: dict[str, dict] = {}
    ids = sorted({lm.wikidata for lm in landmarks if lm.wikidata})
    for start in range(0, len(ids), 150):
        values = " ".join("wd:" + q for q in ids[start : start + 150])
        data.update(_sparql(fetcher, _SELECT + "VALUES ?i { " + values + " } OPTIONAL { ?i wdt:P625 ?loc } " + _FIELDS))
    unlinked = [lm for lm in landmarks if not lm.wikidata and lm.name and not lm.inherited]
    if bbox and positions and unlinked:
        south, west, north, east = bbox
        area = (
            "SERVICE wikibase:box { ?i wdt:P625 ?loc . "
            f'bd:serviceParam wikibase:cornerSouthWest "Point({west:.5f} {south:.5f})"^^geo:wktLiteral ; '
            f'wikibase:cornerNorthEast "Point({east:.5f} {north:.5f})"^^geo:wktLiteral ' + "} "
        )
        nearby = _sparql(fetcher, _NAMES + area + "?i rdfs:label ?l } GROUP BY ?i ?loc")
        matched = []
        for lm in unlinked:
            lat, lon = positions[lm.index]
            best = None
            for qid, entry in nearby.items():
                if "lonlat" not in entry or not any(same_name(mine, name) for mine in (lm.name, *lm.alt_names) for name in entry["names"]):
                    continue
                dx = (entry["lonlat"][0] - lon) * 111320 * math.cos(math.radians(lat))
                dy = (entry["lonlat"][1] - lat) * 111320
                dist = math.hypot(dx, dy)
                if dist <= 250 and (best is None or dist < best[0]):
                    best = (dist, qid)
            if best:
                lm.wikidata, lm.matched_by_name = best[1], True
                matched.append(best[1])
        for start in range(0, len(set(matched)), 150):
            values = " ".join("wd:" + q for q in sorted(set(matched))[start : start + 150])
            data.update(_sparql(fetcher, _SELECT + "VALUES ?i { " + values + " } OPTIONAL { ?i wdt:P625 ?loc } " + _FIELDS))
    known = sorted({lm.wikidata for lm in landmarks if lm.wikidata in data})
    for start in range(0, len(known), 150):
        try:
            years = _sparql(fetcher, _YEARS % " ".join("wd:" + q for q in known[start : start + 150]))
        except (FetchError, ValueError, KeyError):
            break
        for qid, entry in years.items():
            if "year" in entry and qid in data:
                data[qid].setdefault("year", entry["year"])
    for lm in landmarks:
        entry = data.get(lm.wikidata)
        if not entry:
            continue
        lm.image = lm.image or entry.get("img", "")
        lm.commons_category = entry.get("cat", "")
        lm.height, lm.floors = entry.get("h"), entry.get("floors")
        lm.materials, lm.styles = sorted(entry["mat"]), sorted(entry["style"])
        lm.year = entry.get("year")


def colour_from_reference(image: np.ndarray) -> np.ndarray | None:
    """Color de fachada desde una foto del edificio, o ``None`` si la foto no sirve.

    Solo se confía en fotos de exterior y de día: deben mostrar cielo arriba.
    El edificio se busca en la franja central, bajo el cielo y sobre la calle.
    """
    h, w = image.shape[:2]
    top = image[: h // 3].reshape(-1, 3).astype(int)
    sky = ((top[:, 2] > top[:, 0] + 10) & (top[:, 2] >= top[:, 1]) & (top.max(axis=1) > 150)) | (top.min(axis=1) > 215)
    if sky.mean() < 0.06:
        return None
    centre = image[int(h * 0.3) : int(h * 0.78), int(w * 0.22) : int(w * 0.78)].reshape(-1, 3)
    if _useful(centre).mean() < 0.35:
        return None
    result = facade_colours({0: [centre[:: max(1, len(centre) // 6000)]]})
    return result[0]["colour"] if 0 in result else None


def glass_from_reference(image: np.ndarray) -> bool:
    """¿La foto muestra un muro cortina? Mucho vidrio azulado o verdoso, oscuro o medio, en el centro de la foto,
    bajo un cielo que se distingue (más claro que el vidrio). Sirve para dibujar de vidrio un edificio que OSM y
    Wikidata no dicen de qué es."""
    h, w = image.shape[:2]
    top = image[: h // 4].reshape(-1, 3).astype(int)
    sky_light = float(top.max(axis=1).mean()) if len(top) else 0.0
    centre = image[int(h * 0.35) : int(h * 0.8), int(w * 0.25) : int(w * 0.75)].reshape(-1, 3).astype(int)
    if not len(centre) or sky_light < 140:
        return False
    r, g, b = centre[:, 0], centre[:, 1], centre[:, 2]
    value = centre.max(axis=1)
    glass = (b >= r + 12) & (np.maximum(g, b) >= r + 12) & (value >= 35) & (value <= min(205, sky_light - 20))
    return bool(glass.mean() >= 0.45)


def colours_from_references(fetcher: Fetcher, landmarks: list[Landmark], budget_s: float = 45.0) -> list[str]:
    """Baja la foto de referencia de cada edificio emblemático y le saca el color."""
    notes = []
    todo = [lm for lm in landmarks if lm.image and not lm.inherited]
    urls = list(dict.fromkeys(lm.image_url for lm in todo))  # un edificio dibujado por partes comparte foto
    blobs: dict[str, bytes | None] = {}
    started = time.time()
    for start in range(0, len(urls), 4):
        if time.time() - started > budget_s:
            notes.append(f"Se alcanzó el tiempo máximo para fotos de referencia ({budget_s:.0f} s); el resto queda con su color de paleta")
            break
        batch = urls[start : start + 4]
        got = fetcher.get_many(batch, workers=2, allow_404=True, skip_errors=True, retries=2)
        blobs.update(zip(batch, got))
        if len(batch) >= 3 and not any(got):
            # El servidor de fotos no está respondiendo (o pide ir más lento): no se insiste.
            notes.append("El servidor de fotos de referencia dejó de responder; el resto de los edificios queda con su color de paleta")
            break
    colours: dict[str, np.ndarray | None] = {}
    glassy: dict[str, bool] = {}
    for url, blob in blobs.items():
        if blob:
            try:
                picture = np.asarray(Image.open(io.BytesIO(blob)).convert("RGB"))
                colours[url] = colour_from_reference(picture)
                glassy[url] = glass_from_reference(picture)
            except OSError:
                colours[url] = None
    for lm in todo:
        lm.colour = colours.get(lm.image_url)
        lm.photo_glass = glassy.get(lm.image_url, False)
    failed = sum(1 for url in blobs if not blobs[url])
    if failed:
        notes.append(f"No se pudieron bajar {failed} fotos de referencia")
    return notes


def facade_style(lm: Landmark, tags: dict, fallback: str) -> str:
    """Estilo de fachada: primero el material, después el tipo de edificio."""
    materials = [tags.get("building:material", "").lower(), *lm.materials]
    for material in materials:
        for word, style in MATERIAL_STYLE.items():
            if word in material:
                return style
    if lm.inherited and fallback in ("industrial", "office"):
        return fallback
    if lm.photo_glass and lm.category not in ("worship", "monument", "heritage"):
        return "office"  # sin material escrito, la foto muestra vidrio
    return CATEGORY_STYLE.get(lm.category, fallback)


# Lo que más ayuda a reconocer un edificio emblemático, con la etiqueta de OSM que lo dice.
REPORT_CHECKS = (
    ("altura", "height o building:levels"),
    ("material", "building:material"),
    ("color", "building:colour"),
    ("forma del techo", "roof:shape"),
    ("enlace a Wikidata", "wikidata"),
)


def recognisability(lm: Landmark, tags: dict, colour_source: str, latlon) -> dict:
    """Qué datos tiene y cuáles le faltan a un edificio emblemático para reconocerse, con un enlace para agregarlos en
    OpenStreetMap. Lo que sale de otra fuente (Wikidata, la foto de referencia) cuenta como dato."""
    has = {
        "altura": bool(tags.get("height") or tags.get("building:levels") or lm.height or lm.floors),
        "material": bool(tags.get("building:material") or tags.get("building:facade:material") or lm.materials),
        "color": bool(tags.get("building:colour") or tags.get("building:color")) or colour_source not in ("", "paleta"),
        "forma del techo": bool(tags.get("roof:shape")) or lm.category not in ("worship", "heritage", "civic", "museum"),
        "enlace a Wikidata": bool(lm.wikidata),
    }
    missing = [f"{what} ({tag})" for what, tag in REPORT_CHECKS if not has[what]]
    lat, lon = (float(v) for v in latlon)
    return {
        "data_score": round(sum(has.values()) / len(has), 2),
        "missing": missing,
        "edit_url": f"https://www.openstreetmap.org/edit#map=19/{lat:.6f}/{lon:.6f}" if missing else "",
    }


def try_wikidata(fetcher: Fetcher, landmarks: list[Landmark], bbox=None, positions=None) -> list[str]:
    try:
        fetch_wikidata(fetcher, landmarks, bbox, positions)
    except (FetchError, ValueError, KeyError) as exc:
        return [f"Wikidata no respondió: {exc}"]
    return []
