"""Synthetic boundary tests. The three OSM comparisons live under examples/."""
from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from mapgen import layers, residential
from mapgen.gltf import MeshBuilder


@pytest.mark.parametrize("kind", ["house", "detached", "office", "hotel", "yes"])
def test_scope(kind):
    assert not residential.eligible({"building": kind})
    assert residential.eligible({"building": "yes", "building:use": "apartments"})
    assert not residential.eligible({"building": "apartments", "building:use": "office"})


def run(poly, tags, blind=None, free=lambda strip: True):
    stats = {}
    walls, trim, party = MeshBuilder(), MeshBuilder(), MeshBuilder()
    gallery = residential.Galleries(tags, poly, walls, lambda: trim, 3, 18, 3, 3.5, np.ones(3), free, stats)
    layers.add_walls(walls, poly, 3, 18, 0, np.ones(3), 37, "residential", blind=blind,
                     blind_mesh=party, wall_run=gallery)
    for mesh in (walls, trim, party):
        if mesh.empty:
            continue
        pos, normals, _, _, idx = mesh.arrays()
        a, b, c = pos[idx].reshape(-1, 3, 3).transpose(1, 0, 2)
        assert np.all((np.cross(b - a, c - a) * normals[idx[::3]]).sum(axis=1) > 0)
        assert pos[:, 2].min() >= 3 and pos[:, 2].max() <= 18
    return stats, walls, trim


def test_recess_normal_and_split():
    poly = Polygon([(0, 0), (10, 0), (30, 0), (30, 12), (0, 12)])
    tags = {"mapgen:gallery_faces": "180", "mapgen:facade": "loggias", "mapgen:gallery_depth": "1.6"}
    stats, walls, trim = run(poly, tags)
    assert stats == {"loggia_rows": 5, "gallery_oriented": 1}
    assert walls.triangle_count == 20  # tres caras + fondo, cuatro jambas, piso y cielo en el LOD
    assert np.any(np.isclose(walls.arrays()[0][:, 1], 1.6))
    assert np.all(trim.arrays()[0][:, 1] >= 0)
    assert not run(poly, tags, blind=lambda a, b: a[1] == b[1] == 0)[0]
    assert not run(poly, dict(tags, balcony="no"))[0]


def test_court_and_blockage():
    poly = box(0, 0, 35, 35).difference(box(8, 8, 27, 27))
    tags = {"mapgen:gallery_faces": "court"}
    stats, _, trim = run(poly, tags)
    assert stats == {"gallery_rows": 20, "balconies": 20, "gallery_oriented": 4}
    assert np.all((8 <= trim.arrays()[0][:, :2]) & (trim.arrays()[0][:, :2] <= 27))
    assert not run(poly, tags, free=lambda strip: False)[0]
    assert not residential.has_gallery({"balcony": "no", "mapgen:facade": "loggias"}, 5, 6, 1)


def test_budget():
    _, _, trim = run(box(0, 0, 400, 400), {"mapgen:facade": "loggias"})
    assert 0 < trim.triangle_count <= 1200


@pytest.mark.parametrize("cuts", ["3:1,5:2", "5:3,3:2", "3:20", "oops", "1:nan"])
def test_tiers_preserve_hole_or_reject_whole_profile(cuts):
    poly = box(0, 0, 35, 35).difference(box(8, 8, 27, 27))
    feat = SimpleNamespace(tags={"building": "apartments", "building:levels": "6",
                                 "mapgen:residential_setbacks": cuts})
    records = [dict(feat=feat, min_height=0, height=18, poly=poly, skip=False)]
    residential.setbacks(records)
    if cuts == "3:1,5:2":
        assert [r["height"] for r in records] == [9, 15, 18]
        assert [r["min_height"] for r in records] == [0, 9, 15]
        assert all(len(r["poly"].interiors) == 1 for r in records)
    else:
        assert len(records) == 1 and records[0]["height"] == 18


def test_export_setbacks_and_loggias(tmp_path, monkeypatch):
    import json

    from mapgen import scene
    from tests.test_mapgen import FakeFetcher, LAT, LON, _square, read_glb

    class Local(FakeFetcher):
        def post_form(self, *args, **kwargs):
            return json.dumps({"elements": [{"type": "way", "id": 123,
                               "tags": {"building": "apartments", "building:levels": "8", "height": "24"},
                               "geometry": _square(LAT, LON, .00018)}]}).encode()

    monkeypatch.setattr(scene, "Fetcher", Local)
    path = tmp_path / "tiers.glb"
    rules = {"tags": {"way/123": {"mapgen:residential_setbacks": "4:1,6:2",
                                  "mapgen:facade": "loggias", "mapgen:gallery_faces": "90"}}}
    result = scene.generate(scene.Options(lat=LAT, lon=LON, radius=60, output=str(path), resolution=2,
                            flat=True, download_textures=False, trees=False, ml_buildings=False, photos=False,
                            landmarks=False, roads=False, rules=rules))
    info = result["stats"]["building_details"]
    assert result["stats"]["buildings"] == 1
    assert info["setbacks"] == 2 and info["loggia_rows"] == 7
    assert any(m["name"].startswith("Details_") for m in read_glb(path)["meshes"])
