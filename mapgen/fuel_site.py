"""Station context in local metres. All inferred positions are visual estimates.
Never add a routing edge, identify a business by proximity, or move a survey point.
"""

import io
import itertools
from dataclasses import dataclass, field

import numpy as np
import shapely
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, unary_union

from . import (
    forecourts,
    iconic,
    layers,
    props,
    roadmarks,
    streetlife,
    streets,
    vehicles,
)
from .gltf import bake_instances


def vec(point):
    return np.array(point.coords[0])


def unit(v):
    return v / max(np.linalg.norm(v), 1.0e-8)


def left(v):
    return np.array([-v[1], v[0]])


def faces(poly):
    ring = np.asarray(orient(poly, 1).exterior.coords)
    for a, b in itertools.pairwise(ring):
        size = np.linalg.norm(b - a)
        if size > 0.1:
            yield (a + b) / 2, (b - a) / size, size


@dataclass
class Site:
    roof: Polygon
    apron: object
    blocked: object
    lanes: object
    road: object
    green: object
    out: np.ndarray
    rural: bool
    shop: tuple | None = None
    pumps: list = field(default_factory=list)
    columns: list = field(default_factory=list)
    signs: list = field(default_factory=list)
    estimated: dict = field(default_factory=dict)
    access: list = field(default_factory=list)
    mode: str = "evidence"
    shop_colour: str | None = None


def _equipment(plan, canopy):
    """Pair existing dispensers into lanes. Derive missing equipment from supports
    or a usable span, never extrapolate a mapped partial set of pump nodes."""
    roof = plan.roof
    centre, long, short, half, depth = layers._rectangle_axes(roof)
    for point, tags in canopy.fixtures:
        if tags.get("advertising"):
            plan.signs.append((vec(point), tags))
        elif tags["man_made"] in ("column", "pillar"):
            plan.columns.append((vec(point), tags))
        else:
            plan.pumps.append((vec(point), tags))
    if plan.mode != "illustrative":
        if not plan.pumps:
            plan.estimated["fuel_pumps_abstained"] = 1
        return
    if plan.pumps:
        # Regular banks share their support midway between two aligned pumps.
        if not plan.columns:
            used = set()
            for i, (xy, _) in enumerate(plan.pumps):
                if i in used:
                    continue
                pairs = [
                    (np.linalg.norm(p - xy), j)
                    for j, (p, _) in enumerate(plan.pumps)
                    if j not in used and 3.8 < np.linalg.norm(p - xy) < 10
                ]
                if pairs:
                    _, j = min(pairs)
                    pt = (xy + plan.pumps[j][0]) / 2
                    if roof.contains(Point(pt)) and (plan.lanes.is_empty or plan.lanes.distance(Point(pt)) > 1.4):
                        plan.columns.append((pt, {}))
                        used.update((i, j))
        return
    if not plan.columns and plan.lanes.is_empty and plan.road.is_empty:
        return
    if half < 4 or depth < 2.5 or roof.area < 60 or roof.area > 2200:
        return
    inside = roof.buffer(-0.85)
    if not plan.columns:
        # Interurban heavy-vehicle aisles need wider spacing.
        count = max(1, min(6, round(half * 2 / (11 if plan.rural else 8))))
        for i in range(count):
            target = centre + long * half * ((i + 0.5) * 2 / count - 1)
            for d in (0, 1.6, -1.6, 3.2, -3.2):
                xy = target + short * d
                if inside.contains(Point(xy)) and (plan.lanes.is_empty or plan.lanes.distance(Point(xy)) > 1.55):
                    plan.columns.append((xy, {}))
                    break
    # An observed post is an anchor, not itself a dispenser.
    for xy, _ in plan.columns:
        for delta in (long, -long, short, -short):
            candidate = xy + delta * 1.65
            pt = Point(candidate)
            if (
                inside.contains(pt)
                and (plan.lanes.is_empty or plan.lanes.distance(pt) > 1.45)
                and all(np.linalg.norm(candidate - q) > 1.4 for q, _ in plan.columns + plan.pumps)
            ):
                plan.pumps.append((candidate, {}))
                break
    plan.estimated["fuel_pumps_estimated"] = len(plan.pumps)


