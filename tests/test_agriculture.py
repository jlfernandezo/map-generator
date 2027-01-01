import json
from types import SimpleNamespace

import numpy as np
import pytest
import shapely as sh
from PIL import Image

from mapgen import agriculture as ag
from mapgen.geo import Projection
from mapgen.gltf import bake_instances
from mapgen.osm import Feature, parse_osm
from mapgen.terrain import HeightField


def build(tags, *, excluded=(), extra=(), visual=None, date=None, lat=45, field=None, trunk_xy=()):
    mats = {}
    nodes = []

    def material(name, **kwargs):
        mats[name] = kwargs
        return name

    x, y = np.meshgrid(np.arange(11), np.arange(11))
    hf = HeightField(0, 0, 4, 4, 0.05 * x * y)
    area = sh.box(0, 0, 40, 40)
    f = Feature("building" if "building" in tags else "ground", field if field is not None else area, tags, 1)
    house = ag.greenhouse(f)
    report = ag.build(
        nodes,
        material,
        [] if house else [f],
        [f] if house else [],
        [f, *extra],
        excluded,
        area,
        hf,
        lat,
        date,
        visual,
        True,
        trunk_xy,
    )
    return SimpleNamespace(nodes=nodes, mats=mats, report=report, hf=hf)


def projected(mesh):
    pos, _, _, _, idx = mesh.arrays()
    return sh.union_all(sh.polygons(pos[idx.reshape(-1, 3), :2]))


def test_field_clipping_slope_and_exclusions():
    hole = sh.box(14, 14, 18, 18)
    parcel = sh.box(1, 1, 39, 39).difference(hole)
    rail = Feature("rail", sh.LineString([(0, 8), (40, 8)]))
    wet = Feature("waterway", sh.LineString([(27, 0), (27, 40)]), {"width": "4"})
    house = Feature("building", sh.box(8, 26, 15, 35))
    road = sh.box(0, 20, 40, 23)
    expected = parcel.difference(sh.union_all([rail.geom.buffer(3), wet.geom.buffer(2), house.geom, road]))
    result = build({"landuse": "orchard"}, field=parcel, excluded=[road], extra=[rail, wet, house])
    ground = result.nodes[0].primitives[0][0]
    assert projected(ground).symmetric_difference(expected).area < 0.001
    pos = ground.arrays()[0]
    assert np.allclose(pos[:, 2], result.hf.sample(*pos[:, :2].T) + 0.046)
    assert result.report[0]["area_m2"] == pytest.approx(expected.area)
    assert result.report[0]["instances"] > 0
    for node in result.nodes[1:]:
        assert projected(bake_instances(node.primitives[0][0], node.instances)).difference(expected).area < 0.001


@pytest.mark.parametrize(
    "tags,kind",
    [
        ({"landuse": "farmland"}, "farmland"),
        ({"landuse": "farmland", "crop": "maize"}, "rows"),
        ({"landuse": "farmland", "surface": "ploughed"}, "ploughed"),
        ({"landuse": "vineyard"}, "vineyard"),
        ({"landuse": "meadow"}, "meadow"),
        ({"landuse": "greenhouse_horticulture"}, "greenhouse_horticulture"),
    ],
)
def test_evidence_and_low_lod(tags, kind):
    result = build(tags)
    row = result.report[0]
    assert row["kind"] == kind
    assert row.get("crop") == tags.get("crop")
    assert all(m["normal_image"] and m["orm_image"] for name, m in result.mats.items() if name.startswith("Parcel_"))
    assert not any(n.name.startswith("Greenhouses") for n in result.nodes)
    if kind in ("rows", "ploughed"):
        assert row["ridge_segments"] > 0
    if kind == "vineyard":
        assert row["row_length_m"] > 0 and row["row_segments"] > 0
    if kind == "rows":
        assert row["instances"] > 0
    assert len(build(tags, visual="low").nodes) == 1


def test_protected_landuse_parses_without_building():
    data = {
        "elements": [
            {
                "type": "way",
                "tags": {"landuse": "greenhouse_horticulture"},
                "geometry": [{"lat": x, "lon": y} for x, y in sh.box(0, 0, 0.001, 0.001).exterior.coords],
            }
        ]
    }
    assert parse_osm(data, Projection(0, 0))[0].kind == "ground"


