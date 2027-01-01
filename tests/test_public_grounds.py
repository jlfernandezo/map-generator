from pathlib import Path
import json

import numpy as np
import pytest
from PIL import Image
from shapely import STRtree
from shapely.geometry import Polygon, box

from mapgen import iconic, public_evidence, public_facades, public_grounds, tiles
from mapgen.geo import Projection
from mapgen.gltf import Node
from mapgen.osm import Feature, parse_osm
from mapgen.terrain import flat_heightfield

ROOT = Path(__file__).parents[1] / "examples/public_facades/context"


def test_strip_rejects_low_contrast_and_recovers_rhythm():
    q = [[0, 0], [1, 0], [1, 1], [0, 1]]
    gray = np.full((64, 512), 235, np.uint8)
    with pytest.raises(ValueError):
        public_evidence.opening_ratio(Image.fromarray(gray), q)
    for x in range(16, 512, 64):
        gray[:, x : x + 32] = 40
    assert public_evidence.opening_ratio(Image.fromarray(gray), q) == 0.5


def test_wrong_building_rejected():
    data = json.loads((ROOT / "london.json").read_text())
    data["evidence"]["anchor"][0] += 0.01
    with pytest.raises(ValueError, match="Centro"):
        public_evidence.measure(data, None)
    data["evidence"]["way"] = -1
    with pytest.raises(ValueError, match="Identidad"):
        public_evidence.measure(data, None)


@pytest.mark.parametrize(
    "name,expected",
    [
        ("helsinki", "public_pediment"),
        ("london", "public_colonnade"),
        ("santiago", "public_apron"),
        ("san-isidro", "public_gallery_estimated"),
    ],
)
def test_actual_context(name, expected):
    data = json.loads((ROOT / (name + ".json")).read_text())
    way = data["elements"][0]
    tags = way["tags"] | data["rules"]["tags"]["way/" + str(way["id"])]
    lat, lon = Polygon([(v["lat"], v["lon"]) for v in way["geometry"]]).centroid.coords[0]
    proj = Projection(lat, lon)
    features = parse_osm(data, proj)
    terrain = flat_heightfield(-100, -100, 51, 51, 4, 4)
    pieces = public_facades.build(
        public_facades.use(tags),
        features[0].geom,
        0,
        float(tags.get("height", 9.8)),
        int(tags.get("building:levels", 3)),
        None,
        public_facades.entrances(data, proj),
        None,
        "institutional",
        "temperate",
        lat,
        lambda *_: True,
        tags,
        (public_grounds.context(features), terrain, box(-90, -90, 90, 90), []),
    )
    assert pieces.counts[expected] > 0
    if name == "helsinki":
        assert pieces.counts["public_reference_return"] == 2
    assert ("public_window_strip" in pieces.counts) == ("evidence" in data)
    xyz = pieces.trim.arrays()[0]
    assert np.isfinite(xyz).all()
    assert not tiles.far_version([Node("Details_0_0", [(pieces.trim, 0)])])


def test_yard_respects_pitch_and_requires_school_boundary():
    building = box(-18, -18, 18, 18) - box(-12, -12, 12, 12)
    terrain = flat_heightfield(-30, -30, 31, 31, 2, 2)
    pitch = box(-8, -8, 8, 8)
    features = [Feature("building", building), Feature("ground", pitch, {"leisure": "pitch"})]
    for has_boundary in (False, True):
        if has_boundary:
            features.append(Feature("precinct", box(-21, -21, 21, 21), {"amenity": "school"}))
        pieces = iconic.Pieces()
        public_grounds.grounds(
            pieces,
            building,
            [],
            None,
            None,
            {},
            public_grounds.context(features),
            terrain,
            box(-25, -25, 25, 25),
            [],
        )
        assert bool(pieces.counts) == has_boundary
        if has_boundary:
            xyz, _, _, _, idx = pieces.trim.arrays()
            for tri in xyz[idx.reshape(-1, 3)]:
                assert Polygon(tri[:, :2]).intersection(pitch).area == 0
