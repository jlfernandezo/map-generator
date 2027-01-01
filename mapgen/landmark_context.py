"""Join surveyed elevations to their mapped owners. All geometry uses local metres."""

import base64
import io
import json
import math

import numpy as np
from PIL import Image
import shapely

from . import extras, iconic, layers, props
from .gltf import MeshBuilder
from .osm import parse_length


def mapped_wings(features):
    """Group contiguous heritage porticoes via shared identity, never by building name."""
    gates = [
        f for f in features if f.kind == "building" and f.tags.get("building") == "gate" and f.tags.get("wikidata")
    ]
    if not gates:
        return {}
    wings = {}
    nearby = [
        f
        for f in features
        if f.kind == "building"
        and f.tags.get("heritage") not in (None, "no")
        and not any(k in f.tags for k in ("office", "shop", "amenity"))
    ]
    for f in nearby:
        if f.tags.get("building") != "yes":
            continue
        matches = [g for g in gates if g.tags["wikidata"] == f.tags.get("wikidata") and g.geom.distance(f.geom) < 1]
        if len(matches) == 1:
            wings[id(f)] = matches[0]
    for f in nearby:
        if f.tags.get("building") != "gatehouse" or not f.tags.get("architect"):
            continue
        parents = {
            id(wings[id(g)]): wings[id(g)]
            for g in nearby
            if id(g) in wings
            and g.tags.get("building") == "yes"
            and f.tags["architect"] == g.tags.get("architect")
            and g.geom.distance(f.geom) < 1
        }
        if len(parents) == 1:
            owner = next(iter(parents.values()))
            if f.tags.get("wikidata", owner.tags["wikidata"]) == owner.tags["wikidata"]:
                wings[id(f)] = owner
    return wings


def index(features, rules, proj, notes):
    """Only local rules may opt a mapped building into a photographic survey."""
    surveys, wings = {}, mapped_wings(features)
    assignments = rules.get("tags") or {}
    if not assignments:
        return surveys, wings
    active = []
    for f in features:
        if f.kind != "building" or "mapgen:survey" not in f.tags:
            continue
        data = survey(f, proj)
        if data and assignments.get(data["object"], {}).get("mapgen:survey") == f.tags["mapgen:survey"]:
            surveys[id(f)] = data
            active.append(f)
        else:
            notes.append(f"Referencia descartada por identidad o geometría incompatible: {f.osm_id}")
    for f in features:
        ref = f.tags.get("mapgen:wing")
        if not ref or assignments.get(f"way/{f.osm_id}", {}).get("mapgen:wing") != ref:
            continue
        candidates = [owner for owner in active if owner.tags["wikidata"] == ref and owner.geom.distance(f.geom) < 30]
        if len(candidates) == 1:
            wings[id(f)] = candidates[0]
    return surveys, wings


def visible_context(features, surveys):
    """Exclude explicitly subterranean volumes from a surveyed plaza's surface scene."""
    if not surveys:
        return features
    plazas = [f.geom.buffer(min(f.geom.length * 0.6, 100)) for f in features if id(f) in surveys]
    return [
        f
        for f in features
        if not (
            f.kind in ("building", "building_part", "platform", "rail")
            and f.tags.get("location") == "underground"
            and any(area.intersects(f.geom) for area in plazas)
        )
    ]


