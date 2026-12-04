"""Edificios que OpenStreetMap no tiene, desde un catálogo abierto de huellas.

Microsoft publica las plantas de más de mil millones de edificios de todo el mundo,
detectadas automáticamente en imágenes aéreas (Global ML Building Footprints, licencia ODbL).
Son menos precisas que un edificio dibujado a mano, así que solo se usan donde OSM no tiene nada.

Los datos vienen en archivos por zona (una "quadkey" de nivel 9, unos 80 km de lado).
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import math
import re

from shapely.geometry import shape

from .fetch import Fetcher

INDEX_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
ATTRIBUTION = "Edificios que faltan en OSM: Microsoft Global ML Building Footprints (ODbL)"
MAX_FILE_MB = 400.0
_FIRST_POINT = re.compile(rb'"coordinates":\s*\[+\s*(-?[\d.]+),\s*(-?[\d.]+)')


def quadkey(lat: float, lon: float, zoom: int = 9) -> str:
    n = 2**zoom
    x = min(n - 1, max(0, int((lon + 180.0) / 360.0 * n)))
    y = min(n - 1, max(0, int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)))
    return "".join(str(((x >> i) & 1) + 2 * ((y >> i) & 1)) for i in range(zoom - 1, -1, -1))


def _size_mb(text: str) -> float:
    match = re.match(r"([\d.]+)\s*([KMG]?)B", text.strip(), re.I)
    if not match:
        return 0.0
    return float(match.group(1)) * {"": 1e-6, "K": 1e-3, "M": 1.0, "G": 1e3}[match.group(2).upper()]


def read_buildings(raw: bytes, bbox: tuple[float, float, float, float]) -> list[dict]:
    """Edificios de un archivo (GeoJSON por línea, comprimido) dentro de ``bbox`` = (sur, oeste, norte, este)."""
    south, west, north, east = bbox
    margin = 0.002  # el primer vértice puede quedar apenas fuera del área
    found = []
    with gzip.open(io.BytesIO(raw)) as lines:
        for line in lines:
            first = _FIRST_POINT.search(line)
            if not first:
                continue
            lon, lat = float(first.group(1)), float(first.group(2))
            if not (west - margin <= lon <= east + margin and south - margin <= lat <= north + margin):
                continue
            try:
                feature = json.loads(line)
                geom = shape(feature["geometry"])
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if geom.geom_type != "Polygon" or geom.is_empty:
                continue
            props = feature.get("properties") or {}
            height = props.get("height")
            found.append({"ring": [[round(x, 7), round(y, 7)] for x, y in geom.exterior.coords], "height": height if isinstance(height, (int, float)) and height > 0 else None})
    return found


def fetch_buildings(fetcher: Fetcher, bbox: tuple[float, float, float, float]) -> tuple[list[dict], list[str]]:
    """Huellas de edificios dentro del área. Devuelve (edificios, avisos). Cada edificio: ``ring`` (lon, lat) y ``height``."""
    south, west, north, east = bbox
    key = f"mlbuildings:{south:.5f},{west:.5f},{north:.5f},{east:.5f}"
    cached = fetcher._read_cache(key)
    if cached is not None:
        return json.loads(cached), []
    keys = {quadkey(lat, lon) for lat in (south, north) for lon in (west, east)}
    index = fetcher.get(INDEX_URL).decode("utf-8", "ignore")
    rows = [row for row in csv.DictReader(io.StringIO(index)) if row.get("QuadKey") in keys and row.get("Url")]
    notes, found = [], []
    for row in rows:
        if _size_mb(row.get("Size", "")) > MAX_FILE_MB:
            notes.append("El catálogo de huellas de edificios de esta zona es demasiado grande y no se usó")
            continue
        found += read_buildings(fetcher.get(row["Url"]), bbox)
    fetcher._write_cache(key, json.dumps(found).encode())
    return found, notes
