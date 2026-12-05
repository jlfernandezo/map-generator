"""Reglas de calles: cómo se convierte una vía de OpenStreetMap en calzada, veredas,
demarcación y mobiliario. Todo se puede cambiar con un archivo JSON (``--rules``).

Las etiquetas de OSM mandan cuando existen (``lanes``, ``width``, ``sidewalk``, ``oneway``);
estas reglas son lo que se asume cuando no dicen nada.
"""

from __future__ import annotations

import copy
import json

DEFAULT_RULES: dict = {
    # Lado por el que se conduce: decide dónde van los semáforos.
    # Entorno: "auto" lo deduce de cuánto hay construido; "urban" o "rural" lo fijan.
    # En entorno rural no hay veredas ni faroles (salvo que OSM los indique) y el suelo sin datos no es pavimento.
    "context": "auto",
    "driving_side": "auto",  # auto: según el país; o "right" / "left"
    "lane_width": 3.3,
    # Velocidades máximas (km/h) que se asumen en el grafo de calles cuando OSM no trae ``maxspeed``.
    # Vacío: las generales del país. Claves: urban, rural, motorway, o un tipo de vía (living_street, service, track…).
    "speeds": {},
    # Por tipo de vía (etiqueta highway):
    #   width        ancho de calzada en metros si OSM no trae lanes ni width
    #   lanes        pistas totales que se asumen
    #   sidewalk     ancho de vereda por lado (0 = sin vereda)
    #   centre_line  eje central en vías de doble sentido
    #   edge_lines   líneas de borde continuas
    #   lamps        distancia entre faroles en metros (0 = sin faroles)
    #   trees        distancia entre árboles de vereda en metros (0 = solo los que trae OSM)
    "roads": {
        "motorway":       {"width": 14.0, "lanes": 4, "sidewalk": 0.0, "centre_line": True,  "edge_lines": True,  "lamps": 40, "trees": 0},
        "trunk":          {"width": 12.0, "lanes": 4, "sidewalk": 0.0, "centre_line": True,  "edge_lines": True,  "lamps": 40, "trees": 0},
        "primary":        {"width": 11.0, "lanes": 3, "sidewalk": 3.0, "centre_line": True,  "edge_lines": False, "lamps": 30, "trees": 0},
        "secondary":      {"width": 9.0,  "lanes": 2, "sidewalk": 2.5, "centre_line": True,  "edge_lines": False, "lamps": 30, "trees": 0},
        "tertiary":       {"width": 8.0,  "lanes": 2, "sidewalk": 2.2, "centre_line": True,  "edge_lines": False, "lamps": 35, "trees": 0},
        "residential":    {"width": 6.5,  "lanes": 2, "sidewalk": 1.8, "centre_line": False, "edge_lines": False, "lamps": 40, "trees": 0},
        "unclassified":   {"width": 6.5,  "lanes": 2, "sidewalk": 1.5, "centre_line": False, "edge_lines": False, "lamps": 45, "trees": 0},
        "living_street":  {"width": 5.5,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 40, "trees": 0},
        "service":        {"width": 3.8,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "busway":         {"width": 6.5,  "lanes": 2, "sidewalk": 0.0, "centre_line": True,  "edge_lines": False, "lamps": 0,  "trees": 0},
        "road":           {"width": 6.0,  "lanes": 2, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "track":          {"width": 3.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "motorway_link":  {"width": 7.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": True,  "lamps": 0,  "trees": 0},
        "trunk_link":     {"width": 7.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": True,  "lamps": 0,  "trees": 0},
        "primary_link":   {"width": 6.5,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "secondary_link": {"width": 6.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "tertiary_link":  {"width": 6.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
    },
    # Vías peatonales y ciclovías: ancho en metros.
    "paths": {"pedestrian": 5.0, "footway": 2.0, "path": 1.6, "cycleway": 2.2, "steps": 2.2, "bridleway": 2.0},
    "sidewalk": {
        "curb_height": 0.15,       # altura de la solera sobre la calzada
        "building_gap": 0.0,       # espacio que se deja entre vereda y fachada
    },
    "markings": {
        "line_width": 0.12,
        "dash": 3.0,               # largo del trazo de las líneas segmentadas
        "gap": 5.0,                # separación entre trazos
        "solid_centre_from_lanes": 4,  # desde cuántas pistas el eje central es continuo
        "junction_clearance": 2.0, # metros sin demarcación antes de cada cruce
        "crosswalk_stripe": 0.5,   # ancho de cada franja del paso de cebra
        "crosswalk_gap": 0.5,
        "crosswalk_depth": 3.0,    # largo del paso en el sentido de la calle
    },
    "lamps": {
        "offset": 0.6,             # distancia desde el borde de la calzada
        "height": 8.5,
        "prefer_osm": True,        # usar los faroles que trae OSM; la regla solo rellena donde faltan
        "max": 1500,
    },
    "street_trees": {"offset": 1.0, "max": 3000},
    "buildings": {
        # Forma de techo que se asume por tipo de edificio cuando OSM no trae roof:shape.
        # Formas: flat, gabled (dos aguas), hipped (cuatro aguas), pyramidal, dome, round, skillion.
        # Solo se aplica a plantas simples, de hasta 2.500 m² y 30 m de alto.
        # Según el clima del lugar, el techo normal de las casas cambia (plano en desierto cálido, a dos aguas
        # donde nieva, a cuatro aguas en el trópico). Con false se usa la tabla de abajo tal cual en todo el mundo.
        "roofs_by_climate": True,
        "default_roofs": {
            "church": "gabled", "cathedral": "gabled", "chapel": "gabled", "basilica": "gabled",
            "house": "hipped", "detached": "hipped", "semidetached_house": "hipped", "bungalow": "hipped",
            "terrace": "gabled", "hut": "gabled", "cabin": "gabled", "barn": "gabled", "farm": "hipped",
        },
    },
    # Relieve falso: un lomo o un hoyo que sube y vuelve a bajar dentro de window_m metros,
    # con pendiente de hasta max_slope_deg grados, se aplana. Lo demás se respeta.
    "terrain": {
        "flatten": {
            "enabled": True,
            "window_m": 200.0,
            "max_slope_deg": 5.0,
            "remove_dips": True,   # aplanar también los hoyos, no solo los lomos
            "use_buildings": True, # un lomo no más alto que los edificios que tiene encima es falso
        },
    },
}  # fmt: skip


def _merge(base: dict, extra: dict, where: str = "") -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value, f"{where}{key}.")
        elif key in base or where.startswith("roads.") or where in ("buildings.default_roofs.", "speeds."):
            base[key] = value
        else:
            raise ValueError(f"Regla desconocida: {where}{key}")
    return base


def load_rules(path: str | None = None, overrides: dict | None = None) -> dict:
    """Reglas por omisión, con lo que traiga el archivo JSON encima."""
    rules = copy.deepcopy(DEFAULT_RULES)
    if path:
        with open(path, encoding="utf-8") as fh:
            _merge(rules, json.load(fh))
    if overrides:
        _merge(rules, overrides)
    return rules


def road_rule(rules: dict, highway: str) -> dict | None:
    rule = rules["roads"].get(highway)
    if rule is None:
        return None
    # Un tipo definido a medias en el archivo del usuario hereda de «residential».
    return {**rules["roads"]["residential"], **rule}
