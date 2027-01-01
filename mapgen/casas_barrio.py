"""Frente de vivienda, desde la pared hasta la acera. Todo lo añadido es estimado."""
from collections import Counter
from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw
import shapely
from shapely.geometry import LineString, Point

from . import casas, frontyards, groundfloor, layers
from .gltf import MeshBuilder


def atlas():
    """Acabados propios. Una textura para el barrio y un solo material de detalle."""
    rng = np.random.default_rng(328)
    im = Image.new("RGB", (1024, 1024), "white")
    draw = ImageDraw.Draw(im)
    # Ladrillo trabado, tendeles claros. La mitad derecha es revoque.
    draw.rectangle((0, 0, 511, 511), fill=(188, 157, 132))
    for r in range(64):
        for x in range(-12 * (r % 2), 512, 24):
            tint = rng.integers(-23, 24)
            draw.rectangle((x, r * 8, min(x + 22, 511), r * 8 + 6),
                           fill=tuple(int(v + tint) for v in (171, 88, 57)))
    for i in range(4):
        x = i * 256
        # Ventanas con carpintería y cortinas, vidrios con reflexión de cielo.
        draw.rectangle((x, 512, x + 255, 767), fill="#302923")
        draw.rectangle((x + 5, 517, x + 250, 762), fill="#e4dcc8")
        for y in range(526, 754):
            light = int(45 * ((754 - y) / 228) ** 2)
            draw.line((x + 14, y, x + 241, y), fill=(29 + light, 40 + light, 46 + light))
        if i % 2:
            for y in range(528, 675 + 18 * i, 7):
                draw.rectangle((x + 14, y, x + 241, y + 4), fill="#aca695")
        else:
            for d in range(0, 44, 3):
                v = int(131 + 20 * np.sin(d / 2))
                for start in (14 + d, 241 - d):
                    draw.line((x + start, 528, x + start, 754), fill=(v, v - 8, v - 19), width=3)
        for u in ([128] if i < 2 else [86, 170]):
            draw.rectangle((x + u - 4, 525, x + u + 4, 755), fill="#dedbd1")
        draw.rectangle((x + 12, 595, x + 243, 603), fill="#efeee5")
        # Puerta con cuarterones, montante vidriado y herrajes.
        colour = ("#20544e", "#6a2620", "#273341", "#805336")[i]
        draw.rectangle((x, 768, x + 255, 1023), fill="#222222")
        draw.rectangle((x + 7, 771, x + 248, 1021), fill="#eee2cd")
        draw.rectangle((x + 21, 777, x + 234, 803), fill="#4d6164")
        draw.rectangle((x + 21, 811, x + 234, 1019), fill=colour)
        for u in (40, 139):
            for v in (823, 922):
                draw.rectangle((x + u, v, x + u + 75, v + 82), outline="#181b1c", width=4)
                draw.line((x + u + 4, v + 79, x + u + 71, v + 79), fill="#b99971", width=2)
        draw.rectangle((x + 81, 908, x + 174, 914), fill="#c6aa71")
        draw.ellipse((x + 206, 910, x + 222, 918), fill="#ffda86")
    pixels = np.asarray(im, dtype=float) + rng.normal(0, 6, (1024, 1024, 1))
    pixels[:20, 520:544] = 255  # blanco para sólidos con color de vértice
    result = BytesIO()
    Image.fromarray(np.clip(pixels, 0, 255).astype("uint8")).save(result, "JPEG", quality=92)
    return result.getvalue()


@dataclass
class Front:
    centre: np.ndarray
    axis: np.ndarray
    out: np.ndarray
    width: float
    reach: float


