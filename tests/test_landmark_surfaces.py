"""Surface ownership, road profile and supported shallow relief, using anonymous geometry."""

import base64

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Polygon, box

from mapgen import bridges, landmark_views as views, landmark_forms as forms, streets
from mapgen.gltf import MeshBuilder
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


@pytest.mark.parametrize(
    "rail_tags,expected",
    [
        ({"tunnel": "yes", "layer": "-1"}, 0),
        ({"location": "underground"}, 0),
        ({"tunnel": "no"}, bridges.CLEARANCE),
        ({}, bridges.CLEARANCE),
    ],
)
def test_bridge_near_gate_separates_surface_rail_from_tunnel(rail_tags, expected):
    crossing = Feature("rail", LineString([(0, -18), (0, 18)]), rail_tags)
    road = Feature("road", LineString([(-9, 0), (9, 0)]), {"highway": "living_street", "bridge": "yes", "layer": "1"})
    field = HeightField(-40, -40, 2.0, 2.0, np.zeros((41, 41)))
    out = streets.build_streets([crossing, road], field, box(-30, -30, 30, 30), load_rules(), [], Polygon(), 4.0)
    span = out.spans[0]
    assert span.rise == expected
    assert span.z[0] == pytest.approx(span.z[-1])
    if not expected:
        assert np.ptp(span.z) < 0.001


def test_owner_union_omits_double_roof_triangles_without_filling_courtyard():
    owner = Feature("building", box(-8, -4, 8, 4), {"historic": "city_gate"})
    aperture = box(-2, -1, 2, 1)
    features = [
        Feature("building_part", p.difference(aperture))
        for p in [box(-8, -3, 8, 3), box(-7, -4, 7, 4), box(-6, -3, 6, 3)]
    ]
    parts = {id(f): (owner, i, 18.0) for i, f in enumerate(features)}
    caps = forms.exposed_caps(features, parts)
    built = []
    for f in features:
        p = forms.monument(f.geom, {}, owner, 0, parts[id(f)][1], 18.0, [0.6] * 3, cap=caps.get(id(f)))
        pos, n, _, _, idx = p.solid.arrays()
        tris = idx.reshape(-1, 3)
        for face in tris[n[tris[:, 0], 2] > 0.999]:
            a, b, c = pos[face]
            assert np.cross(b - a, c - a)[2] > 0 and a[2] == 18
            built.append(Polygon(pos[face, :2]))
    union = shapely.union_all([f.geom for f in features])
    assert sum(p.area for p in built) == pytest.approx(union.area)
    assert shapely.union_all(built).symmetric_difference(union).area < 1e-6
    parts[id(features[-1])] = (owner, 10, 19.0)
    assert id(features[-1]) not in forms.exposed_caps(features, parts)


def test_relief_supported_only_when_both_views_see_detail_and_not_masked():
    pytest.importorskip("cv2")
    a = np.full((320, 320, 3), 130, dtype=np.uint8)
    b = a.copy()
    a[:, ::3] = 240
    valid = np.ones((320, 320), bool)
    assert views.relief_support(a, b, valid) is None
    valid[:160] = False
    data = views.relief_support(a, a, valid)
    density = np.frombuffer(base64.b64decode(data), dtype=np.uint8).reshape(64, 64)
    assert not density[:32].any() and density[32:].max() > 0


def test_estimated_relief_has_finite_normals_fixed_seams_and_shared_budget():
    data = dict(mesh=MeshBuilder(), agreement=0.9, relief=base64.b64encode(bytes([255]) * 4096).decode())
    tri = np.array([[0.0, 0.0, 0.0], [18.0, 0.0, 0.0], [0.0, 0.0, 18.0]])
    uv = np.array([[0.0, 1.0], [1.0, 1.0], [0.0, 0.0]])
    normal = np.array([0.0, -1.0, 0.0])
    for _ in range(9):
        views.relief_mesh(data, tri, uv, normal)
    p, n, t, _, idx = data["mesh"].arrays()
    assert 0 < data["estimated_relief_triangles"] <= 4608
    assert np.all(np.isfinite(n)) and np.all(n @ normal > 0)
    assert np.min(p[:, 1]) == pytest.approx(-0.115)
    assert np.allclose(p[(t[:, 0] == 0) | (t[:, 1] == 1) | np.isclose(t[:, 0], t[:, 1]), 1], 0)
    assert len(idx) // 3 == 9 + data["estimated_relief_triangles"]
