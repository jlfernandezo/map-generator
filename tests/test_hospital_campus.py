import json
from pathlib import Path

import pytest
from PIL import Image
from shapely.geometry import box

from mapgen import architecture, hospital_campus as campus, hospital_survey, iconic, layers, osm
from mapgen.geo import Projection
from mapgen.rules import apply_tags

EXAMPLES = Path(__file__).parents[1] / "examples" / "hospitals"


@pytest.fixture(scope="module")
def survey():
    folder = EXAMPLES / "campus"
    rows = json.loads((folder / "survey.json").read_text())
    photos = {p.name: Image.open(p) for p in folder.glob("*.jpg")}
    return hospital_survey.compile_rules(rows, photos)


@pytest.mark.parametrize(
    "city,feature",
    [
        ("santiago", "surveyed_stair_bays"),
        ("berlin", "surveyed_loggias"),
        ("london", "surveyed_curved_screen"),
    ],
)
def test_geo_registration_and_rejection(city, feature, survey):
    data = json.loads((EXAMPLES / (city + ".osm.json")).read_text())
    assert apply_tags(data, survey) == 1
    element = data["elements"][0]
    key = element["tags"]["mapgen:hospital_ref"]
    library = survey["buildings"]["volumes"]
    spec = library[key]
    projection = Projection(*spec["wall_latlon"])
    f = osm.parse_osm(data, projection)[0]
    poly = f.geom.simplify(0.15)
    match = campus.observation(f, poly, projection, library)
    assert match
    p = iconic.Pieces()
    mesh, image = campus.reconstruct(p, match, poly, 0, 25, None)
    assert image.startswith(b"\xff\xd8") and mesh.triangle_count
    assert p.counts[feature]
    assert p.trim.triangle_count + mesh.triangle_count + p.glass.triangle_count < 2000
    assert not campus.reconstruct(iconic.Pieces(), match, poly, 0, 25, lambda a, b: True)
    for change in (
        {"bearing": spec["bearing"] + 90},
        {"wall_latlon": [0, 0]},
        {"osm_id": -1},
        {"span": 200},
        {"atlas": "not a jpeg"},
        {"sources": []},
    ):
        assert campus.observation(f, poly, projection, {key: dict(spec, **change)}) is None


def test_inset_taller_part_preserves_host():
    host = osm.Feature("building", box(0, 0, 100, 40), {"building": "hospital", "height": "75"}, 1)
    core = osm.Feature("building_part", box(5, 5, 95, 35), {"building:part": "yes", "height": "84"}, 2)
    source = [host, core]
    kept = layers.filter_building_parts(source)
    assert kept == [core]
    assert campus.restore_envelopes(source, kept) == [core, host]
    core.tags["height"] = "14"
    assert campus.restore_envelopes(source, kept) == [core]
    core.tags["height"] = "84"
    host.tags["building"] = "office"
    assert campus.restore_envelopes(source, kept) == [core]


def test_main_only_public_ground_level_and_on_wall():
    class Replay:
        def post_form(self, *args, **kwargs):
            nodes = [
                {"type": "node", "lat": 0, "lon": lon, "tags": tags}
                for lon, tags in (
                    (0.0, {"entrance": "main"}),
                    (0.00001, {"entrance": "main", "access": "private"}),
                    (0.0, {"entrance": "main", "level": "1"}),
                    (0.0, {"entrance": "emergency"}),
                    (0.002, {"entrance": "main"}),
                )
            ]
            return json.dumps({"elements": nodes})

    poly = box(-15, 0, 15, 30)
    feat = osm.Feature("building", poly, {"building": "hospital"}, 1)
    rec = dict(architecture=architecture.classify(feat.tags), skip=False, feat=feat, poly=poly)
    campus.surroundings(Replay(), (-1, -1, 1, 1), Projection(0, 0), [rec], [])
    assert len(rec["public_exterior"]) == 1
    p = iconic.Pieces()
    campus.public_details(p, rec, 0, 10, None, lambda x, y: 0)
    assert p.counts == {"mapped_main_doors": 1}


def test_arbitrary_clinic_panel_without_typology_recipe():
    from mapgen.rules import load_rules

    image = Image.new("RGB", (280, 120), "#766a64")
    sample = {
        "object": "way/77",
        "wall_latlon": [0, 0],
        "bearing": 180,
        "span": 20,
        "source": "synthetic",
        "credit": "test only",
        "license": "test",
        "pixel_frame": [280, 120],
        "patches": {"mosaic": [[1, 1], [279, 1], [279, 119], [1, 119]]},
        "panels": [["mosaic", 0.25, 0.5, 0.75, 0.9]],
    }
    rules = load_rules(overrides=hospital_survey.compile_rules([sample], {"synthetic": image}))
    poly = box(-10, 0, 10, 10)
    feat = osm.Feature("building", poly, {"building": "clinic", **rules["tags"]["way/77"]}, 77)
    match = campus.observation(feat, poly, Projection(0, 0), rules["buildings"]["volumes"])
    mesh, _ = campus.reconstruct(iconic.Pieces(), match, poly, 0, 10, None)
    positions = mesh.arrays()[0]
    assert mesh.triangle_count == 2 and tuple(positions[:, 0]) == (-5, 5, 5, -5)
    assert tuple(positions[:, 2]) == (5, 5, 9, 9)
    sample["license"] = ""
    with pytest.raises(ValueError):
        hospital_survey.compile_rules([sample], {"synthetic": image})


