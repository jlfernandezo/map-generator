"""Lugares con nombre, direcciones y nombres de calles, para usarlos en el juego.

Todo sale de OpenStreetMap (ODbL) y nada más: nombre, tipo y dirección postal de lo que está mapeado.
No se copian teléfonos, correos ni sitios web.

* ``pois``: lugares (comercios, servicios, turismo, oficinas, paraderos y estaciones…), con el edificio que los contiene.
* ``buildings``: edificios que tienen nombre o dirección, o que contienen algún lugar.
* ``addresses``: direcciones sueltas, las que OSM dibuja como un punto fuera de todo edificio.
* ``streets``: calles con nombre.

Las posiciones van en las coordenadas del modelo: X este, Y arriba (altura del terreno), -Z norte.
"""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon

POI_KEYS = ("amenity", "shop", "tourism", "leisure", "office", "craft", "healthcare", "historic")
TRANSPORT_STOPS = ("bus_stop", "tram_stop", "platform", "stop_position")  # un mismo paradero dibujado varias veces: queda uno
STOP_MERGE = 30.0  # metros dentro de los que dos marcas de paradero con el mismo nombre son el mismo

# Categoría de juego según el valor de ``amenity``; lo que no aparece queda en la que corresponde a su clave.
_AMENITY = {
    "food": "restaurant cafe fast_food bar pub food_court ice_cream biergarten",
    "health": "hospital clinic doctors dentist pharmacy veterinary nursing_home",
    "education": "school university college kindergarten library language_school music_school driving_school",
    "finance": "bank atm bureau_de_change money_transfer",
    "culture": "theatre cinema arts_centre museum community_centre nightclub casino planetarium studio events_venue",
    "worship": "place_of_worship monastery",
    "public": "townhall police fire_station courthouse post_office embassy prison ranger_station public_building social_facility",
    "transport": "bus_station ferry_terminal taxi fuel charging_station parking bicycle_parking bicycle_rental car_rental car_sharing car_wash",
}
AMENITY_CATEGORY = {value: category for category, values in _AMENITY.items() for value in values.split()}
KEY_CATEGORY = {
    "amenity": "other", "shop": "shop", "tourism": "tourism", "leisure": "leisure", "office": "office",
    "craft": "shop", "healthcare": "health", "historic": "culture",
}  # fmt: skip
LODGING = {"hotel", "hostel", "guest_house", "motel", "apartment", "chalet", "camp_site", "alpine_hut", "caravan_site"}
EXTRA_TAGS = ("brand", "cuisine", "opening_hours", "operator", "religion", "wheelchair", "level")


def classify(tags: dict) -> tuple[str, str, str] | None:
    """(categoría, clave de OSM, valor) de un lugar, o ``None`` si las etiquetas no describen uno."""
    stop = None
    if tags.get("highway") == "bus_stop":
        stop = ("highway", "bus_stop")
    elif tags.get("railway") in ("station", "halt", "tram_stop", "subway_entrance"):
        stop = ("railway", tags["railway"])
    elif tags.get("public_transport") in ("platform", "station", "stop_position"):
        stop = ("public_transport", tags["public_transport"])
    if stop:
        return ("transport", *stop)
    if not tags.get("name"):
        return None
    for key in POI_KEYS:
        value = tags.get(key)
        if not value or value in ("no", "yes"):
            continue
        if key == "amenity":
            category = AMENITY_CATEGORY.get(value, "other")
        elif key == "tourism":
            category = "lodging" if value in LODGING else "culture" if value in ("museum", "gallery") else "tourism"
        else:
            category = KEY_CATEGORY[key]
        return category, key, value
    return None


def address(tags: dict) -> dict:
    """Dirección postal de las etiquetas ``addr:*`` (vacío si no hay calle, número ni nombre de casa)."""
    street = tags.get("addr:street") or tags.get("addr:place") or ""
    number = tags.get("addr:housenumber") or ""
    if not (number or tags.get("addr:housename") or tags.get("addr:street")):
        return {}
    out = {"street": street, "housenumber": number, "postcode": tags.get("addr:postcode", ""), "city": tags.get("addr:city", "")}
    if tags.get("addr:housename"):
        out["housename"] = tags["addr:housename"]
    if tags.get("addr:unit"):
        out["unit"] = tags["addr:unit"]
    return out


