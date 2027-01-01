import json
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box

from mapgen import architecture, forecourts, fuel_site, iconic, layers, osm
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder
from mapgen.rules import apply_tags, load_rules
from mapgen.scene import Options

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "forecourts"
AREA = box(-40, -40, 40, 40)


def record(feat):
    height, low = layers.building_heights(feat.tags, feat.osm_id, feat.geom.area)
    return {"feat": feat, "poly": feat.geom, "height": height, "min_height": low}


def draw(rec, detail=True):
    if "fuel_site" not in rec:
        fuel_site.prepare([rec], [], {}, Projection(0, 0), AREA, load_rules())
    return fuel_site.render(
        rec,
        layers.FlatField(0),
        rec["min_height"],
        rec["height"],
        MeshBuilder(),
        MeshBuilder(),
        fuel_site.Lettering([rec]),
        Options(0, 0, facade_details=detail),
    )


@pytest.mark.parametrize(
    "code,source,height,pumps,pillars",
    [
        ("scl", "node", 5.5, 0, 2),
        ("lon", "area", 5.5, 0, 3),
        ("rio", "node", 5.46, 0, 0),
        ("uk", "node", 5.5, 6, 0),
    ],
)
def test_mapped_stations(code, source, height, pumps, pillars):
    data = json.loads((FIXTURES / "context" / f"{code}.json").read_text())
    if pillars or code == "uk":
        apply_tags(data, json.loads((FIXTURES / "photo" / f"{code}.json").read_text()))
    proj = Projection(data["lat"], data["lon"])
    recs = [record(f) for f in osm.parse_osm(data, proj) if f.kind == "building"]
    forecourts.associate(recs, data, proj, AREA)
    fuel_site.prepare(
        recs, osm.parse_osm(data, proj), data, proj, box(-95, -95, 95, 95), load_rules(), mode="illustrative"
    )
    (station,) = [r for r in recs if "fuel" in r]
    plan = station["fuel_site"]
    assert plan.apron.area > 100
    assert plan.apron.intersection(plan.road).area < 1
    assert plan.apron.intersection(plan.green).area < 1
    assert bool(plan.shop) == (code != "rio")
    assert bool(plan.signs) == (code == "scl")
    assert station["fuel"].source == source
    assert station["height"] == height
    assert station["fuel"].height_source == ("tagged" if code == "rio" else "estimated")
    assert station["feat"].tags["building"] == "roof"
    mesh, low = draw(station), draw(station, False)
    assert mesh.counts.get("fuel_pumps_mapped", 0) == pumps
    assert mesh.counts["fuel_pumps"] == pumps + mesh.counts.get("fuel_pumps_estimated", 0)
    assert mesh.counts.get("fuel_pillars_photo_estimated", 0) == pillars
    assert low.solid.triangle_count >= 10 * (pumps + pillars)
    assert low.solid.triangle_count < mesh.solid.triangle_count
    assert low.trim.triangle_count < mesh.trim.triangle_count
    assert mesh.trim.triangle_count + mesh.solid.triangle_count < 6000
    if pillars:
        assert mesh.counts["fuel_fascia_photo_estimated"] == 1
    if pumps:
        expected = [
            proj.to_local(e["lat"], e["lon"])
            for e in data["elements"]
            if e.get("tags", {}).get("man_made") == "fuel_pump"
        ]
        np.testing.assert_allclose([xy for xy, _ in plan.pumps], expected)
        assert mesh.counts["fuel_pillars_estimated"] == 3
        assert mesh.counts["fuel_arrows_estimated"] > 0


