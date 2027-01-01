"""Logos de marca para los letreros: lo que hace reconocible un local o un centro comercial.

Un local con ``brand:wikidata=Q…`` en OpenStreetMap (lo pone el Name Suggestion Index en casi todas las cadenas) o un
edificio con ``wikidata=Q…`` lleva en Wikidata su logo (propiedad P154), un archivo de Wikimedia Commons. Commons solo
guarda archivos de licencia libre; la licencia y el autor de cada logo quedan en la atribución del mapa. Las marcas
registradas siguen siendo de sus dueños.

Cada logo va sobre un panel del color que lo rodea en el letrero real (blanco si el logo es oscuro y sin fondo,
oscuro si es claro), en un atlas de casilleros cuadrados; el letrero toma la proporción del logo.
"""

from __future__ import annotations

import html
import io
import json
import re
import urllib.parse
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from .fetch import Fetcher, FetchError

SPARQL_URL = "https://query.wikidata.org/sparql?format=json&query="
FILE_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{name}?width={width}"
INFO_URL = "https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo&iiprop=extmetadata&titles="
CELL = 256  # píxeles por casillero del atlas
MARGIN = 0.12  # aire alrededor del logo, en fracción de su lado mayor
QID = re.compile(r"^Q[1-9][0-9]*$")
MAX_ANCHORS = 8  # letreros de tiendas ancla por centro comercial
MAX_INSTITUTIONS = 30  # instituciones por mapa que se buscan en Wikidata
BIG_STORE_AREA = 1500.0  # m²: un edificio así de grande con una tienda ancla lleva su letrero grande
# Rubros que en un centro comercial son tiendas ancla, con letrero propio en la fachada.
ANCHOR_SHOPS = {"department_store", "supermarket", "hypermarket", "doityourself", "furniture", "wholesale"}
ANCHOR_AMENITIES = {"cinema", "theatre", "casino"}


def is_anchor(tags: dict) -> bool:
    """¿Es una tienda ancla (gran tienda, supermercado, cine) con nombre o marca?"""
    named = bool(tags.get("name") or tags.get("brand"))
    return named and (tags.get("shop") in ANCHOR_SHOPS or tags.get("amenity") in ANCHOR_AMENITIES)


@dataclass
class Logo:
    qid: str
    file: str
    image: Image.Image  # RGBA
    licence: str = ""
    author: str = ""
    panel: tuple[int, int, int] = (245, 245, 242)
    aspect: float = 1.0  # ancho / alto del panel
    uv: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    users: list = field(default_factory=list)

    local: bool = False
    photograph: bool = False

    @property
    def page(self) -> str:
        if self.local:
            return ""
        return "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(self.file.replace(" ", "_"))


def qids_of(tags: dict, keys=("brand:wikidata", "operator:wikidata", "wikidata")) -> list[str]:
    """Identificadores de Wikidata de un elemento, en orden de preferencia (``a;b`` vale por dos)."""
    out = []
    for key in keys:
        for q in str(tags.get(key) or "").split(";"):
            q = q.strip()
            if QID.match(q) and q not in out:
                out.append(q)
    return out


def panel_colour(image: Image.Image) -> tuple[int, int, int]:
    """Color del panel detrás del logo.

    Un logo con fondo propio (sin transparencia en el borde) se ve sobre ese mismo color. Uno sin fondo va sobre blanco
    si su dibujo es oscuro o de color, y sobre gris oscuro si es casi blanco (letras blancas pensadas para un fondo de
    color)."""
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float32)
    alpha = rgba[..., 3] / 255.0
    border = np.concatenate([rgba[0], rgba[-1], rgba[:, 0], rgba[:, -1]])
    if (border[:, 3] > 200).mean() > 0.8:
        return tuple(int(v) for v in np.median(border[border[:, 3] > 200, :3], axis=0))
    ink = rgba[alpha > 0.5, :3]
    if len(ink) == 0:
        return (245, 245, 242)
    luminance = ink @ np.array([0.3, 0.59, 0.11]) / 255.0
    return (36, 38, 42) if np.median(luminance) > 0.82 else (245, 245, 242)


