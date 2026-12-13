"""Lectura conjunta de huellas y recintos. Las inferencias solo afectan al modelo."""

from dataclasses import dataclass, replace

import shapely
from shapely.geometry import Polygon

from .osm import Feature, parse_length


@dataclass
class Stadium:
    canopy: object = None
    apron: Polygon | None = None


def stadiums(features):
    """Un solo graderío por anillo que encierre una cancha.

    Algunos editores dibujan sectores además del contorno, otros solo los
    sectores. No fusionar tribunas sueltas, ni tragarse las partes de techo.
    """
    stands = [f for f in features if f.tags.get("building") in ("stadium", "grandstand")
              or f.tags.get("building:part") == "grandstand"]
    pitches = [f.geom for f in features if f.tags.get("leisure") == "pitch" and f.tags.get("indoor") != "yes" and f.geom.area >= 600]
    if not stands or not pitches:
        return features, {}
    removed, replacements, details = set(), {}, {}
    for pitch in pitches:
        near = [f for f in stands if id(f) not in removed and f.geom.distance(pitch) < 70]
        for ring in shapely.get_parts(shapely.union_all([f.geom for f in near])):
            if ring.geom_type != "Polygon":
                continue
            group = [f for f in near if ring.intersection(f.geom).area > 0.98 * f.geom.area]
            if not group:
                continue
            if not ring.interiors:
                # Un contorno sin hueco solo sirve si hay una cancha exterior real y margen de seguridad.
                if not (0.12 < pitch.area / ring.area < 0.75 and ring.contains(pitch.buffer(5))
                        and any(f.tags.get("building") == "stadium" for f in group)
                        and all(f.tags.get("indoor") != "yes" and f.tags.get("roof:shape") not in ("dome", "round") for f in group)):
                    continue
                ring = ring.difference(pitch.buffer(4, join_style="mitre"))
                if ring.geom_type != "Polygon":
                    continue
            elif len(group) < 2 or not any(Polygon(h).covers(pitch.centroid) for h in ring.interiors):
                continue
            main = max(group, key=lambda f: (bool(f.geom.interiors), f.geom.area))
            tags = {**main.tags, "building": "stadium"}
            tags.pop("building:part", None)
            sectors = [f for f in group if not f.geom.interiors]
            # Volúmenes sin uso propio que detallan esos mismos sectores.
            parts = [f for f in features if f.tags.get("building:part") == "yes" and f.geom.area >= 0.06 * ring.area
                     and not any(k in f.tags for k in ("min_height", "building:min_level", "amenity", "shop"))
                     and ring.intersection(f.geom).area >= 0.98 * f.geom.area]
            removed.update(map(id, parts))
            heights = [parse_length(f.tags.get("height")) for f in parts or sectors]
            if heights and all(heights) and not any(k in tags for k in ("height", "building:height", "building:levels")):
                tags["height"] = str(max(heights))
            covers = [f.geom for f in sectors if f.tags.get("covered") == "yes"
                      or ("roof:material" in f.tags and "covered" not in f.tags)]
            bowl = Feature("building", ring, tags, main.osm_id)
            details[id(bowl)] = Stadium()
            if covers and tags.get("covered") not in ("no", "yes"):
                details[id(bowl)].canopy = shapely.union_all(covers)
            removed.update(map(id, group))
            replacements[id(main)] = bowl
            # Un segundo anillo genérico que comparte el perímetro exterior
            # es la explanada de acceso. Conservar su huella y su cota baja.
            for f in features:
                if f.kind != "building" or f.tags.get("building") != "yes" or not f.geom.interiors:
                    continue
                if any(k in f.tags for k in ("height", "building:height", "building:levels", "amenity", "shop")):
                    continue
                if any(Polygon(h).symmetric_difference(Polygon(ring.exterior)).area < ring.area * 0.02 for h in f.geom.interiors):
                    details[id(bowl)].apron = f.geom
                    removed.add(id(f))
    return [replacements.get(id(f), f) for f in features if id(f) not in removed or id(f) in replacements], details


def industrial_hall(tags, poly, industrial):
    """Nave baja de planta regular. Un uso explícito prevalece sobre el barrio."""
    kind = tags.get("building")
    if kind not in ("industrial", "warehouse", "hangar"):
        if kind != "yes" or not industrial or any(k in tags for k in ("shop", "office", "amenity", "tourism", "leisure", "historic", "religion")):
            return False
    if (parse_length(tags.get("building:levels")) or 0) > 2 or (parse_length(tags.get("height") or tags.get("building:height")) or 0) > 16:
        return False
    rect = poly.minimum_rotated_rectangle
    return poly.area >= 500 and poly.area >= 0.78 * rect.area and rect.length <= rect.area / 4


