import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import streets, tiles
from mapgen.gltf import Node
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def road(xy, highway="residential", **tags):
    return Feature("road", LineString(xy), {"highway": highway, **tags})


def build(*features, urban=True, **kwargs):
    x, y = np.meshgrid(np.arange(-40, 41, 2), np.arange(-40, 41, 2))
    hf = HeightField(-40, -40, 2, 2, .05 * x + .04 * y)
    return streets.build_streets(features, hf, box(-40, -40, 40, 40), load_rules(), [],
                                 Polygon(), 8, urban=urban, **kwargs)


def area(st, name):
    xyz, _, _, _, idx = st.meshes[name].arrays()
    return shapely.union_all(shapely.polygons(xyz[idx.reshape(-1, 3), :2]), grid_size=1e-5)


def test_mapped_surfaces_disjoint_and_retained_by_far_lod():
    st = build(road([(-38, 0), (0, 0)], surface="sett"),
               road([(0, 0), (38, 0)], surface="concrete"),
               road([(0, -30), (0, 30)]))
    names = ["Roads", "RoadsSetts", "RoadsSlabs"]
    regions = [area(st, name) for name in names]
    assert abs(sum(p.area for p in regions) - st.carriage.area) < .001
    assert (shapely.union_all(regions) ^ st.carriage).area < .001
    nodes = [Node(name + "-col", [(st.meshes[name], 0)]) for name in names]
    assert [n.name for n in tiles.far_version(nodes)] == names


@pytest.mark.parametrize("urban,connected,expected", [(True, True, True), (False, True, False), (True, False, False)])
def test_apron_needs_real_driveway_and_urban_walk(urban, connected, expected):
    main = road([(-33, 0), (0, 0), (33, 0)], width="6")
    driveway = road([(0, 0 if connected else .3), (0, 24)], "service", service="driveway")
    st = build(main, driveway, urban=urban)
    assert ("RoadsSlabs" in st.meshes) == expected
    if expected:
        slabs = area(st, "RoadsSlabs")
        assert slabs.contains(Point(0, 3.5))
        assert not slabs.contains(Point(0, 0)) and not slabs.contains(Point(0, 8))
        assert (slabs & st.sidewalks).area < .001
    assert [w.line for w in st.ways] == [main.geom, driveway.geom]


def test_drop_matches_height_queries_without_overlapping_road_or_hole():
    host = road([(-35, 0), (35, 0)], width="6", sidewalk="both")
    crossing = Feature("crossing", Point(0, 0), {"crossing": "marked"})
    cut = box(-1, 3, -.5, 5)
    st = build(host, crossing, crossing, holes=cut)
    geom = [r[0] for r in st._drops]
    all_drops = shapely.union_all(geom)
    assert sum(p.area for p in geom) == pytest.approx(all_drops.area)
    assert (all_drops & (cut | st.carriage | st.sidewalks)).area < 1e-6
    assert st.ground_offset([0, 0, 0], [3, 3.6, 4.2]) == pytest.approx([.05, .125, .2])
    crossing.tags["kerb"] = "raised"
    assert not build(host, crossing)._drops


def test_independent_path_requires_walk_evidence_for_refuge():
    main = road([(-35, 0), (35, 0)], width="6", sidewalk="separate", **{"cycleway:left": "separate"})
    walk = road([(-35, 5), (35, 5)], "footway", footway="sidewalk", width="1.6")
    cycle = road([(-35, 8), (35, 8)], "cycleway", surface="asphalt", width="2")
    assert build(main, cycle).sidewalks.is_empty
    st = build(main, cycle, walk)
    assert st.sidewalks.contains(Point(0, 3.6))
    assert not st.sidewalks.contains(Point(0, 7.2))
    assert not build(main, cycle, walk, urban=False).sidewalks.contains(Point(0, 3.6))
