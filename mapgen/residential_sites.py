"""Planta libre y accesos de conjuntos residenciales. Coordenadas locales ENU."""

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points
from shapely.geometry.polygon import orient

from . import frontyards, layers, residential


def separate_wings(records):
    """Las alas bajas de una planta libre no deben extruirse hasta la azotea."""
    parts = [
        r["poly"]
        for r in records
        if r["feat"].kind == "building_part" and not r["skip"] and not r["min_height"] and r["height"] < 9
    ]
    if not parts:
        return
    tree = shapely.STRtree(parts)
    for r in records:
        tags, poly = r["feat"].tags, r["poly"]
        if not (tags.get("mapgen:pilotis") and residential.eligible(tags) and r["height"] >= 12):
            continue
        for i in tree.query(poly, predicate="covers"):
            part = parts[i]
            if part.boundary.intersection(poly.boundary).length < 0.55 * part.length:
                continue
            reduced = poly.difference(part)
            if reduced.geom_type == "Polygon" and reduced.area >= 0.8 * poly.area:
                poly = reduced
        r["poly"] = poly


def _skin(mesh, lower, upper, colour):
    for i in range(len(lower)):
        j = (i + 1) % len(lower)
        a, b, c, d = lower[i], lower[j], upper[j], upper[i]
        normal = np.cross(b - a, d - a)
        mesh.add([a, b, c, d], normal / np.linalg.norm(normal), [0, 1, 2, 0, 2, 3], colors=colour)


