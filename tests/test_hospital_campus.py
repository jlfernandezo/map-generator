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


@pytest.mark.parametrize("city,feature", [("santiago", "surveyed_stair_bays"),
                                          ("berlin", "surveyed_loggias"),
                                          ("london", "surveyed_curved_screen")])
def test_geo_registration_and_rejection(city, feature, survey):
    data = json.loads((EXAMPLES / (city + ".osm.json")).read_text())
    assert apply_tags(data, survey) == 1
    element = data["elements"][0]
    key = element["tags"]["mapgen:hospital_ref"]
    library = survey["buildings"]["volumes"]
    spec = library[key]
    projection = Projection(*spec["wall_latlon"])
    f = osm.parse_osm(data, projection)[0]
    poly = f.geom.simplify(.15)
    match = campus.observation(f, poly, projection, library)
    assert match
    p = iconic.Pieces()
    mesh, image = campus.reconstruct(p, match, poly, 0, 25, None)
    assert image.startswith(b"\xff\xd8") and mesh.triangle_count
    assert p.counts[feature]
    assert p.trim.triangle_count + mesh.triangle_count + p.glass.triangle_count < 2000
    assert not campus.reconstruct(iconic.Pieces(), match, poly, 0, 25, lambda a, b: True)
    for change in ({"bearing": spec["bearing"] + 90}, {"wall_latlon": [0, 0]}, {"osm_id": -1},
                   {"span": 200}, {"atlas": "not a jpeg"}, {"sources": []}):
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
            nodes = [{"type": "node", "lat": 0, "lon": lon, "tags": tags} for lon, tags in (
                (0., {"entrance": "main"}), (.00001, {"entrance": "main", "access": "private"}),
                (0., {"entrance": "main", "level": "1"}), (0., {"entrance": "emergency"}),
                (.002, {"entrance": "main"}))]
            return json.dumps({"elements": nodes})

    poly = box(-15, 0, 15, 30)
    feat = osm.Feature("building", poly, {"building": "hospital"}, 1)
    rec = dict(architecture=architecture.classify(feat.tags), skip=False, feat=feat, poly=poly)
    campus.surroundings(Replay(), (-1, -1, 1, 1), Projection(0, 0), [rec], [])
    assert len(rec["public_exterior"]) == 1
    p = iconic.Pieces()
    campus.public_details(p, rec, 0, 10, None, lambda x,y: 0)
    assert p.counts == {"mapped_main_doors": 1}
