import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import streets
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def way(points, highway="primary", **tags):
    return Feature("road", LineString(points), {"highway": highway, **tags})


def build(*features, **kwargs):
    hf = HeightField(-40, -40, 2, 2, np.zeros((41, 41)))
    rules = load_rules(overrides={"cycleways": {"colour": "green"}, "bus_lanes": {"colour": "red"}})
    return streets.build_streets(features, hf, box(-40, -40, 40, 40), rules, [], Polygon(), 8, **kwargs)


def triangles(st, key):
    p, _, _, _, idx = st.meshes[key].arrays()
    return shapely.polygons(p[idx.reshape(-1, 3), :2])


@pytest.mark.parametrize("reverse", [True, False])
def test_taper_pavement_and_walk_follow_width_without_moving_nodes(reverse):
    a = way([(-35, 0), (0, 0)], width="6", sidewalk="left")
    b = way([(35, 0), (0, 0)] if reverse else [(0, 0), (35, 0)], width="10",
            sidewalk="right" if reverse else "left")
    st = build(a, b)
    assert st.carriage.covers(Point(-6, 3.85))
    assert not st.carriage.covers(Point(-6, 4.15))
    assert st.sidewalks.covers(Point(-6, 5.3))
    assert not st.sidewalks.covers(Point(-6, -5.3))
    assert [w.line for w in st.ways] == [a.geom, b.geom]
    assert (st.sidewalks & st.carriage).area < 1e-6
    assert (shapely.union_all(triangles(st, "Roads"), grid_size=1e-5) ^ st.carriage).area < .002
    for lock in [way([(0, 0), (0, -32)]), Feature("crossing", Point(0, 0))]:
        assert not build(a, b, lock).carriage.covers(Point(-6, 3.85))


def test_complete_roundabout_keeps_access_and_island():
    ring = way([(16, 0), (11, 11), (0, 16), (-11, 11), (-16, 0), (-11, -11),
                (0, -16), (11, -11), (16, 0)], junction="roundabout", width="6")
    st = build(ring, way([(16, 0), (38, 0)]))
    line = st.ways[0].line
    assert line.is_ring and line.coords[0] == (16, 0)
    assert 0 < line.hausdorff_distance(ring.geom) <= .181
    assert not st.carriage.covers(Point(0, 0))
    assert streets.junction_points(st.ways).keys() == {(16., 0.)}


def test_designated_neighbours_and_crossing_do_not_stack_paint():
    road = way([(-60, 0), (60, 0)], lanes="5", oneway="yes",
               **{"psv:lanes": "yes|yes|designated|designated|designated"})
    cut = box(20, -10, 25, 10)
    st = build(road, Feature("crossing", Point(-12, 0)), holes=cut)
    paint = triangles(st, "Markings")
    union = shapely.union_all(paint, grid_size=1e-5)
    assert shapely.area(paint).sum() - union.area < .002
    assert (union & cut).area < 1e-5
    assert union.bounds[0] == pytest.approx(-40)
    assert union.area > 40


def test_cycle_surface_is_reserved_against_trail_and_paint_stays_on_it():
    st = build(way([(-32, 0), (32, 0)], "cycleway", width="3"),
               way([(0, -30), (0, 30)], "path", surface="dirt"))
    cycle = shapely.union_all(triangles(st, "ColouredLanes"), grid_size=1e-5)
    paint = shapely.union_all(triangles(st, "Markings"), grid_size=1e-5)
    assert (cycle - st.paths).area < .001
    assert (cycle & st.trails).area < .001
    assert (paint - cycle).area < .001
