"""Join an official residential register to already matched metric citymodel solids."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite

from shapely.geometry import Point


@dataclass(frozen=True)
class Register:
    authority: str
    building: str
    use: str  # residential, mixed, nonresidential, unknown
    addresses: tuple[str, ...]
    # Local metric building / unit points. These are not necessarily door positions.
    points: tuple[Point, ...]
    parts: tuple[str, ...]
    year: int | None = None
    entrances: tuple[tuple[str, Point], ...] = ()
    roof: str | None = None
    storeys: int | None = None
    active: bool = True
    units: int | None = None


def decisions(objects, solids, records, features):
    """Return decisions keyed by citymodel source ID, never overriding an upstream rejection.

    Call on the complete set of matches. An authoritative building split across multiple
    solids cannot be admitted independently. Never infer an entrance from a unit centroid.
    """
    ids = Counter((r.authority, r.building) for r in records.values())
    addresses = Counter((r.authority, a) for r in records.values() for a in r.addresses)
    parts = Counter((r.authority, p) for r in records.values() for p in r.parts)
    matched = [o for o in objects if o["status"] == "matched"]
    sources = Counter(o["source_id"] for o in matched)
    targets = Counter(o["osm_id"] for o in matched)
    out = {}
    for obj in matched:
        key, osm_id = obj["source_id"], obj["osm_id"]
        r = records.get(key)
        row = out[key] = dict(osm_id=osm_id, accepted=False, reason="missing_record")
        if r is None:
            continue
        row.update(authority=r.authority, building=r.building, use=r.use, units=r.units, parts=r.parts,
                   year=r.year, storeys=r.storeys, roof=r.roof, addresses=r.addresses)
        solid, feature = solids.get(key), features.get(osm_id)
        if (not r.active or not r.building or not r.authority or not r.addresses
                or not all(r.addresses) or not r.parts or not all(r.parts)):
            row["reason"] = "incomplete"
        elif (ids[r.authority, r.building] != 1 or targets[osm_id] != 1 or sources[key] != 1
              or any(addresses[r.authority, a] != 1 for a in r.addresses)
              or any(parts[r.authority, p] != 1 for p in r.parts)):
            row["reason"] = "ambiguous"
        elif r.use != "residential":
            row["reason"] = "use"
        elif r.units not in (1, 2):
            row["reason"] = "unit_count"
        elif not solid or not feature or solid.identifier != key or not isfinite(solid.height) or solid.height <= 0:
            row["reason"] = "missing_geometry"
        elif (feature.tags.get("building") not in {"house", "residential", "yes",
                                                    "detached", "semidetached_house", "terrace"}
              or any(k in feature.tags for k in ("shop", "office", "amenity", "tourism", "industrial"))):
            row["reason"] = "conflicting_use"
        elif not r.points or not all(solid.footprint.contains(p) and feature.geom.contains(p) for p in r.points):
            row["reason"] = "location_conflict"
        else:
            row.update(accepted=True, reason="registered_residential", height_model_m=solid.height,
                       entrance_xy_m={a: [p.x, p.y] for a, p in r.entrances
                                      if a in r.addresses and solid.footprint.boundary.distance(p) <= 1})
    return out
