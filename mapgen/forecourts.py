"""Fuel canopies. Geometry establishes membership, never nearest-brand distance."""

from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import Point, Polygon

from . import architecture, iconic, layers, osm

# Approximate fascia colours, bottom to top. Never a logo or a price.
PALETTES = {
    "shell": ("#d3261c", "#ffca08"),
    "copec": ("#154997", "#ebeff4"),
    "petrobras": ("#008552", "#ffc632"),
    "br": ("#008552", "#ffc632"),
    "bp": ("#80be31", "#007b46"),
    "esso": ("#155598", "#df2334"),
    "totalenergies": ("#f98927", "#df2737"),
}


@dataclass
class Canopy:
    tags: dict
    fixtures: list
    source: str
    height_source: str


def _sites(el, proj):
    if el["type"] == "relation":
        yield from osm._relation_polygons(el, proj)
    elif el["type"] == "way":
        pts = osm._coords(el.get("geometry", []), proj)
        if len(pts) >= 4 and pts[0] == pts[-1]:
            yield from osm._valid_polygons(Polygon(pts))
    elif el["type"] == "node" and "lat" in el and "lon" in el:
        yield Point(*proj.to_local(el["lat"], el["lon"]))


def _brand(tags):
    return (tags.get("brand") or tags.get("name") or "").strip().casefold()


def associate(records, data, proj):
    """Attach evidence before rendering. Leave the original OSM and store tags alone."""
    roofs = [r for r in records if r["feat"].tags.get("building") in layers.OPEN_ROOFS
             and not r["feat"].tags.get("shop") and r["feat"].kind == "building"
             and r["feat"].tags.get("amenity") in (None, "fuel")]
    if not roofs:
        return
    sites, items = [], []
    for el in data["elements"]:
        tags = el.get("tags", {})
        if tags.get("amenity") == "fuel" and tags.get("building") in (None, "no"):
            sites.extend((g, tags) for g in _sites(el, proj))
        elif el["type"] == "node" and tags.get("man_made") in ("fuel_pump", "fuel_column", "column", "pillar"):
            items.extend((g, tags) for g in _sites(el, proj))

    tree = shapely.STRtree([g for g, _ in sites])
    points = shapely.STRtree([g for g, _ in items])
    for rec in roofs:
        feat = rec["feat"]
        poly, tags = feat.geom, feat.tags
        source = "direct"
        if tags.get("amenity") != "fuel":
            matches = [(g, t) for g, t in (sites[i] for i in tree.query(poly, predicate="intersects"))
                       if (poly.contains(g) if isinstance(g, Point) else g.covers(poly))]
            if len(matches) != 1:
                continue
            site, station = matches[0]
            if tags.get("brand") and _brand(station) and _brand(tags) != _brand(station):
                continue
            tags = {**station, **tags}
            source = "node" if isinstance(site, Point) else "area"

        own = feat.tags
        h = layers.parse_length(own.get("height") or own.get("building:height"))
        low = layers.parse_length(own.get("min_height"))
        height_source = "tagged" if h else "estimated"
        if not own.get("building:levels") and not own.get("building:min_level"):
            if low and low >= 2.5 and (not h or h > low):
                rec["height"], rec["min_height"] = h or low + layers.ROOF_SLAB, low
            elif not h and not low and rec["min_height"] > 0:
                rec["height"], rec["min_height"] = 5.5, 5.5 - layers.ROOF_SLAB
        fixtures = [items[i] for i in sorted(points.query(rec["poly"], predicate="contains"))]
        rec["fuel"] = Canopy(tags, fixtures, source, height_source)
        rec["architecture"] = architecture.Route("fuel", "fuel " + source, "high")


def _axis(tags, fallback):
    try:
        angle = float(tags.get("direction", ""))
    except ValueError:
        return fallback
    if not 0 <= angle <= 360:
        return fallback
    # OSM clockwise from north. A dispenser's display faces the given bearing.
    a = np.radians(angle)
    return np.array([np.cos(a), -np.sin(a)])


def decorate(canopy, poly, base, eave, sample, detailed=True):
    p = iconic.Pieces()
    p.count("fuel_" + canopy.source)
    p.count("fuel_height_" + canopy.height_source)
    tags = canopy.tags
    paint = layers.parse_colour(tags.get("mapgen:fascia") or tags.get("building:colour"))
    palette = PALETTES.get(_brand(tags))
    if paint is not None or palette:
        if paint is not None:
            lower = upper = paint
            p.count("fuel_colour_tagged")
        else:
            lower, upper = map(layers.parse_colour, palette)
            p.count("fuel_colour_estimated")
        if eave > base:
            split = eave - (eave - base) * (0.18 if _brand(tags) in ("br", "petrobras") else 0.74)
            if detailed and paint is None:
                layers.add_band(p.trim, poly, base, split, 0.039, lower, top=False)
            else:
                split = base
                if _brand(tags) in ("br", "petrobras"):
                    upper = lower
            layers.add_band(p.trim, poly, split, eave, 0.04, upper)
    else:
        p.count("fuel_colour_missing")

    along = layers._rectangle_axes(poly)[1]
    for point, t in canopy.fixtures:
        xy = np.array(point.coords[0])
        z = float(sample(*xy))
        if base - z < 2.4:
            continue
        axis = _axis(t, along)
        if t["man_made"] in ("column", "pillar"):
            layers.add_oriented_box(p.solid, xy, axis, .23, .23, z - .15, base, iconic.CONCRETE)
            p.count("fuel_pillars")
        else:
            layers.add_oriented_box(p.solid, xy, axis, .55, .31, z - .06, z + 1.95, iconic.STEEL)
            if detailed:
                layers.add_oriented_box(p.trim, xy, axis, .45, .32, z + 1.13, z + 1.6, iconic.DARK)
                layers.add_oriented_box(p.trim, xy, axis, .58, .34, z + 1.95, z + 2.08, upper if palette or paint is not None else iconic.STEEL)
            p.count("fuel_pumps")
    for key in ("fuel_pumps", "fuel_pillars"):
        if not p.counts.get(key):
            p.count(key + "_missing")
    return p
