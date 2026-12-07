"""Autos estacionados junto a la solera (mapgen.curbside)."""

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import curbside, streets
from mapgen.osm import Feature, _classify
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def _flat(size=200.0):
    return HeightField(-size, -size, 4.0, 4.0, np.zeros((int(size / 2) + 1, int(size / 2) + 1)))


def _build(feats, rules=None):
    return streets.build_streets(feats, _flat(), box(-150, -150, 150, 150), load_rules(overrides=rules), [], Polygon(), 8.0)


def _cross(main_tags, side_tags=None, extra=()):
    """Una calle este-oeste que cruza en x=0 a otra norte-sur."""
    side = {"highway": "residential", **(side_tags or {})}
    return [
        Feature("road", LineString([(-140, 0), (0, 0)]), dict(main_tags), 1),
        Feature("road", LineString([(0, 0), (140, 0)]), dict(main_tags), 2),
        Feature("road", LineString([(0, -140), (0, 0)]), side, 3),
        Feature("road", LineString([(0, 0), (0, 140)]), side, 4),
        *extra,
    ]


def _on_main(spots):
    return [s for s in spots if abs(s[1]) < 6.0 and abs(s[0]) > 6.0]


def test_tags_say_where_and_how():
    assert curbside.tagged_side({}, "left") is None
    assert curbside.tagged_side({"parking:both": "no"}, "right") == ""
    assert curbside.tagged_side({"parking:right": "separate"}, "right") == ""
    assert curbside.tagged_side({"parking:lane:left": "no_stopping"}, "left") == ""
    assert curbside.tagged_side({"parking:right": "half_on_kerb"}, "right") == "half_on_kerb"
    assert curbside.tagged_side({"parking:lane:both": "parallel", "parking:lane:both:parallel": "on_kerb"}, "left") == "on_kerb"
    assert curbside.tagged_side({"parking:left": "lane", "parking:left:orientation": "diagonal"}, "left") == "diagonal"
    assert curbside.tagged_side({"parking:condition:right": "no_parking"}, "right") == ""
    assert _classify({"amenity": "parking_entrance", "name": "Acceso"}, True) == "parking_entrance"


def test_residential_streets_get_cars_at_the_kerb_but_not_fast_roads():
    res = _build(_cross({"highway": "residential", "width": "9"}))
    cars = _on_main(res.parking_spots)
    assert len(cars) > 20
    # En el borde de la calzada, dentro de ella, en paralelo a la calle.
    for x, y, yaw in cars:
        assert 2.5 < abs(y) < 4.5 and res.carriage.contains(Point(x, y))
        assert abs(math.sin(yaw)) < 0.05
    # Nunca a menos de 5 m de la esquina (el parachoques).
    assert min(abs(x) for x, _, _ in cars) - curbside.CAR_HALF >= 6.5 / 2 + 5.0 - 0.01
    # Doble sentido: cada lado mira como su tránsito (derecha en Chile: y<0 va hacia +x).
    assert all(math.cos(yaw) > 0 for _, y, yaw in cars if y < 0) and all(math.cos(yaw) < 0 for _, y, yaw in cars if y > 0)
    for tags in ({"highway": "primary"}, {"highway": "secondary"}, {"highway": "residential", "maxspeed": "80"}):
        assert not _on_main(_build(_cross(tags)).parking_spots)


def test_narrow_street_parks_one_side_and_too_narrow_none():
    one = _on_main(_build(_cross({"highway": "residential"})).parking_spots)  # 6,5 m: una sola fila
    assert one and len({y > 0 for _, y, _ in one}) == 1 and all(y < 0 for _, y, _ in one)  # al lado por el que se conduce
    assert not _on_main(_build(_cross({"highway": "residential", "width": "5"})).parking_spots)
    left = _on_main(_build(_cross({"highway": "residential"}), {"driving_side": "left"}).parking_spots)
    assert left and all(y > 0 for _, y, _ in left)


def test_tags_ban_and_cycle_lanes_clear_the_kerb():
    assert not _on_main(_build(_cross({"highway": "residential", "width": "9", "parking:both": "no"})).parking_spots)
    only_left = _on_main(_build(_cross({"highway": "residential", "width": "9", "parking:right": "no_stopping"})).parking_spots)
    assert only_left and all(y > 0 for _, y, _ in only_left)
    bike = _on_main(_build(_cross({"highway": "residential", "width": "9", "cycleway:right": "lane"})).parking_spots)
    assert bike and all(y > 0 for _, y, _ in bike)
    # Etiqueta que permite en una vía que la regla no toca: sí hay autos.
    assert _on_main(_build(_cross({"highway": "secondary", "parking:right": "half_on_kerb"})).parking_spots)


def test_crossings_driveways_stops_and_entrances_leave_gaps():
    main = {"highway": "residential", "width": "9"}
    base = _on_main(_build(_cross(main)).parking_spots)
    near = lambda spots, x, y, r: [s for s in spots if math.hypot(s[0] - x, s[1] - y) < r]
    assert near(base, 60, -3.4, 7) and near(base, -60, 3.4, 7) and near(base, 100, -3.4, 7)
    extra = [
        Feature("crossing", Point(60, 0), {"highway": "crossing"}, 10),
        Feature("road", LineString([(-60, 4.5), (-60, 30)]), {"highway": "service", "service": "driveway"}, 11),
        Feature("bus_stop", Point(100, -6), {"highway": "bus_stop"}, 12),
        Feature("parking_entrance", Point(-100, -5), {"amenity": "parking_entrance"}, 13),
    ]
    out = _on_main(_build(_cross(main, extra=extra)).parking_spots)
    assert not near(out, 60, 0, 5.0 + curbside.CAR_HALF)
    assert not near(out, -60, 3.4, 2.4 + curbside.CAR_HALF)
    assert not [s for s in near(out, 100, -3.4, 12) if s[1] < 0] and near(out, 100, 3.4, 12)  # el paradero solo despeja su lado
    assert not near(out, -100, -3.4, 3.0 + curbside.CAR_HALF)
    assert len(curbside.away_from(out, [(20.0, -3.4)], 3.0)) < len(out)


def test_density_changes_from_block_to_block_and_is_deterministic():
    feats = [Feature("road", LineString([(-140, y), (140, y)]), {"highway": "residential", "width": "9"}, k + 1) for k, y in enumerate(range(-120, 121, 30))]
    a, b = _build(feats).parking_spots, _build(feats).parking_spots
    assert a == b
    per = [sum(1 for _, y, _ in a if abs(y - row) < 6) for row in range(-120, 121, 30)]
    assert max(per) - min(per) >= 8  # cuadras más llenas que otras (y alguna vacía de un lado)
    off = _build(feats, {"parked_cars": {"curbside": {"enabled": False}}}).parking_spots
    assert off == []
