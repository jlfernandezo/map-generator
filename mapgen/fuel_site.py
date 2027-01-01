"""Station context in local metres. All inferred positions are visual estimates.
Never add a routing edge, identify a business by proximity, or move a survey point.
"""
from dataclasses import dataclass, field
from functools import lru_cache
import io

import numpy as np
from PIL import Image, ImageDraw
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, unary_union

from . import forecourts, iconic, layers, props, streetlife, streets, textures, vehicles
from .gltf import bake_instances


def vec(point):
    return np.array(point.coords[0])


def unit(v):
    return v / max(np.linalg.norm(v), 1.e-8)


def left(v):
    return np.array([-v[1], v[0]])


def faces(poly):
    ring = np.asarray(orient(poly, 1).exterior.coords)
    for a, b in zip(ring, ring[1:]):
        size = np.linalg.norm(b - a)
        if size > .1:
            yield (a+b)/2, (b-a)/size, size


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
    if plan.pumps:
        # Regular banks share their support midway between two aligned pumps.
        if not plan.columns:
            used = set()
            for i, (xy, _) in enumerate(plan.pumps):
                if i in used:
                    continue
                pairs = [(np.linalg.norm(p-xy), j) for j, (p, _) in enumerate(plan.pumps)
                         if j not in used and 3.8 < np.linalg.norm(p-xy) < 10
                         ]
                if pairs:
                    _, j = min(pairs)
                    pt = (xy+plan.pumps[j][0])/2
                    if roof.contains(Point(pt)) and (plan.lanes.is_empty or plan.lanes.distance(Point(pt)) > 1.4):
                        plan.columns.append((pt, {}))
                        used.update((i, j))
        return
    if half < 4 or depth < 2.5 or roof.area < 60 or roof.area > 2200:
        return
    inside = roof.buffer(-.85)
    if not plan.columns:
        # Interurban heavy-vehicle aisles need wider spacing.
        count = max(1, min(6, round(half * 2 / (11 if plan.rural else 8))))
        for i in range(count):
            target = centre + long * half * ((i+.5)*2/count - 1)
            for d in (0, 1.6, -1.6, 3.2, -3.2):
                xy = target + short*d
                if inside.contains(Point(xy)) and (plan.lanes.is_empty or plan.lanes.distance(Point(xy)) > 1.55):
                    plan.columns.append((xy, {}))
                    break
    # An observed post is an anchor, not itself a dispenser.
    for xy, _ in plan.columns:
        for delta in (long, -long, short, -short):
            candidate = xy + delta*1.65
            pt = Point(candidate)
            if (inside.contains(pt) and (plan.lanes.is_empty or plan.lanes.distance(pt) > 1.45)
                    and all(np.linalg.norm(candidate-q) > 1.4 for q, _ in plan.columns + plan.pumps)):
                plan.pumps.append((candidate, {}))
                break
    plan.estimated["fuel_pumps_estimated"] = len(plan.pumps)


