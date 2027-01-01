"""Observation-driven retail elevations in local wall coordinates."""

import itertools
import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from . import layers
from .iconic import quad
from .supermarkets import facing_wall

DARK = np.array([0.032, 0.046, 0.058])
ALLOY = np.array([0.36, 0.4, 0.43])
IVORY = np.array([0.84, 0.79, 0.70])


def observation(poly, tags):
    if not tags.get("mapgen:store:source"):
        return None
    angle = layers.parse_length(tags.get("mapgen:store:front"))
    if angle is None:
        return None
    return facing_wall(poly, angle)


def number(tags, key, default):
    value = layers.parse_length(tags.get("mapgen:store:" + key))
    return value if value is not None and math.isfinite(value) else default


def frontage(p, info, tags, poly, ref, eave, hf, free, night, roof_details=True):
    wall = observation(poly, tags)
    if not wall:
        return None
    a, u, n, length = wall
    mid = a + u * length / 2
    if not free(*(mid + n * 0.25)):
        return None
    trim = p.trim
    glass = p.glass if night else trim

    def at(x, d):
        return mid + u * x + n * d

    def xyz(x, d, z):
        return [*at(x, d), ground + z]

    def tone(key, default):
        col = layers.parse_colour(tags.get("mapgen:store:" + key))
        return default if col is None else col

    centre = (min(0.9, max(0.1, number(tags, "door", 0.5))) - 0.5) * length
    source = tags["mapgen:store:source"]
    mapped = [row for row in info["accesses"] if row["mapped"] and row["source"] in ("yes", "main", "shop")]
    same = [
        np.array(row["xy"]) - mid
        for row in mapped
        if abs((np.array(row["xy"]) - mid) @ n) < 0.3 and abs((np.array(row["xy"]) - mid) @ u) < length / 2
    ]
    if same:
        centre = float(same[0] @ u)
    ground = float(hf.sample(*at(centre, 0.45)))
    h = eave - ground
    if h < 3.4:
        return None
    lean = np.clip(number(tags, "lean", 0), 0, 1.6)
    cap = float(np.clip(number(tags, "canopy", 3.5), 2.9, h - 0.42))
    peak = min(5.0, max(0.0, number(tags, "gable", 0)))
    tower = min(19.0, max(0.0, number(tags, "lantern", 0)))
    measured = tags.get("mapgen:store:method") == "multiview"
    lower = number(tags, "panel_left", 0) - length / 2
    upper = number(tags, "panel_right", 0) - length / 2
    measured = measured and -length / 2 <= lower < upper <= length / 2 and upper - lower > 2
    width = length - 0.42 if lean or peak else min(17.0, length - 0.42)
    shift = 0 if lean or peak else np.clip(centre, -(length - width) / 2, (length - width) / 2)
    left, right = shift - width / 2, shift + width / 2
    if measured:
        width = min(length - 0.42, upper - lower + 3)
        shift = np.clip((lower + upper) / 2, -(length - width) / 2, (length - width) / 2)
        left, right = shift - width / 2, shift + width / 2
    depth = 0.58 if measured else min(4.0, 1.6 + lean * 1.65)
    if not all(free(*at(x, depth)) and not poly.contains(Point(at(x, depth))) for x in (left, shift, right)):
        depth = 0.65
        lean = min(lean, 0.38)
    back = tone("wall", IVORY)
    accent = tone("accent", DARK)
    tint = tone("glass", np.array([0.1, 0.16, 0.23]))

    if measured:
        # Shaded source values are lit again in the renderer. Bound exposure
        # compensation and preserve the sampled relative channel strengths.
        gain = min(4.0, 0.18 / max(0.01, float(back.mean())))
        back, accent, tint = (np.minimum(1.0, c * gain) for c in (back, accent, tint))

    def block(x, d, w, b, z, height, c, mesh=trim):
        layers.add_oriented_box(mesh, at(x, d), u, w / 2, b / 2, ground + z, ground + z + height, c, bottom=True)

    def pane(x0, x1, z0, z1, d0, d1, c, mesh=trim):
        quad(mesh, [xyz(x0, d0, z0), xyz(x1, d0, z0), xyz(x1, d1, z1), xyz(x0, d1, z1)], c, True)

    def face(x0, x1, z0, z1, d, c, mesh=trim):
        pane(x0, x1, z0, z1, d, d, c, mesh)

    # Inclined curtain wall, mullions, transoms, contrasting internal bands.
    sill = 0.47 if lean else 0.16
    top = cap - (1.02 if lean else 0.23)
    count = max(3, min(20, round(width / 1.85)))
    xs = np.linspace(left, right, count + 1)
    pane(left, right, -0.36, top, 0.08, 0.08 + lean, DARK)
    for i, (x, y) in enumerate(itertools.pairwise(xs)):
        for low, high, factor in (
            (sill, top * 0.43, 0.66),
            (top * 0.43, top * 0.86, 1.06),
            (top * 0.86, top - 0.06, 0.55),
        ):
            pane(
                x + 0.045,
                y - 0.045,
                low + 0.025,
                high - 0.025,
                0.12 + lean * low / top,
                0.12 + lean * high / top,
                tint * factor * (1 + 0.13 * math.sin(i * 3.8)) + np.array([0.013, 0.025, 0.046]),
                glass,
            )
    if peak or tags.get("mapgen:store:glazing") == "ribbon":
        # Distinct steel grille and recessed transom at the public entrance.
        for z in np.arange(cap - 0.28, cap - 0.03, 0.058):
            face(left, right, z, z + 0.018, 0.21, ALLOY)
        if tags.get("mapgen:store:piers") == "round":
            for direction in (-1, 1):
                x = centre + direction * 3.24
                if left + 0.6 < x < right - 0.6:
                    layers.add_cylinder(p.solid, at(x, 0.68), 0.14, ground - 0.48, ground + cap, IVORY, 12)
        for i, (x, y) in enumerate(itertools.pairwise(xs)):
            face(x + 0.09, y - 0.09, top * 0.77, top * 0.79, 0.17, IVORY, glass)
            face(x + 0.06, y - 0.06, 0.95, 1.02, 0.17, ALLOY)
            if abs((x + y) / 2 - centre) > 2 and i % 3 == 0:
                face(x + 0.2, y - 0.2, 1.2, 2.06, 0.18, accent)
                for j in range(4):
                    face(x + 0.31, y - 0.33, 1.36 + 0.13 * j, 1.39 + 0.13 * j, 0.19, IVORY)
    for x in xs:
        pane(x - 0.03, x + 0.03, 0, top, 0.15, 0.15 + lean, ALLOY if lean else DARK)
    # The shop name is still drawn from the shared sign atlas.
    sign_z = cap - 1.17 if lean else cap + 0.66
    sign_d = lean + 0.19 if lean else depth - 0.22
    sign_x = shift
    sign_w = min(width * 0.58, 5.2 if lean else 5)
    if measured:
        crest = np.clip(number(tags, "panel_top", h), cap + 0.5, h + 1.25)
        block((lower + upper) / 2, 0.23, upper - lower, 0.38, cap, crest - cap, accent, p.solid)
        sign_w = min(number(tags, "sign_width", 5), upper - lower)
        sign_x = np.clip(number(tags, "sign_x", length / 2) - length / 2, lower + sign_w / 2, upper - sign_w / 2)
        sign_z = (crest + cap - sign_w * 0.1875) / 2
        sign_d = 0.43
        for begin, end in ((-length / 2, lower), (upper, length / 2)):
            if end - begin > 0.4:
                face(begin, end, -0.3, h, 0.025, back)
                for z in np.arange(0.25, h, 0.32):
                    face(begin, end, z, z + 0.018, 0.035, back * 0.55)
        info["panel_span_m"] = round(upper - lower, 3)
        info["sign_span_m"] = round(float(sign_w), 3)
    elif not lean and not peak:
        block(shift, sign_d - 0.09, sign_w + 0.08, 0.14, sign_z - 0.05, 1.61, accent)
    if lean:
        # Side returns and sill keep the curtain wall closed at oblique angles.
        for x in (left, right):
            quad(
                p.solid, [xyz(x, 0, -0.18), xyz(x, 0.10, -0.18), xyz(x, lean + 0.13, top), xyz(x, 0, top)], ALLOY, True
            )
        block(shift, 0.13, width, 0.24, -0.32, 0.77, ALLOY)
        for x in np.linspace(left + 0.25, right - 0.25, 7):
            block(x, depth * 0.57, 0.09, depth * 0.8, cap - 0.21, 0.16, ALLOY)
        face(left, right, top, cap, lean + 0.10, DARK)
        for z in np.arange(top + 0.05, cap, 0.17):
            face(left, right, z, z + 0.036, lean + 0.13, ALLOY)
    if peak:
        # Closed wall beside the smaller glazed entrance, if annotated.
        if tags.get("mapgen:store:glazing") == "partial":
            edge = min(right, centre + width * 0.27)
            if edge < right:
                face(edge, right, -0.45, cap, 0.28, back)
                for z in np.arange(0.7, cap, 0.92):
                    face(edge, right, z, z + 0.028, 0.3, back * 0.5)
                face(edge, right, -0.4, 0.45, 0.30, DARK)
        # A projecting gabled entrance wing. Clip the ridge to the mapped shell.
        apex = h + peak
        outline = [
            xyz(left, 0.19, cap),
            xyz(right, 0.19, cap),
            xyz(right, 0.19, h),
            xyz(shift, 0.19, apex),
            xyz(left, 0.19, h),
        ]
        p.solid.add(outline, [*n, 0], [0, 1, 2, 0, 2, 3, 0, 3, 4], None, back)
        roof = tone("roof", DARK)
        for side in (-1, 1):
            x = shift + side * width / 2
            run = min(10, width * 0.55)
            while run > 0.5 and not poly.covers(
                Polygon([at(x, 0), at(shift, 0), at(shift, -run), at(x, -run)]).buffer(-0.1)
            ):
                run -= 0.5
            quad(
                p.solid, [xyz(shift, 0.42, apex), xyz(x, 0.42, h), xyz(x, -run, h), xyz(shift, -run, apex)], roof, True
            )
            for i in range(1, 9):
                f = i / 9
                xx = shift + (x - shift) * f
                zz = apex - peak * f + 0.015
                quad(
                    trim,
                    [xyz(xx, 0.42, zz), xyz(xx + 0.05, 0.42, zz), xyz(xx + 0.05, -run, zz), xyz(xx, -run, zz)],
                    DARK,
                    True,
                )
        sign_z = h + 0.48
        sign_d = 0.26
        backing = min(2.86, width * 0.5, peak * 0.6)
        block(0, 0.22, backing, 0.09, sign_z - 0.04, backing, accent)
        # A transverse ridge behind the entrance, only when observed. Both
        # pitches are cut by the actual outline, including any inner rings.
        ridge = tags.get("mapgen:store:ridge") == "transverse" and not tags.get("roof:shape")
        offsets = (np.array(poly.exterior.coords) - mid) @ n
        start, end = min(-1.0, offsets.max()), offsets.min()
        half = (start - end) * 0.5
        ridge_z = min(peak * 0.95, half * 0.35)
        centre_d = (start + end) * 0.5

        def rise(d):
            return np.clip(1 - abs(d - centre_d) / max(0.1, half), 0, 1) * ridge_z if ridge else 0.0

        if ridge and half > 1:
            span = poly.length
            for limit in (end, start):
                mask = Polygon([at(-span, limit), at(span, limit), at(span, centre_d), at(-span, centre_d)])
                for part in layers.polygons_of(poly.intersection(mask)):
                    verts, idx = layers.triangulate(part)
                    elevations = eave + rise((verts - mid) @ n)
                    normal = np.array([*(((1 if limit == start else -1) * ridge_z / half) * n), 1])
                    p.solid.add(np.column_stack((verts, elevations)), normal / np.linalg.norm(normal), idx, None, roof)
                    for v1, v2 in itertools.pairwise(np.asarray(part.exterior.coords)):
                        if poly.exterior.distance(Point((v1 + v2) * 0.5)) > 0.005:
                            continue
                        z1, z2 = rise((v1 - mid) @ n), rise((v2 - mid) @ n)
                        if max(z1, z2) < 0.02:
                            continue
                        corners = [[*v1, eave], [*v2, eave], [*v2, eave + z2], [*v1, eave + z1]]
                        # The eave end of a gable is triangular. Emit no collapsed quads.
                        edge = v2 - v1
                        normal = np.array([edge[1], -edge[0], 0.0])
                        if np.linalg.norm(normal) < 1.0e-6:
                            continue
                        normal /= np.linalg.norm(normal)
                        faces = ([0, 1, 2] if z2 > 1.0e-5 else []) + ([0, 2, 3] if z1 > 1.0e-5 else [])
                        p.solid.add(corners, normal, faces, None, back)
                        p.solid.add(corners, -normal, faces[::-1], None, back)
            info["roof"] = "observed_transverse_ridge_estimated_pitch"
        if roof_details and tags.get("mapgen:store:solar") == "yes":
            for row in range(5):
                for col in range(-9, 10):
                    x = col * 1.85
                    d = -9.8 - row * 1.24
                    points = [
                        at(x + dx, d + dy) for dx, dy in ((-0.88, 0.56), (0.88, 0.56), (0.88, -0.56), (-0.88, -0.56))
                    ]
                    if poly.contains(Polygon(points)):
                        quad(
                            trim,
                            [
                                [*pt, eave + (rise((pt - mid) @ n) + 0.13 if ridge else (0.14 if j < 2 else 0.4))]
                                for j, pt in enumerate(points)
                            ],
                            np.array([0.036, 0.071, 0.113]),
                            True,
                        )
                        p.count("retail_panels")
    bank = tags.get("mapgen:store:plant")
    if roof_details and bank in ("front", "rear") and not peak and tags.get("roof:shape", "flat") == "flat":
        # Approximate roof equipment runs using the observed side and usable
        # frontage-parallel sections. No equipment extends over a courtyard.
        offsets = (np.asarray(poly.exterior.coords) - mid) @ n
        inner = poly.buffer(-1.55)
        depth_range = np.arange(offsets.min() + 3, min(-2, offsets.max()), 1.5)
        if bank == "front":
            depth_range = depth_range[::-1]
        limit = round(np.clip(number(tags, "units", 3), 1, 12))
        best = []
        for d in depth_range:
            line = LineString([at(-poly.length, d), at(poly.length, d)])
            cut = inner.intersection(line)
            for segment in getattr(cut, "geoms", [cut]):
                if segment.geom_type != "LineString" or segment.length < 3:
                    continue
                count = min(limit, int(segment.length / 3.0))
                if count > len(best):
                    best = [
                        np.asarray(segment.interpolate(segment.length / 2 + 3 * (i - (count - 1) / 2)).coords[0])
                        for i in range(count)
                    ]
            if len(best) == limit:
                break
        for pos in best:
            layers.add_oriented_box(trim, pos, u, 1.12, 0.91, eave, eave + 1.04, IVORY)
            for dx in (-0.54, 0.54):
                fan = [
                    [*(pos + u * dx + 0.41 * np.array([math.cos(t), math.sin(t)])), eave + 1.06]
                    for t in np.arange(6) * math.pi / 3
                ]
                trim.add(fan, [0, 0, 1], [0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5], colors=DARK)
            for dz in (0.42, 0.62, 0.82):
                quad(
                    trim,
                    [
                        [*(pos + u * x - n * 0.93), eave + dz + z]
                        for x, z in [(0.98, 0), (-0.98, 0), (-0.98, 0.075), (0.98, 0.075)]
                    ],
                    ALLOY,
                )
        info["estimated_roof_units"] = len(best)
        layers.add_parapet(trim, poly, eave, 0.33, back, 0.16)
    if tower > h:
        # Tapered glazed lantern and exposed steel rafters.
        x = left + width * 0.14
        w = min(width * 0.14, 4.8)
        for side in (-1, 1):
            lo = x + side * w * 0.5
            hi = x + side * w * 0.27
            quad(
                p.solid,
                [xyz(lo, 0.25, h - 0.2), xyz(hi, 0.25, tower), xyz(hi, -2, tower), xyz(lo, -3, h - 0.2)],
                ALLOY,
                True,
            )
            quad(
                trim,
                [
                    xyz(lo - 0.085, 0.32, h - 0.2),
                    xyz(lo + 0.085, 0.32, h - 0.2),
                    xyz(hi + 0.085, 0.32, tower + 0.8),
                    xyz(hi - 0.085, 0.32, tower + 0.8),
                ],
                DARK,
                True,
            )
        for i in range(5):
            z0 = h + (tower - h) * i / 5
            z1 = z0 + (tower - h) / 5 - 0.09
            w0 = w * (0.5 - 0.046 * i)
            w1 = w0 - 0.046 * w
            quad(
                glass,
                [xyz(x - w0, 0.28, z0), xyz(x + w0, 0.28, z0), xyz(x + w1, 0.28, z1), xyz(x - w1, 0.28, z1)],
                np.array([0.49, 0.64, 0.67]),
                True,
            )
        block(x, -0.85, w * 0.55, 2.4, tower, 0.12, ALLOY, p.solid)
        for xx in np.linspace(left, left + width * 0.27, 9):
            block(xx, depth * 0.58, 0.09, depth * 1.13, cap + 0.18, 0.13, DARK)
    # Projecting soffit, downlights and the pair of sliding doors.
    block(shift, depth / 2, width, depth, cap, 0.19, accent if measured else ALLOY if lean else IVORY, p.solid)
    block(shift, depth, width, 0.1, cap - 0.07, 0.18, DARK if lean else back)
    for x in np.linspace(left + 0.6, right - 0.6, max(2, int(width / 3))):
        block(x, depth * 0.66, 0.53, 0.18, cap - 0.055, 0.052, IVORY, glass)
    if tags.get("mapgen:store:piers") == "round":
        for x in (left + 0.36, right - 0.36):
            layers.add_cylinder(p.solid, at(x, depth - 0.23), 0.185, ground - 0.65, ground + cap, IVORY, 12)
    if not mapped or same:
        door_w = min(3.35, width * 0.42)
        centre = np.clip(centre, left + door_w / 2, right - door_w / 2)
        block(centre, 0.22, door_w + 0.36, 0.26, -0.24, 2.97, DARK)
        for side in (-1, 1):
            x = centre + side * door_w / 4
            face(x - door_w * 0.235, x + door_w * 0.235, -0.05, 2.27, 0.38, tint * 0.54, glass)
            face(x - door_w * 0.235, x + door_w * 0.235, 0.98, 1.07, 0.4, IVORY)
            block(x, 0.42, door_w * 0.38, 0.06, 2.38, 0.28, accent)
            for index in range(3):
                px = centre + side * (door_w * 0.5 + 0.49)
                face(
                    px - 0.31, px + 0.31, 0.4 + index * 0.63, 0.99 + index * 0.63, 0.25, (accent, IVORY, accent)[index]
                )
        if not mapped:
            info["accesses"] = [r for r in info["accesses"] if r["source"] in ("loading", "service")]
            info["accesses"].insert(
                0,
                {
                    "xy": at(centre, 0).round(3).tolist(),
                    "source": "photo_estimate",
                    "mapped": False,
                    "facing": round(float(np.degrees(np.arctan2(*n)) % 360), 1),
                },
            )
            p.count("entrances")
    info.update(reference=source, estimated_canopy_m=round(cap, 2), front_length_m=round(float(length), 2))
    return at(sign_x, sign_d), u, n, sign_w, ground + sign_z
