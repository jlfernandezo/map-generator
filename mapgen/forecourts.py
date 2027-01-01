"""Fuel canopies. Geometry establishes membership, never nearest-brand distance."""

import itertools
from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient

from . import architecture, iconic, layers, osm

# Approximate fascia colours, bottom to top. Never a logo or a price.
PALETTES = {
    "shell": ("#d3261c", "#ffca08"),
    "copec": ("#154997", "#ebeff4"),
    "petrobras": ("#008552", "#ffc632"),
    "br": ("#008552", "#ffc632"),
    "tesco": ("#16498b", "#dc2033"),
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
    parcel: Polygon | None = None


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


def _photo_pillars(tags, proj, poly):
    # Coordinates from a user-calibrated soffit. Never use a ground point
    # projected through this plane (e.g. a dispenser or a vehicle).
    for pair in tags.get("mapgen:photo_pillars", "").split(";")[:64]:
        try:
            lat, lon = map(float, pair.split(","))
        except ValueError:
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            point = Point(*proj.to_local(lat, lon))
            if poly.contains(point) and point.distance(poly.boundary) >= 0.33:
                yield point, {"man_made": "pillar", "source": "photo_estimate"}


def associate(records, data, proj, area):
    """Attach evidence before rendering. Leave the original OSM and store tags alone."""
    roofs = [
        r
        for r in records
        if r["feat"].tags.get("building") in layers.OPEN_ROOFS
        and not r["feat"].tags.get("shop")
        and r["feat"].kind == "building"
        and r["feat"].tags.get("amenity") in (None, "fuel")
    ]
    if not roofs:
        return
    sites, items, signs = [], [], []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        if tags.get("amenity") == "fuel" and tags.get("building") in (None, "no"):
            sites.extend((g, tags) for g in _sites(el, proj))
        elif el["type"] == "node" and tags.get("advertising") == "totem" and tags.get("brand"):
            signs.extend((g, tags) for g in _sites(el, proj) if area.contains(g))
        elif el["type"] == "node" and tags.get("man_made") in ("fuel_pump", "fuel_column", "column", "pillar"):
            items.extend((g, tags) for g in _sites(el, proj))

    tree = shapely.STRtree([g for g, _ in sites])
    points = shapely.STRtree([g for g, _ in items])
    sign_tree = shapely.STRtree([g for g, _ in signs])
    used = set()
    for rec in roofs:
        feat = rec["feat"]
        poly, tags = feat.geom, feat.tags
        if rec.get("skip") or tags.get("railway") or tags.get("public_transport") or tags.get("parking"):
            continue
        fixtures = [items[i] for i in sorted(points.query(rec["poly"], predicate="contains"))]
        source = "direct"
        if tags.get("amenity") != "fuel":
            matches = [
                (g, t)
                for g, t in (sites[i] for i in tree.query(poly, predicate="intersects"))
                if (poly.contains(g) if isinstance(g, Point) else g.covers(poly))
            ]
            if (
                not matches
                and tags.get("building") == "roof"
                and any(t.get("man_made") in ("fuel_column", "fuel_pump") for _, t in fixtures)
            ):
                # An explicitly mapped pump establishes use, never the brand of a nearby POI.
                source = "equipment"
            elif len(matches) == 1:
                site, station = matches[0]
                if isinstance(site, Polygon) and tags["building"] == "carport":
                    continue
                if tags.get("brand") and _brand(station) and _brand(tags) != _brand(station):
                    continue
                tags = {**station, **tags}
                source = "node" if isinstance(site, Point) else "area"
            else:
                continue

        own = feat.tags
        h = layers.parse_length(own.get("height") or own.get("building:height"))
        low = layers.parse_length(own.get("min_height"))
        height_source = "tagged" if h else "estimated"
        if not own.get("building:levels") and not own.get("building:min_level"):
            if low and low >= 2.5 and (not h or h > low) and abs(rec["min_height"] - low) < 0.01:
                rec["height"], rec["min_height"] = h or low + layers.ROOF_SLAB, low
            elif not h and not low and rec["min_height"] > 0 and rec["min_height"] < layers.TRACK_CLEARANCE:
                rec["height"], rec["min_height"] = 5.5, 5.5 - layers.ROOF_SLAB
        profile = _profile(own)
        if (
            profile is not None
            and not low
            and not own.get("building:min_level")
            and rec["min_height"] < layers.TRACK_CLEARANCE
        ):
            rec["min_height"] = rec["height"] - np.clip(rec["height"] * profile[1], 0.28, 1.1)
        if not any(t["man_made"] in ("column", "pillar") for _, t in fixtures):
            fixtures.extend(_photo_pillars(own, proj, rec["poly"]))
        if source == "area":
            for i in sign_tree.query(site, predicate="contains"):
                point, sign = signs[i]
                if i not in used and _brand(sign) == _brand(tags) and not poly.intersects(point):
                    fixtures.append((point, sign))
                    used.add(i)
        rec["fuel"] = Canopy(tags, fixtures, source, height_source, site if source == "area" else None)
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


def _profile(tags):
    if not tags.get("mapgen:strip") or tags.get("mapgen:fascia") or tags.get("building:colour"):
        return None
    try:
        angle = float(tags["mapgen:strip_axis"])
        ratio = float(tags["mapgen:strip_ratio"])
        rows = [row.split(",") for row in tags["mapgen:strip"].split(";")[:6]]
        runs = [(int(count), layers.parse_colour(colour)) for count, colour in rows]
    except (ValueError, KeyError):
        return None
    if (
        not 0 <= angle <= 180
        or not 0.02 < ratio < 0.4
        or any(colour is None or not 1 <= count <= 10000 for count, colour in runs)
    ):
        return None
    return angle, ratio, runs


def shell(canopy, poly, base, eave, detailed=True):
    p = iconic.Pieces()
    p.count("fuel_" + canopy.source)
    p.count("fuel_height_" + canopy.height_source)
    tags = canopy.tags
    paint = layers.parse_colour(tags.get("mapgen:fascia") or tags.get("building:colour"))
    palette = PALETTES.get(_brand(tags))
    profile = _profile(tags)
    if paint is not None:
        lower = upper = paint
        p.count("fuel_colour_tagged")
    elif palette:
        lower, upper = map(layers.parse_colour, palette)
        p.count("fuel_colour_estimated")
    else:
        lower = upper = iconic.CONCRETE
        p.count("fuel_colour_missing")

    # One continuous soffit with the original holes. Replace the facade, so no
    # duplicate walls, recessed windows, extra roof overhang or coplanar decals.
    verts, idx = layers.triangulate(poly)
    if len(idx):
        p.solid.add(
            np.column_stack((verts, np.full(len(verts), base))),
            [0, 0, -1],
            idx.reshape(-1, 3)[:, ::-1].ravel(),
            None,
            iconic.CONCRETE,
        )
    green = _brand(tags) in ("br", "petrobras")
    bands = [(base, eave, lower if green else upper)]
    if detailed and palette and paint is None:
        split = base + (eave - base) * (0.82 if green else 0.26)
        bands = [(base, split, lower), (split, eave, upper)]
    observed = []
    if profile:
        angle, _, runs = profile
        p.count("fuel_fascia_photo_estimated")
        pos = base
        total = sum(n for n, _ in runs)
        for count, colour in runs:
            top = pos + (eave - base) * count / total
            observed.append((pos, top, colour))
            pos = top
    outline = orient(poly, 1)
    for ring in (outline.exterior, *outline.interiors):
        pts = np.array(ring.coords)
        for a, b in itertools.pairwise(pts):
            if np.linalg.norm(a - b) < 0.001:
                continue
            actual = bands
            if observed and abs(np.cos(np.arctan2(*(b - a)) - np.radians(angle))) > 0.98:
                actual = observed if detailed else [(base, eave, max(observed, key=lambda r: r[1] - r[0])[2])]
            for lo, hi, colour in actual:
                if hi > lo:
                    iconic.quad(p.solid, [[*a, lo], [*b, lo], [*b, hi], [*a, hi]], colour)

    return p