def prepare(records, features, data, proj, area, rules, mode="evidence"):
    """One spatial index per export. Only nearby geometries enter overlays."""
    stations = [r for r in records if r.get("fuel") and not r.get("skip")]
    if not stations:
        return
    shops = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") == "node" and tags.get("shop") == "convenience" and "lat" in el:
            shops.append((Point(*proj.to_local(el["lat"], el["lon"])), tags))
    tree = shapely.STRtree([f.geom for f in features])
    shop_tree = shapely.STRtree([g for g, _ in shops])
    buildings = {r["feat"].osm_id: r for r in records if not r.get("skip")}
    used_shops = set()
    used_points = set()
    paved = {}
    for rec in stations:
        roof, canopy = rec["poly"], rec["fuel"]
        region = canopy.parcel if canopy.parcel is not None else roof
        nearby = [features[i] for i in sorted(tree.query(region, predicate="dwithin", distance=35))]
        roads, lanes, excluded, landscaping, stores = [], [], [], [], []
        drives = []
        neighbours = 0
        linked = []
        refs = {k: v for k, v in rec["feat"].tags.items() if k.startswith("ref:") and len(v) >= 8 and ";" not in v}
        for f in nearby:
            g, tags = f.geom, f.tags
            if f.kind == "road":
                way = streets.classify_way(f, rules)
                if not way or way.kind != "road" or tags.get("tunnel") == "yes":
                    continue
                if way.highway == "service":
                    if g.distance(roof) < 6 and tags.get("access") != "private":
                        cropped = g.intersection(roof.buffer(15))
                        lanes.append(cropped)
                        drives.append((cropped, way.width, tags.get("oneway"), tags.get("surface")))
                elif way.highway not in ("motorway", "motorway_link") and not tags.get("bridge"):
                    roads.append(g.buffer(way.width / 2 + 0.3))
            elif f.kind == "building" and tags.get("building") not in layers.OPEN_ROOFS:
                neighbours += 1
                excluded.append(g)
                if (
                    refs
                    and "convenience" in canopy.tags.get("shop", "").split(";")
                    and f.osm_id in buildings
                    and f.osm_id not in used_shops
                    and g.distance(roof) < 10
                    and tags.get("building") in ("yes", "retail", "commercial")
                    and not any(tags.get(k) for k in ("shop", "amenity", "office", "name", "brand"))
                    and any(tags.get(k) == v for k, v in refs.items())
                ):
                    linked.append(f)
                if (
                    tags.get("shop") == "convenience"
                    and g.distance(roof) < 10
                    and f.osm_id not in used_shops
                    and ((canopy.parcel is not None and canopy.parcel.covers(g.centroid)) or g.distance(roof) < 1)
                ):
                    stores.append(f)
            elif f.kind == "tree":
                excluded.append(g.buffer(1.35, quad_segs=3))
            elif tags.get("landuse") == "grass" or tags.get("natural") == "scrub":
                landscaping.append(g)
            elif f.kind in ("water", "rail"):
                excluded.append(g.buffer(1))
        lane, road = unary_union(lanes), unary_union(roads)
        green, blocked = unary_union(landscaping), unary_union(excluded)
        _centre, along, across, half, _depth = layers._rectangle_axes(roof)
        rural = neighbours <= 2 and (half > 15 or canopy.tags.get("hgv") == "yes")
        out = across
        if not road.is_empty:
            delta = vec(nearest_points(roof.centroid, road)[1]) - vec(roof.centroid)
            if np.linalg.norm(delta) > 0.5:
                out = unit(delta)
        site = canopy.parcel
        if site is None:
            # Follow real drives into the forecourt. Leave public streets, green
            # islands and neighbouring buildings to their existing generators.
            site = roof.buffer(6 if rural else 4, join_style="mitre", mitre_limit=1.4)
            if not lane.is_empty:
                site = site.union(lane.buffer(3.1)).convex_hull.intersection(roof.buffer(14))
            if not road.is_empty:
                lip = road.intersection(roof.buffer(10))
                if not lip.is_empty:
                    site = site.union(lip).convex_hull
        apron = site.simplify(0.09).intersection(area).difference(unary_union([road, green, blocked]))
        # Multiple canopies can share one mapped forecourt. Draw its concrete
        # once, combining the access lines and preserving each set of dispensers.
        if canopy.parcel is not None:
            owner = paved.setdefault(id(canopy.parcel), rec)
            if owner is not rec:
                owner["fuel_site"].access.extend(drives)
                apron = Polygon()
        plan = Site(roof, apron, blocked, lane, road, green, out, rural)
        plan.mode = mode
        rec["fuel_site"] = plan
        plan.access = drives
        plan.estimated["fuel_apron_estimated" if canopy.parcel is None else "fuel_parcel_mapped"] = 1
        if len(stores) == 1:
            store = stores[0]
            plan.shop = (store.geom, store.tags, False)
            used_shops.add(store.osm_id)
        elif not stores and len(linked) == 1:
            # A shared building registry identifier anchors the structure.
            # Shop occupancy remains an inference from the station POI.
            store = linked[0]
            plan.shop = (store.geom, store.tags, False)
            plan.estimated["fuel_shop_registry_estimated"] = 1
            used_shops.add(store.osm_id)
            if not any(
                store.tags.get(k)
                for k in ("building:levels", "height", "building:height", "min_height", "building:min_level")
            ):
                shop_record = buildings[store.osm_id]
                if shop_record["min_height"] == 0:
                    shop_record["height"] = 3.95
        elif not stores and mode == "illustrative":
            matching = [
                i
                for i in shop_tree.query(roof, predicate="dwithin", distance=12)
                if i not in used_points
                and shops[i][1].get("operator")
                and shops[i][1]["operator"].casefold() == forecourts._brand(canopy.tags)
            ]
            if len(matching) == 1:
                i = matching[0]
                point, tags = shops[i]
                if not blocked.intersects(point):
                    for scale in (1.0, 0.82, 0.65):
                        footprint = iconic.square(vec(point), along, 4.8 * scale, 2.2 * scale)
                        if (
                            area.covers(footprint)
                            and not footprint.intersects(roof.union(blocked))
                            and (lane.is_empty or footprint.distance(lane) > 0.8)
                        ):
                            used_points.add(i)
                            plan.shop = (footprint, tags, True)
                            plan.estimated["fuel_shop_footprint_estimated"] = 1
                            break
        _equipment(plan, canopy)
        plan.estimated["fuel_pillars_estimated"] = sum(not t for _, t in plan.columns)
        if mode == "illustrative" and canopy.tags.get("mapgen:totem") == "green_island" and not plan.signs:
            candidates = [g for g in landscaping if g.distance(roof) < 10 and 8 < g.area < 100]
            if len(candidates) == 1:
                pt = candidates[0].representative_point()
                if area.contains(pt):
                    plan.signs.append((vec(pt), {}))
                    plan.estimated["fuel_signs_estimated"] = 1


