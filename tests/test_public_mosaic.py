"""Tests sintéticos para máscaras, registro y límites de geometría."""

import numpy as np
import pytest
from mapgen import public_mosaic as mosaic


def pair():
    wall = np.full((128, 384, 3), 170, np.uint8)
    for x in (70, 140, 210, 280):
        wall[30:60, x : x + 30] = [42, 58, 75]
    wall[87:, 180:209] = 35
    return wall, np.roll(wall, 4, axis=1)


def test_translate_and_occlude():
    first, second = pair()
    aligned = mosaic.register(first, second)
    assert np.mean(first != aligned) < np.mean(first != second)
    second[20:88, 104:165] = [20, 210, 50]
    texture, mask, stats = mosaic.combine(first, second, 17, 8)
    assert not mask[50, 130] and mask[50, 230]
    assert not mask[:, 0].any()
    assert 0.52 < stats["coverage"] < 0.8
    assert stats["fill_confidence"] == "low"
    assert texture[50, 130, 1] < 190


def test_unreliable_pair_and_control_independence():
    first, second = pair()
    assert mosaic.combine(first, np.zeros_like(first), 17, 8) is None
    texture, mask, stats = mosaic.combine(first, second, 17, 8)
    a = mosaic.check_extension(texture, mask, first, 0.24, 170)
    b = mosaic.check_extension(texture, mask, 255 - first, 0.24, 170)
    assert a["added_area"] == b["added_area"]
    assert a["mosaic_mae"] < a["plain_mae"] and a["mosaic_mae"] < b["mosaic_mae"]


def test_rectangular_support_requires_two_views():
    pytest.importorskip("cv2")
    first, second = pair()
    valid = np.ones(first.shape[:2], bool)
    assert not mosaic.rectangles(first, np.full_like(first, 170), valid, 17, 8)
    assert not mosaic.rectangles(first, first, ~valid, 17, 8)
    boxes = mosaic.combine(first, second, 17, 8)[-1]["openings"]
    assert any(z == 0 for x, y, z, w in boxes)
    assert any(z > 0 for x, y, z, w in boxes)
    assert all(0 <= x < y <= 1 and 0 <= z < w <= 1 for x, y, z, w in boxes)
