"""Parcelas agrícolas. La evidencia determina la clase, el detalle es ilustrativo."""

import itertools
import json
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely as sh
from PIL import Image
from shapely.geometry import shape

from . import catalog, layers, textures, trees, water
from .gltf import MeshBuilder, Node
from .osm import Feature, parse_length

LICENSES = {"CC0-1.0", "PDM-1.0", "CC-BY-4.0", "ODbL-1.0"}
# Distancia entre filas y altura de referencia (m), no identificación botánica.
ROWS = {"vineyard": (2.5, 1.45), "orchard": (5.0, 3.1), "rows": (0.8, 0.52), "ploughed": (0.45, 0.09)}
PALETTE = {
    "vineyard": (144, 128, 88),
    "orchard": (116, 125, 72),
    "rows": (139, 113, 76),
    "ploughed": (124, 91, 62),
    "farmland": (157, 146, 93),
    "meadow": (112, 139, 69),
    "greenhouse_horticulture": (157, 154, 127),
}


def greenhouse(f):
    return f.tags.get("building:part", f.tags.get("building")) in ("greenhouse", "polytunnel")


def classify(t):
    use = t.get("landuse")
    if use not in ("farmland", "greenhouse_horticulture", "meadow", "vineyard", "orchard"):
        return None
    if use == "farmland":
        if t.get("surface") in ("ploughed", "plowed") or t.get("state") == "ploughed":
            return "ploughed"
        if t.get("rows") == "yes" or t.get("row_spacing") or t.get("crop") in ("maize", "potato", "potatoes", "corn"):
            return "rows"
    return use if use in PALETTE else None


def _credit(data):
    if not data.get("source") or data.get("license") not in LICENSES:
        raise ValueError("Agricultura: indique source y una licencia documentada en docs/agriculture")
    return f"{data['source']} ({data['license']})"


def _roof_pattern(poly, rgb, bounds, frame):
    """Buscar una trama repetida en uno de los dos ejes de la huella.

    La ortofoto puede mostrar líneas de ventilación en vez de cumbreras.
    El período solo guía el módulo visual, nunca crea un invernadero.
    """
    x0, y0, x1, y1 = bounds
    dx, dy = (x1 - x0) / rgb.shape[1], (y1 - y0) / rgb.shape[0]
    if max(dx, dy) > 0.55:
        return None
    a, b, c, d = poly.bounds
    x = np.arange(max(a, x0), min(c, x1), dx)
    y = np.arange(max(b, y0), min(d, y1), dy)
    if min(len(x), len(y)) < 32:
        return None
    xx, yy = np.meshgrid(x, y)
    keep = sh.contains_xy(poly.buffer(-1), xx, yy)
    if keep.sum() < 1024:
        return None
    pts = np.column_stack([xx[keep], yy[keep]])
    levels = rgb[
        np.clip(((y1 - pts[:, 1]) / dy).astype(int), 0, len(rgb) - 1),
        np.clip(((pts[:, 0] - x0) / dx).astype(int), 0, rgb.shape[1] - 1),
    ].mean(axis=1)
    peaks = []
    for axis in (frame[:, 1], frame[:, 0]):
        u = pts @ axis
        bins = ((u - u.min()) / 0.4).astype(int)
        counts = np.bincount(bins)
        valid = counts > counts.max() * 0.4
        profile = np.bincount(bins, levels) / np.maximum(counts, 1)
        signal = np.where(valid, profile - np.mean(profile[valid]), 0)
        power = np.abs(np.fft.rfft(signal * np.hanning(len(signal)))) ** 2
        freq = np.fft.rfftfreq(len(signal), 0.4)
        mask = (freq >= 1 / 12) & (freq <= 1 / 3) & (freq * (u.max() - u.min()) >= 5)
        if not mask.any():
            continue
        idx = np.argmax(power * mask)
        fraction = power[idx] / max(1.0, power[1:].sum())
        amplitude = np.sqrt(power[idx]) / len(signal)
        if fraction > 0.14 and amplitude > 1.2:
            peaks.append((amplitude, 1 / freq[idx], math.degrees(math.atan2(-axis[1], axis[0])) % 180))
    if not peaks:
        return None
    peaks.sort(reverse=True)
    if len(peaks) > 1 and peaks[1][0] > 0.7 * peaks[0][0]:
        return None
    return peaks[0][1:]


