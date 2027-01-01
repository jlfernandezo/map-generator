"""Real observation matching plus deterministic safety and detail tests."""

import copy
import gzip
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, Point, box

from mapgen import store_evidence, store_front, store_site, supermarkets, tiles
from mapgen.gltf import MeshBuilder, Node
from mapgen.osm import Feature
from mapgen.terrain import flat_heightfield

ROOT = Path(__file__).parents[1] / "examples" / "supermarkets" / "sites"
DATA = {
    "elements": [e for p in ROOT.glob("*.json.gz") for e in json.loads(gzip.decompress(p.read_bytes()))["elements"]]
}
SOURCES = json.loads((ROOT / "sources.json").read_text(encoding="utf8"))
RULES = json.loads((ROOT / "observations.json").read_text(encoding="utf8"))["tags"]


@pytest.mark.parametrize("source,way", list(zip(SOURCES, [1078932563, 43945102, 23081461], strict=True)))
def test_extract_and_fit(source, way):
    with Image.open(ROOT / source["image"]) as image:
        key, tags = store_evidence.extract(DATA, source, image)
    assert key == f"way/{way}" and RULES[key] == tags
    feature, poly = store_evidence.match(DATA, source)
    poly = poly.simplify(0.15)
    t = feature["tags"] | tags
    _, _, n, w = store_front.observation(poly, t)
    assert w > 15 and abs(np.rad2deg(np.arctan2(*n)) % 360 - source["bearing"]) < 2
    pieces, info = supermarkets.decorate(poly, 0, 8, t)
    hf = flat_heightfield(-200, -200, 101, 101, 4, 4)
    result = store_front.frontage(pieces, info, t, poly, 0, 8, hf, lambda x, y: True, True)
    assert result and info["reference"] == source["source"]
    assert info["accesses"][0]["source"] == "photo_estimate"
    for mesh in (pieces.solid, pieces.trim, pieces.glass):
        assert not mesh.empty and np.isfinite(mesh.arrays()[0]).all()
    assert pieces.solid.triangle_count < 180 and pieces.trim.triangle_count < 900
    if "lantern_px" in source:
        assert pieces.solid.arrays()[0][:, 2].max() > 14
    if "gable_px" in source:
        assert pieces.counts["retail_panels"] > 10
    far = tiles.far_version(
        [
            Node("Buildings_0-col", [(pieces.solid, 0)]),
            Node("Details_0", [(pieces.trim, 1)]),
            Node("CityDetails", [(pieces.glass, 2)]),
        ]
    )
    assert len(far) == 1 and far[0].name == "Buildings_0"


def test_reject_cross_branch_and_mismatched_addresses():
    source = SOURCES[0]
    way, _ = store_evidence.match(DATA, source)
    duplicate = copy.deepcopy(way)
    duplicate["id"] += 10
    assert store_evidence.match({"elements": [way, duplicate]}, source) is None
    for mismatch in ({"qid": "Q456"}, {"camera": [0, 0]}, {"camera": None}):
        assert store_evidence.match(DATA, source | mismatch) is None
    assert store_evidence.match(DATA, SOURCES[1] | {"number": "41"}) is None
    assert store_evidence.adjacent_deck(DATA, "way/23081461") == "way/23081462"
    assert store_evidence.adjacent_deck(DATA, "way/43945102") is None


def test_cart_shelter_needs_evidence_and_cannot_cover_aisle_or_door():
    poly = box(-20, 0, 20, 24)
    lot = Feature("ground", box(-22, -24, 22, -0.1), {"amenity": "parking"}, 2)
    aisle = Feature("road", LineString([(-20, -10), (20, -10)]), {"highway": "service", "service": "parking_aisle"}, 3)
    store = Feature("building", poly, {}, 1)
    hf = flat_heightfield(-50, -50, 51, 51, 2, 2)
    access = {"accesses": [{"xy": [0, 0], "facing": 180, "source": "main"}]}
    record = {"feat": store, "poly": poly, "retail_access": access}

    def run():
        made = {"objects": MeshBuilder()}
        block = store_site.build(made, [record], [store, lot, aisle], box(-50, -50, 50, 50), hf, hf.sample, poly, None)
        return block, made["objects"].triangle_count

    block, low = run()
    assert block.contains(Point(0, -3)) and access["site"]["carts"] == "unknown"
    store.tags["mapgen:store:carts"] = "covered"
    block, high = run()
    pos = Point(access["site"]["shelter_xy"])
    assert block.contains(pos) and abs(pos.x) > 3 and aisle.geom.distance(pos) > 3
    assert low < high < 2500
    lot.tags["parking"] = "multi-storey"
    run()
    assert "parking_osm_id" not in access["site"]
    assert access["site"]["loading"] == "unknown"