def test_direct_no_synthetic_islands_or_shop_conversion():
    poly = box(-14, -10, 14, 10)
    tags = {"building": "roof", "amenity": "fuel", "min_height": "4.8", "height": "5.2", "brand": "Shell"}
    rec = record(osm.Feature("building", poly, tags))
    store = record(osm.Feature("building", poly, {**tags, "building": "retail"}))
    forecourts.associate([rec, store], {}, Projection(0, 0), AREA)
    assert "fuel" not in store and architecture.classify(store["feat"].tags).kind != "fuel"
    assert rec["height"] == 5.2 and rec["min_height"] == 4.8
    assert rec["architecture"].kind == "fuel"
    assert draw(rec).counts["fuel_pumps_missing"] == 1
    assert forecourts.shell(rec["fuel"], poly, 4.8, 5.2).solid.arrays()[0][:, 2].min() >= 4.79
    assert not iconic.civic("fuel", poly, 0, 6, (0, -25), lambda *_: True).counts


def test_reject_nearby_conflicting_or_unrelated_roofs():
    proj = Projection(0, 0)
    point = {"type": "node", "lat": 0, "lon": 0, "tags": {"amenity": "fuel", "brand": "Shell"}}
    for poly, extra, elements in [
        (box(1, 1, 12, 12), {}, [point]),
        (AREA, {}, [point, {**point, "tags": {"amenity": "fuel", "brand": "BP"}}]),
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
    data = {
        "elements": [
            {
                "type": "way",
                "geometry": [dict(zip(("lat", "lon"), proj.to_geo(x, y))) for x, y in AREA.exterior.coords],
                "tags": {"amenity": "fuel", "brand": "Shell"},
            },
            {"type": "node", "lat": 0, "lon": 0, "tags": {"man_made": "pillar"}},
            {"type": "node", "lat": 0, "lon": 0.0002, "tags": {"advertising": "totem", "brand": "Shell"}},
            {"type": "node", "lat": 0, "lon": -0.0002, "tags": {"advertising": "totem", "brand": "BP"}},
        ]
    }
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
        data = json.loads((FIXTURES / "context" / f"{name}.json").read_text())
        assert rules(data, obs) == json.loads((FIXTURES / "photo" / f"{name}.json").read_text())
        with pytest.raises(ValueError):
            rules(data, {**obs, "controls": obs["controls"][:3]})


def test_holes_clearance_and_compass():
    roof = box(-12, -10, 12, 10) - box(-2, -2, 2, 2)
    feat = osm.Feature("building", roof, {"building": "roof", "amenity": "fuel"})
    rec = record(feat)
    rec.update(height=6.4, min_height=6.0)
    data = {"elements": [{"type": "node", "lat": 0, "lon": 0, "tags": {"man_made": "fuel_pump"}}]}
    forecourts.associate([rec], data, Projection(0, 0), AREA)
    assert rec["fuel"].fixtures == []
    assert rec["min_height"] == 6
    xyz, _, _, _, indices = forecourts.shell(rec["fuel"], roof, 6, 6.4).solid.arrays()
    tris = xyz[indices.reshape(-1, 3)]
    area = np.abs(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])[:, 2]).sum() / 2
    assert area == pytest.approx(roof.area)
    np.testing.assert_allclose(forecourts._axis({"direction": "90"}, (1, 0)), (0, -1), atol=1e-6)


def test_shared_parcel_and_interurban_spacing():
    proj = Projection(0, 0)
    parcel = {
        "type": "way",
        "geometry": [dict(zip(("lat", "lon"), proj.to_geo(x, y))) for x, y in AREA.exterior.coords],
        "tags": {"amenity": "fuel", "hgv": "yes"},
    }
    recs = [record(osm.Feature("building", box(-18, y, 18, y + 10), {"building": "roof"})) for y in (-20, 10)]
    data = {"elements": [parcel]}
    forecourts.associate(recs, data, proj, AREA)
    fuel_site.prepare(recs, [], data, proj, AREA, load_rules())
    a, b = [r["fuel_site"] for r in recs]
    assert a.rural and b.rural
    assert a.apron.area == pytest.approx(AREA.area)
    assert b.apron.is_empty
    assert not a.pumps and not b.pumps  # no access or support anchors
    a.road = box(-30, -35, 30, -32)
    a.mode = "illustrative"
    fuel_site._equipment(a, recs[0]["fuel"])
    assert len(a.columns) == 3
    assert fuel_site._dimension({"mapgen:screen_low": "1.15"}, "screen_low", 1.12) == pytest.approx(1.01)


