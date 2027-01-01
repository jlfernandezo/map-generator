import json
from types import SimpleNamespace

import numpy as np
import pytest
import shapely

from mapgen import citymodel as cm
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder

XYZ = np.array([(0, 0, 0), (10, 0, 0), (10, 8, 0), (0, 8, 0), (0, 0, 4), (10, 0, 4),
                (10, 8, 4), (0, 8, 4), (0, 4, 6), (10, 4, 6)], float) - [0, 0, 3]
RINGS = [[0, 3, 2, 1], [0, 1, 5, 4], [1, 2, 6, 9, 5], [2, 3, 7, 6], [3, 0, 4, 8, 7],
         [4, 5, 9, 8], [8, 9, 6, 7]]
KINDS = ["GroundSurface"] + ["WallSurface"] * 4 + ["RoofSurface"] * 2
AREA = shapely.box(-20, -20, 20, 20)
FLAT = SimpleNamespace(sample=lambda x, y: x * 0)


def block(rings=RINGS, xyz=XYZ):
    return cm._solid("a", "2", [(k, [xyz[r]]) for k, r in zip(KINDS, rings)], lambda p: p, AREA)


def record(**tags):
    p = shapely.box(0, 0, 10, 8)
    return dict(poly=p, feat=SimpleNamespace(geom=p, osm_id=1, kind="building", tags=tags), height=9, min_height=0)


def test_gable():
    b = block()
    assert (b.height, b.volume, b.ground) == (6, 400, -3)
    walls, roofs = MeshBuilder(), MeshBuilder()
    cm.emit(b, 2, walls, roofs, [1, 1, 1])
    assert roofs.triangle_count == 4 and walls.triangle_count == 12
    assert walls.arrays()[0][:, 2].min() == 2
    assert set(roofs.arrays()[0][:, 2]) == {6, 8}
    assert np.all(roofs.arrays()[1][:, 2] > 0)


def test_invalid_geometry(monkeypatch):
    with pytest.raises(ValueError, match="open_or_nonmanifold"):
        block(RINGS[:-1])
    with pytest.raises(ValueError, match="invalid_volume"):
        block([r[::-1] for r in RINGS])
    with pytest.raises(ValueError, match="invalid_ground_level"):
        block(xyz=XYZ * [1, 1, -1])
    monkeypatch.setattr(cm, "MAX_TRIANGLES", 15)
    with pytest.raises(ValueError, match="triangle_budget"):
        block()


@pytest.mark.parametrize("reason", ["scene_budget", "ambiguous", "height_conflict", "terrain_variation", "protected_or_clipped"])
def test_abstain(monkeypatch, reason):
    records = [record()]
    hf = FLAT
    report = {"objects": []}
    if reason == "scene_budget":
        monkeypatch.setattr(cm, "SCENE_BUDGET", 15)
    if reason == "ambiguous":
        records.append(record())
    if reason == "height_conflict":
        records = [record(height="12")]
    if reason == "terrain_variation":
        hf = SimpleNamespace(sample=lambda x, y: x * .06)
    if reason == "protected_or_clipped":
        records[0]["min_height"] = 1
    assert not cm.match([block()], records, AREA, hf, report)
    assert report["objects"][0]["reason"] == reason
    assert records[0]["height"] == 9


@pytest.mark.parametrize("crs", ["EPSG:4326", "EPSG:2263"])
def test_reject_degrees_and_feet(crs):
    pytest.importorskip("pyproj")
    with pytest.raises(ValueError, match="metric_projected"):
        cm._projection(crs, Projection(0, 9))


