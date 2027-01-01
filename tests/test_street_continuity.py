import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point, box

from examples.street_review import sample
from mapgen import street_curves, streets
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def triangles(st, key):
    p, _, _, _, idx = st.meshes[key].arrays()
    return p[idx.reshape(-1, 3)]


def footprint(st, key):
    return shapely.union_all(
        shapely.polygons(triangles(st, key)[:, :, :2]), grid_size=1e-5
    )


def test_split_bend_and_lane_have_no_gap():
    st, _ = sample(0)
    assert len(shapely.get_parts(st.sidewalks)) == 2
    assert len(shapely.get_parts(footprint(st, "ColouredLanes"))) == 1
    for a, b in zip(st.ways, st.ways[1:]):
        assert a.line.coords[-1] == b.line.coords[0]
        u = np.subtract(a.line.coords[-1], a.line.coords[-2])
        v = np.subtract(b.line.coords[1], b.line.coords[0])
        np.testing.assert_allclose(u, v)
        assert a.line.hausdorff_distance(a.feature.geom) <= 0.81


def test_hillside_neither_exposes_soil_nor_paints_twice():
    st, hf = sample(1)
    for key, z0 in [("Roads", 0.05), ("ColouredLanes", 0.05), ("Markings", 0.07)]:
        x, y, z = triangles(st, key).mean(axis=1).T
        assert np.max(np.abs(z - hf.sample(x, y) - z0)) < 0.026
    asphalt = footprint(st, "Roads")
    bus = footprint(st, "ColouredLanes")
    assert (asphalt & bus).area < 0.001
    assert (st.carriage ^ (asphalt | bus)).area < 0.001


def test_separate_and_crossing():
    st, _ = sample(2)
    assert len(shapely.get_parts(st.sidewalks)) == 2
    assert st.sidewalks.covers(Point(-28, 1))
    assert (st.sidewalks & st.carriage).area < 1e-6
    st, _ = sample(3)
    assert footprint(st, "ColouredLanes").covers(Point(0, -3))
    assert streets.junction_points(st.ways).keys() == {(0.0, 0.0)}


@pytest.mark.parametrize(
    "tags", [{"bridge": "yes"}, {"layer": "1"}, {"junction": "roundabout"}]
)
def test_anchors_stay_fixed(tags):
    line = LineString([(-20, 0), (0, 0), (13, 14)])
    f = Feature("road", line, {"highway": "primary", **tags})
    way = streets.classify_way(f, load_rules())
    street_curves.smooth([way], [])
    assert way.line == line
    f.tags = {"highway": "primary"}
    street_curves.smooth([way], [Feature("crossing", Point(0, 0))])
    assert way.line == line


def test_water_and_reserved_land_remain_clear():
    hf = HeightField(-30, -30, 2, 2, np.zeros((31, 31)))
    walk = Feature(
        "road",
        LineString([(-25, 10), (25, 10)]),
        {"highway": "footway", "footway": "sidewalk"},
    )
    lane = Feature("road", LineString([(-25, 0), (25, 0)]), {"highway": "busway"})
    water = box(-20, 8, -15, 12)
    reserve = box(10, 8, 12, 12)
    rules = load_rules(overrides={"bus_lanes": {"colour": "red"}})
    st = streets.build_streets(
        [lane, walk], hf, box(-30, -30, 30, 30), rules, [], water, 8, reserved=reserve
    )
    assert (st.sidewalks & (water | reserve)).area == pytest.approx(0)
    assert footprint(st, "ColouredLanes").covers(Point(0, 0))