def brand_colour(image: Image.Image) -> tuple[float, float, float] | None:
    """Color de la marca (RGB lineal 0..1): el tono saturado que más ocupa en el logo; None si el logo es gris."""
    rgba = np.asarray(image.convert("RGBA").resize((96, max(1, int(96 * image.height / max(1, image.width))))), dtype=np.float32)
    px = rgba[rgba[..., 3] > 128, :3] / 255.0
    if len(px) < 20:
        return None
    hi, lo = px.max(axis=1), px.min(axis=1)
    sat = (hi - lo) / np.maximum(hi, 1e-6)
    vivid = px[(sat > 0.4) & (hi > 0.25)]
    if len(vivid) < max(20, 0.08 * len(px)):
        return None
    # Tono dominante en 12 sectores del círculo de color.
    r, g, b = vivid[:, 0], vivid[:, 1], vivid[:, 2]
    hue = (np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) + 360.0) % 360.0
    sector = (hue // 30).astype(int)
    best = np.bincount(sector, minlength=12).argmax()
    rgb = np.median(vivid[sector == best], axis=0)
    return tuple(float(c) ** 2.2 for c in rgb)


def _trim(image: Image.Image) -> Image.Image:
    """Recorta el borde vacío (transparente o del mismo color que la esquina)."""
    rgba = image.convert("RGBA")
    arr = np.asarray(rgba, dtype=np.int16)
    corner = arr[0, 0]
    if corner[3] < 30:
        mask = arr[..., 3] > 30
    else:
        mask = np.abs(arr[..., :3] - corner[:3]).max(axis=2) > 24
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return rgba
    return rgba.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))


# Tipos de edificio emblemático cuyo dueño (universidad, hospital, municipio, museo, hotel) suele tener logo en la fachada.
INSTITUTIONS = ("education", "hospital", "civic", "museum", "hotel")


def name_candidates(tags: dict) -> list[str]:
    """Nombres con que buscar en Wikidata a la institución dueña de un recinto: su operador y el comienzo de su
    nombre («Inacap Santiago Sur» -> «Inacap Santiago Sur», «Inacap Santiago», «Inacap»)."""
    out = []
    for key in ("operator", "brand", "short_name", "name"):
        raw = " ".join(str(tags.get(key) or "").split())
        if not raw:
            continue
        words = raw.split(" ")
        for n in range(len(words), 0, -1):
            cand = " ".join(words[:n]).strip(" ,-")
            if len(cand) >= 3 and cand not in out:
                out.append(cand)
            if key != "name":
                break
    return out[:8]


def resolve_names(fetcher: Fetcher, names, country: str) -> dict[str, str]:
    """Elementos de Wikidata con logo cuyo nombre o alias es exactamente uno de ``names`` y que son de ``country``
    (código ISO de dos letras). Un nombre que calza con varios elementos distintos se descarta: mejor sin logo que con
    uno ajeno. Devuelve {nombre: Q…}."""
    names = sorted({n for n in names if n})
    if not names or not country or len(country) != 2:
        return {}
    found: dict[str, set] = {}
    for start in range(0, len(names), 8):
        values = []
        for n in names[start : start + 8]:
            for v in {n, n.upper(), n.title()}:
                for lang in ("es", "en", "mul"):
                    values.append(json.dumps(v, ensure_ascii=False) + "@" + lang)
        query = ("SELECT ?n ?i WHERE { VALUES ?n { " + " ".join(values) + " } ?i rdfs:label|skos:altLabel ?n . "
                 "?i wdt:P154 ?logo . ?i wdt:P17 ?c . ?c wdt:P297 \"" + country.upper() + "\" . }")
        try:
            rows = json.loads(fetcher.get(SPARQL_URL + urllib.parse.quote(query)))["results"]["bindings"]
        except (FetchError, ValueError, KeyError, TypeError):
            continue
        for row in rows:
            text = row["n"]["value"].lower()
            for n in names:
                if n.lower() == text:
                    found.setdefault(n, set()).add(row["i"]["value"].rsplit("/", 1)[1])
    return {n: next(iter(q)) for n, q in found.items() if len(q) == 1}


