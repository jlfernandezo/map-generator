"""Controles de fachadas con geometría sintética."""

import numpy as np
import pytest
from shapely.geometry import LineString, box

from mapgen import frontages
from mapgen.osm import Feature


def track(y, **tags):
    return Feature("rail", LineString([(-100, y), (100, y)]), {"railway": "subway", **tags})


@pytest.mark.parametrize("tags", [{"tunnel": "yes"}, {"location": "underground"}, {"covered": "yes"}, {"service": "yard"}])
def test_hidden_routes_do_not_trigger_details(tags):
    assert frontages.routes([track(0, **tags)]) is None


def test_only_projection_towards_visible_rail_and_no_party_walls():
    poly = box(-30, 30, 30, 50)
    tree = frontages.routes([track(0, bridge="viaduct"), track(65, tunnel="yes")])
    front, = frontages.facing(poly, tree)
    assert np.allclose(front.out, [0, -1]) and front.distance == 30
    assert not frontages.facing(poly, tree, lambda a, b: True)
    assert not frontages.facing(poly, frontages.routes([track(-300)]))


@pytest.mark.parametrize("style,tags,mall,detail", [
    ("brick", {"building:levels": "7"}, False, "campus_screens"),
    ("concrete", {}, False, "campus_screens"),
    ("institutional", {"building:architecture": "neo-gothic"}, False, "campus_arcades"),
    ("retail", {"building:colour": "#bea090"}, True, "mall_glazing"),
])
def test_shared_mesh_frontage_has_no_back_or_floating_geometry(style, tags, mall, detail):
    faces = frontages.facing(box(-30, 30, 30, 50), frontages.routes([track(0)]))
    pieces = frontages.decorate(faces, tags, style, 5, 26, mall)
    assert pieces.counts == {detail: 1}
    points, _, _, _, indices = pieces.trim.arrays()
    assert np.isfinite(points).all() and indices.size < 3600
    assert points[:, 1].min() >= 28 and points[:, 1].max() < 30.1
    assert points[:, 2].min() >= 5 and points[:, 2].max() <= 27
    assert not frontages.decorate(faces, tags, style, 5, 9, mall).counts


def test_identify_buildings_on_both_sides_without_logos(tmp_path, monkeypatch):
    from mapgen import scene
    from .test_mapgen import LAT, LON, FakeFetcher, _node, _square

    def way(i, geometry, **tags):
        return {"type": "way", "id": i, "geometry": geometry, "tags": tags}

    elements = [
        way(1, [_node(LAT, LON - 0.0013), _node(LAT, LON + 0.0013)], railway="subway", bridge="viaduct"),
        way(2, _square(LAT + 0.0002, LON - 0.0006, 0.001), building="commercial", shop="mall", name="Galería Norte", height="9"),
        way(3, _square(LAT + 0.0003, LON - 0.0004, 0.0006), **{"building:part": "yes", "height": "19"}),
        way(4, _square(LAT - 0.0008, LON - 0.0004, 0.0005), building="university", height="14",
            **{"building:material": "brick", "operator:short_name": "ABC"}),
    ]
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    monkeypatch.setattr(scene, "fetch_osm", lambda *args: {"elements": elements})
    opts = scene.Options(LAT, LON, 150, output=str(tmp_path / "test.glb"), flat=True, photos=False, ml_buildings=False,
                         download_textures=False, texture_size=256, rules={"shop_signs": {"logos": False}})
    details = scene.generate(opts)["stats"]["building_details"]
    assert details["campus_screens"] == 1 and details["institution_signs"] == 1
    assert details["mall_glazing"] >= 2 and details["mall_signs"] >= 2

    # El tramo norte se queda con el mall. Su vía está al sur del recorte.
    from mapgen.corridor import Piece

    region = box(-145, 12, 145, 145)
    opts.piece = Piece(name="north", origin=(LAT, LON), offset=(0, 0), datum=0, clip=region,
                       cell=region, strip=region, margin=1, lod=False)
    partial = scene.generate(opts)["stats"]
    assert partial["rail_m"] == 0
    assert partial["building_details"]["mall_glazing"] == details["mall_glazing"]
    assert partial["building_details"]["mall_signs"] == details["mall_signs"]


def test_two_storey_brick_screen_has_no_zero_area_triangles():
    faces = frontages.facing(box(-30, 30, 30, 50), frontages.routes([track(0)]))
    mesh = frontages.decorate(faces, {"building:levels": "2"}, "brick", 0, 7, False).trim
    points, _, _, _, indices = mesh.arrays()
    a, b, c = points[indices.reshape(-1, 3)].transpose(1, 0, 2)
    assert (np.linalg.norm(np.cross(b - a, c - a), axis=1) > 0).all()


def test_tower_requires_explicit_height_and_only_one_face():
    faces = frontages.facing(box(-30, 30, 30, 50), frontages.routes([track(0), track(80)]))
    tags = {"building:architecture": "neo-gothic", "tower:height": "23"}
    pieces = frontages.decorate(faces, tags, "institutional", 5, 19, False)
    assert pieces.counts == {"campus_towers": 1, "campus_arcades": 2}
    assert pieces.solid.arrays()[0][:, 2].max() == pytest.approx(28)
    tags["tower:height"] = "200"
    assert "campus_towers" not in frontages.decorate(faces, tags, "institutional", 5, 19, False).counts


def test_segmented_retail_front_and_metal_screen():
    tree = frontages.routes([track(0)])
    poly = box(0, 30, 9, 60)
    assert not frontages.facing(poly, tree)
    bays = frontages.facing(poly, tree, retail=True)
    assert frontages.decorate(bays, {}, "retail", 0, 10, True).counts == {"retail_bays": 1}
    faces = frontages.facing(box(-30, 30, 30, 50), tree)
    tags = {"building:facade:material": "metal", "building:facade:colour": "#cc9955"}
    assert frontages.decorate(faces, tags, "concrete", 0, 18, False).counts == {"campus_louvres": 1}
