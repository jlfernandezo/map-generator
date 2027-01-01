import numpy as np
import pytest
import shapely

from mapgen import photo_multiview as mv

pytest.importorskip("scipy")
from scipy.spatial.transform import Rotation


def test_known_pose_with_occlusion_and_bad_correspondences():
    rng = np.random.default_rng(91)
    xyz = rng.uniform([-24, -24, -1], [24, 24, 12], (300, 3))
    t = np.array([6., 1., .2])
    rot = Rotation.from_euler("xyz", [2, -1, 4], degrees=True)
    a, b = mv._unit(xyz), rot.inv().apply(mv._unit(xyz - t))
    # Withhold an entire wedge and replace one in twelve observations with mismatches.
    keep = (a[:, 0] < .8) & (np.linalg.norm(xyz, axis=1) > 5)
    first, second = a[keep], b[keep]
    second[::12] = np.roll(second[::12], 3, axis=0)
    gps = np.array([np.linalg.norm(t), 0., 0.])
    solution, report = mv.solve_pair(first, second, gps, 2.)
    assert solution is not None, report
    estimate, translation, _ = solution
    assert np.degrees((estimate * rot.inv()).magnitude()) < .5
    assert np.linalg.norm(translation - t) < .2
    reconstructed, valid = mv.triangulate(a[~keep], estimate.apply(b[~keep]), translation)
    assert valid.sum() >= 10
    assert np.median(np.linalg.norm(reconstructed[valid] - xyz[~keep][valid], axis=1)) < .3


def test_degenerate_baseline_and_behind():
    a = mv.bearings(np.array([[1024, 512]] * 40), 2048, 1024, 0)
    assert np.allclose(a[0], [0, 1, 0])
    assert mv.solve_pair(a, a, np.zeros(3), 1.)[0] is None
    assert mv.solve_pair(a, a, np.array([5., 0., 0.]), 1.)[0] is None
    assert not mv.triangulate(a, a, np.array([5., 0., 0.]))[1].any()
    assert not mv.triangulate(a, mv._unit(a + [1, 0, 0]), np.array([5., 0., 0.]))[1].any()


def test_map_requires_multiple_normals_and_rejects_neighbours():
    buildings = [shapely.box(x, 0, x+10, 10) for x in (0, 25, 50)]
    patches = np.array([[x+u, 0, 4] for x in (0, 25, 50) for u in np.linspace(2, 8, 12)])
    assert mv.align_map(patches, buildings)[0] is None
    side = np.array([[0, y, 4] for y in np.linspace(2, 8, 12)])
    offset = np.array([.6, -.4, 0.])
    correction, _ = mv.align_map(np.vstack([patches, side]) + offset, buildings)
    assert correction == pytest.approx(-offset)
    assert not mv.map_matches(patches[:12], buildings + [shapely.box(0, -11, 10, -1)])


def test_laser_requires_valid_source_and_ground():
    from examples.multiview.laser import extract

    attributes = dict(b3_pw_bron="ahn5", b3_kwaliteitsindicator=True, b3_pw_onvoldoende=False,
                      b3_extrusie="standard", b3_val3dity_lod22="[]", b3_h_maaiveld=2., b3_h_dak_50p=14.)
    feature = dict(id="building", CityObjects={"roof": dict(type="Building", attributes=attributes)})
    page = dict(numberMatched=1, features=[feature])
    assert extract(page)[0]["median_roof_above_ground_m"] == 12.
    for key in attributes:
        old, attributes[key] = attributes[key], None
        assert extract(page)[0]["support"] == "no_verified_height"
        attributes[key] = old
    with pytest.raises(ValueError):
        extract(dict(page, numberMatched=3))