# One atlas per export. Draw names in plain system type, without branded artwork.
class Lettering:
    def __init__(self, records):
        labels = set()
        for rec in records:
            if "fuel_site" not in rec:
                continue
            tags = rec["fuel"].tags
            labels.add(tags.get("brand") or tags.get("name") or "")
            if rec["fuel_site"].shop:
                labels.add(rec["fuel_site"].shop[1].get("name", ""))
        self.rows = {s: i for i, s in enumerate(sorted(labels - {""})[:128])}

    def image(self):
        im = Image.new("RGBA", (512, 80 * max(1, len(self.rows))), (255, 255, 255, 0))
        draw = ImageDraw.Draw(im)
        for name, index in self.rows.items():
            label = name.upper()[:28]
            font = streetlife._font(64)
            try:
                size = min(64, int(64 * 490 / max(1, draw.textlength(label, font=font))))
                draw.text(
                    (256, 80 * index + 39), label, font=streetlife._font(max(10, size)), fill="white", anchor="mm"
                )
            except UnicodeError:
                continue
        stream = io.BytesIO()
        im.save(stream, "PNG")
        return stream.getvalue()

    def write(self, mesh, name, xy, axis, z, width, height, colour):
        if name not in self.rows:
            return
        row = self.rows[name]
        u, v = (row + 0.02) / len(self.rows), (row + 0.98) / len(self.rows)
        a, b = xy - axis * width / 2, xy + axis * width / 2
        mesh.add(
            [[*a, z - height / 2], [*b, z - height / 2], [*b, z + height / 2], [*a, z + height / 2]],
            [*-left(axis), 0],
            [0, 1, 2, 0, 2, 3],
            [(0, v), (1, v), (1, u), (0, u)],
            colour,
        )


