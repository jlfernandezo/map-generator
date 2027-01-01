import io

import pytest
from PIL import Image
from shapely.geometry import box

from mapgen import architecture, hospitals, tiles
from mapgen.gltf import Node


@pytest.mark.parametrize("tags", [
    {"building": "clinic"}, {"building": "yes", "amenity": "clinic"},
    {"building": "public", "healthcare": "hospital"},
])
def test_clinical_use(tags):
    assert architecture.classify(tags).kind == "hospital"
    assert architecture.classify(dict(tags, **{"building:part": "yes"})).kind == "part"
    assert architecture.classify(dict(tags, building="apartments")).kind != "hospital"


def test_ward_floor_sources():
    assert hospitals.module({"building:levels": "7"}, 24.5, 6) == ("ribbon", 3.5, "mapped")
    assert hospitals.module({"building": "clinic"}, 18, 6) == ("paired", 3, "estimated")
    assert hospitals.module({"building:levels": "7"}, 10, 3) is None
    for pattern in ("paired", "ribbon"):
        data = hospitals.sheet(pattern)
        assert Image.open(io.BytesIO(data)).size == (512, 512)
        assert hospitals.sheet(pattern) is data


def exterior(tags, poly=None, blind=None, vacant=lambda shape: True):
    return hospitals.exterior(tags, box(0, 0, 30, 20) if poly is None else poly, 0, 21, blind, vacant)


def test_never_guess_access():
    assert not exterior({"emergency": "yes", "entrance": "main"}).counts
    for spec in ("yes", "90,0,4,3,3", "nan,.5,4,3,3", "0,.5,4,3,50", "45,.5,4,3,3"):
        assert not exterior({"mapgen:canopy:public": spec}).counts
    tags = {"mapgen:canopy:public": "180,.5,4,3,3"}
    assert not exterior(tags, blind=lambda a, b: True).counts
    assert not exterior(tags, vacant=lambda shape: False).counts
    split = box(0, 0, 30, 20) - box(12, -1, 18, 5)
    assert not exterior(tags, split).counts


def test_exteriors_and_far_lod():
    tags = {"mapgen:canopy:public": "180,.5,4,3,3", "mapgen:fascia:public": "#447777",
            "mapgen:canopy:ambulance": "90,.5,8,5,4"}
    pieces = exterior(tags)
    assert pieces.counts == {"hospital_canopy_public": 1, "hospital_canopy_ambulance": 1}
    assert pieces.glass.arrays()[0][:, 1].max() < 0
    assert pieces.solid.empty
    assert not tiles.far_version([Node("Details_0_0", [(pieces.trim, 0), (pieces.glass, 1)])])
    tags["mapgen:canopy:ambulance"] = tags["mapgen:canopy:public"]
    assert exterior(tags).counts == {"hospital_canopy_public": 1}


def test_glazing_observation():
    tags = {"mapgen:atrium": "180,4"}
    assert not exterior(tags).counts
    tags["building:levels"] = "7"
    pieces = exterior(tags)
    assert pieces.counts == {"hospital_atrium": 1}
    assert pieces.glass.arrays()[0][:, 2].min() == 9
    assert len(pieces.trim.arrays()[-1]) / 3 <= 610


def test_night_shares_base_texture():
    assert hospitals.finish("paired", True)["image"] is hospitals.finish("paired", False)["image"]
    assert hospitals.finish("paired", True)["emissive_image"]


def test_retains_mapped_materials():
    assert not hospitals.can_estimate({"building:material": "glass"})
    assert not hospitals.can_estimate({"building:facade:material": "brick"})
    assert hospitals.can_estimate({"building:material": "plaster"})


def test_clinic_generation_with_exterior_rule(tmp_path, monkeypatch):
    from mapgen import scene

    tags = {"building": "yes", "healthcare": "clinic", "building:levels": "2", "height": "7"}
    geometry = [{"lat": y, "lon": x} for x, y in box(-.0001, -.0001, .0001, .0001).exterior.coords]
    element = {"type": "way", "id": 42, "tags": tags, "geometry": geometry}
    monkeypatch.setattr(scene, "fetch_osm", lambda *_: {"elements": [element]})
    rules = {"tags": {"way/42": {"mapgen:canopy:public": "180,.5,5,3,3"}}}
    options = scene.Options(lat=0, lon=0, radius=30, output=str(tmp_path / "clinic.glb"),
                            flat=True, offline=True, cache_dir=str(tmp_path), rules=rules,
                            landmarks=False, photos=False, roof_details=False, ml_buildings=False,
                            trees=False, urban_details=False, download_textures=False)
    stats = scene.generate(options)["stats"]
    assert stats["architecture"]["hospital"] == 1
    detail = stats["building_details"]
    assert detail["hospital_canopy_public"] == detail["hospital_levels_mapped"] == 1
    assert detail["facade_types"] == {"hospital_paired": 1}
    assert not detail.get("covered_dropoff") and not detail["ground_floors"]


def test_h_sign_needs_explicit_position_and_colour():
    tags = {"mapgen:sign:H": "90,.5,6,2"}
    assert not exterior(tags).counts
    tags["mapgen:sign:colour"] = "#2064af"
    pieces = exterior(tags)
    assert pieces.counts == {"hospital_sign_h": 1}
    vertices, _, _, _, indices = pieces.trim.arrays()
    assert len(indices) == 8 * 3
    assert vertices[:, 0].min() > 30
    assert not exterior(tags, blind=lambda a, b: True).counts
