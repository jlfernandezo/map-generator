"""Real multiview fixture. Pixel extraction needs the recognition extra."""

import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from mapgen import store_survey as survey
from mapgen import supermarkets

ROOT = Path(__file__).parents[1] / "examples" / "supermarkets" / "sites"
DATA = json.loads(gzip.decompress((ROOT / "caluire.json.gz").read_bytes()))
IMAGES = ROOT / "panoramas"
CAT = json.loads((IMAGES / "catalog.json").read_text())


def test_brand_qualifiers_are_not_lost_or_guessed():
    assert supermarkets.qualified_name({"name": "Example Express", "brand": "Example"})
    assert supermarkets.qualified_name({"name": "Central ABC Market", "brand": "abc market"})
    assert not supermarkets.qualified_name({"name": "Example", "brand": "EXAMPLE"})
    assert not supermarkets.qualified_name({"name": "Express"})
    assert not supermarkets.qualified_name({"name": "ABC Supermarket", "brand": "AB"})


def test_camera_selection_requires_distinct_positions_licence_and_mapped_access():
    [(feat, wall, angle, rows)] = survey.candidates(DATA, CAT)
    assert feat.osm_id == 106631409 and len(rows) == 6
    assert 235 < angle < 238 and 22 < wall[-1] < 23
    assert not list(survey.candidates(DATA, {"features": [CAT["features"][0]] * 6}))
    assert not list(
        survey.candidates(
            DATA, {"features": [r | {"properties": r["properties"] | {"license": "unknown"}} for r in CAT["features"]]}
        )
    )
    assert not list(survey.candidates({"elements": [r for r in DATA["elements"] if r["type"] != "node"]}, CAT))


def test_held_out_frame_never_changes_rules(monkeypatch):
    pytest.importorskip("cv2")
    rules, report = survey.survey(DATA, CAT, IMAGES)
    assert rules == json.loads((ROOT / "survey.json").read_text())
    row = report[0]
    assert len(row["fit"]) == 5 and row["control"] not in row["fit"]
    assert max(row["control_abs_error_m"]) < 0.25
    project = survey.project

    def hide_check(root, wall, xy, source):
        im = project(root, wall, xy, source)
        return np.zeros_like(im) if source["id"] == row["control"] else im

    monkeypatch.setattr(survey, "project", hide_check)
    repeated, checks = survey.survey(DATA, {"features": CAT["features"][::-1]}, IMAGES)
    assert repeated == rules and checks[0]["control_m"] is None
    assert survey.measure(np.zeros((128, 256, 3), np.uint8)) is None


def test_repeat_sequence_and_missing_sources(tmp_path):
    pytest.importorskip("cv2")
    repeated = json.loads((IMAGES / "repeat.json").read_text())
    assert not {r["id"] for r in CAT["features"]} & {r["id"] for r in repeated["features"]}
    rules, report = survey.survey(DATA, repeated, IMAGES)
    assert rules["tags"] and len(report[0]["fit"]) == 3
    assert max(report[0]["control_abs_error_m"]) < 0.4
    assert survey.survey(DATA, repeated, tmp_path) == ({"tags": {}}, [])


def test_floor_at_mapped_public_entrance():
    from mapgen.terrain import flat_heightfield

    ctx = supermarkets.Context({"elements": []}, None, [])
    ctx.by_way[1] = [("main", (0, 0)), ("loading", (5, 5))]
    hf = flat_heightfield(-10, -10, 11, 11, 2, 2)
    assert ctx.entry_level(1, hf, 4) == 0
    ctx.by_way[1].append(("main", (5, 0)))
    assert ctx.entry_level(1, hf, 4) == 4