WHITE = (0.87, 0.89, 0.90)
BLACK = (0.023, 0.031, 0.044)
ALLOY = (0.38, 0.43, 0.49)
YELLOW = (1.0, 0.61, 0.025)
GLASS = (0.046, 0.105, 0.15)
RED = (0.67, 0.032, 0.023)
box = layers.add_oriented_box


def _panel(mesh, centre, axis, width, low, high, colour):
    a, b = centre - axis * width / 2, centre + axis * width / 2
    iconic.quad(mesh, [[*a, low], [*b, low], [*b, high], [*a, high]], colour)


def _slab(mesh, footprint, z0, z1, top, edge):
    for poly in layers.polygons_of(footprint):
        verts, idx = layers.triangulate(poly)
        if len(idx):
            mesh.add(np.column_stack((verts, np.full(len(verts), z1))), [0, 0, 1], idx, None, top)
        for mid, axis, width in faces(poly):
            _panel(mesh, mid, axis, width, z0, z1, edge)


def _dimension(tags, key, default):
    value = layers.parse_length(tags.get("mapgen:" + key))
    # Survey heights are above the pavement. The cabinet sits on a 14 cm island.
    return value - 0.14 if value and 0.6 < value < 1.9 else default


def _dispenser(p, xy, axis, z, tone, tags, detail):
    """Two-sided recessed display, card slot, colour-coded nozzles and hanging hoses."""
    box(p.solid, xy, axis, 0.55, 0.33, z, z + 0.12, BLACK)
    box(p.solid, xy, axis, 0.49, 0.29, z + 0.12, z + 1.84, WHITE)
    box(p.solid, xy, axis, 0.62, 0.39, z + 1.84, z + 2.04, tone, bottom=True)
    lo = _dimension(tags, "screen_low", 1.12)
    hi = max(lo + 0.08, _dimension(tags, "screen_high", 1.54))
    nozzle = _dimension(tags, "nozzle", 1.45)
    for side in (-1, 1):
        a = axis * side
        out = -left(a)
        front = xy + out * 0.295
        _panel(p.solid, front, a, 0.94, z + lo - 0.12, z + hi + 0.08, BLACK)
        if not detail:
            continue
        _panel(p.trim, front + out * 0.01 - a * 0.12, a, 0.51, z + lo, z + hi, (0.29, 0.47, 0.46))
        _panel(p.trim, front + out * 0.01 + a * 0.28, a, 0.18, z + lo, z + lo + 0.08, WHITE)
        _panel(p.trim, front + out * 0.01, a, 0.94, z + 0.17, z + 0.82, tone)
        for shift, tint in ((-0.13, (0.015, 0.32, 0.09)), (0.13, YELLOW)):
            hook = xy + a * 0.54 + out * shift
            box(p.trim, hook, a, 0.065, 0.082, z + nozzle - 0.24, z + nozzle + 0.02, tint)
            path = [
                [*hook, z + nozzle - 0.22],
                [*(hook + a * 0.1), z + 0.42],
                [*(hook + a * 0.23), z + 0.3],
                [*(hook + a * 0.36), z + 0.46],
                [*(hook + a * 0.37), z + 1.62],
                [*(hook + a * 0.05), z + 1.9],
            ]
            props.tube(p.trim, path, 0.024, sides=4, colour=BLACK)


