"""Optional conservative filter for the residential selector only."""
from math import isfinite


def _finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value)


def improvement(previous, proposed, survey):
    """Require a strict advantage over the baseline across a ±1 m uncertainty band."""
    if not isinstance(survey, dict) or not survey:
        return "missing_height_survey"
    height = survey.get("laser_height_m")
    if not all(_finite(x) and x > 0 for x in (previous, proposed, height)):
        return "invalid_height"
    support = ("ground_points", "points", "interior_m2", "sample_m2")
    if (not all(_finite(survey.get(field)) for field in support)
            or min(survey["ground_points"], survey["points"]) < 30
            or survey["interior_m2"] <= 0 or survey["sample_m2"] < .8 * survey["interior_m2"]):
        return "limited_support"
    if not _finite(survey.get("roof_mae_m")) or not 0 <= survey["roof_mae_m"] <= 1:
        return "roof_conflict"
    if any(abs(proposed-z) >= abs(previous-z) for z in (height-1., height+1.)):
        return "uncertain_improvement"
    return None


def protect_neighbours(rows, solids, features):
    """Recheck after each fallback, since restoring a neighbour changes the boundary."""
    import shapely

    ids = list(features)
    originals = [features[k].geom for k in ids]
    positions = {key: i for i, key in enumerate(ids)}
    while True:
        active = {positions[r["osm_id"]]: k for k, r in rows.items() if r["accepted"]}
        if not active:
            return
        current = originals.copy()
        for i, key in active.items():
            current[i] = solids[key].footprint
        tree = shapely.STRtree(current)
        bad = set()
        for i in active:
            for j in tree.query(current[i], predicate="intersects"):
                if i == j:
                    continue
                previous = originals[i].intersection(originals[j]).area
                if current[i].intersection(current[j]).area > previous + .01:
                    bad.add(i)
        if not bad:
            return
        for i in bad:
            rows[active[i]].update(reason="neighbour_overlap", accepted=False)