def survey(feature, proj):
    """Reject moved, replaced, mismatched or implausible observations. Never fetch URLs here."""
    t = feature.tags
    raw = t.get("mapgen:survey")
    if not isinstance(raw, str) or not raw or len(raw) > 2000000:
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data["wikidata"] != t.get("wikidata") or not data["wikidata"]:
            return None
        if data["object"] not in (f"way/{feature.osm_id}", f"relation/{feature.osm_id}"):
            return None
        centre, _, _, u, v = layers._rectangle_axes(feature.geom)
        if not np.linalg.norm(centre - proj.to_local(*data["anchor"])) < 5:
            return None
        if len(data["size"]) != 2 or not np.allclose(data["size"], [2 * u, 2 * v], rtol=0.04):
            return None
        if not isinstance(data["credit"], str) or not data["credit"] or not feature.geom.is_valid:
            return None
        if "atlas" in data:
            from . import landmark_views

            panels = data["panels"]
            if isinstance(panels, dict) and "registered" in panels and not landmark_views.validate(data, feature):
                return None
            if (
                not isinstance(panels, dict)
                or not 0 < len(panels) <= 8
                or sorted(panels.values()) != list(range(len(panels)))
            ):
                return None
            image = base64.b64decode(data["atlas"], validate=True)
            with Image.open(io.BytesIO(image), formats=["JPEG"]) as im:
                if im.size != (512, 256 * len(panels)):
                    return None
                im.load()
            data["image"] = image
            data["mesh"] = MeshBuilder()
        elif not (
            0.45 < data["rim"] < 1
            and 0 < data["opening"] <= data["spacing"] < 1
            and isinstance(data["tower"], str)
            and 1 <= len(data["slots"]) <= 20
            and all(0 <= a < b <= 1 for a, b in data["slots"])
        ):
            return None
        return data
    except (KeyError, TypeError, ValueError, AttributeError, OSError, Image.DecompressionBombError, OverflowError):
        return None


def panel(data, key, centre, axis, width, z, h, shade, trim=None):
    """Use one atlas per site, with inset UVs so adjacent reliefs stay separate."""
    if key not in data.get("panels", {}):
        return
    idx = data["panels"][key]
    n = len(data["panels"])
    left, right = centre - axis * width / 2, centre + axis * width / 2
    if trim is not None and key in ("frieze", "table", "pier_left", "pier_right") and min(width, h) > 0.35:
        # A stepped stone surround follows the calibrated extent. Depth is estimated.
        normal = np.array([axis[1], -axis[0]])
        depth = min(0.19, 0.13 * h, 0.08 * width)
        for edge in (-1, 1):
            base = z if edge < 0 else z + h
            for fraction, offset, scale in ((0.52, 0.0, 0.82), (1, 0.44, 1.1)):
                mid = centre + normal * depth * (fraction - 0.45)
                level = base + edge * offset * depth
                layers.add_oriented_box(
                    trim,
                    mid,
                    axis,
                    width / 2 + depth,
                    depth * fraction,
                    level - depth * 0.24,
                    level + depth * 0.24,
                    np.array(shade) * scale,
                    bottom=True,
                )
            layers.add_oriented_box(
                trim,
                centre + axis * edge * (width / 2 + depth * 0.35),
                axis,
                depth * 0.4,
                depth,
                z,
                z + h,
                shade,
                bottom=True,
            )
        data["estimated_stone_surrounds"] = data.get("estimated_stone_surrounds", 0) + 1
    v0, v1 = (idx + 0.01) / n, (idx + 0.99) / n
    data["mesh"].add(
        [[*left, z], [*right, z], [*right, z + h], [*left, z + h]],
        [axis[1], -axis[0], 0],
        [0, 1, 2, 0, 2, 3],
        [[0.005, v1], [0.995, v1], [0.995, v0], [0.005, v0]],
        shade,
    )