def _island(p, xy, axis, z, detail):
    ends = [xy - axis * 1.02, xy + axis * 1.02]
    slab = LineString(ends).buffer(0.66, quad_segs=3)
    _slab(p.solid, slab, z - 0.1, z + 0.14, (0.48, 0.49, 0.49), YELLOW)
    if detail:
        for pt in ends:
            for delta in (-0.36, 0.36):
                q = pt + left(axis) * delta
                layers.add_cylinder(p.trim, q, 0.073, z + 0.14, z + 0.83, YELLOW, 6)
                layers.add_cylinder(p.trim, q, 0.077, z + 0.62, z + 0.72, BLACK, 6)


def shop_face(plan):
    # Orient to the actual apron, not the nearest arbitrary street.
    return max(
        faces(plan.shop[0].simplify(0.12)),
        key=lambda v: np.dot(-left(v[1]), unit(vec(plan.roof.centroid) - v[0])) * min(v[2], 8),
    )


def _shop(p, plan, hf, atlas, labels, tone, detail):
    poly, tags, point_only = plan.shop
    if plan.shop_colour:
        tone = layers.parse_colour(plan.shop_colour)
    face = shop_face(plan)
    mid, a, width = face
    if width < 3:
        return
    out = -left(a)
    z = float(hf.sample(*mid)) + 0.08
    if point_only:
        _slab(p.solid, poly, z - 0.45, z + 3.65, ALLOY, (0.58, 0.57, 0.54))
    p.count("fuel_shops")
    mid = mid + out * 0.095
    box(p.solid, mid, a, width / 2, 0.085, z - 0.08, z + 3.35, BLACK)
    box(p.solid, mid + out * 0.38, a, width / 2 + 0.09, 0.53, z + 2.78, z + 3.46, tone, bottom=True)
    box(p.trim, mid + out * 0.91, a, width / 2, 0.03, z + 2.77, z + 2.85, WHITE)
    if plan.mode == "illustrative":
        atlas.write(labels, tags.get("name"), mid + out * 0.93, a, z + 3.14, min(4.5, width * 0.85), 0.62, WHITE)
    if not detail:
        return
    bays = max(3, min(10, round(width / 1.52)))
    step = width / bays
    entry = bays - 1 if tags.get("mapgen:entry_side") == "right" else bays // 2
    for i in range(bays):
        centre = mid + a * ((i + 0.5) * step - width / 2) + out * 0.09
        _panel(p.trim, centre, a, step - 0.075, z + 0.14, z + 2.68, GLASS)
        _panel(p.trim, centre + out * 0.012, a, step - 0.075, z + 2.12, z + 2.62, (0.12, 0.22, 0.28))
        _panel(p.trim, centre + out * 0.014, a, step - 0.075, z + 1.01, z + 1.13, tone)
        if i == entry:
            box(p.trim, centre + out * 0.026, a, 0.025, 0.02, z + 0.1, z + 2.65, ALLOY)
            box(p.trim, centre + out * 0.6, a, step / 2, 0.48, z, z + 0.05, BLACK)
            for s in (-1, 1):
                box(p.trim, centre + out * 0.07 + a * 0.12 * s, a, 0.021, 0.031, z + 0.85, z + 1.41, WHITE)
        else:
            for k in range(3):
                _panel(
                    p.trim,
                    centre + out * 0.017 + a * (k - 1) * step * 0.24,
                    a,
                    step * 0.21,
                    z + 0.32,
                    z + 0.72,
                    (WHITE, RED, YELLOW)[k],
                )
            layers.add_cylinder(p.trim, centre + out * 0.74, 0.065, z, z + 0.86, ALLOY, 6)


