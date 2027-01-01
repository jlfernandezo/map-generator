"""Grafitis y manchas de uso: calcomanías apenas despegadas de muros, pilares y cierres.

Una ciudad real no está recién pintada. Esto agrega, en cualquier lugar del mundo y con reglas generales:

* **grafitis**: firmas (*tags*), letras infladas (*throw-ups*) y piezas abstractas de colores, todas dibujadas
  por código con trazos al azar: no forman palabras, marcas ni nombres. Van a la altura que alcanza una
  persona en la parte baja de los muros ciegos, galpones, muros de cierre, muros de viaductos y rampas de
  puentes y pilares; en un medianero, sobre el techo del vecino bajo (desde donde se sube a pintar).
  La densidad depende del lugar: mucha junto a las vías férreas, bajo los puentes y en zonas industriales;
  nada en edificios emblemáticos, templos, fachadas de oficinas o de vidrio.
* **manchas**: chorreo de agua y hollín bajo la cornisa y en lo alto de los medianeros, escurrimiento bajo
  los alféizares, tierra salpicada al pie de los muros y hollín en pilares y frentes de puentes.

Todo sale de un solo atlas (``atlas``) con pocas variantes y va en un solo material semitransparente: un
cuadrilátero por calcomanía, separado ``LIFT`` metros del muro. La suerte de cada muro sale de su osm_id (o
de sus coordenadas, en las estructuras sin id), así que el mismo mapa da siempre lo mismo.
"""

from __future__ import annotations

import functools
import io
import zlib

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .gltf import MeshBuilder

LIFT = 0.03  # metros entre el muro y la calcomanía: lo justo para que no parpadee
ATLAS = 1024
REACH = 2.4  # hasta qué altura sobre el suelo pinta una persona de pie
# Rectángulos del atlas en píxeles (x, y, ancho, alto), por tipo. Cada uno deja un borde transparente.
CELLS = {
    "piece": [(0, 0, 512, 256), (512, 0, 512, 256), (0, 256, 512, 256)],
    "throw": [(512, 256, 256, 128), (768, 256, 256, 128)],
    "tag": [(512, 384, 256, 128), (768, 384, 256, 128)] + [(256 * k, 512, 256, 128) for k in range(4)],
    "streak": [(256 * k, 640, 256, 256) for k in range(4)],
    "drip": [(64 * k, 896, 64, 128) for k in range(4)],
    "splash": [(256, 896, 384, 128), (640, 896, 384, 128)],
}
SIZES = {"piece": (2.4, 4.0), "throw": (1.3, 2.2), "tag": (0.7, 1.3)}  # ancho en metros, mínimo y máximo
# Pintura de las firmas: el atlas las trae blancas y el color de vértice las tiñe.
TAG_INKS = [(0.08, 0.08, 0.09), (0.08, 0.08, 0.09), (0.75, 0.76, 0.78), (0.80, 0.14, 0.12), (0.12, 0.30, 0.75), (0.95, 0.95, 0.93),
            (0.10, 0.45, 0.22), (0.85, 0.55, 0.10)]  # fmt: skip
SPRAY = [(226, 58, 48), (250, 184, 40), (56, 170, 222), (136, 204, 70), (196, 78, 200), (250, 122, 40), (88, 92, 222), (236, 236, 236),
         (40, 190, 160), (235, 90, 140)]  # fmt: skip
# Estilos de fachada y cuánto grafiti reciben en su parte baja (0: nada).
STYLE_GRAFFITI = {"industrial": 1.0, "concrete": 0.9, "metal": 0.8, "brick": 0.7, "residential": 0.35, "retail": 0.3, "wood": 0.3,
                  "institutional": 0.12, "monumental": 0.0, "office": 0.0}  # fmt: skip
# Estructuras: grafiti en la parte baja, hollín y chorreo arriba (por cara de malla).
SURFACES = {"track": (0.68, 0.2), "bridge": (0.55, 0.45), "rail": (0.7, 0.4), "wall": (0.35, 0.25)}
WORSHIP = {"church", "cathedral", "chapel", "mosque", "temple", "synagogue", "shrine", "monastery", "basilica"}


def _seed(*parts) -> int:
    return zlib.crc32(":".join(str(p) for p in parts).encode()) & 0x7FFFFFFF


# ------------------------------------------------------------------ atlas


