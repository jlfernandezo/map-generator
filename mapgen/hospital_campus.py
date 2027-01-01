"""Associate public entrance nodes, exterior observations and partial hospital envelopes."""
import base64
import io
import json
import math

import numpy as np
from PIL import Image
from shapely import STRtree
from shapely.geometry import Point

from . import architecture, civic, iconic, layers, osm
from .fetch import FetchError
from .gltf import MeshBuilder

MAIN_QUERY = """[out:json][timeout:15][bbox:{s},{w},{n},{e}];
(node["entrance"="main"];node["man_made"="flagpole"];);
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
        if (host.kind != "building" or id(host) in ids
                or architecture.classify(host.tags).kind != "hospital"):
            continue
        height = layers.parse_length(host.tags.get("height"))
        if not height:
            continue
        hits = tree.query(host.geom, predicate="intersects")
        if len(hits) != 1:
            continue
        part = parts[hits[0]]
        if (host.geom.contains_properly(part.geom) and part.geom.area < .85 * host.geom.area
                and (layers.parse_length(part.tags.get("height")) or 0) > height):
            missing.append(host)
    return kept + missing


def surroundings(fetcher, bbox, projection, records, features):
    """Optional supplementary query. No staff doors, emergency routes or private POIs."""
    hosts = [rec for rec in records if rec["architecture"].kind == "hospital" and not rec["skip"]]
    if not hosts:
        return
    query = MAIN_QUERY.format(**dict(zip("swne", (f"{n:.6f}" for n in bbox))))
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, osm._complete) is None:
            return
        data = json.loads(fetcher.post_form(osm.OVERPASS_URLS, {"data": query}, cache_key=key,
                                            rounds=1, timeout=20., check=osm._complete))
    except (FetchError, ValueError, AttributeError):
        return
    tree = STRtree([rec["poly"].exterior for rec in hosts])
    for obj in data.get("elements", []):
        tags = obj.get("tags", {})
        if (obj.get("type") != "node" or "lat" not in obj or "lon" not in obj
                or tags.get("access") not in (None, "public", "yes")
                or tags.get("level", "0") != "0" or tags.get("indoor")):
            continue
        if tags.get("entrance") == "main":
            kind, reach = "entry", .22
        elif tags.get("man_made") == "flagpole":
            kind, reach = "pole", 42.
        else:
            continue
        point = Point(*projection.to_local(obj["lat"], obj["lon"]))
        hits = tree.query_nearest(point, max_distance=reach)
        if len(hits) == 1:
            hosts[hits[0]].setdefault("public_exterior", []).append((kind, point))
    for f in features:
        if f.tags.get("amenity") == "fountain" and f.geom.geom_type == "Polygon":
            hits = tree.query_nearest(f.geom.centroid, max_distance=45.)
            if len(hits) == 1:
                hosts[hits[0]].setdefault("public_exterior", []).append(("basin", f.geom))


def public_details(p, rec, ref, top, blind, ground):
    for kind, geom in rec.get("public_exterior", []):
        mid = np.array(geom.centroid.coords[0])
        z = float(ground(*mid))
        if kind == "pole":
            layers.add_cylinder(p.trim, mid, .085, z, z + 14, iconic.STEEL)
            p.count("mapped_flagpoles")
        elif kind == "basin":
            # Retain mapped shape. A thin lining and rim avoid a dark, empty water polygon.
            if not 2 < geom.area < 300:
                continue
            for a, b, u, n, length in civic.faces(geom):
                layers.add_oriented_box(p.trim, (a + b) / 2, u, length / 2 + .03, .12,
                                        z - .15, z + .3, iconic.STONE)
            verts, idx = layers.triangulate(geom)
            if len(idx):
                p.trim.add(np.column_stack([verts, np.full(len(verts), z + .23)]),
                           layers.UP, idx, None, [.035, .24, .44])
            p.count("mapped_fountains")
        elif top - ref > 3 and not rec["feat"].tags.get("mapgen:canopy:public"):
            # A node often splits a straight wall. A corner with two possible normals is ambiguous.
            ring = rec["poly"].exterior
            s = ring.project(geom)
            a, b = [np.array(ring.interpolate((s + delta) % ring.length).coords[0]) for delta in (-1.6, 1.6)]
            if np.linalg.norm(b - a) < 3.14 or (blind and blind(a, b)):
                continue
            u = (b - a) / np.linalg.norm(b - a)
            if not ring.is_ccw:
                u = -u
            n = np.array([u[1], -u[0]])
            mid += n * .18
            layers.add_oriented_box(p.trim, mid, u, 1.55, .13, min(ref, z), ref + 2.96, iconic.STEEL)
            for side in (-1, 1):
                panel(p.glass, mid + n * .14 + side * .71 * u, u, 1.35, min(ref, z), ref + 2.65, GLASS)
                panel(p.trim, mid + n * .15 + side * .71 * u, u, 1.35, ref + 1.16, ref + 1.23, WHITE)
            p.count("mapped_main_doors")


GLASS = [.064, .13, .175]
WHITE = [.78, .8, .79]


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
            if n @ normal < .99 or abs(length - float(spec["span"])) > .1 * length:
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
        if not isinstance(spec.get("sources"), list) or not spec["sources"] or not all(
            isinstance(credit, str) and credit.strip() for credit in spec["sources"]
        ):
            return None
        ratios = spec.get("ratios", {})
        if not isinstance(ratios, dict) or any(not isinstance(v, (float, int)) or not 0 < v <= 3 for v in ratios.values()):
            return None
        for name, dim in (("stairs", "tower"), ("membrane", "sail"), ("loggia", "recess"),
                          ("crown", "nameplate"), ("glazing", "cylinder")):
            if name in spec["patches"] and dim not in ratios:
                return None
        if not isinstance(spec.get("openings", 0), int):
            return None
        return spec, candidates[0], atlas
    except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError):
        return None


def patch(mesh, index, mid, u, width, low, high):
    a, b = mid - u * width / 2, mid + u * width / 2
    x, y = (index % 2) / 2, (index // 2) / 4
    mesh.add([[*a, low], [*b, low], [*b, high], [*a, high]], [u[1], -u[0], 0],
             [0, 1, 2, 0, 2, 3], [(x+.003,y+.247), (x+.497,y+.247), (x+.497,y+.003), (x+.003,y+.003)])


def reconstruct(p, match, poly, ref, top, blind):
    """Combine surveyed fragments on the matched plane. Distances in the facade frame are estimates."""
    spec, (a, b, u, n, length), atlas = match
    if blind and blind(a, b):
        return None
    parts = spec["patches"]
    ratios = spec["ratios"]
    texture = MeshBuilder()
    centre = (a + b) / 2
    height = top - ref
    if height < 5:
        return None

    def bar(x, y, width, depth, z, h, color=WHITE):
        layers.add_oriented_box(p.trim, centre + u * x + n * y, u, width / 2, depth / 2,
                                ref + z, ref + z + h, color, bottom=True)

    def image(name, x, y, width, lo, hi):
        patch(texture, parts[name], centre + u*x + n*y, u, width, ref + lo, ref + hi)

    def post(x, y, r, z0, z1, color=iconic.STEEL):
        layers.add_cylinder(p.trim, centre + u*x + n*y, r, ref + z0, ref + z1, color, 16)

    if {"inscription", "hall", "stairs"} <= parts.keys():
        image("hall", 0, .05, length, height*.24, height)
        image("inscription", 0, .075, length*.99, height*.731, height*.824)
        panel(p.glass, centre + n*.06, u, length*.98, ref, ref + height*.24, GLASS)
        for x in np.linspace(-length*.48, length*.48, 15):
            bar(x, .095, .085, .08, 0, height*.24, iconic.STEEL)
        # The two vertical circulation bays flank the surveyed central span.
        for sign in [-1, 1]:
            bay = length*ratios["tower"]
            x = sign * (length+bay)/2
            bar(x, .45, bay, 1.45, 0, height+1, [.155, .205, .27])
            bar(x, .45, bay+.24, 1.62, height+.95, .16, iconic.STEEL)
            image("stairs", x, 1.21, 2.65, .5, height-.6)
            for shift in [-1.41, 1.41]:
                bar(x + shift, 1.23, .13, .12, .45, height - 1)
        for level in [.23, .84, .98]:
            bar(0, .16, length, .35, height*level, .23, [.18,.23,.29])
        p.count("surveyed_stair_bays", 2)

    if "membrane" in parts:
        # Sewn tensile strips sag between paired front supports and the facade.
        w, depth, z = min(length*ratios["sail"], 28.), 8., min(5., height*.3)
        for x in [-w*.42, w*.42]:
            post(x, depth, .085, 0, z + .35, [.76, .49, .07])
        for i in range(12):
            def point(k, d):
                return [*(centre + u * (k/12-.5)*w + n*d),
                        ref + z + .35*(k % 2) - .5*math.sin(d/depth*math.pi)]
            for j in range(4):
                d, e = j*depth/4, (j+1)*depth/4
                iconic.quad(p.trim, [point(i,d), point(i+1,d), point(i+1,e), point(i,e)],
                            [.74,.72,.65] if i % 2 else WHITE, both=True)
        p.count("surveyed_membranes")

    if {"pier", "crown", "loggia"} <= parts.keys():
        # Project the complete long front onto its fitted axis, including small OSM steps.
        ring = np.asarray(poly.exterior.coords) - centre
        xs = ring @ u
        width = float(np.ptp(xs))
        if width > 150 or width > length*3:
            return None
        centre = centre + u*(xs.max()+xs.min())/2
        floors = max(2, min(36, round(height/3.6)))
        pitch = height/floors
        repeats = max(2, min(10, round(width*.68 / (max(1, spec.get("openings", 4)) * 1.85))))
        module = width*.68/repeats
        for j in range(2, floors):
            for sign in (-1, 1):
                x = width * .375 * sign
                image("loggia", x, 1.47, width*ratios["recess"], j*pitch, (j+1)*pitch)
                bar(x, 1.81, width*ratios["recess"]+.24, .83, j*pitch, .16)
                bar(x, 2.19, width*ratios["recess"], .08, j*pitch+.98, .08, iconic.STEEL)
            for k in range(repeats):
                image("pier", module*(k-(repeats-1)/2), 1.46, module, j*pitch, (j+1)*pitch)
            for sign in (-1, 1):
                image("pier", width*.45*sign, 1.48, width*.1, j*pitch, (j+1)*pitch)
        for x in [-.403, -.346, -.115, .115, .346, .403]:
            bar(x*width, 1.66, .71, .85, pitch*2, height-2*pitch)
        bar(0, 1.5, width*.99, .6, height-.22, .34)
        image("crown", 0, 1.52, width*ratios["nameplate"], height-.2, height+6.7)
        bar(0, .7, width*ratios["nameplate"], 1.5, height, 6.6, [.61,.58,.51])
        p.count("surveyed_loggias", 2*(floors-2))

    if {"corner", "glazing", "clay"} <= parts.keys():
        # The glass screen and cylinder lie on the chamfer, with a curved canopy over its left end.
        r = min(4., .5*ratios["cylinder"]*length)
        x = length*.029
        terracotta = [.36, .11, .064]
        post(x, .55, r, 0, height+.28, terracotta)
        for z in np.arange(.4, height, 1.25):
            post(x, .55, r+.02, z, z+.055, [.19,.055,.034])
        image("glazing", .29*length, .21, .414*length, height*.13, height-.2)
        for k in range(5):
            bar(length*(.095+.10*k), .34, .085, .32, height*.13, .87*height, iconic.STEEL)
        for z in np.linspace(.13*height,height,11):
            bar(length*.29, .31, length*.42, .19, z, .085, iconic.STEEL)
        bar(.29*length, .46, .43*length, 1., height*.124, .21)
        panel(p.glass, centre + .29*length*u + n*.07, u, .41*length, ref, ref+height*.12, GLASS)
        for k in range(3):
            image("clay", (-.42+.16*k)*length, .11, .16*length, 0, .43*height)
        # Top of a quarter barrel over the glazed hall. Keep its feet on the mapped edge.
        lo, hi = -.5*length, x-r*.75
        panel(p.glass, centre + u*(lo+hi)/2+n*.14, u, hi-lo, ref+height*.43, top, GLASS)
        for i in range(12):
            def curve(k, t):
                return [*(centre + u*k + n*(.25 + 2.1*math.sin(t*math.pi))),
                        ref+height*(.43+.57*t)+.35*t]
            t, v = i/12, (i+1)/12
            iconic.quad(p.glass, [curve(lo,t),curve(hi,t),curve(hi,v),curve(lo,v)],
                        [.095+.17*t,.20+.18*t,.235+.2*t], both=True)
            bar((lo+hi)/2, .35 + 2.1*math.sin(t*math.pi), hi-lo, .28, height*(.43+.57*t)+.35*t,
                .115, iconic.STEEL)
            for k in np.linspace(lo, hi, 8):
                iconic.quad(p.trim, [curve(k-.09,t),curve(k+.09,t),curve(k+.09,v),curve(k-.09,v)],
                            WHITE, both=True)
        # The inscription wraps onto the adjoining wall at the observed corner.
        for start, end, axis, out, span in civic.faces(poly):
            if np.linalg.norm(start-b) < .1 and span > 8 and not (blind and blind(start,end)):
                patch(texture, parts["corner"], start + axis*3.4 + out*.14, axis, 6.8, top-10, top)
                for i in range(7):
                    layers.add_oriented_box(p.trim, (start+end)/2+out*.15, axis, span/2, .14,
                                            ref+i*height/7, ref+i*height/7+.16, terracotta)
        p.count("surveyed_curved_screen")
    if texture.empty:
        return None
    return texture, atlas


def prepare(fetcher, bbox, projection, records, features, library):
    surroundings(fetcher, bbox, projection, records, features)
    for rec in records:
        if rec["architecture"].kind != "hospital" or rec["skip"]:
            continue
        f = rec["feat"]
        match = observation(f, rec["poly"], projection, library)
        if match:
            rec["hospital_survey"] = match
            ratios = match[0]["ratios"]
            # A front-on photograph with a known mapped span gives an estimated facade height.
            if not f.tags.get("height") and "floor" in ratios and "height" in ratios:
                estimate = match[1][4] * ratios["height"]
                if 3 <= estimate <= 100 and .5 < estimate / max(1, rec["height"]) < 2.5:
                    rec["height"] = estimate
