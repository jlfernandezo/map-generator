"""Associate public entrance nodes, exterior observations and partial hospital envelopes."""

import base64
import io
import json
import math

import numpy as np
import shapely
from PIL import Image
from shapely import STRtree
from shapely.geometry import Point, Polygon

from . import architecture, civic, iconic, layers, osm
from .fetch import FetchError
from .gltf import MeshBuilder

MAIN_QUERY = """[out:json][timeout:15][bbox:{s},{w},{n},{e}];
node["entrance"="main"];
out;"""


def restore_envelopes(features, kept):
    """An inset taller core alone does not describe the host building's side wings."""
    parts = [f for f in kept if f.kind == "building_part"]
    if not parts:
        return kept
    ids = {id(f) for f in kept}
    tree = STRtree([f.geom for f in parts])
    missing = []
    for host in features:
        if (
            host.kind != "building"
            or id(host) in ids
            or architecture.classify(host.tags).kind != "hospital"
        ):
            continue
        height = layers.parse_length(host.tags.get("height"))
        if not height:
            continue
        hits = tree.query(host.geom, predicate="intersects")
        if len(hits) != 1:
            continue
        part = parts[hits[0]]
        if (
            host.geom.contains_properly(part.geom)
            and part.geom.area < 0.85 * host.geom.area
            and (layers.parse_length(part.tags.get("height")) or 0) > height
        ):
            missing.append(host)
    return kept + missing


def surroundings(fetcher, bbox, projection, records, features):
    """Optional supplementary query. No staff doors, emergency routes or private POIs."""
    hosts = [
        rec
        for rec in records
        if rec["architecture"].kind == "hospital" and not rec["skip"] and not rec.get("min_height")
    ]
    if not hosts:
        return
    query = MAIN_QUERY.format(**dict(zip("swne", (f"{n:.6f}" for n in bbox))))
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, osm._complete) is None:
            return
        data = json.loads(
            fetcher.post_form(
                osm.OVERPASS_URLS,
                {"data": query},
                cache_key=key,
                rounds=1,
                timeout=20.0,
                check=osm._complete,
            )
        )
    except (FetchError, ValueError, AttributeError):
        return
    tree = STRtree([rec["poly"].exterior for rec in hosts])
    for obj in data.get("elements", []):
        tags = obj.get("tags", {})
        if (
            obj.get("type") != "node"
            or "lat" not in obj
            or "lon" not in obj
            or tags.get("access") not in (None, "public", "yes")
            or tags.get("level", "0") != "0"
            or tags.get("indoor")
        ):
            continue
        if tags.get("entrance") != "main":
            continue
        point = Point(*projection.to_local(obj["lat"], obj["lon"]))
        hits = tree.query_nearest(point, max_distance=0.22)
        if len(hits) == 1:
            hosts[hits[0]].setdefault("public_exterior", []).append(("entry", point))
    # An independent roof over an actual entry remains the sole canopy there.
    roofs = [
        r
        for r in records
        if not r["skip"]
        and r["feat"].tags.get("building") == "roof"
        and 2.4 <= r["min_height"] <= 7
        and 8 <= r["poly"].area <= 420
    ]
    if not roofs:
        return
    coverings = STRtree([r["poly"] for r in roofs])
    for host in hosts:
        for _, point in host.get("public_exterior", []):
            hits = coverings.query_nearest(point, max_distance=1.0)
            if len(hits) == 1:
                cover = roofs[hits[0]]
                if not cover.get("hospital_cover"):
                    host.setdefault("covers", []).append(cover)
                    cover["hospital_cover"] = True
                    height = layers.parse_length(cover["feat"].tags.get("height"))
                    if height and 0.15 <= height - cover["min_height"] <= 1.5:
                        cover["height"] = height


