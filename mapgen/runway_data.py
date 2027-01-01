"""Contrast mapped axes against the worldwide public-domain OurAirports extract."""

import gzip
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
from shapely.geometry import LineString

from .airfield import width_of
from .osm import Feature, parse_length


def key(ref):
    return tuple(sorted(end.strip().upper().lstrip("0") for end in ref.split("/")))


@lru_cache(maxsize=1)
def catalog():
    index = defaultdict(list)
    with gzip.open(Path(__file__).with_name("runways.csv.gz"), "rt") as data:
        for line in data:
            ident, le, he, lat, lon, lat2, lon2, length, width = line.split(",")
            index[key(le + "/" + he)].append(
                (
                    ident,
                    float(lat),
                    float(lon),
                    float(lat2),
                    float(lon2),
                    round(float(length) * 0.3048),
                    round(float(width) * 0.3048),
                )
            )
    return index


def measure(items, proj):
    """Move only outer tips of the visual pavement, leaving taxi junctions and displaced thresholds intact."""
    result = list(items)
    audit = []
    displaced = [
        (i, f) for i, f in enumerate(items) if f.kind == "runway" and f.tags.get("runway") == "displaced_threshold"
    ]
    for i, f in enumerate(items):
        if f.kind != "runway" or f.tags.get("runway") == "displaced_threshold":
            continue
        ref = f.tags.get("ref", "")
        tips = []
        for end in (0, -1):
            point = f.geom.coords[end]
            matches = [
                (j, -1 if ext.geom.coords[0] == point else 0)
                for j, ext in displaced
                if ext.tags.get("ref") == ref and point in (ext.geom.coords[0], ext.geom.coords[-1])
            ]
            tips.append(matches[0] if len(matches) == 1 else (i, end))
        a, b = [np.asarray(items[j].geom.coords[k]) for j, k in tips]
        distance = np.linalg.norm(b - a)
        if distance < 10:
            continue
        axis = (b - a) / distance
        candidates = []
        for ident, lat, lon, lat2, lon2, length, width in catalog().get(key(ref), ()):
            p = np.array(proj.to_local(lat, lon))
            q = np.array(proj.to_local(lat2, lon2))
            if (q - p) @ axis < 0:
                p, q = q, p
            error = max(np.linalg.norm(p - a), np.linalg.norm(q - b))
            aligned = (q - p) @ axis >= np.cos(np.deg2rad(4)) * np.linalg.norm(q - p)
            if (
                aligned
                and error < min(100, 0.08 * distance)
                and abs(length - distance) < 0.05 * distance
                and 3 <= width <= 120
            ):
                candidates.append((ident, length, width, error))
        measured = parse_length(f.tags.get("length"))
        target = measured if measured and abs(distance - measured) <= 0.05 * distance else distance
        width = width_of(f)
        info = {
            "osm_id": f.osm_id,
            "ref": ref,
            "axis_m": round(float(distance), 2),
            "width_source": "OSM" if parse_length(f.tags.get("width")) else "estimated",
            "length_source": "OSM length" if target != distance else "OSM axis",
        }
        if len(candidates) == 1:
            ident, length, published_width, error = candidates[0]
            info.update(
                airport=ident,
                max_endpoint_delta_m=round(float(error), 2),
                catalog_length_m=length,
                catalog_width_m=published_width,
            )
            if info["width_source"] == "estimated":
                width = published_width
                info["width_source"] = "OurAirports"
            if not measured or abs(length - measured) <= 3:
                target = length
                info["length_source"] = "OurAirports"
        # Do not retract past a mapped vertex or across an intersection.
        shift = (distance - target) / 2
        if any(
            np.linalg.norm(np.subtract(items[j].geom.coords[k], items[j].geom.coords[1 if k == 0 else -2]))
            <= shift + 0.1
            for j, k in tips
        ):
            shift = 0
            info["length_source"] = "OSM axis"
        for (j, k), sign in zip(tips, (1, -1)):
            part = result[j]
            coords = list(part.geom.coords)
            coords[k] = np.array(coords[k]) + sign * shift * axis
            result[j] = Feature(part.kind, LineString(coords), part.tags, part.osm_id)
        for j in {i, *(j for j, _ in tips)}:
            part = result[j]
            if info["width_source"] != "estimated" and (
                not parse_length(part.tags.get("width")) or part.tags.get("mapgen:inherited_width")
            ):
                result[j] = Feature(part.kind, part.geom, {**part.tags, "width": str(width)}, part.osm_id)
        audit.append(dict(info, length_m=round(float(distance - 2 * shift), 2), width_m=width))
    return result, audit


def apron_evidence(items, audit, proj):
    """Use a published table only where one airport was independently identified."""
    import json

    airports = {row["airport"] for row in audit if "airport" in row}
    if len(airports) != 1:
        return items, {}
    code = airports.pop()
    data = json.loads(Path(__file__).with_name("apron_data.json").read_text()).get(code)
    if not data:
        return items, {}
    widths = {ref: width for width, refs in data["taxiway_m"].items() for ref in refs}
    stands = data.get("stands", {})
    result = []
    counts = {
        "airport": code,
        "source": data["source"],
        "edition": data["edition"],
        "taxiways": 0,
        "stands": 0,
        "disputed": 0,
    }
    for f in items:
        ref = f.tags.get("ref", "").upper()
        tags = f.tags.copy()
        if f.kind == "taxiway" and tags.get("aeroway") == "taxiway" and not parse_length(tags.get("width")):
            width = widths.get(ref, widths.get("*") if ref else None)
            if width:
                tags["width"] = width
                counts["taxiways"] += 1
        if f.kind == "parking_position" and ref in stands:
            from shapely.geometry import Point

            category, lat, lon = stands[ref]
            published = Point(proj.to_local(lat, lon))
            distance = (f.geom.boundary if f.geom.geom_type == "LineString" else f.geom).distance(published)
            if distance <= 20:
                tags["mapgen:stand_code"] = category
                counts["stands"] += 1
                if ref in data.get("cargo", []):
                    tags["mapgen:cargo"] = "yes"
            else:
                counts["disputed"] += 1
        result.append(Feature(f.kind, f.geom, tags, f.osm_id))
    return result, counts