def test_tunnel_clipped_and_translucent():
    g = sh.Polygon([(1, 1), (37, 5), (30, 37), (1, 30)]).difference(sh.box(8, 9, 15, 19))
    result = build({"building": "polytunnel", "row_direction": "35", "height": "4.5", "material": "glass"}, field=g)
    assert result.report[0]["roof"] == "round"
    assert result.report[0]["height_m"] == 4.5
    assert result.report[0]["bearing_deg"] == 35
    assert result.mats["Cover_glass"]["color"][-1] < 1
    assert "GreenhouseFrames" in result.mats
    panel = result.nodes[0].primitives[0][0]
    assert projected(panel).symmetric_difference(g).area < 0.001


def test_season_needs_date_and_respects_hemisphere():
    def tint(lat, date):
        return build({"landuse": "meadow"}, lat=lat, date=date).nodes[0].primitives[0][0].arrays()[3][0]

    assert np.array_equal(tint(45, None), tint(-45, None))
    assert not np.array_equal(tint(45, "2025-07-01"), tint(-45, "2025-07-01"))


def test_local_geojson_license_and_orthophoto(tmp_path):
    path = tmp_path / "parcels.json"
    data = {
        "type": "FeatureCollection",
        "features": [
            {"properties": {"landuse": "meadow"}, "geometry": sh.geometry.mapping(sh.box(0, 0, 0.001, 0.001))}
        ],
        "source": "test",
        "license": "CC0-1.0",
        "ortho": {"file": "photo.jpg", "bbox": [0, 0, 0.001, 0.001], "source": "test", "license": "CC-BY-NC"},
    }
    args = path, Projection(0, 0), sh.box(0, 0, 120, 120)
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        ag.read(*args)
    data["ortho"]["license"] = "CC-BY-4.0"
    path.write_text(json.dumps(data))
    Image.new("RGB", (40, 40), (90, 100, 80)).save(tmp_path / "photo.jpg")
    (f,) = ag.read(*args)
    assert np.allclose(f.tags["_rgb"], [90, 100, 80], atol=2)
    assert f.tags["_ortho"] == "test (CC-BY-4.0)"


def test_orthophoto_pattern_requires_repeated_contrast():
    poly = sh.box(0, 0, 100, 80)
    rgb = np.full((320, 400, 3), 120.0)
    args = (0, 0, 100, 80), ag.axes(poly, {})
    assert ag._roof_pattern(poly, rgb, *args) is None
    rgb += 35 * np.cos(np.arange(400) * np.pi / 8)[None, :, None]
    spacing, bearing = ag._roof_pattern(poly, rgb, *args)
    assert spacing == pytest.approx(4, abs=0.15)
    assert bearing % 180 == pytest.approx(0, abs=0.01)


def test_invalid_orientation_and_flat_roof():
    assert ag._bearing({"row_direction": "Inf"}) is None
    assert ag._bearing({"row_direction": "SE"}) is None
    result = build({"building": "greenhouse", "roof:shape": "flat", "roof:direction": "90"})
    assert result.report[0]["roof"] == "flat"
    assert result.report[0]["bearing_deg"] == 0


@pytest.mark.parametrize("degrees", [4, 38, 147])
def test_oblique_canopy_pattern_and_no_signal(degrees):
    y, x = np.mgrid[:384, :384]
    theta = np.radians(degrees)
    signal = np.cos((x * np.cos(theta) + y * np.sin(theta)) * 2 * np.pi / 13)
    rgb = np.repeat((120 + 36 * signal)[:, :, None], 3, axis=2)
    bounds = (0, 0, 76.8, 76.8)
    g = sh.box(*bounds).difference(sh.box(10, 10, 22, 30))
    period, bearing = ag._row_pattern(g, rgb, bounds, "vineyard")
    assert abs(bearing - degrees) < 1
    assert abs(period - 2.6) < 0.06
    assert ag._row_pattern(g, rgb, bounds, "farmland") is None
    assert ag._row_pattern(g, np.full_like(rgb, 130), bounds, "vineyard") is None
    t = {"landuse": "vineyard", "row_direction": 90, "row_spacing": 2}
    ag._observe(t, g, rgb, bounds)
    assert t["row_direction"] == 90 and t["row_spacing"] == 2