def prepare(records, features, data, proj, area, rules):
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
    used_shops = set()
    for rec in stations:
        roof, canopy = rec["poly"], rec["fuel"]
        nearby = [features[i] for i in sorted(tree.query(roof, predicate="dwithin", distance=35))]
        roads, lanes, excluded, landscaping, stores = [], [], [], [], []
        for f in nearby:
            g, tags = f.geom, f.tags
            if f.kind == "road":
                way = streets.classify_way(f, rules)
                if not way or way.kind != "road" or tags.get("tunnel") == "yes":
                    continue
                if way.highway == "service":
                    if g.distance(roof) < 6 and tags.get("access") != "private":
                        lanes.append(g.intersection(roof.buffer(15)))
                elif way.highway not in ("motorway", "motorway_link") and not tags.get("bridge"):
                    roads.append(g.buffer(way.width/2 + .3))
            elif f.kind == "building" and tags.get("building") not in layers.OPEN_ROOFS:
                excluded.append(g)
                if tags.get("shop") == "convenience" and g.distance(roof) < 10 and f.osm_id not in used_shops:
                    if canopy.parcel is not None and canopy.parcel.covers(g.centroid) or g.distance(roof) < 1:
                        stores.append(f)
            elif tags.get("landuse") == "grass" or tags.get("natural") == "scrub":
                landscaping.append(g)
            elif f.kind in ("water", "rail"):
                excluded.append(g.buffer(1))
        lane, road = unary_union(lanes), unary_union(roads)
        green, blocked = unary_union(landscaping), unary_union(excluded)
        centre, along, across, half, depth = layers._rectangle_axes(roof)
        rural = len(excluded) <= 2 and (half > 15 or canopy.tags.get("hgv") == "yes")
        out = across
        if not road.is_empty:
            delta = vec(nearest_points(roof.centroid, road)[1]) - vec(roof.centroid)
            if np.linalg.norm(delta) > .5:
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
        apron = site.intersection(area).difference(unary_union([road, green, blocked])).simplify(.09)
        plan = Site(roof, apron, blocked, lane, road, green, out, rural)
        rec["fuel_site"] = plan
        plan.estimated["fuel_apron_estimated" if canopy.parcel is None else "fuel_parcel_mapped"] = 1
        if len(stores) == 1:
            store = stores[0]
            plan.shop = (store.geom, store.tags, False)
            used_shops.add(store.osm_id)
        elif not stores:
            for i in shop_tree.query(roof, predicate="dwithin", distance=12):
                point, tags = shops[i]
                if (not blocked.intersects(point) and tags.get("operator")
                        and tags["operator"].casefold() == forecourts._brand(canopy.tags)):
                    for scale in (1., .82, .65):
                        footprint = iconic.square(vec(point), along, 4.8*scale, 2.2*scale)
                        if (area.covers(footprint) and not footprint.intersects(roof.union(blocked))
                                and (lane.is_empty or footprint.distance(lane) > .8)):
                            plan.shop = (footprint, tags, True)
                            plan.estimated["fuel_shop_footprint_estimated"] = 1
                            break
        _equipment(plan, canopy)
        plan.estimated["fuel_pillars_estimated"] = sum(not t for _, t in plan.columns)
        if canopy.tags.get("mapgen:totem") == "green_island" and not plan.signs:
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
        self.rows = {s:i for i, s in enumerate(sorted(labels - {""})[:128])}

    def image(self):
        im = Image.new("RGBA", (512, 80*max(1, len(self.rows))), (255,255,255,0))
        draw = ImageDraw.Draw(im)
        for name, index in self.rows.items():
            label = name.upper()[:28]
            font = streetlife._font(64)
            try:
                size = min(64, int(64*490/max(1, draw.textlength(label, font=font))))
                draw.text((256, 80*index+39), label, font=streetlife._font(max(10, size)),
                          fill="white", anchor="mm")
            except UnicodeError:
                continue
        stream = io.BytesIO()
        im.save(stream, "PNG")
        return stream.getvalue()

    def write(self, mesh, name, xy, axis, z, width, height, colour):
        if name not in self.rows:
            return
        row = self.rows[name]
        u, v = (row+.02)/len(self.rows), (row+.98)/len(self.rows)
        a, b = xy - axis*width/2, xy + axis*width/2
        mesh.add([[*a,z-height/2], [*b,z-height/2], [*b,z+height/2], [*a,z+height/2]],
                 [*-left(axis), 0], [0,1,2,0,2,3], [(0,v),(1,v),(1,u),(0,u)], colour)


WHITE = (.87,.89,.90)
BLACK = (.023,.031,.044)
ALLOY = (.38,.43,.49)
YELLOW = (1.,.61,.025)
GLASS = (.046,.105,.15)
RED = (.67,.032,.023)
box = layers.add_oriented_box


def _panel(mesh, centre, axis, width, low, high, colour):
    a, b = centre - axis*width/2, centre + axis*width/2
    iconic.quad(mesh, [[*a, low], [*b, low], [*b, high], [*a, high]], colour)


def _slab(mesh, footprint, z0, z1, top, edge):
    for poly in layers.polygons_of(footprint):
        verts, idx = layers.triangulate(poly)
        if len(idx):
            mesh.add(np.column_stack((verts, np.full(len(verts), z1))), [0,0,1], idx, None, top)
        for mid, axis, width in faces(poly):
            _panel(mesh, mid, axis, width, z0, z1, edge)


def _dimension(tags, key, default):
    value = layers.parse_length(tags.get("mapgen:" + key))
    return value if value and .6 < value < 1.9 else default


