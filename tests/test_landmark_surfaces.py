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


def test_grade_only_extends_load_bearing_footings():
    owner = Feature("building", box(0, 0, 6, 3), {"historic": "city_gate"})
    for low, expected in [(0, -1.12), (4, 6)]:
        piece = forms.monument(owner.geom, {}, owner, 2, low, 12, [0.5] * 3, ground_min=-1)
        pos = piece.solid.arrays()[0]
        assert pos[:, 2].min() == pytest.approx(expected)
        assert pos[:, 2].max() == 14


def test_rake_requires_one_taller_perimeter_part_and_preserves_peak():
    from mapgen import landmark_context as context, iconic

    ring = box(-60, -55, 60, 55).difference(box(-34, -29, 34, 29))
    tags = {"height": "23", "building:levels": "2"}
    tower = Feature("building_part", box(-11, -54, 11, -48), {"building:levels": "4", "building:part": "yes"}, 452)
    other = Feature("building_part", box(-11, 48, 11, 54), tower.tags, 745)
    result = context.bowl_profile(ring, tags, [tower], 23)
    assert result["estimated"] and result["tower"] == "way/452"
    assert (result["rim"] * 23 - 1.2) / 26 <= np.tan(np.radians(34)) + 1e-5
    for invalid, parts in [
        (tags, []),
        (tags, [tower, other]),
        ({"height": "23"}, [tower]),
        ({**tags, "covered": "yes"}, [tower]),
        ({**tags, "height": "21"}, [tower]),
    ]:
        assert context.bowl_profile(ring, invalid, parts, 23) is None
    p = iconic.Pieces()
    context.galleries(p, ring, 0, 23, 23 * result["rim"], tower, result, None, False, -2)
    assert p.solid.arrays()[0][:, 2].max() == 23 and "observed_window_bands" not in p.counts
    assert p.counts["estimated_window_bands"] == 3


def test_access_and_seating_follow_grade_with_lower_lod():
    from mapgen import iconic

    ring = box(-60, -55, 60, 55).difference(box(-34, -29, 34, 29))
    costs = []
    for lod in (True, False):
        seat = iconic.stadium(ring, 1, 20, {}, low_detail=lod, sample=lambda x, y: x / 10)
        pos = seat.solid.arrays()[0]
        assert pos[:, 2].min() == pytest.approx(-3.9)
        costs.append(seat.solid.triangle_count)
    assert costs[0] < costs[1]


def test_hd_cannot_redirect_or_substitute_an_unverified_url():
    pytest.importorskip("cv2")
    row = dict(id="ed05ff91-8db5-4c80-b33d-76276a55f032", assets={"hd": {"href": "https://invalid.example/"}})
    assert views.original(None, row, None, 17, None) is None


def test_ornamental_ring_requires_two_borders_and_shared_stone(monkeypatch):
    cv2 = pytest.importorskip("cv2")
    rgb = np.zeros((320, 320, 3), dtype=np.uint8)
    valid = np.ones((320, 320), dtype=bool)

    def pair(a, b):
        answers = iter([np.array([[a]]), np.array([[b]])])
        monkeypatch.setattr(cv2, "HoughCircles", lambda *args, **kwargs: next(answers))
        return views.rings(rgb, rgb, valid)

    assert pair([50, 80, 22], [52, 82, 20]) == [[51, 81, 21]]
    assert not pair([50, 80, 22], [62, 82, 20])
    valid[:100] = False
    assert not pair([50, 80, 22], [52, 82, 20])


def test_oblique_access_projects_past_all_touching_bays():
    from mapgen import landmark_context as context, iconic, layers
    from shapely.affinity import rotate

    ring = box(-70, -55, 70, 55).difference(box(-38, -25, 38, 25))
    tower = Feature(
        "building_part", rotate(box(-11, -53, 11, -47), 9), {"building:levels": "4", "building:part": "yes"}, 23
    )
    data = context.bowl_profile(ring, {"height": "24", "building:levels": "2"}, [tower], 24)
    p = iconic.Pieces()
    context.galleries(p, ring, 0, 24, data["rim"] * 24, tower, data, None, False, -1)
    walls = p.solid.arrays()[0]
    # Both lower corners of the tower's forward face must be in front of the original ring.
    assert np.count_nonzero(walls[:, 1] < -55.1) >= 2
    center, axis, normal, w, d = layers._rectangle_axes(tower.geom)
    normal *= np.sign(normal @ center)
    pos = p.trim.arrays()[0]
    front = (pos[:, :2] - center) @ normal
    offset = (pos[:, :2] - center) @ axis
    cornice = np.isclose(pos[:, 2], data["rim"] * 24 - 0.44) | np.isclose(pos[:, 2], data["rim"] * 24 + 0.35)
    assert not ((abs(offset) < w) & cornice & (front > 0) & (front < 10)).any()


def test_details_uses_previous_offline_snapshot(tmp_path):
    from mapgen import extras
    from mapgen.geo import Projection
    from mapgen.fetch import Fetcher

    fetcher = Fetcher(tmp_path, offline=True)
    query = extras.DETAILS_QUERY.format(**dict.fromkeys("swne", "0.000000"))
    old = query.replace('  relation["leisure"="track"]["sport"~"athletics|running"]["type"="multipolygon"];\n', "")
    old = old.replace("video_wall|mast", "mast")
    fetcher._write_cache(
        "overpass:" + old, b'{"elements":[{"id":9,"type":"node","lat":0,"lon":0,"tags":{"historic":"monument"}}]}'
    )
    assert extras.fetch_details(fetcher, 0, 0, 0, 0, Projection(0, 0))[0].osm_id == 9
