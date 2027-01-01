"""Luminarias y postes según la calle: qué farol va en cada lugar y cada cuánto.

Antes todos los faroles eran iguales. Ahora cada uno tiene un **estilo** (``STYLES``):

* ``highway``: poste alto (12 m) de brazo largo, en autopistas y troncales.
* ``avenue``: poste de 10 m y brazo de 2 m, en avenidas (primarias y secundarias).
* ``median``: poste alto con dos brazos, uno hacia cada calzada, en el bandejón central de una vía doble.
* ``street``: poste bajo (alto de ``rules["lamps"]["height"]``) y brazo corto, en calles de barrio.
* ``utility``: luminaria montada en un poste de hormigón como los de distribución eléctrica (``support=utility_pole``).
* ``bracket``: solo el brazo, abrazado a un poste de la red de distribución (ver ``mapgen.overhead``): el farol de
  barrio que quedó en el tramo de vereda donde va un poste se monta en él.
* ``wall``: brazo corto contra un muro (``support=wall_mounted``).
* ``heritage``: farola ornamental de fundición con linterna, en centros históricos y plazas.
* ``park``: farol peatonal bajo con la luz en la punta, en parques y senderos.

Los datos reales mandan: un nodo ``highway=street_lamp`` con ``support``, ``lamp_mount``, ``light:count``, ``height``,
``lamp_type`` o ``light:method`` decide su forma, su alto y el color de su luz. Si no dice nada, el estilo sale del
lugar: la vía más cercana, si está en un bandejón, una plaza, un parque o un barrio histórico (edificios con
``heritage``/``historic`` o calles de adoquín cerca).

Los faroles que pone la regla se separan en proporción a su alto (``spacing``) y se disponen, según el ancho de la
calzada comparado con el alto, a un solo lado, en tresbolillo o enfrentados (``arrangement``). Las vías dobles con
bandejón llevan postes de doble brazo en el bandejón.

Cada estilo es un solo modelo copiado con instancias; un alto distinto del de su estilo se logra con la escala
vertical de la copia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import Point

from . import props
from .gltf import MeshBuilder, Node
from .osm import parse_length


@dataclass(frozen=True)
class Style:
    height: float  # alto de la luz sobre el suelo, en metros
    arm: float  # largo del brazo (0: la luz va en la punta del poste)
    heads: int = 1  # luces por poste: 2 en el doble brazo
    cone: float = 68.0  # apertura del foco, en grados
    node: str = "Lamps"  # prefijo del nodo (``Lamps`` choca como poste; ``LampBrackets`` no tiene poste propio)


STYLES: dict[str, Style] = {
    "highway": Style(12.0, 2.5),
    "avenue": Style(10.0, 2.0),
    "median": Style(12.0, 2.2, heads=2),
    "street": Style(8.0, 1.2),
    "utility": Style(7.5, 1.2),
    "bracket": Style(7.5, 1.2, node="LampBrackets"),
    "wall": Style(5.0, 0.8, node="LampBrackets"),
    "heritage": Style(4.5, 0.0, cone=85.0),  # la linterna alumbra a lo ancho (el tope de glTF es 90°)
    "park": Style(3.8, 0.0, cone=85.0),
}
MOUNTABLE = ("street", "utility")  # los que se pueden montar en un poste de distribución
HEAD = props.LAMP_HEAD  # la pantalla queda esta distancia más allá del brazo
ROAD_STYLE = {"motorway": "highway", "trunk": "highway", "primary": "avenue", "secondary": "avenue"}
COBBLES = {"sett", "cobblestone", "unhewn_cobblestone", "paving_stones:sett"}
HERITAGE_WORDS = ("histor", "tradition", "ornament", "heritage", "antique", "classic", "nostalg", "lantern", "victorian", "gas")
# Temperatura de color de la luz según la tecnología (``light:method`` o ``lamp_type``), en Kelvin.
METHOD_KELVIN = {
    "high_pressure_sodium": 2000.0, "sodium": 2000.0, "low_pressure_sodium": 1800.0, "son": 2000.0, "sox": 1800.0,
    "mercury": 4200.0, "metal-halide": 4000.0, "metal_halide": 4000.0, "metal_halogen": 4000.0, "led": 4000.0,
    "fluorescent": 4000.0, "incandescent": 2700.0, "halogen": 3000.0, "gas": 2200.0, "gaslight": 2200.0, "gas_lamp": 2200.0,
}  # fmt: skip


def style_of(name: str) -> Style:
    return STYLES.get(name, STYLES["street"])


def heights(rules: dict) -> dict[str, float]:
    """Alto de cada estilo: el de la tabla, ``rules["lamps"]["height"]`` para la calle de barrio y lo que traiga
    ``rules["lamps"]["heights"]``."""
    rule = rules.get("lamps", {})
    out = {name: s.height for name, s in STYLES.items()}
    out["street"] = float(rule.get("height", out["street"]))
    out.update({k: float(v) for k, v in rule.get("heights", {}).items() if k in out})
    return out


# ------------------------------------------------------------------ elección


def read_tags(tags: dict) -> dict:
    """Lo que dice un nodo ``highway=street_lamp``: estilo forzado (o None), alto, número de luces y temperatura."""
    support = str(tags.get("support", "")).lower()
    mount = str(tags.get("lamp_mount", "")).lower()
    kind = " ".join(str(tags.get(k, "")).lower() for k in ("lamp_type", "lamp_model", "light:method", "lamp:style", "design"))
    style = None
    if support in ("wall_mounted", "wall") or mount in ("wall", "wall_mounted"):
        style = "wall"
    elif support in ("utility_pole", "power_pole", "pole_utility") or mount in ("utility_pole", "power_pole"):
        style = "utility"
    elif mount == "cast_steel_mast" or any(w in kind for w in HERITAGE_WORDS):
        style = "heritage"
    elif support in ("ground", "pedestal", "bollard") or mount in ("post_top", "straight_mast_top"):
        style = "park"
    try:
        count = int(float(str(tags.get("light:count", "1")).split(";")[0]))
    except ValueError:
        count = 1
    height = parse_length(tags.get("height") or tags.get("light:height"))
    height = height if height and 2.0 <= height <= 25.0 else None
    kelvin = None
    colour = parse_length(str(tags.get("light:colour_temperature", "")).replace("K", ""))
    if colour and 1500 <= colour <= 8000:
        kelvin = colour
    else:
        for key in ("light:method", "lamp_type"):
            method = str(tags.get(key, "")).lower().replace(" ", "_")
            if method in METHOD_KELVIN:
                kelvin = METHOD_KELVIN[method]
                break
    return {"style": style, "count": max(1, min(4, count)), "height": height, "kelvin": kelvin}


def road_style(highway: str, historic: bool = False) -> str:
    """Estilo de los faroles de una calle según su categoría y su barrio."""
    style = ROAD_STYLE.get(highway.replace("_link", ""), "street")
    if historic and style == "street":
        return "heritage"
    return style


def osm_style(tags: dict, highway: str | None, road_gap: float, median: bool, plaza: bool, park: bool, historic: bool) -> str:
    """Estilo de un farol de OSM: lo que dicen sus etiquetas y, si no, el lugar.

    ``road_gap`` es la distancia al borde de la calzada más cercana (``inf`` si no hay vías)."""
    told = read_tags(tags)
    if told["style"]:
        return told["style"]
    if plaza:
        return "heritage"
    if road_gap > 15.0 or (park and road_gap > 6.0) or highway is None:
        return "heritage" if historic else "park"
    if median or told["count"] >= 2:
        base = road_style(highway, historic)
        return "median" if base in ("highway", "avenue") or median else base
    return road_style(highway, historic)


def arrangement(width: float, height: float) -> str:
    """Cómo se reparten los faroles según el ancho de la calzada y el alto: ``single`` (a un lado) si la calzada no es
    más ancha que el alto, ``staggered`` (tresbolillo) hasta 1,5 veces el alto y ``opposite`` (enfrentados) más allá."""
    if width <= height:
        return "single"
    if width <= 1.5 * height:
        return "staggered"
    return "opposite"


def spacing(rule_spacing: float, height: float, reference: float) -> float:
    """Distancia entre faroles: la de la regla de la vía, que vale para un farol de ``reference`` metros, en
    proporción al alto (un poste alto ilumina más lejos)."""
    if rule_spacing <= 0:
        return 0.0
    return float(rule_spacing) * float(height) / max(1.0, float(reference))


def stations(length: float, step: float, mode: str, side: float = 1.0, phase: float = 0.5) -> list[tuple[float, float]]:
    """Puntos (distancia a lo largo, lado) para una vía de ``length`` metros.

    ``single``: uno cada ``step`` por el lado ``side``; ``staggered``: uno cada ``step`` alternando lados (cada lado
    queda a ``2 × step``); ``opposite``: pares enfrentados cada ``step``."""
    if step <= 0 or length <= 0:
        return []
    count = int(length // step)
    if count == 0:
        if length <= step * 0.6:
            return []
        ats = [length / 2]
    else:
        ats = [(k + phase) * step for k in range(count) if (k + phase) * step <= length]
    out = []
    for k, at in enumerate(ats):
        if mode == "opposite":
            out += [(at, 1.0), (at, -1.0)]
        elif mode == "staggered":
            out.append((at, side if k % 2 == 0 else -side))
        else:
            out.append((at, side))
    return out


# ------------------------------------------------------------------ contexto


class Context:
    """Lo que rodea a un punto: plaza, parque, barrio histórico y bandejón."""

    def __init__(self, features: list, area, medians=None, plazas=None, reach: float = 100.0, min_marks: int = 5):
        self.reach, self.min_marks = reach, min_marks
        parks = [f.geom for f in features if f.kind in ("park",) and f.geom.geom_type in ("Polygon", "MultiPolygon")]
        self.parks = shapely.STRtree(parks) if parks else None
        self._parks = parks
        marks = []
        for f in features:
            tags = f.tags
            if f.kind in ("building", "building_part") and (tags.get("heritage") or tags.get("historic")):
                marks.append(f.geom.representative_point())
            elif f.kind == "road" and tags.get("surface") in COBBLES:
                marks.append(f.geom.interpolate(0.5, normalized=True))
        self.marks = shapely.STRtree(marks) if marks else None
        self.medians = medians if medians is not None and not medians.is_empty else None
        if self.medians is not None:
            shapely.prepare(self.medians)
        self.plazas = plazas if plazas is not None and not plazas.is_empty else None
        if self.plazas is not None:
            shapely.prepare(self.plazas)

    def historic(self, x: float, y: float) -> bool:
        if self.marks is None:
            return False
        return len(self.marks.query(Point(x, y).buffer(self.reach), predicate="intersects")) >= self.min_marks

    def park(self, x: float, y: float) -> bool:
        if self.parks is None:
            return False
        return len(self.parks.query(Point(x, y), predicate="intersects")) > 0

    def plaza(self, x: float, y: float) -> bool:
        return self.plazas is not None and self.plazas.contains(Point(x, y))

    def median(self, x: float, y: float) -> bool:
        return self.medians is not None and self.medians.contains(Point(x, y))


def _direction(line, at: float) -> tuple[float, float]:
    a = line.interpolate(max(0.0, at - 0.5))
    b = line.interpolate(min(line.length, at + 0.5))
    dx, dy = b.x - a.x, b.y - a.y
    norm = math.hypot(dx, dy) or 1.0
    return dx / norm, dy / norm


def _seed(way) -> int:
    return int(getattr(way.feature, "osm_id", 0) or 0)


def _median_centre(ctx: Context, c, dx: float, dy: float, side: float, edge: float, widest: float) -> float | None:
    """Distancia del eje al centro del bandejón por el lado ``side``, o None si no hay uno de al menos 1 m."""
    inside = [d for d in np.arange(edge + 0.3, edge + widest + 0.3, 0.4)
              if ctx.median(c.x - dy * d * side, c.y + dx * d * side)]  # fmt: skip
    if len(inside) < 3:
        return None
    return (inside[0] + inside[-1]) / 2


# ------------------------------------------------------------------ plan


def plan(roads: list, paths: list, features: list, area, free, rules: dict, medians=None, plazas=None, urban: bool = True) -> list[tuple]:
    """Faroles de la escena: filas ``(x, y, giro, estilo, alto, kelvin)``. El giro lleva el +x del modelo (el brazo)
    hacia la calzada; ``kelvin`` es None salvo que OSM diga la tecnología de la luz."""
    rule = rules["lamps"]
    tall = heights(rules)
    reference = float(rule.get("height", 8.0))
    ctx = Context(features, area, medians, plazas)
    widest = float(rules.get("medians", {}).get("max_width", 12.0))
    out: list[tuple] = []
    tree = shapely.STRtree([w.line for w in roads]) if roads else None

    # ---- los de OSM, cada uno con su forma
    lamp_nodes = [f for f in features if f.kind == "street_lamp" and area.contains(f.geom)]
    if lamp_nodes and rule.get("prefer_osm", True):
        for node in lamp_nodes:
            p = node.geom
            way, gap, yaw = None, math.inf, 0.0
            if tree is not None:
                way = roads[int(tree.nearest(p))]
                near = way.line.interpolate(way.line.project(p))
                gap = max(0.0, p.distance(near) - way.width / 2)
                yaw = math.atan2(near.y - p.y, near.x - p.x)
            told = read_tags(node.tags)
            style = osm_style(node.tags, way.highway if way is not None and gap <= 40.0 else None, gap,
                              ctx.median(p.x, p.y), ctx.plaza(p.x, p.y), ctx.park(p.x, p.y), ctx.historic(p.x, p.y))  # fmt: skip
            if style == "median" and way is not None:
                dx, dy = _direction(way.line, way.line.project(p))
                yaw = math.atan2(-dx, dy)  # brazos a lo ancho de la vía
            out.append((p.x, p.y, yaw, style, told["height"] or tall[style], told["kelvin"]))
    known = shapely.STRtree([Point(r[0], r[1]) for r in out]) if out else None
    placed: dict[tuple[int, int], list[tuple[float, float]]] = {}

    def crowded(x: float, y: float, near: float) -> bool:
        if known is not None and len(known.query(Point(x, y).buffer(near), predicate="intersects")):
            return True
        key = (int(x // 8), int(y // 8))
        return any(math.hypot(x - a, y - b) < 4.0 for i in (-1, 0, 1) for j in (-1, 0, 1) for a, b in placed.get((key[0] + i, key[1] + j), ()))

    def add(x: float, y: float, yaw: float, style: str, step: float) -> None:
        if not free(x, y) or crowded(x, y, min(20.0, 0.5 * step)):
            return
        placed.setdefault((int(x // 8), int(y // 8)), []).append((x, y))
        out.append((x, y, yaw, style, tall[style], None))

    # ---- los de la regla, por las calles
    for w in roads:
        base = float(w.rule.get("lamps", 0)) if w.lit else 0.0
        if base <= 0 or w.line.length <= 12:
            continue
        mid = w.line.interpolate(0.5, normalized=True)
        style = road_style(w.highway, ctx.historic(mid.x, mid.y))
        height = tall[style]
        step = spacing(base, height, reference)
        width = w.width + w.extra_left + w.extra_right
        median_side = None
        if w.oneway and ctx.medians is not None:
            for s in (1.0, -1.0):
                dx, dy = _direction(w.line, w.line.length / 2)
                if _median_centre(ctx, mid, dx, dy, s, w.edge(s), widest) is not None:
                    median_side = s
                    break
        if median_side is not None and style in ("highway", "avenue"):
            # Vía doble con bandejón: postes de doble brazo al centro del bandejón (una sola fila para las dos calzadas).
            mstep = spacing(base, tall["median"], reference)
            for at, _ in stations(w.line.length, mstep, "single"):
                dx, dy = _direction(w.line, at)
                c = w.line.interpolate(at)
                d = _median_centre(ctx, c, dx, dy, median_side, w.edge(median_side), widest)
                if d is None:
                    continue
                x, y = c.x - dy * d * median_side, c.y + dx * d * median_side
                add(x, y, math.atan2(dx * median_side, -dy * median_side), "median", mstep)
            if width <= 1.2 * height:
                continue  # una calzada angosta queda iluminada desde el bandejón
            mode, sides = "single", -median_side
        else:
            mode = arrangement(width, height)
            # A un solo lado: el de la vereda más ancha; si son iguales, uno fijo por la vía.
            if w.sidewalk_left != w.sidewalk_right:
                sides = 1.0 if w.sidewalk_left > w.sidewalk_right else -1.0
            else:
                sides = 1.0 if (_seed(w) * 2654435761 >> 7) % 2 == 0 else -1.0
        offset = float(rule["offset"])
        for at, side in stations(w.line.length, step, mode, sides):
            dx, dy = _direction(w.line, at)
            c = w.line.interpolate(at)
            reach = w.edge(side) + offset
            x, y = c.x - dy * reach * side, c.y + dx * reach * side
            add(x, y, math.atan2(-dx * side, dy * side), style, step)

    # ---- faroles peatonales por los senderos de parques y los iluminados, y ornamentales en las calles peatonales
    path_base = float(rule.get("path_spacing", 40.0))
    for w in paths:
        if w.line is None or w.line.length < 15.0 or w.highway in ("steps", "bridleway"):
            continue
        lit = w.feature.tags.get("lit")
        mid = w.line.interpolate(0.5, normalized=True)
        in_park = ctx.park(mid.x, mid.y)
        if lit in ("no", "disused") or not (lit in ("yes", "24/7", "automatic") or (urban and (in_park or w.highway == "pedestrian"))):
            continue
        historic = ctx.historic(mid.x, mid.y)
        style = "heritage" if w.highway == "pedestrian" or historic else "park"
        step = spacing(path_base, tall[style], reference)
        side = 1.0 if _seed(w) % 2 == 0 else -1.0
        for at, s in stations(w.line.length, step, "single" if w.width < 4.0 else "staggered", side):
            dx, dy = _direction(w.line, at)
            c = w.line.interpolate(at)
            reach = w.width / 2 + 0.4
            x, y = c.x - dy * reach * s, c.y + dx * reach * s
            add(x, y, math.atan2(-dx * s, dy * s), style, step)
    return out[: int(rule["max"])]


# ------------------------------------------------------------------ modelos

STEEL = props.STEEL
CAST = (0.07, 0.08, 0.075)  # fundición pintada de verde oscuro casi negro
CONCRETE = (0.55, 0.54, 0.51)
WHITE = (1.0, 0.95, 0.8)


def _head(m: MeshBuilder, glow: MeshBuilder, x: float, z: float, sign: float = 1.0) -> None:
    """Pantalla de farol vial (caja chata) al final de un brazo que llega a ``x`` a la altura ``z``."""
    a, b = sorted((sign * (x - 0.1), sign * (x + 0.55)))
    box_mesh = props.box_mesh
    box_mesh(m, [a, -0.16, z + 0.08], [b, 0.16, z + 0.22], (0.22, 0.23, 0.24))
    a, b = sorted((sign * (x - 0.02), sign * (x + 0.47)))
    box_mesh(glow, [a, -0.12, z + 0.05], [b, 0.12, z + 0.08], WHITE)


def _arm(m: MeshBuilder, x0: float, z: float, arm: float, sign: float = 1.0, radius: float = 0.045) -> None:
    props.tube(m, [[sign * x0, 0, z - 0.05], [sign * arm * 0.5, 0, z + 0.25], [sign * arm, 0, z + 0.2]], [radius, radius * 0.9, radius * 0.8], 6, STEEL)


def double_lamp(height: float = 12.0, arm: float = 2.2) -> props.Model:
    """Poste de bandejón con dos brazos opuestos: hacia +x y hacia -x."""
    m, glow = MeshBuilder(), MeshBuilder()
    props.tube(m, [[0, 0, -0.3], [0, 0, 0.5], [0, 0, height]], [0.14, 0.11, 0.07], 8, STEEL)
    for sign in (1.0, -1.0):
        _arm(m, 0.0, height, arm, sign, 0.05)
        _head(m, glow, arm, height, sign)
    return {"props": m, "glow": glow}


def utility_lamp(height: float = 7.5, arm: float = 1.2) -> props.Model:
    """Poste de hormigón (como los de la red de distribución) con la luminaria en un brazo corto."""
    m, glow = MeshBuilder(), MeshBuilder()
    top = height + 2.0
    props.tube(m, [[0, 0, -0.3], [0, 0, top]], [0.15, 0.1], 8, CONCRETE, cap=True)
    _bracket(m, glow, height, arm, collar=0.13)
    return {"props": m, "glow": glow}


def _bracket(m: MeshBuilder, glow: MeshBuilder, height: float, arm: float, collar: float) -> None:
    # Dos collares, una riostra y pantalla elíptica bajo la visera. Solo los brazos
    # de postes eléctricos, sin añadir primitivas a la luminaria.
    dark = (0.11, 0.12, 0.135)
    for z in (height - 0.45, height - 0.05):
        props.tube(m, [[0, 0, z - 0.04], [0, 0, z + 0.04]], collar + 0.02, 8, dark)
    props.tube(m, [[collar, 0, height - 0.45], [arm * 0.52, 0, height + 0.18]], 0.024, 4, dark)
    props.tube(m, [[collar, 0, height - 0.05], [arm * 0.43, 0, height + 0.16],
                   [arm * 0.66, 0, height + 0.23], [arm, 0, height + 0.22]], [0.045, 0.04, 0.036, 0.033], 6, STEEL)
    x = arm + HEAD
    for mesh, profile, shade in ((m, [(0.115, 0.33), (0.174, 0.34), (0.275, 0.215), (0.30, 0.045)], dark),
                                 (glow, [(0.015, 0.04), (0.048, 0.21), (0.116, 0.30)], WHITE)):
        # Construir en el origen y achatar en Y. Corregir las normales con la escala inversa.
        shell = MeshBuilder()
        props.tube(shell, [[x, 0, height + dz] for dz, _ in profile], [r for _, r in profile], 10, shade, cap=True)
        pos, nrm, uv, col, idx = shell.arrays()
        pos[:, 1] *= 0.53
        nrm[:, 1] /= 0.53
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-8)
        mesh.add(pos, nrm, idx, uv, col)


def bracket_lamp(height: float = 7.5, arm: float = 1.2) -> props.Model:
    """Solo la luminaria con su brazo y su abrazadera, para montarla en un poste que ya está (el de distribución)."""
    m, glow = MeshBuilder(), MeshBuilder()
    _bracket(m, glow, height, arm, collar=0.14)
    return {"props": m, "glow": glow}


def wall_lamp(height: float = 5.0, arm: float = 0.8) -> props.Model:
    """Brazo corto con su placa, contra un muro que queda hacia -x."""
    m, glow = MeshBuilder(), MeshBuilder()
    props.box_mesh(m, [-0.05, -0.12, height - 0.45], [0.02, 0.12, height + 0.05], STEEL)
    _arm(m, 0.0, height, arm, 1.0, 0.035)
    _head(m, glow, arm, height)
    return {"props": m, "glow": glow}


def heritage_lamp(height: float = 4.5) -> props.Model:
    """Farola ornamental: basa ancha, fuste de fundición con anillos y linterna de cuatro caras con su sombrerete."""
    m, glow = MeshBuilder(), MeshBuilder()
    shaft = height - 0.75
    # Pocas caras: es la copia más repetida de un centro histórico (cientos por mapa) y se ve de lejos.
    props.tube(m, [[0, 0, -0.3], [0, 0, 0.35], [0, 0, 0.6], [0, 0, 1.0], [0, 0, shaft]],
               [0.2, 0.17, 0.1, 0.075, 0.05], 6, CAST)  # fmt: skip
    for z, r in ((0.62, 0.12), (shaft - 0.05, 0.09)):
        props.tube(m, [[0, 0, z - 0.04], [0, 0, z + 0.04]], [r, r], 6, CAST, cap=True)  # anillos
    base = shaft
    props.tube(m, [[0, 0, base], [0, 0, base + 0.12]], [0.09, 0.16], 6, CAST)  # copa que recibe la linterna
    top = base + 0.12 + 0.5
    for sx in (-1, 1):
        for sy in (-1, 1):
            props.box_mesh(m, [sx * 0.15 - 0.012, sy * 0.15 - 0.012, base + 0.12], [sx * 0.15 + 0.012, sy * 0.15 + 0.012, top], CAST)
    props.box_mesh(glow, [-0.14, -0.14, base + 0.14], [0.14, 0.14, top - 0.02], WHITE)
    props.tube(m, [[0, 0, top], [0, 0, top + 0.08], [0, 0, top + 0.3]], [0.22, 0.2, 0.03], 6, CAST, cap=True)
    return {"props": m, "glow": glow}


def park_lamp(height: float = 3.8) -> props.Model:
    """Farol peatonal: poste delgado con la luz en un cilindro en la punta y un disco que la tapa."""
    m, glow = MeshBuilder(), MeshBuilder()
    props.tube(m, [[0, 0, -0.3], [0, 0, 0.3], [0, 0, height - 0.55]], [0.07, 0.06, 0.05], 8, (0.2, 0.21, 0.2))
    props.tube(glow, [[0, 0, height - 0.55], [0, 0, height - 0.08]], [0.13, 0.13], 10, WHITE)
    props.tube(m, [[0, 0, height - 0.1], [0, 0, height], [0, 0, height + 0.05]], [0.2, 0.22, 0.05], 10, (0.2, 0.21, 0.2), cap=True)
    return {"props": m, "glow": glow}


def model(style: str, height: float | None = None) -> props.Model:
    """El modelo de un estilo, construido una vez a su alto: las copias más altas o más bajas se escalan."""
    s = style_of(style)
    h = s.height if height is None else float(height)
    if style == "median":
        return double_lamp(h, s.arm)
    if style == "utility":
        return utility_lamp(h, s.arm)
    if style == "bracket":
        return bracket_lamp(h, s.arm)
    if style == "wall":
        return wall_lamp(h, s.arm)
    if style == "heritage":
        return heritage_lamp(h)
    if style == "park":
        return park_lamp(h)
    return props.street_lamp(h, s.arm)


def heads(style: str, height: float) -> list[tuple[float, float]]:
    """Dónde sale la luz, en ejes del modelo: (distancia hacia +x, alto) de cada luz de un farol de ``height`` metros."""
    s = style_of(style)
    if s.arm <= 0:
        return [(0.0, height - (0.3 if style == "park" else 0.4))]
    reach = s.arm + HEAD
    return [(reach, height), (-reach, height)] if s.heads == 2 else [(reach, height)]


def light_rows(rows: list, z: np.ndarray, colour, intensity: float, rules: dict) -> list[dict]:
    """Luces de los faroles (una por pantalla) a partir de las filas del plan y la altura del suelo de cada uno."""
    out = []
    tall = heights(rules)
    for row, base in zip(rows, z):
        x, y, yaw = float(row[0]), float(row[1]), float(row[2])
        style = row[3] if len(row) > 3 else "street"
        height = float(row[4]) if len(row) > 4 and row[4] else tall.get(style, 8.0)
        kelvin = row[5] if len(row) > 5 else None
        rgb = props.kelvin_rgb(kelvin) if kelvin else colour
        for reach, h in heads(style, height):
            out.append({"x": x + math.cos(yaw) * reach, "y": y + math.sin(yaw) * reach, "z": float(base) + h, "color": rgb,
                        "intensity": intensity * (1.0 if h >= 6.0 else 0.5), "range": round(max(8.0, h * 2.6), 1),
                        "cone": style_of(style).cone, "style": style, "ground": float(base)})  # fmt: skip
    return out


def groups(rows: list, rules: dict) -> dict[str, tuple[list[int], np.ndarray]]:
    """Índices de las filas de cada estilo y su escala vertical (alto pedido / alto del modelo del estilo)."""
    tall = heights(rules)
    out: dict[str, list[int]] = {}
    for i, row in enumerate(rows):
        out.setdefault(row[3] if len(row) > 3 else "street", []).append(i)
    result = {}
    for style, ids in out.items():
        scale = np.array([float(rows[i][4]) / tall[style] if len(rows[i]) > 4 and rows[i][4] else 1.0 for i in ids])
        result[style] = (ids, np.clip(scale, 0.5, 2.0))
    return result


def node_name(style: str) -> str:
    s = style_of(style)
    return f"{s.node}_{style.capitalize()}"


def remount(nodes: list, lamp_nodes: dict, rows: list, mounted: list[int], lights: list[dict], height: float, material_prims) -> int:
    """Pasa a ``bracket`` los faroles que quedaron montados en un poste de distribución: se les quita el poste propio
    (el de la red ocupa su lugar) y la luz baja a la altura del brazo. ``lamp_nodes``: estilo -> (Node, índices de
    filas); ``lights``: las luces ya creadas, en el mismo orden que las filas; ``material_prims(model)`` da las
    primitivas de un modelo. Devuelve cuántos se montaron."""
    mounted = sorted(set(int(i) for i in mounted))
    if not mounted:
        return 0
    moved = []
    for style, (node, ids) in lamp_nodes.items():
        if style not in MOUNTABLE or node.instances is None:
            continue
        keep = [k for k, i in enumerate(ids) if i not in mounted]
        gone = [k for k, i in enumerate(ids) if i in mounted]
        if not gone:
            continue
        moved.append(node.instances[gone])
        node.instances = node.instances[keep]
        lamp_nodes[style] = (node, [ids[k] for k in keep])
    if not moved:
        return 0
    inst = np.vstack(moved)
    inst[:, 4:6] = 1.0
    nodes.append(Node(node_name("bracket"), material_prims(bracket_lamp(height)), inst))
    by_row = {}
    k = 0
    for i, row in enumerate(rows):
        n = len(heads(row[3] if len(row) > 3 else "street", 1.0))
        by_row[i] = range(k, k + n)
        k += n
    for i in mounted:
        for j in by_row.get(i, ()):
            if j < len(lights):
                light = lights[j]
                yaw = float(rows[i][2])
                reach = style_of("bracket").arm + HEAD
                light.update(x=float(rows[i][0]) + math.cos(yaw) * reach, y=float(rows[i][1]) + math.sin(yaw) * reach,
                             z=float(light.get("ground", light["z"] - height)) + height, style="bracket", cone=style_of("bracket").cone)  # fmt: skip
    return len(inst)
