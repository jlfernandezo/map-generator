"""Escenas sintéticas aisladas. La comparación de terreno está en docs/casas/barrio."""
from io import BytesIO

import numpy as np
from PIL import Image
import shapely
from shapely.geometry import LineString, Point, box

from mapgen import casas, casas_barrio as barrio, casas_evidence as evidence, frontyards
from mapgen.gltf import MeshBuilder
from mapgen.osm import Feature


def test_reference_requires_unique_address_inside_geographic_scope():
    way = {"type": "way", "id": 42, "tags": {"building": "house", "addr:street": "Calle A", "addr:housenumber": "7"},
           "geometry": [{"lat": 1, "lon": 3}, {"lat": 1.1, "lon": 3.1}]}
    ref = {"bbox": [2, 0, 4, 2], "street": "calle A", "number": "7", "balcony": "yes", "url": "https://example.org/"}
    assert evidence.match_addresses([way], [ref])["way/42"]["mapgen:observed:balcony"] == "yes"
    assert evidence.match_addresses([way, {**way, "id": 43}], [ref]) == {}
    assert evidence.match_addresses([way], [{**ref, "bbox": [1, 0, 2, 2]}]) == {}
    assert evidence.match_addresses([way], [{**ref, "number": "7b"}]) == {}


def test_roof_excludes_neighbours_and_tree_cover():
    image = np.full((30, 60, 3), [230, 180, 130], dtype=np.uint8)
    image[:, :30] = [92, 88, 80]
    ref = image, (0, 0, 30, 15)
    assert evidence.roof(ref, box(0, 0, 15, 15))["roof_rgb"] == [92, 88, 80]
    assert evidence.roof(ref, box(15, 0, 30, 15))["roof_rgb"] == [230, 180, 130]
    image[:, :30] = [20, 125, 26]
    assert evidence.roof(ref, box(0, 0, 15, 15)) == {}
    assert evidence.roof(ref, box(-2, 0, 5, 15)) == {}


def test_sustained_two_sided_contrast_without_height_claim():
    image = np.full((20, 40, 3), 94, dtype=np.uint8)
    image[10:] = 147
    info = evidence.roof((image, (0, 0, 20, 10)), box(0, 0, 20, 10))
    assert info["possible_ridge"] == "along" and "height" not in info


def test_garden_respects_paving_and_finds_vegetation_inside_lot():
    image = np.full((30, 30, 3), [20, 140, 70], dtype=np.uint8)
    house = box(1, 9, 14, 15)
    yard = box(0, 0, 15, 9)
    lot = frontyards.Lot(3, house, yard, yard, yard, 9, paving=box(0, 0, 8, 9))
    result = evidence.garden((image, (0, 0, 15, 15)), lot)
    assert result["green_share"] == 1
    assert result["vegetation_xy"][0] > 8.7


def test_main_face_towards_road_rejects_blocked_sight_line():
    house = box(0, 0, 6, 12)
    road = shapely.STRtree([LineString([(-10, -7), (10, -7)])])
    front = barrio.frontage(house, road, shapely.STRtree([house]), None)
    assert np.allclose(front.out, [0, -1]) and front.width == 6
    assert barrio.frontage(house, road, shapely.STRtree([house, box(1, -4, 5, -2)]), None) is None
    assert barrio.mapped_door(front, shapely.STRtree([Point(2, 0)])) == -1
    assert barrio.mapped_door(front, shapely.STRtree([Point(2, 0), Point(4, 0)])) is None


def test_ground_gate_to_door_and_near_geometry_budget():
    poly = box(0, 0, 6, 9)
    yard = box(0, -4, 6, 0)
    lot = frontyards.Lot(1, poly, yard, yard, yard, 4, gates=[(LineString([(3, -4), (4, -4)]), "walk")])
    road = Feature("road", LineString([(-10, -9), (10, -9)]), {"highway": "residential"}, 10)
    item = {"feat": Feature("building", poly, {"building": "house", "balcony": "yes"}, 1),
            "poly": poly, "min_height": 0, "top": 7, "rise": 1, "ref": 0, "house_finish": np.ones(3), "house_row": False}
    meshes, stats, _ = barrio.build([item], [road], [lot], lambda x, y: "tile", "europe", None,
                                    box(-20, -20, 20, 20), doors=[Point(2, 0)])
    assert lot.paving.covered_by(yard) and lot.paving.covers(Point(2, -.3))
    assert item["house_report"]["osm"]["door_xy"] == [2, 0]
    assert stats["house_verandas"] == 1
    assert 100 < meshes["tile"].triangle_count < 800
    assert all(np.isfinite(array).all() for array in meshes["tile"].arrays())
    assert Image.open(BytesIO(barrio.atlas())).size == (1024, 1024)


def test_cerco_normals_and_winding_agree():
    mesh = MeshBuilder()
    frontyards._strip(mesh, np.array([[0., 0.], [2., 0.]]), np.zeros(2), np.ones(2), (1, 1, 1))
    xyz, normals, _, _, idx = mesh.arrays()
    a, b, c = xyz[idx[:3]]
    assert np.dot(np.cross(b-a, c-a), normals[0]) > 0


def test_total_height_wins_over_estimated_roof():
    estimate = casas.Estimate(None, None, None, None, None)
    tags = {"building:levels": "1", "roof:levels": "1"}
    assert casas.height_with_roof(tags, estimate, 3.8) == 6.4
    assert casas.height_with_roof({**tags, "height": "5"}, estimate, 5) == 5


def test_drawn_walkway_keeps_fences_on_private_side_of_street():
    from mapgen.rules import load_rules
    poly = box(-4, 11, 4, 20)
    home = Feature("building", poly, {"building": "house"}, 1)
    street = Feature("road", LineString([(-20, 0), (20, 0)]), {"highway": "residential", "sidewalk": "separate"}, 2)
    path = Feature("road", LineString([(-20, 7), (20, 7)]), {"highway": "footway", "footway": "sidewalk"}, 3)
    area = box(-20, -20, 20, 25)
    records = [{"poly": poly, "feat": home, "height": 6}]
    walks = barrio.separate_walks([street, path], records, area)
    assert walks.covers(Point(0, 7))
    lots, _ = frontyards.plan(records, [street, path], load_rules(), area, lat=-32, lon=-70, separate_walks=walks)
    assert len(lots) == 1 and 2.9 < lots[0].setback < 3.2
    assert all(line.bounds[1] > 7.9 for line in lots[0].front)
    assert barrio.separate_walks([path], records, area) is None


def test_verge_only_uses_nonuniform_green_between_walk_and_road():
    yard = box(0, 7, 12, 12)
    home = box(0, 12, 12, 21)
    lot = frontyards.Lot(15, home, yard, yard, yard, 5)
    sidewalk, street = box(0, 5, 12, 7), box(0, -6, 12, 0)
    image = np.full((40, 40, 3), [25, 95, 30], dtype=np.uint8)

    def reference(x, y):
        return image, (-4, -6, 16, 14)

    assert not evidence.verge(sidewalk, street, None, [lot], reference)
    image[::2, :, 1] = 145
    points = evidence.verge(sidewalk, street, None, [lot], reference)
    assert len(points) == 1 and 0 < points[0][1] < 5
    assert not evidence.verge(sidewalk, street, box(-4, 0, 16, 5), [lot], reference)