def test_measured_repeat_requires_independent_views():
    import numpy as np
    from mapgen import hospital_rhythm as hr, photos

    stripe = np.tile(np.r_[np.full(6, 60), np.full(10, 200)], (30, 8))
    pitch, score, share = hr.rhythm(stripe)
    assert pitch == pytest.approx(3.2) and score > 0.8 and 0.25 < share < 0.55
    assert not hr.rhythm(np.full((20, 100), 128))
    a = photos.Photo("test", "a", 0, 0, 0, 360, "")
    b = photos.Photo("test", "b", 6, 0, 0, 360, "")
    assert not hr.agree([(a, pitch, score, share)] * 3)
    assert not hr.agree([(a, pitch, score, share), (b, 5.0, score, share)])
    assert hr.agree([(a, pitch, score, share), (b, 3.0, score, share)])["pitch_m"] == 3.1


def test_grounded_main_and_mapped_roof():
    class Replay:
        def post_form(self, *args, **kwargs):
            return json.dumps(
                {"elements": [{"type": "node", "tags": {"entrance": "main"}, "lat": 0, "lon": 0}]}
            )

    def record(poly, tags, low):
        return dict(
            architecture=architecture.classify(tags),
            skip=False,
            feat=osm.Feature("building", poly, tags, 1),
            poly=poly,
            height=10,
            min_height=low,
        )

    host = record(box(-10, 0, 10, 10), {"building": "hospital"}, 0)
    elevated = record(
        box(-5, -2, 5, 0), {"building": "hospital", "min_level": "2", "building:levels": "3"}, 0
    )
    roof = record(box(-5, -6, 5, 0), {"building": "roof", "height": "4", "min_height": "3.7"}, 3.7)
    campus.prepare(Replay(), (-1, -1, 1, 1), Projection(0, 0), [host, roof, elevated], [], {})
    assert elevated["min_height"] > 6
    assert host["covers"] == [roof] and roof["height"] == 4
    pieces = iconic.Pieces()
    campus.public_details(pieces, host, 0, 10, None, lambda *_: 0)
    assert pieces.counts == {"estimated_canopy_supports": 1, "mapped_main_doors": 1}


def test_unreliable_sample_cannot_override_mapped_module():
    from mapgen import hospital_rhythm as hr

    f = osm.Feature("building", box(0, 0, 20, 20), {"building": "clinic"}, 22)
    record = {"feat": f, "photo": {"window_ratio": 0.23, "samples": 8}}
    assert not hr.sampled_pattern(record)
    record["photo"]["samples"] = 360
    assert hr.sampled_pattern(record) == "sampled_25"
    f.tags["mapgen:bay_width"] = "3.6"
    assert not hr.sampled_pattern(record)
    assert not hr.report([{"tier": True}])


def test_occluded_front_and_wrong_panorama_are_rejected():
    import numpy as np
    from shapely import STRtree
    from mapgen import hospital_rhythm as hr, photos, civic

    poly = box(-10, 0, 10, 12)
    face = next(f for f in civic.faces(poly) if f[3][1] < -0.9)
    cam = photos.Photo("test", "1", 0, -12, 0, 360, "test")
    blocker = box(-4, -8, 4, -3)
    assert not hr.measure(face, cam, np.ones((100, 200)), 20, STRtree([poly, blocker]))
    rec = dict(
        poly=poly,
        height=20,
        skip=False,
        min_height=0,
        architecture=architecture.classify({"building": "hospital"}),
    )

    class Cache:
        def _read_cache(self, url):
            import io

            out = io.BytesIO()
            Image.new("RGB", (500, 300)).save(out, "JPEG")
            return out.getvalue()

    assert not hr.collect([rec], [cam], Cache())


def test_mapped_roof_storey_is_above_wings_and_not_counted_twice():
    tags = {"building:levels": "3", "roof:levels": "1", "roof:shape": "hipped"}
    assert campus.roof_allowance(tags) == layers.LEVEL_HEIGHT
    assert campus.roof_allowance(dict(tags, height="15")) == 0
    assert campus.roof_allowance({**tags, "roof:height": "4"}) == 4
    wings = box(0, 0, 100, 80).difference(box(12, 12, 88, 81))
    profile = campus.wing_profile(wings, 3)
    assert profile([[0, 40], [6, 40], [50, 6], [94, 40]]).tolist() == [0, 3, 3, 3]


def test_supplement_only_spare_slots_and_unoccluded_sd():
    from mapgen import hospital_rhythm as hr, photos

    rec = dict(
        poly=box(-10, 0, 10, 12),
        height=20,
        skip=False,
        min_height=0,
        architecture=architecture.classify({"building": "hospital"}),
    )
    cams = [photos.Photo("panoramax", str(i), i, -12, 0, 360, "thumb", panorama_url="sd") for i in (0, 5, 10)]
    selected = photos.thin(cams)
    assert len(selected) == 1
    assert hr.supplement([rec], cams, selected, 1) == [cams[1]]
    assert not hr.supplement([rec], cams, selected, 0)
    blocked = dict(rec, poly=box(-10, -8, 12, -3), skip=True)
    assert not hr.supplement([rec, blocked], cams, selected, 2)
    cams[1].panorama_url = ""
    assert not hr.supplement([rec], cams[:2], selected, 2)


def test_thumbnail_labelled_spherical_is_not_a_panorama():
    from collections import Counter
    from mapgen import hospital_rhythm as hr, photos

    rec = dict(
        poly=box(-10, 0, 10, 12),
        height=20,
        skip=False,
        min_height=0,
        architecture=architecture.classify({"building": "hospital"}),
    )
    cam = photos.Photo("panoramax", "1", 0, -12, 0, 360, "thumb", panorama_url="sd")
    counts = Counter()

    class Cache:
        def _read_cache(self, url):
            pytest.fail("Thumbnail must be rejected before pixel decoding")

    assert not hr.collect([rec], [cam], Cache(), counts=counts)
    assert counts["thumbnail"] == 1
