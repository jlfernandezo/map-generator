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