def low_block(f):
    """Bloque lineal, sin atribuir tenencia ni renta a sus residentes."""
    if f.tags.get("building") not in ("apartments", "residential") or f.tags.get("building:levels") not in ("3", "4"):
        return False
    rect = f.geom.minimum_rotated_rectangle
    return 220 <= f.geom.area <= 1700 and f.geom.area >= 0.75 * rect.area and rect.length ** 2 >= 19.6 * rect.area


def paired(f):
    return (f.tags.get("building") in ("house", "semidetached_house", "yes") and 35 <= f.geom.area <= 180
            and not any(k in f.tags for k in ("shop", "office", "amenity", "tourism", "industrial"))
            and (parse_length(f.tags.get("building:levels")) or 0) <= 2
            and (parse_length(f.tags.get("height") or f.tags.get("building:height")) or 0) <= 8)


def classify(buildings, features):
    """Devuelve copias para las inferencias, sin escribir etiquetas ficticias en OSM."""
    zones = [f.geom for f in features if f.tags.get("landuse") == "industrial"]
    lots = [f.geom for f in features if f.tags.get("amenity") == "parking" and f.geom.area >= 500]
    retail = shapely.STRtree([f.geom for f in features if f.tags.get("landuse") == "retail"])
    industry, parking = shapely.STRtree(zones), shapely.STRtree(lots)
    homes = [f for f in buildings if f.kind == "building" and paired(f)]
    pairs = shapely.STRtree([f.geom for f in homes])

    def adjacent(poly):
        return [homes[j] for j in pairs.query(poly, predicate="touches") if poly.intersection(homes[j].geom).length >= 4]

    blocks = [f for f in buildings if low_block(f)]
    rows = shapely.STRtree([f.geom for f in blocks])
    result, repeated = [], set()
    for f in buildings:
        t, poly = f.tags.copy(), f.geom
        kind = t.get("building")
        if f.kind != "building" or t.get("building:part"):
            result.append(f)
            continue
        if low_block(f):
            if any(blocks[j] is not f and 0.7 < blocks[j].geom.area / poly.area < 1.4
                   for j in rows.query(poly, predicate="dwithin", distance=55)):
                repeated.add(id(f))
        elif paired(f):
            neighbours = adjacent(poly)
            if (len(neighbours) == 1 and (kind != "yes" or neighbours[0].tags.get("building") != "yes")
                    and len(adjacent(neighbours[0].geom)) == 1):
                t["building"] = "semidetached_house"
                t.setdefault("roof:shape", "gabled")
        elif kind == "yes" and t.get("amenity") in ("school", "college", "university"):
            t["building"] = t["amenity"]
        elif kind == "yes" and t.get("amenity") == "fuel" and 70 <= poly.area <= 750 and poly.area > 0.9 * poly.minimum_rotated_rectangle.area:
            if t.get("covered") == "yes" and not any(k in t for k in ("building:levels", "shop", "height", "building:height")):
                t.update({"building": "roof", "height": "5.5"})
        elif kind == "yes" and t.get("shop") in ("mall", "supermarket", "department_store"):
            t["building"] = "retail"
        elif kind in ("yes", "commercial") and poly.area >= 450 and not any(k in t for k in ("amenity", "office", "shop", "tourism")):
            if len(parking.query(poly, predicate="dwithin", distance=30)) and len(retail.query(poly.centroid, predicate="within")):
                if poly.area >= 6000 or (poly.minimum_rotated_rectangle.length ** 2 >= poly.area * 22
                                         and (parse_length(t.get("building:levels")) or 0) <= 2):
                    t["building"] = "retail"
        if poly.area >= 500 and industrial_hall(t, poly, len(industry.query(poly.centroid, predicate="within"))):
            t["building"] = "warehouse" if kind == "yes" else kind
            if "roof:shape" not in t and not poly.interiors and not any(k in t for k in ("roof:levels", "roof:height", "roof:angle")):
                t.update({"roof:shape": "gabled", "roof:height": "1.5"})
        result.append(replace(f, tags=t) if f.tags != t else f)
    return result, repeated