def frontage(poly, roads, obstacles, lot):
    """Escoger un tramo continuo que vea la calle sin atravesar otra casa."""
    if not len(roads):
        return None
    choices = []
    gate = next((s.centroid for s, k in lot.gates if k == "walk"), None) if lot else None
    for a, b, _ in groundfloor.facing_walls(poly.simplify(0.12), None, []):
        width = np.linalg.norm(b - a)
        if width < 3 or width > 23:
            continue
        axis = (b - a) / width
        out = np.array([axis[1], -axis[0]])
        centre = (a + b) / 2
        ray = LineString([centre + out * .1, centre + out * 31])
        for j in roads.query(ray, predicate="intersects"):
            distance = Point(centre).distance(ray.intersection(roads.geometries[j]))
            if distance < 2.6:
                continue
            sight = LineString([centre + out * .1, centre + out * distance])
            if len(obstacles.query(sight, predicate="intersects")) or poly.intersects(sight):
                continue
            score = distance - min(width, 10) * .27
            if gate:
                score += gate.distance(sight)
            choices.append((score, Front(centre, axis, out, width, distance)))
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


def access(front, lot, uid, width):
    """Alinear el umbral y unirlo al portón sin pavimentar fuera del lote."""
    half = front.width / 2
    edge = half - width / 2 - .22
    door = edge * (1 if uid % 2 else -1)
    if not lot:
        return door, None
    gates = {kind: line.centroid for line, kind in lot.gates}
    walk, car = gates.get("walk"), gates.get("car")
    if walk:
        door = np.clip((np.array(walk.coords[0]) - front.centre) @ front.axis, -edge, edge)
    if car:
        lane = (np.array(car.coords[0]) - front.centre) @ front.axis
        if abs(lane - door) < 1.95:
            door = -edge if lane > 0 else edge
    if walk is None and lot.style == "none" and lot.front:
        edge_line = min(lot.front, key=lambda p: p.distance(Point(front.centre + door * front.axis)))
        walk = edge_line.interpolate(edge_line.project(Point(front.centre + door * front.axis)))
    if walk:
        end = front.centre + door * front.axis
        route = LineString([walk.coords[0], end + front.out * .6, end])
        strip = route.buffer(.57, cap_style="flat").intersection(lot.yard)
        lot.paving = strip if lot.paving is None else lot.paving.union(strip)
        lot.shrubs = [s for s in lot.shrubs if Point(*s[:2]).distance(lot.paving) > s[2]]
    return door, car


