"""Trincheras y terraplenes, pistas centrales, anchos por pista y señales que salen de la forma de las calles."""

import math

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from mapgen import earthworks, rails, signs, streets
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import flat_heightfield

RULES = load_rules(None)
MARKS = {"solid_centre_from_lanes": 4}


def road(tags, coords=((0, 0), (200, 0))):
    return streets.classify_way(Feature("road", LineString(coords), {"highway": "secondary", **tags}), RULES)


def test_cutting_digs_and_embankment_fills_with_slopes():
    hf = flat_heightfield(-200, -200, 201, 201, 2, 2)
    feats = [Feature("rail", LineString([(-190, 0), (190, 0)]), {"railway": "rail", "cutting": "yes"}),
             Feature("road", LineString([(-190, 100), (190, 100)]), {"highway": "primary", "embankment": "yes"}),
             Feature("road", LineString([(-190, -100), (190, -100)]), {"highway": "primary", "embankment": "yes", "bridge": "yes"})]  # fmt: skip
    house = box(-10, 90, 10, 140)
    done = earthworks.apply(hf, feats, RULES, house)
    assert done["cuttings"] == 1 and done["embankments"] == 1  # el puente no cuenta
    rule = RULES["earthworks"]
    z = lambda x, y: float(hf.sample(np.array([x]), np.array([y]))[0])  # noqa: E731
    assert z(0, 0) == pytest.approx(-rule["cutting_depth"])
    assert -rule["cutting_depth"] < z(0, 6) < 0  # el talud
    assert z(0, 30) == 0 and abs(z(-189, 0)) < 0.2  # lejos de la vía y en sus extremos, el terreno no cambia
    assert z(60, 100) == pytest.approx(rule["embankment_height"] * rule["road_share"])
    assert z(0, 100) == 0  # bajo la casa no se rellena
    assert z(0, -100) == 0
    one_side = flat_heightfield(-200, -200, 201, 201, 2, 2)
    earthworks.apply(one_side, [Feature("rail", LineString([(-190, 0), (190, 0)]), {"railway": "rail", "cutting": "left"})], RULES)
    assert float(one_side.sample(np.array([0.0]), np.array([0.0]))[0]) == pytest.approx(-rule["cutting_depth"] / 2)


def test_rail_slope_softens_between_samples():
    ratio = np.array([1.5, 1.5, 1.5, 0.67, 1.5, 1.5, 1.5, 1.5, 1.5])
    soft = rails._soften(ratio)
    assert soft[1] == soft[5] == 0.67 and soft[-1] == 1.5


def test_centre_turn_lane_and_reversible_markings():
    w = road({"lanes": "5", "lanes:both_ways": "1"})
    kind, half = streets.centre_lane(w)
    assert kind == "turn" and half > 1.0
    assert streets.side_lanes(w) == (2, 2)
    lines = streets.paint_lines(w, MARKS, 3.3)
    centre = [(d, solid) for d, solid, c in lines if c]
    assert (half, True) in centre and (-half, True) in centre and any(not solid for _, solid in centre)
    # Las pistas de cada sentido empiezan al borde de la central.
    layout = streets.lane_layout(w, 1, True, 3.3)
    assert min(abs(o) for o, _ in layout) == pytest.approx(half + 3.3 / 2, abs=0.05)
    rev = road({"lanes": "3", "lanes:both_ways": "1", "turn:lanes:both_ways": "none"})
    assert streets.centre_lane(rev)[0] == "reversible"
    assert all(not solid for _, solid, c in streets.paint_lines(rev, MARKS, 3.3) if c)
    assert streets.centre_lane(road({"oneway": "reversible", "lanes": "2"}))[0] == "reversible"
    assert streets.centre_lane(road({"lanes": "2"}))[0] == ""


def test_width_per_lane():
    w = road({"oneway": "yes", "lanes": "3", "width:lanes": "3.5|3|3"})
    assert w.width == pytest.approx(10.1)
    layout = streets.lane_layout(w, 1, True, 3.3)
    assert [wide for _, wide in layout] == [3.5, 3.0, 3.0]
    assert layout[0][0] == pytest.approx(9.5 / 2 - 1.75)
    lines = [d for d, _, _ in streets.paint_lines(w, MARKS, 3.3)]
    assert sorted(lines) == pytest.approx([-1.75, 1.25])
    # Si no calza con las pistas, se ignora.
    bad = road({"oneway": "yes", "lanes": "2", "width:lanes": "3.5|3|3"})
    assert len(streets.lane_layout(bad, 1, True, 3.3)) == 2


def test_more_signs_from_street_shape():
    area = box(-300, -300, 300, 300)

    def spot(w, at, lateral, direction):
        dx, dy = streets._direction(w.line, at)
        p = w.line.interpolate(at)
        return p.x - dy * lateral, p.y + dx * lateral, dx * direction, dy * direction

    def free(x, y):
        return area.contains(Point(x, y))

    one = road({"oneway": "yes"}, ((0, 0), (100, 0)))
    ring = road({"junction": "roundabout"}, ((100, 0), (120, 20), (140, 0), (120, -20), (100, 0)))
    ban = road({"parking:both": "no_stopping"}, ((0, 50), (200, 50)))
    cross = road({}, ((0, -100), (200, -100)))
    roads = [one, ring, ban, cross]
    junctions = streets.junction_points(roads)
    rows = streets.more_signs(roads, [(cross, 100.0)], junctions, spot, free, -1.0, 0.7)
    kinds = [row[3] for row in rows]
    assert "no_entry" in kinds and "roundabout" in kinds and "no_stopping" in kinds and kinds.count("crossing") == 2
    entry = next(row for row in rows if row[3] == "no_entry")
    assert entry[0] > 90 and math.cos(entry[2]) < -0.9  # al final, mirando a quien viene en contra
    assert streets.parking_ban({"parking:lane:right": "no_parking"}, "right") == "no_parking"
    assert streets.parking_ban({"parking:right": "lane"}, "right") == ""


def test_new_sign_tiles_in_both_styles():
    for kind, shapes in signs.SHAPES.items():
        for style, shape in shapes.items():
            tile = signs.draw_tile(shape)
            assert tile.size == (signs.TILE, signs.TILE) and np.asarray(tile)[..., 3].mean() > 60, (kind, style)
    poles, plates, atlas = signs.build([(0, 0, 0, "crossing", ""), (5, 0, 0, "roundabout", "cw")], [0.0, 0.0], RULES)
    assert len(plates.arrays()[0]) == 16 and atlas[:4] == b"\x89PNG"
