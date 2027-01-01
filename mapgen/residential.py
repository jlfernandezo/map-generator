"""Bloques de departamentos. Azimuts de las normales exteriores, desde el norte."""
from __future__ import annotations

import math

import numpy as np
from shapely.geometry import Polygon

from . import architecture, facade_types, facades, layers


def eligible(tags):
    use = tags.get("building")
    if use in ("yes", None):
        use = tags.get("building:use") or tags.get("building:part")
    return use in ("apartments", "residential", "flats", "condominium") and not (
        tags.get("office") or tags.get("building:use") in ("office", "commercial", "house")
    )


def has_gallery(tags, variant, floors, osm_id):
    if architecture.balconies(tags) in ("none", "individual"):
        return False
    return (architecture.balconies(tags) == "continuous" or variant == facades.LOGGIA_VARIANT or
            facade_types.balcony_kind("residential", variant, tags, floors, osm_id) == "corrido")


def storeys(tags, height, default):
    count = layers.parse_length(tags.get("building:levels"))
    if count and 3 <= count <= 160 and 2 <= height / count <= 6:
        return height / round(count)
    return default


def setbacks(records):
    """Retiros acumulados en metros, solo con evidencia y sin sustituir partes OSM."""
    for rec in records.copy():
        tags = rec["feat"].tags
        raw = tags.get("mapgen:residential_setbacks")
        if not raw or not eligible(tags) or rec["min_height"] or rec["skip"] or any(
            key in tags for key in ("building:part", "mapgen:volume")
        ) or rec.get("landmark") or rec.get("iconic") or tags.get("roof:shape", "flat") != "flat":
            continue
        levels = layers.parse_length(tags.get("building:levels"))
        if not levels or not 3 <= levels <= 160 or not 2 <= rec["height"] / levels <= 6:
            continue
        poly = rec["poly"]
        cuts = [(0, 0, poly)]
        try:
            for entry in raw.split(","):
                floor, depth = entry.split(":")
                floor, depth = int(floor), float(depth)
                if not (cuts[-1][0] < floor < levels and cuts[-1][1] < depth <= 30 and len(cuts) <= 4):
                    raise ValueError
                section = poly.buffer(-depth, join_style="mitre")
                if section.geom_type != "Polygon" or section.area < 30 or len(section.interiors) != len(poly.interiors):
                    raise ValueError
                cuts.append((floor, depth, section))
        except (ValueError, TypeError):
            continue
        pitch = rec["height"] / levels
        rec["setbacks"] = len(cuts) - 1
        for i, (start, _, section) in enumerate(cuts):
            tier = rec if not i else dict(feat=rec["feat"], skip=False, tier=True)
            end = cuts[i + 1][0] if i + 1 < len(cuts) else levels
            tier["apartment_terrace"] = end < levels
            tier.update(poly=section, min_height=start * pitch, height=end * pitch, apartment_pitch=pitch)
            if i:
                tier["apartment_base"] = poly
                records.append(tier)


def _faces(spec, normal):
    if not spec:
        return False
    bearing = math.degrees(math.atan2(*normal))
    try:
        return any(abs((bearing - float(a) + 180) % 360 - 180) <= 22.5 for a in spec.split(","))
    except ValueError:
        return False


def _solid(walls, a, b, low, high, colour):
    # El borde sin ventanas de la lámina evita un material adicional en el LOD.
    t = (b - a) / np.linalg.norm(b - a)
    walls.add([[*a, low], [*b, low], [*b, high], [*a, high]], [t[1], -t[0], 0],
              [0, 1, 2, 0, 2, 3], np.full((4, 2), .004), colour)


def _horizontal(mesh, a, b, offset, z, colour, up):
    # offset apunta al interior de la banda, a->b sigue el contorno CCW.
    mesh.add([[*p, z] for p in (a, b, b + offset, a + offset)],
             [0, 0, 1 if up else -1], [0, 1, 2, 0, 2, 3] if up else [0, 2, 1, 0, 3, 2],
             colors=colour)