class Elevation:
    def __init__(self, mesh, front, ref):
        self.mesh, self.f, self.z = mesh, front, ref

    def at(self, x, d):
        return self.f.centre + self.f.axis * x + self.f.out * d

    def box(self, x, d, w, depth, bottom, top, colour):
        layers.add_oriented_box(self.mesh, self.at(x, d), self.f.axis, w / 2, depth / 2,
                                self.z + bottom, self.z + top, colour, bottom > .2)

    def panel(self, x, d, w, lo, hi, tint, uv):
        a, b = self.at(x - w / 2, d), self.at(x + w / 2, d)
        u, v, end, bottom = np.array(uv) / 1024
        self.mesh.add([[*a, self.z + lo], [*b, self.z + lo], [*b, self.z + hi], [*a, self.z + hi]],
                      [*self.f.out, 0], [0, 1, 2, 0, 2, 3], [(u, bottom), (end, bottom), (end, v), (u, v)], tint)

    def facade(self, height, levels, door, uid, colour, brick, garage):
        w = self.f.width
        cream = (.91, .83, .68)
        pitch = height / levels
        u = 4 if brick else 518
        # El atlas de ladrillo cubre 5,12 m. Dividir las fachadas largas.
        count = max(1, round(w / 5.12))
        for i in range(count):
            self.panel((i + .5) * w / count - w / 2, .049, w / count, -.42, height, colour,
                       (u, 4, u + 500, 506))
        self.box(0, .07, w, .07, -.32, .27, colour * .42)
        self.box(0, .12, w, .26, height - .16, height, cream)
        self.box(0, .215, w, .11, height - .09, height + .02, (.16, .13, .115))
        self.panel(door, .119, 1.12, .12, 2.28, (1, 1, 1), (uid % 4 * 256 + 3, 770, uid % 4 * 256 + 253, 1021))
        self.box(door, .21, 1.31, .43, -.26, .13, (.38, .32, .26))
        self.box(door, .14, 1.36, .24, 2.27, 2.39, cream)
        if brick:
            # Arco de descarga del dintel en las hileras.
            for i in range(10):
                angles = np.array([i, i + 1, i + 1, i]) * np.pi / 10
                r = np.array([.53, .53, .68, .68])
                pts = [[*self.at(door + radius * np.cos(a), .10), self.z + 2.28 + radius * .49 * np.sin(a)]
                       for a, radius in zip(angles, r)]
                self.mesh.add(pts, [*self.f.out, 0], [0, 2, 1, 0, 3, 2], colors=cream)
        for floor in range(levels):
            rooms = [(-w/2, w/2)]
            if floor == 0:
                for x, span in [(door, .72)] + ([(garage, 1.44)] if garage is not None else []):
                    rooms = [pair for a, b in rooms for pair in ((a, min(b, x-span)), (max(a, x+span), b)) if pair[1]-pair[0] > 1.05]
            for a, b in rooms:
                bays = max(1, round((b - a) / (2.35 if brick else 3.1)))
                spacing = (b - a) / bays
                for j in range(bays):
                    x = a + (j + .5) * spacing
                    wide = min(1.45 if brick else 2.1, spacing * .7)
                    lo, hi = floor * pitch + .76, floor * pitch + min(pitch - .32, 2.29)
                    variant = (uid + floor + j) % 4 * 256
                    self.panel(x, .079, wide, lo, hi, (1, 1, 1), (variant+2, 514, variant+254, 765))
                    self.box(x, .135, wide + .16, .22, lo - .09, lo, cream)
                    self.box(x, .09, wide + .16, .13, hi, hi + .105, cream)
        if garage is not None:
            self.box(garage, .09, 2.61, .12, -.03, 2.3, (.26, .21, .16))
            for z in np.arange(.27, 2.3, .31):
                self.panel(garage, .16, 2.56, z, z+.022, (.065, .045, .04), (528, 8, 535, 13))

    def porch(self, door, height, levels, depth, veranda, uid):
        timber = (.2, .105, .045) if uid % 2 else (.64, .61, .49)
        rail = (.045, .066, .063)
        width = self.f.width - .18 if veranda else min(2.4, self.f.width - .18)
        centre = 0 if veranda else np.clip(door, (width-self.f.width)/2+.08, (self.f.width-width)/2-.08)
        top = height - .2 if veranda else min(height - .18, 2.62)
        self.box(centre, depth/2, width, depth, -.26, .115, (.5, .41, .31))
        self.box(centre, depth/2, width, depth + .15, top-.10, top, rail)
        self.box(centre, depth, width, .13, top-.23, top-.1, timber)
        for sign in (-1, 1):
            x = centre + sign * (width/2-.095)
            self.box(x, depth-.12, .115, .115, .11, top-.1, timber)
            self.box(x, depth-.12, .19, .19, .11, .51, timber)
            self.box(x, depth-.12, .22, .22, top-.35, top-.2, timber)
        if veranda:
            deck = height / levels
            self.box(centre, depth/2, width, depth, deck-.16, deck, timber)
            for z in (deck+.11, deck+.84, deck+.98):
                self.box(centre, depth-.08, width, .072, z, z+.055, rail)
            for x in np.arange(-width/2+.13, width/2, .13):
                self.panel(x, depth-.08, .035, deck, deck+1, rail, (528, 8, 535, 13))
                self.panel(x, depth-.08, .065, deck+.68, deck+.8, rail, (528, 8, 535, 13))


