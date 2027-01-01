"""Letreros de estaciones: el nombre de la estación y el logo de su red en los accesos y en los andenes.

Reglas generales, para cualquier red de metro, tren o tranvía:

* el nombre sale de la estación más cercana (``railway=station|halt`` o ``public_transport=station``) a menos de
  ``REACH`` metros; si no hay, del nombre del propio acceso o andén;
* el logo es el de la red o del operador (``network:wikidata``, ``operator:wikidata``), de la estación o del acceso,
  y se baja de Wikidata (P154) como los logos de las marcas;
* en un acceso suelto (el tótem junto a la vereda) el logo va en las cuatro caras del cubo y el nombre en una placa
  bajo él; en un acceso dentro de un edificio, el nombre va sobre el vano;
* en un andén al aire libre va una placa con el nombre cada ``BOARD_EVERY`` metros, colgada de dos postes y legible
  desde los dos lados (desde el andén y desde el tren).
"""

from __future__ import annotations

import json
import math

import numpy as np
from shapely.geometry import Point, Polygon

from . import props
from .fetch import FetchError, Fetcher
from .geo import Projection
from .gltf import MeshBuilder
from .osm import OVERPASS_URLS, _complete

QUERY = """[out:json][timeout:30][bbox:{s},{w},{n},{e}];
(
  node["railway"~"^(station|halt)$"]["name"];
  way["railway"~"^(station|halt)$"]["name"];
  node["public_transport"="station"]["name"];
  way["public_transport"="station"]["name"];
);
out tags center;"""

REACH = 400.0  # m: un acceso o un andén más lejos que esto de la estación no toma su nombre
BOARD_EVERY = 45.0  # m entre placas a lo largo de un andén
BOARD_WIDTH = 2.6
BOARD_HEIGHT = 0.55
BOARD_LIFT = 2.4  # sobre el piso del andén
NETWORK_KEYS = ("network:wikidata", "operator:wikidata")
SIGN_SEED = 1  # casillero azul oscuro con letras blancas de ``streetlife.SIGN_PALETTE``
POLE = (0.5, 0.52, 0.55)


def fetch(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection) -> list[tuple[Point, dict]]:
    """Estaciones con nombre en el recuadro (en coordenadas locales). Si la consulta no sale, ninguna."""
    query = QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=35.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        where = el if "lat" in el else el.get("center")
        if not where or not tags.get("name"):
            continue
        x, y = proj.to_local(where["lat"], where["lon"])
        out.append((Point(float(x), float(y)), tags))
    return out


def station_for(point: Point, stations: list[tuple[Point, dict]], reach: float = REACH) -> dict | None:
    """Las etiquetas de la estación con nombre más cercana a ``point``, o ``None`` si no hay ninguna a ``reach``."""
    best, best_d = None, reach
    for where, tags in stations:
        d = where.distance(point)
        if d <= best_d:
            best, best_d = tags, d
    return best


def name_of(own_tags: dict, station: dict | None) -> str | None:
    """El nombre que lleva el letrero: el de la estación, o el del acceso o andén si no hay estación cerca."""
    if station is not None and station.get("name"):
        return station["name"]
    return own_tags.get("name") or None


def network_qids(*tagsets) -> list[str]:
    """Los Q de la red o del operador, en orden y sin repetir, de las etiquetas que se den (las que falten, ``None``)."""
    out: list[str] = []
    for tags in tagsets:
        for key in NETWORK_KEYS:
            for q in (tags or {}).get(key, "").split(";"):
                q = q.strip()
                if q.startswith("Q") and q[1:].isdigit() and q not in out:
                    out.append(q)
    return out


def board_spots(poly: Polygon, every: float = BOARD_EVERY) -> list[tuple[np.ndarray, np.ndarray]]:
    """(centro, dirección a lo largo) de las placas de un andén: por su eje largo, repartidas cada ``every`` metros."""
    box = poly.minimum_rotated_rectangle
    if box.geom_type != "Polygon":
        return []
    pts = np.asarray(box.exterior.coords)[:4]
    sides = [pts[(i + 1) % 4] - pts[i] for i in range(4)]
    k = int(np.argmax([np.hypot(*v) for v in sides[:2]]))
    long_side, short_side = sides[k], sides[k + 1]
    length = float(np.hypot(*long_side))
    if length < 8.0:
        return []
    along = long_side / length
    mid_a = pts[k] + short_side / 2  # el eje largo, de punta a punta
    count = max(1, int(length // every))
    out = []
    for i in range(count):
        c = mid_a + along * length * (i + 0.5) / count
        if poly.buffer(-0.3).contains(Point(*c)):
            out.append((c, along))
    return out


def board_poles(mesh: MeshBuilder, centre, along, ground: float, top: float, wide: float) -> None:
    """Dos postes delgados que sostienen una placa entre ``ground`` y ``top``."""
    colour = np.array(POLE, dtype=np.float32)
    for side in (-1.0, 1.0):
        foot = np.asarray(centre) + np.asarray(along) * side * wide * 0.42
        props.tube(mesh, [[*foot, ground], [*foot, top]], 0.05, 6, colour)


def two_faces(add, centre, along, wide: float, z0: float, uv, tall: float) -> None:
    """Una placa legible por los dos lados: ``add(centro, a lo largo, hacia afuera, ...)`` dos veces, espalda con espalda."""
    out = np.array([-along[1], along[0]])
    for facing in (out, -out):
        a_ = np.asarray(along) if facing is out else -np.asarray(along)
        add(np.asarray(centre) - facing * 0.03, a_, facing, wide, z0, uv, tall)


def cube_faces(add, centre, z0: float, uv, side: float = 0.6) -> None:
    """El logo en las cuatro caras del cubo de un tótem de acceso (ver ``extras.subway_totem``)."""
    for ang in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
        out = np.array([math.cos(ang), math.sin(ang)])
        along = np.array([-out[1], out[0]])
        add(np.asarray(centre) + out * 0.33, along, out, side, z0, uv, side)



def platform_seats(platforms, xy, yaw, contact, ground):
    """Apoya mobiliario ya ubicado solo si cabe entero en un andén de superficie."""
    from .layers import ground_under
    from shapely import contains_xy

    z = ground.copy()
    radius = math.hypot(max(map(abs, contact[:2])), max(map(abs, contact[2:])))
    for poly, top, tags in platforms:
        if tags.get("layer", "0") != "0" or tags.get("location", "surface") != "surface":
            continue
        ids = np.flatnonzero(contains_xy(poly.buffer(-radius), xy[:, 0], xy[:, 1]))
        if len(ids):
            high, low = ground_under(lambda pts: top(pts[:, 0], pts[:, 1]), xy[ids], yaw[ids], contact)
            ok = (high > z[ids]) & (high - ground[ids] <= 1.6) & (high - low <= .12)
            z[ids[ok]] = high[ok]
    return z