def test_vines_follow_holes_and_mesh_channels_agree():
    g = sh.box(1, 0, 39, 39).difference(sh.box(17, 10, 30, 24))
    result = build({"landuse": "vineyard", "row_direction": "34"}, field=g)
    for mesh, mat in result.nodes[0].primitives:
        pos, normals, uv, col, idx = mesh.arrays()
        assert len(pos) == len(uv) == len(normals) == len(col)
        assert idx.max() < len(pos)
        assert projected(mesh).difference(g).area < 0.001


def test_greenhouse_glass_and_plastic_are_distinct():
    glass = build({"building": "greenhouse", "roof:material": "glass", "roof:ventilation": "yes"})
    film = build({"building": "greenhouse", "roof:material": "plastic"})
    g = glass.mats["Cover_glass"]
    f = film.mats["Cover_film"]
    assert g["color"][3] < f["color"][3]
    assert g["orm_image"] != f["orm_image"]
    assert not f["double_sided"] and not g["double_sided"]
    assert glass.nodes[0].primitives[-1][0].triangle_count > film.nodes[0].primitives[-1][0].triangle_count


def test_double_edge_signal_does_not_double_row_density():
    phase = np.arange(256) * 2 * np.pi / 16
    line = 122 + 34 * np.cos(2 * phase) + 38 * np.cos(phase)
    rgb = np.broadcast_to(line[None, :, None], (256, 256, 3))
    bbox = (0, 0, 40, 40)
    period, bearing = ag._row_pattern(sh.box(*bbox), rgb, bbox, "vineyard")
    assert period == pytest.approx(2.5)
    assert bearing == pytest.approx(0.0)


def test_tone_is_not_a_material(tmp_path):
    photo = np.full((112, 112, 3), 245, dtype=np.uint8)
    photo[:, :56] = [100, 125, 110]
    Image.fromarray(photo).save(tmp_path / "photo.png")
    data = {
        "source": "test",
        "license": "CC0-1.0",
        "features": [],
        "ortho": {
            "source": "survey",
            "license": "CC0-1.0",
            "year": 2025,
            "file": "photo.png",
            "bbox": [0, 0, 0.001, 0.001],
        },
    }
    path = tmp_path / "test.json"
    path.write_text(json.dumps(data))
    houses = [Feature("building", sh.box(x, 60, x + 40, 105), {"building": "greenhouse"}, x) for x in (5, 65)]
    houses[1].tags.update({"roof:material": "glass", "building:material": "plastic"})
    ag.read(path, Projection(0, 0), sh.box(0, 0, 112, 112), houses)
    west, east = [build(h.tags).report[0] for h in houses]
    assert west["roof_rgb"] == [100, 125, 110] and west["cover_style"] == "unknown"
    assert east["roof_rgb"] == [245] * 3 and east["cover_style"] == "glass"
    assert east["ortho_year"] == 2025 and east["screen"] == "unknown"
    assert ag._roof_tone(sh.box(0, 0, 112, 112), photo, (0, 0, 112, 112)) is None
    assert ag._roof_tone(sh.box(0, 0, 112, 112), photo, (0, 0, 40, 112)) is None


def test_orchard_reserves_existing_trunks_and_overflow_rows():
    t = {"landuse": "orchard", "row_spacing": "0.5"}
    result = build(t, trunk_xy=np.array([[20, 20]]))
    row = result.report[0]
    assert row["reserved_trunks"] == 1 and row["row_segments"] > 0
    assert row["instances"] == 0
    foliage = projected(result.nodes[0].primitives[-1][0])
    assert foliage.distance(sh.Point(20, 20)) > 0.95
    assert all(foliage.intersects(sh.box(x, y, x + 4, y + 4)) for x in (1, 35) for y in (1, 35))


def test_orchard_spacing_survives_instance_jitter():
    t = {"landuse": "orchard", "row_spacing": "3"}
    result = build(t, trunk_xy=np.array([[20, 20]]))
    centres = np.vstack([n.instances[:, :2] for n in result.nodes if n.name.startswith("Crop_orchard")])
    assert len(centres) == result.report[0]["instances"]
    assert np.min(np.linalg.norm(centres - [20, 20], axis=1)) >= 3
