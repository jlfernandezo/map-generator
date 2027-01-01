"""Geometrías sintéticas para aislar las decisiones del estimador de casas."""
from shapely.geometry import LineString, Polygon, box

from mapgen import casas
from mapgen.osm import Feature


def home(number, **tags):
    return Feature("building", box(number * 5, 0, number * 5 + 5, 10), {"building": "house", **tags}, number)


def road(points, kind="residential"):
    return Feature("road", LineString(points), {"highway": kind}, 500)


def test_row_and_end_units_keep_osm():
    homes = [home(i) for i in range(1, 6)]
    homes[2].tags.update({"building:levels": "1", "roof:orientation": "along", "roof:shape": "hipped"})
    homes[4].tags["height"] = "8.7"
    estimates = casas.estimate(homes[::-1], [road([(0, -5), (35, -5)])])
    assert {e.row for e in estimates.values()} == {1}
    assert [estimates[id(h)].levels for h in homes] == [2, 2, None, 2, None]
    assert estimates[id(homes[0])].roof(homes[0].tags, "hipped", None)["roof:orientation"] == "across"
    assert estimates[id(homes[2])].roof(homes[2].tags, "hipped", None) == homes[2].tags
    assert homes[0].tags == {"building": "house"}


def test_no_back_to_back_pair_or_detached_or_retail():
    a, b = home(1), home(2)
    assert casas.estimate([a, b], [road([(0, 0), (0, 15)])])[id(a)].row is None
    b.tags["building"] = "detached"
    assert casas.estimate([a, b], [])[id(a)].row is None
    assert not casas.estimate([home(3, shop="yes"), home(4, building="hospital")], [])


def test_local_majority_without_feedback_or_image_override():
    homes = [home(i * 2, **{"roof:shape": "flat", "roof:material": "metal", "building:levels": "1"}) for i in range(3)]
    target = home(6)
    assert casas.estimate(homes[:2] + [target], [])[id(target)].shape is None
    result = casas.estimate(homes + [target], [])[id(target)]
    assert result.levels == 1
    assert result.roof({}, "hipped", None) == {"roof:material": "metal", "roof:shape": "flat"}
    assert "roof:material" not in result.roof({}, "hipped", [220, 90, 70])
    assert result.roof({"roof:material": "slate"}, "hipped", None)["roof:material"] == "slate"


def test_preserve_courtyard_and_zero_uninhabited_roof_levels():
    a, b = home(1), home(2)
    a.geom = Polygon(a.geom.exterior, [box(6, 3, 9, 7).exterior])
    a.tags.update({"roof:levels": "0", "roof:shape": "gabled", "roof:angle": "25"})
    result = casas.estimate([a, b], [])[id(a)]
    assert result.row is None and len(a.geom.interiors) == 1
    assert "roof:levels" not in result.roof(a.tags, "hipped", None)
    assert a.tags["roof:levels"] == "0"


def test_gate_uses_footway_to_house():
    front = [LineString([(0, -5), (10, -5)])]
    house = box(0, 0, 10, 10)
    path = road([(2, -7), (2, 0)], "footway")
    assert casas.gate_target([path])(house, front).x == 2
    path.tags["footway"] = "sidewalk"
    assert casas.gate_target([path])(house, front).x == 5


def test_pitch_preserves_floor_space_and_respects_dimensions():
    a, b = home(1), home(2)
    result = casas.estimate([a, b], [])[id(a)]
    tags = result.roof(a.tags, "hipped", None)
    assert 15 < result.pitch(a.geom, tags, 7, 35) < 19
    for key in ("height", "building:height", "roof:angle", "roof:levels", "roof:height"):
        assert result.pitch(a.geom, {**tags, key: "2"}, 7, 35) == 35
