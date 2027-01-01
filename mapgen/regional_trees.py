"""Observaciones puntuales, hábitat y procedencia de las copias de árboles."""
import csv
from collections import Counter
from functools import lru_cache
import math
from pathlib import Path
import re
import zlib

from PIL import Image
import shapely

from . import climate, props, trees
from .osm import Feature

LICENSES = ("CC0-1.0", "CC-BY-4.0", "ODbL-1.0", "OGL-UK-3.0", "Singapore-Open-Data-Licence")

# Beck et al. 2023, CC BY 4.0. Índices de legend.txt, véase docs/regional-trees.md.
PROFILES = {
    "tropical_wet": (1, 2), "tropical_dry": (3,), "arid_hot": (4, 6), "arid_cold": (5, 7),
    "mediterranean": (8, 9, 10), "subtropical": (11, 14),
    "temperate": (12, 13, 15, 16, 17, 18, 21, 22, 25, 26),
    "boreal": (19, 20, 23, 24, 27, 28), "subpolar": (29,), "polar": (30,),
}


@lru_cache(maxsize=1)
def raster():
    with Image.open(Path(__file__).with_name("koppen_1991_2020.tif")) as image:
        return image.copy()


def habitat(base, lat, lon):
    if base.forced or base.code == "alpine":
        return base
    image = raster()
    value = image.getpixel((min(3599, int((lon + 180) * 10)), min(1799, int((90 - lat) * 10))))
    code = next((k for k, classes in PROFILES.items() if value in classes), None)
    if not code:
        return base
    result = climate.classify(lat, lon, forced=code)
    result.reasons = [f"Beck et al. (2023), doi:10.1038/s41597-023-02549-6, CC BY 4.0, 1991–2020, 0.1°, clase {value}"]
    result.temperature = base.temperature
    return result


