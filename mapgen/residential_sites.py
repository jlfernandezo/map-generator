"""Planta libre y accesos de conjuntos residenciales. Coordenadas locales ENU."""
import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points

from . import frontyards, layers, residential


def separate_wings(records):
    """Las alas bajas de una planta libre no deben extruirse hasta la azotea."""
    parts = [r["poly"] for r in records if r["feat"].kind == "building_part"
             and not r["skip"] and not r["min_height"] and r["height"] < 9]
    if not parts:
        return
    tree = shapely.STRtree(parts)
    for r in records:
        tags, poly = r["feat"].tags, r["poly"]
        if not (tags.get("mapgen:pilotis") and residential.eligible(tags) and r["height"] >= 12):
            continue
        for i in tree.query(poly, predicate="covers"):
            part = parts[i]
            if part.boundary.intersection(poly.boundary).length < .55 * part.length:
                continue
            reduced = poly.difference(part)
            if reduced.geom_type == "Polygon" and reduced.area >= .8 * poly.area:
                poly = reduced
        r["poly"] = poly


def _skin(mesh, lower, upper, colour):
    for i in range(len(lower)):
        j = (i + 1) % len(lower)
        a, b, c, d = lower[i], lower[j], upper[j], upper[i]
        normal = np.cross(b - a, d - a)
        mesh.add([a, b, c, d], normal / np.linalg.norm(normal), [0, 1, 2, 0, 2, 3], colors=colour)


def _ring(c, axis, side, w, d, z):
    return np.array([[*(c + axis * i * w + side * j * d), z] for i, j in ((-1,-1),(1,-1),(1,1),(-1,1))])


def undercroft(mesh, poly, tags, bottom, top, ground, colour):
    """Pares de soportes ensanchados, travesaños y núcleo. Conservar en LOD lejano."""
    c, axis, _, half, depth = layers._rectangle_axes(poly)
    side = np.array([-axis[1], axis[0]])
    spacing = layers.parse_length(tags.get("mapgen:pier_spacing"))
    spacing = spacing if spacing and 4 <= spacing <= 12 else 7
    count = min(32, max(3, round(2 * half / spacing)))
    concrete = np.asarray(colour) * .8
    verts, idx = layers.triangulate(poly)
    mesh.add(np.column_stack([verts, np.full(len(verts), top)]), -layers.UP,
             idx.reshape(-1, 3)[:, ::-1].ravel(), colors=concrete * .7)
    wide = top - bottom >= 4
    made = 0
    for x in np.linspace(-half + 2.2, half - 2.2, count):
        centre = c + x * axis
        if not poly.covers(Polygon(_ring(centre, axis, side, .55, depth * .82, 0)[:, :2])):
            continue
        layers.add_oriented_box(mesh, centre, axis, .54, depth * .82, top - .45, top, concrete, True)
        for sign in (-1, 1):
            p = centre + side * sign * depth * .52
            z = min(top - 1, float(ground(*p)) - .35)
            a = _ring(p, axis, side, .32, .94 if wide else .36, z)
            b = _ring(p, axis, side, .46, 2.1 if wide else .6, top - .45)
            _skin(mesh, a, b, concrete)
            made += 1
    return made


def roof(mesh, poly, tags, top, colour):
    """Chimeneas troncocónicas y sala abovedada, solo bajo indicación explícita."""
    if tags.get("mapgen:roof_stacks") not in ("1", "2"):
        return False
    c, axis, _, half, depth = layers._rectangle_axes(poly)
    if half < 32 or depth < 7 or not poly.covers(Point(c).buffer(6)):
        return False
    axis = axis if axis[1] >= 0 else -axis
    side = np.array([-axis[1], axis[0]])
    for i, x in enumerate((-.27, .56)[:int(tags["mapgen:roof_stacks"])]):
        p = c + axis * half * x
        if not poly.covers(Point(p).buffer(4.2)):
            continue
        angles = np.arange(16) * np.pi / 8
        ring = np.outer(np.cos(angles), axis) + np.outer(np.sin(angles), side)
        low = np.column_stack([p + ring * 2.25, np.full(16, top)])
        high = np.column_stack([p + ring * 4, top + 8 - i * 2 + .9 * np.cos(angles)])
        _skin(mesh, low, high, colour)
        mesh.add(high, layers.UP, [[0,j,j+1] for j in range(1,15)], colors=np.asarray(colour) * .23)
    p = c + axis * half * .16
    if poly.covers(Polygon(_ring(p, axis, side, 10, 5, 0)[:, :2])):
        layers.add_oriented_box(mesh, p, axis, 10, 5, top, top + 2, colour)
        angles = np.linspace(0, np.pi, 11)
        arc = np.column_stack([p + np.outer(np.cos(angles)*5, side), top + 2 + np.sin(angles)*3])
        lo, hi = arc - np.r_[axis*10,0], arc + np.r_[axis*10,0]
        for j in range(10):
            n = np.cross(lo[j+1]-lo[j], hi[j]-lo[j])
            mesh.add([lo[j],lo[j+1],hi[j+1],hi[j]], n/np.linalg.norm(n), [0,1,2,0,2,3], colors=colour)
        for verts, norm in ((hi, axis), (lo[::-1], -axis)):
            mesh.add(verts, [*norm,0], [[0,j,j+1] for j in range(1,10)], colors=colour)
    return True