def _dispenser(p, xy, axis, z, tone, tags, detail):
    """Two-sided recessed display, card slot, colour-coded nozzles and hanging hoses."""
    box(p.solid, xy, axis, .55,.33, z, z+.12, BLACK)
    box(p.solid, xy, axis, .49,.29, z+.12,z+1.84, WHITE)
    box(p.solid, xy, axis, .62,.39, z+1.84,z+2.04, tone, bottom=True)
    lo = _dimension(tags, "screen_low", 1.12)
    hi = max(lo+.08, _dimension(tags, "screen_high", 1.54))
    nozzle = _dimension(tags, "nozzle", 1.45)
    for side in (-1, 1):
        a = axis*side
        out = -left(a)
        front = xy + out*.295
        _panel(p.solid, front, a, .94, z+lo-.12, z+hi+.08, BLACK)
        if not detail:
            continue
        _panel(p.trim, front+out*.01-a*.12, a, .51, z+lo, z+hi, (.29,.47,.46))
        _panel(p.trim, front+out*.01+a*.28, a, .18, z+lo, z+lo+.08, WHITE)
        _panel(p.trim, front+out*.01, a, .94, z+.17, z+.82, tone)
        for shift, tint in ((-.13, (.015,.32,.09)), (.13,YELLOW)):
            hook = xy + a*.54 + out*shift
            box(p.trim, hook, a, .065,.082,z+nozzle-.24,z+nozzle+.02,tint)
            path = [[*hook,z+nozzle-.22], [*(hook+a*.1),z+.42],
                    [*(hook+a*.23),z+.3], [*(hook+a*.36),z+.46],
                    [*(hook+a*.37),z+1.62], [*(hook+a*.05),z+1.9]]
            props.tube(p.trim, path, .024, sides=4, colour=BLACK)


def _island(p, xy, axis, z, detail):
    ends = [xy-axis*1.02, xy+axis*1.02]
    slab = LineString(ends).buffer(.66, quad_segs=3)
    _slab(p.solid, slab, z-.1, z+.14, (.48,.49,.49), YELLOW)
    if detail:
        for pt in ends:
            for delta in (-.36,.36):
                q = pt+left(axis)*delta
                layers.add_cylinder(p.trim, q, .073,z+.14,z+.83,YELLOW,6)
                layers.add_cylinder(p.trim, q, .077,z+.62,z+.72,BLACK,6)


def _shop(p, plan, hf, atlas, labels, tone, detail):
    poly, tags, point_only = plan.shop
    # Orient to the actual apron, not the nearest arbitrary street.
    face = max(faces(poly), key=lambda v: np.dot(-left(v[1]), unit(vec(plan.roof.centroid)-v[0])) * min(v[2], 8))
    mid, a, width = face
    if width < 3:
        return
    out = -left(a)
    z = float(hf.sample(*mid)) + .08
    if point_only:
        _slab(p.solid, poly, z-.45, z+3.65, ALLOY, (.58,.57,.54))
    p.count("fuel_shops")
    mid = mid + out*.095
    box(p.solid, mid, a, width/2, .085,z-.08,z+3.35,BLACK)
    box(p.solid, mid+out*.38, a, width/2+.09,.53,z+2.78,z+3.46,tone,bottom=True)
    box(p.trim, mid+out*.91, a, width/2,.03,z+2.77,z+2.85,WHITE)
    atlas.write(labels, tags.get("name"), mid+out*.93,a,z+3.14,min(4.5,width*.85),.62,WHITE)
    if not detail:
        return
    bays = max(3, min(10, round(width/1.52)))
    step = width/bays
    entry = bays-1 if tags.get("mapgen:entry_side") == "right" else bays//2
    for i in range(bays):
        centre = mid + a*((i+.5)*step-width/2) + out*.09
        _panel(p.trim, centre,a,step-.075,z+.14,z+2.68,GLASS)
        _panel(p.trim, centre+out*.012,a,step-.075,z+2.12,z+2.62,(.12,.22,.28))
        _panel(p.trim, centre+out*.014,a,step-.075,z+1.01,z+1.13,tone)
        if i == entry:
            box(p.trim,centre+out*.026,a,.025,.02,z+.1,z+2.65,ALLOY)
            box(p.trim,centre+out*.6,a,step/2,.48,z,z+.05,BLACK)
            for s in (-1,1):
                box(p.trim,centre+out*.07+a*.12*s,a,.021,.031,z+.85,z+1.41,WHITE)
        else:
            for k in range(3):
                _panel(p.trim,centre+out*.017+a*(k-1)*step*.24,a,step*.21,z+.32,z+.72,(WHITE,RED,YELLOW)[k])
            layers.add_cylinder(p.trim, centre+out*.74,.065,z,z+.86,ALLOY,6)