def test_georeferenced_profiles_on_unseen_store_without_annotations():
    from shapely import STRtree

    from mapgen import photos, store_profiles

    poly = box(-14, 10, 14, 35)
    tags = {"shop": "supermarket", "building": "retail"}
    record = {"feat": Feature("building", poly, tags, 42), "poly": poly}
    profile = store_profiles.Profiles([record])
    image = np.full((600, 800, 3), 70, np.uint8)
    image[218:260, :, :] = [222, 39, 18]
    photo = photos.Photo("test", "1", 0, 0, 0, 90, "https://example.org/a")
    # The nearest building masks the entire entrance.
    polys = [poly, box(-12, 5, 12, 7)]
    photos.sample_photo(photo, image, polys, [8, 6], STRtree(polys), {}, profile.sample)
    assert profile.infer(0, poly, ()) == ({}, {})
    photos.sample_photo(photo, image, [poly], [8], STRtree([poly]), {}, profile.sample)
    result, confidence = profile.infer(0, poly, ())
    assert result["mapgen:store:accent"] == "#de2712"
    assert 3.1 <= float(result["mapgen:store:canopy"]) <= 3.45
    assert float(result["mapgen:store:front"]) == 180
    assert confidence["confidence"] == "low"
    assert profile.infer(0, poly, [("main", (0, 35))]) == ({}, {})
    photo.x = 1
    photo.image_url = "https://example.org/b"
    photos.sample_photo(photo, image, [poly], [8], STRtree([poly]), {}, profile.sample)
    assert profile.infer(0, poly, [("main", (0, 10))])[1]["confidence"] == "medium"


def test_held_out_footprint_and_street_without_photo_or_door():
    from shapely.ops import nearest_points, unary_union

    from mapgen import osm
    from mapgen.geo import Projection

    data = json.loads(gzip.decompress((ROOT / "brixton.json.gz").read_bytes()))
    proj = Projection(51.45924, -0.12389)
    features = osm.parse_osm(data, proj)
    f = next(f for f in features if f.kind == "building" and supermarkets.applies(f.tags, f.geom.area))
    context = supermarkets.Context(data, proj, features)
    roads = unary_union([r.geom for r in features if r.kind == "road"])
    near = nearest_points(roads, f.geom.centroid)[0]
    _, info = supermarkets.decorate(
        f.geom,
        0,
        6.2,
        f.tags,
        near.coords[0],
        context.by_way.get(f.osm_id, ()),
        context.parking(f.geom),
        address_road=context.address_road(f.geom, f.tags),
    )
    access = info["accesses"][0]
    assert f.osm_id == 300815350 and "way/300815350" not in RULES
    assert not access["mapped"] and access["source"] == "address_street"
    assert min(access["facing"], 360 - access["facing"]) < 15


def test_independent_geograph_camera_hits_correct_shop_and_rejects_occluded_sign():
    from shapely import STRtree

    from mapgen import osm, photos, store_profiles
    from mapgen.geo import Projection

    proj = Projection(51.459588, -0.123981)
    data = json.loads(gzip.decompress((ROOT / "brixton.json.gz").read_bytes()))
    records = [{"feat": f, "poly": f.geom} for f in osm.parse_osm(data, proj) if f.kind == "building"]
    polys = [r["poly"] for r in records]
    sink = store_profiles.Profiles(records)
    heading = float(np.degrees(np.arctan2(*proj.to_local(51.459407, -0.123989))) % 360)
    photo = photos.Photo("geograph", "2640640", 0, 0, heading, 70, "https://www.geograph.org.uk/photo/2640640")
    profiles = {}
    with Image.open(ROOT / "brixton.jpg") as frame:
        samples = photos.sample_photo(
            photo,
            np.asarray(frame),
            polys,
            [supermarkets.estimated_height(r["feat"].tags, r["poly"].area) for r in records],
            STRtree(polys),
            profiles,
            sink.sample,
        )
    (i,) = samples
    assert records[i]["feat"].osm_id == 300815350
    assert len(profiles[i]) >= 8
    assert sink.infer(i, polys[i], ()) == ({}, {})