class Sites:
    def __init__(self, features, osm, proj, footprints):
        self.footprints = footprints
        self.doors = shapely.STRtree([Point(proj.to_local(n["lat"], n["lon"])) for n in osm.get("elements", [])
                                      if n.get("type") == "node" and n.get("tags", {}).get("entrance") in
                                      ("yes", "main", "staircase") and "lat" in n and "lon" in n])
        self.paths = shapely.STRtree([f.geom for f in features if f.kind == "road" and
                                     f.tags.get("highway") in ("path", "footway", "pedestrian", "steps")])
        self.obstacles = shapely.STRtree([f.geom.buffer(2.6 if f.kind == "road" else .35) for f in features
                                         if f.kind in ("water", "barrier", "rail") or f.tags.get("amenity") == "parking" or
                                         (f.kind == "road" and f.tags.get("highway") not in
                                          ("footway", "pedestrian", "path", "steps"))])

    def entrance(self, poly, raised):
        # Un acceso en un ala o vestíbulo adosado se proyecta hacia el núcleo.
        reach = 10 if raised else .7
        sources = []
        for tree, radius in ((self.doors, reach), (self.paths, 9)):
            for i in tree.query(poly.exterior, predicate="dwithin", distance=radius):
                target = tree.geometries[i]
                for a, b in zip(poly.exterior.coords, list(poly.exterior.coords)[1:]):
                    edge = LineString([a, b])
                    if edge.length < 5:
                        continue
                    u = (np.array(b) - a) / edge.length
                    out = np.array([u[1], -u[0]])
                    if not poly.exterior.is_ccw:
                        out, u = -out, -u
                    line = LineString([edge.interpolate(2.35), edge.interpolate(edge.length - 2.35)])
                    start, end = nearest_points(line, target)
                    distance = start.distance(end)
                    if distance > radius or (np.array(end.coords[0])-start.coords[0]) @ out < -.2:
                        continue
                    if tree is self.paths and distance < .1 and target.length > 2:
                        end = max((Point(target.coords[k]) for k in (0,-1)),
                                  key=lambda p: (np.array(p.coords[0])-start.coords[0]) @ out)
                        if (np.array(end.coords[0])-start.coords[0]) @ out < .3:
                            continue
                    sources.append((distance, -edge.length, start.coords[0], u, out, target, tree is self.doors))
            if sources:
                break
        return min(sources, key=lambda item: item[:3]) if sources else None

    def build(self, number, poly, mesh, ground, ceiling, raised, stats):
        found = self.entrance(poly, raised)
        if not found:
            return
        distance, _, xy, u, out, target, mapped = found
        p = np.array(xy)
        z = float(ground(*p))
        h = min(ceiling - z - .15, 4.7)
        if h < 2.35:
            return

        def clear(area):
            return (not len(self.obstacles.query(area, predicate="intersects")) and
                    all(int(i) == number for i in self.footprints.query(area, predicate="intersects")))

        if not raised and not clear(Point(p + out * .25).buffer(.2)):
            return
        key = "residential_mapped_access" if mapped else "residential_inferred_access"
        stats[key] = stats.get(key, 0) + 1
        frame, glass, stone = (.09,.105,.11), (.095,.19,.23), (.56,.52,.43)

        def block(x, y, w, d, lo, hi, col, bottom=False):
            layers.add_oriented_box(mesh, p + x*u + y*out, u, w/2, d/2, z+lo, z+hi, col, bottom)

        if raised:
            block(0, -3.2, 9, 6.4, -.8, h + .14, glass)
            block(0, -4.5, 7.2, 3.5, -.8, ceiling-z, stone)
        block(0, .06, 4.4, .18, -.22, h, glass)
        for x in np.linspace(-2.2, 2.2, 7):
            block(x, .18, .065, .11, -.1, h, frame)
        for y in (.14, 2.12, h-.08):
            block(0, .18, 4.5, .12, y, y+.065, frame)
        for x in (-.13,.13):
            block(x, .26, .045, .06, .78, 1.37, stone)
        if clear(Polygon(_ring(p + out*1.3, u, out, 3, 1.24, 0)[:, :2])):
            block(0, 1.25, 6, 2.65, h-.19, h, stone, True)
            block(0, 2.57, 6, .06, h-.22, h-.14, frame)
            for x in (-2.7,2.7):
                block(x, 2.25, .12, .12, -.45, h, frame)
        if not mapped and distance > .65:
            q = np.array(nearest_points(Point(p), target)[1].coords[0])
            v = (q-p) / distance
            if v @ out > .5 and clear(LineString([p,q]).buffer(.82)):
                side = np.array([-v[1],v[0]]) * .8
                for j in range(int(np.ceil(distance))):
                    a, b = p + v*j, p + v*min(j+1,distance)
                    corners = [a-side,b-side,b+side,a+side]
                    mesh.add([[*pt, float(ground(*pt))+.075] for pt in corners], layers.UP,
                             [0,1,2,0,2,3], colors=stone)
                stats["residential_walks"] = stats.get("residential_walks", 0) + 1
        for sign in (-1,1):
            centre = p + sign*u*4.5 + out*1.15
            area = Point(centre).buffer(1.55)
            if not clear(area) or len(self.paths.query(area, predicate="intersects")) or poly.contains(Point(centre)):
                continue
            base = float(ground(*centre)) - z
            block(sign*4.5, 1, 2.8, .92, base-.24, base+.53, stone)
            block(sign*4.5, 1.67, 2.6, .5, base+.39, base+.48, (.34,.16,.065), True)
            for j in range(5):
                loc = centre + u*(j-2)*.49 - out*.17
                frontyards._shrub(mesh, *loc, base+z+.51, .42, .48+.15*(j%2), (.11,.24,.052))
            stats["residential_planters"] = stats.get("residential_planters", 0) + 1