def classical(p, owner, poly, ref, low, high, data, coarse):
    """Place mouldings on the edges of the surveyed slabs, reliefs on the actual piers."""
    c, a, b, u, v = layers._rectangle_axes(owner.geom)
    centre, axis, side, w, d = layers._rectangle_axes(poly)
    z = ref + high
    trim = None if coarse else p.trim
    arch = owner.tags.get("building") == "triumphal_arch"
    wing = owner.tags.get("mapgen:wing")
    shade = np.array([0.83, 0.75, 0.63] if arch else [0.69, 0.51, 0.31])
    if wing and low and owner.tags.get("mapgen:pediment") == "yes":
        # Gable on the short ends, aligned with the portico rather than the central gate.
        for sign in (-1, 1):
            end = centre + sign * w * axis
            l, r = end - side * d, end + side * d
            tip = [*end, z + d * 0.34]
            order = [0, 1, 2] if np.linalg.det([axis, side]) * sign > 0 else [2, 1, 0]
            p.trim.add([[*l, z], [*r, z], tip], [*(sign * axis), 0], order, None, shade)
            for q in [l, r]:
                props.tube(p.trim, [[*q, z], tip], 0.18, 6, shade * 1.12)
        for sign in [-1, 1]:
            q = centre + sign * d * side
            iconic.quad(
                p.trim,
                [
                    [*(q - axis * w), z],
                    [*(q + axis * w), z],
                    [*(centre + axis * w), z + d * 0.34],
                    [*(centre - axis * w), z + d * 0.34],
                ][:: 1 if np.linalg.det([axis, side]) * sign < 0 else -1],
                np.array([0.18, 0.41, 0.34]),
            )
        p.count("observed_pediments")
    if wing and not low and owner.tags.get("mapgen:pediment") == "yes" and poly.area > 30:
        # The portico's rear wall is a separate mapped part. Keep the opening behind its columns.
        for sign in (-1, 1):
            face = centre + axis * sign * (w + 0.04)
            right = np.array([-axis[1], axis[0]]) * sign
            panel(data, "doors", face, right, 2 * d * 0.58, ref, high * 0.91, shade)
            for offset in (-0.58, 0.58):
                layers.add_oriented_box(
                    p.trim, face + right * d * offset, right, 0.13, 0.18, ref, ref + high * 0.91, shade * 1.1
                )
        p.count("observed_portico_doors")
    if not arch and not wing and low and w < u * 0.78 and poly.contains(owner.geom.centroid):
        # The sculpted tablet belongs on the smaller central attic, above the main cornice.
        edge = np.asarray(poly.exterior.coords)
        for sign in (-1, 1):
            out = b * sign
            right = np.array([-out[1], out[0]])
            front = centre + out * ((edge - centre) @ out).max()
            span = np.ptp(edge @ right)
            panel(
                data,
                "table",
                front + out * 0.06,
                right,
                span * 0.9,
                ref + low + 0.18 * (high - low),
                0.61 * (high - low),
                shade,
                trim,
            )
            for t in (0.12, 0.82):
                layers.add_oriented_box(
                    p.trim,
                    front,
                    right,
                    span * 0.51,
                    0.19,
                    ref + low + (high - low) * t,
                    ref + low + (high - low) * t + 0.15,
                    shade,
                )
        p.count("observed_attic_tablets")
    if not low:
        if not arch or high < 10 or poly.area < 40:
            return
        # One sculpted panel per pier, on the face opposite the crossing.
        out = b * np.sign((centre - c) @ b)
        along = np.array([-out[1], out[0]])
        xy = np.asarray(poly.exterior.coords)
        span = np.ptp(xy @ along)
        front = centre + out * ((xy - centre) @ out).max()
        key = "pier_left" if (centre - c) @ along < 0 else "pier_right"
        panel(data, key, front + out * 0.13, along, span * 0.56, ref + 0.192 * high, 0.49 * high, shade, trim)
        panel(data, "table", front + out * 0.13, along, span * 0.77, ref + 0.803 * high, 0.146 * high, shade)
        for ratio in (0.18, 0.72, 0.79, 0.952):
            layers.add_oriented_box(
                p.trim,
                centre,
                axis,
                w + 0.21,
                d + 0.15,
                ref + high * ratio,
                ref + high * ratio + 0.31,
                shade,
                bottom=True,
            )
        p.count("surveyed_piers")
        return
    if w < 0.78 * u and not wing:
        return
    height = high - low
    for frac, depth in [(0.03, 0.18), (0.9, 0.35)]:
        base = ref + low + height * frac
        layers.add_oriented_box(
            p.trim, centre, axis, w + depth, d + depth, base, base + min(height * 0.09, 0.33), shade, bottom=True
        )
    if wing or height < 1:
        return
    for sign in [-1, 1]:
        normal = side * sign
        along = np.array([-normal[1], normal[0]])
        front = centre + normal * (d + 0.05)
        if arch and height > 5:
            panel(data, "attic", front, along, 2 * w, ref + low + 0.63 * height, height * 0.26, shade)
            panel(data, "frieze", front, along, 2 * w, ref + low + 0.21 * height, height * 0.18, shade, trim)
            panel(
                data,
                "table",
                centre + np.array([along[1], -along[0]]) * (d + 0.12),
                along,
                w * 0.74,
                ref + low + 0.018 * height,
                height * 0.16,
                shade,
            )
        elif not arch:
            panel(data, "frieze", front, along, 2 * w, ref + low + 0.28 * height, 0.53 * height, shade, trim)
        if not coarse:
            count = min(46, int(w * 1.6))
            for j in range(count):
                point = front + along * (2 * (j + 0.5) / count - 1) * w
                layers.add_oriented_box(
                    p.trim, point, along, 0.16, 0.22, z - 0.1 * height - 0.22, z - 0.1 * height, shade
                )
    p.count("surveyed_entablatures")


