from math import inf

import pytest

from mapgen import scene
from mapgen.regional_facades import RegionalFacades
from .test_mapgen import LAT, LON, FakeFetcher, read_glb


def test_selectors_use_first_matching_row_and_respect_observations():
    rules = RegionalFacades({"facade_profiles": [
        dict(country="JP", region="temperate", use="office", since=1950, until=1970, weights={"grid": 1}),
        dict(use="office", weights={"glass": 1}),
    ]})
    tags = {"building": "yes", "building:use": "office", "start_date": "1970"}
    assert rules.choose(tags, 123, "JP", "temperate") == "grid"
    assert rules.choose(tags, 123, "JP", "subtropical") == "glass"
    assert rules.choose(tags, 123, "FR", "temperate") == "glass"
    assert rules.choose({"building": "office"}, 123, "JP", "temperate") == "glass"
    assert rules.choose({"building": "house"}, 123, "JP", "temperate") is None
    for key in ("mapgen:facade", "building:material", "building:facade:material"):
        assert rules.choose({**tags, key: "brick"}, 123, "JP", "temperate") is None
    assert rules.choose(tags, 123, "JP", "temperate", {"window_ratio": .52}) is None


def test_profile_choices_stable_across_runs_and_key_order():
    def run(weights):
        rules = RegionalFacades({"facade_region": "港", "facade_profiles": [{"region": "港", "weights": weights}]})
        return [rules.choose({}, osm_id, "GB", "temperate") for osm_id in range(50)]
    choices = run({"brick": 1, "panels": 2})
    assert choices == run({"panels": 2, "brick": 1})
    assert set(choices) == {"brick", "panels"}


@pytest.mark.parametrize("row", [{"weights": {"unknown": 1}}, {"weights": {"brick": inf}},
                                 {"since": 2020, "until": 1900, "weights": {"glass": 1}}])
def test_reject_invalid_profiles(row):
    with pytest.raises(ValueError, match="facade_profiles"):
        RegionalFacades({"facade_profiles": [row]})


def test_generated_pbr_and_manual_override(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    rules = {"buildings": {"facade_profiles": [{"weights": {"panel_concrete": 1}}]},
             "tags": {"way/1": {"mapgen:facade": "wide_brick"}}}
    out = tmp_path / "regional.glb"
    info = scene.generate(scene.Options(lat=LAT, lon=LON, output=str(out), radius=200, rules=rules,
                                        resolution=2.0, chunk_size=200, photos=False))
    details = info["stats"]["building_details"]
    assert details["regional_facades"]["panel_concrete"] > 0
    assert details["reference_facades"] == 1
    for name in ("Facade_Brick_2", "Facade_Concrete_2"):
        material = next(m for m in read_glb(out)["materials"] if m["name"] == name)
        assert "normalTexture" in material
        assert "metallicRoughnessTexture" in material["pbrMetallicRoughness"]
