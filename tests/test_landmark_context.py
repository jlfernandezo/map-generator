"""Survey contracts with synthetic evidence. Real neighbourhood exports live in examples."""

import json

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from mapgen import iconic, landmark_context as context
from mapgen.osm import Feature
from mapgen.geo import Projection


def evidence():
    return dict(
        wikidata="Q77",
        object="relation/19",
        anchor=[51, 2],
        size=[100, 80],
        credit="survey",
        rim=0.7,
        slots=[[0.35, 0.44]],
        spacing=0.22,
        opening=0.17,
        tower="way/8",
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(wikidata="Q321"),
        dict(object="way/4"),
        dict(anchor=[51.01, 2]),
        dict(size=[40, 10]),
        dict(slots=[[0.9, 0.2]]),
        dict(credit=""),
        dict(atlas="not an image"),
    ],
)
def test_requires_identity_geometry_and_geographic_match(change):
    f = Feature("building", box(-50, -40, 50, 40), {"wikidata": "Q77", "mapgen:survey": json.dumps(evidence())}, 19)
    proj = Projection(51, 2)
    assert context.survey(f, proj)
    f.tags["mapgen:survey"] = json.dumps({**evidence(), **change})
    assert context.survey(f, proj) is None


def test_scan_extracts_dark_openings_not_count_preset():
    pytest.importorskip("cv2")
    from examples.measure_landmarks import intervals

    x = np.full((20, 50), 218, np.uint8)
    x[:, 5:11] = 12
    x[:, 30:43] = 39
    assert intervals(x, [0, 1, 50, 18], 0) == [[5, 11], [30, 43]]
    assert intervals(x.T, [1, 0, 18, 50], 1) == [[5, 11], [30, 43]]


def test_only_exact_adjacent_tower_controls_stadium_gallery():
    ring = box(-50, -40, 50, 40).difference(box(-30, -20, 30, 20))
    tower = Feature("building_part", box(-7, -39, 7, -35), {}, 8)
    assert context.entrance(ring, evidence(), [tower]) is tower
    assert context.entrance(ring, {**evidence(), "tower": "way/11"}, [tower]) is None
    assert context.entrance(ring, evidence(), [Feature("building_part", box(200, 200, 205, 205), {}, 8)]) is None
    costs = []
    for coarse in [False, True]:
        p = iconic.Pieces()
        context.galleries(p, ring, 0, 24, 16, tower, evidence(), None, coarse, -0.5)
        assert p.counts["observed_window_bands"] == 1
        assert p.solid.arrays()[0][:, 2].max() == 24
        costs.append(p.trim.triangle_count)
    assert costs[1] < costs[0] < 6000


def test_rooftop_statue_uses_vertical_interval_and_mapped_point():
    owner = Feature("building", box(-7, -12, 7, 12), {"building": "gate"})
    t = {"location": "roof", "height": "26", "min_height": "20", "subject": "quadriga", "direction": "east"}
    f = Feature("monument", Point(1, 0), t)
    other = Feature("monument", Point(50, 50), t)
    p = iconic.Pieces()
    assert context.crown(owner, [other, f], -2, p) is f
    pos = p.trim.arrays()[0]
    assert 17.8 < pos[:, 2].min() < 18.1 and 23 < pos[:, 2].max() <= 24
    assert p.counts["mapped_quadriga"] == 1
    assert context.crown(owner, [other], 0, p) is None


def test_approach_chains_leave_the_mapped_break_open():
    owner = Feature("building", box(-12, -6, 12, 6), {"building": "gate"})
    chains = [Feature("barrier", LineString([(x, 10), (x + 10, 10)]), {"barrier": "chain"}) for x in [-14, 4, 90]]
    p = iconic.Pieces()
    context.forecourt(owner, chains, lambda x, y: x * 0.1, p, False)
    assert p.counts["mapped_chain_runs"] == 2
    pos = p.trim.arrays()[0]
    assert np.abs(pos[:, 0]).min() > 3.7


def test_survey_only_from_reviewed_rules_and_subsurface_visibility():
    raw = json.dumps(evidence())
    gate = Feature("building", box(-50, -40, 50, 40), {"wikidata": "Q77", "mapgen:survey": raw}, 19)
    below = Feature("building", box(60, -20, 80, 20), {"location": "underground"})
    building = Feature("building", box(64, -1, 79, 17), {"building": "office"})
    far = Feature("building", box(210, 2, 230, 4), {"location": "underground"})
    features = [gate, below, building, far]
    proj = Projection(51, 2)
    assert context.index(features, {}, proj, []) == ({}, {})
    indexed, _ = context.index(features, {"tags": {"relation/19": {"mapgen:survey": raw}}}, proj, [])
    assert len(indexed) == 1
    assert context.visible_context(features, indexed) == [gate, building, far]
    assert context.visible_context(features, {}) == features


