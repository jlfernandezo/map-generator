"""Luminarias según la calle: el estilo de cada farol, cómo se reparten y cada cuánto (``mapgen.luminaires``)."""

import math

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from mapgen import luminaires, overhead, streets
from mapgen.gltf import Node
from mapgen.osm import Feature
from mapgen.rules import load_rules

RULES = load_rules()
AREA = box(-300, -300, 300, 300)


def _way(coords, highway="residential", osm_id=5, **tags):
    w = streets.classify_way(Feature("road", LineString(coords), {"highway": highway, **tags}, osm_id), RULES)
    streets.apply_context(w, True)
    return w


def _free_of(ways):
    carriage = [w.line.buffer(w.width / 2) for w in ways]
    return lambda x, y: AREA.contains(Point(x, y)) and not any(c.contains(Point(x, y)) for c in carriage)


def _plan(roads, paths=(), features=(), medians=None, plazas=None):
    return luminaires.plan(list(roads), list(paths), list(features), AREA, _free_of(list(roads)), RULES, medians, plazas)


# ------------------------------------------------------------------ etiquetas de OSM


def test_osm_tags_decide_mount_height_count_and_colour():
    assert luminaires.read_tags({"support": "wall_mounted"})["style"] == "wall"
    assert luminaires.read_tags({"lamp_mount": "wall"})["style"] == "wall"
    assert luminaires.read_tags({"support": "utility_pole"})["style"] == "utility"
    assert luminaires.read_tags({"lamp_mount": "cast_steel_mast"})["style"] == "heritage"
    assert luminaires.read_tags({"lamp_type": "gaslight"})["style"] == "heritage"
    assert luminaires.read_tags({"support": "ground"})["style"] == "park"
    assert luminaires.read_tags({"lamp_mount": "bent_mast"})["style"] is None  # el lugar decide
    told = luminaires.read_tags({"height": "6 m", "light:count": "2", "light:method": "high_pressure_sodium"})
    assert (told["height"], told["count"], told["kelvin"]) == (6.0, 2, 2000.0)
    assert luminaires.read_tags({"light:method": "LED"})["kelvin"] == 4000.0
    assert luminaires.read_tags({"light:colour_temperature": "3000K"})["kelvin"] == 3000.0
    assert luminaires.read_tags({"height": "90"})["height"] is None  # un alto imposible no se usa


def test_style_follows_the_road_and_the_place():
    assert luminaires.road_style("motorway") == luminaires.road_style("trunk_link") == "highway"
    assert luminaires.road_style("primary") == luminaires.road_style("secondary") == "avenue"
    assert luminaires.road_style("residential") == luminaires.road_style("tertiary") == "street"
    assert luminaires.road_style("residential", historic=True) == "heritage"
    assert luminaires.road_style("primary", historic=True) == "avenue"  # una avenida del centro sigue siendo avenida
    common = dict(road_gap=1.0, median=False, plaza=False, park=False, historic=False)
    assert luminaires.osm_style({}, "primary", **common) == "avenue"
    assert luminaires.osm_style({}, "primary", **{**common, "median": True}) == "median"
    assert luminaires.osm_style({"light:count": "2"}, "trunk", **common) == "median"
    assert luminaires.osm_style({}, "residential", **{**common, "plaza": True}) == "heritage"
    assert luminaires.osm_style({}, "residential", **{**common, "park": True, "road_gap": 9.0}) == "park"
    assert luminaires.osm_style({}, "residential", **{**common, "road_gap": 30.0, "historic": True}) == "heritage"
    assert luminaires.osm_style({}, None, **{**common, "road_gap": math.inf}) == "park"
    # Lo que dice OSM manda sobre el lugar.
    assert luminaires.osm_style({"support": "wall_mounted"}, "primary", **{**common, "plaza": True}) == "wall"


# ------------------------------------------------------------------ espaciado y disposición


def test_arrangement_compares_width_with_height():
    assert luminaires.arrangement(6.5, 8.0) == "single"
    assert luminaires.arrangement(11.0, 8.0) == "staggered"
    assert luminaires.arrangement(12.0, 8.0) == "staggered"
    assert luminaires.arrangement(14.0, 8.0) == "opposite"


def test_spacing_is_proportional_to_height():
    assert luminaires.spacing(32.0, 8.0, 8.0) == pytest.approx(32.0)
    assert luminaires.spacing(32.0, 12.0, 8.0) == pytest.approx(48.0)
    assert luminaires.spacing(32.0, 4.0, 8.0) == pytest.approx(16.0)
    assert luminaires.spacing(0.0, 12.0, 8.0) == 0.0


def test_stations_one_side_staggered_or_opposite():
    single = luminaires.stations(200.0, 40.0, "single", side=-1.0)
    assert len(single) == 5 and all(side == -1.0 for _, side in single)
    assert np.allclose(np.diff([at for at, _ in single]), 40.0)
    zigzag = luminaires.stations(200.0, 40.0, "staggered")
    assert [side for _, side in zigzag] == [1.0, -1.0, 1.0, -1.0, 1.0]
    pairs = luminaires.stations(200.0, 40.0, "opposite")
    assert len(pairs) == 10 and pairs[0][0] == pairs[1][0] and {pairs[0][1], pairs[1][1]} == {1.0, -1.0}
    assert luminaires.stations(10.0, 40.0, "single") == []  # un tramo corto no lleva farol
    assert luminaires.stations(30.0, 40.0, "single") == [(15.0, 1.0)]


