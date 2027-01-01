import numpy as np
import pytest
import shapely

from mapgen import photos
from mapgen.photo_alignment import corner_columns, heading_trial, vertical_mask


def test_recover_heading_with_known_corner_lines_and_reject_blank():
    footprints = [shapely.box(x - 2, y - 2, x + 2, y + 2)
                  for x, y in [(-10, 17), (7, 13), (19, 1), (3, -17), (-13, -9), (-21, 2)]]
    tree = shapely.STRtree(footprints)
    camera = photos.Photo("test", "a", 0, 0, 0, 360, "")
    image = np.zeros((720, 1440, 3), dtype=np.uint8)
    assert heading_trial(camera, image, footprints, tree, 45)[0] is None
    cols = corner_columns(camera, footprints, tree, 1440, 45)
    image[:, (cols + 16) % 1440] = 255
    adjusted, info = heading_trial(camera, image, footprints, tree, 45)
    assert adjusted is not None and info["delta_deg"] == pytest.approx(-4, abs=.6)
    assert camera.heading == 0 and adjusted.heading == pytest.approx(356, abs=.6)


def test_verticals_do_not_prove_semantics():
    image = np.full((257, 514, 3), 160, np.uint8)
    image[:, :2] = 5
    image[:, -2:] = 5
    image[100:105, 200:204] = 5
    mask = vertical_mask(image)
    assert mask.shape == image.shape[:2]
    assert mask[128, 0] and not mask[102, 200]
    assert not mask[:, 40:150].any()


def test_prioritise_new_frontage_under_budget():
    polys = [shapely.box(-6, 8, 6, 18), shapely.box(94, 8, 106, 18)]
    tree = shapely.STRtree(polys)
    views = [photos.Photo("test", str(i), x, 0, 0, 360, "", sequence="a")
             for i, x in enumerate([0, 1, 100])]
    chosen = photos._budgeted_views(views, 2, polys, tree, set())
    assert {round(p.x / 100) for p in chosen} == {0, 1}
    assert all(p.x < 50 for p in photos._budgeted_views(views, 2, polys, tree, {1}))
