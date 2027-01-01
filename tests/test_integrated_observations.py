"""Cross-PR checks for shared photographic inputs and frozen OSM selection."""

import numpy as np
from shapely import STRtree, box

from mapgen import photos, public_views, temple_views


def test_panorama_conventions_and_seam():
    rays = np.array([[0, 10], [10, 0], [0, -10], [-10, 0]])
    image = np.tile(np.arange(360), (180, 1))
    heights = [photos.CAMERA_HEIGHT]
    np.testing.assert_array_equal(photos.panorama_strip(image, rays, 0, heights), [[180, 270, 0, 90]])
    np.testing.assert_array_equal(photos.panorama_strip(image, rays, 90, heights), [[90, 180, 270, 0]])


def test_wall_samplers_share_the_same_pixel_grid_convention():
    image = np.tile(np.arange(360), (180, 1))
    mid = np.array([0.0, 12.0])
    axis = np.array([1.0, 0.0])
    normal = np.array([0.0, -1.0])
    eye = np.zeros(2)
    length = 384 / (18 * .8)
    public = public_views.rectify(image, (mid - axis * length / 2, axis, normal, length, 0), eye, 0, margin=.1)
    temple = temple_views.rectify(image, (0, 0, length, mid, normal, axis), eye, 0)
    np.testing.assert_array_equal(public[0], temple[0])


def test_nearest_body_supplies_both_profile_and_canopy_callbacks():
    polys = [box(-12, 12, 12, 15), box(-12, 20, 12, 25)]
    camera = photos.Photo("test", "1", 0, 0, 0, 360, "")
    image = np.full((320, 640, 3), 150, dtype=np.uint8)
    profiles, visits = [], []
    callbacks = {i: lambda *args, n=i: visits.append(n) for i in range(2)}
    photos.sample_photo(camera, image, polys, [10, 12], STRtree(polys), {},
                        observer=lambda idx, *rest: profiles.append(idx), visible=callbacks)
    assert set(profiles) == set(visits) == {0}


def test_offline_query_is_byte_identical_to_main_before_new_selectors():
    from hashlib import sha256
    from mapgen import osm

    expected = "1dfb505a5d2196b53e5c9c459ca8edc98306e23a4d6a52fd1b7550463ef76bd7"
    assert sha256(osm._legacy_query(osm.QUERY).encode()).hexdigest() == expected


def test_offline_cache_with_independent_airport_prop_crop_and_art_selectors(tmp_path):
    from mapgen import osm
    from mapgen.fetch import Fetcher

    without_props = osm.QUERY.replace(osm.PROP_SELECTORS, "")
    versions = (osm.QUERY, without_props, osm.QUERY.replace(osm.AIR_SELECTORS, ""),
                without_props.replace(osm.AIR_SELECTORS, ""), osm._legacy_query(osm.QUERY))
    versions += tuple(key.replace("|greenhouse_horticulture|", "|") for key in versions[:-1])
    versions += tuple(key.replace(osm.ART_SELECTORS, "") for key in versions if osm.ART_SELECTORS in key)
    assert len(versions) == len(set(versions)) == 17
    for index, query in enumerate(versions):
        fetcher = Fetcher(tmp_path / str(index), offline=True)
        key = query.format(s="0.000000", w="0.000000", n="0.000000", e="0.000000", lat="0.000000", lon="0.000000")
        fetcher._write_cache("overpass:" + key, b'{"elements":[]}')
        assert osm.fetch_osm(fetcher, 0., 0., 0., 0.) == {"elements": []}
        assert fetcher.stats["from_cache"] == 1 and fetcher.stats["downloaded"] == 0