def public_details(p, rec, ref, top, blind, ground):
    for garden in rec.get("gardens", []):
        # Low hedges only at observed garden borders in the public forecourt.
        for a, b, u, n, length in civic.faces(garden):
            if length < 2.4:
                continue
            mid = (a + b) / 2 - 0.35 * n
            if garden.contains(Point(mid)):
                z = float(ground(*mid))
                layers.add_oriented_box(
                    p.trim, mid, u, length / 2 - 0.3, 0.24, z - 0.06, z + 0.52, [0.064, 0.135, 0.033]
                )
                p.count("estimated_hedges")
    for cover in rec.get("covers", []):
        slab = cover["poly"]
        underside = cover["min_height"] + ref
        for a, b, u, n, length in civic.faces(slab):
            if length < 0.3:
                continue
            layers.add_oriented_box(
                p.trim,
                (a + b) / 2,
                u,
                length / 2,
                0.085,
                underside - 0.15,
                underside + 0.12,
                iconic.STEEL,
            )
        inset = slab.minimum_rotated_rectangle.buffer(-0.5, join_style="mitre")
        if inset.is_empty:
            continue
        for vertex in list(inset.exterior.coords)[:-1]:
            if slab.contains(Point(vertex)) and rec["poly"].distance(Point(vertex)) > 1:
                layers.add_cylinder(
                    p.trim, vertex, 0.15, float(ground(*vertex)), underside, iconic.STEEL
                )
        p.count("estimated_canopy_supports")
    for kind, geom in rec.get("public_exterior", []):
        mid = np.array(geom.centroid.coords[0])
        z = float(ground(*mid))
        if top - ref > 3 and not rec["feat"].tags.get("mapgen:canopy:public"):
            # A node often splits a straight wall. A corner with two possible normals is ambiguous.
            ring = rec["poly"].exterior
            s = ring.project(geom)
            a, b = [
                np.array(ring.interpolate((s + delta) % ring.length).coords[0]) for delta in (-1.6, 1.6)
            ]
            if np.linalg.norm(b - a) < 3.14 or (blind and blind(a, b)):
                continue
            u = (b - a) / np.linalg.norm(b - a)
            if not ring.is_ccw:
                u = -u
            n = np.array([u[1], -u[0]])
            mid += n * 0.18
            layers.add_oriented_box(p.trim, mid, u, 1.55, 0.13, min(ref, z), ref + 2.96, iconic.STEEL)
            for side in (-1, 1):
                panel(p.glass, mid + n * 0.14 + side * 0.71 * u, u, 1.35, min(ref, z), ref + 2.65, GLASS)
                panel(p.trim, mid + n * 0.15 + side * 0.71 * u, u, 1.35, ref + 1.16, ref + 1.23, WHITE)
            p.count("mapped_main_doors")


GLASS = [0.064, 0.13, 0.175]
WHITE = [0.78, 0.8, 0.79]


def panel(mesh, mid, u, span, bottom, top, color):
    a, b = mid - span * u / 2, mid + span * u / 2
    iconic.quad(mesh, [[*a, bottom], [*b, bottom], [*b, top], [*a, top]], color)


def observation(feature, poly, projection, library):
    """Match the signed wall normal AND the geographic control point. Reject clipped/ambiguous spans."""
    key = feature.tags.get("mapgen:hospital_ref")
    spec = library.get(key)
    if not key or not isinstance(spec, dict) or spec.get("osm_id") != feature.osm_id:
        return None
    try:
        anchor = Point(*projection.to_local(*spec["wall_latlon"]))
        az = math.radians(float(spec["bearing"]))
        normal = np.array([math.sin(az), math.cos(az)])
        candidates = []
        for a, b, u, n, length in civic.faces(poly):
            if n @ normal < 0.99 or abs(length - float(spec["span"])) > 0.1 * length:
                continue
            d = np.array(anchor.coords[0]) - a
            if abs(d @ n) <= 1.5 and 0 <= d @ u <= length:
                candidates.append((a, b, u, n, length))
        if len(candidates) != 1:
            return None
        if len(spec["atlas"]) > 1_500_000:
            return None
        atlas = base64.b64decode(spec["atlas"], validate=True)
        with Image.open(io.BytesIO(atlas), formats=["JPEG"]) as im:
            if im.size != (1024, 1024) or im.mode != "RGB":
                return None
            im.verify()
        if not all(isinstance(i, int) and 0 <= i < 8 for i in spec["patches"].values()):
            return None
        if (
            not isinstance(spec.get("sources"), list)
            or not spec["sources"]
            or not all(isinstance(credit, str) and credit.strip() for credit in spec["sources"])
        ):
            return None
        ratios = spec.get("ratios", {})
        if not isinstance(ratios, dict) or any(
            not isinstance(v, (float, int)) or not 0.001 <= v <= 3 for v in ratios.values()
        ):
            return None
        for name, dim in (
            ("stairs", "tower"),
            ("membrane", "sail"),
            ("loggia", "recess"),
            ("crown", "nameplate"),
            ("glazing", "cylinder"),
        ):
            if name in spec["patches"] and dim not in ratios:
                return None
        for name, left, low, right, high in spec.get("panels", []):
            if name not in spec["patches"] or not (0 <= left < right <= 1 and 0 <= low < high <= 1):
                return None
        if len(spec.get("panels", [])) > 64:
            return None
        if not isinstance(spec.get("openings", 0), int) or not 0 <= spec.get("openings", 0) <= 64:
            return None
        return spec, candidates[0], atlas
    except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError):
        return None


