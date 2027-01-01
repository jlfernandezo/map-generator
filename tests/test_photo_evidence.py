import numpy as np
import pytest

from mapgen.photo_evidence import Photo, select_views


def test_model_and_limits():
    p = Photo("panoramax", "id", 0, 0, 0, 360, "", asset="sd")
    assert p.reject(2048, 1024) is None
    assert p.reject(500, 300) == "panorama_aspect"
    assert p.project(180, 0, 360, 180) == (0, 90)
    assert p.record()["height_source"] == "assumed"
    p.measured_height_m = 1.8
    assert p.height == 1.8 and p.record()["height_source"] == "measured"
    p.asset = "thumb"
    assert p.reject(500, 250) == "unverified_crop"
    p.fov = 180
    assert p.reject(500, 250)
    p.fov = 90
    assert p.project(45, np.array([45]), 100, 100)[1][0] == pytest.approx(50 - 50 * np.sqrt(2))


def test_sequence_and_parallax():
    views = [dict(id=str(i), quality=10-i, sequence=s, bearing=b)
             for i, (s, b) in enumerate([("a", 359), ("a", 70), ("b", 1), ("c", 7), ("", 85)])]
    assert select_views(views[::-1]) == [views[0], views[3]]
    assert views[2]["rejection"] == "low_parallax"
    assert views[4]["rejection"] == "sequence_not_independent"


def test_conflicting_projection_and_sensor_aspect():
    p = Photo("panoramax", "id", 0, 0, 0, 360, "", projection="perspective")
    assert p.reject(2048, 1024) == "projection_conflict"
    p.fov = 80
    p.sensor_aspect = 4 / 3
    assert p.reject(800, 600) is None
    assert p.reject(800, 400) == "asset_aspect_conflict"
    p.measured_height_m = float("nan")
    assert p.reject(800, 600) == "invalid_pose"