def observations(path, proj, area, osm, audit=None):
    """CSV normalizado. El catastro sustituye el punto OSM más cercano solo dentro de 2 m."""
    known = [f for f in osm if f.kind == "tree" and area.contains(f.geom)]
    if not path:
        return known
    inventory, ids = [], set()
    with open(path, encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if not {"lat", "lon", "id", "source", "license"} <= set(rows.fieldnames or []):
            raise ValueError("Inventario: faltan lat, lon, id, source o license")
        for line, row in enumerate(rows, 2):
            lat, lon = float(row["lat"]), float(row["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError(f"Inventario: coordenadas inválidas en fila {line}")
            point = shapely.Point(*proj.to_local(lat, lon))
            if not area.contains(point):
                continue
            source, licence, ident = (row[k].strip() for k in ("source", "license", "id"))
            if licence not in LICENSES or not source or not ident:
                raise ValueError(f"Inventario: comprobar licencia, fuente e id en fila {line}")
            key = (source, ident)
            if key in ids:
                continue
            ids.add(key)
            tags = {k: row[k].strip() for k in ("genus", "species", "height", "circumference", "diameter_crown",
                                                "leaf_type", "leaf_cycle") if row.get(k)}
            tags["_record"] = dict(source=source, license=licence, id=ident)
            inventory.append(Feature("tree", point, tags, -1 - zlib.crc32(repr(key).encode())))
    if inventory and known:
        index = shapely.STRtree([f.geom for f in known])
        matches, distances = index.query_nearest([f.geom for f in inventory], max_distance=2, return_distance=True)
        used, removed = set(), set()
        for _, (i, j) in sorted(zip(distances, matches.T), key=lambda pair: pair[0]):
            if i in used or j in removed:
                continue
            used.add(i)
            removed.add(j)
            tags = inventory[i].tags
            if not trees.genus_of(tags):
                tags.update({k: v for k, v in known[j].tags.items() if k in ("genus", "species", "taxon")})
                tags["_record"]["osm_taxon_node"] = known[j].osm_id
        # Segundo pase para masas densas. Un punto OSM aislado sin coincidencia
        # sigue siendo una observación, aunque haya un árbol municipal cerca.
        census = shapely.STRtree([f.geom for f in inventory])
        for j, f in enumerate(known):
            if j in removed:
                continue
            nearest = int(census.nearest(f.geom))
            record = inventory[nearest]
            gap = record.geom.distance(f.geom)
            if gap > 10:
                continue
            dense = len(census.query(f.geom, predicate="dwithin", distance=6)) >= 3
            family = props.tagged_species(f.tags)
            other = props.tagged_species(record.tags)
            ambiguous = (gap <= 3 and dense and not trees.genus_of(f.tags)
                         and (not family or family == other))
            if ambiguous:
                removed.add(j)
            if audit is not None:
                audit.append(dict(node=f.osm_id, nearest=record.tags["_record"]["id"], distance_m=round(gap, 3),
                                  decision="overlap" if ambiguous else "retain"))
        known = [f for j, f in enumerate(known) if j not in removed]
    return inventory + known


def palette(points, base):
    """Frecuencia local de formas de árboles plantados. Nunca se transfiere al bosque."""
    counts = Counter()
    for f in points:
        family = props.tagged_species({k: v for k, v in f.tags.items() if k != "name"})
        if family and family not in ("mixed", "shrub"):
            counts[family] += 1
    total = sum(counts.values())
    if total < 5:
        return base
    weight = sum(base.values())
    return {k: (counts[k] + 8 * base.get(k, 0) / weight) / (total + 8) for k in sorted(counts.keys() | base.keys())}


def resolve(tags, chance, lat, mix):
    clean = {k: v for k, v in tags.items() if k != "name"}
    for k in ("genus", "species", "taxon"):
        if ";" in str(clean.get(k, "")):
            clean.pop(k)
    return props.species_for(clean, chance, lat, mix), clean


def provenance(entry, tags):
    origin = entry[3]
    observed = origin == "tree"
    info = {"position": "inventory" if "_record" in tags else "osm" if observed else "estimated",
            "context": origin, **tags.get("_record", {})}
    if observed and "_record" not in tags:
        info["node"] = entry[5]
    name = tags.get("species") or tags.get("taxon", "")
    if observed and re.fullmatch(r"[A-Z][a-z]+ (?:[×x] ?)?[a-z-]+", name) and name.split()[-1] not in ("sp", "spp"):
        info["species"] = name
    if observed and trees.genus_of(tags):
        info["genus"] = trees.genus_of(tags)
    info["basis"] = "point" if observed and props.tagged_species(tags) else (
        "stand" if props.tagged_species(tags) else "profile")
    return info


def clear_sites(entries, exclusion, parcels, maximum):
    """Primero observaciones. Las copias de relleno respetan parcelas y troncos previos."""
    if maximum <= 0 or not entries:
        return []
    points = shapely.points([p[:2] for p in entries])
    shapely.prepare(exclusion)
    forbidden = shapely.intersects(exclusion, points)
    agricultural = shapely.intersects(parcels, points)
    cells, result = {}, []
    for p, blocked, farm in zip(entries, forbidden, agricultural):
        observed = p[3] == "tree"
        if blocked or (farm and not observed):
            continue
        x, y = p[:2]
        i, j = math.floor(x / 3), math.floor(y / 3)
        gap = 0.2 if observed else 1 if p[3] in ("border", "scrub") else 3
        if any((x - a)**2 + (y - b)**2 < gap**2 for u in range(i-1, i+2) for v in range(j-1, j+2)
               for a, b in cells.get((u, v), ())):
            continue
        cells.setdefault((i, j), []).append((x, y))
        result.append(p)
        if len(result) >= maximum:
            break
    return result


def distant_grove(nodes, materials):
    """Una superficie por tesela. Ocho triángulos de copa y seis de tronco por árbol."""
    import numpy as np
    from .gltf import Material, MeshBuilder, Node

    mesh = MeshBuilder()
    for node in nodes:
        if not node.name.startswith("Trees_") or node.instances is None or not node.primitives:
            continue
        family = node.name.split("_")[1]
        if family == "shrub":
            continue
        pts = np.vstack([part.arrays()[0] for part, _ in node.primitives if not part.empty])
        height = float(pts[:, 2].max())
        radius = max(np.ptp(pts[:, 0]), np.ptp(pts[:, 1])) * 0.44
        if family == "palm":
            bottom, waist = 0.71, 0.9
        elif family in ("cypress", "conifer"):
            bottom, waist = 0.1, 0.27
        else:
            bottom, waist = 0.34, 0.64
        colour = (0.11, 0.24, 0.065)
        if "_autumn" in node.name:
            colour = (0.51, 0.21, 0.045)
        elif "_dark" in node.name or family in ("conifer", "cypress"):
            colour = (0.055, 0.145, 0.05)
        elif "_bare_" in node.name:
            radius *= 0.5
            colour = (0.14, 0.095, 0.06)
        ring = np.array([[1., 0., 0.], [0., 1., 0.], [-1., 0., 0.], [0., -1., 0.]])
        crown = ring * radius + [0, 0, height * waist]
        trunk = np.array([[1., 0., 0.], [-0.5, 0.866, 0.], [-0.5, -0.866, 0.]])
        stem = trunk * height * (0.04 if "_stout" in node.name else 0.019)
        vertices = np.vstack([crown, [0, 0, height], [0, 0, bottom * height], stem, stem + [0, 0, waist * height]])
        normals = np.vstack([ring, [0, 0, 1], [0, 0, -1], trunk, trunk])
        colours = np.array([colour] * 6 + [(0.17, 0.11, 0.07)] * 6)
        indices = [[i, (i+1)%4, 4, (i+1)%4, i, 5] for i in range(4)]
        for i in range(3):
            a, b = 6+i, 6+(i+1)%3
            indices.append([a, b, b+3, a, b+3, a+3])
        inst = node.instances
        scale = inst[:, [4, 4, 5]]
        xyz = inst[:, None, :3] + scale[:, None, :] * vertices
        if "_pruned" in node.name:
            # Apply the same wall-facing half-space as the detailed model.
            xy = xyz[:, :, :2] - inst[:, None, :2]
            x = np.minimum(xy[:, :, 0], .08 * radius * inst[:, 4, None])
            y = xy[:, :, 1].copy()
            c, s = np.cos(inst[:, 3, None]), np.sin(inst[:, 3, None])
            xyz[:, :, 0] = inst[:, 0, None] + x * c - y * s
            xyz[:, :, 1] = inst[:, 1, None] + x * s + y * c
        if "_raised" in node.name or "_walk" in node.name:
            # Keep the simplified crown above the same local clearance plane.
            base = np.maximum(xyz[:, 5, 2], inst[:, 2] + (2.6 if "_walk" in node.name else 4.2))
            middle = (base + xyz[:, 4, 2]) / 2
            xyz[:, 5, 2] = base
            xyz[:, :4, 2] = middle[:, None]
            xyz[:, 9:, 2] = middle[:, None]
        idx = np.arange(len(inst))[:, None] * len(vertices) + np.ravel(indices)
        mesh.add(xyz, np.tile(normals, (len(inst), 1)), idx, colors=np.tile(colours, (len(inst), 1)))
    if mesh.empty:
        return []
    index = next((k for k, mat in enumerate(materials) if mat.name == "DistantGrove"), len(materials))
    if index == len(materials):
        materials.append(Material("DistantGrove"))
    return [Node("DistantGrove", [(mesh, index)])]


def region(rules, profile, lat, lon):
    """La primera zona aplicable sustituye los pesos, sin atribuir taxones."""
    from dataclasses import replace

    for item in rules:
        west, south, east, north = item.get("bbox", [-180, -90, 180, 90])
        if not (west <= lon <= east and south <= lat <= north and item.get("habitat", profile.code) == profile.code):
            continue
        if not item.get("source") or item.get("license") not in LICENSES:
            raise ValueError("tree_regions requiere source y license")
        for key in ("wild", "planted"):
            if key not in item:
                continue
            mix = item[key]
            valid = set(props.TREE_SPECIES) - ({"shrub"} if key == "planted" else set())
            if not isinstance(mix, dict) or not mix or not set(mix) <= valid or not all(
                    isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in mix.values()):
                raise ValueError(f"tree_regions: mezcla inválida en {key}")
        return replace(profile, mix=item.get("wild", profile.mix), planted=item.get("planted", profile.planted),
                       reasons=[*profile.reasons, f"{item['source']} ({item['license']})"])
    return profile


def protect_crowns(index, primitives, instances):
    """Cota de toda la malla rotada, incluidos extremos de láminas y lados de los triángulos.

    Un disco convexo por árbol cubre también la copa lejana (radio 0,44 × diámetro).
    El corredor es un prisma vertical ilimitado. La distancia se mide a segmentos completos.
    """
    if index is None or not len(instances):
        return 0
    import numpy as np
    radius = max((np.linalg.norm(mesh.arrays()[0][:, :2], axis=1).max()
                  for mesh, _ in primitives if not mesh.empty), default=0)
    if not radius:
        return 0
    points = shapely.points(instances[:, :2])
    distance = shapely.distance(points, index.geometries[index.nearest(points)])
    # clear_sites ya reservó 3,60 m. Margen adicional para la cuantización del GLB.
    limit = (distance - 3.55) / float(radius)
    if np.any(limit <= 0):
        raise ValueError("Tronco dentro del gálibo")
    count = int(np.count_nonzero(instances[:, 4] > limit))
    instances[:, 4] = np.minimum(instances[:, 4], limit)
    return count


def fit_estimated_widths(roads, features):
    """Ajusta solo estimaciones de calles lentas con una hilera OSM junto al borde.

    La calzada dibujada y su máscara se calculan después con el mismo ancho. Nunca
    se abre un agujero para plantar, ni se recorta un ancho medido o una ciclovía.
    """
    points = [f.geom for f in features if f.kind == "tree"]
    if len(points) < 2:
        return
    index = shapely.STRtree(points)
    candidates, rows = [], set()
    original = [road.width for road in roads]
    for road in roads:
        tags = road.feature.tags
        if (not road.oneway or road.lanes < 2 or "lanes" not in tags or "width" in tags
                or any(k.startswith("width:") for k in tags)
                or tags.get("bridge") not in (None, "no") or road.highway not in ("primary", "secondary", "tertiary", "residential")
                or tags.get("maxspeed") not in ("10", "20", "30")):
            continue
        half = road.width / 2
        minimum = 2.75 * road.lanes / 2
        if half <= minimum:
            continue
        nearby = index.query(road.line, predicate="dwithin", distance=half + 2)
        sides = {-1: [], 1: []}
        for i in nearby:
            p = points[i]
            distance = road.line.distance(p)
            if distance < minimum + 0.35:
                continue
            at = road.line.project(p)
            a = road.line.interpolate(max(0, at - 0.1))
            b = road.line.interpolate(min(road.line.length, at + 0.1))
            sign = (b.x-a.x)*(p.y-a.y) - (b.y-a.y)*(p.x-a.x)
            sides[1 if sign > 0 else -1].append((at, distance, i))
            candidates.append((road, distance, i))
        for row in sides.values():
            row.sort()
            for (a, da, i), (b, db, j) in zip(row, row[1:]):
                if 2 <= b - a <= 18 and abs(da - db) <= 1:
                    rows.update((k, tags.get("name"), road.lanes) for k in (i, j))
                    road.width = min(road.width, 2 * (min(da, db) - 0.35))
    # El mismo árbol puede bordear el extremo de dos segmentos de la misma vía.
    for road, distance, i in candidates:
        name = road.feature.tags.get("name")
        if name and (i, name, road.lanes) in rows:
            road.width = min(road.width, 2 * (distance - 0.35))
    for road, width in zip(roads, original):
        if road.width < width:
            road.fitted_width = True


def reconcile_orchards(nodes, planted):
    """Contrato de Crop_orchard de agricultura: observado > cultivo > relleno."""
    crops = [n for n in nodes if n.name in ("Crop_orchard", "Crop_orchard_far") and n.instances is not None]
    if not crops or not planted:
        return planted, 0
    import numpy as np
    observed = [p[:2] for p in planted if p[3] == "tree"]
    known = shapely.STRtree(shapely.points(observed)) if observed else None
    omitted, remaining = 0, []
    for node in crops:
        if known is not None:
            pts = shapely.points(node.instances[:, :2])
            keep = shapely.distance(pts, known.geometries[known.nearest(pts)]) >= 3
            omitted += int((~keep).sum())
            node.instances = node.instances[keep]
        if len(node.instances):
            remaining.append(node.instances[:, :2])
    if remaining:
        index = shapely.STRtree(shapely.points(np.vstack(remaining)))
        points = shapely.points([p[:2] for p in planted])
        gap = shapely.distance(points, index.geometries[index.nearest(points)])
        planted = [p for p, d in zip(planted, gap) if p[3] == "tree" or d >= 3]
    nodes[:] = [n for n in nodes if not any(n is crop and not len(crop.instances) for crop in crops)]
    return planted, omitted


def protect_roads(index, primitives, instances, *, clearance=4.2, margin=0.05):
    """Limit the horizontal scale using only geometry below a 4.2 m local road envelope.

    The tallest fleet vehicle is 4 m. Allow for the road surface and GLB quantization.
    A circular bound is independent of the instance yaw. Include edges crossing the
    height plane, even when the only vertex below the plane is next to the trunk.
    """
    if index is None or not len(instances):
        return 0
    import numpy as np
    faces = []
    for mesh, _ in primitives:
        if not mesh.empty:
            pos, _, _, _, idx = mesh.arrays()
            faces.append(pos[idx.reshape(-1, 3)])
    if not faces:
        return 0
    tris = np.concatenate(faces)
    vertices = tris.reshape(-1, 3)
    radius = np.linalg.norm(vertices[:, :2], axis=1)
    points = shapely.points(instances[:, :2])
    gap = shapely.distance(points, index.geometries[index.nearest(points)]) - margin
    near = np.flatnonzero((gap > 0) & (gap < radius.max() * instances[:, 4]))
    if not len(near):
        return 0
    # Round upwards in model space to reuse cuts for similar heights.
    cuts = np.ceil(clearance / instances[near, 5] * 20) / 20
    ends = np.roll(tris, -1, axis=1).reshape(-1, 3)
    changed = 0
    for z in np.unique(cuts):
        group = near[cuts == z]
        extent = radius[vertices[:, 2] <= z].max(initial=0)
        cross = (vertices[:, 2] < z) != (ends[:, 2] < z)
        if np.any(cross):
            a = vertices[cross]
            delta = ends[cross] - a
            xy = a[:, :2] + delta[:, :2] * ((z - a[:, 2]) / delta[:, 2])[:, None]
            extent = max(extent, np.linalg.norm(xy, axis=1).max())
        if extent > 0:
            cap = gap[group] / extent
            changed += int(np.count_nonzero(instances[group, 4] > cap))
            instances[group, 4] = np.minimum(instances[group, 4], cap)
    return changed


def raised_crown(primitives, height, minimum, base=None, clearance=4.35):
    """Shared street-tree variant with a longer clear stem and unchanged total height."""
    import numpy as np
    from .gltf import MeshBuilder
    base = height * 0.18 if base is None else base
    target = max(base, height * (clearance / minimum))
    lower = target / base
    upper = (height - target) / (height - base)
    result = []
    for mesh, material in primitives:
        pos, normal, uv, colour, idx = mesh.arrays()
        z = pos[:, 2]
        scale = np.where(z <= base, lower, upper)
        pos[:, 2] = np.where(z <= 0, z, target + (z - base) * scale)
        normal[:, 2] /= scale
        normal /= np.maximum(1e-8, np.linalg.norm(normal, axis=1, keepdims=True))
        new = MeshBuilder()
        new.add(pos, normal, idx, uv, colour, mesh.attributes())
        result.append((new, material))
    return result


def street_batches(index, label, primitives, instances, model_height, lift):
    """Retain instancing and avoid narrowing the whole crown because of one low branch."""
    if index is None:
        return [(label, primitives, instances)], 0
    width = instances[:, 4].copy()
    count = protect_roads(index, primitives, instances)
    groups = []
    if count and lift:
        height = instances[:, 5] * model_height
        raise_stem = (instances[:, 4] < 0.8 * width) & (height >= 5.5)
        # Share at most two variants. Shorter trees need a larger clear fraction.
        for suffix, mask in (("_raised_low", raise_stem & (height < 9)),
                             ("_raised_high", raise_stem & (height >= 9))):
            if mask.any():
                variant = raised_crown(primitives, model_height, height[mask].min())
                batch = instances[mask]
                batch[:, 4] = width[mask]
                protect_roads(index, variant, batch)
                groups.append((label + suffix, variant, batch))
        instances = instances[~raise_stem]
    if len(instances):
        groups.append((label, primitives, instances))
    return groups, count


def protect_structures(nodes, directional=False):
    """Bound near and distant crowns against static built surfaces in height bands."""
    import numpy as np
    groups = [n for n in nodes if n.name.startswith("Trees_") and n.instances is not None and len(n.instances)]
    if not groups:
        return 0
    structures = [n for n in nodes if n.name.startswith(("Buildings_", "Details_", "HouseFront_", "Barriers", "FrontFences_", "PlatformRoofs", "QuayWalls"))]
    if not structures:
        return 0
    # Per-model radial bounds cover every yaw. Keep a high overhang above a low wall.
    bands = 32
    profiles, heights = [], []
    for node in groups:
        triangles = []
        for mesh, _ in node.primitives:
            if not mesh.empty:
                pos, _, _, _, indices = mesh.arrays()
                triangles.append(pos[indices.reshape(-1, 3)])
        faces = np.concatenate(triangles)
        height = faces[:, :, 2].max()
        heights.append(height)
        # Bound each edge through every band it crosses, not just at the endpoints.
        points = faces.reshape(-1, 3)
        ends = np.roll(faces, -1, axis=1).reshape(-1, 3)
        radius = np.linalg.norm(points[:, :2], axis=1)
        profile = np.zeros(bands)
        np.maximum.at(profile, np.clip((points[:, 2] * bands / height).astype(int), 0, bands - 1), radius)
        for i in range(1, bands):
            z = i * height / bands
            cross = (points[:, 2] < z) != (ends[:, 2] < z)
            if cross.any():
                start = points[cross]
                delta = ends[cross] - start
                xy = start[:, :2] + delta[:, :2] * ((z - start[:, 2]) / delta[:, 2])[:, None]
                profile[i-1:i+1] = np.maximum(profile[i-1:i+1], np.linalg.norm(xy, axis=1).max())
        if not node.name.startswith("Trees_shrub"):
            base = 0.71 if node.name.startswith("Trees_palm") else (0.1 if node.name.startswith(("Trees_cypress", "Trees_conifer")) else 0.34)
            lo = int(base * bands)
            profile[:lo] = np.maximum(profile[:lo], height * (0.04 if "_stout" in node.name else 0.019))
            profile[lo:] = np.maximum(profile[lo:], np.ptp(points[:, :2], axis=0).max() * 0.44)
        profiles.append(profile)
    inst = np.vstack([n.instances[:, :6] for n in groups])
    model = np.repeat(np.arange(len(groups)), [len(n.instances) for n in groups])
    points = shapely.points(inst[:, :2])
    index = shapely.STRtree(points)
    heights = np.asarray(heights)[model] * inst[:, 5]
    profiles = np.asarray(profiles)
    limits = inst[:, 4].copy()
    reach = np.max(profiles.max(axis=1)[model] * limits) + 0.05
    cuts = []
    # Stream the static geometry. Never retain a second city-wide mesh.
    for node in structures:
        for mesh, _ in node.primitives:
            if mesh.empty:
                continue
            pos, _, _, _, indices = mesh.arrays()
            for offset in range(0, len(indices), 3 * 8192):
                tri = pos[indices[offset:offset+3*8192].reshape(-1, 3)]
                outlines = shapely.convex_hull(shapely.polygons(tri[:, :, :2]))
                face, tree = index.query(outlines, predicate="dwithin", distance=reach)
                if not len(tree):
                    continue
                dist = shapely.distance(points[tree], outlines[face])
                low = tri[:, :, 2].min(axis=1)[face] - inst[tree, 2]
                high = tri[:, :, 2].max(axis=1)[face] - inst[tree, 2]
                active = (low <= heights[tree]) & (high > 0.05) & (dist > 0.05)
                cap = np.full(len(tree), np.inf)
                for i in range(bands):
                    use = active & (low * bands <= (i+1) * heights[tree]) & (high * bands >= i * heights[tree])
                    if use.any():
                        t = tree[use]
                        cap[use] = np.minimum(cap[use], (dist[use] - 0.04) / np.maximum(profiles[model[t], i], 1e-8))
                np.minimum.at(limits, tree, cap)
                if directional:
                    # Retain only actual constraints, not every broad-phase hit.
                    need = cap < inst[tree, 4]
                    if need.any():
                        cuts.append((tree[need], cap[need], tri[face[need], :, :2]))
    oriented = np.zeros(len(inst), dtype=bool)
    extent = profiles.max(axis=1)[model]
    if cuts:
        ids, choice, triangles = (np.concatenate(parts) for parts in zip(*cuts))
        first = np.full(len(inst), len(ids), dtype=int)
        tight = (choice <= limits[ids]+1e-7) & (choice < .8*inst[ids, 4])
        np.minimum.at(first, ids[tight], np.flatnonzero(tight))
        active = first < len(ids)
        if active.any():
            # The separating plane at the most restrictive surface defines local +X.
            target = shapely.convex_hull(shapely.multipoints(triangles[first[active]]))
            nearest = shapely.shortest_line(points[active], target)
            axis = np.zeros((len(inst), 2))
            axis[active] = shapely.get_coordinates(nearest)[1::2] - inst[active, :2]
            axis[active] /= np.linalg.norm(axis[active], axis=1, keepdims=True)
            offset = triangles - inst[ids, None, :2]
            plane = np.einsum("ijk,ik->ij", offset, axis[ids]).min(1)
            # Every face must be clear by radial separation or by a separating plane.
            allowed = inst[:, 4].copy()
            np.minimum.at(allowed, ids, np.maximum(choice, (plane-.04)/np.maximum(.08*extent[ids], 1e-8)))
            oriented = active & (allowed > 1.25*limits)
    start = 0
    for node in groups:
        end = start + len(node.instances)
        node.instances[:, 4] = limits[start:end]
        use = oriented[start:end]
        if use.any() and not node.name.startswith("Trees_shrub"):
            from .gltf import Node
            batch = node.instances[use]
            batch[:, 4] = allowed[start:end][use]
            direction = axis[start:end][use]
            batch[:, 3] = np.arctan2(direction[:, 1], direction[:, 0])
            prims = _prune_side(node.primitives, .08*extent[start])
            if use.all():
                node.name += "_pruned"
                node.primitives, node.instances = prims, batch
            else:
                node.instances = node.instances[~use]
                nodes.append(Node(node.name+"_pruned", prims, batch))
        start = end
    return int(np.count_nonzero(limits < inst[:, 4]))


def _prune_side(prims, limit):
    """One shared variant. Compress the branches facing the wall, retaining the free side."""
    import numpy as np
    from .gltf import MeshBuilder
    variant = []
    for part, mat in prims:
        if part.empty:
            continue
        pos, normal, uv, colour, idx = part.arrays()
        # Compress toward the wall gradually, leaving bark near the axis intact.
        x = pos[:, 0]
        mask = x > .5 * limit
        x[mask] = .5 * limit + .04 * (x[mask] - .5 * limit)
        normal[mask, 0] /= .04
        normal[mask] /= np.maximum(1.e-8, np.linalg.norm(normal[mask], axis=1, keepdims=True))
        new = MeshBuilder()
        new.add(pos, normal, idx, uv, colour, part.attributes())
        variant.append((new, mat))
    return variant


def walk_index(nodes):
    import numpy as np
    parts = []
    for node in nodes:
        if node.name.startswith(("Paths", "Sidewalks", "Platforms")) and node.instances is None:
            for mesh, _ in node.primitives:
                if not mesh.empty:
                    pos, _, _, _, idx = mesh.arrays()
                    parts.append(pos[idx.reshape(-1, 3)])
    if not parts:
        return None
    tri = np.concatenate(parts)
    hull = shapely.convex_hull(shapely.multipoints(tri[:, :, :2]))
    return shapely.STRtree(hull), tri[:, :, 2].min(1), tri[:, :, 2].max(1)


def walk_batches(index, batches, materials, stats):
    """Raise low foliage over nearby pedestrian surfaces without relocating surveyed stems."""
    import numpy as np
    for name, prims, inst in batches:
        if index is None or "_raised" in name or not name.startswith(("Trees_broadleaf_", "Trees_conifer_")):
            yield name, prims, inst
            continue
        leaf = [m.arrays()[0] for m, k in prims if not m.empty and materials[k].name.startswith(("Leaf", "Leaves", "Needle"))]
        if not leaf:
            yield name, prims, inst
            continue
        pts = np.vstack(leaf)
        height = max(m.arrays()[0][:, 2].max() for m, _ in prims if not m.empty)
        low = pts[:, 2].min()
        radius = np.linalg.norm(pts[:, :2], axis=1).max()
        spatial, bottom, top = index
        ids, faces = spatial.query(shapely.points(inst[:, :2]), predicate="dwithin", distance=radius * inst[:, 4])
        mask = np.zeros(len(inst), dtype=bool)
        base = inst[ids, 2]
        keep = (bottom[faces] < base + 0.35) & (top[faces] > base - 0.35)
        mask[ids[keep]] = True
        mask &= (inst[:, 5] * low < 2.6) & (inst[:, 5] * height > 3.7) & (low > 0)
        if mask.any():
            batch = inst[mask]
            variant = raised_crown(prims, height, height * batch[:, 5].min(), low, 2.6)
            yield name + "_walk", variant, batch
            stats["walk_crowns_raised"] = stats.get("walk_crowns_raised", 0) + len(batch)
        if not mask.all():
            yield name, prims, inst[~mask]