def test_geotagged_views_require_two_cameras_and_clear_line_of_sight():
    import shapely

    from mapgen import fuel_evidence, photos

    roof = box(-10, 10, 10, 20)
    rec = record(
        osm.Feature("building", roof, {"building": "roof", "amenity": "fuel", "height": "5.5", "min_height": "4.8"})
    )
    forecourts.associate([rec], {}, Projection(0, 0), AREA)
    fuel_site.prepare([rec], [], {}, Projection(0, 0), AREA, load_rules())
    image = np.zeros((600, 1000, 3), dtype=np.uint8)
    image[135:155] = (245, 180, 20)
    image[155:170] = (195, 25, 20)
    cameras = [photos.Photo("test", str(i), x, 0, 0, 90, "") for i, x in enumerate((-3, 3))]
    visible = fuel_evidence.collectors([rec])
    for cam in cameras:
        blocked = [roof, box(-10, 2, 10, 4)]
        photos.sample_photo(cam, image, blocked, [5.5, 8], shapely.STRtree(blocked), visible=visible)
    assert not visible[0].views
    for cam in cameras:
        photos.sample_photo(cam, image, [roof], [5.5], shapely.STRtree([roof]), visible=visible)
        visible[0].apply()
        if cam is cameras[0]:
            assert "fuel_views" not in rec
    assert fuel_evidence.report(rec)["fascia"] == "street_consensus"
    assert len(forecourts._profile(rec["fuel"].tags)[2]) == 2
    assert not fuel_evidence.collectors([rec])


def test_pump_proves_use_without_stealing_nearby_brand():
    rec = record(osm.Feature("building", box(-6, -6, 6, 6), {"building": "roof"}))
    data = {
        "elements": [
            {"type": "node", "lat": 0, "lon": 0, "tags": {"man_made": "fuel_pump", "amenity": "vending_machine"}},
            {"type": "node", "lat": 0, "lon": 0.00014, "tags": {"amenity": "fuel", "brand": "Other"}},
        ]
    }
    forecourts.associate([rec], data, Projection(0, 0), AREA)
    assert rec["fuel"].source == "equipment"
    assert not forecourts._brand(rec["fuel"].tags)
    assert draw(rec).counts["fuel_pumps_mapped"] == 1


def test_independent_masked_surveys():
    from examples.forecourts.validate import evaluate

    for path in (FIXTURES / "holdout").glob("*.json"):
        blind = evaluate(path)
        assert set(blind["confidence"]) <= {"low"}
        full = evaluate(path, False)
        assert full["exact"] == full["covered"]
        assert full["exact"] + full["standalone_exact"] == full["survey"]
        assert not blind["standalone_exact"]
        assert blind["predicted"] == 0
        assert full["unmatched_predictions"] == full["unmatched_references"] == 0
        assert full["survey"] >= full["covered"] >= blind["covered"]


def test_multiview_geometry_needs_distinct_views_and_respects_tags():
    from mapgen import fuel_evidence

    roof = box(-15, -5, 15, 5)
    rec = record(osm.Feature("building", roof, {"building": "roof", "amenity": "fuel"}))
    forecourts.associate([rec], {}, Projection(0, 0), AREA)
    reader = fuel_evidence.Strip(rec)
    z = fuel_evidence.LEVELS
    scan = np.repeat(np.where(z < 5.2, 48, np.where(z < 6.1, 120, 210))[:, None], 3, axis=1)
    for index in range(2):
        reader.scans[(0, "source", str(index), index * 4, 0)] = [scan] * 15
    assert not reader.dimensions()
    reader.scans[(0, "source", "third", 8, 0)] = [scan] * 15
    rec["feat"].tags["height"] = "5.5"
    assert not reader.dimensions()
    del rec["feat"].tags["height"]
    assert reader.dimensions()
    assert rec["height"] == pytest.approx(6.1, abs=0.12)
    assert rec["min_height"] == pytest.approx(5.2, abs=0.12)
    assert rec["fuel"].height_source == "multiview_estimated"
    assert fuel_evidence.boundary_pair(np.ones((25, len(z), 3))) is None


