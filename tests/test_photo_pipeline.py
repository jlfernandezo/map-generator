import io
import json

import numpy as np
import shapely
from PIL import Image
from shapely.geometry import box

from mapgen import photos
from mapgen.geo import Projection


def feature():
    return dict(id="view", geometry=dict(coordinates=[0, 0, 140]),
                properties={"view:azimuth": 0, "pers:interior_orientation": {"field_of_view": 360},
                            "datetime": "2020-01-01", "license": "etalab-2.0", "quality:horizontal_accuracy": 2},
                links=[dict(rel="self", href="https://example.org/collections/route/items/view")],
                assets=dict(thumb=dict(href="small"), sd=dict(href="standard")))


class Fetch:
    def get(self, url):
        bad = feature()
        del bad["properties"]["license"]
        return json.dumps(dict(features=[{}, bad, feature()])).encode()

    def get_many(self, urls, **opts):
        assert urls == ["standard"]
        stream = io.BytesIO()
        Image.new("RGB", (720, 360), (160, 150, 145)).save(stream, "PNG")
        return [stream.getvalue()]


def test_catalog_to_evidence():
    audit = []
    colours, used, notes = photos.colours_from_photos(
        Fetch(), Projection(0, 0), (-1, -1, 1, 1), [box(-8, 8, 8, 10), box(-4, 12, 4, 20)],
        [5., 15.], audit=audit)
    assert not notes and list(colours) == [0]
    assert len(used) == 1 and used[0].license == "etalab-2.0"
    invalid, unknown, row = audit
    assert invalid["rejection"] == "invalid_metadata" and unknown["rejection"] == "unknown_license"
    assert row["asset"] == "sd" and row["sequence"] == "route"
    assert row["height_source"] == "assumed" and row["horizontal_accuracy_m"] == 2
    assert row["behind_first_hit"] == [1]
    face = row["faces"][0]
    assert face["status"] == "single_view_estimate" and face["occlusion"] == "unknown"
    assert face["ray"]["xy_m"][1] == 8.
    json.dumps(audit, allow_nan=False)


def test_canopy_does_not_become_wall():
    audit = []
    result, used, _ = photos.colours_from_photos(
        Fetch(), Projection(0, 0), (-1, -1, 1, 1), [box(-8, 8, 8, 10)], [5.],
        bases=[4.5], wallless={0}, audit=audit)
    assert not result and not used
    assert audit[-1]["faces"][0]["rejection"] == "no_wall"


def test_pose_perturbation_and_coincident_neighbour():
    image = np.full((360, 720, 3), 128, np.uint8)
    poly = box(-8, 8, 8, 12)
    for x, heading in [(-1., -3.), (0., 0.), (1., 3.)]:
        camera = photos.Photo("test", "1", x, 0, heading, 360, "")
        audit = {}
        found = photos.sample_photo(camera, image, [poly], [6], shapely.STRtree([poly]), audit=audit)
        assert list(found) == [0]
        assert audit["faces"][0]["ray"]["xy_m"][1] == 8
        pair = [poly, poly]
        assert not photos.sample_photo(camera, image, pair, [6, 6], shapely.STRtree(pair), audit=audit)
        assert audit["ambiguous_rays"] > 0


def test_preflight_skips_download_before_sampling():
    class NoDownload(Fetch):
        def get_many(self, urls, **opts):
            raise AssertionError("An out-of-range frame must not be requested")

    audit = []
    found, used, notes = photos.colours_from_photos(
        NoDownload(), Projection(0, 0), (-1, -1, 1, 1), [box(100, 100, 101, 101)], [8.],
        audit=audit, coverage=True)
    assert not found and not used and not notes
    assert audit[-1]["rejection"] == "no_hit"


def test_optional_track_observer_receives_canonical_metadata():
    seen = []
    result, _, _ = photos.colours_from_photos(
        Fetch(), Projection(0, 0), (-1, -1, 1, 1), [box(-8, 8, 8, 10)], [5.],
        prepare_tracks=seen.extend)
    assert len(seen) == 1
    assert seen[0].collection == seen[0].sequence == "route"
    assert seen[0].captured == seen[0].date == "2020-01-01"
    assert result[0]["candidate_photo_ids"] == ["view"]