def _smooth(points: np.ndarray, per: int = 8) -> np.ndarray:
    """Curva suave (Catmull-Rom) por los puntos dados."""
    if len(points) < 3:
        return points
    p = np.vstack([points[:1], points, points[-1:]])
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for t in np.linspace(0.0, 1.0, per, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(p[-2])
    return np.asarray(out)


def _blob(rng, cx: float, cy: float, rx: float, ry: float) -> list[tuple[float, float]]:
    """Contorno de una letra inflada abstracta: un óvalo con muescas."""
    n = 28
    ang = np.linspace(0.0, 2 * np.pi, n, endpoint=False) + rng.uniform(0, 1)
    rad = 1.0 + 0.18 * np.sin(ang * rng.integers(2, 4) + rng.uniform(0, 6)) + rng.normal(0, 0.05, n)
    sq = np.sign(np.cos(ang)) * np.abs(np.cos(ang)) ** 0.6, np.sign(np.sin(ang)) * np.abs(np.sin(ang)) ** 0.6  # más cuadrado que un óvalo
    pts = np.column_stack([cx + rx * rad * sq[0], cy + ry * rad * sq[1]])
    return [tuple(p) for p in pts]


def _gradient(w: int, h: int, top, bottom) -> Image.Image:
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    arr = np.asarray(top, np.float32) * (1 - t) + np.asarray(bottom, np.float32) * t
    return Image.fromarray(np.repeat(arr, w, axis=1).astype(np.uint8))


def _expand(mask, size):
    """Dilatación cuadrada de una máscara binaria en dos pasadas lineales."""
    a = np.asarray(mask) != 0
    for _ in range(2):
        prefix = np.pad(a.T, ((0, 0), (size // 2 + 1, size // 2))).cumsum(axis=1, dtype=np.int32)
        a = prefix[:, size:] != prefix[:, :-size]
    return Image.fromarray(a.astype(np.uint8) * 255)


def _piece(rng, w: int, h: int, letters: int, bubble: bool, silver: bool = False) -> Image.Image:
    """Pieza o letras infladas: formas abstractas encadenadas, con relleno, contorno, sombra 3D y brillos."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pad = h * 0.16
    step = (w - 2 * pad) / letters
    shapes = []
    for k in range(letters):
        cx = pad + step * (k + 0.5) + rng.uniform(-0.1, 0.1) * step
        cy = h / 2 + rng.uniform(-0.08, 0.08) * h
        rx, ry = step * rng.uniform(0.55, 0.72), (h / 2 - pad) * rng.uniform(0.75, 0.98)
        if bubble:
            shapes.append(_blob(rng, cx, cy, rx, ry))
        else:
            # Ligaduras quebradas con dos contraformas abiertas y eje inclinado.
            path = np.array([(-1, -.85), (.9, -1), (.5, -.45), (-.25, -.32),
                             (1, -.14), (.64, .38), (-.3, .18), (1.1, .8),
                             (-.85, 1), (-.52, .12), (-1.25, .23), (-.48, -.23)])
            path[:, 0] *= rng.choice([-1, 1])
            path[:, 0] -= path[:, 1] * rng.uniform(.1, .4)
            path += rng.uniform(-.13, .13, path.shape)
            shapes.append([tuple(v) for v in path * (rx, ry) + (cx, cy)])
    # Que todo quepa en la celda, con lugar para el contorno y la sombra.
    allp = np.asarray([p for s in shapes for p in s])
    lo, hi = allp.min(axis=0), allp.max(axis=0)
    box_lo, box_hi = np.array([h * 0.06, h * 0.06]), np.array([w - h * 0.12, h - h * 0.12])
    k = float(min(1.0, *((box_hi - box_lo) / np.maximum(hi - lo, 1e-6))))
    shapes = [[tuple((np.asarray(p) - lo) * k + box_lo + ((box_hi - box_lo) - (hi - lo) * k) / 2) for p in s] for s in shapes]
    grow = 2 * int(h * 0.025) + 1
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    for s in shapes:
        md.polygon(s, fill=255)
    outline = _expand(mask, grow)
    depth = int(h * 0.05)
    shadow = Image.new("L", (w, h), 0)
    for d in range(1, depth + 1):  # extrusión hacia abajo a la derecha
        shadow.paste(255, (d, d, w, h), outline.crop((0, 0, w - d, h - d)))
    if bubble:
        fill_a = (205, 206, 212) if silver else SPRAY[int(rng.integers(len(SPRAY)))]  # plateado o de un color
        fill_b = tuple(int(c * 0.8) for c in fill_a)
    else:
        fill_a, fill_b = (SPRAY[i] for i in rng.choice(len(SPRAY), 2, replace=False))
    ink = (18, 18, 22, 255)
    extrude = ink if bubble else (*SPRAY[int(rng.integers(len(SPRAY)))], 255)
    img.paste(Image.new("RGBA", (w, h), extrude), (0, 0), shadow)
    fill = _gradient(w, h, fill_a, fill_b).convert("RGBA")
    # Letra por letra: cada una con su contorno, encima de la anterior, así se leen como letras encadenadas.
    for s in shapes:
        one = Image.new("L", (w, h), 0)
        ImageDraw.Draw(one).polygon(s, fill=255)
        img.paste(Image.new("RGBA", (w, h), ink), (0, 0), _expand(one, grow))
        img.paste(fill, (0, 0), one)
    draw = ImageDraw.Draw(img)
    if not bubble:
        # Trazos internos (cortes de las letras) y brillos blancos.
        for _ in range(letters * 2):
            s = shapes[int(rng.integers(len(shapes)))]
            a, b = s[int(rng.integers(len(s)))], s[int(rng.integers(len(s)))]
            mid = ((a[0] * 2 + b[0]) / 3, (a[1] * 2 + b[1]) / 3)
            draw.line([a, mid], fill=ink, width=max(2, int(h * 0.02)))
    for s in shapes:  # brillo arriba a la izquierda de cada letra, por dentro
        pts = np.asarray(s)
        x0, y0 = pts.mean(axis=0) + (pts.min(axis=0) - pts.mean(axis=0)) * 0.6
        draw.ellipse([x0, y0, x0 + h * 0.04, y0 + h * 0.04], fill=(250, 250, 250, 255))
    # Rocío fino alrededor, como deja el aerosol.
    spray = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(spray)
    for _ in range(int(w * h / 400)):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        sd.point((x, y), fill=int(rng.uniform(40, 110)))
    halo = _expand(outline, 2 * int(h * 0.04) + 1)
    spray = Image.fromarray((np.asarray(spray, np.float32) * (np.asarray(halo, np.float32) / 255.0)).astype(np.uint8))
    base = Image.new("RGBA", (w, h), ink[:3] + (0,))
    base.putalpha(spray)
    return Image.alpha_composite(base, img)


def _tag(rng, w: int, h: int) -> Image.Image:
    """Firma: un trazo corrido de garabatos con lazos y subrayado, blanco (el color de vértice lo tiñe)."""
    img = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    glyphs = int(rng.integers(4, 7))
    pad = h * 0.12
    step = (w - 2 * pad) / glyphs
    pts = []
    for k in range(glyphs):
        x0 = pad + step * k
        for _ in range(int(rng.integers(3, 6))):
            pts.append((x0 + rng.uniform(0, step), rng.uniform(pad, h * 0.72)))
    line = _smooth(np.asarray(pts), 6)
    width = max(3, int(h * rng.uniform(0.05, 0.08)))
    draw.line([tuple(p) for p in line], fill=(255, 255, 255, 255), width=width, joint="curve")
    # Subrayado de remate y goteos de pintura.
    y = h * rng.uniform(0.76, 0.86)
    swoosh = _smooth(np.array([[pad, y], [w * 0.4, y + h * 0.04], [w - pad, y - h * 0.08]]), 10)
    draw.line([tuple(p) for p in swoosh], fill=(255, 255, 255, 255), width=max(2, width * 2 // 3), joint="curve")
    for p in line[rng.choice(len(line), size=min(len(line), 6), replace=False)]:
        draw.line([(p[0], p[1]), (p[0], min(h - 2, p[1] + rng.uniform(h * 0.05, h * 0.25)))], fill=(255, 255, 255, 230), width=max(1, width // 3))
    soft = img.getchannel("A").filter(ImageFilter.GaussianBlur(0.6))
    img.putalpha(soft)
    return img


def _fade_x(w: int, share: float = 0.12) -> np.ndarray:
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)
    e = np.clip(np.minimum(x, 1 - x) / share, 0.0, 1.0)
    return e * e * (3 - 2 * e)


def _noise1(rng, n: int, cells: int) -> np.ndarray:
    grid = rng.random(cells + 1)
    return np.interp(np.linspace(0, cells, n), np.arange(cells + 1), grid)


def _streak(rng, w: int, h: int) -> Image.Image:
    """Chorreo bajo una cornisa: franja de hollín arriba y hilos verticales que se desvanecen hacia abajo."""
    cols = np.clip(_noise1(rng, w, 9) * 0.6 + _noise1(rng, w, 31) * 0.7 - 0.45, 0.0, 1.0)
    reach = 0.35 + 0.65 * _noise1(rng, w, 13)  # cada hilo baja distinto
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    run = np.clip(1.0 - y / reach[None, :], 0.0, 1.0) ** 1.3 * cols[None, :]
    band = np.clip(1.0 - y / 0.18, 0.0, 1.0) ** 1.5 * (0.5 + 0.3 * _noise1(rng, w, 17))[None, :]
    alpha = np.maximum(run, band) * _fade_x(w)[None, :] * (0.85 + 0.3 * rng.random((h, w)))
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (38, 36, 33)
    return Image.fromarray(np.dstack([rgb, np.clip(alpha * 0.78 * 255, 0, 255)]).astype(np.uint8), "RGBA")


def _drip(rng, w: int, h: int) -> Image.Image:
    """Escurrimiento bajo un alféizar: angosto arriba, se ensancha y se apaga al bajar."""
    x = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    wiggle = 0.12 * np.sin(y * rng.uniform(4, 9) + rng.uniform(0, 6))
    spread = 0.35 + 0.5 * y
    core = np.exp(-(((x - wiggle) / spread) ** 2) * 2.0)
    alpha = np.maximum(core, 0.35 * np.exp(-(((x - wiggle) / (spread * 1.8)) ** 2))) * (1.0 - y) ** 1.1
    alpha *= 0.8 + 0.4 * rng.random((h, w))
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (58, 54, 47)
    return Image.fromarray(np.dstack([rgb, np.clip(alpha * 0.72 * 255, 0, 255)]).astype(np.uint8), "RGBA")


def _splash(rng, w: int, h: int) -> Image.Image:
    """Tierra salpicada al pie del muro: fuerte abajo, borde de arriba irregular y gotas sueltas."""
    edge = 0.35 + 0.35 * _noise1(rng, w, 11) + 0.15 * _noise1(rng, w, 47)
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]  # 1 abajo
    alpha = np.clip((y - (1.0 - edge[None, :])) / np.maximum(edge[None, :], 0.05), 0.0, 1.0) ** 0.8
    dots = (rng.random((h, w)) < 0.025 * y) * rng.uniform(0.3, 0.8, (h, w))
    alpha = np.maximum(alpha, dots) * _fade_x(w)[None, :]
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (92, 76, 57)
    return Image.fromarray(np.dstack([rgb, np.clip(alpha * 0.6 * 255, 0, 255)]).astype(np.uint8), "RGBA")


@functools.lru_cache(maxsize=None)
def atlas() -> bytes:
    """Atlas compartido de todas las calcomanías (PNG con transparencia), siempre igual."""
    rng = np.random.default_rng(1111)
    sheet = Image.new("RGBA", (ATLAS, ATLAS), (0, 0, 0, 0))
    scale, margin = 2, 6
    for kind, rects in CELLS.items():
        for k, (x, y, w, h) in enumerate(rects):
            iw, ih = (w - 2 * margin) * scale, (h - 2 * margin) * scale
            if kind == "piece":
                tile = _piece(rng, iw, ih, int(rng.integers(4, 6)), bubble=False)
            elif kind == "throw":
                tile = _piece(rng, iw, ih, int(rng.integers(3, 5)), bubble=True, silver=k == 0)
            elif kind == "tag":
                tile = _tag(rng, iw, ih)
            elif kind == "streak":
                tile = _streak(rng, iw, ih)
            elif kind == "drip":
                tile = _drip(rng, iw, ih)
            else:
                tile = _splash(rng, iw, ih)
            if kind in SIZES:
                # Pintura vieja debajo, pérdida de pigmento a dos escalas. Componer
                # aquí evita polígonos transparentes coincidentes sobre el muro.
                wear = np.random.default_rng(_seed(kind, k, "wear"))
                if kind != "tag" and k % 2 == 0:
                    ghost = _tag(wear, iw, ih)
                    ghost.putalpha(ghost.getchannel("A").point(lambda a: a * .42))
                    tile = Image.alpha_composite(ghost, tile)
                grain = wear.random((ih, iw), dtype=np.float32)
                field = Image.fromarray(wear.integers(0, 256, (16, 32), dtype=np.uint8)).resize((iw, ih), Image.BILINEAR)
                age = (.13, .48, .28)[k % 3]
                opacity = 1 - age * (grain + np.asarray(field) / 255.)
                tile.putalpha(Image.fromarray((np.asarray(tile.getchannel("A")) * opacity).astype(np.uint8)))
            sheet.paste(tile.resize((w - 2 * margin, h - 2 * margin), Image.LANCZOS), (x + margin, y + margin))
    # Bajo lo transparente, el color vecino: así el filtrado y los mipmaps no dejan bordes negros.
    arr = np.asarray(sheet).copy()
    rgb = Image.fromarray(arr[..., :3]).filter(ImageFilter.MaxFilter(5))
    clear = arr[..., 3] < 8
    arr[..., :3][clear] = np.asarray(rgb)[clear]
    out = io.BytesIO()
    Image.fromarray(arr, "RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue()


def material_spec() -> dict:
    """Argumentos del único material de las calcomanías: semitransparente (un poco menos de alfa 1 pide mezcla)."""
    return dict(image=atlas(), image_mime="image/png", color=(1.0, 1.0, 1.0, 0.99), roughness=0.92)


def _uv(kind: str, k: int) -> tuple[float, float, float, float]:
    x, y, w, h = CELLS[kind][k % len(CELLS[kind])]
    m = 6
    return (x + m) / ATLAS, (y + m) / ATLAS, (x + w - m) / ATLAS, (y + h - m) / ATLAS


def _aspect(kind: str) -> float:
    _, _, w, h = CELLS[kind][0]
    return (w - 12) / (h - 12)


# ------------------------------------------------------------------ lugar


def _protected(tags):
    return (any(tags.get(k) not in (None, "no") for k in ("heritage", "historic", "listed_status", "protected"))
            or tags.get("barrier") == "city_wall" or tags.get("wall") in ("historic", "dry_stone", "gabion")
            or tags.get("artwork_type") == "mural" or tags.get("graffiti") == "no"
            or tags.get("location") == "underground" or tags.get("indoor") == "yes"
            or str(tags.get("level", "")).startswith("-") or tags.get("building") == "bunker"
            or tags.get("building:material", tags.get("material")) in ("glass", "mirror", "mesh", "wire")
            or tags.get("amenity") in ("place_of_worship", "school", "hospital", "kindergarten")
            or tags.get("building") in WORSHIP)


class Site:
    """Contexto de la escena (vías, puentes, zonas industriales) y la malla donde se juntan las calcomanías."""

    def __init__(self, features: list, hf, rules: dict, urban: bool = True, seed: int = 1):
        from .streets import classify_way

        rule = rules.get("grime", {})
        self.hf = hf
        self.seed = seed
        self.region = str(rules.get("country") or "").upper()
        self.exclude = set(map(int, rule.get("exclude_ids", [])))
        # Un punto OSM no identifica una cara ni da licencia para reproducir la obra.
        # Las obras se conservan libres y solo orientan el contexto del barrio.
        art = [f.geom for f in features if f.tags.get("artwork_type") in ("graffiti", "mural")]
        self.art = shapely.STRtree(art)
        self.audit = {"mapped_art": len(art), "estimated": 0, "types": {}, "surfaces": {}}
        avoid = []
        buildings = []
        for f in features:
            if f.kind in ("building", "building_part"):
                buildings.append(f.geom)
            if _protected(f.tags) or f.osm_id in self.exclude:
                avoid.append(f.geom.buffer(12 if f.tags.get("bridge") not in (None, "no") else .55))
            elif f.kind in ("traffic_signals", "stop", "give_way", "street_lamp", "bollard", "entrance"):
                avoid.append(f.geom.buffer(.6))
            elif f.kind in ("road", "rail") and f.tags.get("bridge") in (None, "no") and f.tags.get("tunnel") in (None, "no"):
                way = classify_way(f, rules) if f.kind == "road" and "roads" in rules else None
                radius = way.width / 2 if way else (1.6 if f.kind == "rail" else 1.)
                avoid.append(f.geom.buffer(radius))
        self.obstacles = shapely.STRtree(avoid)
        self.buildings = shapely.STRtree(buildings)
        self.graffiti = float(rule.get("graffiti", 1.0))
        self.stains = float(rule.get("stains", 1.0))
        self.max_decals = int(rule.get("max_decals", 8000))
        self.base = 0.18 if urban else 0.05
        self.mesh = MeshBuilder()
        self.counts = {"graffiti": 0, "stains": 0}
        # El tranvía va por la calle: no cuenta como el borde de una vía férrea.
        rails = [f.geom for f in features if f.kind == "rail" and f.tags.get("tunnel") not in ("yes", "building_passage")
                 and f.tags.get("railway") not in ("abandoned", "razed", "proposed", "tram")]  # fmt: skip
        bridges_ = [f.geom for f in features if f.kind in ("road", "rail") and f.tags.get("bridge") not in (None, "no")]
        industry = [f.geom for f in features if f.kind in ("landuse", "ground") and f.tags.get("landuse") in ("industrial", "railway", "brownfield")]
        self.rails = unary_union(rails) if rails else None
        self.bridges = unary_union(bridges_) if bridges_ else None
        self.industry = unary_union([g for g in industry if g.geom_type in ("Polygon", "MultiPolygon")]) if industry else None
        for g in (self.rails, self.bridges, self.industry):
            if g is not None and not g.is_empty:
                shapely.prepare(g)

    @property
    def full(self) -> bool:
        return sum(self.counts.values()) >= self.max_decals

    def pressure(self, x: float, y: float) -> float:
        """Cuánto se pinta en ese punto, entre 0 y 1: más junto a las vías, bajo los puentes y en la industria."""
        p, point = self.base, Point(x, y)
        if self.rails is not None and not self.rails.is_empty:
            d = self.rails.distance(point)
            p += 0.85 * float(np.clip((150.0 - d) / 125.0, 0.0, 1.0))
        if self.bridges is not None and not self.bridges.is_empty:
            d = self.bridges.distance(point)
            p += 0.6 * float(np.clip((60.0 - d) / 40.0, 0.0, 1.0))
        if self.industry is not None and not self.industry.is_empty and self.industry.intersects(point.buffer(15.0)):
            p += 0.5
        return float(min(1.0, p))

    def context(self, p0, p1, party=False) -> float:
        """Rechazo geométrico y peso local, sin asumir una tasa por nacionalidad."""
        edge = LineString([p0, p1])
        if self.obstacles.query(edge, predicate="dwithin", distance=.06).size:
            return 0
        if self.art.query(edge, predicate="dwithin", distance=4).size:
            return 0
        dx, dy = p1 - p0
        normal = np.array([dy, -dx]) / edge.length
        if not party:
            strip = Polygon([p0 + .02 * normal, p1 + .02 * normal, p1 + .8 * normal, p0 + .8 * normal])
            if self.buildings.query(strip, predicate="intersects").size:
                return 0
        weight = 1.25 if self.art.query(edge, predicate="dwithin", distance=100).size else 1.
        if self.rails is not None and edge.distance(self.rails) < 35:
            mid = (p0 + p1) / 2
            if Point(mid + normal).distance(self.rails) > Point(mid).distance(self.rails):
                weight *= .35
        return weight

    # -------------------------------------------------------------- piezas

    def quad(self, p0, p1, z0, z1, kind: str, k: int, colour=(1.0, 1.0, 1.0), top=None) -> None:
        """Calcomanía entre ``p0`` y ``p1`` (de izquierda a derecha, vista desde afuera), de ``z0`` a ``z1``.

        ``z0`` y ``z1`` pueden ser pares (una altura por extremo) para seguir el suelo en pendiente."""
        if self.full:
            return
        p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
        d = p1 - p0
        length = float(np.hypot(*d))
        if length < 0.05:
            return
        n = np.array([d[1] / length, -d[0] / length])
        lift = LIFT + (.004 if kind in SIZES else 0.)
        a, b = p0 + n * lift, p1 + n * lift
        za0, zb0 = (z0, z0) if np.ndim(z0) == 0 else z0
        za1, zb1 = (z1, z1) if np.ndim(z1) == 0 else z1
        u0, v0, u1, v1 = _uv(kind, k)
        self.mesh.add([[a[0], a[1], za0], [b[0], b[1], zb0], [b[0], b[1], zb1], [a[0], a[1], za1]],
                      np.array([n[0], n[1], 0.0], np.float32), [0, 1, 2, 0, 2, 3],
                      [[u0, v1], [u1, v1], [u1, v0], [u0, v0]], colour)  # fmt: skip
        self.counts["graffiti" if kind in SIZES else "stains"] += 1

    def graffito(self, rng, p0, p1, bottom: float, room: float, big: bool = True, surface="building") -> bool:
        """Un grafiti sobre el tramo ``p0``–``p1`` del muro, con ``room`` metros de alto disponibles sobre ``bottom``."""
        length = float(np.hypot(*(np.asarray(p1) - np.asarray(p0))))
        if self.full or room < .4:
            return False
        choices = ["tag", "tag", "throw"]
        if big:
            choices += ["piece"] * (3 if surface in ("track", "rail", "bridge") else 1)
            if self.art.query(LineString([p0, p1]), predicate="dwithin", distance=100).size:
                choices += ["piece", "piece"]
        kind = choices[int(rng.integers(len(choices)))]
        lo, hi = SIZES[kind]
        width = min(rng.uniform(lo, hi), length - 0.3, (room - 0.05) * _aspect(kind))
        if width < lo * 0.7:
            if kind == "tag":
                return False
            kind = "tag"
            lo, hi = SIZES[kind]
            width = min(rng.uniform(lo, hi), length - 0.3, (room - 0.05) * _aspect(kind))
            if width < lo * 0.7:
                return False
        tall = width / _aspect(kind)
        t0 = rng.uniform(0.15, max(0.16, length - width - 0.15)) / length
        p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
        a = p0 + (p1 - p0) * t0
        b = a + (p1 - p0) * (width / length)
        z = bottom + rng.uniform(0.0, max(0.0, room - tall) * 0.6)
        # El terreno puede subir entre los extremos de una cara larga.
        sample = np.linspace(a, b, max(3, int(width / .4) + 1))
        ground = self.hf.sample(sample[:, 0], sample[:, 1])
        if z < float(max(ground)) + .06 or (surface != "party" and z + tall > float(min(ground)) + REACH + .2):
            return False
        # Semilla regional para la paleta, sin cambiar el soporte.
        tint = np.random.default_rng(_seed(self.region, kind, int(rng.integers(6))))
        colour = TAG_INKS[int(tint.integers(len(TAG_INKS)))] if kind == "tag" else tint.uniform(.55, 1., 3)
        self.audit["estimated"] += 1
        for key, value in (("types", kind), ("surfaces", surface)):
            counts = self.audit[key]
            counts[value] = counts.get(value, 0) + 1
        self.quad(a, b, z, z + tall, kind, int(rng.integers(len(CELLS[kind]))), colour)
        return True

    def band(self, rng, p0, p1, z0, z1, kind: str, piece: tuple[float, float] = (2.0, 4.5), colour=(1.0, 1.0, 1.0)) -> None:
        """Franja de manchas a lo largo de un muro, en trozos de ``piece`` metros con variantes al azar."""
        p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
        length = float(np.hypot(*(p1 - p0)))
        if length < 0.8:
            return
        at = 0.0
        while at < length - 0.4:
            w = min(rng.uniform(*piece), length - at)
            if w < 0.6:
                break
            ta, tb = at / length, (at + w) / length
            a, b = p0 + (p1 - p0) * ta, p0 + (p1 - p0) * tb
            za0 = z0(ta) if callable(z0) else z0
            zb0 = z0(tb) if callable(z0) else z0
            za1 = z1(ta) if callable(z1) else z1
            zb1 = z1(tb) if callable(z1) else z1
            self.quad(a, b, (za0, zb0), (za1, zb1), kind, int(rng.integers(len(CELLS[kind]))), colour)
            at += w * rng.uniform(0.75, 1.15)  # algo de traslape o de hueco entre trozos

    # -------------------------------------------------------------- edificios

    def building(self, poly: Polygon, ref: float, eave: float, osm_id: int, style: str, tags: dict, *, special: bool = False,
                 glass: bool = False, blind=None, shop: bool = False, variant: int = 0, level_height: float = 3.2,
                 bay_width: float = 3.4, wall_base: float | None = None, windows: bool = False, neighbours: list | None = None,
                 wear=None) -> int:  # fmt: skip
        """Calcomanías de un edificio. ``special``: emblemático, icónico o templo (casi nada de grafiti);
        ``blind(p0, p1)``: prueba de medianero; ``neighbours``: (polígono, alto) de los vecinos, para saber desde
        dónde asoma un medianero; ``windows``: la fachada es la de ventanas por módulo de ``mapgen.facades``;
        ``wear``: desgaste según edad y clima (``mapgen.weathering.Wear``); sin él, la suciedad es al azar.
        Devuelve cuántas calcomanías agregó."""
        if self.full or eave - ref < 2.5:
            return 0
        before = sum(self.counts.values())
        rng = np.random.default_rng(_seed(osm_id, "grime"))
        c = poly.centroid
        pressure = self.pressure(c.x, c.y)
        protected = _protected(tags) or osm_id in self.exclude
        paint = 0.0 if (special or protected or glass) else STYLE_GRAFFITI.get(style, 0.3)
        paint *= self.graffiti * pressure
        if wear is None:
            age = self.stains * (0.35 if special or glass else 1.0) * rng.uniform(0.5, 1.0)  # unos están más sucios que otros
            if style == "office" and glass:
                age *= 0.2
            # Probabilidades de cada mancha por muro y alto de la salpicadura (sin edad conocida).
            odds = {"party": 0.75 * age, "streak": 0.55 * age, "splash": 0.6 * age, "drip": 0.16 * age, "damp": 0.0}
            splash_h, splash_tint, damp_tint, run = (0.35, 0.7), (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), 1.0
        else:
            # Edad y clima mandan; el azar solo reparte (un edificio algo más sucio que su gemelo).
            jitter = self.stains * rng.uniform(0.8, 1.0)
            odds = {"party": 0.9 * wear.streaks * jitter, "streak": 0.85 * wear.streaks * jitter, "splash": 1.1 * wear.splash * jitter,
                    "drip": 0.3 * wear.drips * jitter, "damp": 0.9 * wear.damp * jitter}  # fmt: skip
            splash_h = (0.8 * wear.splash_height, 1.1 * wear.splash_height)
            splash_tint, damp_tint, run = wear.splash_colour, wear.damp_colour, 0.7 + 0.8 * wear.rain
        wall_base = ref if wall_base is None else wall_base
        tall = eave - ref
        poly = orient(poly, 1.0)
        ring = np.asarray(poly.exterior.coords)[:-1]
        if len(ring) < 3:
            return 0
        nxt = np.roll(ring, -1, axis=0)
        lengths = np.linalg.norm(nxt - ring, axis=1)
        flags = [bool(blind(ring[i], nxt[i])) if blind is not None else False for i in range(len(ring))]
        ground = self.hf.sample(ring[:, 0], ring[:, 1])
        ground_n = np.roll(ground, -1)
        for i in range(len(ring)):
            length = float(lengths[i])
            if length < 1.5:
                continue
            p0, p1 = ring[i], nxt[i]
            g0, g1 = float(ground[i]), float(ground_n[i])
            if flags[i]:
                # Medianero: asoma sobre el vecino. Chorreo de agua y hollín desde arriba; grafiti si se llega desde su techo.
                mid = (p0 + p1) / 2
                n = np.array([p1[1] - p0[1], p0[0] - p1[0]]) / length
                probe = Point(*(mid + n * 0.8))
                beside = max([h for g, h in (neighbours or []) if g.intersects(probe)], default=0.0)
                exposed = ref + beside
                if eave - exposed < 1.5:
                    continue
                if rng.random() < odds["party"]:
                    drop = min(eave - exposed, rng.uniform(2.0, 6.0) * run)
                    self.band(rng, p0, p1, eave - drop, eave, "streak", (3.0, 6.0))
                ink = np.random.default_rng(_seed(osm_id, self.seed, i, "paint"))
                if 0 < beside < 9 and paint > 0 and ink.random() < paint * self.context(p0, p1, party=True):
                    # Si el vecino cambia a mitad de tramo, usar el más alto.
                    strip = LineString([p0 + n * .25, p1 + n * .25])
                    beside = max([h for g, h in (neighbours or []) if g.intersects(strip)], default=beside)
                    if beside >= 9:
                        continue
                    exposed = ref + beside
                    low = max(exposed, g0, g1, wall_base) + .25
                    self.graffito(ink, p0, p1, low, min(REACH, eave - low - .08), surface="party")
                continue
            # Muro a la vista: chorreo bajo la cornisa.
            if tall >= (5.0 if wear is None else 3.5) and rng.random() < odds["streak"]:
                drop = min(tall * 0.4 * min(1.25, run), rng.uniform(1.0, 2.8) * run)
                self.band(rng, p0, p1, eave - drop, eave - 0.05, "streak")
            # Tierra salpicada al pie (no frente a vitrinas).
            if not shop and rng.random() < odds["splash"]:
                h = rng.uniform(*splash_h)
                self.band(rng, p0, p1, lambda t, a=g0, b=g1: a + (b - a) * t - 0.05, lambda t, a=g0, b=g1, h=h: a + (b - a) * t + h, "splash", (2.0, 4.0),
                          splash_tint)  # fmt: skip
            # Humedad que sube del suelo: mancha más alta y pareja, verdín donde llueve mucho.
            if not shop and odds["damp"] > 0 and rng.random() < odds["damp"]:
                h = min(tall * 0.3, rng.uniform(0.5, 1.3) * (0.6 + 0.6 * wear.rain))
                self.band(rng, p0, p1, lambda t, a=g0, b=g1: a + (b - a) * t - 0.05, lambda t, a=g0, b=g1, h=h: a + (b - a) * t + h, "splash", (3.0, 6.0),
                          damp_tint)  # fmt: skip
            # Solo la chapa industrial carece de huecos en todos los módulos.
            if paint > 0 and style == "industrial" and not (shop or windows) and length >= 1.6:
                ink = np.random.default_rng(_seed(osm_id, self.seed, i, "paint"))
                slots = max(1, int(length / 5))
                for j in range(slots):
                    if self.full:
                        break
                    a, b = (p0 + (p1 - p0) * (t / slots) for t in (j, j + 1))
                    if ink.random() < min(.8, paint * self.context(a, b)):
                        low = max(g0, g1, ref, wall_base) + .15
                        self.graffito(ink, a, b, low, min(REACH, eave - low - .08))
        # Escurrimiento bajo los alféizares: las ventanas van donde las pone ``layers.add_walls``.
        if windows and style == "residential" and odds["drip"] > 0:
            self._window_drips(rng, ring, nxt, lengths, flags, ref, eave, wall_base, variant, level_height, bay_width, odds["drip"])
        return sum(self.counts.values()) - before

    def _window_drips(self, rng, ring, nxt, lengths, flags, ref, eave, wall_base, variant, level_height, bay_width, rate) -> None:
        from .layers import _split_runs, _wall_runs

        floors = max(1, round((eave - ref) / level_height))
        fh = (eave - ref) / floors
        sill = {0: 0.72, 1: 0.93, 2: 0.68}.get(variant, 0.72)  # fondo de la ventana, en fracción del piso (desde arriba)
        half = {0: 0.23, 1: 0.26, 2: 0.38}.get(variant, 0.23)  # medio ancho de la ventana, en fracción del módulo
        runs = _split_runs(_wall_runs(ring), {i: f for i, f in enumerate(flags)})
        for run in runs:
            total = float(lengths[run].sum())
            if total < 2.4:
                continue
            bays = max(1, round(total / bay_width))
            bay = total / bays
            starts = np.concatenate([[0.0], np.cumsum(lengths[run])])
            for k in range(bays):
                centre = (k + 0.5) * bay
                j = int(np.searchsorted(starts, centre, side="right") - 1)
                j = min(max(j, 0), len(run) - 1)
                i = run[j]
                t = (centre - starts[j]) / max(float(lengths[i]), 1e-6)
                p0, p1 = ring[i], nxt[i]
                d = (p1 - p0) / max(float(lengths[i]), 1e-6)
                for f in range(floors):
                    z = eave - f * fh - sill * fh  # bajo el alféizar
                    if z < wall_base + 0.4 or rng.random() > rate:
                        continue
                    w = bay * half * rng.uniform(0.6, 1.2)
                    mid = p0 + (p1 - p0) * t + d * bay * rng.uniform(-0.05, 0.05)
                    drop = min(z - wall_base - 0.1, fh * rng.uniform(0.35, 0.8))
                    if drop < 0.3:
                        continue
                    self.quad(mid - d * w / 2, mid + d * w / 2, z - drop, z - 0.03, "drip", int(rng.integers(len(CELLS["drip"]))))

    # -------------------------------------------------------------- estructuras

    def surfaces(self, mesh: MeshBuilder | None, kind: str) -> int:
        """Calcomanías sobre las caras verticales de una malla de estructuras: puentes (``bridge``), viaductos
        ferroviarios (``rail``) o muros de cierre (``wall``). Lee los cuadriláteros tal como los arman
        ``bridges``, ``rails`` y ``barriers`` (cuatro vértices y dos triángulos cada uno)."""
        if mesh is None or mesh.empty or self.full:
            return 0
        before = sum(self.counts.values())
        paint_rate, stain_rate = SURFACES[kind]
        for p0, p1, lo, hi in vertical_faces(mesh):
            if self.full:
                break
            length = float(np.hypot(*(p1 - p0)))
            if length < 0.9:
                continue
            mid = (p0 + p1) / 2
            rng = np.random.default_rng(_seed(kind, int(round(mid[0] * 10)), int(round(mid[1] * 10)), int(round(lo.mean() * 10))))
            ground = self.hf.sample(np.array([p0[0], p1[0]]), np.array([p0[1], p1[1]]))
            bottom, top = float(max(lo)), float(min(hi))
            if top - bottom < 0.5:
                continue
            at_ground = bool(np.all(lo - ground < 0.7))
            if kind == "wall" and top - bottom > 4.5:
                continue  # una muralla histórica: no se toca
            pressure = self.pressure(*mid)
            # Hollín y chorreo desde arriba (pilares, frentes y muros de viaducto).
            if rng.random() < stain_rate * self.stains and top - bottom >= 1.0:
                drop = min(top - bottom, rng.uniform(1.0, 3.5) if kind != "wall" else rng.uniform(0.4, 1.0))
                self.quad(p0, p1, (hi[0] - drop, hi[1] - drop), (hi[0] - 0.02, hi[1] - 0.02), "streak", int(rng.integers(len(CELLS["streak"]))))
            if not at_ground:
                continue
            if rng.random() < 0.35 * self.stains:
                h = rng.uniform(0.3, 0.6)
                self.quad(p0, p1, (ground[0] - 0.05, ground[1] - 0.05), (ground[0] + h, ground[1] + h), "splash", int(rng.integers(2)))
            low = max(bottom, float(max(ground))) + .16
            room = min(REACH, top - low - .08)
            if room < .45 or self.graffiti <= 0 or self.full:
                continue
            ink = np.random.default_rng(_seed(kind, self.seed, *np.round(mid, 2)))
            chance = paint_rate * self.graffiti * pressure * self.context(p0, p1)
            if ink.random() < min(.85, chance):
                self.graffito(ink, p0, p1, low, room, big=length >= 2.1, surface=kind)
        return sum(self.counts.values()) - before

    def node_mesh(self) -> MeshBuilder | None:
        return None if self.mesh.empty else self.mesh


def vertical_faces(mesh: MeshBuilder):
    """Cuadriláteros verticales de una malla: (p0, p1, bajo, alto), con ``p0`` a la izquierda vista desde afuera
    y ``bajo``/``alto`` las alturas en cada extremo. Se reconocen por el patrón de índices 0,1,2,0,2,3."""
    pos, nrm, _, _, idx = mesh.arrays()
    tri = idx.reshape(-1, 6) if len(idx) % 6 == 0 else None
    if tri is None:
        return
    base = tri[:, 0]
    ok = (tri[:, 1] == base + 1) & (tri[:, 2] == base + 2) & (tri[:, 3] == base) & (tri[:, 4] == base + 2) & (tri[:, 5] == base + 3)
    ok &= base + 3 < len(pos)
    for b in base[ok]:
        quad = pos[b : b + 4].astype(np.float64)
        n = nrm[b : b + 4].astype(np.float64).mean(axis=0)
        if abs(n[2]) > 0.2 or np.hypot(n[0], n[1]) < 0.5:
            continue
        n2 = n[:2] / np.hypot(n[0], n[1])
        along = np.array([-n2[1], n2[0]])  # de izquierda a derecha para quien mira el muro desde afuera
        s = quad[:, :2] @ along
        order = np.argsort(s)
        left, right = order[:2], order[2:]
        if s[right].min() - s[left].max() < 0.5:
            continue
        lz, rz = quad[left, 2], quad[right, 2]
        if np.ptp(lz) < 0.3 or np.ptp(rz) < 0.3:
            continue
        # El bisel de un cierre desplaza sus esquinas. Usar los vértices
        # reales, sin proyectarlos sobre la normal aproximada de la polilínea.
        if any(np.linalg.norm(quad[i, :2] - quad[j, :2]) > .005 for i, j in (left, right)):
            continue
        p0, p1 = quad[left, :2].mean(axis=0), quad[right, :2].mean(axis=0)
        yield p0, p1, np.array([lz.min(), rz.min()]), np.array([lz.max(), rz.max()])