def _totem(p, xy, a, z, height, main, accent, name, atlas, labels):
    box(p.solid, xy, a, 0.72, 0.22, z - 0.12, z + 0.24, ALLOY)
    box(p.solid, xy, a, 0.65, 0.16, z + 0.24, z + height, main)
    for side in (-1, 1):
        axis = a * side
        facing = xy - left(axis) * 0.17
        _panel(p.trim, facing, axis, 1.23, z + height * 0.2, z + height * 0.69, BLACK)
        _panel(p.trim, facing, axis, 1.25, z + height * 0.72, z + height * 0.98, WHITE)
        atlas.write(labels, name, facing - left(axis) * 0.012, axis, z + height * 0.86, 1.2, 0.37, BLACK)
        for k in range(4):
            h = z + height * (0.24 + 0.115 * k)
            _panel(
                p.trim,
                facing - left(axis) * 0.01 - axis * 0.4,
                axis,
                0.23,
                h,
                h + 0.18,
                (RED, YELLOW, accent, WHITE)[k],
            )
            _panel(p.trim, facing - left(axis) * 0.01 + axis * 0.14, axis, 0.56, h + 0.08, h + 0.12, ALLOY)
    p.count("fuel_signs")


def _bay(p, xy, axis, hf, car):
    z = float(hf.sample(*xy)) + 0.094
    for side in (-1, 1):
        box(p.trim, xy + left(axis) * side * 1.22, axis, 2.42, 0.045, z - 0.02, z, WHITE)
    box(p.trim, xy - axis * 2.38, axis, 0.045, 1.22, z - 0.02, z, WHITE)
    if car:
        pose = [[*xy, z, np.arctan2(axis[1], axis[0]), 1, 1]]
        paint = ((0.57, 0.62, 0.63), (0.26, 0.045, 0.036))[p.counts.get("fuel_cars_illustrative", 0) % 2]
        for part in vehicles.car("hatch", paint, detail="high").values():
            if not part.empty:
                pos, nrm, uv, col, idx = bake_instances(part, pose).arrays()
                p.trim.add(pos, nrm, idx, uv, col)
        p.count("fuel_cars_illustrative")


def _forecourt(p, plan, hf, paving, details, parked, green):
    surface = plan.apron
    if surface.is_empty:
        return
    if plan.shop:
        surface = surface.difference(plan.shop[0])
    # Keep the asphalt and street markings at each mapped entrance. Inside the
    # canopy the pavement becomes concrete. No direction inferred for two-way drives.
    aprons = []
    for line, width, oneway, finish in plan.access:
        outside = line.difference(plan.roof.buffer(1.35))
        # A concrete service drive and the pad are one continuous surface.
        if finish not in ("concrete", "concrete:plates", "concrete:lanes"):
            aprons.append(outside.buffer(width / 2 - 0.08, cap_style="flat"))
        if details and oneway in ("yes", "1", "-1"):
            for run in shapely.get_parts(outside):
                if run.length > 5 and run.geom_type == "LineString":
                    mid = run.length / 2
                    a = unit(vec(run.interpolate(mid + 0.4)) - vec(run.interpolate(mid - 0.4)))
                    if oneway == "-1":
                        a = -a
                    arrow = roadmarks.place(
                        roadmarks.arrow(["through"], 2.6), *(vec(run.interpolate(mid)) - a * 1.3), *a
                    )
                    if surface.covers(arrow):
                        layers.drape(p.trim, arrow, hf, arrow.bounds, 3.0, 0.087, 1, WHITE)
                        p.count("fuel_arrows_estimated")
    concrete = surface.difference(unary_union(aprons))
    if not concrete.is_empty:
        layers.drape(paving, concrete, hf, concrete.bounds, 5.0, 0.066, 4.2, (0.72, 0.75, 0.77))
    if not details:
        return
    # Curb follows the mapped planting island. Leave service aisles open.
    for garden in layers.polygons_of(plan.green.intersection(plan.roof.buffer(12))):
        if garden.area < 4:
            continue
        for mid, axis, width in faces(garden):
            if width <= 8 and surface.distance(Point(mid)) < 0.45:
                z = float(hf.sample(*mid))
                box(p.trim, mid, axis, width / 2, 0.085, z, z + 0.19, (0.57, 0.56, 0.53))
        if green and garden.area <= 100:
            rng = np.random.default_rng(57)
            for _ in range(min(24, int(garden.area))):
                xy = rng.uniform(garden.bounds[:2], garden.bounds[2:])
                if garden.contains(Point(xy)):
                    props.blob(
                        p.trim,
                        [*xy, float(hf.sample(*xy)) + 0.22],
                        [0.5, 0.47, 0.35],
                        rng,
                        (0.09, 0.22, 0.034),
                        sphere=props._COARSE,
                    )
    if plan.mode != "illustrative":
        return
    taken = [Point(xy).buffer(0.83) for xy, _ in plan.columns + plan.pumps + plan.signs]
    if plan.shop:
        taken.append(plan.shop[0].buffer(1.1))
    # A transient vehicle beside a dispenser needs both open sides and must
    # clear mapped through-traffic. Never add a parking node to OSM.
    for xy, _ in plan.pumps:
        if not plan.columns:
            continue
        column = min(plan.columns, key=lambda c: np.linalg.norm(c[0] - xy))[0]
        axis = unit(xy - column)
        if np.linalg.norm(axis) < 0.9:
            continue
        for side in (1, -1):
            centre = xy + left(axis) * side * 2.25
            slot = iconic.square(centre, axis, 2.5, 1.26)
            if (
                surface.covers(slot)
                and not any(slot.intersects(g) for g in taken)
                and (plan.lanes.is_empty or slot.distance(plan.lanes) > 0.45)
            ):
                _bay(p, centre, axis, hf, parked and p.counts.get("fuel_cars_illustrative", 0) < 2)
                p.count("fuel_bays_estimated")
                taken.append(slot)
                break


