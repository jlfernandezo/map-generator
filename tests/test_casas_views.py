import numpy as np
import shapely

from mapgen.casas_barrio import Front
from mapgen.casas_views import consensus, rectify
from mapgen.photos import Photo


def sample(x=0, y=-10, rgb=(170, 154, 137), obstacles=(), heading=180):
    front = Front(np.zeros(2), np.array([1., 0]), np.array([0., -1]), 8, 10)
    cam = Photo("test", str(x), x, y, heading, 360, "")
    image = np.full((512, 1024, 3), rgb, dtype='uint8')
    return rectify(front, 5, cam, image, shapely.STRtree(list(obstacles)))


def test_occlusion_side_and_vegetation():
    assert sample(obstacles=[shapely.box(-4, -5, 4, -3)]) is None
    assert sample(y=10) is None
    assert sample(x=22) is None
    assert sample(rgb=(80, 145, 70)) is None


def test_insufficient_parallax_and_disagreement():
    assert consensus([sample()], 8)["status"] == "estimated_fallback"
    assert not consensus([sample(), sample(1)], 8)["support"]
    assert not consensus([sample(), sample(4, rgb=(77, 72, 74))], 8)["support"]


def test_wrap_consensus_and_dark_span():
    views = [sample(), sample(4, heading=0), sample(-3, rgb=(60, 64, 67))]
    for view in views[:2]:
        view["dark"][:, 13:18] = True
    match = consensus(views, 8)
    assert match["support"] == ["0", "4"]
    assert match["srgb"] == [170, 154, 137]
    assert match["dark_spans_m"] == [[0, 1.09]]
    assert 0 < match["score"] <= 1


def test_exclude_shadow_over_door():
    from mapgen.casas_barrio import Elevation, StreetMesh
    front = Front(np.zeros(2), np.array([1., 0]), np.array([0., -1]), 8, 10)
    face = Elevation(StreetMesh(), front, 0)
    applied = face.facade(5.6, 2, 0., 3, np.ones(3), False, None, [[0., 1.2], [2., 1.]])
    assert applied == [(2., 1.)]


def test_normalization_without_thumbnail_or_clipped_reflections():
    from mapgen.casas_views import exposure
    assert sample(rgb=(253, 253, 251)) is None
    assert sample(x=11) is None
    assert 1 < exposure(np.full((100, 200, 3), 65)) <= 2**(1/2.2)
    assert exposure(np.full((100, 200, 3), 185)) < 1
    assert exposure(np.full((100, 200, 3), (115, 163, 94))) == 1
    views = [sample(), sample(4), sample(-3, rgb=(60, 64, 67))]
    assert consensus(views, 8)["srgb"] == [170, 154, 137]
    views += [sample(7), sample(-7, rgb=(84, 70, 64))]
    assert consensus(views, 8)["status"] == "inconsistent_fallback"


def test_bearing_and_elevation_hit_expected_patch():
    front = Front(np.array([10., 0]), np.array([0., -1]), np.array([-1., 0]), 6, 10)
    cam = Photo("test", "east", 0, 0, 0, 360, "")
    image = np.zeros((512, 1024, 3), dtype="uint8")
    image[205:277, 721:815] = (161, 143, 102)
    assert rectify(front, 5, cam, image, shapely.STRtree([]))["rgb"].tolist() == [161, 143, 102]
    cam.heading = 90
    assert rectify(front, 5, cam, image, shapely.STRtree([])) is None


def test_residential_update_requires_independent_support_and_retains_layout():
    from mapgen.casas_views import choose
    prior = consensus([sample(), sample(3)], 8, prior=True)
    prior["dark_spans_m"] = [[1., 1.2]]
    views = [dict(sample(x, rgb=(102, 96, 90)), sequence="run") for x in (-4, 0, 4)]
    for candidate in ([], views, [views[0], dict(views[1], sequence="other")]):
        kept = choose(prior, consensus(candidate, 8))
        assert kept["decision"] == "prior_retained"
        assert kept["srgb"] == prior["srgb"]
        assert kept["layout_spans_m"] == prior["dark_spans_m"]
    views[0]["sequence"] = "other"
    updated = choose(prior, consensus(views, 8))
    assert updated["decision"] == "updated"
    assert updated["srgb"] == [102, 96, 90]
    assert updated["layout_spans_m"] == prior["dark_spans_m"]
    assert choose(consensus([], 8), consensus([], 8))["decision"] == "fallback"


def test_reprocessing_same_or_fewer_frames_does_not_replace_prior():
    from mapgen.casas_views import choose
    views = [dict(sample(x), sequence=str(x)) for x in (-6, -2, 2, 6)]
    previous = consensus(views, 8, prior=True)
    for subset in (views, views[:-1]):
        candidate = dict(consensus(subset, 8), srgb=[80, 80, 80])
        kept = choose(previous, candidate)
        assert kept["reason"] == "no_additional_view"
        assert kept["srgb"] == previous["srgb"]
        assert "decision" not in previous