def patch(mesh, index, mid, u, width, low, high, uv_range=(0.0, 1.0)):
    a, b = mid - u * width / 2, mid + u * width / 2
    x, y = (index % 2) / 2, (index // 2) / 4
    u0, u1 = (x + 0.003 + fraction * 0.494 for fraction in uv_range)
    mesh.add(
        [[*a, low], [*b, low], [*b, high], [*a, high]],
        [u[1], -u[0], 0],
        [0, 1, 2, 0, 2, 3],
        [(u0, y + 0.247), (u1, y + 0.247), (u1, y + 0.003), (u0, y + 0.003)],
    )


def reconstruct(p, match, poly, ref, top, blind):
    """Combine surveyed fragments on the matched plane. Distances in the facade frame are estimates."""
    spec, (a, b, u, n, length), atlas = match
    if blind and blind(a, b):
        return None
    parts = spec["patches"]
    ratios = spec.get("ratios", {})
    texture = MeshBuilder()
    centre = (a + b) / 2
    height = top - ref
    if height < 5:
        return None

    def bar(x, y, width, depth, z, h, color=WHITE):
        layers.add_oriented_box(
            p.trim,
            centre + u * x + n * y,
            u,
            width / 2,
            depth / 2,
            ref + z,
            ref + z + h,
            color,
            bottom=True,
        )

    def image(name, x, y, width, lo, hi):
        patch(texture, parts[name], centre + u * x + n * y, u, width, ref + lo, ref + hi)

    def post(x, y, r, z0, z1, color=iconic.STEEL):
        layers.add_cylinder(p.trim, centre + u * x + n * y, r, ref + z0, ref + z1, color, 16)

    for name, left, low, right, high in spec.get("panels", []):
        image(
            name,
            (left + right - 1) * length / 2,
            0.075,
            (right - left) * length,
            low * height,
            high * height,
        )
        p.count("rectified_wall_panels")
    if "bay" in parts and ratios.get("floor"):
        floors = max(1, min(15, round(height / (length * ratios["floor"]))))
        storey = height / floors
        columns = max(1, min(10, spec.get("openings", 3)))
        for start, end, axis, normal, span in civic.faces(poly):
            if (
                span < 7
                or abs(normal @ n) < 0.96
                or np.linalg.norm(start - a) < 0.1
                or (blind and blind(start, end))
                or texture.triangle_count > 1100
            ):
                continue
            repeats = max(1, min(15, round(span / (columns * 3.25))))
            for i in range(repeats):
                mid = start + axis * (i + 0.5) * span / repeats + normal * 0.04
                for j in range(floors // 2):
                    patch(
                        texture,
                        parts["bay"],
                        mid,
                        axis,
                        span / repeats,
                        top - (j + 1) * storey * 2,
                        top - j * storey * 2,
                    )
            layers.add_oriented_box(
                p.trim,
                (start + end) / 2 + normal * 0.13,
                axis,
                span / 2,
                0.18,
                top - 0.3,
                top,
                iconic.STEEL,
            )
        p.count("estimated_wing_repetitions")
    if {"hall", "stairs"} <= parts.keys():
        image("hall", 0, 0.05, length, height * 0.24, height)
        panel(p.glass, centre + n * 0.06, u, length * 0.98, ref, ref + height * 0.24, GLASS)
        for x in np.linspace(-length * 0.48, length * 0.48, 15):
            bar(x, 0.095, 0.085, 0.08, 0, height * 0.24, iconic.STEEL)
        # The two vertical circulation bays flank the surveyed central span.
        for sign in [-1, 1]:
            bay = length * ratios["tower"]
            x = sign * (length + bay) / 2
            bar(x, 0.45, bay, 1.45, 0, height + 1, [0.155, 0.205, 0.27])
            bar(x, 0.45, bay + 0.24, 1.62, height + 0.95, 0.16, iconic.STEEL)
            image("stairs", x, 1.21, 2.65, 0.5, height - 0.6)
            for shift in [-1.41, 1.41]:
                bar(x + shift, 1.23, 0.13, 0.12, 0.45, height - 1)
        # The doors sit under the membrane, with a narrow transom and perimeter columns.
        bar(0, 0.36, length * 0.68, 0.4, height * 0.188, 0.22)
        for sign in (-1, 1):
            for x in (length * 0.26, length * 0.47):
                post(x * sign, 0.65, 0.135, -0.12, height * 0.24)
            bar(sign * length * 0.35, 0.68, 2.1, 0.53, 0.13, 0.15, [0.45, 0.32, 0.17])
        for level in [0.23, 0.84, 0.98]:
            bar(0, 0.16, length, 0.35, height * level, 0.23, [0.18, 0.23, 0.29])
        p.count("surveyed_stair_bays", 2)

    if "membrane" in parts and not texture.empty:
        # Sewn tensile strips sag between paired front supports and the facade.
        w, depth, z = min(length * ratios["sail"], 28.0), 8.0, min(5.0, height * 0.3)
        for x in [-w * 0.42, w * 0.42]:
            post(x, depth, 0.085, 0, z + 0.35, [0.76, 0.49, 0.07])
        for i in range(12):

            def point(k, d):
                return [
                    *(centre + u * (k / 12 - 0.5) * w + n * d),
                    ref + z + 0.35 * (k % 2) - 0.5 * math.sin(d / depth * math.pi),
                ]

            for j in range(4):
                d, e = j * depth / 4, (j + 1) * depth / 4
                iconic.quad(
                    p.trim,
                    [point(i, d), point(i + 1, d), point(i + 1, e), point(i, e)],
                    [0.74, 0.72, 0.65] if i % 2 else WHITE,
                    both=True,
                )
        p.count("surveyed_membranes")

    if {"pier", "crown", "loggia"} <= parts.keys():
        # Project the complete long front onto its fitted axis, including small OSM steps.
        ring = np.asarray(poly.exterior.coords) - centre
        xs = ring @ u
        width = float(np.ptp(xs))
        if width > 150 or width > length * 3:
            return None
        centre = centre + u * (xs.max() + xs.min()) / 2
        floors = max(2, min(36, round(height / 3.6)))
        pitch = height / floors
        repeats = max(2, min(10, round(width * 0.68 / (max(1, spec.get("openings", 4)) * 1.85))))
        module = width * 0.68 / repeats
        for j in range(2, floors):
            for sign in (-1, 1):
                x = width * 0.375 * sign
                image("loggia", x, 1.47, width * ratios["recess"], j * pitch, (j + 1) * pitch)
                bar(x, 1.81, width * ratios["recess"] + 0.24, 0.83, j * pitch, 0.16)
                bar(x, 2.19, width * ratios["recess"], 0.08, j * pitch + 0.98, 0.08, iconic.STEEL)
            for k in range(repeats):
                image("pier", module * (k - (repeats - 1) / 2), 1.46, module, j * pitch, (j + 1) * pitch)
            for sign in (-1, 1):
                image("pier", width * 0.45 * sign, 1.48, width * 0.1, j * pitch, (j + 1) * pitch)
        for x in [-0.403, -0.346, -0.115, 0.115, 0.346, 0.403]:
            bar(x * width, 1.66, 0.71, 0.85, pitch * 2, height - 2 * pitch)
        bar(0, 1.5, width * 0.99, 0.6, height - 0.22, 0.34)
        image("crown", 0, 1.52, width * ratios["nameplate"], height - 0.2, height + 6.7)
        bar(0, 0.7, width * ratios["nameplate"], 1.5, height, 6.6, [0.61, 0.58, 0.51])
        for sign in (-1, 1):
            for j in range(2):
                for k in range(5):
                    image(
                        "pier",
                        sign * width * (0.15 + 0.077 * k),
                        1.45,
                        width * 0.077,
                        j * pitch,
                        (j + 1) * pitch,
                    )
        for side in (-1, 1):
            bar(side * width * 0.497, 0.59, 0.41, 2.0, 0, height)
        p.count("surveyed_loggias", 2 * (floors - 2))

    if {"corner", "glazing", "clay"} <= parts.keys():
        # The glass screen and cylinder lie on the chamfer, with a curved canopy over its left end.
        r = min(4.0, 0.5 * ratios["cylinder"] * length)
        x = length * 0.029
        terracotta = [0.36, 0.11, 0.064]
        post(x, 0.55, r, 0, height + 0.28, terracotta)
        if "drum" in parts:
            slot = parts["drum"]
            for k in range(12):
                l, h = (k / 12 - 0.5) * math.pi, ((k + 1) / 12 - 0.5) * math.pi
                m = (l + h) / 2
                axis = math.cos(m) * u - math.sin(m) * n
                mid = centre + u * x + n * 0.55 + (r + 0.04) * (math.sin(m) * u + math.cos(m) * n)
                patch(
                    texture,
                    slot,
                    mid,
                    axis,
                    2 * (r + 0.04) * math.tan((h - l) / 2),
                    ref,
                    top + 0.28,
                    (k / 12, (k + 1) / 12),
                )
        image("glazing", 0.29 * length, 0.21, 0.414 * length, height * 0.13, height - 0.2)
        for k in range(5):
            bar(
                length * (0.095 + 0.10 * k),
                0.34,
                0.085,
                0.32,
                height * 0.13,
                0.87 * height,
                iconic.STEEL,
            )
        for z in np.linspace(0.13 * height, height, 11):
            bar(length * 0.29, 0.31, length * 0.42, 0.19, z, 0.085, iconic.STEEL)
        bar(0.29 * length, 0.46, 0.43 * length, 1.0, height * 0.124, 0.21)
        panel(
            p.glass,
            centre + 0.29 * length * u + n * 0.07,
            u,
            0.41 * length,
            ref,
            ref + height * 0.12,
            GLASS,
        )
        for k in range(5):
            bar(length * (0.095 + 0.10 * k), 0.25, 0.19, 0.3, -0.15, 0.13 * height, iconic.STEEL)
        image("clay", -0.398 * length, 0.11, 0.204 * length, 0.13 * height, 0.43 * height)
        image("glazing", -0.19 * length, 0.11, 0.212 * length, 0.13 * height, 0.43 * height)
        panel(
            p.glass,
            centre - 0.29 * length * u + n * 0.07,
            u,
            0.42 * length,
            ref,
            ref + 0.13 * height,
            GLASS,
        )
        for k in range(5):
            bar(-length * (0.095 + 0.1 * k), 0.25, 0.19, 0.3, -0.1, 0.13 * height, iconic.STEEL)
        # Top of a quarter barrel over the glazed hall. Keep its feet on the mapped edge.
        lo, hi = -0.5 * length, x - r * 0.75
        panel(
            p.glass, centre + u * (lo + hi) / 2 + n * 0.14, u, hi - lo, ref + height * 0.43, top, GLASS
        )
        for i in range(12):

            def curve(k, t):
                return [
                    *(centre + u * k + n * (0.25 + 2.1 * math.sin(t * math.pi))),
                    ref + height * (0.43 + 0.57 * t) + 0.35 * t,
                ]

            t, v = i / 12, (i + 1) / 12
            iconic.quad(
                p.glass,
                [curve(lo, t), curve(hi, t), curve(hi, v), curve(lo, v)],
                [0.095 + 0.17 * t, 0.20 + 0.18 * t, 0.235 + 0.2 * t],
                both=True,
            )
            bar(
                (lo + hi) / 2,
                0.35 + 2.1 * math.sin(t * math.pi),
                hi - lo,
                0.28,
                height * (0.43 + 0.57 * t) + 0.35 * t,
                0.115,
                iconic.STEEL,
            )
            for k in np.linspace(lo, hi, 8):
                iconic.quad(
                    p.trim,
                    [curve(k - 0.09, t), curve(k + 0.09, t), curve(k + 0.09, v), curve(k - 0.09, v)],
                    WHITE,
                    both=True,
                )
        if spec.get("barrel"):
            # Extend a shallow glazed vault along the connected long wall, trimmed to the building.
            for start, end, axis, out, span in civic.faces(poly):
                if np.linalg.norm(end - a) > 0.1 or span < 15 or (blind and blind(start, end)):
                    continue
                breadth = min(length * 0.45, height * 0.8)

                def vault(t, dist, lift=0):
                    xy = start + axis * dist - out * (0.25 + breadth * t)
                    return [*xy, top + 0.12 + lift + math.sin(math.pi * t) * breadth * 0.18]

                if not poly.covers(
                    Polygon([vault(t, d)[:2] for t, d in ((0, 1), (0, span - 1), (1, span - 1), (1, 1))])
                ):
                    continue
                for i in range(10):
                    t, v = i / 10, (i + 1) / 10
                    iconic.quad(
                        p.glass,
                        [vault(t, 1), vault(t, span - 1), vault(v, span - 1), vault(v, 1)],
                        [0.11 + 0.07 * t, 0.22 + 0.12 * t, 0.25 + 0.17 * t],
                        both=True,
                    )
                    iconic.quad(
                        p.trim,
                        [
                            vault(t, 1, 0.055),
                            vault(t, span - 1, 0.055),
                            vault(t + 0.008, span - 1, 0.055),
                            vault(t + 0.008, 1, 0.055),
                        ],
                        iconic.STEEL,
                    )
                for dist in np.linspace(1, span - 1, min(20, round(span / 4) + 1)):
                    for i in range(10):
                        t, v = i / 10, (i + 1) / 10
                        iconic.quad(
                            p.trim,
                            [
                                vault(t, dist - 0.09, 0.07),
                                vault(t, dist + 0.09, 0.07),
                                vault(v, dist + 0.09, 0.07),
                                vault(v, dist - 0.09, 0.07),
                            ],
                            WHITE,
                        )
                p.count("estimated_glass_vault")
        # The inscription wraps onto the adjoining wall at the observed corner.
        for start, end, axis, out, span in civic.faces(poly):
            if np.linalg.norm(start - b) < 0.1 and span > 8 and not (blind and blind(start, end)):
                patch(
                    texture, parts["corner"], start + axis * 3.4 + out * 0.14, axis, 6.8, top - 10, top
                )
                for i in range(7):
                    layers.add_oriented_box(
                        p.trim,
                        (start + end) / 2 + out * 0.15,
                        axis,
                        span / 2,
                        0.14,
                        ref + i * height / 7,
                        ref + i * height / 7 + 0.16,
                        terracotta,
                    )
        p.count("surveyed_curved_screen")
    if texture.empty:
        return None
    return texture, atlas


def roof_allowance(tags):
    """OSM building:levels excludes roof levels. Explicit overall metres always win."""
    if tags.get("height") or tags.get("building:height") or not tags.get("building:levels"):
        return 0.0
    if tags.get("roof:shape") != "hipped":
        return 0.0
    extra = layers.parse_length(tags.get("roof:height"))
    if extra is None:
        extra = (layers.parse_length(tags.get("roof:levels")) or 0) * layers.LEVEL_HEIGHT
    return extra if 0 < extra <= 20 else 0.0


def wing_profile(poly, rise):
    """For long strips A/P approaches the half width, independent of the campus span."""
    half_width = max(0.5, poly.area / poly.length)
    boundary = poly.boundary

    def profile(xy):
        distance = shapely.distance(shapely.points(np.asarray(xy)), boundary)
        return rise * np.clip(distance / half_width, 0.0, 1.0)

    return profile


def prepare(fetcher, bbox, projection, records, features, library):
    for rec in records:
        if rec["architecture"].kind == "hospital" and not rec.get("min_height"):
            tags = rec["feat"].tags
            # Some elevated connectors use the short OSM key instead of building:min_level.
            above = layers.parse_length(tags.get("min_level"))
            levels = layers.parse_length(tags.get("building:levels"))
            if levels and above and 0 < above < levels:
                rec["min_height"] = rec["height"] * above / levels
            rec["height"] += roof_allowance(tags)
    surroundings(fetcher, bbox, projection, records, features)
    for rec in records:
        if rec["architecture"].kind != "hospital" or rec["skip"]:
            continue
        f = rec["feat"]
        match = observation(f, rec["poly"], projection, library)
        if match:
            if match[0].get("hedges") and rec.get("public_exterior"):
                entry = rec["public_exterior"][0][1]
                rec["gardens"] = [
                    g.geom
                    for g in features
                    if g.tags.get("landuse") == "grass"
                    and g.geom.geom_type == "Polygon"
                    and g.geom.area < 950
                    and g.geom.distance(entry) < 35
                ][:12]
            rec["hospital_survey"] = match
            ratios = match[0]["ratios"]
            # A front-on photograph with a known mapped span gives an estimated facade height.
            if not f.tags.get("height") and "floor" in ratios and "height" in ratios:
                estimate = match[1][4] * ratios["height"]
                if 3 <= estimate <= 100 and 0.5 < estimate / max(1, rec["height"]) < 2.5:
                    rec["height"] = estimate
                    rec["height_from_image"] = True