class Galleries:
    """Sustituye tramos rectos completos tras separar medianeros. Presupuesto por cuerpo."""

    def __init__(self, tags, poly, walls, trim, base, top, pitch, bay, colour, free, stats, variant=None, street=None):
        self.tags, self.poly, self.walls, self.trim = tags, poly, walls, trim
        self.base, self.top, self.bay = base, top, bay
        self.rows = max(1, round((top - base) / pitch))
        self.colour, self.free, self.stats = np.asarray(colour), free, stats
        self.detailed = tags.get("mapgen:balustrade") in ("panel", "open")
        self.remaining = 4500 if self.detailed else 1200
        self.inset = variant == facades.LOGGIA_VARIANT or tags.get("mapgen:facade") == "loggias"
        self.street = None if street is None else np.asarray(street)
        self.palette = [c for s in tags.get("mapgen:partition_colours", "").split(",")
                        if (c := layers.parse_colour(s.strip())) is not None]

    def __call__(self, points, courtyard):
        tags = self.tags
        a, b = points[0], points[-1]
        length = float(np.linalg.norm(b - a))
        if length < 5 or self.remaining < 2:
            return False
        along = (b - a) / length
        out = np.array([along[1], -along[0]])
        if not courtyard and _faces(tags.get("mapgen:blind_faces"), out):
            _solid(self.walls, a, b, self.base, self.top, self.colour)
            self.remaining -= 2
            self.stats["apartment_blind"] = self.stats.get("apartment_blind", 0) + 1
            return True
        if courtyard != (tags.get("mapgen:gallery_faces") == "court"):
            return False
        faces = tags.get("mapgen:gallery_faces")
        if faces and not courtyard and not _faces(faces, out):
            return False
        if not faces and length < max(7, .16 * self.poly.exterior.length):
            # Una fachada corta también puede dar directamente a la calle.
            if self.street is None:
                return False
            direction = self.street - (a + b) / 2
            if direction @ out <= .9 * np.linalg.norm(direction):
                return False
        if np.max(np.abs((points - a) @ out)) > .12 or architecture.balconies(tags) == "none":
            return False
        inset = self.inset
        depth = layers.parse_length(tags.get("mapgen:gallery_depth"))
        depth = depth if depth and .3 <= depth <= 2.5 else (1.25 if inset else .85)
        delta = out * depth
        start, end = a + along * depth, b - along * depth
        if length - 2 * depth < 2:
            return False
        if inset:
            strip = Polygon([start, end, end - delta, start - delta])
            if not self.poly.buffer(.13).covers(strip):
                return False
        else:
            strip = Polygon([start, end, end + delta, start + delta])
            if strip.intersection(self.poly).area > .13 * length or not self.free(strip):
                return False
        bays = max(1, round((length - 2 * depth) / self.bay))
        cost = 10 * self.rows + (6 * bays + 16 if inset else 0)
        if self.detailed:
            cost += (4 if inset else 6) * self.rows + 2 * bays
        if cost > self.remaining:
            return False
        self.remaining -= cost
        mesh = self.trim()
        c = self.colour
        low, high = self.base, self.top
        if inset:
            # Cerrar el hueco contra la fachada, incluidos laterales y cielo.
            for p, q in ((a, start), (start, start - delta), (end - delta, end), (end, b)):
                _solid(self.walls, p, q, low, high, c)
            _horizontal(self.walls, start, end, -delta, high, c * .55, False)
            _horizontal(self.walls, start, end, -delta, low, c, True)
            u, v = bays / layers.FACADE_BAYS, self.rows / layers.FACADE_FLOORS
            self.walls.add([[*(start - delta), low], [*(end - delta), low],
                            [*(end - delta), high], [*(start - delta), high]],
                           [*out, 0], [0, 1, 2, 0, 2, 3], [[0, v], [u, v], [u, 0], [0, 0]], c * .76)
            for i in range(1, bays):
                p = start + (end - start) * (i / bays)
                q = p + along * .14
                accent = self.palette[(i * 7 + i // 3) % len(self.palette)] if self.palette else c * .7
                for x, y, tint in ((p - delta, p, accent), (p, q, c), (q, q - delta, accent)):
                    layers.add_blind_wall(mesh, x, y, low, high, tint)
        else:
            start, end = start + delta, end + delta
        grid = tags.get("mapgen:panel_grid", "").split("/")
        sampled = self.detailed and _faces(tags.get("mapgen:observed_face"), out)
        try:
            left, right, floor = map(float, tags.get("mapgen:panel_span", "").split(","))
            sampled = sampled and 0 <= left < right <= 1 and 0 <= floor < self.rows
        except ValueError:
            sampled = False
        if sampled:
            # Un frente puede estar dividido por cuerpos bajos. Referir todas
            # las muestras al ancho completo para no repetir la foto por tramo.
            extent = np.asarray(self.poly.exterior.coords) @ along
            begin, width = extent.min(), np.ptp(extent)
            positions = ((start @ along - begin) + (end-start)@along * (np.arange(bays)+.5)/bays) / width
        if self.detailed:
            for j in range(1,bays):
                p = start + (end-start)*j/bays + out*.026
                layers.add_blind_wall(mesh, p, p + along*(.085 if inset else .105),low,high,c*.92)
        for i in range(self.rows):
            z = low + (high - low) * i / self.rows
            _horizontal(mesh, start, end, -delta, z + .13, c, True)
            if not inset or i:
                _horizontal(mesh, start, end, -delta, z, c * .55, False)
            if self.detailed:
                layers.add_blind_wall(mesh, start, end, z, z + .29, c)
                layers.add_blind_wall(mesh, start, end, z + .84, z + .98, c)
                layers.add_blind_wall(mesh, start, end, z + .58, z + .62, c*.59)
                pitch = (high-low)/self.rows
                if not inset:
                    layers.add_blind_wall(mesh, start, end, z+.29, z+.84, c*(.59+.05*(i%4)))
                for j in range(bays):
                    if self.remaining < 2:
                        break
                    code = ""
                    if sampled and 0 <= i-floor < len(grid) and left <= positions[j] < right:
                        row = grid[int(i-floor)]
                        code = row[int((positions[j]-left)/(right-left)*len(row))] if row else ""
                    if code in tuple("RYBG") and len(self.palette)>=4:
                        tint = self.palette["RYBG".index(code)]
                        height = .82
                        self.stats["sampled_panels"] = self.stats.get("sampled_panels", 0) + 1
                    elif not inset and (j*19+i*7+i*j)%11 < 4:
                        tint = c*(.53+.12*((i+j)%4))
                        height = pitch-.18
                    elif inset and (j*7+i*3)%13 < 3 and not code:
                        tint = c*.84
                        height = .82
                    else:
                        continue
                    p = start + (end-start)*j/bays - out*.065
                    layers.add_blind_wall(mesh, p, p+(end-start)*.97/bays, z+.25, z+height, tint)
                    self.remaining -= 2
            else:
                layers.add_blind_wall(mesh, start, end, z, z + .94, c)
            if not inset:
                for p, q in ((start - delta, start), (end, end - delta)):
                    layers.add_blind_wall(mesh, p, q, z, z + .94, c * .85)
        service = tags.get("mapgen:service_band")
        if service and inset and self.detailed:
            try:
                az, row, f0, f1 = service.split(",")
                row, f0, f1 = int(row), float(f0), float(f1)
                if _faces(az,out) and 0 <= row < self.rows-1 and 0 <= f0 < f1 <= 1:
                    base = low + (high-low)*row/self.rows
                    left = start + (end-start)*f0 + out*.18
                    right = start + (end-start)*f1 + out*.18
                    n = min(96,round(np.linalg.norm(right-left)/1.3))
                    if n and 2*n+8 <= self.remaining:
                        self.remaining -= 2*n+8
                        head = base + 2*(high-low)/self.rows
                        layers.add_blind_wall(mesh,left,right,base,head,(.04,.066,.092))
                        for j in range(n):
                            p = left + (right-left)*j/n + out*.04
                            layers.add_blind_wall(mesh,p,p+along*.12,base,head,c)
                        for level in (base,head):
                            layers.add_blind_wall(mesh,left+out*.07,right+out*.07,level,level+.29,c)
                        _horizontal(mesh,left,right,-out*.5,base,c*.45,False)
            except ValueError:
                pass
        evidence = "gallery_oriented" if faces else "gallery_estimated"
        self.stats[evidence] = self.stats.get(evidence, 0) + 1
        key = "loggia_rows" if inset else "gallery_rows"
        self.stats[key] = self.stats.get(key, 0) + self.rows
        if not inset:
            self.stats["balconies"] = self.stats.get("balconies", 0) + self.rows
        return inset