def read(path, proj, area, houses=()):
    """GeoJSON WGS84. El mosaico RGB norte arriba solo ajusta el tono dentro de cada parcela."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf8"))
    source = _credit(data)
    ortho = data.get("ortho")
    if ortho:
        credit = _credit(ortho)
        w, s, e, n = ortho["bbox"]
        x0, y0 = proj.to_local(s, w)
        x1, y1 = proj.to_local(n, e)
        photo = (path.parent / ortho["file"]).resolve()
        if photo.parent != path.resolve().parent or x1 <= x0 or y1 <= y0:
            raise ValueError("Ortofoto: use un archivo vecino y bbox oeste,sur,este,norte")
        with Image.open(photo) as img:
            img.thumbnail((1024, 1024))
            rgb = np.asarray(img.convert("RGB"))
        for house in houses:
            # Copia local, sin cambiar la ficha de edificio de otras capas.
            if not house.geom.intersects(area):
                continue
            pattern = _roof_pattern(house.geom, rgb, (x0, y0, x1, y1), axes(house.geom, house.tags))
            if pattern and "row_direction" not in house.tags and "roof:direction" not in house.tags:
                house.tags = dict(house.tags, _ortho=credit, row_direction=pattern[1])
                house.tags.setdefault("bay_width", pattern[0])
    fields = []
    for i, feature in enumerate(data["features"]):
        t = {
            k: v
            for k, v in (feature.get("properties") or {}).items()
            if not k.startswith("_") and isinstance(v, (int, float, str))
        }
        if not classify(t) or not feature.get("geometry"):
            continue
        geo = shape(feature["geometry"])
        local = sh.transform(geo, lambda xy: np.column_stack(proj.to_local(xy[:, 1], xy[:, 0])))
        for poly in layers.polygons_of(sh.make_valid(local)):
            if not poly.intersects(area):
                continue
            tags = dict(t, _credit=source, _ref=str(feature.get("id", i)))
            if ortho:
                a, b, c, d = poly.intersection(area).bounds
                x, y = np.meshgrid(np.linspace(a, c, 24), np.linspace(b, d, 24))
                ok = sh.contains_xy(poly, x, y) & (x >= x0) & (x < x1) & (y > y0) & (y <= y1)
                if ok.sum() >= 16:
                    pixels = rgb[
                        ((y1 - y[ok]) * len(rgb) / (y1 - y0)).astype(int),
                        ((x[ok] - x0) * rgb.shape[1] / (x1 - x0)).astype(int),
                    ]
                    tags.update(_rgb=np.median(pixels, axis=0), _ortho=credit)
            fields.append(Feature("ground", poly, tags, -i - 1))
    return fields


def _bearing(tags):
    try:
        if "row_direction" in tags:
            degrees = float(tags["row_direction"])
        elif "roof:direction" in tags:
            degrees = float(tags["roof:direction"]) + 90
        else:
            return None
        if math.isfinite(degrees):
            return math.radians(degrees % 180)
    except (ValueError, TypeError):
        pass
    return None


def axes(poly, tags):
    """Filas a lo largo del eje mayor salvo rumbo explícito (grados desde el norte)."""
    edges = np.diff(np.array(poly.minimum_rotated_rectangle.exterior.coords), axis=0)
    u = edges[np.argmax(np.linalg.norm(edges, axis=1))]
    u /= np.linalg.norm(u)
    if u[0] < 0:
        u = -u
    a = _bearing(tags)
    if a is not None:
        u = np.array([math.sin(a), math.cos(a)])
    return np.array([u, [-u[1], u[0]]]).T


@lru_cache(maxsize=12)
def surface(kind):
    """Relieve periódico, tierra granulada y variaciones de humedad."""
    rng = np.random.default_rng(931)
    y, x = np.mgrid[:256, :256] * (2 * np.pi / 256)
    grain = rng.normal(0, 1, x.shape)
    mottling = sum(np.sin(x * i + y * j + rng.uniform(0, 6)) for i, j in [(2, 3), (5, -4), (11, 1), (25, 9)])
    if kind in ("film", "glass"):
        frame = (np.cos(x * 4) > 0.974) | (np.cos(y * 3) > 0.985)
        value = np.where(frame, 90, 215 + 6 * mottling + 2 * grain)
        base = value[..., None] * [0.84, 0.95, 0.98]
        bump = frame * 45 + 110 + mottling * 2
        rough = np.where(frame, 150, 58 if kind == "glass" else 99)
    else:
        ridge = np.cos(y * 4) if kind in ROWS else np.zeros_like(x)
        value = 1 + 0.14 * grain + 0.058 * mottling + 0.19 * ridge
        base = value[..., None] * PALETTE[kind]
        bump = 126 + grain * 12 + ridge * 65 + 7 * mottling
        rough = 215 + 12 * grain + 7 * mottling
    orm = np.stack([np.full_like(x, 255), rough, np.zeros_like(x)], axis=-1)
    return {
        "image": textures._encode(base),
        "normal_image": catalog.normal_from_height(bump, 1.1),
        "orm_image": textures._encode(orm),
        "repeat": True,
        "roughness": 1.0,
    }


def _dimension(tags, name, default, low, high):
    value = parse_length(str(tags.get(name, "")))
    return value if value and low <= value <= high else default


def _ground(mesh, g, hf, uv, tint):
    # Recortar contra los triángulos reales del terreno, también en pendientes y agujeros.
    a, b, c, d = g.bounds
    xs = hf.x0 + hf.dx * np.arange(math.floor((a - hf.x0) / hf.dx), math.ceil((c - hf.x0) / hf.dx))
    ys = hf.y0 + hf.dy * np.arange(math.floor((b - hf.y0) / hf.dy), math.ceil((d - hf.y0) / hf.dy))
    for start in range(0, len(ys), 32):
        xy = np.stack(np.meshgrid(xs, ys[start : start + 32]), axis=-1).reshape(-1, 2)
        corners = xy[:, None, :] + np.array([[0, 0], [hf.dx, 0], [hf.dx, hf.dy], [0, hf.dy]])
        tris = sh.polygons(corners[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3, 2))
        sh.prepare(g)
        full = sh.contains(g, tris)
        interior = corners[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3, 2)[full].reshape(-1, 2)
        pts, ids = [interior], [np.arange(len(interior))]
        count = len(interior)
        for cut in sh.intersection(tris[~full & sh.intersects(g, tris)], g):
            for part in layers.polygons_of(cut, 1e-8):
                v, idx = layers.triangulate(part)
                pts.append(v)
                ids.append(idx + count)
                count += len(v)
        if count:
            v = np.concatenate(pts)
            z = hf.sample(*v.T)
            normal = np.column_stack(
                [
                    (hf.sample(v[:, 0] - 0.5, v[:, 1]) - hf.sample(v[:, 0] + 0.5, v[:, 1])),
                    (hf.sample(v[:, 0], v[:, 1] - 0.5) - hf.sample(v[:, 0], v[:, 1] + 0.5)),
                    np.ones(len(z)),
                ]
            )
            normal /= np.linalg.norm(normal, axis=1)[:, None]
            mesh.add(np.column_stack([v, z + 0.046]), normal, np.concatenate(ids), v @ uv, tint)


def _plant(kind, distant):
    """Unidad de hilera. Copa baja de huerto sin generar árboles de calle."""
    mesh = MeshBuilder()
    orchard = kind == "orchard"
    count = 9 if orchard and not distant else 4
    angle = np.arange(count) * 2 * np.pi / count + (0 if orchard else np.pi / 4)
    ring = np.column_stack([np.cos(angle), np.sin(angle)])
    if not orchard:
        ring *= [math.sqrt(2), 0.34]
    profile = (
        [(0.49, 0.21), (1.0, 0.52), (0.82, 0.83), (0.29, 1.0)]
        if orchard
        else [(0.48, -0.05), (1.0, 0.47), (0.92, 0.83), (0.4, 1.0)]
    )
    if distant:
        profile = [(0.58, 0.13 if orchard else -0.05), (1.0, 0.63), (0.32, 1.0)]
    for i, (r, z) in enumerate(profile):
        pos = np.column_stack([ring * r, np.full(count, z)])
        if orchard and not distant:
            pos[:, :2] *= (0.89 + 0.11 * np.sin(angle * 4 + 2 * i))[:, None]
            pos[:, 2] += 0.065 * np.cos(angle * 3 + i)
        normal = np.column_stack([ring, np.full(count, z * 2 - 1)])
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        idx = []
        if i < len(profile) - 1:
            for j in range(count):
                k = (j + 1) % count
                idx += [j, k, k + count, j, k + count, j + count]
        else:
            for j in range(1, count - 1):
                idx += [0, j, j + 1]
        mesh.add(pos, normal, idx, pos[:, :2] + z, (0.38 + i * 0.18,) * 3)
    if orchard:
        layers.add_cylinder(mesh, (0, 0), 0.065, -0.04, 0.42, (0.36, 0.19, 0.09), sides=5)
    return mesh


def _plants(g, kind, frame, height, spacing, hf, budget):
    radius = min(spacing * 0.39, 1.85 if kind == "orchard" else 1.05)
    inside = g.buffer(-radius * 1.05 - 0.04)
    if inside.is_empty or budget <= 0:
        return []
    coords = sh.get_coordinates(inside) @ frame
    a, b = coords.min(axis=0)
    c, d = coords.max(axis=0)
    step = radius * (2.35 if kind == "orchard" else 1.45)
    rows = []
    for y in np.arange(math.ceil(b / spacing) * spacing, d, spacing):
        x = np.arange(math.ceil(a / step) * step, c, step)
        xy = np.column_stack([x, np.full(len(x), y)]) @ frame.T
        xy = xy[sh.contains_xy(inside, *xy.T)][: budget - len(rows)]
        if not len(xy):
            continue
        noise = np.sin(xy @ [16.31, 7.49])
        z = hf.sample(*xy.T)
        angle = math.atan2(*frame[:, 0][::-1])
        yaw = angle + noise if kind == "orchard" else np.full(len(xy), angle)
        rows.extend(np.column_stack([xy, z, yaw, radius * (0.92 + 0.08 * noise), height * (1 + 0.13 * noise)]))
        if len(rows) >= budget:
            break
    return rows


def _furrows(mesh, g, frame, spacing, hf, tint, budget):
    """Caballones de primer plano. Descartar módulos que no quepan enteros."""
    half = min(0.28, 0.42 * spacing)
    a, b = (sh.get_coordinates(g) @ frame).min(axis=0)
    c, d = (sh.get_coordinates(g) @ frame).max(axis=0)
    count = 0
    sh.prepare(g)
    for y in np.arange(math.ceil(b / spacing) * spacing, d, spacing):
        x = np.arange(math.ceil(a / 2) * 2, c, 2)
        # Cada módulo de dos metros cabe incluso en parcelas cóncavas.
        xy = np.stack(np.meshgrid([0, 2], [-half, 0, half]), axis=-1).reshape(-1, 2)
        v = (np.column_stack([x, np.full(len(x), y)])[:, None, :] + xy) @ frame.T
        keep = sh.contains(g, sh.polygons(v[:, [0, 1, 5, 4]]))
        pts = v[keep][: budget - count].reshape(-1, 2)
        if not len(pts):
            continue
        n = len(pts) // 6
        z = hf.sample(*pts.T) + np.tile([0.044, 0.044, 0.13, 0.13, 0.044, 0.044], n)
        ids = 6 * np.arange(n)[:, None] + [0, 1, 3, 0, 3, 2, 2, 3, 5, 2, 5, 4]
        mesh.add(np.column_stack([pts, z]), layers.UP, ids, pts @ frame / [8, spacing * 4], tint)
        count += n
        if count >= budget:
            break
    return count


def _house(mesh, posts, g, original, frame, hf, tags):
    """Secciones de cubierta recortadas contra la huella. Los patios permanecen abiertos."""
    tunnel = tags.get("roof:shape") in ("round", "barrel") or "polytunnel" in (
        tags.get("building"),
        tags.get("building:part"),
    )
    top = _dimension(tags, "height", 3.2 if tunnel else 4.8, 1.0, 20.0)
    rise = min(top * 0.55, _dimension(tags, "roof:height", 1.35 if tunnel else 0.95, 0.1, 6.0))
    if tags.get("roof:shape") == "flat":
        rise = 0.0
    a, b = (sh.get_coordinates(original) @ frame).min(axis=0)
    c, d = (sh.get_coordinates(original) @ frame).max(axis=0)
    bays = max(1, round((d - b) / _dimension(tags, "bay_width", 7.5 if tunnel else 6.4, 2.0, 18.0)))
    width = (d - b) / bays
    # La base sigue el terreno. Las cumbreras quedan a nivel en cada huella.
    centre = g.representative_point()
    level = float(hf.sample(centre.x, centre.y)) + top

    def roof(y):
        t = ((y - b) / width % 1) * 2 - 1
        return level - rise * (1 - np.sqrt(np.maximum(0, 1 - t * t)) if tunnel else np.abs(t))

    low, high = (sh.get_coordinates(g) @ frame)[:, 1].min(), (sh.get_coordinates(g) @ frame)[:, 1].max()
    delta = width / (6 if tunnel else 2)
    for j in range(math.floor((low - b) / delta), math.ceil((high - b) / delta)):
        lo = b + j * delta
        hi = lo + delta
        strip = sh.Polygon(np.array([[a - 1, lo], [c + 1, lo], [c + 1, hi], [a - 1, hi]]) @ frame.T)
        normal = np.r_[-frame[:, 1] * (roof(hi) - roof(lo)) / delta, 1.0]
        for part in layers.polygons_of(g.intersection(strip), 1e-8):
            v, idx = layers.triangulate(part)
            uv = v @ frame
            mesh.add(np.column_stack([v, roof(uv[:, 1])]), normal / np.linalg.norm(normal), idx, uv / [8, width])
    for part in layers.polygons_of(g):
        for ring in [part.exterior, *part.interiors]:
            points = np.asarray(ring.coords)
            for p, q in itertools.pairwise(points):
                length = np.linalg.norm(q - p)
                if length < 0.001:
                    continue
                y1, y2 = np.array([p, q]) @ frame[:, 1]
                cuts = (
                    np.arange(math.floor((min(y1, y2) - b) / delta) + 1, math.ceil((max(y1, y2) - b) / delta)) * delta
                    + b
                )
                t = np.linspace(0, 1, math.ceil(length / 4) + 1)
                if len(cuts):
                    t = np.unique(np.r_[t, (cuts - y1) / (y2 - y1)])
                xy = p + t[:, None] * (q - p)
                base = hf.sample(*xy.T)
                z = roof(xy @ frame[:, 1])
                normal = np.r_[(q - p)[::-1] * [1, -1] / length, 0.0]
                i = np.arange(len(t) - 1)
                idx = np.column_stack([i, i + 1, i + len(t), i + 1, i + 1 + len(t), i + len(t)])
                mesh.add(
                    np.vstack([np.column_stack([xy, base - 0.04]), np.column_stack([xy, z])]),
                    normal,
                    idx,
                    np.column_stack([np.tile(t * length / 8, 2), np.r_[base, z] / 4]),
                )
            # Montantes dentro del contorno, sin voladizos sobre las vías.
            for inner in layers.polygons_of(sh.Polygon(ring).buffer(-0.07)):
                line = inner.exterior
                for point in sh.line_interpolate_point(line, np.arange(0, line.length, 4)):
                    if g.contains(point) and g.boundary.distance(point) > 0.05:
                        xy = np.array([point.x, point.y])
                        layers.add_cylinder(
                            posts, xy, 0.045, float(hf.sample(*xy)), roof(xy @ frame[:, 1]), (0.38, 0.42, 0.43), sides=4
                        )
    return {
        "bays": bays,
        "bay_m": round(width, 2),
        "height_m": top,
        "roof": "flat" if not rise else "round" if tunnel else "gable",
    }


def build(nodes, material, fields, houses, features, exclude, area, hf, lat, date, visual, collision):
    obstacles = [g for g in exclude if g is not None and not g.is_empty]
    for f in features:
        if f.kind in ("building", "building_part") and not greenhouse(f):
            obstacles.append(f.geom)
        elif f.kind == "waterway":
            obstacles.append(f.geom.buffer(water.stream_width(f.tags) / 2))
        elif f.kind in ("rail", "road"):
            obstacles.append(f.geom.buffer(3 if f.kind == "rail" else _dimension(f.tags, "width", 3, 0.1, 100) / 2))
        elif (
            f.kind in ("platform", "wood", "park")
            or (f.kind == "ground" and not classify(f.tags))
            or greenhouse(f)
            and not houses
        ):
            obstacles.append(f.geom)
    index = sh.STRtree(obstacles)
    meshes, instances = defaultdict(MeshBuilder), defaultdict(list)
    report = []
    budget = {"low": 0, "high": 8000, "ultra": 12000}.get(visual, 4000)
    rails = [f.geom for f in features if f.kind == "rail"]
    focus = sh.union_all(rails) if rails else area.centroid
    near = focus.buffer(65 if visual != "ultra" else 120)
    relief = 3500 if visual != "low" else 0
    day = trees.parse_date(date)
    season = trees.season_name(day, lat) if day else None
    ranked = sorted(houses + fields, key=lambda f: (not greenhouse(f), "_credit" not in f.tags, f.geom.area, f.osm_id))
    parcels = sh.STRtree([f.geom for f in ranked])
    for i, f in enumerate(ranked):
        g = f.geom.intersection(area)
        if g.area < 0.01:
            continue
        blockers = list(index.geometries[index.query(g, predicate="intersects")])
        blockers.extend(ranked[k].geom for k in parcels.query(g, predicate="intersects") if k < i)
        if blockers:
            g = g.difference(sh.union_all(blockers))
        if g.area < 0.01:
            continue
        t = f.tags
        kind = "greenhouse" if greenhouse(f) else classify(t)
        frame = axes(f.geom, t)
        row = {
            "ref": t.get("_ref", f.osm_id),
            "source": t.get("_credit", "OpenStreetMap"),
            "kind": kind,
            "area_m2": round(g.area, 2),
            "centre_m": np.round(g.centroid.coords[0], 2).tolist(),
            "bearing_deg": round(math.degrees(math.atan2(*frame[:, 0])) % 180, 2),
            "orientation": "reported" if _bearing(t) is not None else "estimated",
        }
        report.append(row)
        if kind == "greenhouse":
            cover = "glass" if t.get("building:material", t.get("material")) == "glass" else "film"
            row.update(_house(meshes[cover], meshes["posts"], g, f.geom, frame, hf, t))
            row["cover_style"] = cover
            if "_ortho" in t:
                row.update(ortho=t["_ortho"], orientation="ortho_estimate")
            continue
        for key in ("crop", "trees", "year"):
            if key in t:
                row[key] = t[key]
        spacing, height = ROWS.get(kind, (2.0, 0))
        spacing = _dimension(t, "row_spacing", spacing, 0.25, 20)
        tint = np.ones(3) * (0.85 + 0.28 * layers._hash01(f.osm_id))
        if "_rgb" in t:
            tint *= np.clip(t["_rgb"] / PALETTE[kind], 0.65, 1.25)
            row["ortho"] = t["_ortho"]
        elif season in ("invierno", "otoño") and kind in ("meadow", "vineyard", "orchard"):
            tint *= [1.0, 0.84, 0.78]
        _ground(meshes[kind], g, hf, frame / [8, spacing * 4], tint)
        if kind in ("orchard", "vineyard", "rows"):
            height = _dimension(t, "crop_height", height, 0.1, 12)
            rows = _plants(g, kind, frame, height, spacing, hf, budget)
            if rows:
                detail = sh.contains_xy(near, *np.asarray(rows)[:, :2].T)
                for item, close in zip(rows, detail):
                    instances[kind, not close].append(item)
            budget -= len(rows)
            row.update(instances=len(rows), spacing_m=spacing)
        if kind in ("ploughed", "rows") and relief and g.intersects(near):
            count = _furrows(meshes[kind], g.intersection(near), frame, spacing, hf, tint, relief)
            row["ridge_segments"] = count
            relief -= count
    prims, covers = [], []
    for kind, mesh in meshes.items():
        if mesh.empty:
            continue
        if kind in ("film", "glass"):
            alpha = 0.54 if kind == "glass" else 0.79
            covers.append(
                (
                    mesh,
                    material("Cover_" + kind, **surface(kind), double_sided=True, blend=True, color=(1, 1, 1, alpha)),
                )
            )
        elif kind == "posts":
            covers.append((mesh, material("GreenhouseFrames", metallic=0.55, roughness=0.48)))
        else:
            prims.append((mesh, material("Parcel_" + kind, **surface(kind))))
    if covers:
        nodes.append(Node("Greenhouses" + ("-col" if collision else ""), covers))
    if prims:
        nodes.append(Node("Parcels", prims))
    for (kind, distant), rows in instances.items():
        if rows:
            leaf = material("AgriculturalFoliage", **surface("meadow"), double_sided=True)
            nodes.append(
                Node(
                    "Crop_" + kind + ("_far" if distant else ""),
                    [(_plant(kind, distant), leaf)],
                    instances=np.asarray(rows),
                )
            )
    return report