# ------------------------------------------------------------------ plan


def _rows(rows, style):
    return [r for r in rows if r[3] == style]


def test_motorway_gets_tall_lamps_further_apart_than_a_residential_street():
    motorway = _way([(-250, 0), (250, 0)], "motorway", osm_id=1)
    houses = _way([(-250, 100), (250, 100)], "residential", osm_id=2)
    rows = _plan([motorway, houses])
    tall = _rows(rows, "highway")
    low = _rows(rows, "street")
    assert tall and low and len(rows) == len(tall) + len(low)
    assert all(r[4] == pytest.approx(12.0) for r in tall) and all(r[4] == pytest.approx(8.0) for r in low)
    gap_tall = np.diff(sorted(r[0] for r in tall))
    gap_low = np.diff(sorted(r[0] for r in low))
    # 30 m de la regla para 8 m de alto, estirados a 12 m: 45 m.
    assert np.median(gap_tall) == pytest.approx(45.0, abs=1.0)
    assert np.median(gap_low) == pytest.approx(32.0, abs=1.0)
    # Calle de barrio (6,5 m de calzada, 8 m de alto): todos a un mismo lado y el brazo hacia la calzada.
    assert len({np.sign(r[1] - 100) for r in low}) == 1
    for x, y, yaw, *_ in low:
        assert abs(math.sin(yaw)) == pytest.approx(1.0) and np.sign(math.sin(yaw)) == -np.sign(y - 100)


def test_wide_avenue_gets_lamps_on_both_sides():
    avenue = _way([(-200, 0), (200, 0)], "primary", osm_id=3, lanes="6", width="22")
    rows = _plan([avenue])
    assert rows and all(r[3] == "avenue" for r in rows)
    north = sorted(r[0] for r in rows if r[1] > 0)
    south = sorted(r[0] for r in rows if r[1] < 0)
    assert north == pytest.approx(south)  # enfrentados


def test_dual_carriageway_gets_double_arm_poles_in_the_median():
    a = _way([(-200, 6), (200, 6)], "trunk", osm_id=10, oneway="yes")
    b = _way([(200, -6), (-200, -6)], "trunk", osm_id=11, oneway="yes")
    median = box(-200, -6 + b.width / 2 + 0.5, 200, 6 - a.width / 2 - 0.5)
    rows = _plan([a, b], medians=median)
    double = _rows(rows, "median")
    assert double and all(abs(r[1]) < 1.0 for r in double)  # al centro del bandejón
    assert len(double) == len({round(r[0]) for r in double})  # una sola fila para las dos calzadas
    assert all(abs(math.cos(r[2])) < 1e-6 for r in double)  # los brazos, a lo ancho de la vía
    assert not _rows(rows, "highway")  # las calzadas de un sentido quedan iluminadas desde el bandejón
    assert luminaires.heads("median", 12.0)[1][0] == -luminaires.heads("median", 12.0)[0][0]


def test_heritage_district_and_park_paths():
    old = [Feature("building", box(x, 20, x + 15, 35), {"building": "yes", "heritage": "2"}, 100 + k) for k, x in enumerate((-75, -45, -15, 15, 45, 75))]
    street = _way([(-200, 0), (200, 0)], "residential", osm_id=20)
    rows = _plan([street], features=old)
    assert rows and all(r[3] == "heritage" for r in rows)
    assert np.median(np.diff(sorted(r[0] for r in rows))) == pytest.approx(32.0 * 4.5 / 8.0, abs=1.0)

    park = Feature("park", box(-150, 50, 150, 250), {"leisure": "park"}, 200)
    path = streets.classify_way(Feature("road", LineString([(-140, 150), (140, 150)]), {"highway": "footway"}, 201), RULES)
    lonely = streets.classify_way(Feature("road", LineString([(-140, -150), (140, -150)]), {"highway": "footway"}, 202), RULES)
    rows = _plan([], paths=[path, lonely], features=[park])
    assert rows and all(r[3] == "park" and r[1] > 100 for r in rows)  # el sendero fuera del parque, sin `lit`, queda oscuro
    assert all(abs(abs(r[1] - 150) - (path.width / 2 + 0.4)) < 1e-6 for r in rows)
    lit = streets.classify_way(Feature("road", LineString([(-140, -150), (140, -150)]), {"highway": "footway", "lit": "yes"}, 203), RULES)
    assert _plan([], paths=[lit])


