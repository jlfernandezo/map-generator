import numpy as np
import shapely

from mapgen import casas_identity as identity
from mapgen.casas_barrio import Front
from mapgen.photos import Photo


def cameras():
    result = [Photo("panoramax", str(i), i*4., -8., 90, 360, "", collection="ride",
                    captured=f"2024-02-01T10:00:0{i+1}Z") for i in (-1, 0, 1)]
    identity.sequence_tracks(result[::-1])
    return result


def test_tracks_and_unknown_bearings():
    for c in cameras():
        assert c.track == 90 and c.seconds
    c = Photo("panoramax", "bad", 0, 0, 0, 360, "", collection="bad", captured="invalid")
    identity.sequence_tracks([c])
    assert c.seconds is None and c.track is None


def test_assess_rejects_other_front_portal_blockage_and_time_gap():
    cams = cameras()
    front = Front(np.zeros(2), np.array([1., 0]), np.array([0., -1]), 10, 8)
    road = shapely.LineString([(-15, -8), (15, -8)])
    samples = [dict(id=c.id, xy=np.array([c.x, c.y]), centre_clear=.9) for c in cams]
    cams[-1].seconds += 400*86400
    index = {c.id: c for c in cams}
    empty = shapely.STRtree([])
    allowed, rejected = identity.assess(front, road, samples, index, empty)
    assert set(allowed) == {"-1", "0"} and rejected == {"different_epoch": 1}
    result = identity.decision(dict(support=["0", "-1"]), allowed, rejected, 2.1, 42)
    assert result["diagnostic_only"] and not result["verified"]
    assert result["photo_id"] == "0" and result["mapped_portal"]
    barrier = shapely.STRtree([shapely.box(1.8, -4.2, 2.2, -3.8)])
    assert identity.check(front, road, samples[1], cams[1], barrier, 4.)[0] == "blocked"
    assert identity.check(front, road, samples[1], cams[1], barrier)[0] == "plausible"
    front.width = 3.5
    assert identity.check(front, road, samples[1], cams[1], empty)[0] == "adjacent_front_possible"
    cams[1].heading = 0
    assert identity.check(front, road, samples[1], cams[1], empty)[0] == "track_conflict"
    assert identity.decision(dict(support=["0"]), {}, {}, None, 42)["status"] == "unknown"