def _ring(c, axis, side, w, d, z):
    return np.array([[*(c + axis * i * w + side * j * d), z] for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def undercroft(mesh, poly, tags, bottom, top, ground, colour):
    """Pares de soportes ensanchados, travesaños y núcleo. Conservar en LOD lejano."""
    c, axis, _, half, depth = layers._rectangle_axes(poly)
    side = np.array([-axis[1], axis[0]])
    spacing = layers.parse_length(tags.get("mapgen:pier_spacing"))
    spacing = spacing if spacing and 4 <= spacing <= 12 else 7
    count = min(32, max(3, round(2 * half / spacing)))
    concrete = np.asarray(colour) * 0.8
    verts, idx = layers.triangulate(poly)
    mesh.add(
        np.column_stack([verts, np.full(len(verts), top)]),
        -layers.UP,
        idx.reshape(-1, 3)[:, ::-1].ravel(),
        colors=concrete * 0.7,
    )
    wide = top - bottom >= 4
    made = 0
    for x in np.linspace(-half + 2.2, half - 2.2, count):
        centre = c + x * axis
        if not poly.covers(Polygon(_ring(centre, axis, side, 0.55, depth * 0.82, 0)[:, :2])):
            continue
        layers.add_oriented_box(mesh, centre, axis, 0.54, depth * 0.82, top - 0.45, top, concrete, True)
        for sign in (-1, 1):
            p = centre + side * sign * depth * 0.52
            z = min(top - 1, float(ground(*p)) - 0.35)
            a = _ring(p, axis, side, 0.32, 0.94 if wide else 0.36, z)
            b = _ring(p, axis, side, 0.46, 2.1 if wide else 0.6, top - 0.45)
            _skin(mesh, a, b, concrete)
            made += 1
    return made


def glazed_hall(mesh, poly, spec, top, ground, obstacles):
    """Vestíbulo secundario observado, con anchura y posición sobre el eje largo."""
    try:
        az, fraction, width = spec.split(",")
        fraction, width = float(fraction), float(width)
    except ValueError:
        return False
    c, u, _, half, depth = layers._rectangle_axes(poly)
    out = np.array([u[1], -u[0]])
    if residential._faces(az, -out):
        u, out = -u, -out
    if not (residential._faces(az, out) and 0.1 <= fraction <= 0.9 and 4 <= width <= 25):
        return False
    front = c + (2 * fraction - 1) * half * u + out * (depth - 0.6)
    zone = Polygon(_ring(front - out * 2.3, u, -out, width / 2, 2.3, 0)[:, :2])
    if not poly.covers(zone) or len(obstacles.query(zone, predicate="intersects")):
        return False
    z = float(ground(*front))
    if top - z < 3.7:
        return False
    frame, glazing = (0.79, 0.76, 0.66), (0.065, 0.17, 0.15)
    layers.add_oriented_box(mesh, front - out * 2.3, u, width / 2, 2.3, z - 0.45, top, glazing)
    for x in np.linspace(-width / 2, width / 2, round(width / 1.2) + 1):
        layers.add_oriented_box(mesh, front + u * x, u, 0.05, 0.09, z - 0.25, top, frame)
    for h in (z + 2.55, top - 0.64):
        layers.add_oriented_box(mesh, front, u, width / 2, 0.12, h, h + 0.13, frame)
    layers.add_oriented_box(mesh, front + out * 0.72, u, width * 0.39, 0.89, z + 2.67, z + 3.06, frame, True)
    for x in (-0.8, 0, 0.8):
        layers.add_oriented_box(mesh, front + u * x + out * 0.15, u, 0.04, 0.06, z, z + 2.55, frame)
    return True


def roof(mesh, poly, tags, top, colour):
    """Chimeneas troncocónicas y sala abovedada, solo bajo indicación explícita."""
    hut = layers.parse_length(tags.get("mapgen:penthouse"))
    if hut and 2 <= hut <= 6:
        c, axis, _, half, depth = layers._rectangle_axes(poly)
        side = np.array([-axis[1], axis[0]])
        if not poly.covers(Polygon(_ring(c, axis, side, half * 0.37, depth * 0.45, 0)[:, :2])):
            return False
        layers.add_oriented_box(mesh, c, axis, half * 0.36, depth * 0.43, top, top + hut, colour * 0.68)
        layers.add_oriented_box(mesh, c, axis, half * 0.37, depth * 0.45, top + hut, top + hut + 0.22, colour, True)
        for sign in (-1, 1):
            p = c - side * sign * depth * 0.44
            for x in np.linspace(-0.27, 0.27, 6):
                a = p + axis * half * x
                layers.add_blind_wall(
                    mesh,
                    a - axis * 0.23 * sign,
                    a + axis * 0.23 * sign,
                    top + hut * 0.35,
                    top + hut * 0.56,
                    (0.09, 0.092, 0.1),
                )
        return True
    if tags.get("mapgen:roof_stacks") not in ("1", "2"):
        return False
    c, axis, _, half, depth = layers._rectangle_axes(poly)
    if half < 32 or depth < 7 or not poly.covers(Point(c).buffer(6)):
        return False
    axis = axis if axis[1] >= 0 else -axis
    side = np.array([-axis[1], axis[0]])
    for i, x in enumerate((-0.27, 0.56)[: int(tags["mapgen:roof_stacks"])]):
        p = c + axis * half * x
        if not poly.covers(Point(p).buffer(4.2)):
            continue
        angles = np.arange(16) * np.pi / 8
        ring = np.outer(np.cos(angles), axis) + np.outer(np.sin(angles), side)
        low = np.column_stack([p + ring * 2.25, np.full(16, top)])
        high = np.column_stack([p + ring * 4, top + 8 - i * 2 + 0.9 * np.cos(angles)])
        _skin(mesh, low, high, colour)
        mesh.add(high, layers.UP, [[0, j, j + 1] for j in range(1, 15)], colors=np.asarray(colour) * 0.23)
    p = c + axis * half * 0.16
    if poly.covers(Polygon(_ring(p, axis, side, 10, 5, 0)[:, :2])):
        layers.add_oriented_box(mesh, p, axis, 10, 5, top, top + 2, colour)
        angles = np.linspace(0, np.pi, 11)
        arc = np.column_stack([p + np.outer(np.cos(angles) * 5, side), top + 2 + np.sin(angles) * 3])
        lo, hi = arc - np.r_[axis * 10, 0], arc + np.r_[axis * 10, 0]
        for j in range(10):
            n = np.cross(lo[j + 1] - lo[j], hi[j] - lo[j])
            mesh.add([lo[j], lo[j + 1], hi[j + 1], hi[j]], n / np.linalg.norm(n), [0, 1, 2, 0, 2, 3], colors=colour)
        for verts, norm in ((hi, axis), (lo[::-1], -axis)):
            mesh.add(verts, [*norm, 0], [[0, j, j + 1] for j in range(1, 10)], colors=colour)
    return True


class Sites:
    def __init__(self, features, osm, proj, footprints):
        self.footprints = footprints
        self.doors = shapely.STRtree(
            [
                Point(proj.to_local(n["lat"], n["lon"]))
                for n in osm.get("elements", [])
                if n.get("type") == "node"
                and n.get("tags", {}).get("entrance") in ("yes", "main", "staircase")
                and "lat" in n
                and "lon" in n
            ]
        )
        self.paths = shapely.STRtree(
            [
                f.geom
                for f in features
                if f.kind == "road" and f.tags.get("highway") in ("path", "footway", "pedestrian", "steps")
            ]
        )
        self.obstacles = shapely.STRtree(
            [
                f.geom.buffer(2.6 if f.kind == "road" else 0.35)
                for f in features
                if f.kind in ("water", "barrier", "rail")
                or f.tags.get("amenity") == "parking"
                or (f.kind == "road" and f.tags.get("highway") not in ("footway", "pedestrian", "path", "steps"))
            ]
        )

    def entrance(self, poly, raised, arcade=False):
        # Un acceso en un ala o vestíbulo adosado se proyecta hacia el núcleo.
        reach = 10 if raised else 0.7
        sources = []
        coords = list(poly.exterior.coords)
        for tree, radius in ((self.doors, reach), (self.paths, 9)):
            for i in tree.query(poly.exterior, predicate="dwithin", distance=radius):
                target = tree.geometries[i]
                for a, b in zip(coords, coords[1:]):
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
                    if distance > radius or (np.array(end.coords[0]) - start.coords[0]) @ out < -0.2:
                        continue
                    if tree is self.paths and not arcade:
                        # A parallel sidewalk or a crossing through an apartment is not an entrance.
                        if distance > 5 or target.length < 1:
                            continue
                        reverse = Point(target.coords[-1]).distance(end) < 0.6
                        tip = target.interpolate(0 if not reverse else target.length)
                        if tip.distance(end) > 0.6:
                            continue
                        next_pt = target.interpolate(min(2, target.length) * (-1 if reverse else 1))
                        towards = np.array(next_pt.coords[0]) - tip.coords[0]
                        if towards @ out < 0.72 * np.linalg.norm(towards) or np.linalg.norm(towards) < 0.4:
                            continue
                    if tree is self.paths and distance < 0.1 and target.length > 2:
                        end = max(
                            (Point(target.coords[k]) for k in (0, -1)),
                            key=lambda p: (np.array(p.coords[0]) - start.coords[0]) @ out,
                        )
                        if (np.array(end.coords[0]) - start.coords[0]) @ out < 0.3:
                            continue
                    sources.append((distance, -edge.length, start.coords[0], u, out, target, tree is self.doors))
            if sources:
                break
        return min(sources, key=lambda item: item[:3]) if sources else None

    def build(self, number, poly, mesh, ground, ceiling, raised, stats, evidence=None, arcade=False):
        found = self.entrance(poly, raised, arcade)
        if not found:
            return
        distance, _, xy, u, out, target, mapped = found
        p = np.array(xy)
        z = float(ground(*p))
        h = min(ceiling - z - 0.15, 4.7)
        if h < 2.35:
            return

        def clear(area):
            return not len(self.obstacles.query(area, predicate="intersects")) and all(
                int(i) == number for i in self.footprints.query(area, predicate="intersects")
            )

        if not raised and not clear(Point(p + out * 0.25).buffer(0.2)):
            return
        if evidence is not None:
            evidence["access_source"] = ("door" if distance <= 0.7 else "projected_door") if mapped else "nearest_path"
            evidence["access_confidence"] = "reported" if mapped and distance <= 0.7 else "low"
            evidence["access_offset_m"] = round(distance, 2)
        key = "residential_mapped_access" if mapped else "residential_inferred_access"
        stats[key] = stats.get(key, 0) + 1
        frame, glass, stone = (0.09, 0.105, 0.11), (0.095, 0.19, 0.23), (0.56, 0.52, 0.43)

        def block(x, y, w, d, lo, hi, col, bottom=False):
            layers.add_oriented_box(mesh, p + x * u + y * out, u, w / 2, d / 2, z + lo, z + hi, col, bottom)

        if raised:
            block(0, -3.2, 9, 6.4, -0.8, h + 0.14, glass)
            block(0, -4.5, 7.2, 3.5, -0.8, ceiling - z, stone)
        block(0, 0.06, 4.4, 0.18, -0.22, h, glass)
        for x in np.linspace(-2.2, 2.2, 7):
            block(x, 0.18, 0.065, 0.11, -0.1, h, frame)
        for y in (0.14, 2.12, h - 0.08):
            block(0, 0.18, 4.5, 0.12, y, y + 0.065, frame)
        for x in (-0.13, 0.13):
            block(x, 0.26, 0.045, 0.06, 0.78, 1.37, stone)
        if clear(Polygon(_ring(p + out * 1.3, u, out, 3, 1.24, 0)[:, :2])):
            block(0, 1.25, 6, 2.65, h - 0.19, h, stone, True)
            block(0, 2.57, 6, 0.06, h - 0.22, h - 0.14, frame)
            for x in (-2.7, 2.7):
                block(x, 2.25, 0.12, 0.12, -0.45, h, frame)
        if not mapped and distance > 0.65:
            q = np.array(nearest_points(Point(p), target)[1].coords[0])
            v = (q - p) / distance
            if v @ out > 0.5 and clear(LineString([p, q]).buffer(0.82)):
                side = np.array([-v[1], v[0]]) * 0.8
                for j in range(int(np.ceil(distance))):
                    a, b = p + v * j, p + v * min(j + 1, distance)
                    corners = [a - side, b - side, b + side, a + side]
                    mesh.add(
                        [[*pt, float(ground(*pt)) + 0.075] for pt in corners],
                        layers.UP,
                        [0, 1, 2, 0, 2, 3],
                        colors=stone,
                    )
                stats["residential_walks"] = stats.get("residential_walks", 0) + 1
        for sign in (-1, 1):
            centre = p + sign * u * 4.5 + out * 1.15
            area = Point(centre).buffer(1.55)
            if not clear(area) or len(self.paths.query(area, predicate="intersects")) or poly.contains(Point(centre)):
                continue
            base = float(ground(*centre)) - z
            block(sign * 4.5, 1, 2.8, 0.92, base - 0.24, base + 0.53, stone)
            block(sign * 4.5, 1.67, 2.6, 0.5, base + 0.39, base + 0.48, (0.34, 0.16, 0.065), True)
            for j in range(5):
                loc = centre + u * (j - 2) * 0.49 - out * 0.17
                frontyards._shrub(mesh, *loc, base + z + 0.51, 0.42, 0.48 + 0.15 * (j % 2), (0.11, 0.24, 0.052))
            stats["residential_planters"] = stats.get("residential_planters", 0) + 1


def frontage(mesh, poly, tags, ground, base, top, colour, clear):
    """Galerías porticadas paralelas a las fachadas observadas, o núcleo exterior."""
    depth = layers.parse_length(tags.get("mapgen:arcade"))
    spec = tags.get("mapgen:vertical_core")
    if not spec and not (depth and 1 <= depth <= 4):
        return 0
    ring = np.asarray(orient(poly).simplify(0.2).exterior.coords)
    made = 0
    for a, b in zip(ring, ring[1:]):
        span = np.linalg.norm(b - a)
        if span < 8:
            continue
        u = (b - a) / span
        out = np.array([u[1], -u[0]])
        if spec:
            try:
                az, ratio, width, crown = spec.split(",")
                ratio, width, crown = map(float, (ratio, width, crown))
            except ValueError:
                return made
            if not (
                residential._faces(az, out)
                and 0 < ratio < 1
                and 3 <= width <= span * 0.45
                and 0 <= crown <= 20
                and span >= 24
                and ratio * span > width / 2
                and (1 - ratio) * span > width / 2
            ):
                continue
            c = a + (b - a) * ratio
            if not clear(Polygon(_ring(c + out * 0.9, u, out, width / 2, 0.9, 0)[:, :2])):
                continue
            layers.add_oriented_box(mesh, c - out * 1.3, u, width / 2, 2.5, float(ground(*c)) - 0.4, top, colour)
            layers.add_oriented_box(mesh, c - out * 2, u, width * 0.34, 2.9, top, top + crown, colour)
            for y in np.arange(base + 1, top - 1, 2.85):
                for x in np.linspace(-0.38, 0.38, 5):
                    p = c + out * 1.23 + u * (width * x)
                    layers.add_blind_wall(mesh, p - u * 0.62, p + u * 0.62, y, y + 0.84, (0.046, 0.058, 0.075))
            return made + 1
        if not residential._faces(tags.get("mapgen:gallery_faces"), out):
            continue
        # Separate bays so a party wall can cut the arcade short.
        count = min(24, max(2, round(span / 4.5)))
        for j in range(count):
            centre = a + u * span * (j + 0.5) / count
            area = Polygon(_ring(centre + out * depth * 0.51, u, out, span / (2 * count), depth * 0.49, 0)[:, :2])
            if not clear(area) or area.intersection(poly).area > 0.1:
                continue
            pier = centre + out * (depth - 0.32)
            z = float(ground(*pier))
            if base - z < 2.35:
                continue
            layers.add_oriented_box(
                mesh, centre + out * depth * 0.5, u, span / (2 * count), depth * 0.5, base - 0.23, base, colour, True
            )
            layers.add_oriented_box(mesh, pier, u, 0.18, 0.18, z - 0.3, base - 0.23, colour)
            layers.add_oriented_box(mesh, pier, u, 0.36, 0.26, base - 0.49, base - 0.23, colour, True)
            made += 1
    return made


def terrace(mesh, poly, spec, ground, clear):
    """Sombreaderos retranqueados desde la línea de locales hacia la plaza."""
    try:
        az, n, offset = spec.split(",")
        n, offset = int(n), float(offset)
    except ValueError:
        return 0
    if not (1 <= n <= 10 and 4 <= offset <= 14):
        return 0
    ring = np.asarray(orient(poly).simplify(0.2).exterior.coords)
    for a, b in zip(ring, ring[1:]):
        length = np.linalg.norm(b - a)
        if length < n * 4.8:
            continue
        u = (b - a) / length
        out = np.array([u[1], -u[0]])
        if not residential._faces(az, out):
            continue
        made = 0
        for i in range(n):
            c = (a + b) / 2 + u * 5.4 * (i - (n - 1) / 2) + out * offset
            zone = Polygon(_ring(c, u, -out, 2.25, 2.25, 0)[:, :2])
            if poly.intersects(zone) or not clear(zone):
                continue
            z = float(ground(*c))
            corners = _ring(c, u, -out, 2.1, 2.1, z + 2.45)
            if max(abs(float(ground(*p[:2])) - z) for p in corners) > 0.48:
                continue
            _skin(mesh, corners, corners + [0, 0, 0.18], (0.77, 0.71, 0.57))
            apex = np.r_[c, z + 3.7]
            for j, p in enumerate(corners):
                p = p + [0, 0, 0.18]
                q = corners[(j + 1) % 4] + [0, 0, 0.18]
                normal = np.cross(q - p, apex - p)
                mesh.add([p, q, apex], normal / np.linalg.norm(normal), [0, 1, 2], colors=(0.92, 0.85, 0.68))
                layers.add_oriented_box(
                    mesh, p[:2], u, 0.055, 0.055, float(ground(*p[:2])) - 0.12, z + 2.56, (0.17, 0.16, 0.15)
                )
            for sign in (-1, 1):
                t = c + u * 0.95 * sign
                ground_z = float(ground(*t))
                layers.add_oriented_box(mesh, t, u, 0.065, 0.065, ground_z - 0.15, ground_z + 0.77, (0.15, 0.15, 0.13))
                layers.add_oriented_box(
                    mesh, t, u, 0.44, 0.46, ground_z + 0.77, ground_z + 0.83, (0.59, 0.42, 0.29), True
                )
                for side in (-1, 1):
                    chair = t + side * out * 0.74
                    layers.add_oriented_box(
                        mesh, chair, u, 0.36, 0.18, float(ground(*chair)) - 0.1, ground_z + 0.43, (0.33, 0.19, 0.10)
                    )
            made += 1
        return made
    return 0


def annex(mesh, poly, tags, ground, base, top, doors, colour):
    """Volumen de acceso identificado de forma independiente en la cartografía."""
    if tags.get("mapgen:residential_annex") == "portico":
        centre, axis, _, half, _ = layers._rectangle_axes(poly)
        for factor in (-0.46, 0.46):
            p = centre + axis * half * factor
            if poly.covers(Point(p).buffer(0.8)):
                layers.add_oriented_box(mesh, p, axis, 0.27, 0.27, float(ground(*p)) - 0.25, base, colour)
                layers.add_oriented_box(mesh, p, axis, 0.8, 0.7, base - 0.34, base, colour, True)
        return
    ring = np.asarray(orient(poly).simplify(0.2).exterior.coords)
    for a, b in zip(ring, ring[1:]):
        length = np.linalg.norm(b - a)
        if length < 0.01:
            continue
        u = (b - a) / length
        out = np.array([u[1], -u[0]])
        layers.add_blind_wall(mesh, a, b, base, top, colour)
        if length < 3:
            continue
        edge = LineString([a, b])
        entries = doors.query(edge, predicate="dwithin", distance=0.45)
        if len(entries):
            p = a + u * np.clip(edge.project(doors.geometries[entries[0]]), 1.5, length - 1.5)
            z = float(ground(*p))
            layers.add_oriented_box(
                mesh, p + out * 0.06, u, 1.45, 0.1, z - 0.1, min(z + 2.8, top), (0.045, 0.102, 0.09)
            )
            for x in (-1.46, 0, 1.46):
                layers.add_oriented_box(
                    mesh, p + out * 0.17 + u * x, u, 0.055, 0.08, z - 0.15, min(z + 2.84, top), (0.3, 0.23, 0.15)
                )
        elif length > 6:
            for i in range(1, int(length / 1.4)):
                centre = a + u * i * 1.4 + out * 0.035
                layers.add_blind_wall(
                    mesh, centre - u * 0.41, centre + u * 0.41, top - 1.38, top - 0.5, (0.055, 0.082, 0.09)
                )
