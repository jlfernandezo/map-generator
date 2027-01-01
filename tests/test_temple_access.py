import numpy as np
import pytest
from shapely.geometry import box, LineString

from mapgen import osm, rules, temple_access, temple_grounds, temples, terrain


def predict(*paths):
    poly = box(-10, 0, 10, 25)
    features = [
        osm.Feature("road", LineString(coords), {"highway": "footway", **tags}, i)
        for i, (coords, tags) in enumerate(paths)
    ]
    ctx = temple_grounds.Context(
        features, rules.DEFAULT_RULES, terrain.flat_heightfield(-30, -30, 7, 7, 10, 10), box(-30, -30, 30, 30)
    )
    return temple_access.detect(poly, temples.faces(poly, None, None), ctx)


def test_two_approaches_duplicate_and_reversed_steps():
    a = predict(
        ([(3, -5), (3, -0.5)], {}), ([(3, 0), (3, -8)], {"highway": "steps"}), ([(-10.5, 12), (-13, 12)], {})
    )
    assert len(a) == 2
    np.testing.assert_allclose(a[0].point, [3, 0])
    assert a[0].steps and a[0].report()["confidence"] == "high"
    assert a[0].report()["azimuth"] == 180
    np.testing.assert_allclose(a[1].point, [-10, 12])
    assert a[1].report()["confidence"] == "medium"


@pytest.mark.parametrize(
    "coords,tags",
    [
        ([(2, -0.2), (7, -0.2)], {}),
        ([(2, -0.81), (2, -6)], {}),
        ([(2, 0), (2, 6)], {}),
        ([(2, 0), (2, -6)], {"highway": "service"}),
        ([(2, 0), (2, -6)], {"bridge": "yes"}),
        ([(2, 0), (2, -6)], {"footway": "crossing"}),
        ([(2, 0), (2, -6)], {"tunnel": "building_passage"}),
        ([(2, 0), (2, -6)], {"covered": "yes"}),
    ],
)
def test_ambiguous_access_abstains(coords, tags):
    assert not predict((coords, tags))


def test_evidence_not_a_claim_about_the_whole_structure():
    access = predict(([(0, -5), (0, 0)], {}))
    info = temple_access.source_info({"building:levels": "2"}, access, None, False)
    assert info["height"] == "levels" and info["facade"] == "procedural"
    assert info["roof"] == "estimated" and info["entrance_source"] == "path_endpoints"
    assert temple_access.source_info({}, [], {"window_ratio": 0.35}, False)["facade"] == "projected_street_samples"


def test_sidewalk_must_end_directly_and_perpendicularly_at_wall():
    assert predict(([(2, 0), (2, -5)], {"footway": "sidewalk"}))
    assert not predict(([(2, -0.25), (2, -5)], {"footway": "sidewalk"}))
    assert not predict(([(2, 0), (6, -3)], {"footway": "sidewalk"}))
