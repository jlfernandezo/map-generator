"""Tendido eléctrico: apoyos (postes y torres) y cables, según las etiquetas de OpenStreetMap.

Todo sale de reglas generales, nunca de una lista de líneas con nombre:

* La **tensión** (``voltage``) clasifica la línea: distribución, subtransmisión, alta y extra alta. Sin la
  etiqueta, ``power=minor_line`` es distribución y ``power=line`` es alta.
* La **altura** del apoyo es su ``height``; si falta, la de la clase.
* El **diseño** es ``design`` (``one-level``, ``two-level``, ``three-level``, ``donau``, ``barrel``, ``delta``,
  ``y-frame``, ``h-frame``, ``portal``, ``guyed_v``…) o ``structure`` (``lattice``, ``tubular``, ``guyed``);
  si faltan, uno corriente para la tensión, el número de circuitos y el país.
* Los **cables** son ``cables`` (o ``circuits``): tres fases por circuito; en extra alta, cada fase es un
  haz de 2 a 4 conductores.
* Cada fase cuelga de una **cadena de aisladores** (vertical en las torres de suspensión, horizontal en las
  de anclaje de los ángulos y los extremos); los postes llevan aisladores de espiga. Las torres de alta
  llevan **cable de guarda** en la punta.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from .gltf import MeshBuilder

LATTICE = (0.5, 0.52, 0.54)
GALVANISED = (0.62, 0.64, 0.65)
WOOD = (0.3, 0.22, 0.15)
CONCRETE = (0.62, 0.61, 0.58)
INSULATOR = (0.52, 0.6, 0.58)
PORCELAIN = (0.72, 0.36, 0.22)
CABLE = (0.05, 0.05, 0.055)

# Clase de tensión -> (alto por omisión, largo de la cadena de aisladores, conductores por fase, radio del conductor)
CLASSES = {
    "distribution": (9.0, 0.25, 1, 0.014),
    "subtransmission": (20.0, 1.3, 1, 0.02),
    "high": (32.0, 2.4, 2, 0.022),
    "extra": (48.0, 4.0, 4, 0.025),
}  # fmt: skip
SAG = {"distribution": 0.025, "subtransmission": 0.028, "high": 0.032, "extra": 0.035}
# Países donde la torre de dos circuitos corriente es la «Donau» (dos crucetas: una ancha abajo, una angosta arriba).
DONAU_LANDS = {"de", "at", "ch", "cz", "sk", "hu", "pl", "si", "hr", "rs", "ba", "ro", "bg", "nl", "be", "lu", "dk"}
# Países donde la subtransmisión va en postes tubulares de acero más que en torres de celosía.
MONOPOLE_LANDS = {"us", "ca", "au", "nz", "jp", "kr", "tw", "sg", "ae", "sa", "qa"}
# Países con postes de madera en la distribución; en el resto, de hormigón (en Japón y Corea, hormigón también).
WOOD_POLE_LANDS = {"us", "ca", "gb", "ie", "au", "nz", "se", "no", "fi", "dk", "ee", "lv", "lt", "is"}
DESIGNS = {"pole", "monopole", "h_frame", "flat", "delta", "barrel", "donau", "guyed_v", "portal"}
DESIGN_ALIASES = {
    "one-level": "flat", "one_level": "flat", "two-level": "donau", "two_level": "donau", "three-level": "barrel",
    "three_level": "barrel", "four-level": "barrel", "donau": "donau", "barrel": "barrel", "delta": "delta",
    "delta_two-level": "donau", "y-frame": "delta", "y_frame": "delta", "h-frame": "h_frame", "h_frame": "h_frame",
    "portal": "portal", "guyed_v": "guyed_v", "guyed_delta": "guyed_v", "monopolar": "monopole", "asymmetric": "barrel",
    "triangle": "delta", "flag": "monopole", "nordic": "flat",
}  # fmt: skip


def _number(text) -> float | None:
    m = re.match(r"\s*([0-9]+(?:[.,][0-9]+)?)", str(text or ""))
    return float(m.group(1).replace(",", ".")) if m else None


def voltage_kv(tags: dict, kind: str = "") -> float | None:
    """La tensión más alta de la línea en kV (``voltage=220000;110000`` -> 220)."""
    best = None
    for part in re.split(r"[;,/]", str(tags.get("voltage", ""))):
        v = _number(part)
        if v is None or v <= 0:
            continue
        # OSM expresa voltios. Mantener la abreviatura local en kV para "13.2", "66", etc.
        explicit_kv = "kv" in part.lower()
        minor = (kind or tags.get("power")) == "minor_line"
        volts = v >= 1000 or (minor and v >= 100) or part.lower().strip().endswith("v")
        kv = v / 1000.0 if volts and not explicit_kv else v
        best = kv if best is None else max(best, kv)
    return best


def voltage_class(kind: str, tags: dict) -> str:
    """``distribution`` (< 35 kV), ``subtransmission`` (< 150), ``high`` (< 400) o ``extra``."""
    kv = voltage_kv(tags, kind)
    if kv is None:
        return "distribution" if kind == "minor_line" else "high"
    return "distribution" if kv < 35 else "subtransmission" if kv < 150 else "high" if kv < 400 else "extra"


def circuits(tags: dict, vclass: str) -> int:
    """Circuitos de la línea: ``circuits``, o ``cables`` / 3 (el sobrante de un 4 o un 7 es el neutro o la guarda)."""
    c = _number(tags.get("circuits"))
    if c and c >= 1:
        return int(min(4, c))
    n = _number(str(tags.get("cables", "")).split(";")[0])
    if n and n >= 3:
        return int(min(4, max(1, n // 3)))
    return 1


def bundle(tags: dict, vclass: str) -> int:
    """Conductores por fase: ``wires`` (single, double, triple, quad) o el corriente de la clase."""
    words = {"single": 1, "double": 2, "triple": 3, "quad": 4, "quadruple": 4}
    w = str(tags.get("wires", "")).split(";")[0].strip()
    if w in words:
        return words[w]
    if vclass == "extra":
        kv = voltage_kv(tags) or 500.0
        return 3 if kv < 600 and kv != 500 else 4
    return CLASSES[vclass][2] if vclass != "high" or (voltage_kv(tags) or 220) >= 220 else 1


@dataclass
class Spec:
    """Cómo es un apoyo: forma, alto y de dónde cuelgan las fases."""

    design: str
    height: float
    vclass: str
    material: str = "steel"
    lattice: bool = True
    phases: list = field(default_factory=list)  # (u a lo largo de la cruceta, z del brazo)
    ground: list = field(default_factory=list)  # (u, z) de los cables de guarda
    arms: list = field(default_factory=list)  # (z, u_min, u_max) de cada cruceta
    insulator: float = 1.0
    strain: bool = False  # torre de anclaje: aisladores horizontales
    bundle: int = 1
    radius: float = 0.02
    shaft: str = "round"
    coil: bool = False

    def colour(self):
        return WOOD if self.material == "wood" else CONCRETE if self.material == "concrete" else GALVANISED if not self.lattice else LATTICE


def _rows(n_circuits: int) -> int:
    return max(1, min(4, n_circuits))


def support_spec(kind: str, line_tags: dict, node_tags: dict | None = None, country: str = "", turn: float = 0.0,
                 end: bool = False, style: str | None = None) -> Spec:
    """El apoyo de una línea de tipo ``kind`` (``line`` / ``minor_line``): sus etiquetas, las del nodo, el país y
    cuánto gira la línea en él (grados). ``style`` es lo que dibujó OSM en el nodo: ``pole`` o ``tower``."""
    node_tags = node_tags or {}
    tags = {**line_tags, **{k: v for k, v in node_tags.items() if k in ("voltage", "circuits", "cables")}}
    vclass = voltage_class(kind, tags)
    if style == "tall_pole":
        style = "pole"
    if style == "pole" and vclass in ("high", "extra") and not voltage_kv(tags):
        vclass = "subtransmission"  # una «línea» colgada de postes es de tensión media
    n = circuits(tags, vclass)
    default_h, insulator, _, radius = CLASSES[vclass]
    height = _number(node_tags.get("height")) or 0.0
    country = (country or "").lower()
    design = DESIGN_ALIASES.get(str(node_tags.get("design", "")).lower())
    structure = str(node_tags.get("structure", "")).lower()
    material = str(node_tags.get("material", "")).lower()
    if design is None:
        if vclass == "distribution" or style == "pole" and vclass == "subtransmission" and structure != "lattice":
            design = "pole" if vclass == "distribution" or country not in MONOPOLE_LANDS else "monopole"
        elif structure in ("tubular", "solid"):
            design = "monopole"
        elif structure == "guyed":
            design = "guyed_v"
        elif vclass == "subtransmission":
            design = "monopole" if country in MONOPOLE_LANDS else "h_frame" if n == 1 and style == "pole" else "delta" if n == 1 else "barrel"
        elif n >= 2:
            design = "donau" if country in DONAU_LANDS else "barrel"
        else:
            design = "flat" if vclass == "extra" else "delta"
    if not height:
        height = default_h * (1.0 + 0.12 * (n - 1)) if design not in ("pole",) else default_h
        height = height * (0.8 if design in ("flat", "guyed_v", "h_frame", "portal") else 1.0)
    height = float(np.clip(height, 6.0, 120.0))
    if material not in ("wood", "concrete", "steel", "metal"):
        material = ("wood" if country in WOOD_POLE_LANDS else "concrete") if design in ("pole", "h_frame") else "steel"
    material = "steel" if material == "metal" else material
    lattice = design in ("flat", "delta", "barrel", "donau", "guyed_v", "portal") and structure not in ("tubular", "solid")
    spec = Spec(design, height, vclass, material, lattice, insulator=insulator, bundle=bundle(tags, vclass), radius=radius,
                strain=end or abs(turn) >= 12.0)  # fmt: skip
    if design == "pole" and vclass == "distribution":
        # El perfil de un fuste solo se deduce de una observación del objeto.
        profile = node_tags.get("mapgen:shaft", node_tags.get("pole:shape"))
        spec.shaft = "square" if profile in ("square", "rectangular") else "round"
        spec.coil = node_tags.get("mapgen:coil") == "yes"
    _arrange(spec, n)
    return spec


def _arrange(spec: Spec, n: int) -> None:
    """Dónde va cada fase (y cada cruceta) según el diseño."""
    h, ins = spec.height, spec.insulator
    gap = max(1.2, ins * 1.6 + 1.0)  # separación entre fases
    phases, arms, ground = [], [], []
    d = spec.design
    if d == "pole":
        arm = 0.7 if spec.vclass == "distribution" else 1.2
        phases = [(-arm, h), (0.0, h + 0.4), (arm, h)] if n == 1 else [(u, h) for u in (-arm * 1.6, -arm * 0.8, -0.3, 0.3, arm * 0.8, arm * 1.6)]
        arms = [(h - 0.12, min(u for u, _ in phases) - 0.15, max(u for u, _ in phases) + 0.15)]
    elif d == "monopole":
        rows = [h - k * gap * 0.9 for k in range(3)]
        for z in rows:
            phases.append((-1.8 - ins * 0.3, z))
            if n >= 2:
                phases.append((1.8 + ins * 0.3, z))
            arms.append((z, -1.8 - ins * 0.3, 1.8 + ins * 0.3 if n >= 2 else 0.0))
        if n == 1:  # un circuito: las fases van de un lado y del otro, alternadas
            phases = [(-2.0 - ins * 0.3, rows[0]), (2.0 + ins * 0.3, rows[1]), (-2.0 - ins * 0.3, rows[2])]
            arms = [(rows[0], -2.0 - ins * 0.3, 0.0), (rows[1], 0.0, 2.0 + ins * 0.3), (rows[2], -2.0 - ins * 0.3, 0.0)]
        if spec.vclass != "distribution":
            ground = [(0.0, h + 2.0)]
    elif d in ("flat", "guyed_v", "portal", "h_frame"):
        per = 3 * _rows(n)
        span = gap * (per - 1)
        phases = [(-span / 2 + k * gap, h) for k in range(per)]
        arms = [(h, -span / 2 - 0.5, span / 2 + 0.5)]
        if spec.vclass in ("high", "extra") or d != "h_frame":
            ground = [(-span / 2 + gap * 0.5, h + gap * 0.9), (span / 2 - gap * 0.5, h + gap * 0.9)]
    elif d == "delta":
        lower = h - gap
        phases = [(-gap * 1.1, lower), (gap * 1.1, lower), (0.0, h + gap * 0.2)]
        arms = [(lower, -gap * 1.1, gap * 1.1), (h + gap * 0.2, -0.8, 0.8)]
        ground = [(0.0, h + gap * 1.1)]
    elif d == "donau":
        lower, upper = h - gap * 1.1, h
        wide, narrow = gap * 1.9, gap * 1.0
        for s in (-1, 1):
            phases += [(s * wide, lower), (s * wide * 0.5, lower), (s * narrow, upper)]
        arms = [(lower, -wide, wide), (upper, -narrow, narrow)]
        ground = [(0.0, h + gap)]
    else:  # barrel: tres crucetas, una fase por lado en cada una
        levels = [h - 2 * gap, h - gap, h]
        widths = [gap * 1.0, gap * 1.3, gap * 1.0]
        for z, w in zip(levels, widths):
            phases += [(-w, z), (w, z)]
            arms.append((z, -w, w))
        if n == 1:
            phases = [(-widths[0], levels[0]), (widths[1], levels[1]), (-widths[2], levels[2])]
        ground = [(0.0, h + gap)]
    spec.phases, spec.arms, spec.ground = phases, arms, ground


# --------------------------------------------------------------------------------------------- dibujo


def _frame(across) -> tuple[np.ndarray, np.ndarray]:
    a = np.asarray(across, dtype=np.float64)
    a = a / max(1e-9, float(np.linalg.norm(a)))
    return a, np.array([a[1], -a[0]])


def _box(mesh, centre, axis, half_u, half_v, z0, z1, colour) -> None:
    from .layers import add_oriented_box

    add_oriented_box(mesh, centre, axis, half_u, half_v, z0, z1, colour, bottom=True)


def _insulator(mesh: MeshBuilder, top, bottom, colour=INSULATOR) -> None:
    """Cadena de platos entre dos puntos: un tubo de radio alternado."""
    from .props import tube

    top, bottom = np.asarray(top, dtype=float), np.asarray(bottom, dtype=float)
    length = float(np.linalg.norm(bottom - top))
    k = max(2, int(length / 0.18))
    path = [top + (bottom - top) * t for t in np.linspace(0.0, 1.0, k + 1)]
    radii = [0.035 if i % 2 == 0 else 0.13 for i in range(k + 1)]
    tube(mesh, path, radii, 5, colour)


def body_width(spec: Spec) -> tuple[float, float]:
    """(medio ancho de la base, medio ancho arriba) del cuerpo de una torre de celosía."""
    return float(np.clip(spec.height * 0.085, 1.6, 7.0)), float(np.clip(spec.height * 0.022, 0.5, 1.4))


def _distribution(mesh, insulators, spec, point, top, axis):
    """Fuste ahusado, herrajes y espigas. Compartir las dos primitivas existentes."""
    from .props import tube

    wood = spec.material == "wood"
    square = spec.shaft == "square"
    # Colores lineales. Gradiente de suciedad en el pie y vetas longitudinales
    # mediante color de vértice, sin una textura o un material por poste.
    tone = np.asarray((0.145, 0.075, 0.038) if wood else (0.35, 0.31, 0.26) if square
                      else (0.38, 0.36, 0.33) if spec.material == "concrete" else GALVANISED)
    metal = (0.145, 0.155, 0.155)
    h = spec.height
    sides = 4 if square else 9
    radius = 0.22 if square else 0.155 if wood else 0.18
    taper = 0.115 if square else 0.092 if wood else 0.112
    levels = [-0.35, 0.17, 0.67, h * 0.6, top]
    shade = np.array([0.62, 0.93, 0.74, 1, 0.85, 0.72, 0.95, 0.82, 1, 0.62]) if wood else np.ones(sides + 1)
    colors = np.vstack([tone * v * shade[:, None] for v in (0.35, 0.47, 0.83, 1.0, 0.87)])
    radii = np.interp(levels, [-0.35, top], [radius, taper])
    tube(mesh, [point(0, 0, z) for z in levels], radii, sides, colors)
    tube(mesh, [point(0, 0, top - 0.015), point(0, 0, top + 0.02)], taper + 0.004, sides, tone * 0.7, cap=True)
    # Collar de asiento y bandas de sujeción.
    if not wood:
        tube(mesh, [point(0, 0, -0.06), point(0, 0, 0.20), point(0, 0, 0.24)],
             [0.245, 0.23, radius], 8, tone * 0.77)
    for z in (h - 0.68, h - 0.22):
        r = float(np.interp(z, levels, radii)) + 0.016
        tube(mesh, [point(0, 0, z - 0.038), point(0, 0, z + 0.038)], r, sides, metal)
    for z, lo, hi in spec.arms:
        centre = point((lo + hi) / 2, 0, z)
        _box(mesh, centre[:2], axis, (hi - lo) / 2, 0.068, centre[2] - 0.073, centre[2] + 0.073,
             (0.205, 0.114, 0.05) if wood else metal)
        for end in (lo, hi):
            tube(mesh, [point(0, 0.085, h - 0.68), point(end * 0.77, 0.035, z)], 0.031, 4, metal)
    for u, z in spec.phases:
        # Remate del aislador exactamente donde empieza el conductor de attach_points.
        length = spec.insulator + 0.06
        if abs(u) > 0.01:
            tube(mesh, [point(u, 0, z - 0.07), point(u, 0, z + 0.09)], 0.031, 4, metal)
        tube(insulators, [point(u, 0, z + length * t) for t in (0.16, 0.37, 0.48, 0.66, 0.78, 1)],
             [0.04, 0.094, 0.046, 0.089, 0.041, 0.052], 6, (0.08, 0.13, 0.12) if wood else (0.115, 0.058, 0.041), cap=True)
    if spec.coil:
        # Reserva visible solo cuando el levantamiento la indica. No generar un nuevo vano.
        z = h - 3.3
        ring = [point(0.32 + 0.29 * math.cos(t), -0.14, z + 0.37 * math.sin(t))
                for t in np.linspace(0, 2 * math.pi, 17)]
        tube(mesh, ring, 0.035, 4, CABLE)
        tube(mesh, [point(0, 0, z + 0.35), point(0.36, -0.14, z + 0.35)], 0.04, 4, metal)


def add_support(mesh: MeshBuilder, x: float, y: float, z: float, across, spec: Spec, insulators: MeshBuilder | None = None) -> None:
    """El apoyo en (x, y) con la cruceta a lo largo de ``across``. Los aisladores van en ``insulators`` si se da."""
    from .props import tube

    ins_mesh = insulators if insulators is not None else mesh
    a, along = _frame(across)
    o = np.array([x, y], dtype=float)
    colour = spec.colour()
    d, h = spec.design, spec.height
    top = max([pz for _, pz in spec.phases] + [gz for _, gz in spec.ground] + [h]) + 0.3

    def P(u, v, zz):
        q = o + a * u + along * v
        return [q[0], q[1], z + zz]

    if d == "pole" and spec.vclass == "distribution":
        _distribution(mesh, ins_mesh, spec, P, top, a)
        return
    if d in ("pole", "monopole"):
        r0, r1 = (0.15, 0.11) if d == "pole" and spec.material == "wood" else (0.18, 0.12) if d == "pole" else (0.45, 0.22)
        sides = 6 if d == "pole" else 10
        tube(mesh, [P(0, 0, -0.3), P(0, 0, top)], [r0, r1], sides, colour, cap=True)
        for zz, u0, u1 in spec.arms:
            if d == "pole":
                _box(mesh, o + a * (u0 + u1) / 2, a, (u1 - u0) / 2, 0.05, z + zz - 0.06, z + zz + 0.06, WOOD if spec.material == "wood" else GALVANISED)
            else:
                for u in (u0, u1):
                    if abs(u) > 0.1:
                        tube(mesh, [P(0, 0, zz - 0.3), P(u, 0, zz + 0.25)], [0.14, 0.07], 5, colour)
    elif d == "h_frame":
        half = max(abs(u) for u, _ in spec.phases) * 0.55
        for s in (-1, 1):
            tube(mesh, [P(s * half, 0, -0.3), P(s * half, 0, top)], [0.2, 0.14], 6, colour, cap=True)
        for zz, u0, u1 in spec.arms:
            _box(mesh, o + a * (u0 + u1) / 2, a, (u1 - u0) / 2, 0.12, z + zz - 0.25, z + zz + 0.05, WOOD if spec.material == "wood" else GALVANISED)
    elif d == "guyed_v":
        spread = max(abs(u) for u, _ in spec.phases)
        for s in (-1, 1):  # dos patas que se abren en V desde un solo pie
            tube(mesh, [P(0, 0, 0.0), P(s * spread * 0.55, 0, h)], [0.35, 0.25], 4, colour)
            tube(mesh, [P(s * spread * 0.55, 0, h), P(s * spread * 0.55, 0, top)], 0.25, 4, colour)
            for t in (-1, 1):  # vientos al suelo
                tube(mesh, [P(s * spread * 0.55, 0, h), P(s * spread * 0.9, t * h * 0.45, 0.0)], 0.02, 3, CABLE)
        _box(mesh, o, a, spread + 0.5, 0.25, z + h - 0.15, z + h + 0.35, colour)
    else:  # torres de celosía: cuatro patas que se juntan hacia arriba, con arriostramiento en cruz
        w0, w1 = body_width(spec)
        waist = min(spec.arms[0][0] if spec.arms else h, h) - 0.5
        # El cuerpo termina en la cruceta más alta; encima solo van los picos del cable de guarda.
        crown = max(zz for zz, _, _ in spec.arms) + max(0.8, 0.12 * max(u1 - u0 for _, u0, u1 in spec.arms)) if spec.arms else h
        panels = max(2, int(waist / max(4.0, w0 * 1.4)))
        zs = np.linspace(0.0, waist, panels + 1)
        ws = w0 + (w1 - w0) * (zs / waist) ** 0.8
        for su in (-1, 1):
            for sv in (-1, 1):
                path = [P(su * w, sv * w, zz) for w, zz in zip(ws, zs)] + [P(su * w1, sv * w1, crown)]
                tube(mesh, [P(su * ws[0], sv * ws[0], -0.4)] + path, 0.1, 4, colour)
        corners = [(1, 1), (1, -1), (-1, -1), (-1, 1)]
        for k in range(panels):  # una cruz por cara y por tramo
            for f in range(4):
                c0, c1 = corners[f], corners[(f + 1) % 4]
                tube(mesh, [P(c0[0] * ws[k], c0[1] * ws[k], zs[k]), P(c1[0] * ws[k + 1], c1[1] * ws[k + 1], zs[k + 1])], 0.045, 3, colour)
                tube(mesh, [P(c1[0] * ws[k], c1[1] * ws[k], zs[k]), P(c0[0] * ws[k + 1], c0[1] * ws[k + 1], zs[k + 1])], 0.045, 3, colour)
        for zz, u0, u1 in spec.arms:  # crucetas: un brazo triangular a cada lado
            depth = max(0.8, 0.12 * (u1 - u0))
            for u_end in (u0, u1):
                if abs(u_end) <= w1 + 0.1:
                    continue
                s = 1 if u_end > 0 else -1
                for sv in (-1, 1):
                    tube(mesh, [P(s * w1, sv * w1, zz), P(u_end, sv * 0.15, zz)], 0.06, 3, colour)
                    tube(mesh, [P(s * w1, sv * w1, zz + depth), P(u_end, sv * 0.15, zz)], 0.05, 3, colour)
            _box(mesh, o, a, w1 + 0.05, w1 + 0.05, z + zz - 0.06, z + zz + 0.06, colour)
        for gu, gz in spec.ground:  # picos del cable de guarda, desde la cabeza de la torre o desde la cruceta
            base_u = float(np.clip(gu, -w1, w1)) if abs(gu) <= w1 + 0.1 or len(spec.arms) > 1 else gu
            base_z = crown if abs(base_u) <= w1 + 0.1 else max(zz for zz, _, _ in spec.arms) + 0.3
            for sv in (-1, 1):
                tube(mesh, [P(base_u, sv * min(w1, 0.6), base_z), P(gu, 0, gz)], 0.06, 3, colour)
    # Aisladores: cadenas colgando (suspensión), horizontales (anclaje) o de espiga (postes).
    for u, zz in spec.phases:
        if spec.strain:
            for s in (-1, 1):
                _insulator(ins_mesh, P(u, 0, zz), P(u, s * spec.insulator, zz - 0.15))
        else:
            _insulator(ins_mesh, P(u, 0, zz), P(u, 0, zz - spec.insulator))


def attach_points(spec: Spec, x: float, y: float, z: float, across, toward) -> list[np.ndarray]:
    """Dónde se engancha cada fase al apoyo, para un vano que sale hacia ``toward`` (vector)."""
    a, along = _frame(across)
    t = np.asarray(toward, dtype=float)
    side = 1.0 if float(np.dot(t, along)) >= 0 else -1.0
    out = []
    for u, zz in spec.phases:
        if spec.design == "pole" and spec.vclass == "distribution":
            dz, dv = spec.insulator + 0.06, 0.0
        elif spec.strain:
            dz, dv = -0.15, side * spec.insulator
        else:
            dz, dv = -spec.insulator, 0.0
        q = np.array([x, y]) + a * u + along * dv
        out.append(np.array([q[0], q[1], z + zz + dz]))
    return out


def ground_points(spec: Spec, x: float, y: float, z: float, across) -> list[np.ndarray]:
    a, _ = _frame(across)
    return [np.array([*(np.array([x, y]) + a * u), z + gz]) for u, gz in spec.ground]


def add_span(mesh: MeshBuilder, a, b, across_a, across_b, spec_a: Spec, spec_b: Spec, steps: int = 8, inside=None, ceiling=None, distant=None) -> int:
    """Los cables de un vano entre dos apoyos (x, y, z del suelo): las fases, en haces, y los de guarda.
    Devuelve cuántos conductores dibujó. ``inside(x, y)`` corta el cable donde sale del mapa."""
    from .props import tube

    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    across_a, across_b = np.asarray(across_a, dtype=float), np.asarray(across_b, dtype=float)
    if float(across_a @ across_b) < 0:  # las dos crucetas miran igual: que las fases no se crucen
        across_b = -across_b
    toward = b[:2] - a[:2]
    span = float(np.linalg.norm(toward))
    if span < 1e-6:
        return 0
    pa = attach_points(spec_a, *a, across_a, toward)
    pb = attach_points(spec_b, *b, across_b, -toward)
    n = min(len(pa), len(pb))
    if len(pa) != len(pb):  # distinto número de fases: se unen por orden a lo largo de la cruceta
        pa = sorted(pa, key=lambda p: float(np.dot(p[:2] - a[:2], across_a)))[:n]
        pb = sorted(pb, key=lambda p: float(np.dot(p[:2] - b[:2], across_a)))[:n]
    sag = SAG[spec_a.vclass if CLASSES[spec_a.vclass][0] >= CLASSES[spec_b.vclass][0] else spec_b.vclass]
    t = np.linspace(0.0, 1.0, steps + 1)
    up = np.array([0.0, 0.0, 1.0])
    side = np.array([*(across_a / max(1e-9, float(np.linalg.norm(across_a)))), 0.0])
    nb = min(spec_a.bundle, spec_b.bundle)
    offsets = [np.zeros(3)] if nb == 1 else [(side * math.cos(k * 2 * math.pi / nb + math.pi / 4) + up * math.sin(k * 2 * math.pi / nb + math.pi / 4)) * 0.22
                                              for k in range(nb)]  # fmt: skip
    radius = min(spec_a.radius, spec_b.radius)
    if ceiling is not None:
        # Limitar la flecha sin mover apoyos. Si ni tenso cabe, omitir el vano entero.
        reserve = radius + (0.22 if nb > 1 else 0.0)
        available = min(p[2] for p in pa + pb) - ceiling - reserve
        if available < 0:
            return 0
        sag = min(sag, available / span)
    drawn = 0

    def hang(start, end, r):
        nonlocal drawn
        path = start + (end - start) * t[:, None]
        path[:, 2] -= 4.0 * sag * span * t * (1.0 - t)
        if inside is not None:
            keep = np.array([bool(inside(x, y)) for x, y, _ in path])
            if not keep.any():
                return
            if not keep.all():
                # Conservar el tramo interior y acercar los extremos al borde por bisección.
                first, last = np.flatnonzero(keep)[[0, -1]]
                clipped = list(path[first:last + 1])
                for i, j in ((first, first - 1), (last, last + 1)):
                    if 0 <= j < len(path):
                        lo, hi = path[i], path[j]
                        for _ in range(12):
                            mid = (lo + hi) / 2
                            if inside(*mid[:2]):
                                lo = mid
                            else:
                                hi = mid
                        clipped.insert(0 if j < i else len(clipped), lo)
                path = np.asarray(clipped)
        if len(path) >= 2:
            tube(mesh, path, r, 3, CABLE)
            if distant is not None and drawn == 0:
                tube(distant, path[::2] if len(path) % 2 else np.vstack([path[::2], path[-1]]), 0.08, 3, CABLE)
            drawn += 1

    for p, q in zip(pa[:n], pb[:n]):
        for off in offsets:
            hang(p + off, q + off, radius)
    ga, gb = ground_points(spec_a, *a, across_a), ground_points(spec_b, *b, across_b)
    for p, q in zip(ga, gb):
        hang(p, q, radius * 0.6)
    return drawn


# ------------------------------------------------------------------------------- postes de distribución

TRANSFORMER = (0.42, 0.45, 0.44)
HOUSE_TYPES = {"house", "detached", "semidetached_house", "terrace", "bungalow", "residential", "yes", "farm", "cabin", "hut"}
DROP_REACH = 28.0  # metros: más lejos, la casa se conecta desde otro poste
DROPS_PER_POLE = 3
MAX_DROPS = 600
GUY_ANGLE = 20.0  # grados de giro desde los que un poste lleva tirante


def needs_guy(spec: Spec, info: dict) -> bool:
    """Un poste de fin de línea o de esquina lleva tirante; las torres se sostienen solas."""
    if spec.design not in ("pole", "h_frame") or spec.lattice:
        return False
    pull = np.asarray(info.get("pull", (0.0, 0.0)), dtype=float)
    return float(np.linalg.norm(pull)) > 0.3 and (info.get("end") or info.get("turn", 0.0) >= GUY_ANGLE)


def guy_anchor(x, y, spec, pull):
    away = -np.asarray(pull, dtype=float)
    away /= max(1e-9, float(np.linalg.norm(away)))
    return np.array([x, y]) + away * (spec.height * 0.55)


def add_guy(mesh: MeshBuilder, x: float, y: float, z: float, spec: Spec, pull, ground=None) -> None:
    """Tirante: un cable desde la punta del poste hasta un ancla en el suelo, del lado contrario al que tiran los
    cables, con su ancla de hormigón y un protector amarillo. ``ground(x, y)`` da la altura del suelo en el ancla."""
    from .props import box_mesh, tube

    ax, ay = guy_anchor(x, y, spec, pull)
    az = float(ground(ax, ay)) if ground is not None else z
    tube(mesh, [[x, y, z + spec.height - 0.4], [ax, ay, az]], 0.012, 3, CABLE)
    lo = np.array([ax - 0.2, ay - 0.2, az - 0.1])
    box_mesh(mesh, lo, lo + [0.4, 0.4, 0.15], CONCRETE)
    t = 0.12  # protector en el último tramo, para que se vea de noche y de día
    tube(mesh, [[ax + (x - ax) * t * 0.1, ay + (y - ay) * t * 0.1, az + 0.1], [ax + (x - ax) * t, ay + (y - ay) * t, az + (z + spec.height - 0.4 - az) * t]],
         0.03, 5, (0.9, 0.75, 0.1))  # fmt: skip


def add_transformer(mesh: MeshBuilder, x: float, y: float, z: float, across, spec: Spec) -> None:
    """Transformador de poste: un tambor colgado bajo la cruceta, con sus dos bornes."""
    from .props import tube

    a, along = _frame(across)
    c = np.array([x, y]) + along * 0.45
    zt = z + spec.height - 2.2
    tube(mesh, [[c[0], c[1], zt], [c[0], c[1], zt + 1.1]], 0.32, 10, TRANSFORMER, cap=True)
    tube(mesh, [[c[0], c[1], zt - 0.05], [c[0], c[1], zt]], [0.2, 0.32], 10, TRANSFORMER)  # fondo
    # Tapa rebordeada, dos abrazaderas y un puente corto a la cruceta, sin trazar un circuito.
    tube(mesh, [[*c, zt + 1.06], [*c, zt + 1.13]], 0.355, 10, GALVANISED, cap=True)
    for dz in (0.18, 0.88):
        tube(mesh, [[*c, zt + dz], [*c, zt + dz + 0.05]], 0.336, 10, LATTICE)
    for s in (-1, 1):
        b = c + a * s * 0.15
        lug = np.array([x, y]) + a * s * 0.52
        tube(mesh, [[*b, zt + 1.45], [*(b + along * 0.12), zt + 1.68],
                    [*lug, zt + 1.92], [*lug, zt + 2.08]], 0.019, 3, CABLE)
        tube(mesh, [[b[0], b[1], zt + 1.1], [b[0], b[1], zt + 1.45]], [0.05, 0.03], 5, PORCELAIN)
    _box(mesh, np.array([x, y]) + along * 0.15, along, 0.2, 0.06, zt + 0.3, zt + 0.42, GALVANISED)  # el soporte


def wants_transformer(spec: Spec, info: dict, seed: int, houses_near: int) -> bool:
    """¿Va un transformador en este poste? Si OSM lo marca (``transformer`` en el nodo, o un ``power=transformer``
    pegado); si no, uno de cada tantos postes de distribución con casas cerca."""
    node = info.get("node", {})
    if node.get("transformer") == "no":
        return False
    if node.get("transformer") or node.get("power") == "transformer" or info.get("transformer"):
        return True
    if spec.design != "pole" or spec.vclass != "distribution" or houses_near < 3:
        return False
    return (seed * 2654435761 % 1000) / 1000.0 < 0.14


def add_drop(mesh: MeshBuilder, pole, house, steps: int = 6) -> None:
    """Acometida: un cable que baja del poste a la fachada, con poca flecha."""
    from .props import tube

    pole, house = np.asarray(pole, dtype=float), np.asarray(house, dtype=float)
    t = np.linspace(0.0, 1.0, steps + 1)
    path = pole + (house - pole) * t[:, None]
    span = float(np.linalg.norm(house[:2] - pole[:2]))
    path[:, 2] -= 0.1 * span * 0.25 * t * (1 - t) * 4
    tube(mesh, path, 0.01, 3, CABLE)


# ------------------------------------------------------------------------------------- instalaciones

GRAVEL = (0.55, 0.54, 0.5)
FENCE = (0.45, 0.47, 0.48)
TOWER_WHITE = (0.88, 0.89, 0.9)


def _hash(value: int, salt: int) -> float:
    return ((int(value) * 2654435761 + salt * 40503) % 1_000_003) / 1_000_003.0


def add_fence(mesh: MeshBuilder, ring, ground, height: float = 2.4, step: float = 3.0) -> None:
    """Reja perimetral: postes cada ``step`` metros y una malla (dos caras) entre ellos."""
    from .props import tube

    ring = np.asarray(ring, dtype=float)
    for p, q in zip(ring[:-1], ring[1:]):
        length = float(np.linalg.norm(q - p))
        n = max(1, int(math.ceil(length / step)))
        for k in range(n):
            a, b = p + (q - p) * k / n, p + (q - p) * (k + 1) / n
            za, zb = float(ground(*a)), float(ground(*b))
            tube(mesh, [[a[0], a[1], za - 0.2], [a[0], a[1], za + height + 0.3]], 0.04, 4, FENCE)
            quad = [[a[0], a[1], za], [b[0], b[1], zb], [b[0], b[1], zb + height], [a[0], a[1], za + height]]
            d = (b - a) / max(1e-9, float(np.linalg.norm(b - a)))
            nrm = np.array([d[1], -d[0], 0.0])
            mesh.add(quad, nrm, [0, 1, 2, 0, 2, 3], None, FENCE)
            mesh.add(quad, -nrm, [0, 2, 1, 0, 3, 2], None, FENCE)


def add_gantry(mesh: MeshBuilder, p, q, z: float, height: float) -> None:
    """Pórtico de subestación: dos columnas de celosía y una viga entre ellas."""
    from .props import tube

    p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
    d = q - p
    length = float(np.linalg.norm(d))
    if length < 1.0:
        return
    side = np.array([-d[1], d[0]]) / length * 0.35
    for c in (p, q):
        for s in (-1, 1):
            tube(mesh, [[*(c + side * s), z - 0.2], [*(c + side * s * 0.6), z + height]], 0.06, 4, LATTICE)
        tube(mesh, [[*(c - side), z + height * 0.3], [*(c + side * 0.6), z + height * 0.9]], 0.03, 3, LATTICE)
    for dz in (0.0, 0.6):
        tube(mesh, [[*p, z + height - dz], [*q, z + height - dz]], 0.06, 4, LATTICE)


def add_power_transformer(mesh: MeshBuilder, c, axis, z: float, size: float) -> None:
    """Transformador de potencia: cuba, radiadores a los lados, conservador arriba y bornes de porcelana."""
    from .props import tube

    a = np.asarray(axis, dtype=float)
    a /= max(1e-9, float(np.linalg.norm(a)))
    b = np.array([-a[1], a[0]])
    c = np.asarray(c, dtype=float)
    _box(mesh, c, a, size * 0.5, size * 0.32, z, z + size * 0.55, TRANSFORMER)
    for s in (-1, 1):  # radiadores
        for k in range(5):
            f = c + b * s * size * 0.42 + a * (k - 2) * size * 0.18
            _box(mesh, f, a, 0.04, size * 0.08, z + 0.3, z + size * 0.5, TRANSFORMER)
    tube(mesh, [[*(c - a * size * 0.4), z + size * 0.75], [*(c + a * size * 0.1), z + size * 0.75]], size * 0.09, 8, TRANSFORMER, cap=True)
    for k in (-1, 0, 1):
        q = c + a * k * size * 0.22 + b * size * 0.1
        _insulator(mesh, [*q, z + size * 0.55], [*q, z + size * 0.55 + size * 0.35], PORCELAIN)


def substation(poly, ground, tags: dict, seed: int) -> dict:
    """Subestación: reja perimetral, pórticos en filas, transformadores y barras. ``ground(x, y)`` da el suelo.
    Devuelve mallas ``steel`` y ``fence`` y la grava (``gravel``, el polígono a apoyar sobre el terreno)."""
    from shapely.geometry import Point
    from shapely.geometry.polygon import orient

    from .layers import _rectangle_axes
    from .props import tube

    steel, fence, lights = MeshBuilder(), MeshBuilder(), MeshBuilder()
    out = {"steel": steel, "fence": fence, "lights": lights, "gravel": None, "gantries": 0, "transformers": 0}
    if poly.area < 8.0:
        return out
    ring = np.asarray(orient(poly, 1.0).exterior.coords)
    add_fence(fence, ring, ground)
    kind = str(tags.get("substation", "")).lower()
    kv = voltage_kv(tags) or (20.0 if kind in ("minor_distribution", "distribution") else 110.0)
    if kind == "minor_distribution" or poly.area < 250.0:  # caseta de barrio: un transformador dentro de la reja
        c = np.array([poly.centroid.x, poly.centroid.y])
        side = float(np.clip(math.sqrt(poly.area) * 0.35, 1.2, 2.5))
        add_power_transformer(steel, c, (1.0, 0.0), float(ground(*c)), side)
        out["transformers"] = 1
        return out
    inner = poly.buffer(-3.0)
    if inner.is_empty or inner.area < 30.0:
        return out
    out["gravel"] = poly.buffer(-0.3)
    # Postes de luz en las esquinas, por dentro de la reja: de noche la subestación se ve encendida.
    for corner in list(np.asarray(orient(inner.minimum_rotated_rectangle, 1.0).exterior.coords)[:-1])[:4]:
        if inner.buffer(0.5).contains(Point(*corner)):
            zc = float(ground(*corner))
            tube(steel, [[*corner, zc - 0.2], [*corner, zc + 9.0]], [0.1, 0.07], 6, GALVANISED)
            _box(lights, corner, np.array([1.0, 0.0]), 0.35, 0.2, zc + 9.0, zc + 9.25, (1.0, 0.9, 0.7))
    c, la, sa, hl, hs = _rectangle_axes(inner)
    bay = float(np.clip(6.0 + kv * 0.03, 7.0, 22.0))  # ancho de cada paño, crece con la tensión
    height = float(np.clip(7.0 + kv * 0.035, 8.0, 26.0))
    rows = max(1, int((2 * hl) / (bay * 2.2)))
    across = max(1, int((2 * hs) / bay))
    xs = [-hl + (k + 0.5) * (2 * hl / rows) for k in range(rows)]
    for k, u in enumerate(xs):  # una fila de pórticos atraviesa la subestación cada tantos metros
        p, q = c + la * u - sa * (hs - 1.0), c + la * u + sa * (hs - 1.0)
        if not (inner.contains(Point(*p)) and inner.contains(Point(*q))):
            continue
        z = min(float(ground(*p)), float(ground(*q)))
        add_gantry(steel, p, q, z, height)
        out["gantries"] += 1
        for j in range(across):  # equipos bajo cada pórtico: aisladores de soporte y barras
            v = -hs + (j + 0.5) * (2 * hs / across)
            e = c + la * u + sa * v
            for s in (-1, 1):
                f = e + la * s * bay * 0.35
                if inner.contains(Point(*f)):
                    zf = float(ground(*f))
                    tube(steel, [[*f, zf], [*f, zf + 2.4]], 0.12, 5, GALVANISED)
                    _insulator(steel, [*f, zf + 2.4], [*f, zf + 2.4 + max(1.0, kv / 150.0)], INSULATOR)
        if k + 1 < len(xs):  # barras entre esta fila y la siguiente
            for j in range(3):
                v = (j - 1) * min(hs * 0.5, bay * 0.4)
                p0, p1 = c + la * u + sa * v, c + la * xs[k + 1] + sa * v
                tube(steel, [[*p0, z + height - 0.6], [*p1, z + height - 0.6]], 0.05, 4, GALVANISED)
    n_tr = int(np.clip(poly.area / 2500.0, 1, 6))
    for k in range(n_tr):  # transformadores en fila, a un lado
        u = -hl + (k + 0.5) * (2 * hl / n_tr)
        t = c + la * u + sa * (-hs * 0.55)
        if inner.contains(Point(*t)):
            add_power_transformer(steel, t, la, float(ground(*t)), float(np.clip(3.0 + kv * 0.012, 3.0, 8.0)))
            out["transformers"] += 1
    return out


def wind_turbine(tags: dict, seed: int) -> tuple[MeshBuilder, float]:
    """Aerogenerador: torre tubular cónica, góndola, buje y tres aspas. Devuelve (malla, altura del buje).
    Alto del buje: ``height:hub`` o ``hub_height``; si solo está ``height`` (con aspa arriba), la resta del radio."""
    from .props import tube

    rotor = _number(tags.get("rotor:diameter") or tags.get("generator:rotor_diameter")) or 0.0
    hub = _number(tags.get("height:hub") or tags.get("hub_height") or tags.get("hub:height")) or 0.0
    total = _number(tags.get("height")) or 0.0
    if not rotor:
        rotor = float(np.clip((hub or (total * 0.6 if total else 90.0)) * 1.15, 20.0, 180.0))
    if not hub:
        hub = total - rotor / 2 if total > rotor * 0.7 else float(np.clip(rotor * 0.85, 20.0, 160.0))
    hub = float(np.clip(hub, 10.0, 200.0))
    m = MeshBuilder()
    base = float(np.clip(hub * 0.035, 1.2, 4.5))
    tube(m, [[0, 0, -1.0], [0, 0, hub]], [base, base * 0.55], 12, TOWER_WHITE)
    nac = nacelle_size(rotor)
    _box(m, np.array([-nac * 0.6, 0.0]), np.array([1.0, 0.0]), nac * 1.1, nac * 0.45, hub - nac * 0.4, hub + nac * 0.5, TOWER_WHITE)
    hx = nac * 0.65
    tube(m, [[hx, 0, hub], [hx + nac * 0.5, 0, hub]], [nac * 0.4, 0.05], 10, TOWER_WHITE, cap=True)
    phase = _hash(seed, 3) * 2 * math.pi / 3
    blade = rotor / 2
    for k in range(3):
        ang = phase + k * 2 * math.pi / 3
        d = np.array([0.0, math.cos(ang), math.sin(ang)])
        root = np.array([hx + 0.3, 0.0, hub])
        path = [root + d * blade * t for t in (0.05, 0.25, 0.7, 1.0)]
        tube(m, path, [blade * 0.035, blade * 0.045, blade * 0.022, blade * 0.006], 4, TOWER_WHITE)
    return m, hub


def nacelle_size(rotor: float) -> float:
    return float(np.clip(rotor * 0.06, 2.0, 7.0))


def nacelle_top(tags: dict, hub: float) -> float:
    """Alto del techo de la góndola sobre el buje (para la baliza)."""
    rotor = _number(tags.get("rotor:diameter") or tags.get("generator:rotor_diameter")) or float(np.clip(hub * 1.15, 20.0, 180.0))
    return nacelle_size(rotor) * 0.5


def add_down_leads(mesh: MeshBuilder, x: float, y: float, z: float, across, spec: Spec) -> None:
    """Paso a subterráneo: cada fase baja por el apoyo hasta el suelo, con su terminal de porcelana y un ducto."""
    from .props import tube

    a, along = _frame(across)
    o = np.array([x, y])
    for k, (u, zz) in enumerate(spec.phases):
        top = o + a * u
        low = o + a * (k - (len(spec.phases) - 1) / 2) * 0.25 + along * 0.35
        _insulator(mesh, [top[0], top[1], z + zz - 0.2], [top[0], top[1], z + zz - 0.2 - max(0.6, spec.insulator * 0.5)], PORCELAIN)
        tube(mesh, [[top[0], top[1], z + zz - 0.2 - max(0.6, spec.insulator * 0.5)], [low[0], low[1], z + zz - 2.0], [low[0], low[1], z]], 0.03, 4, CABLE)
    duct = o + along * 0.35
    tube(mesh, [[duct[0], duct[1], z - 0.2], [duct[0], duct[1], z + 3.0]], 0.12, 6, GALVANISED, cap=True)


PIPE_COLOURS = {"gas": (0.85, 0.72, 0.15), "oil": (0.22, 0.22, 0.22), "water": (0.2, 0.36, 0.6), "heat": (0.7, 0.7, 0.68)}


def pipeline(mesh: MeshBuilder, line, ground, tags: dict, inside=None, step: float = 8.0) -> int:
    """Ducto sobre el suelo: un tubo apoyado en soportes cada ``step`` metros. ``diameter`` en mm; el color según
    ``substance`` (gas amarillo, petróleo negro, agua azul, calefacción gris)."""
    from .props import tube

    d = _number(tags.get("diameter"))
    radius = float(np.clip((d / 2000.0 if d and d > 20 else 0.25), 0.05, 0.8))
    colour = PIPE_COLOURS.get(str(tags.get("substance", "")).lower(), GALVANISED)
    lift = radius + float(np.clip(radius * 2.0, 0.4, 1.2))
    length = line.length
    n = max(1, int(length / step))
    pts = [line.interpolate(length * k / n) for k in range(n + 1)]
    path, supports = [], 0
    for p in pts:
        if inside is not None and not inside(p.x, p.y):
            if len(path) >= 2:
                tube(mesh, path, radius, 8, colour)
            path = []
            continue
        z = float(ground(p.x, p.y))
        path.append([p.x, p.y, z + lift])
        tube(mesh, [[p.x, p.y, z - 0.2], [p.x, p.y, z + lift - radius]], 0.08, 4, FENCE)
        supports += 1
    if len(path) >= 2:
        tube(mesh, path, radius, 8, colour)
    return supports


INSTANCE_MIN = 3  # desde tantos apoyos iguales, copias de un modelo
BEACON_HEIGHT = 45.0  # metros: desde aquí un apoyo lleva baliza roja de obstáculo


def top_of(spec: Spec) -> float:
    return max([z for _, z in spec.phases] + [z for _, z in spec.ground] + [spec.height]) + 0.3


def add_beacon(mesh: MeshBuilder, x: float, y: float, z: float, spec: Spec) -> bool:
    """Baliza roja en la punta de un apoyo alto. Devuelve si la puso."""
    if top_of(spec) < BEACON_HEIGHT:
        return False
    top = z + top_of(spec)
    _box(mesh, np.array([x, y]), np.array([1.0, 0.0]), 0.3, 0.3, top, top + 0.6, (1.0, 1.0, 1.0))
    return True


def signature(spec: Spec) -> tuple:
    """Dos apoyos con la misma firma son la misma malla: se dibujan como copias."""
    return (spec.design, spec.shaft, spec.coil, round(spec.height, 1), spec.vclass, spec.material, spec.lattice, spec.strain, spec.bundle,
            round(spec.insulator, 2), tuple(spec.phases), tuple(spec.ground), tuple(spec.arms))


class RailEnvelope:
    """Reserva visual del simulador. Usa el perfil construido, incluso sobre viaductos."""

    def __init__(self, tracks, strip):
        import shapely

        self.tracks = [track for track in tracks if track.rail_top is not None]
        self.tree = shapely.STRtree([track.line for track in self.tracks])
        self.strip = strip

    def ceiling(self, segment, width):
        """Altura a salvar por todo el haz. None si la proyección no toca una vía."""
        import shapely

        radius = self.strip + width
        result = None
        for i in self.tree.query(segment, predicate="dwithin", distance=radius):
            track = self.tracks[i]
            # Incluir las dos muestras que encierran el cruce aunque caiga entre ellas.
            xy = track.xy
            margin = np.linalg.norm(np.diff(xy, axis=0), axis=1).max(initial=0)
            near = shapely.dwithin(shapely.points(xy), segment, radius + margin)
            if near.any():
                z = float(track.rail_top[near].max()) + 8.0
                result = z if result is None else max(result, z)
        return result


def add_silhouette(mesh, x, y, z, across, spec):
    """LOD lejano de transmisión y distribución, sin diagonales ni aisladores."""
    from .props import tube

    axis = np.asarray(across)
    centre = np.array([x, y])

    def point(u, h):
        return [*(centre + u * axis), z + h]

    if spec.design == "pole" and spec.vclass == "distribution":
        colour = (0.14, 0.077, 0.04) if spec.material == "wood" else (0.35, 0.33, 0.3)
        tube(mesh, [point(0, 0), point(0, spec.height + 0.40)], [0.18, 0.11], 3, colour)
        for h, left, right in spec.arms:
            tube(mesh, [point(left, h), point(right, h)], 0.089, 3, colour)
        return
    base, tip = body_width(spec)
    if spec.design == "monopole":
        tube(mesh, [point(0, 0), point(0, spec.height)], [0.48, 0.25], 4, spec.colour())
    else:
        for sign in (-1, 1):
            tube(mesh, [point(sign * base, 0), point(sign * tip, spec.height)], 0.25, 3, spec.colour())
    for h, left, right in spec.arms:
        tube(mesh, [point(left, h), point(right, h)], 0.21, 3, spec.colour())


# Franjas de cromaticidad constante. El eje U conserva la luminosidad continua de
# cada vértice del fuste, incluso si Godot carga COLOR_0 sin activar su albedo.
_TINTS = np.array([[1, 1, 1], [1, 0.54, 0.26], [1, 0.88, 0.75], [0.67, 1, 0.91],
                   [0.84, 0.9, 1], [1, 0.96, 0.89], [1, 0.82, 0.12], [0.91, 1, 0.97]], np.float32)


def tint_texture():
    """Paleta sRGB procedural compartida por los materiales eléctricos."""
    import io
    from PIL import Image

    linear = _TINTS[:, None, :] * np.linspace(0, 1, 256)[None, :, None]
    rgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    out = io.BytesIO()
    Image.fromarray(np.repeat(np.round(rgb * 255).astype(np.uint8), 16, axis=0)).save(out, format="PNG")
    return out.getvalue()


def tint_uv(mesh):
    """Solo para mallas sin mapa UV propio. No cambia índices, normales ni superficies."""
    if mesh.empty:
        return mesh
    pos, nrm, uv, col, idx = mesh.arrays()
    rgb = col[:, :3]
    value = rgb.max(axis=1)
    tone = rgb / np.maximum(value[:, None], 1e-6)
    # Comparar por bloques, sin una matriz de vértices × colores de todo el corredor.
    for start in range(0, len(pos), 16384):
        sl = slice(start, start + 16384)
        dist = ((tone[sl, None, :] - _TINTS[None, :, :]) ** 2).sum(axis=2)
        uv[sl, 1] = (dist.argmin(axis=1) + 0.5) / len(_TINTS)
    uv[:, 0] = (np.clip(value, 0, 1) * 255 + 0.5) / 256
    rgb[:] = 1
    result = MeshBuilder()
    result.add(pos, nrm, idx, uv, col)
    return result