def _plain(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())[:120]


def fetch_logos(fetcher: Fetcher, qids, width: int = 512) -> dict[str, Logo]:
    """Logos (P154) de los elementos de Wikidata pedidos, con su licencia. Lo que no se consigue se omite."""
    qids = sorted({q for q in qids if QID.match(q)})
    files: dict[str, str] = {}
    for start in range(0, len(qids), 150):
        values = " ".join("wd:" + q for q in qids[start : start + 150])
        query = "SELECT ?i ?logo WHERE { VALUES ?i { " + values + " } ?i wdt:P154 ?logo }"
        try:
            rows = json.loads(fetcher.get(SPARQL_URL + urllib.parse.quote(query)))["results"]["bindings"]
        except (FetchError, ValueError, KeyError, TypeError):
            continue
        for row in rows:
            qid = row["i"]["value"].rsplit("/", 1)[1]
            files.setdefault(qid, urllib.parse.unquote(row["logo"]["value"].rsplit("/", 1)[1]))
    if not files:
        return {}
    meta: dict[str, tuple[str, str]] = {}
    names = sorted(set(files.values()))
    for start in range(0, len(names), 40):
        titles = "|".join("File:" + n for n in names[start : start + 40])
        try:
            pages = json.loads(fetcher.get(INFO_URL + urllib.parse.quote(titles)))["query"]["pages"]
        except (FetchError, ValueError, KeyError, TypeError):
            continue
        for page in pages.values():
            info = (page.get("imageinfo") or [{}])[0].get("extmetadata", {})
            name = page.get("title", "").split(":", 1)[-1]
            meta[name] = (_plain(info.get("LicenseShortName", {}).get("value", "")), _plain(info.get("Artist", {}).get("value", "")))
    urls = {qid: FILE_URL.format(name=urllib.parse.quote(name.replace(" ", "_")), width=width) for qid, name in files.items()}
    order = sorted(urls)
    try:
        blobs = fetcher.get_many([urls[q] for q in order], allow_404=True, skip_errors=True)
    except FetchError:
        return {}
    logos = {}
    for qid, blob in zip(order, blobs):
        if not blob:
            continue
        try:
            image = _trim(Image.open(io.BytesIO(blob)).convert("RGBA"))
        except Exception:
            continue
        if min(image.size) < 4:
            continue
        name = files[qid]
        licence, author = meta.get(name, meta.get(name.replace("_", " "), ("", "")))
        logos[qid] = Logo(qid, name, image, licence, author, panel_colour(image))
    return logos


