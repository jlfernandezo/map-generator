from mapgen.residential_context import Neighbours, footprint_bay, prepare, report
from mapgen.osm import Feature
from shapely.geometry import box, Polygon


def block(x, h=None, kind="apartments"):
    tags = {"building": kind, "building:levels": "6"}
    if h:
        tags["height"] = str(h)
    return Feature("building", box(x, 0, x + 18, 12), tags, x)


def test_local_transfer_excludes_near_duplicates_distant_and_office():
    target = block(0)
    unreliable = [
        block(0, 19),
        block(3, 19),
        block(22, 18.6),
        block(50, 18.6),
        block(90, 18.6, "office"),
        block(1000, 18.6),
    ]
    assert Neighbours(unreliable).estimate(target.geom, 6) is None
    calibrated = unreliable + [block(84, 18.6)]
    rec = dict(feat=target, height=19.8, min_height=0)
    prepare([rec], calibrated)
    assert 18.6 < rec["height"] < 19.8
    row = report(rec, None, None, 3)
    assert row["neighbours"] == 3 and row["height_source"] == "neighbours" and row["facade_confidence"] == "low"


def test_high_spread_is_not_local_evidence():
    assert Neighbours([block(22, 15.6), block(50, 18.6), block(80, 24.6)]).estimate(block(0).geom, 6) is None


def test_tagged_height_and_photo_confidence_are_independent():
    f = block(0, 24)
    rec = dict(feat=f, height=24, min_height=0)
    prepare([rec], [block(20, 18.6), block(42, 18.6), block(65, 18.6)])
    photo = {"street_views": 1, "window_ratio": 0.37}
    assert report(rec, photo, None, 4)["facade_confidence"] == "low"
    photo["street_views"] = 2
    obs = report(rec, photo, None, 4)
    assert obs["height_source"] == "tag" and obs["height"] == 24
    assert obs["facade_confidence"] == "medium" and obs["photo_window_ratio"] == 0.37


def test_regular_projections_not_bare_box():
    points = [(0, 0)]
    for x in (2, 12, 22):
        points.extend([(x, 0), (x, -1), (x + 3, -1), (x + 3, 0)])
    footprint = Polygon(points + [(30, 0), (30, 10), (0, 10)])
    assert footprint_bay(footprint) == 3
    assert footprint_bay(footprint.minimum_rotated_rectangle) is None