def _totem(p, xy, a, z, height, main, accent, name, atlas, labels):
    box(p.solid,xy,a,.72,.22,z-.12,z+.24,ALLOY)
    box(p.solid,xy,a,.65,.16,z+.24,z+height,main)
    for side in (-1,1):
        axis = a*side
        facing = xy-left(axis)*.17
        _panel(p.trim, facing, axis,1.23,z+height*.2,z+height*.69,BLACK)
        _panel(p.trim, facing, axis,1.25,z+height*.72,z+height*.98,WHITE)
        atlas.write(labels,name,facing-left(axis)*.012,axis,z+height*.86,1.2,.37,BLACK)
        for k in range(4):
            h = z+height*(.24+.115*k)
            _panel(p.trim,facing-left(axis)*.01-axis*.4,axis,.23,h,h+.18,(RED,YELLOW,accent,WHITE)[k])
            _panel(p.trim,facing-left(axis)*.01+axis*.14,axis,.56,h+.08,h+.12,ALLOY)
    p.count("fuel_signs")


def _bay(p, xy, axis, hf, car):
    z = float(hf.sample(*xy))+.094
    for side in (-1,1):
        box(p.trim, xy+left(axis)*side*1.22, axis, 2.42,.045,z-.02,z,WHITE)
    box(p.trim, xy-axis*2.38, axis, .045,1.22,z-.02,z,WHITE)
    if car:
        pose = [[*xy,z,np.arctan2(axis[1],axis[0]),1,1]]
        for part in vehicles.car("hatch", (.31,.36,.4), detail="low").values():
            if not part.empty:
                pos, nrm, uv, col, idx = bake_instances(part, pose).arrays()
                p.trim.add(pos,nrm,idx,uv,col)
        p.count("fuel_cars_illustrative")


def _forecourt(p, plan, hf, paving, details, parked, green):
    surface = plan.apron
    if surface.is_empty:
        return
    if plan.shop:
        surface = surface.difference(plan.shop[0])
    layers.drape(paving, surface, hf, surface.bounds, 6., .065, 5., (.83,.85,.87))
    if not details:
        return
    # Curb follows the mapped planting island. Leave service aisles open.
    for garden in layers.polygons_of(plan.green.intersection(plan.roof.buffer(12))):
        if garden.area < 4:
            continue
        for mid, axis, width in faces(garden):
            if width <= 8 and surface.distance(Point(mid)) < .45:
                z = float(hf.sample(*mid))
                box(p.trim,mid,axis,width/2,.085,z,z+.19,(.57,.56,.53))
        if green and garden.area <= 100:
            rng = np.random.default_rng(57)
            for _ in range(min(24,int(garden.area))):
                xy = rng.uniform(garden.bounds[:2],garden.bounds[2:])
                if garden.contains(Point(xy)):
                    props.blob(p.trim,[*xy,float(hf.sample(*xy))+.22],[.5,.47,.35],rng,
                               (.09,.22,.034),sphere=props._COARSE)
    taken = [Point(xy).buffer(.83) for xy,_ in plan.columns + plan.pumps + plan.signs]
    if plan.shop:
        taken.append(plan.shop[0].buffer(1.1))
    # A transient vehicle beside a dispenser needs both open sides and must
    # clear mapped through-traffic. Never add a parking node to OSM.
    for xy,_ in plan.pumps:
        if not plan.columns:
            continue
        column = min(plan.columns,key=lambda c: np.linalg.norm(c[0]-xy))[0]
        axis = unit(xy-column)
        if np.linalg.norm(axis) < .9:
            continue
        for side in (1,-1):
            centre = xy+left(axis)*side*2.25
            slot = iconic.square(centre,axis,2.5,1.26)
            if (surface.covers(slot) and not any(slot.intersects(g) for g in taken)
                    and (plan.lanes.is_empty or slot.distance(plan.lanes) > .45)):
                _bay(p,centre,axis,hf,parked and p.counts.get("fuel_cars_illustrative",0) < 2)
                p.count("fuel_bays_estimated")
                taken.append(slot)
                break


