"""Señalética vial: traffic_sign de OSM, PARE en la entrada menor, sentido único, paradero sin refugio y postes."""

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import signage, signs, streets
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField

AREA = box(-150, -150, 150, 150)


def _flat(size=150.0):
    return HeightField(-size, -size, 4.0, 4.0, np.zeros((int(size / 2) + 1, int(size / 2) + 1)))


def _road(highway, coords, osm_id, **tags):
    return Feature("road", LineString(coords), {"highway": highway, **tags}, osm_id)


def _cross(minor="residential", **minor_tags):
    """Avenida este-oeste y una calle local que llega desde el sur hasta el cruce (0, 0) y sigue al norte."""
    return [
        _road("primary", [(-140, 0), (0, 0)], 1),
        _road("primary", [(0, 0), (140, 0)], 2),
        _road(minor, [(0, -140), (0, 0)], 3, **minor_tags),
        _road(minor, [(0, 0), (0, 140)], 4, **minor_tags),
    ]


def _build(features, **over):
    rules = load_rules(overrides={"country": "CL", "signs": over} if over else {"country": "CL"})
    return streets.build_streets(features, _flat(), AREA, rules, [], Polygon(), 8.0)


def _kinds(result, kind):
    return [row for row in result.signs if row[3] == kind]


def test_parse_traffic_sign_reads_words_codes_and_values():
    assert signage.parse_traffic_sign("DE:274[50],1020-30;DE:206") == [("speed", "50"), ("stop", "")]
    assert signage.parse_traffic_sign("US:R2-1", {"maxspeed": "35 mph"}) == [("speed", "35")]
    assert signage.parse_traffic_sign("give_way") == [("give_way", "")]
    assert signage.parse_traffic_sign("ES:R-301[40];ES:R-101") == [("speed", "40"), ("no_entry", "")]
    assert signage.parse_traffic_sign("XX:999") == [] and signage.parse_traffic_sign("maxspeed") == []  # sin valor no hay placa


def test_implied_stop_goes_on_the_local_street_facing_the_junction():
    result = _build(_cross())
    stops = _kinds(result, "stop")
    assert len(stops) == 2  # una por cada tramo local que llega; la avenida no lleva
    for x, y, yaw, _, _ in stops:
        heading = (math.cos(yaw), math.sin(yaw))
        assert abs(heading[0]) < 0.05  # va por la calle norte-sur
        assert heading[1] * -y > 0  # mirando a quien va hacia el cruce
        assert x * heading[1] > 0  # a la derecha de quien llega (Chile: se conduce por la derecha)
    off = load_rules(overrides={"country": "CL", "signs": {"implied": "none"}})
    assert not _kinds(streets.build_streets(_cross(), _flat(), AREA, off, [], Polygon(), 8.0), "stop")


def test_no_implied_stop_near_a_traffic_signal_or_between_equal_streets():
    signal = [Feature("traffic_signals", Point(0, 0), {"highway": "traffic_signals"}, 9)]
    assert not _kinds(_build(_cross() + signal), "stop")
    same = [_road("residential", c, i) for i, c in enumerate(([(-140, 0), (0, 0)], [(0, 0), (140, 0)], [(0, -140), (0, 0)]), 1)]
    assert not _kinds(_build(same), "stop")


def test_osm_stop_drawn_on_the_junction_goes_only_on_the_minor_entries():
    node = [Feature("stop", Point(0, 0), {"highway": "stop"}, 9)]
    stops = _kinds(_build(_cross() + node, implied="none"), "stop")
    assert len(stops) == 2 and all(abs(math.cos(yaw)) < 0.05 for _, _, yaw, _, _ in stops)
    every = [Feature("stop", Point(0, 0), {"highway": "stop", "stop": "all"}, 9)]
    assert len(_kinds(_build(_cross() + every, implied="none"), "stop")) == 4


