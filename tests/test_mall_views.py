import numpy as np
import pytest
from shapely import box, STRtree

from mapgen import mall_views, photos
from mapgen.osm import Feature


def test_closest_wall_wins_and_crop_is_rejected():
    polys = [box(-15, 12, 15, 17), box(-15, 18, 15, 22)]
    bus = mall_views.Views({1: Feature("building", polys[1])})
    camera = photos.Photo("test", "near", 0, 0, 0, 360, "")
    for w in (500, 600):
        hits = photos.sample_photo(camera, np.full((300, w, 3), 160), polys, [14, 14],
                                   STRtree(polys), {}, bus.observe)
        assert set(hits) == ({0} if w == 600 else set())
        assert not bus.hits


@pytest.mark.parametrize("x,tone,hit,accepted", [
    (6, [159, 100, 80], [1, 0], True),
    (1, [159, 100, 80], [1, 0], False),
    (6, [70, 70, 60], [1, 0], False),
    (6, [160, 100, 80], [1, .4], False),
    (6, [50, 180, 60], [1, 0], False),
    (6, [125, 155, 200], [1, 0], False),
])
def test_require_agreement_baseline_and_same_face(x, tone, hit, accepted):
    bus = mall_views.Views({0: Feature("building", box(-20, 0, 20, 10), osm_id=41)})
    z = np.arange(1, 8, .1)
    for key, pos, target, colour in [('a', 0, [0, 0], [160, 100, 80]), ('b', x, hit, tone)]:
        camera = photos.Photo("test", key, pos, -16, 0, 70, "")
        for _ in range(3):
            bus.observe(0, camera, target, z, np.tile(colour, (len(z), 1)))
    result = bus.span(0, np.zeros(2), np.array([1, 0]), np.array([0, -1]), 6, 9)
    assert bool(result) == accepted
    if accepted:
        assert bus.report[0]["confidence"] == .67
        assert bus.report[0]["osm_id"] == 41
        assert bus.report[0]["sources"] == [["test", "a"], ["test", "b"]]


def test_vertical_pitch_and_onset_from_independent_profiles():
    bus = mall_views.Views({0: Feature("building", box(-20, 0, 20, 10), osm_id=41)})
    z = np.arange(.8, 24, .1)
    tone = np.where((z >= 9) & (z % 3 < 1.2), 60, 160)
    for x in (-9, -3, 3, 9):
        camera = photos.Photo("test", str(x), x, -32, 0, 70, "")
        bus.observe(0, camera, [x, 0], z, np.tile(tone[:, None], (1, 3)))
    pitch, fraction, wall, start = bus.rhythm(0, np.zeros(2), np.array([1, 0]), np.array([0, -1]), 30)
    assert pitch == pytest.approx(3, abs=.1)
    assert .2 < fraction < .5
    assert 7 <= start <= 10
    assert len(bus.rhythms[0]["sources"]) == 4
    assert mall_views.rhythm_start({0: [(z, np.tile(tone[:, None], (1, 3)))]}, 3) is None


def test_panoramax_prefers_sd_for_both_projections():
    from mapgen.geo import Projection
    import json

    class Catalog:
        def get(self, url):
            return json.dumps({"features": [
                {"id": fov, "geometry": {"coordinates": [0, 0]},
                 "properties": {"license": "CC-BY-4.0", "view:azimuth": 23, "pers:interior_orientation": {"field_of_view": fov}},
                 "assets": {"thumb": {"href": "preview"}, "sd": {"href": "sphere"}}}
                for fov in (360, 70)]})

    result = photos.search_panoramax(Catalog(), Projection(0, 0), -1, -1, 1, 1)
    assert [p.image_url for p in result] == ["sphere", "sphere"]


def test_sustained_shadow_break_needs_three_cameras_and_clear_wall():
    bus = mall_views.Views({0: Feature("building", box(-20, 0, 20, 10), osm_id=41)})
    z = np.arange(.8, 12, .1)
    rgb = np.tile(np.where(z < 4.5, 32, 125)[:, None], (1, 3))
    args = (0, np.zeros(2), np.array([1, 0]), np.array([0, -1]), 20)
    for x in (-6, 0, 6):
        assert bus.setback(*args) is None
        bus.observe(0, photos.Photo("test", str(x), x, -20, 0, 70, ""), [x, 0], z, rgb)
    vote = bus.setback(*args)
    assert vote["edge_m"] == pytest.approx(4.5, abs=.4)
    assert vote["estimated"]
    from mapgen.mall_district import continuous_edge
    assert not continuous_edge({0: vote}, 0)
    assert not continuous_edge({0: vote, 1: {"edge_m": 7}}, 0)
    assert continuous_edge({0: vote, 1: {"edge_m": 4.25}}, 0)
    rgb[:] = 110
    assert bus.setback(*args) is None