def depiction(feature, proj, fetcher):
    """Identify the depicted class via a geochecked artwork claim, never via its name."""
    import re
    from .fetch import FetchError

    def entity(key):
        if not re.fullmatch(r"Q[1-9][0-9]{0,12}", str(key)):
            return {}
        url = f"https://www.wikidata.org/wiki/Special:EntityData/{key}.json"
        item = json.loads(fetcher.get(url, retries=1))["entities"][key]
        return item if item["id"] == key else {}

    try:
        claims = entity(feature.tags.get("wikidata"))["claims"]

        def values(prop):
            return [c["mainsnak"]["datavalue"]["value"] for c in claims[prop] if c.get("rank") != "deprecated"]

        coords = values("P625")
        if len(coords) != 1:
            return
        pos = proj.to_local(coords[0]["latitude"], coords[0]["longitude"])
        if not np.linalg.norm(pos - np.array(feature.geom.coords[0])) <= 5:
            return
        for subject in values("P180")[:3]:
            item = entity(subject["id"])
            label = item.get("labels", {}).get("en", {}).get("value", "").casefold()
            if label == "quadriga":
                return label, subject["id"]
    except (FetchError, OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return


def crown(owner, details, ref, p, survey=None, proj=None, fetcher=None):
    """A mapped rooftop chariot, with direction and vertical interval from the node."""
    for f in details:
        t = f.tags
        if (
            f.kind != "monument"
            or t.get("location") != "roof"
            or f.geom.geom_type != "Point"
            or not owner.geom.covers(f.geom)
        ):
            continue
        z0 = parse_length(t.get("min_height"))
        top = parse_length(t.get("height"))
        if not z0 or not top or not 2 < top - z0 < 15:
            continue
        direction = t.get("direction", "").lower()
        bearing = {"east": 90, "north": 0, "south": 180, "west": 270}.get(direction, parse_length(direction))
        if bearing is None or not math.isfinite(bearing):
            continue
        known = t.get("subject") == "quadriga" or (survey or {}).get("roof_subject") == "quadriga"
        if not known and proj is not None and fetcher is not None and not t.get("subject"):
            result = depiction(f, proj, fetcher)
            if result:
                known = True
                p.count("confirmed_depictions")
        if not known:
            # The depicted subject is unknown. Reuse the generic artwork at the
            # mapped interval instead of stacking its full top elevation on the roof.
            if t.get("artwork_type") != "statue":
                continue
            mesh = MeshBuilder()
            extras.robed_figure(top - z0, f.osm_id, mesh, colour=extras.statue_colour(t))
            pos, norm, uv, col, idx = mesh.arrays()
            pos[:, 2] -= pos[:, 2].min()
            pos *= (top - z0) / pos[:, 2].max()
            angle = math.radians(bearing)
            mat = np.array([[math.sin(angle), math.cos(angle), 0], [-math.cos(angle), math.sin(angle), 0], [0, 0, 1]])
            p.trim.add(pos @ mat + [f.geom.x, f.geom.y, ref + z0], norm @ mat, idx, uv, col)
            p.count("estimated_roof_statues")
            return f
        theta = math.radians(bearing)
        forwards = np.array([math.sin(theta), math.cos(theta), 0])
        across = np.array([-forwards[1], forwards[0], 0])
        mesh = MeshBuilder()
        patina = (0.105, 0.28, 0.19)
        # Model in units of a six-metre sculptural group, then transform to the measured interval.
        for i in range(4):
            extras.horse(mesh, (0.9, (i - 1.5) * 1.65, 0), 1.34, i, patina)
        for side in [-1, 1]:
            pts = [
                [-1.4 + math.cos(t) * 0.83, side * 1.17, 0.88 + math.sin(t) * 0.83]
                for t in np.linspace(0, math.tau, 17)
            ]
            props.tube(mesh, pts, 0.1, 5, patina)
            for pt in pts[::4]:
                props.tube(mesh, [[-1.4, side * 1.17, 0.88], pt], 0.06, 4, patina)
        props.box_mesh(mesh, [-2.3, -1.05, 0.69], [-0.6, 1.05, 1.11], patina)
        extras.robed_figure(3.1, 12, mesh, (-1.45, 0, 1.11), patina)
        props.tube(mesh, [[-0.8, -0.62, 1.1], [-0.8, -0.62, 5.8]], 0.065, 6, patina)
        props.tube(
            mesh,
            [[-0.8, -0.62 + 0.42 * math.cos(t), 5.22 + 0.42 * math.sin(t)] for t in np.linspace(0, math.tau, 17)],
            0.08,
            5,
            patina,
        )
        mat = np.stack([forwards, across, iconic.UP])
        pos, norm, uv, col, idx = mesh.arrays()
        p.trim.add(pos @ mat * ((top - z0) / 6) + [f.geom.x, f.geom.y, ref + z0], norm @ mat, idx, uv, col)
        p.count("mapped_quadriga")
        return f


def forecourt(owner, features, sample, p, coarse):
    """Mapped chains near an arch or gate. Respect actual breaks and the sidewalk grade."""
    boundary = owner.geom.buffer(min(52, owner.geom.length * 0.27))
    for f in features:
        if f.tags.get("barrier") != "chain" or f.geom.geom_type != "LineString" or not boundary.intersects(f.geom):
            continue
        for line in shapely.get_parts(boundary.intersection(f.geom)):
            if line.length < 0.6:
                continue
            spans = min(120, math.ceil(line.length / 3.4))
            pts = shapely.get_coordinates(
                shapely.line_interpolate_point(line, np.linspace(0, line.length, spans + 1))
            )
            z = sample(pts[:, 0], pts[:, 1])
            prev = None
            for xy, h in zip(pts, z):
                pole = np.r_[xy, h + 0.86]
                props.tube(p.trim, [[*xy, h - 0.15], pole], 0.105, 5, iconic.DARK, cap=True)
                if prev is not None and not coarse:
                    props.tube(p.trim, [prev, (prev + pole) / 2 - [0, 0, 0.22], pole], 0.034, 3, iconic.DARK)
                prev = pole
            p.count("mapped_chain_runs")


def bowl_profile(poly, tags, features, height):
    """Infer an access facade only on a single mapped taller, rectangular perimeter part.

    Bounds on rake apply to the estimate alone. Keep the explicit overall height at the
    tower, never alter an independently measured roof, stand or elevated occupied part.
    """
    levels = str(tags.get("building:levels", ""))
    if (
        len(poly.interiors) != 1
        or not levels.isdecimal()
        or not 1 <= int(levels) <= 5
        or not 12 <= height <= 60
        or parse_length(tags.get("height")) != height
        or tags.get("covered") == "yes"
        or tags.get("roof:shape") in ("dome", "round")
    ):
        return
    candidates = []
    for f in features:
        t = f.tags
        count = str(t.get("building:levels", ""))
        if (
            f.kind != "building_part"
            or t.get("building:part") != "yes"
            or not count.isdecimal()
            or not int(levels) < int(count) <= 9
            or not poly.covers(f.geom)
            or any(
                k in t
                for k in (
                    "height",
                    "building:height",
                    "building:min_level",
                    "min_height",
                    "shop",
                    "office",
                    "amenity",
                    "indoor",
                    "roof:shape",
                )
            )
            or poly.exterior.distance(f.geom) > 2
            or not 40 < f.geom.area < poly.area * 0.05
        ):
            continue
        c, axis, _, w, d = layers._rectangle_axes(f.geom)
        offset = c - np.array(poly.centroid.coords[0])
        if (
            not 7 < w < 35
            or not 1.5 < w / d < 8
            or f.geom.area < 3.2 * w * d
            or abs(axis @ offset) > 0.35 * np.linalg.norm(offset)
        ):
            continue
        candidates.append((f, int(count), w))
    if len(candidates) != 1:
        return
    tower, floors, w = candidates[0]
    depth = 2 * poly.area / poly.length
    rim = min((1.2 + depth * np.tan(np.radians(34))) / height, 1 - 0.8 / floors)
    if not 0.50 < rim < 0.94:
        return
    # Floor centres and widths are explicit estimates, never label them as image measurements.
    spacing = float(np.clip(height / floors * 0.65, 3, 7) / (2 * w))
    return dict(
        tower="way/" + str(tower.osm_id),
        rim=float(rim),
        spacing=spacing,
        opening=0.73 * spacing,
        slots=[((i + 0.15) / floors, (i + 0.55) / floors) for i in range(1, floors)],
        estimated=True,
    )


def entrance(poly, data, features):
    if not data or not poly.interiors or "tower" not in data or "mesh" in data:
        return None
    return next(
        (
            f
            for f in features
            if f.kind == "building_part"
            and data["tower"] == f"way/{f.osm_id}"
            and 4 < f.geom.area < poly.area * 0.15
            and poly.exterior.distance(f.geom) < 5
            and poly.intersects(f.geom)
        ),
        None,
    )


def galleries(p, poly, ref, top, rim, tower, data, bowl, coarse, base):
    """Elevation measured on a straight-on access tower, unwrapped along the real bowl."""
    white = np.array([0.86, 0.85, 0.82])
    dark = np.array([0.035, 0.047, 0.066])
    axis_c, _, across, w, d = layers._rectangle_axes(tower.geom)
    normal = across if (axis_c - np.array(poly.centroid.coords[0])) @ across >= 0 else -across
    axis = np.array([-normal[1], normal[0]])
    span = 2 * w
    # Nearest distance places an oblique tower partly inside the bowl. Find the
    # outermost point of the ring over the entire width of this frontage.
    limit = d + 8.0
    strip = shapely.Polygon(
        [axis_c + u * axis * (w + 1) + v * normal * limit for u, v in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
    )
    section = shapely.get_coordinates(poly.exterior.intersection(strip))
    reach = max(d, float(np.max((section - axis_c) @ normal))) if len(section) else d
    front = axis_c + normal * (reach + 0.55)

    def rectangle(mid, right, width, z0, z1, colour):
        l, r = mid - right * width / 2, mid + right * width / 2
        iconic.quad(p.trim, [[*l, z0], [*r, z0], [*r, z1], [*l, z1]], colour)

    height = top - ref
    half_depth = (reach + 0.55 + d) / 2
    layers.add_oriented_box(p.solid, front - normal * half_depth, axis, w, half_depth, base, top, white)
    for i, (low, high) in enumerate(data["slots"]):
        z = ref + height * (low + high) / 2
        rectangle(front + 0.05 * normal, axis, span * 0.32, ref + height * low, ref + height * high, dark)
        if not coarse:
            # Bound the reveal by the measured interval. Keep the glazing behind its projecting edges.
            depth = min(0.23, (high - low) * height * 0.14)
            for edge in (low, high):
                level = ref + height * edge
                layers.add_oriented_box(
                    p.trim,
                    front + normal * depth,
                    axis,
                    span * 0.165,
                    depth,
                    level - 0.06,
                    level + 0.06,
                    white,
                    bottom=True,
                )
            for sign in [-1, 1]:
                layers.add_oriented_box(
                    p.trim,
                    front + normal * depth + axis * sign * span * 0.16,
                    axis,
                    0.09,
                    depth,
                    ref + height * low,
                    ref + height * high,
                    white,
                    bottom=True,
                )
            p.count("estimated_window_reveals")
            for sign in [-1, 1]:
                point = front + sign * axis * w * 0.82
                props.tube(p.trim, [[*point, z], [*(point + 0.13 * normal), z]], 0.67, 12, dark, cap=True)
        p.count("estimated_window_bands" if data.get("estimated") else "observed_window_bands")
    layers.add_oriented_box(p.trim, front, axis, w + 1, 2, ref + 5.4, ref + 5.95, white, bottom=True)
    for sign in [-1, 0, 1]:
        rectangle(front + normal * 0.08 + axis * sign * 4, axis, 3.7, base, ref + 5.4, dark)
    for k in [-1, 1]:
        props.tube(
            p.trim,
            [
                [*(front + normal * 1.7 + k * axis * w * 0.83), base],
                [*(front + normal * 1.7 + k * axis * w * 0.83), ref + 5.4],
            ],
            0.27,
            6,
            white,
        )
    ring = shapely.orient_polygons(poly).exterior
    count = int(np.clip(round(ring.length / (span * data["spacing"])), 20, 240))
    xyz = shapely.get_coordinates(shapely.line_interpolate_point(ring, np.linspace(0, ring.length, count + 1)))
    # Keep original corners on the structural wall. Sampling bays alone cuts across bends.
    edge = np.array(ring.coords)
    for a, b in zip(edge, edge[1:]):
        if np.linalg.norm(b - a) > 0.001:
            iconic.quad(p.solid, [[*a, base], [*b, base], [*b, rim], [*a, rim]], white)
    emitted = 0
    for k, (a, b) in enumerate(zip(xyz, xyz[1:])):
        width = np.linalg.norm(b - a)
        if width < 0.2:
            continue
        right = (b - a) / width
        out = np.array([right[1], -right[0]])
        mid = (a + b) / 2
        if abs((mid - axis_c) @ axis) < w + width * 0.52 and abs((mid - axis_c) @ normal) < limit:
            continue  # entrance replaces these bays, including their projecting cornice
        emitted += 1
        mid += out * max(
            0.0, float((np.array(ring.interpolate((k + 0.5) * ring.length / count).coords[0]) - mid) @ out)
        )
        layers.add_oriented_box(
            p.trim, mid + out * 0.85, right, width * 0.52, 1.33, rim - 0.44, rim + 0.35, white, bottom=True
        )
        rectangle(
            mid + out * 0.08,
            right,
            width * min(0.9, data["opening"] / data["spacing"]),
            ref + height * 0.21,
            ref + height * 0.38,
            dark,
        )
        if k % 3 == 0:
            rectangle(mid + out * 0.12, right, width * 0.85, base, ref + 4.6, dark)
            layers.add_oriented_box(
                p.trim, mid + out * 0.6, right, width * 0.51, 0.83, ref + 4.65, ref + 5, white, bottom=True
            )
        if not coarse:
            props.tube(p.trim, [[*a, rim - 2.25], [*(a + out * 1.8), rim - 0.35]], 0.18, 4, white)
            if k % 4 == 0:
                props.tube(p.trim, [[*a, rim], [*a, rim + 3.4]], 0.045, 4, iconic.DARK)
            rectangle(mid + out * 0.13, right, 0.13, ref + height * 0.21, ref + height * 0.38, white)
    p.count("estimated_gallery_bays", emitted)
    if bowl and bowl.canopy is not None and not coarse:
        for cover in shapely.get_parts(bowl.canopy):
            if cover.geom_type != "Polygon" or cover.interiors:
                continue
            q, x, y, u, v = layers._rectangle_axes(cover)
            for t in np.linspace(-u * 0.92, u * 0.92, min(24, max(3, int(u / 3)))):
                mid = q + t * x
                rib = shapely.LineString([mid - y * v, mid + y * v]).intersection(cover)
                if rib.geom_type != "LineString" or rib.length < 6:
                    continue
                a, b = np.array(rib.coords)[[0, -1]]
                # Use the midpoint of the actual clipped span, not the enclosing rectangle.
                props.tube(p.trim, [[*a, rim + 5], [*((a + b) * 0.5), rim + 6.8], [*b, rim + 5]], 0.26, 5, white)
                p.count("estimated_canopy_ribs")
