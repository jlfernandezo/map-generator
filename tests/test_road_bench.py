from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import LineString, box

from mapgen import earthworks, frontages, layers, traffic
from mapgen.osm import Feature
from mapgen.rules import DEFAULT_RULES
from mapgen.terrain import flat_heightfield


def avenue(slope=0.25, track=-24, **tags):
    hf = flat_heightfield(-100, -50, 101, 51, 2, 2)
    row, col = np.indices(hf.heights.shape)
    hf.heights[:] = slope * (row - 25) * 2 + 0.04 * col
    original = hf.heights.copy()
    road = Feature("road", LineString([(-90, 0), (90, 0)]), {"highway": "primary", "lanes": "3", **tags})
    rail = Feature("rail", LineString([(-100, track), (100, track)]), {"railway": "rail"})
    mask = earthworks.road_bench(hf, [road], DEFAULT_RULES, frontages.routes([rail]), [box(48, -8, 60, 8)])
    return hf, original, mask


def test_bench_preserves_track_and_exclusions():
    hf, original, mask = avenue(track=-10)
    assert mask[25, 50]
    assert hf.heights[27, 50] - hf.heights[23, 50] < 1.7
    assert np.array_equal(hf.heights[19:22], original[19:22])
    assert np.array_equal(hf.heights[21:30, 74:81], original[21:30, 74:81])
    assert np.max(hf.heights - original) <= 0.651


@pytest.mark.parametrize("params", [dict(slope=0), dict(track=-400), dict(tunnel="yes"), dict(bridge="yes"),
                                    dict(highway="service"), dict(cutting="yes"), dict(incline="10%")])
def test_bench_leaves_longitudinal_grades_and_special_roads_alone(params):
    hf, original, _ = avenue(**params)
    assert np.array_equal(original, hf.heights)


def test_road_triangles_match_ground_inside_cell():
    hf, _, mask = avenue()
    mesh = layers.MeshBuilder()
    area = box(-8.3, -5.3, 8.2, 5.1)
    layers.drape(mesh, area, hf, area.bounds, 12, 0.05, 4, conform=mask)
    points, _, _, _, indices = mesh.arrays()
    triangles = points[indices.reshape(-1, 3)]
    x, y, z = triangles.mean(axis=1).T
    assert np.max(abs(hf.sample(x, y) + 0.05 - z)) < 0.026
    a, b, c = triangles.transpose(1, 0, 2)
    assert np.sum(abs(np.cross(b - a, c - a)[:, 2])) / 2 == pytest.approx(area.area)


def test_high_road_axis_does_not_imply_a_bridge():
    span = SimpleNamespace(kind="road", footprint=lambda: box(0, 0, 10, 4), height=lambda x, y: 5)
    vehicle = dict(x=5, y=2, z=5)
    assert traffic.on_deck(vehicle, [span])
    assert not traffic.on_deck(dict(vehicle, y=8), [span])
    assert not traffic.on_deck(dict(vehicle, z=2), [span])
    assert traffic.on_deck(dict(vehicle, bridge=True), [])
