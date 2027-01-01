"""Parcelas agrícolas. La evidencia determina la clase, el detalle es ilustrativo."""

import itertools
import json
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely as sh
from PIL import Image, ImageFilter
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
    "soil": (149, 123, 96),
    "farmland": (130, 127, 84),
    "meadow": (94, 127, 67),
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
    return use


def _credit(data):
    if not data.get("source") or data.get("license") not in LICENSES:
        raise ValueError("Agricultura: indique source y una licencia documentada en docs/agriculture")
    return f"{data['source']} ({data['license']})"


def _roof_tone(poly, rgb, bounds):
    """Mediana interior de la parte visible. No identifica material ni pantallas."""
    x0, y0, x1, y1 = bounds
    h, w = rgb.shape[:2]
    dx, dy = (x1 - x0) / w, (y1 - y0) / h
    inner = poly.buffer(-max(1.5, 2 * max(dx, dy)))
    if inner.area < 30 or inner.intersection(sh.box(*bounds)).area < 0.9 * inner.area:
        return None
    a, b, c, d = inner.bounds
    step = max(1, math.ceil(max((c - a) / dx, (d - b) / dy) / 96))
    u = np.arange(max(0, int((a - x0) / dx)), min(w, math.ceil((c - x0) / dx)), step)
    v = np.arange(max(0, int((y1 - d) / dy)), min(h, math.ceil((y1 - b) / dy)), step)
    u, v = np.meshgrid(u, v)
    mask = sh.contains_xy(inner, x0 + (u + 0.5) * dx, y1 - (v + 0.5) * dy)
    pixels = rgb[v[mask], u[mask]]
    if len(pixels) < 64:
        return None
    lo, mid, hi = np.percentile(pixels, [25, 50, 75], axis=0)
    if (hi - lo).max() > 42 or mid.max() < 45 or mid.min() >= 254:
        return None
    return mid.round().astype(int).tolist()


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


def _row_pattern(poly, rgb, bounds, kind):
    """Frecuencia espacial dominante dentro de la parcela, independiente de su eje largo."""
    if kind not in ROWS:
        return None
    w, s, e, n = bounds
    dx, dy = (e - w) / rgb.shape[1], (n - s) / rgb.shape[0]
    a, b, c, d = poly.bounds
    x = np.arange(rgb.shape[1])
    y = np.arange(rgb.shape[0])
    x = x[(w + x * dx >= a) & (w + x * dx < c)]
    y = y[(n - y * dy > b) & (n - y * dy <= d)]
    if min(len(x), len(y)) < 40:
        return None
    mask = sh.contains_xy(poly.buffer(-1), w + (x[None, :] + 0.5) * dx, n - (y[:, None] + 0.5) * dy)
    if mask.sum() < 1600:
        return None
    # Filtrado de la iluminación local y ventana suave para limitar los bordes del recorte.
    sub = rgb[np.ix_(y, x)].mean(axis=2)
    blur = Image.fromarray(sub.astype(np.uint8)).filter(ImageFilter.GaussianBlur(3))
    weight = mask * np.outer(np.hanning(len(y)), np.hanning(len(x)))
    signal = (sub - np.asarray(blur)) * weight
    # Relleno a la siguiente potencia de dos, hasta 1024 por eje.
    h, k = (2 ** math.ceil(math.log2(size)) for size in signal.shape)
    power = np.abs(np.fft.rfft2(signal, s=(h, k), axes=(0, 1))) ** 2
    fx, fy = np.fft.rfftfreq(k, dx)[None, :], np.fft.fftfreq(h, dy)[:, None]
    frequency = np.hypot(fx, fy)
    lo, hi = {"orchard": (1.8, 10), "vineyard": (1.1, 5), "rows": (0.35, 3), "ploughed": (0.25, 2)}[kind]
    valid = (
        (frequency >= 1 / hi)
        & (frequency <= 1 / max(lo, 3 * max(dx, dy)))
        & (frequency * np.sqrt(mask.sum() * dx * dy) >= 7)
    )
    if not valid.any():
        return None
    power[~valid] = 0
    i, j = np.unravel_index(power.argmax(), power.shape)
    peak = power[i, j]
    if np.sqrt(peak) < 1.6 * weight.sum() or peak < 0.024 * power.sum():
        return None
    # Excluir dos familias de líneas de fuerza comparable y distintas orientaciones.
    theta = np.arctan2(fy[i, 0], fx[0, j])
    cross = np.abs(fx * math.sin(theta) - fy * math.cos(theta)) > 0.23 * frequency
    if np.max(power, where=cross, initial=0) > peak * 0.56:
        return None
    # Dos bordes por fila pueden hacer que el segundo armónico domine.
    # Exigir señal en la frecuencia fundamental antes de duplicar el paso.
    pitch = float(1 / frequency[i, j])
    if 2 * pitch <= hi:
        half_y = round(float(fy[i, 0]) * h * dy / 2)
        half_x = round(j / 2)
        sub = power[np.arange(half_y - 1, half_y + 2) % h, max(0, half_x - 1) : half_x + 2]
        if sub.max() > 0.16 * peak:
            pitch *= 2
    return pitch, math.degrees(theta) % 180


