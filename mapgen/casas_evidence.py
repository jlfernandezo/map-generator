"""Asociación conservadora de evidencia de viviendas a polígonos georreferenciados."""
from collections import defaultdict

import numpy as np
import shapely
from shapely import affinity

from . import roofs


def match_addresses(elements, references):
    """Solo coincidencia única de calle y número dentro del área de la fuente.

    El resultado se puede incorporar a rules.tags. Nunca se copian fotos, datos
    personales ni etiquetas de una parcela a la casa siguiente.
    """
    index = defaultdict(list)
    for item in elements:
        tags = item.get("tags", {})
        if item["type"] == "way" and tags.get("building") and tags.get("addr:housenumber"):
            index[(tags.get("addr:street", "").casefold(), tags["addr:housenumber"])].append(item)
    updates = {}
    for ref in references:
        west, south, east, north = ref["bbox"]
        found = [f for f in index[ref["street"].casefold(), ref["number"]]
                 if f.get("geometry") and all(west <= p["lon"] <= east and south <= p["lat"] <= north for p in f["geometry"])]
        if len(found) != 1:
            continue
        f = found[0]
        extra = {"mapgen:house_source": ref["url"]}
        for key in ("balcony", "porch", "building:levels"):
            if key in ref:
                extra["mapgen:observed:" + key] = str(ref[key])
        updates["way/" + str(f["id"])] = extra
    return updates


def pixels(ref, polygon):
    """Sólo centros de píxel interiores al polígono. No expandir hacia otro lote."""
    if ref is None or polygon.is_empty:
        return None
    image, (x0, y0, x1, y1) = ref
    h, w = image.shape[:2]
    dx, dy = (x1 - x0) / w, (y1 - y0) / h
    left, low, right, high = polygon.bounds
    if dx > 1.1 or dy > 1.1 or left < x0 or right > x1 or low < y0 or high > y1:
        return None
    c0, r0 = int((left - x0) / dx), int((y1 - high) / dy)
    c1, r1 = int(np.ceil((right - x0) / dx)), int(np.ceil((y1 - low) / dy))
    # Acotar también en escenas con imágenes locales de resolución centimétrica.
    stride = max(1, int(max(r1-r0, c1-c0) / 72))
    rows, cols = np.mgrid[r0:min(h, r1):stride, c0:min(w, c1):stride]
    x, y = x0 + (cols+.5)*dx, y1 - (rows+.5)*dy
    keep = shapely.contains_xy(polygon, x, y)
    if keep.sum() < 8:
        return None
    return np.column_stack((x[keep], y[keep])), image[rows[keep], cols[keep], :3].astype(float)


def green(rgb):
    red, g, blue = rgb.T
    return (g > red * 1.08) & (g > blue * 1.08) & (2*g - red - blue > 19)


def roof(ref, poly):
    """Detectar un cambio de luminosidad sostenido entre aguas, no una altura."""
    if ref is None:
        return {}
    interior = poly.buffer(-.62)
    sample = pixels(ref, interior)
    if sample is None:
        return {}
    xy, rgb = sample
    good = ~green(rgb) & (rgb.mean(axis=1) > 38) & (rgb.mean(axis=1) < 249)
    if good.sum() < .65 * len(rgb):
        return {}
    info = {"roof_rgb": np.median(rgb[good], axis=0).astype(int).tolist(), "roof_samples": int(good.sum())}
    centre, u, v, a, b = roofs.axes(poly)
    if poly.interiors or poly.area < .82 * 4*a*b:
        return info
    along, across = (xy[good] - centre) @ u / a, (xy[good] - centre) @ v / b
    lum = rgb[good].mean(axis=1)
    for axis, ridge, slope in (("along", along, across), ("across", across, along)):
        # Exigir el mismo signo en ambos extremos y descartar sombras de lindero.
        differences = []
        for half in (-1, 1):
            sides = [lum[(ridge * half > 0) & (slope * sign > .12) & (slope * sign < .76)] for sign in (-1, 1)]
            if min(map(len, sides)) < 3:
                break
            differences.append(np.median(sides[1]) - np.median(sides[0]))
        if len(differences) == 2 and np.prod(differences) > 0 and min(map(abs, differences)) >= 17:
            if "possible_ridge" in info:
                info.pop("possible_ridge")
                break
            info["possible_ridge"] = axis
    return info


def garden(ref, lot):
    sample = pixels(ref, lot.yard)
    if sample is None:
        return {}
    xy, rgb = sample
    visible = rgb.mean(axis=1) > 28
    if visible.sum() < 8:
        return {}
    leaves = green(rgb)
    share = float(leaves[visible].mean())
    result = {"green_share": round(share, 2)}
    if share > .42:
        lot.ground = "grass"
    elif share < .12 and np.median(rgb[visible].mean(axis=1)) > 100:
        lot.ground = "paving"
        lot.shrubs.clear()
    if leaves.sum() >= 4:
        spots = xy[leaves]
        safe = lot.yard.buffer(-.75).difference(lot.house.buffer(1.8))
        if lot.paving is not None:
            safe = safe.difference(lot.paving.buffer(.7))
        candidates = spots[shapely.contains_xy(safe, *spots.T)]
        if len(candidates):
            result["vegetation_xy"] = candidates[np.argmin(np.linalg.norm(candidates-spots.mean(axis=0), axis=1))].round(2).tolist()
    return result


def verge(footpath, carriage, paths, lots, reference):
    """Copas probables en la franja exterior de veredas separadas.

    Solo reservar puntos entre calzada y vereda. No tomar un césped uniforme
    como arbolado. El filtro de árboles de la escena descarta duplicados.
    """
    if footpath is None or footpath.is_empty or carriage is None or carriage.is_empty:
        return []
    candidates = []
    for lot in lots:
        if not footpath.intersects(lot.yard.buffer(1)):
            continue
        p = lot.house.centroid
        ref = reference(p.x, p.y)
        if ref is None:
            continue
        strip = footpath.intersection(lot.yard.buffer(3))
        if strip.is_empty:
            continue
        a = shapely.shortest_line(strip, carriage)
        if not 1.7 < a.length < 6:
            continue
        xy = np.array(a.coords)
        # Examinar toda la franja del lote: el punto más próximo puede ser una esquina.
        band = affinity.translate(strip, *((xy[1]-xy[0])*.5)).difference(footpath.buffer(.45))
        if paths is not None:
            band = band.difference(paths.buffer(.55))
        sample = pixels(ref, band.difference(carriage.buffer(.7)))
        if sample is None:
            continue
        centres, rgb = sample
        foliage = green(rgb) & (rgb.mean(axis=1) < 100)
        if foliage.sum() < 5 or foliage.mean() < .33 or rgb.std(axis=0).max() < 7:
            continue
        spots = centres[foliage]
        x, y = spots[np.argmin(np.linalg.norm(spots - spots.mean(axis=0), axis=1))]
        if not any((px-x)**2 + (py-y)**2 < 36 for px, py, *_ in candidates):
            candidates.append((float(x), float(y), {"height": "6.8", "leaf_type": "broadleaved"},
                               "street", None, lot.osm_id))
    return candidates
