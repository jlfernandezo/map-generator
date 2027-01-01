"""Independent geometry and image tests. No API, installation of PR 37 or network needed."""

from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import box

from mapgen import landmark_views as views, iconic
from mapgen.geo import Projection
from mapgen.osm import Feature
from mapgen.gltf import MeshBuilder


def site():
    gate = Feature(
        "building",
        box(-10, -3, 10, 3),
        {"building": "city_gate", "historic": "city_gate", "height": "17", "wikidata": "Q7"},
        42,
    )
    fs = [gate]
    for a, b, z, end in [(-10, -4, 0, 17), (4, 10, 0, 17), (-4, 4, 11, 17)]:
        fs.append(Feature("building_part", box(a, -3, b, 3), {"height": str(end), "min_height": str(z)}))
    return fs


def test_opening_uses_real_clearance_and_both_piers():
    features = site()
    gate, frame, gaps = next(views.gates(features))
    assert np.allclose(gaps, [[-4, 4, 11]])
    assert not list(views.gates(features[:-1]))
    assert not list(views.gates(features[::2]))
    features[-1].tags["min_height"] = "3"
    assert not list(views.gates(features))


def test_spatial_selection_rejects_blocked_views_and_incomplete_rights():
    fs = site()
    f, frame, _ = next(views.gates(fs))
    proj = Projection(0, 0)
    row = {
        "id": "abc",
        "properties": {
            "license": "etalab-2.0",
            "view:azimuth": 0,
            "quality:horizontal_accuracy": 3,
            "pers:interior_orientation": {"field_of_view": 360},
            "geovisio:producer": "test",
            "datetime": "2025",
        },
        "geometry": {"coordinates": list(proj.to_geo(0, 26))[::-1]},
        "assets": {"sd": {"href": "test"}},
    }
    adapter = SimpleNamespace(LICENSES={"etalab-2.0"}, select=lambda rows, limit: rows)

    def selected():
        return views.candidates(fs, f, frame, {"features": [row, row]}, adapter, proj)

    assert len(selected()) == 1
    fs.append(Feature("building", box(-3, 10, 3, 12)))
    assert not selected()
    fs.pop()
    for key in ("license", "quality:horizontal_accuracy", "view:azimuth"):
        old = row["properties"].pop(key)
        assert not selected()
        row["properties"][key] = old


def test_transfer_never_projects_street_or_passage_and_demands_distinct_views():
    pytest.importorskip("cv2")
    _, frame, gaps = next(views.gates(site()))
    a = np.full((320, 320, 3), 168, dtype=np.uint8)
    a[27:32] = 65
    b = a.copy()
    b[130:196, 40:90] = 0
    adapter = SimpleNamespace(agreement=lambda a, b: 0.82)
    assert views.consensus(a, a, frame, gaps, adapter) is None
    score, bands, valid, _ = views.consensus(a, b, frame, gaps, adapter)
    assert bands and score == 0.82 and not valid[240:].any()
    assert not valid[150, 160] and not valid[144, 52] and valid[144, 270]
    adapter.agreement = lambda a, b: 0
    assert views.consensus(a, b, frame, gaps, adapter) is None


def test_projection_follows_normal_and_evidence_limits():
    f, frame, gaps = next(views.gates(site()))
    data = dict(
        panels={"registered": 0},
        height=17,
        normal=[0, 1],
        sources=[{"id": "a", "license": "etalab-2.0"}, {"id": "b", "license": "etalab-2.0"}],
        agreement=0.72,
        covered_fraction=0.31,
        cornices_from_top=[0.21],
        mesh=MeshBuilder(),
    )
    assert views.validate(data, f)
    for change in [
        dict(normal=[1, 0]),
        dict(covered_fraction=0.01),
        dict(agreement=0.3),
        dict(height=14),
        dict(sources=[{"id": "a", "license": "etalab-2.0"}] * 2),
    ]:
        assert not views.validate({**data, **change}, f)
    p = iconic.Pieces()
    views.decorate(p, f, 0, data, gaps, True)
    assert p.counts["estimated_vaults"] == p.counts["detected_cornices"] == 1
    pos, nrm, uv, _, idx = data["mesh"].arrays()
    assert np.all(nrm[:, 1] > 0.88) and np.all((uv > 0) & (uv < 1))


def test_thin_registered_overhang_belongs_to_gate_but_unrelated_upper_floor_does_not():
    from mapgen import landmark_forms

    gate = site()[0]
    gate.tags["historic"] = "yes"
    gate.tags["building"] = "yes"
    slab = Feature(
        "building_part", box(-11, -3.7, 11, 3.7), {"building:part": "yes", "min_height": "14", "height": "15"}
    )
    floor = Feature("building_part", slab.geom, {"building:part": "yes", "min_height": "14", "height": "17"})
    fs = [gate, slab, floor]
    assert not landmark_forms.masonry(fs, fs[1:])
    assert landmark_forms.masonry(fs, fs[1:], registered={id(gate)}) == {id(slab): (gate, 14, 15)}


def test_without_repeated_evidence_reports_approximation(monkeypatch):
    fs = site()
    monkeypatch.setattr(views.osm, "parse_osm", lambda data, proj: fs)
    data = {"elements": [{"type": "relation", "id": 42, "tags": fs[0].tags}]}
    adapter = SimpleNamespace(select=lambda rows, limit: rows)
    rules, report = views.survey(data, Projection(1, 1), {"features": []}, None, adapter)
    assert rules == {"tags": {}}
    assert report["relation/42"]["status"] == "approximation"


def test_ring_cornice_can_surround_the_shell_without_overlapping_it():
    from mapgen import landmark_forms

    gate = site()[0]
    tags = {"building:part": "yes", "min_height": "16", "height": "17"}
    ledge = Feature("building_part", gate.geom.buffer(0.7, join_style="mitre").difference(gate.geom), tags)
    wrong = Feature("building_part", gate.geom.buffer(0.7, join_style="mitre").difference(gate.geom.buffer(-0.8)), tags)
    fs = [gate, ledge, wrong]
    assert not landmark_forms.masonry(fs, fs[1:])
    assert landmark_forms.masonry(fs, fs[1:], registered={id(gate)}) == {id(ledge): (gate, 16, 17)}
