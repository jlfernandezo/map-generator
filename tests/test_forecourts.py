import json
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box

from mapgen import architecture, forecourts, iconic, layers, osm
from mapgen.geo import Projection
from mapgen.rules import apply_tags

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "forecourts"
AREA = box(-40, -40, 40, 40)


def record(feat):
    height, low = layers.building_heights(feat.tags, feat.osm_id, feat.geom.area)
    return dict(feat=feat, poly=feat.geom, height=height, min_height=low)


def draw(rec, detail=True):
    return forecourts.decorate(rec["fuel"], rec["poly"], rec["min_height"], rec["height"],
                                lambda x, y: 0, detail)


@pytest.mark.parametrize("code,source,height,pumps,pillars", [
    ("scl", "node", 5.5, 0, 2), ("lon", "area", 5.5, 0, 2),
    ("rio", "node", 5.46, 0, 0), ("uk", "node", 5.5, 6, 0),
])
def test_mapped_stations(code, source, height, pumps, pillars):
    data = json.loads((FIXTURES / f"{code}.json").read_text())
    if pillars:
        apply_tags(data, json.loads((FIXTURES / "photo" / f"{code}.json").read_text()))
    proj = Projection(data["lat"], data["lon"])
    recs = [record(f) for f in osm.parse_osm(data, proj) if f.kind == "building"]
    forecourts.associate(recs, data, proj, AREA)
    station, = [r for r in recs if "fuel" in r]
    assert station["fuel"].source == source
    assert station["height"] == height
    assert station["fuel"].height_source == ("tagged" if code == "rio" else "estimated")
    assert station["feat"].tags["building"] == "roof"
    mesh, low = draw(station), draw(station, False)
    assert mesh.counts.get("fuel_pumps", 0) == pumps
    assert mesh.counts.get("fuel_pillars_photo_estimated", 0) == pillars
    assert low.solid.triangle_count >= 10 * (pumps + pillars)
    assert low.solid.triangle_count < mesh.solid.triangle_count
    assert low.trim.empty and mesh.trim.triangle_count == 20 * pumps
    assert mesh.trim.triangle_count + mesh.solid.triangle_count <= 230
    if pumps:
        # The ten triangles of each body use twenty vertices, centred on its OSM point.
        xyz = mesh.solid.arrays()[0][-20*pumps:].reshape(pumps, 20, 3)
        for body, (pt, _) in zip(xyz, station["fuel"].fixtures):
            np.testing.assert_allclose((body.max(0)[:2] + body.min(0)[:2])/2, pt.coords[0], atol=1e-5)


def test_direct_no_synthetic_islands_or_shop_conversion():
    poly = box(-14, -10, 14, 10)
    tags = dict(building="roof", amenity="fuel", min_height="4.8", height="5.2", brand="Shell")
    rec = record(osm.Feature("building", poly, tags))
    store = record(osm.Feature("building", poly, {**tags, "building": "retail"}))
    forecourts.associate([rec, store], {}, Projection(0, 0), AREA)
    assert "fuel" not in store and architecture.classify(store["feat"].tags).kind != "fuel"
    assert rec["height"] == 5.2 and rec["min_height"] == 4.8
    assert rec["architecture"].kind == "fuel"
    assert draw(rec).counts["fuel_pumps_missing"] == 1
    assert draw(rec).solid.arrays()[0][:, 2].min() >= 4.79
    assert not iconic.civic("fuel", poly, 0, 6, (0, -25), lambda *_: True).counts


def test_reject_nearby_conflicting_or_unrelated_roofs():
    proj = Projection(0, 0)
    point = dict(type="node", lat=0, lon=0, tags=dict(amenity="fuel", brand="Shell"))
    for poly, extra, elements in [
        (box(1, 1, 12, 12), {}, [point]),
        (AREA, {}, [point, {**point, "tags": dict(amenity="fuel", brand="BP")}]),
        (AREA, {"railway": "platform"}, [point]),
        (AREA, {"shop": "convenience"}, [point]),
        (AREA, {"brand": "Copec"}, [point]),
    ]:
        rec = record(osm.Feature("building", poly, dict(building="roof", **extra)))
        forecourts.associate([rec], {"elements": elements}, proj, AREA)
        assert "fuel" not in rec


def test_evidence_precedence_and_mapped_totem():
    proj = Projection(0, 0)
    tags = {"building": "roof", "mapgen:fascia": "#ff0000", "mapgen:photo_pillars": "0,0"}
    rec = record(osm.Feature("building", box(-10, -10, 10, 10), tags))
    data = {"elements": [
        dict(type="way", geometry=[dict(zip(("lat", "lon"), proj.to_geo(x, y)))
                                   for x, y in AREA.exterior.coords], tags=dict(amenity="fuel", brand="Shell")),
        dict(type="node", lat=0, lon=0, tags=dict(man_made="pillar")),
        dict(type="node", lat=0, lon=.0002, tags=dict(advertising="totem", brand="Shell")),
        dict(type="node", lat=0, lon=-.0002, tags=dict(advertising="totem", brand="BP")),
    ]}
    forecourts.associate([rec], data, proj, AREA)
    mesh = draw(rec)
    assert mesh.counts["fuel_pillars"] == mesh.counts["fuel_signs"] == 1
    assert "fuel_pillars_photo_estimated" not in mesh.counts
    assert mesh.counts["fuel_colour_tagged"] == 1
    assert not list(forecourts._photo_pillars({"mapgen:photo_pillars": "bad;nan,0;2,3"}, proj, AREA))


def test_calibrations_reproduce_rules():
    from examples.forecourts.calibrate import rules

    observations = json.loads((FIXTURES / "photo/controls.json").read_text())
    for name, obs in observations.items():
        data = json.loads((FIXTURES / f"{name}.json").read_text())
        assert rules(data, obs) == json.loads((FIXTURES / "photo" / f"{name}.json").read_text())
        with pytest.raises(ValueError):
            rules(data, {**obs, "controls": obs["controls"][:3]})


def test_holes_clearance_and_compass():
    roof = box(-12, -10, 12, 10) - box(-2, -2, 2, 2)
    feat = osm.Feature("building", roof, dict(building="roof", amenity="fuel"))
    rec = record(feat)
    rec.update(height=6.4, min_height=6.)
    data = {"elements": [dict(type="node", lat=0, lon=0, tags=dict(man_made="fuel_pump"))]}
    forecourts.associate([rec], data, Projection(0, 0), AREA)
    assert rec["fuel"].fixtures == []
    assert rec["min_height"] == 6
    xyz, _, _, _, indices = draw(rec).solid.arrays()
    tris = xyz[indices.reshape(-1, 3)]
    area = np.abs(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])[:, 2]).sum() / 2
    assert area == pytest.approx(roof.area)
    np.testing.assert_allclose(forecourts._axis({"direction": "90"}, (1, 0)), (0, -1), atol=1e-6)