def test_detached_equipment_preserves_position_and_skips_buildings():
    proj = Projection(0, 0)
    points = [
        {"type": "node", "id": i, "lat": 0, "lon": x, "tags": {"man_made": "fuel_pump"}}
        for i, x in enumerate([0, 0.0002, 0.001])
    ]
    rec = record(osm.Feature("building", box(-5, -5, 5, 5), {"building": "retail"}))
    items = fuel_site.detached([rec], {"elements": points}, proj, AREA)
    assert len(items) == 1 and items[0][0] == 1
    np.testing.assert_allclose(items[0][1], proj.to_local(0, 0.0002))
    assert not fuel_site.standalone_mesh(items, layers.FlatField(0), True).solid.empty


def test_registry_store_is_inferred_without_identity_or_local_rules():
    data = json.loads((FIXTURES / "context/eni.json").read_text())
    proj = Projection(data["lat"], data["lon"])
    features = osm.parse_osm(data, proj)
    recs = [record(f) for f in features if f.kind == "building"]
    forecourts.associate(recs, data, proj, AREA)
    fuel_site.prepare(recs, features, data, proj, AREA, load_rules())
    (plan,) = [r["fuel_site"] for r in recs if "fuel_site" in r]
    assert plan.estimated["fuel_shop_registry_estimated"] == 1
    assert plan.shop[0].area > 200 and not plan.shop[1].get("name")
    assert not plan.shop[2]


def test_one_to_one_assignment_and_nonpanoramic_rejection():
    import shapely
    from shapely.geometry import Point

    from examples.forecourts.validate import matches
    from mapgen import photos

    assert matches([Point(0, 0), Point(1, 0)], [Point(0.3, 0)], 2) == 1
    assert matches([Point(0, 0), Point(1, 0)], [Point(0.3, 0), Point(-1.5, 0)], 2) == 2
    photo = photos.Photo("panoramax", "a", 0, 0, 0, 360, "")
    polys = [box(-12, 8, 12, 14)]
    assert not photos.sample_photo(photo, np.zeros((300, 500, 3)), polys, [5.5], shapely.STRtree(polys))


def test_shop_colour_requires_multiple_views_and_mapped_wall():
    from mapgen import fuel_evidence, photos

    data = json.loads((FIXTURES / "context/eni.json").read_text())
    proj = Projection(data["lat"], data["lon"])
    features = osm.parse_osm(data, proj)
    recs = [record(f) for f in features if f.kind == "building"]
    forecourts.associate(recs, data, proj, AREA)
    fuel_site.prepare(recs, features, data, proj, AREA, load_rules())
    (rec,) = [r for r in recs if "fuel_site" in r]
    plan = rec["fuel_site"]
    reader = fuel_evidence.Strip(rec)
    frame = np.full((720, 1440, 3), [65, 47, 44], dtype=np.uint8)
    for i, x in enumerate([-7, 0, 7]):
        photo = photos.Photo("test", str(i), x, -16, 0, 360, "")
        chip = fuel_evidence.shop_band(plan, photo, frame)
        assert chip is not None
        reader.shop_samples[photo.source, photo.id, x, -16] = np.median(chip, axis=(0, 1))
        reader.apply()
        if i < 2:
            assert not plan.shop_colour
    assert plan.shop_colour == "#412f2c"
    assert fuel_evidence.report(rec)["pump_count"] is None
    assert not plan.pumps
    assert not draw(rec).counts.get("fuel_bays_estimated")
    plan.shop = (*plan.shop[:2], True)
    assert fuel_evidence.shop_band(plan, photo, frame) is None