def render(rec, hf, base, eave, paving, labels, atlas, opts):
    plan, canopy = rec["fuel_site"], rec["fuel"]
    detail = opts.facade_details
    p = forecourts.shell(canopy, plan.roof, base, eave, detail)
    tags = canopy.tags
    name = tags.get("brand") or tags.get("name") or ""
    palette = forecourts.PALETTES.get(forecourts._brand(tags), ("#404955","#e0e2e4"))
    main, accent = map(layers.parse_colour, palette)
    custom = layers.parse_colour(tags.get("mapgen:fascia"))
    if custom is not None:
        main = custom
    if sum(main) > 1.85:
        main = BLACK
    p.count("fuel_interurban_estimated" if plan.rural else "fuel_urban_estimated")
    for key, value in plan.estimated.items():
        if value:
            p.count(key,value)
    _forecourt(p, plan, hf, paving, detail, opts.parked_cars, opts.trees)
    if plan.shop:
        _shop(p, plan, hf, atlas, labels, main, detail)
    origin, axis, side, half, depth = layers._rectangle_axes(plan.roof)
    for xy,t in plan.columns:
        z = float(hf.sample(*xy))
        if base-z < 2.4:
            continue
        colour = layers.parse_colour(t.get("colour") or tags.get("mapgen:pillar_colour"))
        box(p.solid,xy,axis,.27,.27,z-.14,base,WHITE if colour is None else colour)
        box(p.solid,xy,axis,.36,.36,z+.05,z+.54,BLACK)
        box(p.solid,xy,axis,.5,.43,base-.24,base,ALLOY,bottom=True)
        if detail:
            box(p.trim,xy,axis,.29,.29,z+.54,z+.72,main)
            beam = LineString([xy-side*depth,xy+side*depth]).intersection(plan.roof.buffer(-.12))
            if beam.geom_type == "LineString" and beam.length > 1:
                box(p.trim,vec(beam.centroid),side,beam.length/2,.12,base-.18,base,ALLOY,bottom=True)
        p.count("fuel_pillars")
        if t.get("source") == "photo_estimate":
            p.count("fuel_pillars_photo_estimated")
    for xy,t in plan.pumps:
        along = axis
        if plan.columns:
            near = min(plan.columns, key=lambda c: np.linalg.norm(xy-c[0]))[0]
            if np.linalg.norm(xy-near) > .8:
                along = unit(xy-near)
        direction = forecourts._axis(t, along)
        if direction is along:
            p.count("fuel_orientations_estimated")
        z = float(hf.sample(*xy))+.068
        if base-z < 2.4:
            continue
        _island(p,xy,direction,z,detail)
        _dispenser(p,xy,direction,z+.14,main,tags,detail)
        p.count("fuel_pumps")
        if t:
            p.count("fuel_pumps_mapped")
    for xy,t in plan.signs:
        height = layers.parse_length(t.get("height"))
        if not height or not 2 <= height <= 20:
            height = 6.8
            p.count("fuel_sign_height_estimated")
        _totem(p,xy,forecourts._axis(t, left(plan.out)),float(hf.sample(*xy)),height,main,accent,name,atlas,labels)
    if detail:
        for mid, along, width in faces(plan.roof):
            normal = -left(along)
            if width > 4.5:
                box(p.trim,mid,along,width/2,.044,base-.072,base+.015,ALLOY,bottom=True)
                if name and width >= 7:
                    box(p.trim,mid+normal*.067,along,1.66,.078,base-.09,eave+.09,WHITE,bottom=True)
                    atlas.write(labels,name,mid+normal*.16,along,(base+eave)/2,3.2,eave-base+.08,main)
        for i in np.arange(-half+2,half-1,4.4):
            for j in np.arange(-depth+1.6,depth-1,3.8):
                pt = origin+axis*i+side*j
                if plan.roof.contains(iconic.square(pt,axis,.58,.21)):
                    box(p.glass,pt,axis,.52,.16,base-.052,base,WHITE,bottom=True)
                    p.count("fuel_luminaires_estimated")
    for key in ("fuel_pumps","fuel_pillars","fuel_signs","fuel_shops"):
        if key not in p.counts:
            p.count(key+"_missing")
    return p