@pytest.mark.parametrize("ext", ["json", "gml"])
def test_read_and_match(tmp_path, ext):
    pytest.importorskip("pyproj")
    path = tmp_path / ("block." + ext)
    spec = tmp_path / "manifest.json"
    params = dict(file=path.name, url="https://example.org", source="test")
    spec.write_text(json.dumps(params))
    args = (spec, [record()], Projection(0, 9), AREA, FLAT)
    assert cm.load(*args)[1]["error"] == "missing_provenance"
    spec.write_text(json.dumps(dict(params, license="CC0-1.0")))
    if ext == "json":
        geom = dict(type="Solid", lod="2.2", boundaries=[[[r] for r in RINGS]],
                    semantics=dict(surfaces=[dict(type=k) for k in KINDS], values=[list(range(7))]))
        path.write_text(json.dumps(dict(type="CityJSON", metadata=dict(referenceSystem="EPSG:25832"),
                                        vertices=(XYZ * 10).astype(int).tolist(),
                                        transform=dict(scale=[.1]*3, translate=[500000, 0, 0]),
                                        CityObjects={"a": dict(type="Building", geometry=[geom])})))
    else:
        pytest.importorskip("defusedxml")
        rows = ['<CityModel xmlns:gml="http://www.opengis.net/gml"><Envelope srsName="EPSG:25832"/><Building gml:id="a">']
        for kind, ring in zip(KINDS, RINGS):
            coords = " ".join(map(str, (XYZ[ring + ring[:1]] + [500000, 0, 0]).ravel()))
            rows.append(f"<{kind}><lod2MultiSurface><Polygon><exterior><LinearRing><posList>{coords}</posList>"
                        f"</LinearRing></exterior></Polygon></lod2MultiSurface></{kind}>")
        path.write_text("".join(rows) + "</Building></CityModel>")
    solids, report = cm.load(*args)
    assert report["matched"] == 1, report
    assert report["objects"][0]["iou"] > .98
    assert solids[0].height == 6 and abs(solids[0].volume - 400) < 5


def test_facade_uvs_keep_ground_and_party_walls_plain():
    solid = block()
    original = solid.triangles.copy()
    walls, roofs, facade = MeshBuilder(), MeshBuilder(), MeshBuilder()
    textured = cm.emit(solid, 3, walls, roofs, [1, 1, 1], facade=facade, module=(3, 3),
                       blind=lambda a, b: a[1] == b[1] == 0)
    assert textured == facade.triangle_count == 8
    assert walls.triangle_count == 4  # floor and south wall
    assert roofs.triangle_count == 4
    pos, normals, uv, _, _ = facade.arrays()
    assert np.allclose(normals[:, 2], 0)
    assert np.allclose(uv[:, 1], -(pos[:, 2] - 3) / (3 * cm.layers.FACADE_FLOORS))
    assert np.ptp(uv[:, 0]) > 0
    assert np.array_equal(original, solid.triangles)


def test_solid_has_precedence_over_unconnected_thematic_surfaces(tmp_path):
    pytest.importorskip("defusedxml")
    path = tmp_path / "solid.gml"
    polygons = []
    for ring in RINGS:
        coords = " ".join(map(str, XYZ[ring + ring[:1]].ravel()))
        polygons.append(f"<surfaceMember><Polygon><exterior><LinearRing><posList>{coords}</posList>"
                        "</LinearRing></exterior></Polygon></surfaceMember>")
    path.write_text('<CityModel xmlns:gml="http://www.opengis.net/gml"><Envelope srsName="EPSG:25832"/>'
                    '<Building gml:id="g"><lod2Solid><Solid><exterior><CompositeSurface>' + "".join(polygons)
                    + '</CompositeSurface></exterior></Solid></lod2Solid><RoofSurface><lod2MultiSurface>'
                    + polygons[0] + '</lod2MultiSurface></RoofSurface></Building></CityModel>')
    key, lod, faces = next(cm._citygml(path, {}))
    obj = cm._solid(key, lod, faces, lambda x: x, AREA)
    assert obj.volume == 400 and obj.wall.sum() == 10 and obj.roof.sum() == 4


def test_dtm_cut_closes_base_preserves_gable_and_signed_volume():
    pytest.importorskip("manifold3d")
    from mapgen.cityterrain import cut

    src = block()
    shell = cut(src, -1)
    assert (shell.ground, shell.height) == (-1, 4)
    assert shell.volume == pytest.approx(240)
    assert src.volume == 400
    assert shell.triangles[:, :, 2].min() == 0
    assert set(shell.triangles[shell.roof, :, 2].ravel()) == {2, 4}
    assert np.all(shell.triangles[~(shell.roof | shell.wall), :, 2] == 0)
    a, b, c = shell.triangles.transpose(1, 0, 2)
    assert np.sum(a * np.cross(b, c)) / 6 == pytest.approx(240)
    with pytest.raises(ValueError, match="terrain_outside_walls"):
        cut(src, 1)
    with pytest.raises(ValueError, match="invalid_manifold"):
        from dataclasses import replace
        cut(replace(src, triangles=src.triangles[:-1], roof=src.roof[:-1]), -1)