def build(records, features, lots, tile_of, region, carriage, area):
    """Solo mallas cercanas. La fachada original queda disponible para el LOD lejano."""
    roads = shapely.STRtree([f.geom for f in features if f.kind == "road" and f.tags.get("highway") in casas.STREETS
                             and f.tags.get("tunnel") in (None, "no") and f.tags.get("bridge") in (None, "no")])
    obstacles = shapely.STRtree([r["poly"] for r in records if r["min_height"] <= 0])
    parcels = {id(lot.house): lot for lot in lots}
    meshes, stats, planting = {}, Counter(), []
    for r in records:
        if "house_finish" not in r or r.get("skip") or r.get("shopfront") or r.get("landmark"):
            continue
        poly, feat = r["poly"], r["feat"]
        if not area.covers(poly.centroid) or r["min_height"] > 0 or not poly.equals(feat.geom) and poly.area < .95 * feat.geom.area:
            continue
        lot = parcels.get(id(poly))
        front = frontage(poly, roads, obstacles, lot)
        if not front:
            continue
        uid = feat.osm_id
        height = r["top"] - r["rise"] - r["ref"]
        if height < 2.48 or height > 10:
            continue
        levels = round(layers.parse_length(feat.tags.get("building:levels")) or height / 2.85)
        levels = max(1, min(3, levels, int(height / 2.45)))
        mesh = meshes.setdefault(tile_of(*front.centre), MeshBuilder())
        face = Elevation(mesh, front, r["ref"])
        door, car = access(front, lot, uid, 1.14)
        garage = None
        if car and front.width > 5:
            x = (np.array(car.coords[0]) - front.centre) @ front.axis
            if abs(x) < front.width/2 and abs(x - door) > 2.3:
                garage = np.clip(x, -front.width/2 + 1.38, front.width/2 - 1.38)
                stats["house_car_entries"] += 1
        joined = r["house_row"] or feat.tags.get("building") in ("terrace", "semidetached_house")
        material = feat.tags.get("building:material") or feat.tags.get("building:facade:material")
        brick = material == "brick" or (not material and joined and region == "europe" and uid % 5 != 0
                                         and r.get("colour_source") not in ("osm", "fotos de calle"))
        tint = np.full(3, .73 + .26 * (uid % 7) / 6) if brick and r.get("colour_source") not in ("osm", "fotos de calle") else r["house_finish"]
        face.facade(height, levels, door, uid, np.array(tint), brick, garage)
        stats["house_fronts_estimated"] += 1
        # Los porches y balcones siempre quedan antes del borde de calzada.
        clearance = lot.setback if lot else 0
        if carriage is not None and not carriage.is_empty:
            clearance = min(clearance, Point(front.centre).distance(carriage) - 1.6) if lot else 0
        veranda = joined and region == "oceania" and levels == 2 and front.width < 8
        depth = min(1.48, clearance - .45)
        if depth > .7 and garage is None and feat.tags.get("porch") != "no":
            width = front.width - .18 if veranda else min(2.4, front.width - .18)
            x = 0 if veranda else np.clip(door, -(front.width-width)/2+.08, (front.width-width)/2-.08)
            span = LineString([face.at(x-width/2, depth/2+.05), face.at(x+width/2, depth/2+.05)])
            footprint = span.buffer(depth/2, cap_style="flat")
            if not len(obstacles.query(footprint, predicate="intersects")) and lot.cell.buffer(.05).covers(footprint):
                face.porch(door, height, levels, depth, veranda, uid)
                stats["house_verandas" if veranda else "house_porches"] += 1
        if lot and lot.yard.area > 19:
            garden = lot.yard.buffer(-1.05).difference(poly.buffer(2.2))
            if lot.paving is not None:
                garden = garden.difference(lot.paving.buffer(.8))
            if garden.area > 3:
                point = garden.representative_point()
                if area.contains(point):
                    planting.append((point.x, point.y, {"height": str(3.7 + uid % 4 * .68)}, "garden", None, uid))
    for mesh in meshes.values():
        # Las cajas de molduras no traen UV. Muestrear el blanco del atlas.
        for uv in mesh._uv:
            if not uv.any():
                uv[:] = (532/1024, 9/1024)
    return meshes, stats, planting
