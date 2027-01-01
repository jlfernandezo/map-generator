"""Extract station-specific hints from a georeferenced photo and measured tie points.

Only numeric observations are retained. See docs/forecourts for acquisition licences.
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import Point, Polygon

from mapgen.geo import Projection


def strip_colours(path, obs):
    """Median colour per horizontal scanline, compressed into runs of similar colour."""
    frame = Image.open(path).convert("RGB").resize(obs["resize"])
    x0, y0, x1, y1 = obs["strip"]
    x, y = obs["origin"]
    rows = np.median(np.array(frame)[y + y0 : y + y1, x + x0 : x + x1], axis=1)
    # Approximate exposure compensation. Keep dark shadow bands distinct.
    rows = np.clip(rows * np.clip(220 / max(1.0, np.percentile(rows, 98)), 1.0, 1.65), 0, 255)
    groups = []
    for row in rows[::-1]:
        if not groups or np.linalg.norm(np.median(groups[-1], axis=0) - row) > 68:
            groups.append([])
        groups[-1].append(row)
    while len(groups) > 1 and (min(map(len, groups)) < 3 or len(groups) > 5):
        i = int(np.argmin(list(map(len, groups))))
        j = min(
            [j for j in (i - 1, i + 1) if 0 <= j < len(groups)],
            key=lambda j: np.linalg.norm(np.mean(groups[i], axis=0) - np.mean(groups[j], axis=0)),
        )
        groups[j].extend(groups.pop(i))
    return [[len(g), "#{:02x}{:02x}{:02x}".format(*tuple(np.median(g, axis=0).astype(int)))] for g in groups]


def rules(data, obs):
    elements = {f"{e['type']}/{e['id']}": e for e in data["elements"]}
    roof = elements[f"way/{obs['way']}"]
    station = elements[obs["station"]]
    if station["tags"].get("amenity") != "fuel" or roof["tags"].get("building") != "roof":
        raise ValueError("Expected a station and a roof")
    proj = Projection(data["lat"], data["lon"])

    def point(pt):
        return proj.to_local(pt["lat"], pt["lon"])

    pts = np.array([point(pt) for pt in roof["geometry"]])
    footprint = Polygon(pts)
    if station["type"] == "node":
        matched = footprint.contains(Point(*point(station)))
    else:
        matched = Polygon([point(pt) for pt in station["geometry"]]).covers(footprint)
    if not matched:
        raise ValueError("Photo station and roof do not match")
    rows, target = [], []
    for index, u, v in obs["controls"]:
        x, y = pts[index]
        rows.extend([[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]])
        target.extend([u, v])
    solution, _, rank, _ = np.linalg.lstsq(rows, target, rcond=None)
    if rank < 8:
        raise ValueError("Need four non-collinear control points")
    transform = np.append(solution, 1).reshape(3, 3)
    for index, u, v in obs["controls"]:
        a, b, w = transform @ [*pts[index], 1]
        if abs(w) < 1e-9 or np.hypot(a / w - u, b / w - v) > 8:
            raise ValueError("Inconsistent control points")
    locations = []
    for u, v in obs["columns"]:
        x, y, w = np.linalg.solve(transform, [u, v, 1])
        if abs(w) < 1e-9 or not footprint.contains(Point(x / w, y / w)):
            raise ValueError("Unstable projection")
        lat, lon = proj.to_geo(x / w, y / w)
        locations.append(f"{lat:.8f},{lon:.8f}")
    # The apparent ratio is an estimate. No absolute height is measured here.
    height_px = np.median([foot - y for (_, y), foot in zip(obs["columns"], obs["feet"])])
    thickness = obs["strip"][3] - obs["strip"][1]
    a, b = obs["edge"]
    direction = pts[b] - pts[a]
    bearing = np.degrees(np.arctan2(*direction)) % 180
    tags = {
        "mapgen:photo_pillars": ";".join(locations),
        "mapgen:pillar_colour": obs["colour"],
        "mapgen:strip": ";".join(f"{n},{c}" for n, c in obs["samples"]),
        "mapgen:strip_axis": f"{bearing:.2f}",
        "mapgen:strip_ratio": f"{thickness / (height_px + thickness):.3f}",
        **obs.get("additional", {}),
    }
    result = {f"way/{roof['id']}": tags}
    if obs.get("store"):
        store = elements[obs["store"]]
        if (
            store["tags"].get("shop") != "convenience"
            or footprint.distance(Polygon([point(pt) for pt in store["geometry"]])) > 1
        ):
            raise ValueError("Shop does not adjoin station")
        if not any(k in store["tags"] for k in ("building:levels", "height", "building:height")):
            result[obs["store"]] = {"building:levels": "1"}
    return {"tags": result}


if __name__ == "__main__":
    root = Path(__file__).parent
    config = root / "photo/controls.json"
    observations = json.loads(config.read_text())
    for name, obs in observations.items():
        data = json.loads((root / "context" / (name + ".json")).read_text())
        if len(sys.argv) > 1:
            obs["samples"] = strip_colours(Path(sys.argv[1]) / (name + ".jpg"), obs)
        (root / "photo" / (name + ".json")).write_text(json.dumps(rules(data, obs), indent=2) + "\n")
    if len(sys.argv) > 1:
        config.write_text(json.dumps(observations, indent=2, ensure_ascii=False) + "\n")