def test_dtm_grid_rejects_datum_partial_and_missing_data(tmp_path):
    pytest.importorskip("pyproj")
    from PIL import Image, TiffImagePlugin
    from mapgen.cityterrain import Terrain

    path = tmp_path / "ground.tif"
    tags = TiffImagePlugin.ImageFileDirectory_v2()
    tags[33550] = (1., 1., 0.)
    tags[33922] = (0., 0., 0., 499980., 20., 0.)
    tags[34735] = (1, 1, 0, 4, 1025, 0, 1, 1, 3072, 0, 1, 25832, 3076, 0, 1, 9001, 4096, 0, 1, 7837)
    Image.fromarray(np.full((40, 40), 10, np.float32)).save(path, tiffinfo=tags)
    proj = Projection(0, 9)
    with pytest.raises(ValueError, match="vertical_crs_mismatch"):
        Terrain(path, proj, 25832, 5728)
    with pytest.raises(ValueError, match="unsupported_terrain_grid"):
        Terrain(path, proj, 25833, 7837)
    adv = "urn:adv:crs:ETRS89_UTM32*DE_DHHN2016_NH"
    assert Terrain(path, proj, adv, 7837).level(block().footprint) == 10
    with pytest.raises(ValueError, match="vertical_crs_mismatch"):
        Terrain(path, proj, adv, 5728)
    terrain = Terrain(path, proj, 25832, 7837)
    assert terrain.level(block().footprint) == 10
    with pytest.raises(ValueError, match="incomplete_terrain"):
        terrain.level(AREA)
    terrain.z[:] = np.nan
    with pytest.raises(ValueError, match="incomplete_terrain"):
        terrain.level(block().footprint)


def test_optional_cut_preserves_original_on_datum_conflict(tmp_path, monkeypatch):
    source = block()
    monkeypatch.setattr(cm, "read", lambda *args, **kwargs: [source])
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(dict(vertical_crs="EPSG:5728", terrain={"vertical_crs": "EPSG:7837"})))
    matches, report = cm.load(path, [record()], None, AREA, FLAT)
    assert matches[0] is source
    assert report["terrain_error"] == "incompatible_terrain_metadata"
    assert report["triangles"] == len(source.triangles)


def test_cut_requires_robust_relief_smaller_than_removal():
    from mapgen.cityterrain import supported_level

    obj = block()
    audit = {}
    assert supported_level(obj, (-2, -1.01), audit) == -2
    assert audit["lowest_roof_m"] == 1
    assert audit["proposed_cut_m"] == 1
    for interval, reason in [((-2, -1), "terrain_relief_exceeds_cut"), ((0, 1), "terrain_reaches_roof"),
                             ((-3, -2), "terrain_outside_walls"), ((-1, -2), "terrain_outside_walls")]:
        with pytest.raises(ValueError, match=reason):
            supported_level(obj, interval, {})


def test_cut_requires_documented_artificial_base(tmp_path, monkeypatch):
    obj = block()
    monkeypatch.setattr(cm, "read", lambda *args, **kwargs: [obj])
    manifest = tmp_path / "source.json"
    common = dict(license="CC0-1.0", vertical_crs="EPSG:5728")
    for item in ({}, {"artificial_base": True}, {"artificial_base": False, "base_reference": "doc"}):
        manifest.write_text(json.dumps(dict(**common, terrain=dict(**common, **item, source="test", url="url"))))
        result, audit = cm.load(manifest, [record()], None, AREA, FLAT)
        assert result[0] is obj
        assert audit["terrain_error"] == "unconfirmed_artificial_base"


def test_diagnostic_relief_never_bypasses_incompatible_geometry():
    from mapgen.cityterrain import supported_level

    audit = {}
    assert supported_level(block(), (-2, -1), audit, strict=False) == -2
    assert audit["terrain_warning"] == "terrain_relief_exceeds_cut"
    with pytest.raises(ValueError, match="terrain_outside_walls"):
        supported_level(block(), (1, 2), audit, strict=False)
