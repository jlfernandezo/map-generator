import gzip
import json

import numpy as np
import pytest

from examples.offices.sites.district import HERE
from mapgen import office_evidence, office_survey, offices


def test_upper_spacing_and_empty_panel():
    lum = np.tile(110 + 80 * np.cos(np.arange(512) * 18 * np.pi / 256), (96, 1))
    assert office_evidence.upper_rhythm(lum, 13.3, 200) == pytest.approx(18, abs=.2)
    assert office_evidence.upper_rhythm(np.ones_like(lum), 13, 200) is None


def test_real_control_is_disjoint_and_cannot_vote():
    report = json.loads((HERE / "FR.report.json").read_text())
    index = {e["id"]: e["collection"] for e in json.loads((HERE / "FR.catalogue.json").read_text())}
    rows = report["views"]
    fit = [r for r in rows if not r["reserved"]]
    hold = [r for r in rows if r["reserved"]]
    assert {index[r["id"]] for r in fit}.isdisjoint(index[r["id"]] for r in hold)
    assert office_survey.consensus(fit) == report["accepted"]
    assert office_survey.consensus(fit + [dict(r, runs=[[172, 16, 5]]) for r in hold]) == report["accepted"]
    assert office_survey.consensus(fit[:2] * 3) == []
    assert report["reserved"] == 30 and report["comparable"] == 5
    assert report["mean_absolute_cycles"] == pytest.approx(1.27, abs=.01)
    tags = json.loads((HERE / "FR.rules.json").read_text())["tags"][f'way/{report["way"]}']
    assert set(tags) == {"mapgen:office_views", "mapgen:office_pier"}
    assert offices.match(offices.views(tags), 172.5, 16.2) == 23


def test_no_panoramas_no_inferred_overrides():
    raw = json.loads(gzip.decompress((HERE / "FR.json.gz").read_bytes()))
    rules, info = office_survey.measure(raw, [], (45.76291, 4.8584), None)
    assert rules == {"tags": {}} and info["confidence"] == "fallback"
    with pytest.raises(ValueError):
        office_survey.measure(raw, [], (45.763, 4.83), None)