def test_traffic_sign_nodes_place_plates_on_the_right_side():
    on_road = Feature("traffic_sign", Point(60, 0), {"traffic_sign": "DE:274[30]", "direction": "backward"}, 11)
    beside = Feature("traffic_sign", Point(-50, 9), {"traffic_sign": "no_entry"}, 12)
    feats = [_road("secondary", [(-140, 0), (140, 0)], 1)]
    rules = load_rules(overrides={"country": "CL", "signs": {"speed_limits": False}})
    result = streets.build_streets(feats, _flat(), AREA, rules, [], Polygon(), 8.0, sign_nodes=[on_road, beside])
    speed = _kinds(result, "speed")
    assert len(speed) == 1 and speed[0][4] == "30"
    x, y, yaw = speed[0][:3]
    assert math.cos(yaw) < -0.99 and y > 0  # hacia el oeste, a la derecha de quien va al oeste (norte)
    entry = _kinds(result, "no_entry")
    assert entry and (entry[0][0], entry[0][1]) == (-50, 9)
    assert math.cos(entry[0][2]) < -0.99  # al norte de la calle: lo ve quien va al oeste


def test_one_way_plate_has_two_faces_with_the_arrow_along_the_street():
    feats = [
        _road("secondary", [(-140, 0), (0, 0)], 1),
        _road("secondary", [(0, 0), (140, 0)], 2),
        _road("residential", [(0, 0), (0, 120)], 3, oneway="yes"),
    ]
    result = _build(feats, implied="none")
    pair = _kinds(result, "one_way")
    assert len(pair) == 2 and {row[4] for row in pair} == {"left", "right"}
    for x, y, yaw, _, word in pair:
        tx, ty = math.cos(yaw), math.sin(yaw)
        right = (ty, -tx)  # derecha de quien mira la cara
        assert (right[1] > 0.99) == (word == "right")  # la flecha apunta al norte, el sentido de la vía
        assert 0 < y < 20
    poles = signs.pole_instances(pair, [0.0, 0.0], load_rules())
    assert len(poles) == 1  # las dos caras comparten poste


def test_bus_stop_without_shelter_gets_a_pole():
    feats = [_road("secondary", [(-140, 0), (140, 0)], 1),
             Feature("bus_stop", Point(20, -9), {"highway": "bus_stop", "shelter": "no"}, 21),
             Feature("bus_stop", Point(-20, -9), {"highway": "bus_stop"}, 22)]  # fmt: skip
    result = _build(feats)
    poles = _kinds(result, "bus_stop")
    assert len(poles) == 1 and poles[0][:2] == (20, -9) and math.cos(poles[0][2]) > 0.99  # al sur: lo ve el que va al este
    assert len(result.props["bus_shelters"]) == 1


def test_new_plates_share_the_atlas_and_poles_are_instances():
    rows = [(0.0, 0.0, 0.0, "one_way", "right"), (0.0, 0.0, math.pi, "one_way", "left"), (5.0, 0.0, 0.0, "bus_stop", ""),
            (9.0, 0.0, 0.0, "give_way", "")]  # fmt: skip
    us = load_rules(overrides={"country": "US"})
    poles, plates, atlas = signs.build(rows, np.zeros(4), us, poles_too=False)
    assert poles.empty and plates.triangle_count == 4 * 4
    pos = plates.arrays()[0]
    assert np.ptp(pos[:4, 1]) > 2.5 * np.ptp(pos[:4, 2])  # la placa de sentido único es apaisada
    inst = signs.pole_instances(rows, np.zeros(4), us)
    assert inst.shape == (3, 6) and np.all(inst[:, 5] > 2.0) and np.all(inst[:, 2] < 0)
    assert signs.pole_mesh().triangle_count == 8
    tile = np.asarray(signs.draw_tile("one_way_mutcd", "right"))
    assert tile[64, 5, :3].tolist() == [20, 20, 20] or tile[64, 5, :3].max() < 40  # fondo negro
    assert np.asarray(signs.draw_tile("bus_stop_vienna"))[3, 64, 2] > 150  # borde azul
