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


def test_exposure_changes_preserve_chromaticity():
    views = [sample(), sample(4), sample(-3, rgb=(60, 64, 67))]
    match = consensus(views, 8, prior_luma=.42)
    assert match["luma_source"] == "building_samples_fallback"
    assert match["raw_srgb"] == [170, 154, 137]
    assert abs(np.array(match["srgb"]) @ [.30, .59, .11] / 255 - .42) < .003
    assert consensus(views[:2], 8, prior_luma=.42)["srgb"] == [170, 154, 137]