def render(rec, hf, base, eave, paving, labels, atlas, opts):
    plan, canopy = rec["fuel_site"], rec["fuel"]
    detail = opts.facade_details
    p = forecourts.shell(canopy, plan.roof, base, eave, detail)
    tags = canopy.tags
    name = tags.get("brand") or tags.get("name") or ""
    palette = forecourts.PALETTES.get(forecourts._brand(tags), ("#404955", "#e0e2e4"))
    main, accent = map(layers.parse_colour, palette)
    custom = layers.parse_colour(tags.get("mapgen:fascia"))
    if custom is not None:
        main = custom
    if sum(main) > 1.85:
        main = BLACK
    p.count("fuel_interurban_estimated" if plan.rural else "fuel_urban_estimated")
    for key, value in plan.estimated.items():
        if value:
            p.count(key, value)
    _forecourt(p, plan, hf, paving, detail, opts.parked_cars, opts.trees)
    if plan.shop:
        _shop(p, plan, hf, atlas, labels, main, detail)
    origin, axis, side, half, depth = layers._rectangle_axes(plan.roof)
    for xy, t in plan.columns:
        z = float(hf.sample(*xy))
        if base - z < 2.4:
            continue
        colour = layers.parse_colour(t.get("colour") or tags.get("mapgen:pillar_colour"))
        box(p.solid, xy, axis, 0.27, 0.27, z - 0.14, base, WHITE if colour is None else colour)
        box(p.solid, xy, axis, 0.36, 0.36, z + 0.05, z + 0.54, BLACK)
        box(p.solid, xy, axis, 0.5, 0.43, base - 0.24, base, ALLOY, bottom=True)
        if detail:
            box(p.trim, xy, axis, 0.29, 0.29, z + 0.54, z + 0.72, main)
            beam = LineString([xy - side * depth, xy + side * depth]).intersection(plan.roof.buffer(-0.12))
            if beam.geom_type == "LineString" and beam.length > 1:
                box(p.trim, vec(beam.centroid), side, beam.length / 2, 0.12, base - 0.18, base, ALLOY, bottom=True)
        p.count("fuel_pillars")
        if t.get("source") == "photo_estimate":
            p.count("fuel_pillars_photo_estimated")
    for xy, t in plan.pumps:
        along = axis
        if plan.columns:
            near = min(plan.columns, key=lambda c: np.linalg.norm(xy - c[0]))[0]
            if np.linalg.norm(xy - near) > 0.8:
                along = unit(xy - near)
        direction = forecourts._axis(t, along)
        if direction is along:
            p.count("fuel_orientations_estimated")
        z = float(hf.sample(*xy)) + 0.068
        if base - z < 2.4:
            continue
        _island(p, xy, direction, z, detail)
        _dispenser(p, xy, direction, z + 0.14, main, tags, detail)
        p.count("fuel_pumps")
        if t:
            p.count("fuel_pumps_mapped")
    for xy, t in plan.signs:
        height = layers.parse_length(t.get("height"))
        if not height or not 2 <= height <= 20:
            height = 6.8
            p.count("fuel_sign_height_estimated")
        facing = unit(xy - vec(plan.roof.centroid))
        _totem(
            p,
            xy,
            forecourts._axis(t, left(facing if np.linalg.norm(facing) > 0.9 else plan.out)),
            float(hf.sample(*xy)),
            height,
            main,
            accent,
            name,
            atlas,
            labels,
        )
    if detail:
        for mid, along, width in faces(plan.roof):
            normal = -left(along)
            if width > 4.5:
                box(p.trim, mid, along, width / 2, 0.044, base - 0.072, base + 0.015, ALLOY, bottom=True)
                if (
                    plan.mode == "illustrative"
                    and name
                    and width >= 7
                    and (normal @ plan.out > 0.15 or plan.road.is_empty)
                ):
                    sign_z = (base + eave) / 2
                    sign_centre = mid + along * min(3.6, width * 0.19)
                    box(
                        p.trim,
                        sign_centre + normal * 0.067,
                        along,
                        1.66,
                        0.078,
                        sign_z - 0.26,
                        sign_z + 0.26,
                        WHITE,
                        bottom=True,
                    )
                    atlas.write(labels, name, sign_centre + normal * 0.16, along, sign_z, 3.2, 0.47, main)
        # Recessed linear channels break up a large underside without individual materials.
        for j in np.arange(-depth + 1, depth, 1.1):
            line = LineString([origin + axis * x + side * j for x in (-half, half)])
            for span in shapely.get_parts(line.intersection(plan.roof)):
                if span.length > 0.5:
                    box(p.trim, vec(span.centroid), axis, span.length / 2, 0.016, base - 0.02, base, ALLOY, bottom=True)
        for i in np.arange(-half + 2, half - 1, 4.4) if plan.mode == "illustrative" else ():
            for j in np.arange(-depth + 1.6, depth - 1, 3.8):
                pt = origin + axis * i + side * j
                if plan.roof.contains(iconic.square(pt, axis, 0.58, 0.21)):
                    box(p.glass, pt, axis, 0.52, 0.16, base - 0.052, base, WHITE, bottom=True)
                    p.count("fuel_luminaires_estimated")
    for key in ("fuel_pumps", "fuel_pillars", "fuel_signs", "fuel_shops"):
        if key not in p.counts:
            p.count(key + "_missing")
    return p


def detached(records, data, proj, area):
    """Uncovered pump observations are point assets. Do not move them to a roof."""
    if not data:
        return []
    points = {}
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        if el.get("type") != "node" or tags.get("man_made") not in ("fuel_pump", "fuel_column") or "lat" not in el:
            continue
        point = Point(*proj.to_local(el["lat"], el["lon"]))
        if area.contains(point):
            points[point.coords[0]] = (el.get("id"), tags)
    if not points:
        return []
    covered = shapely.STRtree([r["poly"] for r in records if not r.get("skip")])
    return [
        (osm_id, np.array(xy), tags)
        for xy, (osm_id, tags) in points.items()
        if not len(covered.query(Point(xy), predicate="intersects"))
    ]


def standalone_mesh(items, hf, detail):
    p = iconic.Pieces()
    for _, xy, tags in items:
        direction = forecourts._axis(tags, np.array([1.0, 0.0]))
        z = float(hf.sample(*xy)) + 0.068
        _island(p, xy, direction, z, detail)
        _dispenser(p, xy, direction, z + 0.14, ALLOY, tags, detail)
    return p
