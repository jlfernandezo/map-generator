"""Ordered, reproducible regional choices among the shared PBR facade sheets."""

import math

from .facade_types import PROFILES, _hash, _kind, build_year


class RegionalFacades:
    def __init__(self, settings):
        self.region = settings.get("facade_region", "auto")
        self.rows = settings.get("facade_profiles", [])
        if not isinstance(self.region, str) or not isinstance(self.rows, list):
            raise ValueError("Expected a string facade_region and a list of facade_profiles")
        for i, row in enumerate(self.rows):
            label = f"buildings.facade_profiles[{i}]"
            if not isinstance(row, dict) or row.keys() - {"region", "country", "use", "since", "until", "weights"}:
                raise ValueError(f"{label}: invalid selectors")
            if any(not isinstance(row.get(k, ""), str) for k in ("region", "country", "use")):
                raise ValueError(f"{label}: selectors must be strings")
            if any(type(row.get(k, 0)) is not int for k in ("since", "until")) or row.get("since", 0) > row.get("until", 9999):
                raise ValueError(f"{label}: invalid year interval")
            weights = row.get("weights")
            if not isinstance(weights, dict) or not weights or weights.keys() - PROFILES.keys():
                raise ValueError(f"{label}: specify weights for known profiles")
            if any(type(v) not in (int, float) or not 0 < v <= 1e12 or not math.isfinite(v) for v in weights.values()):
                raise ValueError(f"{label}: expected finite positive weights up to 1e12")

    def choose(self, tags, osm_id, country, climate, photo=None):
        if not self.rows or any(tags.get(key) for key in ("mapgen:facade", "building:material", "building:facade:material")):
            return None
        if photo and (photo.get("glass") or photo.get("window_ratio") is not None or photo.get("colour") is not None):
            return None
        region = climate if self.region == "auto" else self.region
        use = tags.get("building:use") or _kind(tags)
        year = build_year(tags)
        for row in self.rows:
            if row.get("region", region) != region or row.get("country", country) != country or row.get("use", use) != use:
                continue
            if "since" in row or "until" in row:
                if year is None or not row.get("since", 0) <= year <= row.get("until", 9999):
                    continue
            # Sorting keys keeps equivalent JSON documents equivalent.
            weights = row["weights"]
            names = sorted(weights)
            target = _hash(osm_id, 1083) * sum(weights[k] for k in names)
            for name in names:
                target -= weights[name]
                if target < 0:
                    return name
            return names[-1]
        return None