def test_profile_compilation_rectifies_only_declared_panels_and_rejects_blank():
    pytest.importorskip("cv2")
    from examples.measure_landmarks import measure

    spec = {
        **evidence(),
        "frame": [80, 80],
        "url": "example",
        "sha256": "dummy",
        "samples": {"table": [[5, 5], [75, 8], [74, 65], [7, 71]]},
    }
    image = np.zeros((80, 80, 3), np.uint8)
    with pytest.raises(ValueError, match="relief"):
        measure(image, spec)
    image[20:60] = 200
    data = measure(image, spec)
    feature = Feature("building", box(-50, -40, 50, 40), {"wikidata": "Q77", "mapgen:survey": json.dumps(data)}, 19)
    record = context.survey(feature, Projection(51, 2))
    context.panel(record, "table", np.array([2, 4]), np.array([1, 0]), 3, 6, 1, np.ones(3))
    pos, norm, uv, _, idx = record["mesh"].arrays()
    assert np.all((uv > 0) & (uv < 1)) and np.isclose(pos[:, 2].min(), 6) and len(idx) == 6


def test_offline_pre_chain_osm_cache_still_works(tmp_path):
    from mapgen import osm
    from mapgen.fetch import Fetcher

    f = Fetcher(tmp_path, offline=True)
    params = {k: "0.000000" for k in ("s", "w", "n", "e", "lat", "lon")}
    old = osm.QUERY.format(**params).replace("guard_rail|hedge|chain", "guard_rail|hedge")
    f._write_cache("overpass:" + old, b'{"elements":[]}')
    assert osm.fetch_osm(f, 0, 0, 0, 0) == {"elements": []}


def test_district_skips_unrelated_sources_offline(tmp_path):
    from examples.measure_landmarks import compile_rules

    pytest.importorskip("cv2")
    assert compile_rules(tmp_path, [{"type": "way", "id": 1, "tags": {"wikidata": "Q1"}}]) == {"tags": {}}


def test_contiguous_wings_need_shared_identity_and_unambiguous_affiliation():
    gate = Feature("building", box(-10, -4, 10, 4), {"building": "gate", "wikidata": "Q9"})
    wing = Feature(
        "building", box(10, -4, 19, 4), {"building": "yes", "wikidata": "Q9", "heritage": "yes", "architect": "A"}
    )
    house = Feature("building", box(19, -4, 26, 4), {"building": "gatehouse", "heritage": "yes", "architect": "A"})
    fs = [gate, wing, house]
    assert context.mapped_wings(fs) == {id(wing): gate, id(house): gate}
    house.tags["wikidata"] = "Q4"
    assert context.mapped_wings(fs) == {id(wing): gate}
    wing.tags["wikidata"] = "Q4"
    assert not context.mapped_wings(fs)


def test_rotated_wide_bay_needs_both_supports_and_excludes_attic():
    from mapgen import landmark_forms as forms
    from shapely.affinity import rotate

    def shape(a, b):
        return rotate(box(a, -4, b, 4), 37, origin=(0, 0))

    shell = Feature("building", shape(-13, 13), {"building": "triumphal_arch"})

    def part(a, b, low, high):
        return Feature(
            "building_part", shape(a, b), {"building:part": "yes", "min_height": str(low), "height": str(high)}
        )

    left, right, bridge, attic = part(-13, -5, 0, 19), part(5, 13, 0, 19), part(-5, 5, 19, 20), part(-13, 13, 20, 27)
    parts = [left, right, bridge, attic]
    index = forms.masonry([shell, *parts], parts)
    spans = forms.spans(parts, index)
    assert list(spans) == [id(bridge)]
    assert np.allclose(spans[id(bridge)][3:], [4, 5])
    assert not forms.spans(parts[1:], index)
    p = forms.monument(bridge.geom, {}, shell, 0, 19, 20, [0.6] * 3, spans[id(bridge)])
    assert p.counts["estimated_vaults"] == 1
    assert np.isclose(p.solid.arrays()[0][:, 2].min(), 14)
    assert "estimated_vaults" not in forms.monument(attic.geom, {}, shell, 0, 20, 27, [0.6] * 3).counts


def test_depiction_is_bound_to_artwork_location_and_claim_not_name():
    from types import SimpleNamespace

    def claim(value):
        return [{"mainsnak": {"datavalue": {"value": value}}}]

    coord = {"latitude": 1.0, "longitude": 2.0}
    db = {
        "Q1": {"id": "Q1", "claims": {"P625": claim(coord), "P180": claim({"id": "Q3"})}},
        "Q3": {"id": "Q3", "labels": {"en": {"value": "quadriga"}}},
    }
    cache = SimpleNamespace(get=lambda *a, **k: json.dumps({"entities": db}))
    f = Feature(
        "monument",
        Point(0, 0),
        {
            "wikidata": "Q1",
            "name": "unrelated",
            "artwork_type": "statue",
            "location": "roof",
            "direction": "east",
            "height": "24",
            "min_height": "19",
        },
        14,
    )
    proj = Projection(1, 2)
    assert context.depiction(f, proj, cache) == ("quadriga", "Q3")
    coord["latitude"] = 1.2
    assert context.depiction(f, proj, cache) is None
    p = iconic.Pieces()
    context.crown(Feature("building", box(-1, -1, 1, 1)), [f], 2, p, proj=proj, fetcher=cache)
    pos = p.trim.arrays()[0]
    assert pos[:, 2].min() == pytest.approx(21) and pos[:, 2].max() == pytest.approx(26)
    assert p.counts["estimated_roof_statues"] == 1
