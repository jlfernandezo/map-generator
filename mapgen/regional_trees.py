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

LICENSES = ("CC0-1.0", "CC-BY-4.0", "ODbL-1.0", "OGL-UK-3.0")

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


def observations(path, proj, area, osm):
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
