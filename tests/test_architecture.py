import numpy as np
import pytest
from shapely.geometry import box

from mapgen import architecture, facade_types, facades, iconic


@pytest.mark.parametrize("country", ["cl", "jp", "us"])
def test_grocery_not_a_mall(country):
    tags = {"building": "retail", "shop": "supermarket"}
    poly = box(0, 0, 84, 74)
    kind = iconic.kind(tags, "mall", 8, poly.area, country)
    assert kind == "supermarket"
    pieces = iconic.decorate(kind, poly, 0, 8, 8, tags, np.ones(3))
    assert set(pieces.counts) == {"entrances"}
    assert iconic.kind(tags, "mall", 3, poly.area, country) is None
    assert iconic.kind({"building": "mall"}, None, 8, poly.area, country) == "mall"


def test_topology_before_height():
    tags = {"building": "apartments", "balcony": "yes"}
    poly = box(0, 0, 30, 30)
    assert architecture.classify(tags, poly).kind == "residential_balconies"
    for cut in [box(10, 10, 20, 20), box(10, 10, 40, 40)]:
        assert architecture.classify(tags, poly - cut).kind == "residential_complex"
    assert iconic.kind(tags, None, 120, 900, "cl") is None
    assert architecture.classify({**tags, "building:part": "yes"}, poly).kind == "part"
    assert architecture.classify({"building": "office"}, poly).preserve is False


def test_balcony_evidence():
    tags = {"building": "apartments", "balcony": "yes"}
    variant = facade_types.pick_variant("residential", tags, 24, 8, 83)
    assert variant == facades.BALCONY_VARIANT
    tags["balcony"] = "no"
    assert facade_types.balcony_kind("residential", variant, tags, 8, 83) is None
    tags["mapgen:balconies"] = "continuous"
    assert facade_types.balcony_kind("residential", variant, tags, 8, 83) == "corrido"


def test_no_solid_occlusion_across_pitch_or_courtyard():
    from mapgen.extras import occluders

    poly = box(0, 0, 120, 120)
    data = {"top": 20, "height": 20, "poly": poly}
    assert not occluders([data]).empty
    assert occluders([{**data, "iconic": "stadium"}]).empty
    assert occluders([{**data, "poly": poly - box(30, 30, 90, 90)}]).empty
