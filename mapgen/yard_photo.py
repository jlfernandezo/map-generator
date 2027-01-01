"""Evidencia cenital de terminales. El recorte se usa sólo para detectar filas y colores."""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
import shapely

from .dockside import footprint
from . import harbour


def load(path, proj, bounds):
    """Ortofoto norte arriba en EPSG:4326 con metadatos de procedencia explícitos."""
    manifest = Path(path)
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    west, south, east, north = meta["bbox"]
    x0, y0 = proj.to_local(south, west)
    x1, y1 = proj.to_local(north, east)
    rect = tuple(map(float, (x0, y0, x1, y1)))
    credit = meta["attribution"].strip()
    if not credit or not meta["date"] or not shapely.box(*rect).buffer(.01).covers(shapely.box(*bounds)):
        raise ValueError("Se requiere atribución, fecha y cobertura de toda la escena para la ortofoto de patio")
    with Image.open(manifest.parent / meta["image"]) as source:
        if source.width * source.height > 40_000_000 or x1 <= x0 or y1 <= y0:
            raise ValueError("Recorte de patio inválido o mayor de 40 megapíxeles")
        scale = max((x1-x0)/source.width, (y1-y0)/source.height)
        if scale > .8:
            raise ValueError("La referencia de patio debe tener una resolución de 0,8 m/píxel o mejor")
        image = np.asarray(source.convert("RGB"))
    return image, rect, dict(credit=credit, date=meta["date"], m_per_pixel=round(float(scale), 3))


def _heading(poly, rect, blur):
    """El tensor de gradiente estima la normal dominante de los lados largos de las cajas."""
    x0, y0, x1, y1 = rect
    h, w = blur.shape[:2]
    sx, sy = (x1-x0)/w, (y1-y0)/h
    step = max(2, int(math.sqrt(w*h / 200000)))
    y, x = np.mgrid[2:h-2:step, 2:w-2:step]
    inside = shapely.contains_xy(poly, x0+(x+.5)*sx, y1-(y+.5)*sy)
    x, y = x[inside], y[inside]
    dx = (blur[y, x+2].astype(float) - blur[y, x-2]) / sx
    dy = (blur[y-2, x].astype(float) - blur[y+2, x]) / sy
    a, b = (dx**2 - dy**2).sum(), (2*dx*dy).sum()
    strength = math.hypot(a, b) / max(1., (dx**2 + dy**2).sum())
    angle = math.atan2(b, a) / 2 + math.pi/2
    osm = math.atan2(*harbour._orientation(poly)[::-1])
    # Las rectas largas de la explanada dan una alineación más precisa si coinciden.
    align = osm + round((angle-osm) / (math.pi/2)) * (math.pi/2)
    if abs(angle-align) < math.radians(5):
        angle = align
    return angle, strength


def _rows(image, rect, poly, angle):
    """Buscar franjas ISO paralelas por contraste transversal y continuidad de color."""
    x0, y0, x1, y1 = rect
    h, w = image.shape[:2]
    u = np.array([math.cos(angle), math.sin(angle)])
    v = np.array([-u[1], u[0]])
    corners = np.array(poly.minimum_rotated_rectangle.exterior.coords)
    start, end = (corners @ u).min(), (corners @ u).max()
    cross = np.arange((corners @ v).min(), (corners @ v).max(), .25)
    if len(cross) < 32:
        return []
    slots = []
    # Un perfil cada 25 cm. Los dos flancos a ±1,5 m deben diferir del techo.
    for along in np.arange(start + 6.4, end, 12.8):
        center = u * along + cross[:, None] * v
        inside = shapely.contains_xy(poly, *center.T)
        if not inside.any():
            continue
        samples = center[:, None, :] + u * np.linspace(-5, 5, 15)[None, :, None]
        ix = np.clip(((samples[..., 0]-x0)*w/(x1-x0)).astype(int), 0, w-1)
        iy = np.clip(((y1-samples[..., 1])*h/(y1-y0)).astype(int), 0, h-1)
        rgb = image[iy, ix].astype(np.float32)
        colour = np.median(rgb, axis=1)
        # Contraste relativo al fondo local para ortofotos con distinto balance radiométrico.
        variation = np.mean(np.abs(rgb-colour[:, None, :]), axis=(1, 2))
        left, right = [np.abs(colour-np.roll(colour, d, axis=0)).mean(axis=1) for d in (-6, 6)]
        contrast = np.minimum(left, right)
        sat = np.ptp(colour, axis=1)
        score = contrast + .45 * sat - .5 * variation
        valid = inside & (colour.mean(axis=1) > 42) & (contrast > 9) & (score > 17)
        valid[:6] = valid[-6:] = False
        peaks = []
        for i in np.flatnonzero(valid)[np.argsort(-score[valid])]:
            if valid[i]:
                peaks.append(i)
                valid[max(0, i-11):i+12] = False
        if len(peaks) < 2:
            continue
        peaks.sort()
        gaps = np.diff(peaks)
        for n, i in enumerate(peaks):
            if min(gaps[n-1] if n else 100, gaps[n] if n < len(gaps) else 100) > 18:
                continue
            if not poly.covers(footprint(center[i], u, 12.8, 2.8)):
                continue
            c = colour[i] / 255.
            tint = np.clip((c-c.mean()) * 1.35 + c.mean() * .9, .04, .94)
            slots.append((tuple(center[i]), tuple(u), tuple(tint)))
    return slots


def observations(image, rect, terminals, area, report):
    blur = np.asarray(Image.fromarray(image).filter(ImageFilter.GaussianBlur(1.4)))
    rows = []
    remaining = area
    for terminal in sorted(terminals, key=lambda p: p.area):
        part = terminal.intersection(remaining)
        remaining = remaining.difference(terminal)
        if part.area < 100:
            continue
        angle, strength = _heading(terminal, rect, blur)
        if strength < .08:
            continue
        candidates = _rows(image, rect, part, angle)
        report.append(dict(axis_degrees=round(math.degrees(angle) % 180, 2),
                           coherence=round(strength, 3), candidates=len(candidates)))
        rows.extend(candidates)
    return rows


def stack_atlas(source):
    """Cuatro cuadrantes PBR. Repetir sólo los laterales por nivel, conservar el techo."""
    from io import BytesIO
    from . import harbour_art as art

    result = dict(source)
    for key in ("image", "normal_image", "orm_image"):
        original = Image.open(BytesIO(source[key])).convert("RGB")
        result_image = Image.new("RGB", (art.ATLAS * 2, art.ATLAS * 2))
        for level in range(4):
            sheet = original.copy()
            if level:
                for region in (art.SIDE, art.WORN, art.FRONT, art.DOOR):
                    x0, y0, x1, y1 = region
                    part = original.crop(region)
                    edges = np.linspace(y0, y1, level + 2, dtype=int)
                    for top, bottom in zip(edges, edges[1:]):
                        sheet.paste(part.resize((x1-x0, bottom-top), Image.Resampling.LANCZOS), (x0, top))
            result_image.paste(sheet, (level % 2 * art.ATLAS, level // 2 * art.ATLAS))
        result[key] = art._jpeg(np.asarray(result_image), 92)
    return result


class StackFaces:
    """Remapear UV sin modificar el atlas de buques ni crear materiales por altura."""
    def __init__(self, mesh, tiers):
        self.mesh = mesh
        self.offset = np.array([(tiers-1) % 2, (tiers-1) // 2])

    def add(self, pos, normals, indices, uv, colours):
        self.mesh.add(pos, normals, indices, (np.asarray(uv)+self.offset)/2, colours)