def test_osm_lamps_keep_their_place_and_fill_only_the_gaps():
    street = _way([(-200, 0), (200, 0)], "primary", osm_id=30)
    plaza = box(-50, 30, 50, 90)
    feats = [
        Feature("street_lamp", Point(0, 9), {"highway": "street_lamp", "height": "11", "light:method": "sodium"}, 1),
        Feature("street_lamp", Point(0, 60), {"highway": "street_lamp"}, 2),
        Feature("street_lamp", Point(120, 9), {"highway": "street_lamp", "support": "wall_mounted"}, 3),
    ]
    rows = _plan([street], features=feats, plazas=plaza)
    first, square, wall = rows[:3]
    assert (first[3], first[4], first[5]) == ("avenue", 11.0, 2000.0)
    assert square[3] == "heritage" and wall[3] == "wall"
    assert math.sin(first[2]) == pytest.approx(-1.0)  # mira a la calzada
    # La regla no pone otro a menos de la mitad del espaciado (hasta 20 m) de uno real.
    for x, y, *_ in rows[3:]:
        assert math.hypot(x - 0, y - 9) >= 20.0 - 1e-6


# ------------------------------------------------------------------ modelos, luces y montaje en postes


@pytest.mark.parametrize("style", list(luminaires.STYLES))
def test_every_style_has_a_body_and_a_glowing_head(style):
    model = luminaires.model(style)
    assert not model["props"].empty and not model["glow"].empty
    pos = model["glow"].arrays()[0]
    reach, height = luminaires.heads(style, luminaires.STYLES[style].height)[0]
    near = np.min(np.hypot(pos[:, 0] - reach, pos[:, 2] - height))
    assert near < 0.6  # la luz sale de la pantalla
    if luminaires.STYLES[style].node == "Lamps":
        assert model["props"].arrays()[0][:, 2].min() < 0.0  # con poste propio, enterrado un poco
    else:
        assert model["props"].arrays()[0][:, 2].min() > 3.0  # solo el brazo, colgado de un poste o un muro


def test_shared_models_scale_to_the_height_asked():
    rows = [(0, 0, 0, "avenue", 10.0, None), (10, 0, 0, "avenue", 12.0, None), (20, 0, 0, "park", 3.8, None)]
    groups = luminaires.groups(rows, RULES)
    assert set(groups) == {"avenue", "park"}
    ids, scale = groups["avenue"]
    assert ids == [0, 1] and scale == pytest.approx([1.0, 1.2])
    lights = luminaires.light_rows(rows, np.zeros(3), (1, 1, 1), 150.0, RULES)
    assert [round(l["z"], 2) for l in lights] == [10.0, 12.0, 3.5]
    assert lights[0]["x"] == pytest.approx(luminaires.STYLES["avenue"].arm + luminaires.HEAD)
    assert all(l["cone"] <= 89.0 for l in lights)  # glTF no admite focos de más de 90°


def test_street_lamps_on_a_distribution_pole_become_brackets():
    rows = [(0.0, 5.0, -math.pi / 2, "street", 8.0, None), (30.0, 5.0, -math.pi / 2, "street", 8.0, None), (60.0, 5.0, 0.0, "heritage", 4.5, None)]
    z = np.array([1.0, 1.0, 1.0])
    nodes, lamp_nodes = [], {}
    for style, (ids, scale) in luminaires.groups(rows, RULES).items():
        node = Node(luminaires.node_name(style), [], np.column_stack([np.zeros((len(ids), 2)), z[ids], np.zeros(len(ids)), np.ones(len(ids)), scale]))
        nodes.append(node)
        lamp_nodes[style] = (node, ids)
    lights = luminaires.light_rows(rows, z, (1, 1, 1), 150.0, RULES)
    moved = luminaires.remount(nodes, lamp_nodes, rows, [1, 2], lights, 7.5, lambda m: [(mesh, 0) for mesh in m.values()])
    assert moved == 1  # la farola ornamental no se monta en un poste
    assert len(lamp_nodes["street"][0].instances) == 1 and lamp_nodes["street"][1] == [0]
    bracket = nodes[-1]
    assert bracket.name == "LampBrackets_Bracket" and len(bracket.instances) == 1
    assert lights[1]["z"] == pytest.approx(1.0 + 7.5) and lights[1]["style"] == "bracket"
    assert lights[0]["z"] == pytest.approx(9.0)


def test_overhead_poles_take_only_neighbourhood_lamps():
    w = _way([(-150, 0), (150, 0)])
    rule = RULES["overhead_lines"]
    houses = [box(-140 + k * 18, 8, -130 + k * 18, 18) for k in range(16)]
    zone = overhead.Zones(rule, "cl", True, [(h, 6.0) for h in houses], [], [], (-200.0, -200.0, 200.0, 200.0))
    reach = w.edge(1) + rule["offset"]
    lamps = [(-3.0, reach + 0.15, 0.0, "heritage", 4.5, None), (40.0, reach + 0.15, 0.0, "street", 8.0, None)]
    out = overhead.plan([w], zone, rule, lambda x, y: abs(y) > w.width / 2, lamps=lamps)
    pts = [(p.x, p.y) for p, _, _ in out["poles"]]
    assert out["lamp_ids"] == [1] and out["lamps"] == 1
    assert (40.0, reach + 0.15) in pts and (-3.0, reach + 0.15) not in pts