def _point(el: dict, proj, shapes: dict) -> Point | None:
    """Dónde poner un elemento de OSM: su nodo, un punto dentro de su área o el centro que informó el servidor."""
    kind = el.get("type")
    if kind == "node":
        if "lat" not in el:
            return None
        x, y = proj.to_local(el["lat"], el["lon"])
        return Point(float(x), float(y))
    known = shapes.get((kind, int(el.get("id", 0))))
    if known is not None:
        return known.representative_point()
    geometry = [p for p in el.get("geometry") or [] if p]
    if len(geometry) >= 2:
        x, y = proj.to_local([p["lat"] for p in geometry], [p["lon"] for p in geometry])
        pts = list(zip(x.tolist(), y.tolist()))
        if len(pts) >= 4 and pts[0] == pts[-1]:
            poly = Polygon(pts)
            if poly.is_valid and not poly.is_empty:
                return poly.representative_point()
        return LineString(pts).interpolate(0.5, normalized=True)
    centre = el.get("center")
    if centre:
        x, y = proj.to_local(centre["lat"], centre["lon"])
        return Point(float(x), float(y))
    return None


def collect(osm: dict, features: list, proj, area, hf, heights: dict | None = None) -> dict:
    """Lugares, edificios con nombre o dirección, direcciones sueltas y calles del mapa."""
    heights = heights or {}

    def model(x: float, y: float) -> list[float]:
        return [round(float(x), 2), round(float(hf.sample(x, y)), 2), round(float(-y), 2)]

    # ---- edificios del mapa (el contorno completo, no sus partes)
    outlines = [f for f in features if f.kind == "building" and f.geom.intersects(area)]
    polys = [f.geom for f in outlines]
    tree = shapely.STRtree(polys) if polys else None
    shapes = {}
    for f in outlines:
        shapes.setdefault(("way", f.osm_id), f.geom)
        shapes.setdefault(("relation", f.osm_id), f.geom)

    def building_at(point: Point) -> int | None:
        if tree is None:
            return None
        hits = [int(i) for i in tree.query(point, predicate="intersects")]
        return min(hits, key=lambda i: polys[i].area) if hits else None  # el más chico: el local dentro del centro comercial

    # Los elementos pueden venir repetidos (con geometría y solo con su centro): vale el que trae geometría.
    elements: dict[tuple[str, int], dict] = {}
    for el in osm.get("elements", []):
        if el.get("type") not in ("node", "way", "relation") or not el.get("tags"):
            continue
        key = (el["type"], int(el.get("id", 0)))
        if key not in elements or (not elements[key].get("geometry") and el.get("geometry")):
            elements[key] = el

    used: dict[int, dict] = {}  # índice del edificio -> su ficha

    def entry(index: int) -> dict:
        row = used.get(index)
        if row is None:
            feat = outlines[index]
            shown = feat.geom.intersection(area)
            centre = (feat.geom if shown.is_empty else shown).representative_point()
            row = {"id": feat.osm_id, "name": feat.tags.get("name", ""), "type": feat.tags.get("building", "yes"),
                   "street": "", "housenumber": "", "postcode": "", "city": "", "position": model(centre.x, centre.y)}  # fmt: skip
            if feat.osm_id in heights:
                row["height"] = round(float(heights[feat.osm_id]), 1)
            row["_addresses"] = []
            used[index] = row
        return row

    def add_address(row: dict, addr: dict) -> None:
        if addr and addr not in row["_addresses"]:
            row["_addresses"].append(addr)

    by_id: dict[int, int] = {}
    for index, feat in enumerate(outlines):
        by_id.setdefault(feat.osm_id, index)
        if feat.tags.get("name") or address(feat.tags):
            add_address(entry(by_id[feat.osm_id]), address(feat.tags))

    # ---- lugares y direcciones sueltas
    pois: list[dict] = []
    loose: list[dict] = []
    for (kind, osm_id), el in sorted(elements.items()):
        tags = el["tags"]
        what = classify(tags)
        addr = address(tags)
        is_building = kind != "node" and tags.get("building") not in (None, "no") and osm_id in by_id
        if what is None and (not addr or is_building):
            continue
        point = _point(el, proj, shapes)
        if point is None or not area.contains(point):
            continue
        inside = by_id[osm_id] if is_building else building_at(point)
        if what is not None:
            category, key, value = what
            row = {"id": 0, "name": tags.get("name", ""), "category": category, "key": key, "type": value,
                   "position": model(point.x, point.y), "building": outlines[inside].osm_id if inside is not None else 0,
                   "osm_type": kind, "osm_id": osm_id}  # fmt: skip
            if addr:
                row["address"] = addr
            extra = {k: tags[k] for k in EXTRA_TAGS if tags.get(k)}
            if extra:
                row["tags"] = extra
            pois.append(row)
            if inside is not None:
                entry(inside)
        if addr and not is_building:
            if inside is not None:
                add_address(entry(inside), addr)
            elif what is None:
                loose.append({**addr, "position": model(point.x, point.y)})

    # ---- un paradero dibujado como poste, andén y punto de detención es un solo lugar
    rank = {name: order for order, name in enumerate(TRANSPORT_STOPS)}
    kept: list[dict] = []
    stops: dict[str, list[dict]] = {}
    for row in sorted(pois, key=lambda r: rank.get(r["type"], -1)):
        if row["type"] in rank and row["name"]:
            same = stops.setdefault(row["name"], [])
            if any(np.hypot(row["position"][0] - o["position"][0], row["position"][2] - o["position"][2]) <= STOP_MERGE for o in same):
                continue
            same.append(row)
        kept.append(row)
    kept.sort(key=lambda r: (r["category"], r["name"], r["osm_id"]))
    for number, row in enumerate(kept):
        row["id"] = number

    buildings = []
    for index in sorted(used, key=lambda i: outlines[i].osm_id):
        row = used[index]
        found = row.pop("_addresses")
        if found:
            row.update({k: found[0].get(k, "") for k in ("street", "housenumber", "postcode", "city")})
            if "housename" in found[0]:
                row["housename"] = found[0]["housename"]
        if len(found) > 1:
            row["addresses"] = found  # varias entradas o locales con dirección propia
        buildings.append(row)

    return {"pois": kept, "buildings": buildings, "addresses": loose, "streets": street_names(features, area, hf)}