def _observe(tags, poly, rgb, bounds):
    w, s, e, n = bounds
    a, b, c, d = poly.bounds
    x, y = np.meshgrid(np.linspace(a, c, 24), np.linspace(b, d, 24))
    ok = sh.contains_xy(poly, x, y) & (x >= w) & (x < e) & (y > s) & (y <= n)
    if ok.sum() < 16:
        return
    pix = rgb[((n - y[ok]) * len(rgb) / (n - s)).astype(int), ((x[ok] - w) * rgb.shape[1] / (e - w)).astype(int)]
    tags["_rgb"] = np.median(pix, axis=0)
    measured = _row_pattern(poly, rgb, bounds, classify(tags))
    if measured:
        period, direction = measured
        if _bearing(tags) is None:
            tags.update(row_direction=direction, _photo_axis=True)
        if abs(math.sin(_bearing(tags) - math.radians(direction))) < 0.15 and "row_spacing" not in tags:
            tags.update(row_spacing=period, _photo_spacing=True)


def read(path, proj, area, houses=(), osm_fields=()):
    """GeoJSON WGS84. La ortofoto norte arriba guía el color y el ritmo de las filas."""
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
        for field in osm_fields:
            if field.geom.intersection(area).area > 1:
                field.tags = dict(field.tags)
                _observe(field.tags, field.geom.intersection(area), rgb, (x0, y0, x1, y1))
                if "_rgb" in field.tags:
                    field.tags["_ortho"] = credit
        for house in houses:
            # Copia local, sin cambiar la ficha de edificio de otras capas.
            if not house.geom.intersects(area):
                continue
            tone = _roof_tone(house.geom.intersection(area), rgb, (x0, y0, x1, y1))
            if tone:
                year = ortho.get("year")
                house.tags = dict(
                    house.tags,
                    _tone=tone,
                    _tone_source=credit,
                    _tone_year=year if type(year) is int and 1000 <= year <= 9999 else None,
                )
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
            if ortho and poly.intersection(area).area > 1:
                _observe(tags, poly.intersection(area), rgb, (x0, y0, x1, y1))
                if "_rgb" in tags:
                    tags["_ortho"] = credit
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
    size = 512
    y, x = np.mgrid[:size, :size] * (2 * np.pi / size)

    def noise(cells):
        # Bicúbico periódico, con una orla para que las costuras tengan la misma derivada.
        tile = np.pad(rng.normal(0, 1, (cells, cells)).astype("f"), 2, mode="wrap")
        return np.asarray(
            Image.fromarray(tile).resize((size, size), Image.Resampling.BICUBIC, box=(2, 2, cells + 2, cells + 2))
        )

    grain = rng.normal(0, 1, x.shape)
    clods = noise(128)
    patches = noise(8) * 0.62 + noise(32) * 0.38
    if kind in ("film", "glass", "unknown"):
        glass = kind == "glass"
        # Paños, junta de goma y junquillo. Sin ruido de suelo en las superficies lisas.
        grid = np.minimum(abs(np.sin(x * (4 if glass else 2))), abs(np.sin(y * 2)))
        steel = grid < 0.071
        gasket = grid < 0.123
        pane = rng.uniform(0.89, 1.04, (4, 8))[np.arange(size)[:, None] // 128, np.arange(size)[None, :] // 64]
        wave = np.sin(x * 15 + 0.36 * np.sin(y * 4)) + np.sin(x * 35 + np.sin(y))
        base = pane[..., None] * np.array([242, 244, 244])
        base += ((1.4 if glass else 3) * wave + patches * 2)[..., None]
        base[gasket] = [67, 78, 77]
        base[steel] = [176, 183, 180]
        bump = 118 + steel * 13 - gasket * 7 + wave * (0.65 if glass else 2.5)
        rough = np.where(gasket, 144, (39 if glass else 107 if kind == "film" else 78) + patches * 6)
    else:
        ridge = np.cos(y * 4 + 0.08 * patches) if kind in ROWS else np.zeros_like(x)
        if kind == "soil":
            # Arena y tierra visible sin atribuirle una labor o un cultivo.
            ridge = 0.38 * np.cos(y * 11 + 0.8 * patches + np.sin(x))
        value = 1 + 0.075 * grain + 0.12 * clods + 0.085 * patches + 0.17 * ridge
        base = value[..., None] * PALETTE[kind]
        if kind in ("meadow", "farmland", "orchard"):
            base += np.maximum(0, patches - 0.55)[..., None] * [28, 10, 2]
        bump = 126 + grain * 8 + ridge * 73 + clods * 17 + patches * 10
        rough = 212 + 10 * grain + 12 * clods + 9 * patches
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
            # Tonos de terreno a escala mayor que la tesela.
            px, py = v.T
            variation = (
                np.sin(px * 0.079 + py * 0.17) + np.sin(py * 0.06 - px * 0.15) + 0.6 * np.sin(px * 0.33 + py * 0.41)
            )
            colour = tint * (1 + 0.069 * variation[:, None])
            mesh.add(np.column_stack([v, z + 0.046]), normal, np.concatenate(ids), v @ uv, colour)


def _plant(kind, distant):
    """Unidad de hilera. Copa baja de huerto sin generar árboles de calle."""
    mesh = MeshBuilder()
    orchard = kind == "orchard"
    count = (4 if distant else 7) if orchard else 4
    angle = np.arange(count) * 2 * np.pi / count + (0 if orchard else np.pi / 4)
    ring = np.column_stack([np.cos(angle), np.sin(angle)])
    if not orchard:
        ring *= [math.sqrt(2), 0.32]
    if orchard:
        profile = [(0.7, 0.25), (1.0, 0.61), (0.62, 0.89)] if not distant else [(1.0, 0.32), (0.68, 0.86)]
    else:
        profile = [(0.51, -0.05), (1.0, 0.69), (0.53, 1.0)] if not distant else [(0.76, -0.05), (0.59, 0.92)]
    for i, (r, z) in enumerate(profile):
        pos = np.column_stack([ring * r, np.full(count, z)])
        if orchard:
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
        light = (0.36 + 0.68 * z) * (0.82 + 0.18 * np.sin(angle * 3 + i))
        mesh.add(pos, normal, idx, pos[:, :2] * 0.31 + z, light[:, None] * [0.84, 1.0, 0.78])
    if orchard:
        if distant:
            mesh.add(
                [[-0.06, 0, -0.02], [0.06, 0, -0.02], [0, 0, 0.56], [0, -0.06, -0.02], [0, 0.06, -0.02], [0, 0, 0.56]],
                layers.UP,
                [0, 1, 2, 3, 4, 5],
                None,
                (0.36, 0.19, 0.09),
            )
        else:
            layers.add_cylinder(mesh, (0, 0), 0.065, -0.04, 0.42, (0.36, 0.19, 0.09), sides=3)
    return mesh


def _plants(g, kind, frame, height, spacing, hf, budget):
    radius = min(spacing * 0.39, 1.85 if kind == "orchard" else 1.05)
    inside = g.buffer(-radius * (1.11 if kind == "orchard" else 1.05) - 0.04)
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
        if kind == "orchard":
            xy += 0.07 * radius * np.sin(xy @ [[0.83, 7.34], [5.8, 2.1]])
        z = hf.sample(*xy.T)
        angle = math.atan2(*frame[:, 0][::-1])
        yaw = angle + noise if kind == "orchard" else np.full(len(xy), angle)
        rows.extend(
            np.column_stack([xy, z, yaw, radius * (0.87 + 0.13 * noise), height * (1 + 0.19 * np.cos(xy @ [7.8, 2.5]))])
        )
        if len(rows) >= budget:
            break
    return rows


def _canopy_rows(mesh, stakes, g, frame, spacing, height, hf, near, budget):
    """Espalderas continuas. La unidad del presupuesto es un tramo, no una planta."""
    orchard = stakes is None
    half = min(1.85, spacing * 0.39) if orchard else min(0.36, spacing * 0.22)
    inner = g.buffer(-half - 0.06)
    if inner.is_empty or not budget:
        return 0, 0.0
    coords = sh.get_coordinates(inner) @ frame
    a, b = coords.min(axis=0)
    c, d = coords.max(axis=0)
    offsets = np.arange(math.ceil(b / spacing) * spacing, d, spacing)
    if not len(offsets):
        return 0, 0.0
    lines = sh.linestrings(
        np.stack([np.column_stack([np.full(len(offsets), x), offsets]) for x in (a, c)], axis=1) @ frame.T
    )
    runs = [line for line in sh.get_parts(sh.intersection(lines, inner)) if line.length > 1.0]
    # Repartir el detalle sobre todas las filas, también en parcelas extensas.
    step = max(2.6, sum(line.length for line in runs) / max(1, budget - len(runs)))
    used, total = 0, 0.0
    for line in runs:
        parts = min(budget - used, math.ceil(line.length / (step if near.intersects(line) else step * 2)))
        if not parts:
            break
        centre = np.linspace(*np.asarray(line.coords)[[0, -1]], parts + 1)
        u = centre @ frame[:, 0]
        texture = np.sin(centre @ [1.56, 4.97])
        width = half * (0.88 + 0.12 * texture)
        base = hf.sample(*centre.T)
        top = height * (1 + 0.10 * np.sin(centre @ [5.61, 9.14]))
        # Caras laterales oscuras abajo, hojas iluminadas arriba.
        profile = np.array([[-0.35, 0.13], [-1, 0.86], [0.7, 1], [0.35, 0.13]])
        xy = centre[:, None, :] + (width[:, None] * profile[:, 0])[..., None] * frame[:, 1]
        z = base[:, None] + top[:, None] * profile[:, 1]
        normal = np.column_stack([np.array([-1.0, -0.6, 0.6, 1.0])[:, None] * frame[:, 1], [0, 0.8, 0.8, 0]])
        i = 4 * np.arange(parts)[:, None] + np.arange(3)
        idx = i[:, :, None] + np.array([0, 4, 5, 0, 5, 1])
        light = (0.92 + 0.08 * texture[:, None]) * [0.16, 0.76, 0.97, 0.16]
        if orchard:
            light *= 0.58
        mesh.add(
            np.dstack([xy, z]),
            np.tile(normal, (parts + 1, 1)),
            idx,
            np.stack([np.broadcast_to(u[:, None] / 3, z.shape), z / 2], axis=-1),
            light.reshape(-1, 1) * [0.84, 1.0, 0.73],
        )
        used += parts
        total += line.length
        if orchard:
            continue
        # Postes de las espalderas, en los extremos y a intervalos regulares.
        at = np.unique(np.r_[np.arange(0, parts, 3), parts])
        feet = centre[at]
        start = base[at] - 0.04
        end = base[at] + height * 1.07
        corner = (
            np.array([[-0.04, 0], [0.04, 0], [-0.04, 0], [0.04, 0], [0, -0.04], [0, 0.04], [0, -0.04], [0, 0.04]])
            @ frame.T
        )
        posts = feet[:, None, :] + corner
        heights = np.tile(np.column_stack([start, start, end, end]), (1, 2))
        stakes.add(
            np.dstack([posts, heights]),
            layers.UP,
            8 * np.arange(len(at))[:, None] + [0, 1, 2, 1, 3, 2, 4, 5, 6, 5, 7, 6],
            None,
            (0.29, 0.19, 0.11),
        )
    return used, round(total, 2)


def _furrows(mesh, g, frame, spacing, hf, tint, budget):
    """Caballones de primer plano. Descartar módulos que no quepan enteros."""
    half = min(0.28, 0.42 * spacing)
    a, b = (sh.get_coordinates(g) @ frame).min(axis=0)
    c, d = (sh.get_coordinates(g) @ frame).max(axis=0)
    count = 0
    sh.prepare(g)
    offsets = np.arange(math.ceil(b / spacing) * spacing, d, spacing)
    for y in offsets[np.argsort(abs(offsets))]:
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
        side = np.repeat([-0.45, 0, 0.45], 2)[:, None] * frame[:, 1]
        normal = np.column_stack([side, np.ones(6)])
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        mesh.add(np.column_stack([pts, z]), np.tile(normal, (n, 1)), ids, pts @ frame / [12, spacing * 4], tint)
        count += n
        if count >= budget:
            break
    return count


def _house(mesh, posts, tint, g, original, frame, hf, tags):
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
    if tunnel and "roof:height" not in tags:
        rise = min(rise, width * 0.5)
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
            colour = 0.92 + 0.08 * math.cos(j * 23.7)
            mesh.add(
                np.column_stack([v, roof(uv[:, 1])]),
                normal / np.linalg.norm(normal),
                idx,
                (uv - [a, b]) / [8, width],
                tuple(colour * tint),
            )
        # Lucernario inclinado en la cumbrera cuando consta ventilación de cubierta.
        if tags.get("roof:ventilation") == "yes" and not tunnel and j % 2 == 0 and rise:
            lip = min(0.38, delta * 0.4)
            flap = sh.Polygon(np.array([[a, hi - lip], [c, hi - lip], [c, hi], [a, hi]]) @ frame.T)
            for vent in layers.polygons_of(g.intersection(flap)):
                v, idx = layers.triangulate(vent)
                y = v @ frame[:, 1]
                posts.add(
                    np.column_stack([v, level + 0.04 + 0.24 * (hi - y) / lip]), layers.UP, idx, None, (0.39, 0.46, 0.46)
                )
        # Nervio metálico de cumbrera o canalón, dentro de la huella.
        if (not tunnel or j % 3 == 0) and hi < d - 0.035:
            band = sh.Polygon(
                np.array([[a - 1, hi - 0.033], [c + 1, hi - 0.033], [c + 1, hi + 0.033], [a - 1, hi + 0.033]]) @ frame.T
            )
            for rib in layers.polygons_of(g.intersection(band), 0.001):
                v, idx = layers.triangulate(rib)
                posts.add(
                    np.column_stack([v, np.full(len(v), roof(hi) + 0.036)]), layers.UP, idx, None, (0.53, 0.56, 0.55)
                )

    for part in layers.polygons_of(g):
        part = sh.orient_polygons(part)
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
                # Perfiles transversales, opacos incluso bajo la película transparente.
                # Se retranquean para evitar caras coplanares con la lámina.
                rail_xy = xy - normal[:2] * 0.014
                rail_xy[[0, -1]] += np.array([1, -1])[:, None] * (q - p) * min(0.03 / length, 0.1)
                if not g.covers(sh.LineString(rail_xy)):
                    continue
                for fraction in (0.34, 0.83):
                    rail_z = base + (z - base) * fraction
                    posts.add(
                        np.vstack(
                            [np.column_stack([rail_xy, rail_z - 0.016]), np.column_stack([rail_xy, rail_z + 0.016])]
                        ),
                        normal,
                        idx,
                        None,
                        (0.46, 0.49, 0.48),
                    )
            # Montantes dentro del contorno, sin voladizos sobre las vías.
            for inner in layers.polygons_of(sh.Polygon(ring).buffer(-0.07)):
                line = inner.exterior
                for point in sh.line_interpolate_point(line, np.arange(0, line.length, 4)):
                    if g.contains(point) and g.boundary.distance(point) > 0.05:
                        xy = np.array([point.x, point.y])
                        layers.add_cylinder(
                            posts, xy, 0.029, float(hf.sample(*xy)), roof(xy @ frame[:, 1]), (0.38, 0.42, 0.43), sides=4
                        )
    return {
        "bays": bays,
        "bay_m": round(width, 2),
        "height_m": top,
        "roof": "flat" if not rise else "round" if tunnel else "gable",
    }


def build(nodes, material, fields, houses, features, exclude, area, hf, lat, date, visual, collision, trunk_xy=()):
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
    trellis = MeshBuilder()
    stakes = MeshBuilder()
    segments = budget * 2
    trunks = sh.STRtree(sh.points(trunk_xy)) if len(trunk_xy) else None
    orchard_segments = budget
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
            raw = t.get("roof:material", t.get("building:material", t.get("material")))
            cover = {"glass": "glass", "plastic": "film", "polyethylene": "film", "plastic_film": "film"}.get(
                raw, "unknown"
            )
            tint = np.array(
                {"glass": [0.38, 0.60, 0.65], "film": [0.90, 0.90, 0.80], "unknown": [0.62, 0.65, 0.64]}[cover]
            )
            if "_tone" in t:
                tint = np.clip((np.asarray(t["_tone"]) / 242) ** 2.2, 0.05, 1)
                row.update(roof_rgb=t["_tone"], ortho=t["_tone_source"], ortho_year=t["_tone_year"])
            row.update(_house(meshes[cover], meshes["posts"], tint, g, f.geom, frame, hf, t))
            row.update(cover_style=cover, screen="unknown", roof_tone="observed" if "_tone" in t else "default")
            if "_ortho" in t:
                row.update(ortho=t["_ortho"], orientation="ortho_estimate")
            continue
        for key in ("crop", "trees", "year"):
            if key in t:
                row[key] = t[key]
        spacing, height = ROWS.get(kind, (2.0, 0))
        spacing = _dimension(t, "row_spacing", spacing, 0.25, 20)
        tint = np.ones(3) * (0.85 + 0.28 * layers._hash01(f.osm_id))
        style = kind
        if "_rgb" in t:
            r, g_ch, b = t["_rgb"]
            if kind == "farmland" and r > g_ch * 1.035 and r > b * 1.1:
                style = "soil"
                row["surface_style"] = "soil"
            tint *= np.clip((t["_rgb"] / PALETTE[style]) ** 1.45, 0.52, 1.48)
            row["ortho"] = t["_ortho"]
            if t.get("_photo_axis"):
                row["orientation"] = "ortho_estimate"
            if t.get("_photo_spacing"):
                row["spacing_source"] = "ortho_estimate"
        elif season in ("invierno", "otoño") and kind in ("meadow", "vineyard", "orchard"):
            tint *= [1.0, 0.84, 0.78]
        if kind == "rows" and "_rgb" in t:
            tint *= [0.92, 0.78, 0.73]
        _ground(meshes[style], g, hf, frame / [12, spacing * 4], tint)
        if kind == "rows" and "_rgb" in t and t["_rgb"][1] < 1.10 * t["_rgb"][0]:
            # El registro indica uso, no fecha de emergencia. Con suelo visible bastan los surcos.
            row.update(instances=0, spacing_m=spacing, canopy="unconfirmed")
        elif kind == "vineyard":
            height = _dimension(t, "crop_height", height, 0.1, 12)
            count, length = _canopy_rows(trellis, stakes, g, frame, spacing, height, hf, near, segments)
            segments -= count
            row.update(row_segments=count, row_length_m=length, spacing_m=spacing)
        elif kind in ("orchard", "rows"):
            height = _dimension(t, "crop_height", height, 0.1, 12)
            # El árbol registrado tiene prioridad. Solo recortamos copas, no el suelo.
            if kind == "orchard" and trunks is not None:
                hits = trunks.query(g, predicate="intersects")
                if len(hits):
                    g = g.difference(sh.union_all(sh.buffer(trunks.geometries[hits], 1.0)))
                    row["reserved_trunks"] = len(hits)
            detail_area = g
            if kind == "orchard" and orchard_segments:
                cell = spacing * min(1.85, spacing * 0.39) * 2.35
                if g.area > budget * cell:
                    # Evitar una costura curva en mitad de una hilera al cambiar de LOD.
                    core = g.intersection(near)
                    detail_area = core
                    if not core.is_empty:
                        across = sh.get_coordinates(core) @ frame[:, 1]
                        b, d = across.min(), across.max()
                        along = sh.get_coordinates(g) @ frame[:, 0]
                        a, c = along.min() - 1, along.max() + 1
                        band = g.intersection(sh.Polygon(np.array([[a, b], [c, b], [c, d], [a, d]]) @ frame.T))
                        if band.area <= budget * cell:
                            detail_area = band
                    if detail_area.area > budget * cell:
                        detail_area = sh.Polygon()
                    far = g.difference(detail_area)
                    count, length = _canopy_rows(trellis, None, far, frame, spacing, height, hf, near, orchard_segments)
                    orchard_segments -= count
                    row.update(row_segments=count, row_length_m=length)
            rows = _plants(detail_area, kind, frame, height, spacing, hf, budget)
            if rows and kind == "orchard" and trunks is not None:
                # Keep the same stem spacing in both LODs, before accounting and splitting.
                points = sh.points(np.asarray(rows)[:, :2])
                keep = sh.distance(points, trunks.geometries[trunks.nearest(points)]) >= 3
                row["omitted_near_trunks"] = int((~keep).sum())
                rows = [item for item, allowed in zip(rows, keep) if allowed]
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
        if kind in ("film", "glass", "unknown"):
            alpha = 0.63 if kind == "glass" else 0.86 if kind == "film" else 0.76
            covers.append(
                (
                    mesh,
                    material("Cover_" + kind, **surface(kind), double_sided=False, blend=True, color=(1, 1, 1, alpha)),
                )
            )
        elif kind == "posts":
            covers.append((mesh, material("GreenhouseFrames", metallic=0.55, roughness=0.48)))
        else:
            prims.append((mesh, material("Parcel_" + kind, **surface(kind))))
    if not stakes.empty:
        prims.append((stakes, material("TrellisPosts", double_sided=True)))
    if not trellis.empty:
        prims.append((trellis, material("AgriculturalFoliage", **surface("meadow"), double_sided=True)))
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