def atlas(logos: list[Logo]) -> tuple[bytes, bytes]:
    """Atlas con un logo por casillero cuadrado, cada uno sobre su panel. Fija ``uv`` y ``aspect`` de cada logo.

    Devuelve el atlas en PNG y su versión para el brillo nocturno en JPEG. De noche brilla el logo, no el panel
    entero: sobre un panel oscuro solo se encienden las letras (como las letras corpóreas iluminadas); un panel claro
    es una caja de luz y brilla apenas, para que el logo se siga leyendo."""
    cols = max(1, int(np.ceil(np.sqrt(len(logos)))))
    rows = max(1, -(-len(logos) // cols))
    sheet = Image.new("RGB", (cols * CELL, rows * CELL), (40, 40, 40))
    night = Image.new("RGB", sheet.size, (0, 0, 0))
    for k, logo in enumerate(logos):
        x0, y0 = (k % cols) * CELL, (k // cols) * CELL
        w, h = logo.image.size
        pad = MARGIN * max(w, h)
        pw, ph = w + 2 * pad, h + 2 * pad
        # Ni más alargado que 6:1 ni más alto que 1:2: un letrero real no es una tira ni un poste.
        pw, ph = max(pw, ph * 0.5), max(ph, pw / 6.0)
        scale = (CELL - 4) / max(pw, ph)
        bw, bh = max(2, int(round(pw * scale))), max(2, int(round(ph * scale)))
        bx, by = x0 + (CELL - bw) // 2, y0 + (CELL - bh) // 2
        panel = Image.new("RGB", (bw, bh), logo.panel)
        art = logo.image.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.LANCZOS)
        panel.paste(art, ((bw - art.width) // 2, (bh - art.height) // 2), art)
        sheet.paste(panel, (bx, by))
        light_panel = float(np.mean(logo.panel)) >= 170
        lit = Image.new("RGB", (bw, bh), tuple(int(c * 0.3) for c in logo.panel) if light_panel else (0, 0, 0))
        lit.paste(art, ((bw - art.width) // 2, (bh - art.height) // 2), art)
        night.paste(lit, (bx, by))
        W, H = sheet.size
        inset = 1.0  # medio píxel adentro para que el filtrado no traiga el gris vecino
        logo.uv = ((bx + inset) / W, (by + inset) / H, (bx + bw - inset) / W, (by + bh - inset) / H)
        logo.aspect = bw / bh
    out, glow = io.BytesIO(), io.BytesIO()
    sheet.save(out, "PNG", optimize=True)
    night.save(glow, "JPEG", quality=85)
    return out.getvalue(), glow.getvalue()


def attribution(logos) -> str:
    """Una línea para la atribución del mapa."""
    parts = []
    for logo in sorted(logos, key=lambda l: l.file):
        bits = [logo.file + (" (catálogo local)" if logo.local else " (Commons)")]
        if logo.author:
            bits.append(logo.author)
        if logo.licence:
            bits.append(logo.licence)
        parts.append(", ".join(bits))
    return "Logos (marcas registradas de sus dueños): " + "; ".join(parts)


def chain(tags):
    """Exact brand within a trade. Branch names and operators are not brands."""
    name = " ".join(str(tags.get("brand") or "").casefold().split())
    shop = tags.get("shop")
    return (shop, name) if name and shop and shop not in ("no", "vacant") else None


def branch_ids(stores):
    known = {}
    for tags in stores:
        key = chain(tags)
        if key:
            known.setdefault(key, set()).update(qids_of(tags, ("brand:wikidata",)))
    return known


def local_logos(entries, country):
    import base64

    logos = {}
    for row in entries:
        key = chain(row)
        if not key or not country or row["country"].upper() != country.upper():
            continue
        qid = row.get("qid", "")
        if (qid and not QID.fullmatch(qid)) or not row["credit"].strip():
            raise ValueError("Invalid logo identity or credit")
        if len(row["png"]) > 1600000:
            raise ValueError("Oversize logo")
        with Image.open(
            io.BytesIO(base64.b64decode(row["png"], validate=True)), formats=["PNG"]
        ) as src:
            if max(src.size) > 512 or min(src.size) < 4:
                raise ValueError("Invalid logo dimensions")
            image = src.convert("RGBA")
        logo = Logo(
            qid,
            row["brand"],
            image,
            author=row["credit"],
            panel=panel_colour(image),
            local=True,
        )
        logos.setdefault(key, []).append(logo)
    return logos


def branch_logo(tags, known, catalog, remote):
    key = chain(tags)
    if not key:
        return None
    ids = set(qids_of(tags, ("brand:wikidata",))) or known.get(key, set())
    if len(ids) > 1:
        return None
    qid = next(iter(ids), "")
    choices = [item for item in catalog.get(key, []) if item.qid == qid]
    if len(choices) == 1:
        return choices[0]
    return remote.get(qid)