def street_names(features: list, area, hf) -> list[dict]:
    """Calles con nombre: tipo de vía dominante, largo dentro del mapa y un punto sobre ella para rotularla."""
    found: dict[str, dict] = {}
    for feat in features:
        name = feat.tags.get("name")
        if feat.kind != "road" or not name or feat.geom.geom_type != "LineString":
            continue
        inside = feat.geom.intersection(area)
        if inside.is_empty or inside.length <= 0:
            continue
        row = found.setdefault(name, {"length": 0.0, "classes": {}, "longest": None})
        highway = feat.tags.get("highway", "")
        row["length"] += inside.length
        row["classes"][highway] = row["classes"].get(highway, 0.0) + inside.length
        for line in getattr(inside, "geoms", [inside]):
            if line.geom_type == "LineString" and (row["longest"] is None or line.length > row["longest"].length):
                row["longest"] = line
    out = []
    for name in sorted(found):
        row = found[name]
        if row["longest"] is None:
            continue
        middle = row["longest"].interpolate(0.5, normalized=True)
        out.append({
            "name": name,
            "highway": max(row["classes"], key=row["classes"].get),
            "length": round(row["length"], 1),
            "position": [round(middle.x, 2), round(float(hf.sample(middle.x, middle.y)), 2), round(-middle.y, 2)],
        })  # fmt: skip
    return out


def counts(data: dict) -> dict:
    """Cuántos lugares hay por categoría, y cuántos edificios, direcciones y calles."""
    by_category: dict[str, int] = {}
    for row in data["pois"]:
        by_category[row["category"]] = by_category.get(row["category"], 0) + 1
    return {"pois": len(data["pois"]), "by_category": dict(sorted(by_category.items())), "buildings": len(data["buildings"]),
            "addresses": len(data["addresses"]), "streets": len(data["streets"])}  # fmt: skip
