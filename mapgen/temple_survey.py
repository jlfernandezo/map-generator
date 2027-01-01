"""Compile labelled reference planes into portable --rules tags. No image paths in the GLB."""

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import Point, Polygon

from .geo import Projection
from .temples import bearing, faces

ROLES = {"door", "rose", "clock", "arched", "lancet", "segment", "screen", "tower", "finial", "cypress"}


def plane(corners):
    """Image -> unit facade. Corners ordered BL, BR, TR, TL from the viewer."""
    polygon = Polygon(corners)
    if not polygon.is_valid or polygon.area < 100 or polygon.area < 0.99 * polygon.convex_hull.area:
        raise ValueError("Invalid facade plane")
    matrix, values = [], []
    for (x, y), (u, v) in zip(corners, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        matrix.extend([[x, y, 1, 0, 0, 0, -x * u, -y * u], [0, 0, 0, x, y, 1, -x * v, -y * v]])
        values.extend([u, v])
    return np.append(np.linalg.solve(matrix, values), 1).reshape(3, 3)


def measure(spec, image, elements):
    """Require an unambiguous object, coordinate and Wikidata match before transferring observations."""
    proj = Projection(*spec["anchor"])
    matches = []
    for el in elements:
        if (
            el["type"] != "way"
            or el.get("tags", {}).get("wikidata") != spec["wikidata"]
            or "building" not in el["tags"]
        ):
            continue
        coords = [proj.to_local(**v) for v in el["geometry"]]
        if len(coords) < 4 or coords[0] != coords[-1]:
            continue
        poly = Polygon(coords)
        if poly.is_valid and poly.contains(Point(0, 0)):
            matches.append((el, poly))
    if len(matches) != 1 or matches[0][0]["id"] != spec["way"]:
        raise ValueError("Reference does not identify exactly one matching footprint")
    el, poly = matches[0]
    if list(image.size) != spec["size"]:
        raise ValueError("Reference dimensions changed")
    direction = bearing(spec["direction"])
    if direction is None:
        raise ValueError("Missing viewing direction")
    rows = faces(poly.simplify(0.15), direction, None)
    if not rows or direction @ rows[0][4] < 0.7:
        raise ValueError("View cannot be matched to facade")
    front = rows[0]
    transform = plane(spec["corners"])
    marks = []
    for role, x1, y1, x2, y2 in spec["features"]:
        # Opposite corners can lie on converging lines. Use edge centres for width and height.
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        pts = np.array([[x1, y, 1], [x2, y, 1], [x, y2, 1], [x, y1, 1]]) @ transform.T
        uv = pts[:, :2] / pts[:, 2:]
        marks.append([role, *np.round([uv[0, 0], uv[1, 0], uv[2, 1], uv[3, 1]], 4)])
    marks = validate(marks)
    rgb = np.asarray(image.convert("RGB"))
    samples = []
    for x, y in spec["samples"]:
        patch = rgb[y - 3 : y + 4, x - 3 : x + 4]
        if patch.shape != (7, 7, 3):
            raise ValueError("Sample outside reference")
        samples.append(np.median(patch, axis=(0, 1)))
    if not samples:
        raise ValueError("No wall samples")
    color = np.median(samples, axis=0)
    attrs = {
        "entrance:direction": spec["direction"],
        "mapgen:survey": json.dumps(marks, separators=(",", ":")),
        "mapgen:survey_qid": spec["wikidata"],
        "mapgen:sample_srgb": "#%02x%02x%02x" % tuple(color.astype(int)),
    }
    for label, tag in (("door", "mapgen:portals"), ("tower", "mapgen:towers")):
        count = sum(role == label for role, *_ in marks)
        if count:
            attrs[tag] = str(count)
    return "way/" + str(el["id"]), attrs, round(float(front[2]), 2)


def validate(marks):
    if not isinstance(marks, list) or not 1 <= len(marks) <= 48:
        raise ValueError("Invalid observation count")
    for role, u, v, a, b in marks:
        margin = 1.3 if role == "cypress" else 0.25
        if role not in ROLES or not (-margin <= u < v <= 1 + margin and -0.15 <= a < b <= 4):
            raise ValueError(f"Invalid facade observation {role} {u,v,a,b}")
    return marks


def read(tags):
    if (
        not tags.get("wikidata")
        or not tags.get("mapgen:survey")
        or tags.get("mapgen:survey_qid") != tags.get("wikidata")
    ):
        return []
    try:
        return validate(json.loads(tags["mapgen:survey"]))
    except (TypeError, ValueError, RecursionError):
        return []


def compile_rules(survey, elements, rules):
    spec = json.loads(Path(survey).read_text())
    path = Path(survey).parent / spec["image"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError("Different photograph than the one used for calibration")
    with Image.open(path) as image:
        key, attrs, width = measure(spec, image, elements)
    local = rules.setdefault("tags", {}).setdefault(key, {})
    if "building:colour" not in local and "building:colour" not in next(
        el["tags"] for el in elements if el["type"] == "way" and el["id"] == spec["way"]
    ):
        local["building:colour"] = attrs["mapgen:sample_srgb"]
    local.update(attrs)
    return {
        "object": key,
        "qid": spec["wikidata"],
        "width_m": width,
        "sample_srgb": attrs["mapgen:sample_srgb"],
        "observations": json.loads(attrs["mapgen:survey"]),
    }
