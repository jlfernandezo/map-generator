"""Measured elevations, site clipping and standalone CLI evidence fixtures."""

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box, LineString

from mapgen import iconic, osm, rules, temple_grounds as grounds, temple_survey as survey, temples, terrain
from mapgen.geo import Projection

ROOT = Path(__file__).parents[1] / "examples" / "temples" / "grounds"


def test_control_points_rectify_and_measure_image():
    corners = [(8, 44), (42, 40), (39, 3), (7, 5)]
    matrix = survey.plane(corners)
    values = np.column_stack([corners, np.ones(4)]) @ matrix.T
    np.testing.assert_allclose(values[:, :2] / values[:, 2:], [[0, 0], [1, 0], [1, 1], [0, 1]], atol=1e-8)
    with pytest.raises(ValueError):
        survey.plane([(1, 1)] * 4)
    el = {
        "id": 101,
        "type": "way",
        "tags": {"building": "church", "wikidata": "Q11"},
        "geometry": [dict(lat=lat, lon=lon) for lat, lon in box(-0.0001, -0.0001, 0.0001, 0.0001).exterior.coords],
    }
    spec = dict(
        anchor=[0, 0],
        wikidata="Q11",
        way=101,
        size=[50, 50],
        samples=[[12, 12]],
        corners=corners,
        direction="S",
        features=[["door", 19, 28, 26, 40]],
    )
    photo = Image.new("RGB", (50, 50), (33, 55, 77))
    key, attrs, width = survey.measure(spec, photo, [el])
    assert key == "way/101" and attrs["mapgen:sample_srgb"] == "#21374d" and 22 < width < 23
    assert not survey.read({**attrs, "wikidata": "Q22"})
    for changed in [dict(anchor=[1, 1]), dict(way=102), dict(wikidata="Q22"), dict(size=[49, 50])]:
        with pytest.raises(ValueError):
            survey.measure({**spec, **changed}, photo, [el])
    with pytest.raises(ValueError):
        survey.measure(spec, photo, [el, el])


@pytest.mark.parametrize("code,doors,steps", [("CL", 3, 3), ("GB", 1, 2), ("NZ", 3, 3)])
def test_bound_reference_and_low_detail(code, doors, steps):
    osm_data = {"elements": json.loads((ROOT / (code + ".json")).read_text())}
    base = json.loads((ROOT / "annotations.json").read_text())
    report = survey.compile_rules(ROOT / (code + "-survey.json"), osm_data["elements"], base)
    key = report["object"]
    assert int(base["tags"][key]["mapgen:portals"]) == doors
    assert int(base["tags"][key].get("mapgen:towers", 0)) == {"CL": 2, "GB": 0, "NZ": 1}[code]
    assert base["tags"][key] == json.loads((ROOT / "rules.json").read_text())["tags"][key]
    cfg = rules.load_rules(overrides=base)
    rules.apply_tags(osm_data, cfg)
    site = json.loads((ROOT.parent / "footprints.json").read_text())[code]
    items = osm.parse_osm(osm_data, Projection(site["lat"], site["lon"]))
    target = next(f for f in items if f.osm_id == site["way"]["id"])
    poly = target.geom.simplify(0.15)
    tags = target.tags
    ctx = grounds.Context(items, cfg, terrain.flat_heightfield(-80, -80, 41, 41, 4, 4), box(-80, -80, 80, 80))
    h = float(tags["height"])

    def draw(details):
        return temples.decorate(
            tags["building"],
            poly,
            0,
            h - float(tags.get("roof:height", 0)),
            h,
            tags,
            np.ones(3),
            None,
            None,
            False,
            details,
            code.lower(),
            ctx,
        )

    p = draw(True)
    assert p.counts["surveyed_fronts"] == 1 and p.counts["portals"] == doors
    assert p.counts["temple_steps"] == steps and 0 < p.counts["court_pavers"] < 200
    assert p.counts.get("rose_windows", 0) == (2 if code == "CL" else 0)
    assert p.counts.get("temple_clocks", 0) == (1 if code == "GB" else 0)
    if code == "NZ":
        assert p.counts["court_cypresses"] >= 2 and p.counts["minarets"] == 1
    assert sum(m.triangle_count for m in (p.trim, p.solid, p.glass, p.metal)) < 8500
    low = draw(False)
    assert not low.counts.get("court_pavers") and not low.counts.get("temple_windows")
    assert low.towers == p.towers
    assert low.counts.get("minarets") == p.counts.get("minarets")


def test_forecourt_stops_at_obstacles_and_slopes():
    poly = box(-6, 0, 6, 15)
    row = temples.faces(poly, temples.bearing("S"), None)[0]
    cfg = rules.load_rules()
    tags = {"mapgen:steps": "4", "mapgen:forecourt": "court"}
    road = osm.Feature("road", LineString([(-12, -4), (12, -4)]), {"highway": "service", "width": "4"})
    neighbor = osm.Feature("building", box(-2, -1, 2, 0), {"building": "yes"})
    flat = terrain.flat_heightfield(-20, -20, 11, 11, 4, 4)
    p = iconic.Pieces()
    ctx = grounds.Context([road, neighbor], cfg, flat, box(-20, -20, 20, 20))
    rise, _ = grounds.approach(grounds.Wall(p, row, 0), poly, tags, [], ctx, True)
    assert rise == 0 and not p.counts.get("temple_steps")
    assert np.min(p.trim.arrays()[0][:, 1]) >= -2
    flat.heights[:] = np.linspace(-5, 5, 11)[:, None]
    ctx = grounds.Context([], cfg, flat, box(-20, -20, 20, 20))
    assert grounds.approach(grounds.Wall(iconic.Pieces(), row, 0), poly, tags, [], ctx, True)[0] == 0


def test_swapped_photo_is_rejected(tmp_path):
    spec = json.loads((ROOT / "GB-survey.json").read_text())
    spec["image"] = str(ROOT / "NZ-reference.jpg")
    path = tmp_path / "swapped.json"
    path.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="Different photograph"):
        survey.compile_rules(path, [], {})
